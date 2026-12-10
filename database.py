"""SQLite database initialization, schema definition, and helper utilities."""

import os
import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DEFAULT_DB_PATH = INSTANCE_DIR / "digital_literacy.db"


def get_db_path() -> Path:
    """Return the configured SQLite database file path."""
    env_path = os.environ.get("DIGITAL_LITERACY_DB")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    target = Path(db_path) if db_path else get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'learner' CHECK (role IN ('learner', 'admin')),
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'kn', 'hi')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS modules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    title_kn TEXT DEFAULT '',
    title_hi TEXT DEFAULT '',
    description TEXT NOT NULL,
    description_kn TEXT DEFAULT '',
    description_hi TEXT DEFAULT '',
    icon TEXT NOT NULL DEFAULT 'bi-phone',
    accent_color TEXT NOT NULL DEFAULT 'soft-blue',
    sort_order INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module_id INTEGER NOT NULL,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    title_kn TEXT DEFAULT '',
    title_hi TEXT DEFAULT '',
    introduction TEXT NOT NULL,
    introduction_kn TEXT DEFAULT '',
    introduction_hi TEXT DEFAULT '',
    estimated_minutes INTEGER NOT NULL DEFAULT 5,
    illustration_key TEXT NOT NULL DEFAULT 'smartphone',
    practice_activity TEXT NOT NULL,
    practice_activity_kn TEXT DEFAULT '',
    practice_activity_hi TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (module_id) REFERENCES modules (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lesson_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL,
    step_number INTEGER NOT NULL,
    instruction TEXT NOT NULL,
    instruction_kn TEXT DEFAULT '',
    instruction_hi TEXT DEFAULT '',
    tip TEXT DEFAULT '',
    tip_kn TEXT DEFAULT '',
    tip_hi TEXT DEFAULT '',
    FOREIGN KEY (lesson_id) REFERENCES lessons (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quiz_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module_id INTEGER NOT NULL,
    code TEXT NOT NULL UNIQUE,
    question_text TEXT NOT NULL,
    question_text_kn TEXT DEFAULT '',
    question_text_hi TEXT DEFAULT '',
    option_a TEXT NOT NULL,
    option_a_kn TEXT DEFAULT '',
    option_a_hi TEXT DEFAULT '',
    option_b TEXT NOT NULL,
    option_b_kn TEXT DEFAULT '',
    option_b_hi TEXT DEFAULT '',
    option_c TEXT NOT NULL,
    option_c_kn TEXT DEFAULT '',
    option_c_hi TEXT DEFAULT '',
    option_d TEXT NOT NULL,
    option_d_kn TEXT DEFAULT '',
    option_d_hi TEXT DEFAULT '',
    correct_option TEXT NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
    explanation TEXT NOT NULL,
    explanation_kn TEXT DEFAULT '',
    explanation_hi TEXT DEFAULT '',
    FOREIGN KEY (module_id) REFERENCES modules (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    lesson_id INTEGER NOT NULL,
    completed INTEGER NOT NULL DEFAULT 1,
    completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, lesson_id),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (lesson_id) REFERENCES lessons (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    module_id INTEGER NOT NULL,
    score INTEGER NOT NULL,
    total_questions INTEGER NOT NULL,
    percentage REAL NOT NULL,
    attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (module_id) REFERENCES modules (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS simulator_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    channel TEXT NOT NULL,
    sender_label TEXT NOT NULL,
    message_text TEXT NOT NULL,
    message_text_kn TEXT DEFAULT '',
    message_text_hi TEXT DEFAULT '',
    is_scam INTEGER NOT NULL CHECK (is_scam IN (0, 1)),
    warning_signs TEXT NOT NULL,
    warning_signs_kn TEXT DEFAULT '',
    warning_signs_hi TEXT DEFAULT '',
    explanation TEXT NOT NULL,
    explanation_kn TEXT DEFAULT '',
    explanation_hi TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS waylo_plan_cache (
    cache_key TEXT PRIMARY KEY,
    query_text TEXT NOT NULL,
    lang TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'gemini',
    hit_count INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS waylo_element_cache (
    element_key TEXT PRIMARY KEY,
    app_name TEXT NOT NULL DEFAULT '',
    target_label TEXT NOT NULL,
    x_pct REAL NOT NULL,
    y_pct REAL NOT NULL,
    uia_names_json TEXT NOT NULL DEFAULT '[]',
    corrections_count INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Create tables if missing and optionally populate initial sample data."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        if seed:
            seed_initial_data(conn)
    finally:
        conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    """Populate default accounts, modules, lessons, quizzes, and simulator data if empty."""
    from seed_data import MODULES_DATA, LESSONS_DATA, QUIZ_QUESTIONS_DATA, SIMULATOR_SCENARIOS_DATA

    # Ensure default admin and sample learner exist if users table is empty
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        conn.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, role, preferred_language)
            VALUES (?, ?, ?, ?, 'admin', 'en')
            """,
            (
                "Portal Administrator",
                "admin",
                "admin@digitalliteracy.local",
                generate_password_hash("Admin@2026!"),
            ),
        )
        conn.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, role, preferred_language)
            VALUES (?, ?, ?, ?, 'learner', 'en')
            """,
            (
                "Ramesh Rao",
                "learner",
                "learner@digitalliteracy.local",
                generate_password_hash("Learn@123"),
            ),
        )

    module_count = conn.execute("SELECT COUNT(*) FROM modules").fetchone()[0]
    if module_count == 0:
        module_id_map: dict[str, int] = {}
        for mod in MODULES_DATA:
            cur = conn.execute(
                """
                INSERT INTO modules (
                    code, title, title_kn, title_hi,
                    description, description_kn, description_hi,
                    icon, accent_color, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mod["code"],
                    mod["title"],
                    mod.get("title_kn", ""),
                    mod.get("title_hi", ""),
                    mod["description"],
                    mod.get("description_kn", ""),
                    mod.get("description_hi", ""),
                    mod.get("icon", "bi-phone"),
                    mod.get("accent_color", "soft-blue"),
                    mod.get("sort_order", 1),
                ),
            )
            module_id_map[mod["code"]] = cur.lastrowid

        for lesson in LESSONS_DATA:
            mod_id = module_id_map[lesson["module_code"]]
            cur = conn.execute(
                """
                INSERT INTO lessons (
                    module_id, code, title, title_kn, title_hi,
                    introduction, introduction_kn, introduction_hi,
                    estimated_minutes, illustration_key,
                    practice_activity, practice_activity_kn, practice_activity_hi,
                    sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mod_id,
                    lesson["code"],
                    lesson["title"],
                    lesson.get("title_kn", ""),
                    lesson.get("title_hi", ""),
                    lesson["introduction"],
                    lesson.get("introduction_kn", ""),
                    lesson.get("introduction_hi", ""),
                    lesson.get("estimated_minutes", 5),
                    lesson.get("illustration_key", "smartphone"),
                    lesson["practice_activity"],
                    lesson.get("practice_activity_kn", ""),
                    lesson.get("practice_activity_hi", ""),
                    lesson.get("sort_order", 1),
                ),
            )
            lesson_id = cur.lastrowid
            for idx, step in enumerate(lesson["steps"], start=1):
                conn.execute(
                    """
                    INSERT INTO lesson_steps (
                        lesson_id, step_number,
                        instruction, instruction_kn, instruction_hi,
                        tip, tip_kn, tip_hi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lesson_id,
                        idx,
                        step["instruction"],
                        step.get("instruction_kn", ""),
                        step.get("instruction_hi", ""),
                        step.get("tip", ""),
                        step.get("tip_kn", ""),
                        step.get("tip_hi", ""),
                    ),
                )

        for q in QUIZ_QUESTIONS_DATA:
            mod_id = module_id_map[q["module_code"]]
            conn.execute(
                """
                INSERT INTO quiz_questions (
                    module_id, code,
                    question_text, question_text_kn, question_text_hi,
                    option_a, option_a_kn, option_a_hi,
                    option_b, option_b_kn, option_b_hi,
                    option_c, option_c_kn, option_c_hi,
                    option_d, option_d_kn, option_d_hi,
                    correct_option,
                    explanation, explanation_kn, explanation_hi
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mod_id,
                    q["code"],
                    q["question_text"],
                    q.get("question_text_kn", ""),
                    q.get("question_text_hi", ""),
                    q["option_a"],
                    q.get("option_a_kn", ""),
                    q.get("option_a_hi", ""),
                    q["option_b"],
                    q.get("option_b_kn", ""),
                    q.get("option_b_hi", ""),
                    q["option_c"],
                    q.get("option_c_kn", ""),
                    q.get("option_c_hi", ""),
                    q["option_d"],
                    q.get("option_d_kn", ""),
                    q.get("option_d_hi", ""),
                    q["correct_option"],
                    q["explanation"],
                    q.get("explanation_kn", ""),
                    q.get("explanation_hi", ""),
                ),
            )

    sim_count = conn.execute("SELECT COUNT(*) FROM simulator_scenarios").fetchone()[0]
    if sim_count == 0:
        for idx, sc in enumerate(SIMULATOR_SCENARIOS_DATA, start=1):
            conn.execute(
                """
                INSERT INTO simulator_scenarios (
                    code, channel, sender_label,
                    message_text, message_text_kn, message_text_hi,
                    is_scam,
                    warning_signs, warning_signs_kn, warning_signs_hi,
                    explanation, explanation_kn, explanation_hi,
                    sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sc["code"],
                    sc["channel"],
                    sc["sender_label"],
                    sc["message_text"],
                    sc.get("message_text_kn", ""),
                    sc.get("message_text_hi", ""),
                    1 if sc["is_scam"] else 0,
                    sc["warning_signs"],
                    sc.get("warning_signs_kn", ""),
                    sc.get("warning_signs_hi", ""),
                    sc["explanation"],
                    sc.get("explanation_kn", ""),
                    sc.get("explanation_hi", ""),
                    idx,
                ),
            )

    conn.commit()


def localized(row: sqlite3.Row | dict, field: str, lang: str) -> str:
    """Return localized field value with graceful fallback to English."""
    if lang in ("kn", "hi"):
        val = row[f"{field}_{lang}"] if f"{field}_{lang}" in row.keys() else ""
        if val and str(val).strip():
            return str(val)
    return str(row[field])


if __name__ == "__main__":
    init_db()
    print(f"Database initialized successfully at {get_db_path()}")
