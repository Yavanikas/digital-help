"""Context-aware multilingual AI Screen Reader & Doubt Assistant."""

import re
import sqlite3
from database import localized


# Curated multilingual knowledge topics for instant, accurate elder-friendly answers
FAQ_TOPICS = [
    {
        "lesson_code": "os-otp-scams",
        "keywords": [
            "otp", "one time password", "code", "share otp", "bank call",
            "ಓಟಿಪಿ", "ಒಟಿಪಿ", "ಕೋಡ್", "ओटीपी", "ओ टी पी", "कोड",
        ],
        "answer": {
            "en": (
                "An OTP (One-Time Password) is a secret 4- or 6-digit number sent to your phone when money is about to leave your account. "
                "NEVER share your OTP with anyone on a phone call or message — not even if someone claims to be from your bank, police, or courier. "
                "You never need an OTP to receive money, a prize, or a refund."
            ),
            "kn": (
                "OTP ಎಂದರೆ ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಖಾತೆಯಿಂದ ಹಣ ಕಡಿತವಾಗುವಾಗ ಬರುವ 4 ಅಥವಾ 6 ಅಂಕಿಯ ರಹಸ್ಯ ಸಂಖ್ಯೆ. "
                "ಫೋನ್ ಕರೆ ಅಥವಾ ಸಂದೇಶದಲ್ಲಿ ಬ್ಯಾಂಕ್ ಅಥವಾ ಪೊಲೀಸ್ ಎಂದು ಹೇಳಿದರೂ ನಿಮ್ಮ OTP ಅನ್ನು ಯಾರಿಗೂ ಹೇಳಬೇಡಿ. "
                "ಹಣ ಪಡೆಯಲು ಅಥವಾ ಮರುಪಾವತಿಗೆ ಎಂದಿಗೂ OTP ಬೇಕಾಗಿಲ್ಲ."
            ),
            "hi": (
                "OTP एक 4 या 6 अंकों की गुप्त संख्या है जो खाते से पैसे निकलते समय आपके फोन पर आती है। "
                "फोन कॉल या संदेश पर कभी किसी को अपना OTP न बताएँ — चाहे कोई खुद को बैंक या पुलिस अधिकारी ही क्यों न कहे। "
                "पैसे या रिफंड पाने के लिए कभी OTP नहीं बताना होता।"
            ),
        },
    },
    {
        "lesson_code": "os-fake-payments",
        "keywords": [
            "upi", "pin", "receive money", "qr code", "collect request", "paytm", "gpay", "phonepe",
            "ಯುಪಿಐ", "ಪಿನ್", "ಹಣ ಪಡೆಯಲು", "ಕ್ಯೂಆರ್", "यूपीआई", "पिन", "पैसे लेने", "क्यूआर",
        ],
        "answer": {
            "en": (
                "Golden rule for UPI: You NEVER enter your UPI PIN or scan a QR code to RECEIVE money. "
                "Entering your PIN ALWAYS sends money OUT of your bank account. If a stranger asks you to tap 'Pay' or enter your PIN to get a refund or advance, tap 'Decline' immediately."
            ),
            "kn": (
                "UPI ಸುವರ್ಣ ನಿಯಮ: ಹಣ ಪಡೆಯಲು (Receive) ಎಂದಿಗೂ UPI PIN ಹಾಕಬೇಕಾಗಿಲ್ಲ ಅಥವಾ QR ಕೋಡ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಬೇಕಾಗಿಲ್ಲ. "
                "PIN ಹಾಕಿದರೆ ಹಣ ನಿಮ್ಮ ಖಾತೆಯಿಂದ ಹೊರಗೆ ಹೋಗುತ್ತದೆ. ಹಣ ಬರಲು PIN ಕೇಳಿದರೆ ತಕ್ಷಣ 'Decline' ಒತ್ತಿ."
            ),
            "hi": (
                "UPI का सुनहरा नियम: पैसे लेने के लिए कभी भी UPI पिन नहीं डालना होता और न ही QR कोड स्कैन करना होता है। "
                "पिन डालने से हमेशा आपके खाते से पैसे कटते हैं। कोई रिफंड या एडवांस के नाम पर पिन डालने को कहे तो तुरंत 'Decline' दबाएँ।"
            ),
        },
    },
    {
        "lesson_code": "os-suspicious-links",
        "keywords": [
            "scam", "fraud", "fake", "link", "lottery", "prize", "electricity", "kyc", "digital arrest", "anydesk", "police",
            "ವಂಚನೆ", "ನಕಲಿ", "ಸ್ಕ್ಯಾಮ್", "ಲಿಂಕ್", "ಲಾಟರಿ", "ವಿದ್ಯುತ್", "ಕೆವೈಸಿ",
            "धोखाधड़ी", "नकली", "स्कैम", "लिंक", "लॉटरी", "बिजली", "केवाईसी",
        ],
        "answer": {
            "en": (
                "To spot a scam: 1) Check if the message creates fear or urgency (like 'electricity cut tonight' or 'account blocked'). "
                "2) Check for unknown mobile numbers or strange short links like bit.ly. "
                "3) Never install apps like AnyDesk on a stranger's request, and never share OTPs or PINs. When unsure, pause and ask a trusted family member."
            ),
            "kn": (
                "ವಂಚನೆಯನ್ನು ಗುರುತಿಸುವುದು ಹೇಗೆ: 1) 'ಇಂದೇ ಕರೆಂಟ್ ಕಟ್' ಅಥವಾ 'ಖಾತೆ ಬ್ಲಾಕ್' ಎಂಬ ಭಯ ಹುಟ್ಟಿಸುವ ಸಂದೇಶಗಳನ್ನು ನಂಬಬೇಡಿ. "
                "2) ಅಪರಿಚಿತ 10 ಅಂಕಿಯ ಸಂಖ್ಯೆ ಅಥವಾ bit.ly ನಂತಹ ಲಿಂಕ್ ಒತ್ತಬೇಡಿ. "
                "3) ಅಪರಿಚಿತರು ಹೇಳಿದ AnyDesk ಆಪ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಬೇಡಿ ಮತ್ತು OTP/PIN ಹಂಚಿಕೊಳ್ಳಬೇಡಿ."
            ),
            "hi": (
                "धोखाधड़ी पहचानने के 3 आसान तरीके: 1) 'आज रात बिजली कटेगी' या 'खाता बंद होगा' जैसे डराने वाले संदेशों से घबराएँ नहीं। "
                "2) अनजान मोबाइल नंबर या bit.ly जैसे अजीब लिंक पर क्लिक न करें। "
                "3) किसी के कहने पर AnyDesk जैसा ऐप डाउनलोड न करें और कभी OTP/PIN न बताएँ।"
            ),
        },
    },
    {
        "lesson_code": "sb-wifi",
        "keywords": [
            "wifi", "wi-fi", "internet", "connect", "network",
            "ವೈ-ಫೈ", "ವೈಫೈ", "ಇಂಟರ್ನೆಟ್", "वाई-फाई", "वाईफाई", "इंटरनेट",
        ],
        "answer": {
            "en": (
                "To connect to Wi-Fi: Tap the Settings (gear icon) -> tap Wi-Fi -> turn the switch ON -> tap your home Wi-Fi name -> type the password carefully and tap Connect."
            ),
            "kn": (
                "ವೈ-ಫೈ ಸಂಪರ್ಕಿಸಲು: Settings (ಗೇರ್ ಚಿಹ್ನೆ) ತೆರೆಯಿರಿ -> Wi-Fi ಮೇಲೆ ಟ್ಯಾಪ್ ಮಾಡಿ -> ಸ್ವಿಚ್ ON ಮಾಡಿ -> ನಿಮ್ಮ ಮನೆಯ ವೈ-ಫೈ ಹೆಸರನ್ನು ಆರಿಸಿ ಪಾಸ್‌ವರ್ಡ್ ಹಾಕಿ Connect ಒತ್ತಿ."
            ),
            "hi": (
                "वाई-फाई से जुड़ने के लिए: Settings (चकरी आइकन) खोलें -> Wi-Fi पर टैप करें -> स्विच ON करें -> अपने घर के वाई-फाई का नाम चुनकर पासवर्ड डालें और Connect दबाएँ।"
            ),
        },
    },
    {
        "lesson_code": "sb-basic-settings",
        "keywords": [
            "text size", "bigger", "font", "zoom", "contrast", "read aloud", "voice", "accessibility", "small text",
            "ಅಕ್ಷರ", "ದೊಡ್ಡ", "ಗಾತ್ರ", "ಧ್ವನಿ", "ಕಾಂಟ್ರಾಸ್ಟ್",
            "अक्षर", "बड़े", "आकार", "आवाज़", "हाई कॉन्ट्रास्ट",
        ],
        "answer": {
            "en": (
                "Right at the top bar of this website, tap 'A+ Larger Text' as many times as you like to make letters bigger, 'High Contrast' for dark-background high-visibility mode, or 'Read Aloud' to listen to the page. "
                "On your own phone, open Settings -> Display -> Font Size to make phone letters bigger too."
            ),
            "kn": (
                "ಈ ವೆಬ್‌ಸೈಟ್‌ನ ಮೇಲ್ಭಾಗದಲ್ಲಿರುವ 'A+ ದೊಡ್ಡ ಅಕ್ಷರ' ಬಟನ್ ಒತ್ತಿ ಅಕ್ಷರಗಳನ್ನು ದೊಡ್ಡದಾಗಿಸಬಹುದು, 'ಹೈ ಕಾಂಟ್ರಾಸ್ಟ್' ಬಟನ್ ಬಳಸಬಹುದು ಮತ್ತು 'ಜೋರಾಗಿ ಓದಿ' ಮೂಲಕ ಕೇಳಬಹುದು. "
                "ನಿಮ್ಮ ಫೋನ್‌ನಲ್ಲಿಯೂ Settings -> Display -> Font Size ನಲ್ಲಿ ಅಕ್ಷರಗಳನ್ನು ದೊಡ್ಡದಾಗಿಸಬಹುದು."
            ),
            "hi": (
                "इस वेबसाइट के सबसे ऊपर दिए 'A+ बड़े अक्षर' बटन से आप अक्षर बड़े कर सकते हैं, 'हाई कॉन्ट्रास्ट' चालू कर सकते हैं और 'बोलकर सुनाएँ' से पूरा पेज सुन सकते हैं। "
                "अपने फोन में भी Settings -> Display -> Font Size से अक्षर बड़े किए जा सकते हैं।"
            ),
        },
    },
    {
        "lesson_code": "cm-whatsapp",
        "keywords": [
            "whatsapp", "voice message", "blue tick", "video call", "photo", "send photo",
            "ವಾಟ್ಸಾಪ್", "ಧ್ವನಿ ಸಂದೇಶ", "ಫೋಟೋ", "ವೀಡಿಯೊ ಕರೆ",
            "व्हाट्सऐप", "वॉयस मैसेज", "फोटो", "वीडियो कॉल",
        ],
        "answer": {
            "en": (
                "On WhatsApp: Open a family chat, tap the camera icon at the top right for a video call, or press and HOLD the green Microphone icon at the bottom right while speaking to send a voice note. "
                "To send a photo, tap the paperclip or '+' icon and pick Gallery."
            ),
            "kn": (
                "ವಾಟ್ಸಾಪ್‌ನಲ್ಲಿ: ಕುಟುಂಬದವರ ಚಾಟ್ ತೆರೆಯಿರಿ. ವೀಡಿಯೊ ಕರೆಗೆ ಮೇಲಿನ ಕ್ಯಾಮೆರಾ ಚಿಹ್ನೆ ಒತ್ತಿ. ಧ್ವನಿ ಸಂದೇಶ ಕಳುಹಿಸಲು ಕೆಳಗಿನ ಹಸಿರು ಮೈಕ್ರೋಫೋನ್ ಬಟನ್ ಅನ್ನು ಒತ್ತಿ ಹಿಡಿದು ಮಾತನಾಡಿ. "
                "ಫೋಟೋ ಕಳುಹಿಸಲು ಪೇಪರ್‌ಕ್ಲಿಪ್ ಚಿಹ್ನೆ ಒತ್ತಿ Gallery ಆರಿಸಿ."
            ),
            "hi": (
                "व्हाट्सऐप पर: परिवार की चैट खोलें। वीडियो कॉल के लिए ऊपर कैमरा आइकन दबाएँ। वॉयस मैसेज भेजने के लिए नीचे दाईं ओर हरे माइक बटन को दबाए रखकर बोलें और भेजने के लिए छोड़ दें। "
                "फोटो भेजने के लिए पेपरक्लिप आइकन से Gallery चुनें।"
            ),
        },
    },
    {
        "lesson_code": "ed-govt-sites",
        "keywords": [
            "government", "gov.in", "pension", "aadhaar", "ticket", "irctc", "maps", "google maps",
            "ಸರ್ಕಾರಿ", "ಪಿಂಚಣಿ", "ಆಧಾರ್", "ಟಿಕೆಟ್", "ಮ್ಯಾಪ್ಸ್",
            "सरकारी", "पेंशन", "आधार", "टिकट", "मैप्स",
        ],
        "answer": {
            "en": (
                "Real Indian government websites always end with '.gov.in' or '.nic.in' (for example, india.gov.in or uidai.gov.in). "
                "Avoid paying extra fees on random '.com' sites, and never upload Aadhaar photos to unknown websites. "
                "For directions, open Google Maps, search the place, tap Directions, and tap Start."
            ),
            "kn": (
                "ನಿಜವಾದ ಭಾರತೀಯ ಸರ್ಕಾರಿ ವೆಬ್‌ಸೈಟ್‌ಗಳು ಯಾವಾಗಲೂ '.gov.in' ಅಥವಾ '.nic.in' ನಿಂದ ಕೊನೆಗೊಳ್ಳುತ್ತವೆ (ಉದಾ: india.gov.in). "
                "ಅಪರಿಚಿತ '.com' ತಾಣಗಳಲ್ಲಿ ಹಣ ಕಟ್ಟಬೇಡಿ. ದಾರಿ ನೋಡಲು Google Maps ನಲ್ಲಿ ಸ್ಥಳ ಹುಡುಕಿ Directions -> Start ಒತ್ತಿ."
            ),
            "hi": (
                "असली भारतीय सरकारी वेबसाइट हमेशा '.gov.in' या '.nic.in' पर समाप्त होती हैं (जैसे india.gov.in)। "
                "अनजान '.com' वेबसाइटों पर अतिरिक्त फीस न भरें। रास्ता देखने के लिए Google Maps में जगह खोजकर Directions -> Start दबाएँ।"
            ),
        },
    },
]

SUMMARY_INTENT_WORDS = [
    "summarize", "summary", "this page", "this lesson", "explain this", "what is this",
    "help me", "doubt", "read", "screen", "current",
    "ಸಾರಾಂಶ", "ಈ ಪುಟ", "ಈ ಪಾಠ", "ವಿವರಿಸಿ", "ಸಹಾಯ", "ಅರ್ಥ", "ಓದು", "ಪರದೆ",
    "सारांश", "इस पेज", "यह पाठ", "समझाएँ", "समझाइए", "मदद", "पढ़ो", "स्क्रीन",
]


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[\w\u0C80-\u0CFF\u0900-\u097F]{2,}", text.lower()))


def answer_user_question(
    db: sqlite3.Connection,
    question: str,
    lang: str = "en",
    context: dict | None = None,
) -> dict:
    """Return a friendly, localized answer and optional related lesson based on context + SQLite."""
    if lang not in ("en", "kn", "hi"):
        lang = "en"
    context = context or {}
    q_clean = (question or "").strip()
    q_lower = q_clean.lower()

    lesson_id = context.get("lesson_id")
    module_id = context.get("module_id")
    page_type = context.get("page_type", "")
    page_snippet = (context.get("page_snippet") or "").strip()

    # 1. If the user asks to summarize/explain the current page, current lesson, or a specific step
    wants_summary = any(w in q_lower for w in SUMMARY_INTENT_WORDS)
    step_match = re.search(r"(?:step|ಹಂತ|चरण)\s*#?\s*(\d+)", q_lower)
    if lesson_id and step_match:
        step_num = int(step_match.group(1))
        step_row = db.execute(
            "SELECT * FROM lesson_steps WHERE lesson_id = ? AND step_number = ?",
            (lesson_id, step_num),
        ).fetchone()
        if step_row:
            inst = localized(step_row, "instruction", lang)
            tip = localized(step_row, "tip", lang)
            if lang == "kn":
                reply = f"ಹಂತ {step_num}: {inst}" + (f" ಸಲಹೆ: {tip}" if tip else "")
            elif lang == "hi":
                reply = f"चरण {step_num}: {inst}" + (f" सुझाव: {tip}" if tip else "")
            else:
                reply = f"Step {step_num}: {inst}" + (f" Helpful tip: {tip}" if tip else "")
            return {"answer": reply, "related_lesson": None}

    if lesson_id and (wants_summary or len(q_clean) < 12):
        lesson = db.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
        if lesson:
            steps = db.execute(
                "SELECT * FROM lesson_steps WHERE lesson_id = ? ORDER BY step_number ASC",
                (lesson_id,),
            ).fetchall()
            title = localized(lesson, "title", lang)
            intro = localized(lesson, "introduction", lang)
            step_lines = [
                f"{s['step_number']}. {localized(s, 'instruction', lang)}"
                for s in steps[:4]
            ]
            practice = localized(lesson, "practice_activity", lang)
            if lang == "kn":
                reply = (
                    f"ಈಗ ನೀವು '{title}' ಪಾಠವನ್ನು ನೋಡುತ್ತಿದ್ದೀರಿ. {intro} "
                    f"ಮುಖ್ಯ ಹಂತಗಳು: {' '.join(step_lines)} "
                    f"ಅಭ್ಯಾಸ: {practice}"
                )
            elif lang == "hi":
                reply = (
                    f"अभी आप '{title}' पाठ पढ़ रहे हैं। {intro} "
                    f"मुख्य चरण: {' '.join(step_lines)} "
                    f"अभ्यास: {practice}"
                )
            else:
                reply = (
                    f"You are viewing the lesson '{title}'. {intro} "
                    f"Here are the key steps: {' '.join(step_lines)} "
                    f"Practice tip: {practice}"
                )
            return {
                "answer": reply,
                "related_lesson": {"id": lesson["id"], "code": lesson["code"], "title": title},
            }

    if module_id and wants_summary:
        mod = db.execute("SELECT * FROM modules WHERE id = ?", (module_id,)).fetchone()
        if mod:
            lessons = db.execute(
                "SELECT id, title, title_kn, title_hi FROM lessons WHERE module_id = ? ORDER BY sort_order ASC",
                (module_id,),
            ).fetchall()
            mod_title = localized(mod, "title", lang)
            mod_desc = localized(mod, "description", lang)
            lesson_names = ", ".join(localized(l, "title", lang) for l in lessons)
            if lang == "kn":
                reply = f"ಇದು '{mod_title}' ವಿಭಾಗ. {mod_desc} ಇದರಲ್ಲಿರುವ ಪಾಠಗಳು: {lesson_names}."
            elif lang == "hi":
                reply = f"यह '{mod_title}' मॉड्यूल है। {mod_desc} इसमें शामिल पाठ हैं: {lesson_names}।"
            else:
                reply = f"This is the '{mod_title}' module. {mod_desc} Lessons inside this module: {lesson_names}."
            return {"answer": reply, "related_lesson": None}

    # 2. Check curated multilingual FAQ topics first
    best_faq = None
    best_faq_hits = 0
    for topic in FAQ_TOPICS:
        hits = sum(1 for kw in topic["keywords"] if kw in q_lower)
        if hits > best_faq_hits:
            best_faq_hits = hits
            best_faq = topic

    if best_faq and best_faq_hits > 0:
        rel = db.execute(
            "SELECT id, code, title, title_kn, title_hi FROM lessons WHERE code = ?",
            (best_faq["lesson_code"],),
        ).fetchone()
        rel_obj = {"id": rel["id"], "code": rel["code"], "title": localized(rel, "title", lang)} if rel else None
        return {
            "answer": best_faq["answer"][lang],
            "related_lesson": rel_obj,
        }

    # 3. Search across all SQLite lessons & steps in all 3 languages
    q_tokens = _tokenize(q_clean)
    if q_tokens:
        lessons = db.execute("SELECT * FROM lessons").fetchall()
        best_lesson = None
        best_score = 0
        for l in lessons:
            searchable = " ".join(
                str(l[col] or "")
                for col in (
                    "title", "title_kn", "title_hi",
                    "introduction", "introduction_kn", "introduction_hi",
                    "practice_activity", "practice_activity_kn", "practice_activity_hi",
                )
            )
            steps = db.execute(
                "SELECT instruction, instruction_kn, instruction_hi, tip FROM lesson_steps WHERE lesson_id = ?",
                (l["id"],),
            ).fetchall()
            for st in steps:
                searchable += " " + " ".join(str(st[c] or "") for c in st.keys())
            score = len(q_tokens & _tokenize(searchable))
            if score > best_score:
                best_score = score
                best_lesson = l

        if best_lesson and best_score >= 1:
            steps = db.execute(
                "SELECT * FROM lesson_steps WHERE lesson_id = ? ORDER BY step_number ASC LIMIT 3",
                (best_lesson["id"],),
            ).fetchall()
            title = localized(best_lesson, "title", lang)
            intro = localized(best_lesson, "introduction", lang)
            steps_text = " ".join(
                f"{s['step_number']}. {localized(s, 'instruction', lang)}" for s in steps
            )
            if lang == "kn":
                reply = f"ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಸಂಬಂಧಿಸಿದ ಪಾಠ '{title}': {intro} {steps_text}"
            elif lang == "hi":
                reply = f"आपके प्रश्न से जुड़ा पाठ '{title}' है: {intro} {steps_text}"
            else:
                reply = f"From our lesson '{title}': {intro} {steps_text}"
            return {
                "answer": reply,
                "related_lesson": {"id": best_lesson["id"], "code": best_lesson["code"], "title": title},
            }

    # 4. Page-level summary fallback if user asked a general doubt on a specific page
    if wants_summary and page_snippet:
        short_snippet = page_snippet[:500]
        if lang == "kn":
            return {"answer": f"ಈ ಪುಟದ ಸಾರಾಂಶ: {short_snippet}", "related_lesson": None}
        if lang == "hi":
            return {"answer": f"इस पेज का सारांश: {short_snippet}", "related_lesson": None}
        return {"answer": f"Here is what is on this page: {short_snippet}", "related_lesson": None}

    # 5. Helpful reassuring fallback guiding the learner
    if lang == "kn":
        fallback = (
            "ಒಳ್ಳೆಯ ಪ್ರಶ್ನೆ! ಸ್ಮಾರ್ಟ್‌ಫೋನ್ ಬಟನ್‌ಗಳು, ವೈ-ಫೈ, ವಾಟ್ಸಾಪ್, ಗೂಗಲ್ ಹುಡುಕಾಟ, OTP/UPI ಸುರಕ್ಷತೆ ಅಥವಾ ಈ ಪುಟದ ಬಗ್ಗೆ ನನ್ನನ್ನು ಕೇಳಿ. "
            "ಸುರಕ್ಷತಾ ಸಲಹೆ: ನಿಮ್ಮ OTP, ATM PIN ಅಥವಾ UPI PIN ಅನ್ನು ಎಂದಿಗೂ ಯಾರಿಗೂ ಹಂಚಿಕೊಳ್ಳಬೇಡಿ."
        )
    elif lang == "hi":
        fallback = (
            "बहुत अच्छा सवाल! आप मुझसे स्मार्टफोन बटन, वाई-फाई, व्हाट्सऐप, गूगल सर्च, OTP/UPI सुरक्षा या इस पेज के बारे में पूछ सकते हैं। "
            "सुरक्षा नियम: अपना OTP, ATM पिन या UPI पिन कभी किसी को न बताएँ।"
        )
    else:
        fallback = (
            "That is a great question! You can ask me about smartphone buttons, Wi-Fi, WhatsApp, Google search, YouTube, OTP safety, UPI scams, or say 'Summarize this page'. "
            "Safety reminder: Never share your OTP, ATM PIN, or UPI PIN with anyone."
        )
    return {"answer": fallback, "related_lesson": None}
