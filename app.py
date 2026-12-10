"""Flask web application for the Digital Literacy Portal for Elderly Citizens."""

import asyncio
import io
import os
import re
from functools import lru_cache, wraps
from urllib.parse import urlparse

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from assistant import answer_user_question
from database import get_connection, init_db, localized
from translations import SUPPORTED_LANGUAGES, get_ui_text
from waylo_planner import (
    analyze_screen_frame,
    get_all_waylo_lessons,
    get_waylo_lesson_by_key,
    lookup_cached_element,
    plan_task_steps,
    record_self_correction,
)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "digital-literacy-elderly-portal-dev-key-change-in-production",
)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# Ensure database and sample content exist on startup
with app.app_context():
    init_db()


def get_db():
    """Return a per-request SQLite connection."""
    if "db" not in g:
        g.db = get_connection()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    """Close the per-request database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def current_lang() -> str:
    """Return active language code ('en', 'kn', or 'hi')."""
    lang = session.get("lang", "en")
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"
    return lang


def get_current_user():
    """Return current logged-in user row or None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    db = get_db()
    user = db.execute(
        "SELECT id, full_name, username, email, role, preferred_language, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if user is None:
        session.clear()
    return user


def login_required(view):
    """Decorator requiring an authenticated user."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in first to access that page.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    """Decorator requiring an authenticated administrator user."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("login", next=request.path))
        if user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def slugify_code(text: str, prefix: str = "item") -> str:
    """Create a clean URL-safe unique code string."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:40] if cleaned else prefix


def is_safe_redirect_url(target: str | None) -> bool:
    """Ensure next redirect URLs stay within the local application."""
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/")


@app.context_processor
def inject_globals():
    """Inject language dictionary, current user, and localization helper into templates."""
    lang = current_lang()
    user = get_current_user()
    return {
        "ui": get_ui_text(lang),
        "lang": lang,
        "languages": SUPPORTED_LANGUAGES,
        "current_user": user,
        "loc": lambda row, field: localized(row, field, lang),
    }


# ---------------------------------------------------------------------------
# Language & Public Pages
# ---------------------------------------------------------------------------


@app.route("/set-language/<lang_code>")
def set_language(lang_code: str):
    """Switch active interface and lesson language."""
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "en"
    session["lang"] = lang_code
    user_id = session.get("user_id")
    if user_id:
        db = get_db()
        db.execute(
            "UPDATE users SET preferred_language = ? WHERE id = ?",
            (lang_code, user_id),
        )
        db.commit()
    referrer = request.referrer
    if referrer and urlparse(referrer).netloc == request.host:
        return redirect(referrer)
    return redirect(url_for("index"))


@app.route("/")
def index():
    """Homepage with welcome hero, platform purpose, categories, and accessibility shortcuts."""
    db = get_db()
    modules = db.execute(
        """
        SELECT m.*, COUNT(l.id) AS lesson_count
        FROM modules m
        LEFT JOIN lessons l ON l.module_id = m.id
        GROUP BY m.id
        ORDER BY m.sort_order ASC, m.id ASC
        """
    ).fetchall()
    return render_template("index.html", modules=modules)


# ---------------------------------------------------------------------------
# User Accounts (Register / Login / Logout)
# ---------------------------------------------------------------------------


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new learner account."""
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip().lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        preferred_lang = request.form.get("preferred_language", "en").strip()

        if preferred_lang not in SUPPORTED_LANGUAGES:
            preferred_lang = "en"

        errors = []
        if len(full_name) < 2:
            errors.append("Please enter your full name (at least 2 characters).")
        if not re.fullmatch(r"[a-z0-9_.-]{3,30}", username):
            errors.append(
                "Username must be 3–30 characters using only letters, numbers, dots, underscores, or hyphens."
            )
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match. Please type them carefully again.")

        db = get_db()
        if not errors:
            existing = db.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?",
                (username, email),
            ).fetchone()
            if existing:
                errors.append("That username or email is already registered. Please sign in instead.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "register.html",
                form_data={
                    "full_name": full_name,
                    "username": username,
                    "email": email,
                    "preferred_language": preferred_lang,
                },
            )

        cur = db.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, role, preferred_language)
            VALUES (?, ?, ?, ?, 'learner', ?)
            """,
            (full_name, username, email, generate_password_hash(password), preferred_lang),
        )
        db.commit()

        session["user_id"] = cur.lastrowid
        session["role"] = "learner"
        session["lang"] = preferred_lang
        flash(f"Welcome, {full_name}! Your learning account is ready.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", form_data={})


@app.route("/login", methods=["GET", "POST"])
def login():
    """Sign in as a learner or administrator."""
    if session.get("user_id"):
        if session.get("role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.form.get("next") or request.args.get("next")

        if not identifier or not password:
            flash("Please enter both your username/email and password.", "danger")
            return render_template("login.html", identifier=identifier)

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
            (identifier, identifier),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username/email or password. Please try again.", "danger")
            return render_template("login.html", identifier=identifier)

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        session["lang"] = user["preferred_language"] or "en"

        flash(f"Welcome back, {user['full_name']}!", "success")
        if is_safe_redirect_url(next_url):
            return redirect(next_url)
        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    return render_template("login.html", identifier="")


@app.route("/logout", methods=["GET", "POST"])
def logout():
    """Log out the current user while keeping preferred UI language."""
    lang = current_lang()
    session.clear()
    session["lang"] = lang
    flash("You have signed out safely.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Learning Dashboard, Modules & Individual Lessons
# ---------------------------------------------------------------------------


def _build_module_progress(db, user_id: int | None):
    """Fetch modules along with lesson counts and optional per-user completion stats."""
    modules = db.execute(
        """
        SELECT m.*,
               COUNT(DISTINCT l.id) AS total_lessons,
               COUNT(DISTINCT q.id) AS total_questions
        FROM modules m
        LEFT JOIN lessons l ON l.module_id = m.id
        LEFT JOIN quiz_questions q ON q.module_id = m.id
        GROUP BY m.id
        ORDER BY m.sort_order ASC, m.id ASC
        """
    ).fetchall()

    completed_by_module: dict[int, int] = {}
    best_quiz_by_module: dict[int, float] = {}

    if user_id:
        rows = db.execute(
            """
            SELECT l.module_id, COUNT(up.id) AS done_count
            FROM user_progress up
            JOIN lessons l ON l.id = up.lesson_id
            WHERE up.user_id = ? AND up.completed = 1
            GROUP BY l.module_id
            """,
            (user_id,),
        ).fetchall()
        completed_by_module = {r["module_id"]: r["done_count"] for r in rows}

        quiz_rows = db.execute(
            """
            SELECT module_id, MAX(percentage) AS best_pct
            FROM quiz_attempts
            WHERE user_id = ?
            GROUP BY module_id
            """,
            (user_id,),
        ).fetchall()
        best_quiz_by_module = {r["module_id"]: round(r["best_pct"], 1) for r in quiz_rows}

    enriched = []
    for m in modules:
        total = m["total_lessons"]
        done = completed_by_module.get(m["id"], 0)
        pct = round((done / total) * 100) if total > 0 else 0
        enriched.append(
            {
                "row": m,
                "total_lessons": total,
                "completed_lessons": done,
                "progress_pct": pct,
                "total_questions": m["total_questions"],
                "best_quiz_pct": best_quiz_by_module.get(m["id"]),
            }
        )
    return enriched


@app.route("/dashboard")
def dashboard():
    """Main learning dashboard displaying all 5 modules and quick progress."""
    db = get_db()
    user_id = session.get("user_id")
    module_cards = _build_module_progress(db, user_id)

    total_lessons = sum(c["total_lessons"] for c in module_cards)
    completed_lessons = sum(c["completed_lessons"] for c in module_cards)
    overall_pct = round((completed_lessons / total_lessons) * 100) if total_lessons else 0

    next_lesson = None
    if user_id:
        next_lesson = db.execute(
            """
            SELECT l.*, m.title AS module_title, m.title_kn AS module_title_kn, m.title_hi AS module_title_hi
            FROM lessons l
            JOIN modules m ON m.id = l.module_id
            LEFT JOIN user_progress up ON up.lesson_id = l.id AND up.user_id = ? AND up.completed = 1
            WHERE up.id IS NULL
            ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if next_lesson is None:
        next_lesson = db.execute(
            """
            SELECT l.*, m.title AS module_title, m.title_kn AS module_title_kn, m.title_hi AS module_title_hi
            FROM lessons l
            JOIN modules m ON m.id = l.module_id
            ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
            LIMIT 1
            """
        ).fetchone()

    return render_template(
        "dashboard.html",
        module_cards=module_cards,
        total_lessons=total_lessons,
        completed_lessons=completed_lessons,
        overall_pct=overall_pct,
        next_lesson=next_lesson,
    )


@app.route("/modules")
def modules_list():
    """Display all learning modules with their lessons."""
    db = get_db()
    user_id = session.get("user_id")
    module_cards = _build_module_progress(db, user_id)

    completed_lesson_ids: set[int] = set()
    if user_id:
        rows = db.execute(
            "SELECT lesson_id FROM user_progress WHERE user_id = ? AND completed = 1",
            (user_id,),
        ).fetchall()
        completed_lesson_ids = {r["lesson_id"] for r in rows}

    lessons_by_module: dict[int, list] = {}
    all_lessons = db.execute(
        "SELECT * FROM lessons ORDER BY sort_order ASC, id ASC"
    ).fetchall()
    for lesson in all_lessons:
        lessons_by_module.setdefault(lesson["module_id"], []).append(lesson)

    return render_template(
        "modules.html",
        module_cards=module_cards,
        lessons_by_module=lessons_by_module,
        completed_lesson_ids=completed_lesson_ids,
        selected_module=None,
    )


@app.route("/module/<int:module_id>")
def module_detail(module_id: int):
    """Display lessons for a single learning module."""
    db = get_db()
    user_id = session.get("user_id")
    module_cards = _build_module_progress(db, user_id)
    selected = next((c for c in module_cards if c["row"]["id"] == module_id), None)
    if selected is None:
        abort(404)

    completed_lesson_ids: set[int] = set()
    if user_id:
        rows = db.execute(
            "SELECT lesson_id FROM user_progress WHERE user_id = ? AND completed = 1",
            (user_id,),
        ).fetchall()
        completed_lesson_ids = {r["lesson_id"] for r in rows}

    lessons = db.execute(
        "SELECT * FROM lessons WHERE module_id = ? ORDER BY sort_order ASC, id ASC",
        (module_id,),
    ).fetchall()

    return render_template(
        "modules.html",
        module_cards=[selected],
        lessons_by_module={module_id: lessons},
        completed_lesson_ids=completed_lesson_ids,
        selected_module=selected,
    )


@app.route("/lesson/<int:lesson_id>")
def view_lesson(lesson_id: int):
    """Display an individual lesson with numbered steps, illustration, practice activity, and navigation."""
    db = get_db()
    lesson = db.execute(
        """
        SELECT l.*, m.title AS module_title, m.title_kn AS module_title_kn,
               m.title_hi AS module_title_hi, m.id AS module_id
        FROM lessons l
        JOIN modules m ON m.id = l.module_id
        WHERE l.id = ?
        """,
        (lesson_id,),
    ).fetchone()
    if lesson is None:
        abort(404)

    steps = db.execute(
        "SELECT * FROM lesson_steps WHERE lesson_id = ? ORDER BY step_number ASC, id ASC",
        (lesson_id,),
    ).fetchall()

    ordered_lessons = db.execute(
        """
        SELECT l.id, l.title, l.title_kn, l.title_hi
        FROM lessons l
        JOIN modules m ON m.id = l.module_id
        ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
        """
    ).fetchall()

    prev_lesson = None
    next_lesson = None
    for idx, item in enumerate(ordered_lessons):
        if item["id"] == lesson_id:
            if idx > 0:
                prev_lesson = ordered_lessons[idx - 1]
            if idx + 1 < len(ordered_lessons):
                next_lesson = ordered_lessons[idx + 1]
            break

    is_completed = False
    user_id = session.get("user_id")
    if user_id:
        prog = db.execute(
            "SELECT completed FROM user_progress WHERE user_id = ? AND lesson_id = ?",
            (user_id, lesson_id),
        ).fetchone()
        is_completed = bool(prog and prog["completed"] == 1)

    waylo_plan = get_waylo_lesson_by_key(lesson["code"], current_lang())

    return render_template(
        "lesson.html",
        lesson=lesson,
        steps=steps,
        prev_lesson=prev_lesson,
        next_lesson=next_lesson,
        is_completed=is_completed,
        waylo_plan=waylo_plan,
    )


@app.route("/lesson/<int:lesson_id>/complete", methods=["POST"])
@login_required
def complete_lesson(lesson_id: int):
    """Mark a lesson as completed in SQLite for the logged-in user."""
    db = get_db()
    lesson = db.execute("SELECT id, title FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        abort(404)

    user_id = session["user_id"]
    db.execute(
        """
        INSERT INTO user_progress (user_id, lesson_id, completed, completed_at)
        VALUES (?, ?, 1, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, lesson_id)
        DO UPDATE SET completed = 1, completed_at = CURRENT_TIMESTAMP
        """,
        (user_id, lesson_id),
    )
    db.commit()
    flash("Great job! This lesson has been marked as completed.", "success")
    return redirect(url_for("view_lesson", lesson_id=lesson_id))


# ---------------------------------------------------------------------------
# Interactive Quizzes
# ---------------------------------------------------------------------------


@app.route("/quiz/<int:module_id>")
def view_quiz(module_id: int):
    """Display interactive multiple-choice quiz for a learning category."""
    db = get_db()
    module = db.execute("SELECT * FROM modules WHERE id = ?", (module_id,)).fetchone()
    if module is None:
        abort(404)

    questions = db.execute(
        "SELECT * FROM quiz_questions WHERE module_id = ? ORDER BY id ASC",
        (module_id,),
    ).fetchall()

    recent_attempts = []
    if session.get("user_id"):
        recent_attempts = db.execute(
            """
            SELECT * FROM quiz_attempts
            WHERE user_id = ? AND module_id = ?
            ORDER BY attempted_at DESC
            LIMIT 5
            """,
            (session["user_id"], module_id),
        ).fetchall()

    return render_template(
        "quiz.html",
        module=module,
        questions=questions,
        recent_attempts=recent_attempts,
        quiz_result=None,
    )


@app.route("/quiz/<int:module_id>/submit", methods=["POST"])
def submit_quiz(module_id: int):
    """Grade submitted quiz answers on the server and save results to SQLite."""
    db = get_db()
    module = db.execute("SELECT * FROM modules WHERE id = ?", (module_id,)).fetchone()
    if module is None:
        abort(404)

    questions = db.execute(
        "SELECT * FROM quiz_questions WHERE module_id = ? ORDER BY id ASC",
        (module_id,),
    ).fetchall()
    if not questions:
        flash("No quiz questions found for this module yet.", "warning")
        return redirect(url_for("module_detail", module_id=module_id))

    score = 0
    total = len(questions)
    breakdown = []
    for q in questions:
        chosen = request.form.get(f"question_{q['id']}", "").strip().upper()
        is_correct = chosen == q["correct_option"]
        if is_correct:
            score += 1
        breakdown.append(
            {
                "question": q,
                "chosen": chosen,
                "is_correct": is_correct,
            }
        )

    percentage = round((score / total) * 100, 1) if total > 0 else 0.0
    saved_to_db = False

    user_id = session.get("user_id")
    if user_id:
        db.execute(
            """
            INSERT INTO quiz_attempts (user_id, module_id, score, total_questions, percentage)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, module_id, score, total, percentage),
        )
        db.commit()
        saved_to_db = True

    recent_attempts = []
    if user_id:
        recent_attempts = db.execute(
            """
            SELECT * FROM quiz_attempts
            WHERE user_id = ? AND module_id = ?
            ORDER BY attempted_at DESC
            LIMIT 5
            """,
            (user_id, module_id),
        ).fetchall()

    quiz_result = {
        "score": score,
        "total": total,
        "percentage": percentage,
        "breakdown": breakdown,
        "saved_to_db": saved_to_db,
    }
    return render_template(
        "quiz.html",
        module=module,
        questions=questions,
        recent_attempts=recent_attempts,
        quiz_result=quiz_result,
    )


# ---------------------------------------------------------------------------
# Scam Awareness Simulator
# ---------------------------------------------------------------------------


@app.route("/simulator")
def scam_simulator():
    """Interactive Scam Awareness & Safe Payment Educational Simulator."""
    db = get_db()
    scenarios = db.execute(
        "SELECT * FROM simulator_scenarios ORDER BY sort_order ASC, id ASC"
    ).fetchall()
    return render_template("simulator.html", scenarios=scenarios)


@app.route("/simulator/check", methods=["POST"])
def simulator_check():
    """Verify user's Safe vs Scam answer for a simulator scenario and return localized explanation."""
    data = request.get_json(silent=True) or {}
    scenario_id = data.get("scenario_id")
    user_guess = str(data.get("guess", "")).strip().lower()
    if user_guess not in ("safe", "scam"):
        return jsonify({"error": "Invalid choice. Choose 'safe' or 'scam'."}), 400

    db = get_db()
    sc = db.execute(
        "SELECT * FROM simulator_scenarios WHERE id = ?", (scenario_id,)
    ).fetchone()
    if sc is None:
        return jsonify({"error": "Simulation scenario not found."}), 404

    lang = current_lang()
    actual_label = "scam" if sc["is_scam"] == 1 else "safe"
    is_correct = user_guess == actual_label

    return jsonify(
        {
            "is_correct": is_correct,
            "actual": actual_label,
            "warning_signs": localized(sc, "warning_signs", lang),
            "explanation": localized(sc, "explanation", lang),
        }
    )


# ---------------------------------------------------------------------------
# User Progress (Learner Scoped)
# ---------------------------------------------------------------------------


@app.route("/progress")
@login_required
def progress_page():
    """Show the logged-in user's completed lessons, module progress, and quiz scores."""
    db = get_db()
    user_id = session["user_id"]

    module_cards = _build_module_progress(db, user_id)
    total_lessons = sum(c["total_lessons"] for c in module_cards)
    completed_count = sum(c["completed_lessons"] for c in module_cards)
    overall_pct = round((completed_count / total_lessons) * 100) if total_lessons else 0

    completed_modules = [
        c for c in module_cards if c["total_lessons"] > 0 and c["completed_lessons"] >= c["total_lessons"]
    ]
    remaining_modules = [
        c for c in module_cards if c["total_lessons"] == 0 or c["completed_lessons"] < c["total_lessons"]
    ]

    completed_lessons = db.execute(
        """
        SELECT l.*, m.title AS module_title, m.title_kn AS module_title_kn,
               m.title_hi AS module_title_hi, up.completed_at
        FROM user_progress up
        JOIN lessons l ON l.id = up.lesson_id
        JOIN modules m ON m.id = l.module_id
        WHERE up.user_id = ? AND up.completed = 1
        ORDER BY up.completed_at DESC
        """,
        (user_id,),
    ).fetchall()

    quiz_attempts = db.execute(
        """
        SELECT qa.*, m.title AS module_title, m.title_kn AS module_title_kn,
               m.title_hi AS module_title_hi
        FROM quiz_attempts qa
        JOIN modules m ON m.id = qa.module_id
        WHERE qa.user_id = ?
        ORDER BY qa.attempted_at DESC
        """,
        (user_id,),
    ).fetchall()

    return render_template(
        "progress.html",
        module_cards=module_cards,
        total_lessons=total_lessons,
        completed_count=completed_count,
        overall_pct=overall_pct,
        completed_modules=completed_modules,
        remaining_modules=remaining_modules,
        completed_lessons=completed_lessons,
        quiz_attempts=quiz_attempts,
    )


# ---------------------------------------------------------------------------
# Admin Dashboard & CRUD Routes
# ---------------------------------------------------------------------------


@app.route("/admin")
@admin_required
def admin_dashboard():
    """Admin console for managing modules, lessons, quizzes, and viewing learner progress."""
    db = get_db()

    modules = db.execute(
        """
        SELECT m.*, COUNT(DISTINCT l.id) AS lesson_count, COUNT(DISTINCT q.id) AS question_count
        FROM modules m
        LEFT JOIN lessons l ON l.module_id = m.id
        LEFT JOIN quiz_questions q ON q.module_id = m.id
        GROUP BY m.id
        ORDER BY m.sort_order ASC, m.id ASC
        """
    ).fetchall()

    lessons = db.execute(
        """
        SELECT l.*, m.title AS module_title, COUNT(s.id) AS step_count
        FROM lessons l
        JOIN modules m ON m.id = l.module_id
        LEFT JOIN lesson_steps s ON s.lesson_id = l.id
        GROUP BY l.id
        ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
        """
    ).fetchall()

    questions = db.execute(
        """
        SELECT q.*, m.title AS module_title
        FROM quiz_questions q
        JOIN modules m ON m.id = q.module_id
        ORDER BY m.sort_order ASC, q.id ASC
        """
    ).fetchall()

    total_lesson_count = len(lessons)
    learners = db.execute(
        """
        SELECT u.id, u.full_name, u.username, u.email, u.role, u.preferred_language, u.created_at,
               COUNT(DISTINCT CASE WHEN up.completed = 1 THEN up.lesson_id END) AS completed_lessons,
               COUNT(DISTINCT qa.id) AS quiz_count,
               COALESCE(ROUND(AVG(qa.percentage), 1), 0) AS avg_quiz_pct
        FROM users u
        LEFT JOIN user_progress up ON up.user_id = u.id
        LEFT JOIN quiz_attempts qa ON qa.user_id = u.id
        WHERE u.role = 'learner'
        GROUP BY u.id
        ORDER BY u.created_at DESC
        """
    ).fetchall()

    stats = {
        "learners": len(learners),
        "modules": len(modules),
        "lessons": len(lessons),
        "questions": len(questions),
    }

    return render_template(
        "admin.html",
        modules=modules,
        lessons=lessons,
        questions=questions,
        learners=learners,
        total_lesson_count=total_lesson_count,
        stats=stats,
        edit_lesson=None,
        edit_steps=[],
        edit_question=None,
    )


@app.route("/admin/module/add", methods=["POST"])
@admin_required
def admin_add_module():
    """Create a new learning module."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    title_kn = request.form.get("title_kn", "").strip()
    title_hi = request.form.get("title_hi", "").strip()
    description_kn = request.form.get("description_kn", "").strip()
    description_hi = request.form.get("description_hi", "").strip()
    icon = request.form.get("icon", "bi-book").strip() or "bi-book"
    accent_color = request.form.get("accent_color", "soft-blue").strip() or "soft-blue"
    sort_order_raw = request.form.get("sort_order", "6").strip()

    if len(title) < 3 or len(description) < 10:
        flash("Module title (min 3 chars) and description (min 10 chars) are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        sort_order = max(1, int(sort_order_raw))
    except ValueError:
        sort_order = 6

    db = get_db()
    base_code = slugify_code(title, "module")
    code = base_code
    counter = 2
    while db.execute("SELECT 1 FROM modules WHERE code = ?", (code,)).fetchone():
        code = f"{base_code}-{counter}"
        counter += 1

    db.execute(
        """
        INSERT INTO modules (
            code, title, title_kn, title_hi,
            description, description_kn, description_hi,
            icon, accent_color, sort_order
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            code,
            title,
            title_kn,
            title_hi,
            description,
            description_kn,
            description_hi,
            icon,
            accent_color,
            sort_order,
        ),
    )
    db.commit()
    flash(f"Added new learning module: {title}", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/lesson/add", methods=["POST"])
@admin_required
def admin_add_lesson():
    """Add a new lesson and its numbered steps."""
    module_id_raw = request.form.get("module_id", "")
    title = request.form.get("title", "").strip()
    introduction = request.form.get("introduction", "").strip()
    title_kn = request.form.get("title_kn", "").strip()
    title_hi = request.form.get("title_hi", "").strip()
    introduction_kn = request.form.get("introduction_kn", "").strip()
    introduction_hi = request.form.get("introduction_hi", "").strip()
    practice_activity = request.form.get("practice_activity", "").strip()
    illustration_key = request.form.get("illustration_key", "smartphone").strip() or "smartphone"
    estimated_raw = request.form.get("estimated_minutes", "5").strip()
    steps_text = request.form.get("steps_text", "").strip()

    try:
        module_id = int(module_id_raw)
        estimated_minutes = max(1, min(60, int(estimated_raw)))
    except ValueError:
        flash("Please choose a valid module and estimated time.", "danger")
        return redirect(url_for("admin_dashboard"))

    if len(title) < 3 or len(introduction) < 10 or not steps_text:
        flash("Lesson title, introduction, and at least one numbered step are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    if not db.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone():
        flash("Selected module does not exist.", "danger")
        return redirect(url_for("admin_dashboard"))

    max_order_row = db.execute(
        "SELECT COALESCE(MAX(sort_order), 0) FROM lessons WHERE module_id = ?",
        (module_id,),
    ).fetchone()
    next_order = (max_order_row[0] or 0) + 1

    base_code = slugify_code(title, "lesson")
    code = base_code
    counter = 2
    while db.execute("SELECT 1 FROM lessons WHERE code = ?", (code,)).fetchone():
        code = f"{base_code}-{counter}"
        counter += 1

    cur = db.execute(
        """
        INSERT INTO lessons (
            module_id, code, title, title_kn, title_hi,
            introduction, introduction_kn, introduction_hi,
            estimated_minutes, illustration_key, practice_activity, sort_order
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            module_id,
            code,
            title,
            title_kn,
            title_hi,
            introduction,
            introduction_kn,
            introduction_hi,
            estimated_minutes,
            illustration_key,
            practice_activity or "Review each step slowly and practice once on your phone.",
            next_order,
        ),
    )
    lesson_id = cur.lastrowid

    step_lines = [line.strip() for line in steps_text.splitlines() if line.strip()]
    for idx, line in enumerate(step_lines, start=1):
        db.execute(
            """
            INSERT INTO lesson_steps (lesson_id, step_number, instruction)
            VALUES (?, ?, ?)
            """,
            (lesson_id, idx, line),
        )

    db.commit()
    flash(f"Lesson '{title}' created with {len(step_lines)} steps.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/lesson/<int:lesson_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_lesson(lesson_id: int):
    """Edit an existing lesson and its numbered steps."""
    db = get_db()
    lesson = db.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        abort(404)

    if request.method == "POST":
        module_id_raw = request.form.get("module_id", "")
        title = request.form.get("title", "").strip()
        title_kn = request.form.get("title_kn", "").strip()
        title_hi = request.form.get("title_hi", "").strip()
        introduction = request.form.get("introduction", "").strip()
        introduction_kn = request.form.get("introduction_kn", "").strip()
        introduction_hi = request.form.get("introduction_hi", "").strip()
        practice_activity = request.form.get("practice_activity", "").strip()
        illustration_key = request.form.get("illustration_key", "smartphone").strip() or "smartphone"
        estimated_raw = request.form.get("estimated_minutes", "5").strip()
        steps_text = request.form.get("steps_text", "").strip()

        try:
            module_id = int(module_id_raw)
            estimated_minutes = max(1, min(60, int(estimated_raw)))
        except ValueError:
            flash("Invalid module or minutes value.", "danger")
            return redirect(url_for("admin_edit_lesson", lesson_id=lesson_id))

        if len(title) < 3 or len(introduction) < 10 or not steps_text:
            flash("Title, introduction, and at least one step are required.", "danger")
            return redirect(url_for("admin_edit_lesson", lesson_id=lesson_id))

        db.execute(
            """
            UPDATE lessons
            SET module_id = ?, title = ?, title_kn = ?, title_hi = ?,
                introduction = ?, introduction_kn = ?, introduction_hi = ?,
                estimated_minutes = ?, illustration_key = ?, practice_activity = ?
            WHERE id = ?
            """,
            (
                module_id,
                title,
                title_kn,
                title_hi,
                introduction,
                introduction_kn,
                introduction_hi,
                estimated_minutes,
                illustration_key,
                practice_activity,
                lesson_id,
            ),
        )
        db.execute("DELETE FROM lesson_steps WHERE lesson_id = ?", (lesson_id,))
        step_lines = [line.strip() for line in steps_text.splitlines() if line.strip()]
        for idx, line in enumerate(step_lines, start=1):
            db.execute(
                "INSERT INTO lesson_steps (lesson_id, step_number, instruction) VALUES (?, ?, ?)",
                (lesson_id, idx, line),
            )
        db.commit()
        flash(f"Updated lesson '{title}'.", "success")
        return redirect(url_for("admin_dashboard"))

    # Render admin dashboard pre-populated with edit_lesson
    modules = db.execute(
        """
        SELECT m.*, COUNT(DISTINCT l.id) AS lesson_count, COUNT(DISTINCT q.id) AS question_count
        FROM modules m
        LEFT JOIN lessons l ON l.module_id = m.id
        LEFT JOIN quiz_questions q ON q.module_id = m.id
        GROUP BY m.id
        ORDER BY m.sort_order ASC, m.id ASC
        """
    ).fetchall()
    lessons = db.execute(
        """
        SELECT l.*, m.title AS module_title, COUNT(s.id) AS step_count
        FROM lessons l
        JOIN modules m ON m.id = l.module_id
        LEFT JOIN lesson_steps s ON s.lesson_id = l.id
        GROUP BY l.id
        ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
        """
    ).fetchall()
    questions = db.execute(
        """
        SELECT q.*, m.title AS module_title
        FROM quiz_questions q
        JOIN modules m ON m.id = q.module_id
        ORDER BY m.sort_order ASC, q.id ASC
        """
    ).fetchall()
    learners = db.execute(
        """
        SELECT u.id, u.full_name, u.username, u.email, u.role, u.preferred_language, u.created_at,
               COUNT(DISTINCT CASE WHEN up.completed = 1 THEN up.lesson_id END) AS completed_lessons,
               COUNT(DISTINCT qa.id) AS quiz_count,
               COALESCE(ROUND(AVG(qa.percentage), 1), 0) AS avg_quiz_pct
        FROM users u
        LEFT JOIN user_progress up ON up.user_id = u.id
        LEFT JOIN quiz_attempts qa ON qa.user_id = u.id
        WHERE u.role = 'learner'
        GROUP BY u.id
        ORDER BY u.created_at DESC
        """
    ).fetchall()
    edit_steps = db.execute(
        "SELECT * FROM lesson_steps WHERE lesson_id = ? ORDER BY step_number ASC",
        (lesson_id,),
    ).fetchall()

    return render_template(
        "admin.html",
        modules=modules,
        lessons=lessons,
        questions=questions,
        learners=learners,
        total_lesson_count=len(lessons),
        stats={
            "learners": len(learners),
            "modules": len(modules),
            "lessons": len(lessons),
            "questions": len(questions),
        },
        edit_lesson=lesson,
        edit_steps=edit_steps,
        edit_question=None,
    )


@app.route("/admin/lesson/<int:lesson_id>/delete", methods=["POST"])
@admin_required
def admin_delete_lesson(lesson_id: int):
    """Delete a lesson and cascade its steps and progress."""
    db = get_db()
    lesson = db.execute("SELECT title FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        abort(404)
    db.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))
    db.commit()
    flash(f"Deleted lesson '{lesson['title']}'.", "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/question/add", methods=["POST"])
@admin_required
def admin_add_question():
    """Add a new multiple-choice quiz question to a module."""
    module_id_raw = request.form.get("module_id", "")
    question_text = request.form.get("question_text", "").strip()
    option_a = request.form.get("option_a", "").strip()
    option_b = request.form.get("option_b", "").strip()
    option_c = request.form.get("option_c", "").strip()
    option_d = request.form.get("option_d", "").strip()
    correct_option = request.form.get("correct_option", "").strip().upper()
    explanation = request.form.get("explanation", "").strip()

    try:
        module_id = int(module_id_raw)
    except ValueError:
        flash("Please choose a valid module.", "danger")
        return redirect(url_for("admin_dashboard"))

    if (
        not question_text
        or not option_a
        or not option_b
        or not option_c
        or not option_d
        or correct_option not in ("A", "B", "C", "D")
        or not explanation
    ):
        flash("Please complete the question, all 4 options, correct answer, and explanation.", "danger")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    if not db.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone():
        flash("Selected module does not exist.", "danger")
        return redirect(url_for("admin_dashboard"))

    base_code = slugify_code(question_text, "q")
    code = f"q-{base_code}"
    counter = 2
    while db.execute("SELECT 1 FROM quiz_questions WHERE code = ?", (code,)).fetchone():
        code = f"q-{base_code}-{counter}"
        counter += 1

    db.execute(
        """
        INSERT INTO quiz_questions (
            module_id, code, question_text,
            option_a, option_b, option_c, option_d,
            correct_option, explanation
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            module_id,
            code,
            question_text,
            option_a,
            option_b,
            option_c,
            option_d,
            correct_option,
            explanation,
        ),
    )
    db.commit()
    flash("New quiz question added.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/question/<int:question_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_question(question_id: int):
    """Edit an existing quiz question."""
    db = get_db()
    question = db.execute("SELECT * FROM quiz_questions WHERE id = ?", (question_id,)).fetchone()
    if question is None:
        abort(404)

    if request.method == "POST":
        module_id_raw = request.form.get("module_id", "")
        question_text = request.form.get("question_text", "").strip()
        option_a = request.form.get("option_a", "").strip()
        option_b = request.form.get("option_b", "").strip()
        option_c = request.form.get("option_c", "").strip()
        option_d = request.form.get("option_d", "").strip()
        correct_option = request.form.get("correct_option", "").strip().upper()
        explanation = request.form.get("explanation", "").strip()

        try:
            module_id = int(module_id_raw)
        except ValueError:
            flash("Please choose a valid module.", "danger")
            return redirect(url_for("admin_edit_question", question_id=question_id))

        if (
            not question_text
            or not option_a
            or not option_b
            or not option_c
            or not option_d
            or correct_option not in ("A", "B", "C", "D")
            or not explanation
        ):
            flash("All question fields are required.", "danger")
            return redirect(url_for("admin_edit_question", question_id=question_id))

        db.execute(
            """
            UPDATE quiz_questions
            SET module_id = ?, question_text = ?, option_a = ?, option_b = ?,
                option_c = ?, option_d = ?, correct_option = ?, explanation = ?
            WHERE id = ?
            """,
            (
                module_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_option,
                explanation,
                question_id,
            ),
        )
        db.commit()
        flash("Quiz question updated.", "success")
        return redirect(url_for("admin_dashboard"))

    modules = db.execute(
        """
        SELECT m.*, COUNT(DISTINCT l.id) AS lesson_count, COUNT(DISTINCT q.id) AS question_count
        FROM modules m
        LEFT JOIN lessons l ON l.module_id = m.id
        LEFT JOIN quiz_questions q ON q.module_id = m.id
        GROUP BY m.id
        ORDER BY m.sort_order ASC, m.id ASC
        """
    ).fetchall()
    lessons = db.execute(
        """
        SELECT l.*, m.title AS module_title, COUNT(s.id) AS step_count
        FROM lessons l
        JOIN modules m ON m.id = l.module_id
        LEFT JOIN lesson_steps s ON s.lesson_id = l.id
        GROUP BY l.id
        ORDER BY m.sort_order ASC, l.sort_order ASC, l.id ASC
        """
    ).fetchall()
    questions = db.execute(
        """
        SELECT q.*, m.title AS module_title
        FROM quiz_questions q
        JOIN modules m ON m.id = q.module_id
        ORDER BY m.sort_order ASC, q.id ASC
        """
    ).fetchall()
    learners = db.execute(
        """
        SELECT u.id, u.full_name, u.username, u.email, u.role, u.preferred_language, u.created_at,
               COUNT(DISTINCT CASE WHEN up.completed = 1 THEN up.lesson_id END) AS completed_lessons,
               COUNT(DISTINCT qa.id) AS quiz_count,
               COALESCE(ROUND(AVG(qa.percentage), 1), 0) AS avg_quiz_pct
        FROM users u
        LEFT JOIN user_progress up ON up.user_id = u.id
        LEFT JOIN quiz_attempts qa ON qa.user_id = u.id
        WHERE u.role = 'learner'
        GROUP BY u.id
        ORDER BY u.created_at DESC
        """
    ).fetchall()

    return render_template(
        "admin.html",
        modules=modules,
        lessons=lessons,
        questions=questions,
        learners=learners,
        total_lesson_count=len(lessons),
        stats={
            "learners": len(learners),
            "modules": len(modules),
            "lessons": len(lessons),
            "questions": len(questions),
        },
        edit_lesson=None,
        edit_steps=[],
        edit_question=question,
    )


@app.route("/admin/question/<int:question_id>/delete", methods=["POST"])
@admin_required
def admin_delete_question(question_id: int):
    """Delete a quiz question."""
    db = get_db()
    q = db.execute("SELECT id FROM quiz_questions WHERE id = ?", (question_id,)).fetchone()
    if q is None:
        abort(404)
    db.execute("DELETE FROM quiz_questions WHERE id = ?", (question_id,))
    db.commit()
    flash("Quiz question deleted.", "info")
    return redirect(url_for("admin_dashboard"))


# ---------------------------------------------------------------------------
# Speech Synthesis (Kannada / Hindi / English) & AI Screen Reader Assistant
# ---------------------------------------------------------------------------

TTS_VOICES = {
    "en": "en-IN-NeerjaNeural",
    "kn": "kn-IN-SapnaNeural",
    "hi": "hi-IN-SwaraNeural",
    "ta": "ta-IN-PallaviNeural",
}


async def _edge_tts_generate(text: str, voice: str) -> bytes:
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate="-10%")
    chunks = []
    async for item in comm.stream():
        if item["type"] == "audio":
            chunks.append(item["data"])
    return b"".join(chunks)


@lru_cache(maxsize=128)
def _synthesize_tts_bytes(text: str, lang_code: str) -> bytes:
    """Synthesize MP3 speech using Edge Neural TTS with gTTS fallback."""
    voice = TTS_VOICES.get(lang_code, TTS_VOICES["en"])
    try:
        loop = asyncio.new_event_loop()
        try:
            audio = loop.run_until_complete(_edge_tts_generate(text, voice))
        finally:
            loop.close()
        if audio:
            return audio
    except Exception:
        pass

    from gtts import gTTS

    buf = io.BytesIO()
    gTTS(text=text, lang=lang_code if lang_code in ("en", "kn", "hi", "ta") else "en", slow=False).write_to_fp(buf)
    return buf.getvalue()


@app.route("/api/tts", methods=["POST"])
def api_tts():
    """Return MP3 audio for the requested text and language (en, kn, hi)."""
    data = request.get_json(silent=True) or {}
    text = re.sub(r"\s+", " ", str(data.get("text", ""))).strip()
    lang_code = str(data.get("lang") or current_lang()).lower()
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "en"

    if not text:
        return jsonify({"error": "No text provided for speech synthesis."}), 400

    # Keep single request bounded for fast response
    text = text[:2500]
    try:
        audio_bytes = _synthesize_tts_bytes(text, lang_code)
    except Exception as exc:
        return jsonify({"error": f"Speech synthesis unavailable: {exc}"}), 503

    return Response(
        audio_bytes,
        mimetype="audio/mpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.route("/api/assistant/ask", methods=["POST"])
def api_assistant_ask():
    """AI Screen Reader & Doubt Solver endpoint answering questions in EN/KN/HI."""
    data = request.get_json(silent=True) or {}
    question = str(data.get("question", "")).strip()
    lang_code = str(data.get("lang") or current_lang()).lower()
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "en"

    if not question:
        return jsonify({"error": "Please enter or speak a question first."}), 400

    context = {
        "lesson_id": data.get("lesson_id"),
        "module_id": data.get("module_id"),
        "page_type": str(data.get("page_type", "")),
        "page_snippet": str(data.get("page_snippet", ""))[:2000],
    }

    result = answer_user_question(get_db(), question, lang=lang_code, context=context)
    return jsonify(result)


# ---------------------------------------------------------------------------
# Waylo Interactive Red-Dot Guide & Windows Overlay Bridge
# ---------------------------------------------------------------------------


@app.route("/waylo")
def waylo_guide():
    """Interactive Waylo Sandbox, Ask Anything AI Planner, Live Vision, & Windows Bridge."""
    lang_code = current_lang()
    lesson_key = request.args.get("lesson", "").strip()
    query_param = request.args.get("q", "").strip()
    mode_param = request.args.get("mode", "sandbox").strip()

    all_lessons = get_all_waylo_lessons(lang_code)
    active_plan = None
    if query_param:
        active_plan = plan_task_steps(query_param, lang_code, db_conn=get_db())
    elif lesson_key:
        active_plan = get_waylo_lesson_by_key(lesson_key, lang_code)
    if active_plan is None:
        active_plan = all_lessons[0]

    return render_template(
        "waylo.html",
        waylo_lessons=all_lessons,
        initial_plan=active_plan,
        initial_query=query_param or active_plan["task"],
        initial_mode=mode_param,
        has_server_gemini=bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY")),
    )


@app.route("/api/waylo-plan", methods=["POST"])
@app.route("/api/waylo/plan", methods=["POST"])
def api_waylo_plan():
    """Generate (or return cached) bilingual Waylo step-by-step plan."""
    data = request.get_json(silent=True) or {}
    query = str(data.get("query") or "").strip()
    lang_code = str(data.get("lang") or data.get("language") or current_lang()).lower()
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "en"
    api_key = str(data.get("apiKey") or "").strip()

    if not query:
        return jsonify({"ok": False, "error": "Please enter or speak your question first."}), 400

    plan = plan_task_steps(query, lang_code, api_key, db_conn=get_db())
    return jsonify({"ok": True, "plan": plan})


@app.route("/api/waylo-vision", methods=["POST"])
@app.route("/api/waylo/vision", methods=["POST"])
def api_waylo_vision():
    """Analyze a shared Windows screen frame with cached element lookup + Gemini Vision fallback."""
    data = request.get_json(silent=True) or {}
    task = str(data.get("task") or "").strip()
    image_b64 = str(data.get("imageBase64") or "").strip()
    lang_code = str(data.get("lang") or data.get("language") or current_lang()).lower()
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "en"
    step_index = int(data.get("currentStepIndex") or 0)
    history = [str(h) for h in (data.get("history") or [])]
    api_key = str(data.get("apiKey") or "").strip()
    target_label = str(data.get("targetLabel") or data.get("target_label") or "").strip()
    app_name = str(data.get("appName") or "").strip()
    window_title = str(data.get("windowTitle") or "").strip()
    process_name = str(data.get("processName") or "").strip()
    visible_controls = data.get("visibleControls") if isinstance(data.get("visibleControls"), list) else []
    screen_width = int(data.get("screenWidth") or 1920)
    screen_height = int(data.get("screenHeight") or 1080)

    if not task:
        return jsonify({"ok": False, "error": "Please describe your task first."}), 400

    result = analyze_screen_frame(
        task,
        image_b64,
        lang_code,
        step_index,
        history,
        api_key,
        target_label=target_label,
        app_name=app_name,
        window_title=window_title,
        process_name=process_name,
        visible_controls=visible_controls,
        screen_width=screen_width,
        screen_height=screen_height,
        db_conn=get_db(),
    )
    return jsonify({"ok": True, "result": result})


@app.route("/api/waylo-feedback", methods=["POST"])
def api_waylo_feedback():
    """Store self-corrected element coordinates/UI names when the user advances via an alternate spot."""
    data = request.get_json(silent=True) or {}
    target_label = str(data.get("targetLabel") or "").strip()
    app_name = str(data.get("appName") or "").strip()
    x_pct = float(data.get("x") or 50.0)
    y_pct = float(data.get("y") or 50.0)
    uia_names = [str(n) for n in (data.get("uiaNames") or []) if n]

    ok = record_self_correction(
        get_db(), target_label, x_pct, y_pct, app_name=app_name, uia_names=uia_names
    )
    return jsonify({"ok": ok})


@app.route("/api/waylo-element", methods=["GET"])
def api_waylo_element():
    """Look up previously cached/self-corrected coordinates for a UI element."""
    target_label = request.args.get("targetLabel", "").strip()
    app_name = request.args.get("appName", "").strip()
    cached = lookup_cached_element(get_db(), target_label, app_name)
    return jsonify({"ok": True, "cached": cached})


# ---------------------------------------------------------------------------
# Friendly Error Handlers
# ---------------------------------------------------------------------------


@app.errorhandler(403)
def forbidden(_err):
    return (
        render_template(
            "error.html",
            code=403,
            title="Access Restricted",
            message="This page is only for portal administrators. Please return to your learning dashboard.",
        ),
        403,
    )


@app.errorhandler(404)
def not_found(_err):
    return (
        render_template(
            "error.html",
            code=404,
            title="Page Not Found",
            message="We could not find the lesson or page you were looking for. Use the button below to go home safely.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_err):
    return (
        render_template(
            "error.html",
            code=500,
            title="Something Went Wrong",
            message="Something unexpected happened on our server. Please return home and try again.",
        ),
        500,
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="127.0.0.1", port=5000)
