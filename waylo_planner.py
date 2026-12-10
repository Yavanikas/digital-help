"""Waylo AI step planner, SQLite plan/element cache, self-correction & live vision bridge."""

import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

import requests

LANG_NAMES = {
    "en": "English",
    "hi": "Hindi (हिन्दी)",
    "kn": "Kannada (ಕನ್ನಡ)",
    "ta": "Tamil (தமிழ்)",
}

VALID_SCREENS = (
    "desktop",
    "start_menu",
    "settings",
    "chrome",
    "whatsapp",
    "upi_safe",
    "digilocker",
    "wifi_quick_settings",
)

SANDBOX_TARGETS = """
Available Browser Sandbox & Windows UI targets:
- screen "desktop":
  * start_btn (x: 34, y: 95.5, uiElementNames: ["StartButton", "Start"])
  * taskbar_chrome (x: 52, y: 95.5, uiElementNames: ["Google Chrome", "Chrome"])
  * taskbar_whatsapp (x: 58, y: 95.5, uiElementNames: ["WhatsApp"])
  * taskbar_wifi (x: 88.5, y: 95.5, uiElementNames: ["ControlCenterButton", "Quick Settings", "Network"])
- screen "start_menu":
  * start_settings (x: 42, y: 46, uiElementNames: ["Settings"])
- screen "settings":
  * settings_personalization (x: 16, y: 44, uiElementNames: ["Personalization"])
  * settings_dark_mode_card (x: 55, y: 48, uiElementNames: ["Dark", "Colors"])
- screen "chrome":
  * chrome_address_bar (x: 45, y: 17, uiElementNames: ["Address and search bar", "Address Bar"])
  * chrome_padlock_btn (x: 20, y: 17, uiElementNames: ["View site information", "Lock"])
  * chrome_bookmark_btn (x: 82, y: 17, uiElementNames: ["Bookmark this tab"])
  * chrome_digilocker_shortcut (x: 36, y: 46, uiElementNames: ["DigiLocker"])
- screen "whatsapp":
  * wa_chat_family (x: 24, y: 35, uiElementNames: ["Ananya", "Chat list"])
  * wa_message_input (x: 58, y: 84, uiElementNames: ["Type a message"])
  * wa_send_btn (x: 88, y: 84, uiElementNames: ["Send"])
- screen "upi_safe":
  * upi_verify_name (x: 50, y: 30, uiElementNames: ["Verify Receiver"])
  * upi_pin_rule (x: 50, y: 54, uiElementNames: ["PIN Safety"])
  * upi_confirm_pay (x: 50, y: 76, uiElementNames: ["Confirm"])
- screen "digilocker":
  * digi_signin_btn (x: 75, y: 24, uiElementNames: ["Sign In"])
  * digi_issued_docs (x: 22, y: 48, uiElementNames: ["Issued Documents"])
- screen "wifi_quick_settings":
  * wifi_network_home (x: 82, y: 66, uiElementNames: ["Wi-Fi", "Manage Wi-Fi connections"])
  * wifi_connect_btn (x: 86, y: 78, uiElementNames: ["Connect"])
"""


def _bilingual(btn_en: str, btn_local: str, lang: str) -> str:
    if lang == "en" or not btn_local or btn_local.strip() == btn_en.strip():
        return btn_en
    return f"{btn_en} ({btn_local})"


WAYLO_LESSONS: List[Dict[str, Any]] = [
    {
        "id": "dark-mode",
        "lesson_codes": ["sb-basic-settings", "sb-volume-brightness", "sb-buttons", "sb-gestures"],
        "keywords": ["dark", "theme", "settings", "display", "font", "ಸೆಟ್ಟಿಂಗ್", "ಡಾರ್ಕ್", "सेटिंग", "डार्क", "அமைப்பு", "டார்க்"],
        "icon": "bi-moon-stars-fill",
        "title": {
            "en": "Turn on Dark Mode in Windows Settings",
            "kn": "ವಿಂಡೋಸ್ ಸೆಟ್ಟಿಂಗ್ಸ್‌ನಲ್ಲಿ ಡಾರ್ಕ್ ಮೋಡ್ ಆನ್ ಮಾಡಿ",
            "hi": "विंडोज़ सेटिंग्स में डार्क मोड चालू करें",
            "ta": "விண்டோஸ் அமைப்புகளில் டார்க் மோடை இயக்கவும்",
        },
        "summary": {
            "en": "Switch Windows screens to gentle dark colors to make reading easier on the eyes.",
            "kn": "ಕಣ್ಣುಗಳಿಗೆ ಆರಾಮ ನೀಡಲು ವಿಂಡೋಸ್ ಪರದೆಯನ್ನು ಡಾರ್ಕ್ ಬಣ್ಣಕ್ಕೆ ಬದಲಾಯಿಸಿ.",
            "hi": "आंखों को आराम देने के लिए विंडोज़ स्क्रीन को डार्क रंग में बदलें।",
            "ta": "கண்களுக்கு ஓய்வு அளிக்க விண்டோஸ் திரையை டார்க் நிறத்திற்கு மாற்றவும்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "desktop",
                "targetId": "start_btn",
                "x": 34,
                "y": 95.5,
                "buttonEnglish": "Start",
                "buttonLocal": {"en": "Start", "kn": "ಸ್ಟಾರ್ಟ್", "hi": "स्टार्ट", "ta": "தொடக்கம்"},
                "uiElementNames": ["StartButton", "Start"],
                "instruction": {
                    "en": "Click the Start button on the bottom taskbar.",
                    "kn": "ಕೆಳಗಿನ ಟಾಸ್ಕ್‌ಬಾರ್‌ನಲ್ಲಿ Start ಬಟನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "नीचे टास्कबार पर Start बटन पर क्लिक करें।",
                    "ta": "கீழே உள்ள டாஸ்க்பாரில் Start பொத்தானை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "start_menu",
                "targetId": "start_settings",
                "x": 42,
                "y": 46,
                "buttonEnglish": "Settings",
                "buttonLocal": {"en": "Settings", "kn": "ಸೆಟ್ಟಿಂಗ್ಗಳು", "hi": "सेटिंग्स", "ta": "அமைப்புகள்"},
                "uiElementNames": ["Settings"],
                "instruction": {
                    "en": "Click the Settings gear icon in the Start Menu.",
                    "kn": "ಸ್ಟಾರ್ಟ್ ಮೆನುವಿನಲ್ಲಿ Settings ಗೇರ್ ಐಕಾನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "स्टार्ट मेन्यू में Settings गियर आइकन पर क्लिक करें।",
                    "ta": "ஸ்டார்ட் மெனுவில் Settings கியர் ஐகானை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 3,
                "screen": "settings",
                "targetId": "settings_personalization",
                "x": 16,
                "y": 44,
                "buttonEnglish": "Personalization",
                "buttonLocal": {"en": "Personalization", "kn": "ವೈಯಕ್ತೀಕರಣ", "hi": "पर्सनलाइज़ेशन", "ta": "தனிப்பயனாக்கம்"},
                "uiElementNames": ["Personalization"],
                "instruction": {
                    "en": "Click Personalization on the left menu.",
                    "kn": "ಎಡಭಾಗದ ಮೆನುವಿನಲ್ಲಿ Personalization ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "बाईं ओर के मेन्यू में Personalization पर क्लिक करें।",
                    "ta": "இடது மெனுவில் Personalization என்பதை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 4,
                "screen": "settings",
                "targetId": "settings_dark_mode_card",
                "x": 55,
                "y": 48,
                "buttonEnglish": "Dark",
                "buttonLocal": {"en": "Dark", "kn": "ಡಾರ್ಕ್", "hi": "डार्क", "ta": "டார்க்"},
                "uiElementNames": ["Dark", "Colors"],
                "instruction": {
                    "en": "Click Dark to switch Windows to Dark Mode.",
                    "kn": "ಡಾರ್ಕ್ ಮೋಡ್ ಆನ್ ಮಾಡಲು Dark ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "डार्क मोड चालू करने के लिए Dark पर क्लिक करें।",
                    "ta": "டார்க் மோடை இயக்க Dark என்பதை கிளிக் செய்யவும்.",
                },
            },
        ],
    },
    {
        "id": "wifi-connect",
        "lesson_codes": ["sb-wifi"],
        "keywords": ["wifi", "wi-fi", "internet", "network", "connect", "ವೈ-ಫೈ", "ವೈಫೈ", "वाई-फाई", "वाईफाई", "வைஃபை"],
        "icon": "bi-wifi",
        "title": {
            "en": "Connect to Home Wi-Fi",
            "kn": "ಮನೆಯ ವೈ-ಫೈಗೆ ಸಂಪರ್ಕಿಸಿ",
            "hi": "घर के वाई-फाई से जुड़ें",
            "ta": "வீட்டு வைஃபையில் இணையுங்கள்",
        },
        "summary": {
            "en": "Open Quick Settings on the taskbar and join your home Wi-Fi safely.",
            "kn": "ಟಾಸ್ಕ್‌ಬಾರ್‌ನಲ್ಲಿ ಕ್ವಿಕ್ ಸೆಟ್ಟಿಂಗ್ಸ್ ತೆರೆದು ಮನೆಯ ವೈ-ಫೈಗೆ ಸಂಪರ್ಕಿಸಿ.",
            "hi": "टास्कबार पर क्विक सेटिंग्स खोलें और अपने घर के वाई-फाई से जुड़ें।",
            "ta": "விண்டோஸ் டாஸ்க்பாரில் Quick Settings திறந்து வீட்டு வைஃபையில் இணையுங்கள்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "desktop",
                "targetId": "taskbar_wifi",
                "x": 88.5,
                "y": 95.5,
                "buttonEnglish": "Quick Settings",
                "buttonLocal": {"en": "Quick Settings", "kn": "ಕ್ವಿಕ್ ಸೆಟ್ಟಿಂಗ್ಸ್", "hi": "क्विक सेटिंग्स", "ta": "விரைவு அமைப்புகள்"},
                "uiElementNames": ["ControlCenterButton", "Quick Settings", "Network"],
                "instruction": {
                    "en": "Click the Wi-Fi and Volume icons at the bottom-right corner.",
                    "kn": "ಕೆಳ ಬಲ ಮೂಲೆಯಲ್ಲಿರುವ Wi-Fi ಮತ್ತು ವಾಲ್ಯೂಮ್ ಐಕಾನ್‌ಗಳ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "नीचे दाएं कोने में Wi-Fi और वॉल्यूम आइकन पर क्लिक करें।",
                    "ta": "கீழ் வலது மூலையில் உள்ள Wi-Fi மற்றும் ஒலி ஐகான்களை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "wifi_quick_settings",
                "targetId": "wifi_network_home",
                "x": 82,
                "y": 66,
                "buttonEnglish": "Home-WiFi-5G",
                "buttonLocal": {"en": "Home-WiFi-5G", "kn": "ಹೋಮ್ ವೈ-ಫೈ 5G", "hi": "होम वाई-फाई 5G", "ta": "ஹோம் வைஃபை 5G"},
                "uiElementNames": ["Wi-Fi", "Manage Wi-Fi connections"],
                "instruction": {
                    "en": "Click your home Wi-Fi network (Home-WiFi-5G).",
                    "kn": "ನಿಮ್ಮ ಮನೆಯ ವೈ-ಫೈ ನೆಟ್‌ವರ್ಕ್ (Home-WiFi-5G) ಆಯ್ಕೆ ಮಾಡಿ.",
                    "hi": "अपने घर का वाई-फाई नेटवर्क (Home-WiFi-5G) चुनें।",
                    "ta": "உங்கள் வீட்டு வைஃபை நெட்வொர்க்கை (Home-WiFi-5G) தேர்ந்தெடுக்கவும்.",
                },
            },
            {
                "index": 3,
                "screen": "wifi_quick_settings",
                "targetId": "wifi_connect_btn",
                "x": 86,
                "y": 78,
                "buttonEnglish": "Connect",
                "buttonLocal": {"en": "Connect", "kn": "ಸಂಪರ್ಕಿಸಿ", "hi": "कनेक्ट करें", "ta": "இணை"},
                "uiElementNames": ["Connect"],
                "instruction": {
                    "en": "Click Connect to go online.",
                    "kn": "ಇಂಟರ್ನೆಟ್‌ಗೆ ಸಂಪರ್ಕಿಸಲು Connect ಬಟನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "इंटरनेट से जुड़ने के लिए Connect बटन पर क्लिक करें।",
                    "ta": "இணையத்தில் இணைய Connect பொத்தானை கிளிக் செய்யவும்.",
                },
            },
        ],
    },
    {
        "id": "chrome-basics",
        "lesson_codes": ["ib-browser", "ib-google-search", "ib-websites", "ib-youtube", "ib-safe-downloads", "ed-google-maps", "ed-ticket-booking"],
        "keywords": ["chrome", "browser", "google", "search", "https", "padlock", "youtube", "ಕ್ರೋಮ್", "ಗೂಗಲ್", "क्रोम", "गूगल", "குரோம்"],
        "icon": "bi-globe2",
        "title": {
            "en": "Browse Safely with Google Chrome",
            "kn": "ಗೂಗಲ್ ಕ್ರೋಮ್ ಮೂಲಕ ಸುರಕ್ಷಿತವಾಗಿ ಬ್ರೌಸ್ ಮಾಡಿ",
            "hi": "गूगल क्रोम से सुरक्षित इंटरनेट चलाएं",
            "ta": "கூகுள் குரோமில் பாதுகாப்பாக இணையம் பயன்படுத்தவும்",
        },
        "summary": {
            "en": "Open Chrome, check the security padlock, and save trusted websites.",
            "kn": "ಕ್ರೋಮ್ ತೆರೆಯಿರಿ, ಭದ್ರತಾ ಲಾಕ್ ಪರಿಶೀಲಿಸಿ ಮತ್ತು ನಂಬಿಕಸ್ತ ಸೈಟ್‌ಗಳನ್ನು ಉಳಿಸಿ.",
            "hi": "क्रोम खोलें, सुरक्षा ताला जांचें और भरोसेमंद वेबसाइट सेव करें।",
            "ta": "குரோமைத் திறந்து, பாதுகாப்பு பூட்டு ஐகானைச் சரிபார்த்து தளங்களைச் சேமிக்கவும்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "desktop",
                "targetId": "taskbar_chrome",
                "x": 52,
                "y": 95.5,
                "buttonEnglish": "Google Chrome",
                "buttonLocal": {"en": "Google Chrome", "kn": "ಗೂಗಲ್ ಕ್ರೋಮ್", "hi": "गूगल क्रोम", "ta": "கூகுள் குரோம்"},
                "uiElementNames": ["Google Chrome", "Chrome"],
                "instruction": {
                    "en": "Click Google Chrome on the taskbar.",
                    "kn": "ಟಾಸ್ಕ್‌ಬಾರ್‌ನಲ್ಲಿ Google Chrome ಐಕಾನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "टास्कबार पर Google Chrome आइकन पर क्लिक करें।",
                    "ta": "டாஸ்க்பாரில் உள்ள Google Chrome ஐகானை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "chrome",
                "targetId": "chrome_address_bar",
                "x": 45,
                "y": 17,
                "buttonEnglish": "Address Bar",
                "buttonLocal": {"en": "Address Bar", "kn": "ವಿಳಾಸ ಪಟ್ಟಿ", "hi": "एड्रेस बार", "ta": "முகவரிப் பட்டி"},
                "uiElementNames": ["Address and search bar", "Address Bar"],
                "instruction": {
                    "en": "Click the Address Bar at the top to search or type a website.",
                    "kn": "ಹುಡುಕಲು ಅಥವಾ ವೆಬ್‌ಸೈಟ್ ತೆರೆಯಲು ಮೇಲಿನ Address Bar ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "खोजने या वेबसाइट खोलने के लिए ऊपर Address Bar पर क्लिक करें।",
                    "ta": "தேட அல்லது இணையதளம் திறக்க மேலே உள்ள Address Bar-ஐ கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 3,
                "screen": "chrome",
                "targetId": "chrome_padlock_btn",
                "x": 20,
                "y": 17,
                "buttonEnglish": "Site Lock (HTTPS)",
                "buttonLocal": {"en": "Site Lock", "kn": "ಭದ್ರತಾ ಲಾಕ್", "hi": "सुरक्षा ताला", "ta": "பாதுகாப்பு பூட்டு"},
                "uiElementNames": ["View site information", "Lock"],
                "instruction": {
                    "en": "Click the Padlock icon to confirm the website is secure.",
                    "kn": "ವೆಬ್‌ಸೈಟ್ ಸುರಕ್ಷಿತವಾಗಿದೆ ಎಂದು ಖಚಿತಪಡಿಸಲು Padlock ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "वेबसाइट सुरक्षित है यह जांचने के लिए Padlock आइकन पर क्लिक करें।",
                    "ta": "இணையதளம் பாதுகாப்பானதா என Padlock ஐகானை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 4,
                "screen": "chrome",
                "targetId": "chrome_bookmark_btn",
                "x": 82,
                "y": 17,
                "buttonEnglish": "Bookmark Star",
                "buttonLocal": {"en": "Bookmark", "kn": "ಬುಕ್‌ಮಾರ್ಕ್ ಸ್ಟಾರ್", "hi": "बुकमार्क स्टार", "ta": "புக்மார்க் நட்சத்திரம்"},
                "uiElementNames": ["Bookmark this tab"],
                "instruction": {
                    "en": "Click the Star icon to save this trusted site.",
                    "kn": "ಈ ಸುರಕ್ಷಿತ ಸೈಟ್ ಉಳಿಸಲು Star ಐಕಾನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "इस भरोसेमंद वेबसाइट को सेव करने के लिए Star आइकन पर क्लिक करें।",
                    "ta": "நம்பகமான தளத்தைச் சேமிக்க Star ஐகானை கிளிக் செய்யவும்.",
                },
            },
        ],
    },
    {
        "id": "whatsapp-web",
        "lesson_codes": ["cm-whatsapp", "cm-photos-voice", "cm-sms", "cm-calls", "cm-save-contacts"],
        "keywords": ["whatsapp", "message", "chat", "family", "voice", "attach", "ವಾಟ್ಸಾಪ್", "ಸಂದೇಶ", "व्हाट्सऐप", "संदेश", "வாட்ஸ்அப்"],
        "icon": "bi-chat-dots-fill",
        "title": {
            "en": "Send a Message on WhatsApp",
            "kn": "ವಾಟ್ಸಾಪ್‌ನಲ್ಲಿ ಸಂದೇಶ ಕಳುಹಿಸಿ",
            "hi": "व्हाट्सऐप पर संदेश भेजें",
            "ta": "வாட்ஸ்அப்பில் செய்தி அனுப்பவும்",
        },
        "summary": {
            "en": "Open WhatsApp, select your family chat, and send a message easily.",
            "kn": "ವಾಟ್ಸಾಪ್ ತೆರೆಯಿರಿ, ಕುಟುಂಬದವರ ಚಾಟ್ ಆಯ್ಕೆ ಮಾಡಿ ಮತ್ತು ಸಂದೇಶ ಕಳುಹಿಸಿ.",
            "hi": "व्हाट्सऐप खोलें, परिवार की चैट चुनें और आसानी से संदेश भेजें।",
            "ta": "வாட்ஸ்அப்பைத் திறந்து குடும்ப உரையாடலைத் தேர்ந்தெடுத்து செய்தி அனுப்பவும்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "desktop",
                "targetId": "taskbar_whatsapp",
                "x": 58,
                "y": 95.5,
                "buttonEnglish": "WhatsApp",
                "buttonLocal": {"en": "WhatsApp", "kn": "ವಾಟ್ಸಾಪ್", "hi": "व्हाट्सऐप", "ta": "வாட்ஸ்அப்"},
                "uiElementNames": ["WhatsApp"],
                "instruction": {
                    "en": "Click the green WhatsApp icon on the taskbar.",
                    "kn": "ಟಾಸ್ಕ್‌ಬಾರ್‌ನಲ್ಲಿ ಹಸಿರು WhatsApp ಐಕಾನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "टास्कबार पर हरे WhatsApp आइकन पर क्लिक करें।",
                    "ta": "டாஸ்க்பாரில் உள்ள பச்சை WhatsApp ஐகானை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "whatsapp",
                "targetId": "wa_chat_family",
                "x": 24,
                "y": 35,
                "buttonEnglish": "Ananya (Daughter)",
                "buttonLocal": {"en": "Ananya (Daughter)", "kn": "ಅನನ್ಯಾ (ಮಗಳು)", "hi": "अनन्या (बेटी)", "ta": "அனன்யா (மகள்)"},
                "uiElementNames": ["Ananya", "Chat list"],
                "instruction": {
                    "en": "Click Ananya (Daughter) in your chat list.",
                    "kn": "ಚಾಟ್ ಪಟ್ಟಿಯಲ್ಲಿ Ananya (ಮಗಳು) ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "चैट सूची में Ananya (बेटी) पर क्लिक करें।",
                    "ta": "உரையாடல் பட்டியலில் Ananya (மகள்) என்பதை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 3,
                "screen": "whatsapp",
                "targetId": "wa_message_input",
                "x": 58,
                "y": 84,
                "buttonEnglish": "Type a message",
                "buttonLocal": {"en": "Type a message", "kn": "ಸಂದೇಶ ಟೈಪ್ ಮಾಡಿ", "hi": "संदेश लिखें", "ta": "செய்தி தட்டச்சு"},
                "uiElementNames": ["Type a message"],
                "instruction": {
                    "en": "Click the Type a message box at the bottom.",
                    "kn": "ಕೆಳಗಿನ Type a message ಬಾಕ್ಸ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "नीचे Type a message बॉक्स पर क्लिक करें।",
                    "ta": "கீழே உள்ள Type a message பெட்டியை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 4,
                "screen": "whatsapp",
                "targetId": "wa_send_btn",
                "x": 88,
                "y": 84,
                "buttonEnglish": "Send",
                "buttonLocal": {"en": "Send", "kn": "ಕಳುಹಿಸಿ", "hi": "भेजें", "ta": "அனுப்பு"},
                "uiElementNames": ["Send"],
                "instruction": {
                    "en": "Click the green Send button to deliver your message.",
                    "kn": "ಸಂದೇಶ ಕಳುಹಿಸಲು ಹಸಿರು Send ಬಟನ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "संदेश भेजने के लिए हरे Send बटन पर क्लिक करें।",
                    "ta": "செய்தியை அனுப்ப பச்சை Send பொத்தானை கிளிக் செய்யவும்.",
                },
            },
        ],
    },
    {
        "id": "safe-upi",
        "lesson_codes": ["os-fake-payments", "ed-digital-payments", "os-otp-scams", "os-suspicious-links", "os-fake-messages", "os-scam-calls", "os-passwords"],
        "keywords": ["upi", "pin", "pay", "bank", "scam", "otp", "ಯುಪಿಐ", "ಪಿನ್", "ಬ್ಯಾಂಕ್", "यूपीआई", "पिन", "बैंक", "வங்கி"],
        "icon": "bi-shield-check",
        "title": {
            "en": "Safe UPI & Banking Check",
            "kn": "ಸುರಕ್ಷಿತ UPI ಮತ್ತು ಬ್ಯಾಂಕಿಂಗ್ ಪರಿಶೀಲನೆ",
            "hi": "सुरक्षित UPI और बैंकिंग जांच",
            "ta": "பாதுகாப்பான UPI மற்றும் வங்கி சரிபார்ப்பு",
        },
        "summary": {
            "en": "Practice verifying receiver name, amount, and the golden UPI PIN safety rule.",
            "kn": "ಹೆಸರು, ಮೊತ್ತ ಮತ್ತು UPI PIN ಸುರಕ್ಷತಾ ನಿಯಮವನ್ನು ಪರಿಶೀಲಿಸುವುದನ್ನು ಅಭ್ಯಾಸ ಮಾಡಿ.",
            "hi": "नाम, राशि और UPI PIN सुरक्षा नियम की जांच करने का अभ्यास करें।",
            "ta": "பெயர், தொகை மற்றும் UPI PIN பாதுகாப்பு விதியைச் சரிபார்க்கப் பழகுங்கள்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "upi_safe",
                "targetId": "upi_verify_name",
                "x": 50,
                "y": 30,
                "buttonEnglish": "Verify Receiver Name",
                "buttonLocal": {"en": "Verify Receiver Name", "kn": "ಸ್ವೀಕರಿಸುವವರ ಹೆಸರು ಪರಿಶೀಲಿಸಿ", "hi": "प्राप्तकर्ता का नाम जांचें", "ta": "பெறுநர் பெயரைச் சரிபார்"},
                "uiElementNames": ["Verify Receiver"],
                "instruction": {
                    "en": "First click Verify Receiver Name to confirm the shop or person.",
                    "kn": "ಮೊದಲು Verify Receiver Name ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ ಹೆಸರನ್ನು ಖಚಿತಪಡಿಸಿ.",
                    "hi": "पहले Verify Receiver Name पर क्लिक करें और नाम जांचें।",
                    "ta": "முதலில் Verify Receiver Name-ஐ கிளிக் செய்து பெயரை உறுதிசெய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "upi_safe",
                "targetId": "upi_pin_rule",
                "x": 50,
                "y": 54,
                "buttonEnglish": "Check PIN Safety Rule",
                "buttonLocal": {"en": "PIN Safety Rule", "kn": "PIN ಸುರಕ್ಷತಾ ನಿಯಮ", "hi": "PIN सुरक्षा नियम", "ta": "PIN பாதுகாப்பு விதி"},
                "uiElementNames": ["PIN Safety"],
                "instruction": {
                    "en": "Check PIN Safety Rule: You NEVER enter your UPI PIN to receive money!",
                    "kn": "PIN ಸುರಕ್ಷತಾ ನಿಯಮ ಪರಿಶೀಲಿಸಿ: ಹಣ ಪಡೆಯಲು ಎಂದಿಗೂ UPI PIN ಬೇಕಾಗಿಲ್ಲ!",
                    "hi": "PIN सुरक्षा नियम जांचें: पैसे प्राप्त करने के लिए कभी UPI PIN नहीं डालते!",
                    "ta": "PIN பாதுகாப்பு விதி: பணம் பெற ஒருபோதும் UPI PIN உள்ளிட வேண்டாம்!",
                },
            },
            {
                "index": 3,
                "screen": "upi_safe",
                "targetId": "upi_confirm_pay",
                "x": 50,
                "y": 76,
                "buttonEnglish": "Confirm Safe Payment",
                "buttonLocal": {"en": "Confirm Safe Payment", "kn": "ಸುರಕ್ಷಿತ ಪಾವತಿ ದೃಢೀಕರಿಸಿ", "hi": "सुरक्षित भुगतान पुष्टि करें", "ta": "பாதுகாப்பான கட்டணத்தை உறுதிசெய்"},
                "uiElementNames": ["Confirm"],
                "instruction": {
                    "en": "After checking name and amount, click Confirm Safe Payment.",
                    "kn": "ಹೆಸರು ಮತ್ತು ಮೊತ್ತ ಪರಿಶೀಲಿಸಿದ ನಂತರ Confirm Safe Payment ಒತ್ತಿ.",
                    "hi": "नाम और राशि जांचने के बाद Confirm Safe Payment पर क्लिक करें।",
                    "ta": "பெயர் மற்றும் தொகையைச் சரிபார்த்த பின் Confirm Safe Payment-ஐ கிளிக் செய்யவும்.",
                },
            },
        ],
    },
    {
        "id": "digilocker",
        "lesson_codes": ["ed-govt-sites"],
        "keywords": ["digilocker", "aadhaar", "govt", "gov.in", "pension", "document", "ಡಿಜಿಲಾಕರ್", "ಆಧಾರ್", "डिजिलॉकर", "आधार", "டிஜிலாக்கர்"],
        "icon": "bi-person-vcard",
        "title": {
            "en": "Open Aadhaar & Documents in DigiLocker",
            "kn": "ಡಿಜಿಲಾಕರ್‌ನಲ್ಲಿ ಆಧಾರ್ ಮತ್ತು ದಾಖಲೆಗಳನ್ನು ತೆರೆಯಿರಿ",
            "hi": "डिजिलॉकर में आधार और दस्तावेज़ देखें",
            "ta": "டிஜிலாக்கரில் ஆதார் & ஆவணங்களைத் திறக்கவும்",
        },
        "summary": {
            "en": "Open official government documents safely in DigiLocker.",
            "kn": "ಡಿಜಿಲಾಕರ್‌ನಲ್ಲಿ ಅಧಿಕೃತ ಸರ್ಕಾರಿ ದಾಖಲೆಗಳನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ತೆರೆಯಿರಿ.",
            "hi": "डिजिलॉकर में अपने आधिकारिक सरकारी दस्तावेज़ सुरक्षित रूप से देखें।",
            "ta": "டிஜிலாக்கரில் அதிகாரப்பூர்வ ஆவணங்களைப் பாதுகாப்பாகப் பார்க்கவும்.",
        },
        "steps": [
            {
                "index": 1,
                "screen": "chrome",
                "targetId": "chrome_digilocker_shortcut",
                "x": 36,
                "y": 46,
                "buttonEnglish": "DigiLocker",
                "buttonLocal": {"en": "DigiLocker", "kn": "ಡಿಜಿಲಾಕರ್", "hi": "डिजिलॉकर", "ta": "டிஜிலாக்கர்"},
                "uiElementNames": ["DigiLocker"],
                "instruction": {
                    "en": "Click the official DigiLocker shortcut in Chrome.",
                    "kn": "ಕ್ರೋಮ್‌ನಲ್ಲಿರುವ ಅಧಿಕೃತ DigiLocker ಶಾರ್ಟ್‌ಕಟ್ ಮೇಲೆ ಕ್ಲಿಕ್ ಮಾಡಿ.",
                    "hi": "क्रोम में आधिकारिक DigiLocker शॉर्टकट पर क्लिक करें।",
                    "ta": "குரோமில் உள்ள DigiLocker குறுக்குவழியை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 2,
                "screen": "digilocker",
                "targetId": "digi_signin_btn",
                "x": 75,
                "y": 24,
                "buttonEnglish": "Sign In",
                "buttonLocal": {"en": "Sign In", "kn": "ಸೈನ್ ಇನ್ ಮಾಡಿ", "hi": "साइन इन करें", "ta": "உள்நுழைக"},
                "uiElementNames": ["Sign In"],
                "instruction": {
                    "en": "Click Sign In at the top right of DigiLocker.",
                    "kn": "ಡಿಜಿಲಾಕರ್‌ನ ಮೇಲಿನ ಬಲ ಮೂಲೆಯಲ್ಲಿ Sign In ಒತ್ತಿ.",
                    "hi": "डिजिलॉकर के ऊपर दाईं ओर Sign In बटन पर क्लिक करें।",
                    "ta": "டிஜிலாக்கரின் மேல் வலதில் Sign In என்பதை கிளிக் செய்யவும்.",
                },
            },
            {
                "index": 3,
                "screen": "digilocker",
                "targetId": "digi_issued_docs",
                "x": 22,
                "y": 48,
                "buttonEnglish": "Issued Documents",
                "buttonLocal": {"en": "Issued Documents", "kn": "ನೀಡಲಾದ ದಾಖಲೆಗಳು", "hi": "जारी किए गए दस्तावेज़", "ta": "வழங்கப்பட்ட ஆவணங்கள்"},
                "uiElementNames": ["Issued Documents"],
                "instruction": {
                    "en": "Click Issued Documents to view your Aadhaar or PAN card.",
                    "kn": "ನಿಮ್ಮ ಆಧಾರ್ ಅಥವಾ ಪ್ಯಾನ್ ಕಾರ್ಡ್ ನೋಡಲು Issued Documents ಒತ್ತಿ.",
                    "hi": "अपना आधार या पैन कार्ड देखने के लिए Issued Documents पर क्लिक करें।",
                    "ta": "ஆதார் அல்லது பான் கார்டைப் பார்க்க Issued Documents-ஐ கிளிக் செய்யவும்.",
                },
            },
        ],
    },
]


def format_lesson_plan(lesson: Dict[str, Any], lang: str) -> Dict[str, Any]:
    if lang not in LANG_NAMES:
        lang = "en"
    steps = []
    for s in lesson["steps"]:
        btn_en = s["buttonEnglish"]
        btn_loc = s["buttonLocal"].get(lang, btn_en)
        steps.append(
            {
                "index": s["index"],
                "screen": s["screen"],
                "targetId": s["targetId"],
                "x": s["x"],
                "y": s["y"],
                "buttonEnglish": btn_en,
                "buttonLocal": btn_loc,
                "bilingualButton": _bilingual(btn_en, btn_loc, lang),
                "uiElementNames": s["uiElementNames"],
                "instruction": s["instruction"].get(lang, s["instruction"]["en"]),
            }
        )
    return {
        "id": lesson["id"],
        "icon": lesson["icon"],
        "task": lesson["title"].get(lang, lesson["title"]["en"]),
        "summary": lesson["summary"].get(lang, lesson["summary"]["en"]),
        "language": lang,
        "source": "lesson_library",
        "steps": steps,
    }


def get_all_waylo_lessons(lang: str = "en") -> List[Dict[str, Any]]:
    return [format_lesson_plan(l, lang) for l in WAYLO_LESSONS]


def get_waylo_lesson_by_key(key: str, lang: str = "en") -> Optional[Dict[str, Any]]:
    if not key:
        return None
    for lesson in WAYLO_LESSONS:
        if lesson["id"] == key or key in lesson.get("lesson_codes", []):
            return format_lesson_plan(lesson, lang)
    return None


def _plan_cache_key(query: str, lang: str) -> str:
    return f"{lang}::{' '.join(query.strip().lower().split())}"


def _read_cached_plan(db: Optional[sqlite3.Connection], query: str, lang: str) -> Optional[Dict[str, Any]]:
    if db is None:
        return None
    try:
        key = _plan_cache_key(query, lang)
        row = db.execute(
            "SELECT plan_json, source FROM waylo_plan_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        if row:
            db.execute(
                "UPDATE waylo_plan_cache SET hit_count = hit_count + 1, updated_at = CURRENT_TIMESTAMP WHERE cache_key = ?",
                (key,),
            )
            db.commit()
            cached = json.loads(row["plan_json"])
            cached["source"] = "cache"
            cached["cachedFrom"] = row["source"]
            return cached
    except Exception:
        pass
    return None


def _write_cached_plan(db: Optional[sqlite3.Connection], query: str, lang: str, plan: Dict[str, Any]) -> None:
    if db is None:
        return
    try:
        key = _plan_cache_key(query, lang)
        db.execute(
            """
            INSERT INTO waylo_plan_cache (cache_key, query_text, lang, plan_json, source, hit_count)
            VALUES (?, ?, ?, ?, ?, 1)
            ON CONFLICT(cache_key) DO UPDATE SET
                plan_json = excluded.plan_json,
                source = excluded.source,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, query.strip(), lang, json.dumps(plan, ensure_ascii=False), plan.get("source", "lesson_library")),
        )
        db.commit()
    except Exception:
        pass


def record_self_correction(
    db: Optional[sqlite3.Connection],
    target_label: str,
    x_pct: float,
    y_pct: float,
    app_name: str = "",
    uia_names: Optional[List[str]] = None,
) -> bool:
    """Save self-corrected coordinates/UI names when a user clicks an alternate spot and advances."""
    if db is None or not target_label.strip():
        return False
    try:
        el_key = f"{app_name.strip().lower()}::{target_label.strip().lower()}"
        db.execute(
            """
            INSERT INTO waylo_element_cache (element_key, app_name, target_label, x_pct, y_pct, uia_names_json, corrections_count)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(element_key) DO UPDATE SET
                x_pct = excluded.x_pct,
                y_pct = excluded.y_pct,
                uia_names_json = excluded.uia_names_json,
                corrections_count = waylo_element_cache.corrections_count + 1,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                el_key,
                app_name.strip(),
                target_label.strip(),
                float(x_pct),
                float(y_pct),
                json.dumps(uia_names or [target_label.strip()]),
            ),
        )
        db.commit()
        return True
    except Exception:
        return False


def lookup_cached_element(
    db: Optional[sqlite3.Connection], target_label: str, app_name: str = ""
) -> Optional[Dict[str, Any]]:
    if db is None or not target_label.strip():
        return None
    try:
        el_key = f"{app_name.strip().lower()}::{target_label.strip().lower()}"
        row = db.execute(
            "SELECT x_pct, y_pct, uia_names_json, corrections_count FROM waylo_element_cache WHERE element_key = ?",
            (el_key,),
        ).fetchone()
        if not row and app_name:
            row = db.execute(
                "SELECT x_pct, y_pct, uia_names_json, corrections_count FROM waylo_element_cache WHERE target_label = ? COLLATE NOCASE ORDER BY updated_at DESC LIMIT 1",
                (target_label.strip(),),
            ).fetchone()
        if row:
            return {
                "x": float(row["x_pct"]),
                "y": float(row["y_pct"]),
                "uiaNames": json.loads(row["uia_names_json"] or "[]"),
                "corrections": int(row["corrections_count"]),
            }
    except Exception:
        pass
    return None


def _resolve_ai_provider(api_key: str = "") -> tuple:
    """Detect whether the user provided a Groq (gsk_...) or Gemini (AIza...) key."""
    k = (api_key or "").strip()
    if k:
        if k.startswith("gsk_"):
            return ("groq", k)
        return ("gemini", k)
    groq_env = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_env:
        return ("groq", groq_env)
    gem_env = os.environ.get("GEMINI_API_KEY", "").strip()
    if gem_env:
        return ("gemini", gem_env)
    return ("", "")


def _call_llm_plan(query: str, lang: str, provider: str, api_key: str) -> Optional[Dict[str, Any]]:
    lang_label = LANG_NAMES.get(lang, "English")
    prompt = f"""You are Waylo Saathi, a calm, patient digital literacy guide for elderly citizens in India using Windows and the web.
Break down the user's request into 3 to 5 very simple, reassuring numbered steps.

User request: "{query}"
Language: {lang_label}

Return valid JSON only:
{{
  "task": "short task title in {lang_label}",
  "summary": "1 sentence summary in {lang_label}",
  "steps": [
    {{
      "index": 1,
      "instruction": "friendly step instruction in {lang_label}",
      "buttonEnglish": "exact English label of the Windows/app button (e.g. Start, Settings, Attach, Send)",
      "buttonLocal": "translation of button name in {lang_label}",
      "uiElementNames": ["Windows UI Automation Name(s) in English"],
      "screen": "one of {', '.join(VALID_SCREENS)}",
      "targetId": "matching targetId from catalog",
      "x": 50,
      "y": 50
    }}
  ]
}}

{SANDBOX_TARGETS}
"""
    try:
        if provider == "groq":
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "meta-llama/llama-4-scout-17b-16e-instruct",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                },
                timeout=15,
            )
            if not resp.ok:
                return None
            raw_text = resp.json()["choices"][0]["message"]["content"]
        else:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}",
                json={
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                },
                timeout=15,
            )
            if not resp.ok:
                return None
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]

        parsed = json.loads(raw_text)
        raw_steps = parsed.get("steps") or []
        if not raw_steps:
            return None

        steps = []
        for idx, s in enumerate(raw_steps):
            btn_en = str(s.get("buttonEnglish") or "Button")
            btn_loc = str(s.get("buttonLocal") or btn_en)
            screen = str(s.get("screen") or "desktop")
            if screen not in VALID_SCREENS:
                screen = "desktop"
            steps.append(
                {
                    "index": idx + 1,
                    "screen": screen,
                    "targetId": str(s.get("targetId") or "start_btn"),
                    "x": max(2, min(98, float(s.get("x", 50)))),
                    "y": max(2, min(98, float(s.get("y", 50)))),
                    "buttonEnglish": btn_en,
                    "buttonLocal": btn_loc,
                    "bilingualButton": _bilingual(btn_en, btn_loc, lang),
                    "uiElementNames": [str(n) for n in (s.get("uiElementNames") or [btn_en])],
                    "instruction": str(s.get("instruction") or f"Step {idx + 1}"),
                }
            )

        return {
            "id": "ai-custom",
            "icon": "bi-stars",
            "task": str(parsed.get("task") or query),
            "summary": str(parsed.get("summary") or ""),
            "language": lang,
            "source": provider,
            "steps": steps,
        }
    except Exception:
        return None


def plan_task_steps(
    query: str,
    lang: str = "en",
    api_key: str = "",
    db_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    if lang not in LANG_NAMES:
        lang = "en"

    # Layer 4: Cache hit first
    cached = _read_cached_plan(db_conn, query, lang)
    if cached is not None:
        return cached

    provider, key = _resolve_ai_provider(api_key)
    if key:
        ai_plan = _call_llm_plan(query, lang, provider, key)
        if ai_plan is not None:
            _write_cached_plan(db_conn, query, lang, ai_plan)
            return ai_plan

    q = query.strip().lower()
    best = None
    best_hits = 0
    for lesson in WAYLO_LESSONS:
        hits = sum(1 for kw in lesson["keywords"] if kw in q)
        if hits > best_hits:
            best_hits = hits
            best = lesson

    if best is not None and best_hits > 0:
        plan = format_lesson_plan(best, lang)
        _write_cached_plan(db_conn, query, lang, plan)
        return plan

    default_lesson = WAYLO_LESSONS[0]
    plan = format_lesson_plan(default_lesson, lang)
    if q:
        plan["task"] = query.strip()
    return plan


def analyze_screen_frame(
    task: str,
    image_base64: str,
    lang: str = "en",
    step_index: int = 0,
    history: Optional[List[str]] = None,
    api_key: str = "",
    target_label: str = "",
    app_name: str = "",
    window_title: str = "",
    process_name: str = "",
    visible_controls: Optional[List[Dict[str, Any]]] = None,
    screen_width: int = 1920,
    screen_height: int = 1080,
    db_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    if lang not in LANG_NAMES:
        lang = "en"

    sw = max(320, int(screen_width or 1920))
    sh = max(240, int(screen_height or 1080))

    def _pct_to_bbox(xp: float, yp: float, box_w: int = 60, box_h: int = 44) -> List[int]:
        cx = int((xp / 100.0) * sw)
        cy = int((yp / 100.0) * sh)
        return [
            max(0, cx - box_w // 2),
            max(0, cy - box_h // 2),
            min(sw, cx + box_w // 2),
            min(sh, cy + box_h // 2),
        ]

    # Check cached self-corrected coordinates first
    if target_label:
        cached_el = lookup_cached_element(db_conn, target_label, app_name or process_name)
        if cached_el is not None:
            bbox = _pct_to_bbox(cached_el["x"], cached_el["y"])
            return {
                "done": False,
                "isComplete": False,
                "instruction": f"Click {target_label}",
                "target_label": target_label,
                "targetLabel": target_label,
                "bbox": bbox,
                "x": cached_el["x"],
                "y": cached_el["y"],
                "source": "cache",
                "needsApiKey": False,
            }

    provider, key = _resolve_ai_provider(api_key)

    if not key or not image_base64:
        fallback = plan_task_steps(task, lang, "", db_conn)
        steps = fallback["steps"]
        st = steps[min(step_index, len(steps) - 1)]
        bbox = _pct_to_bbox(st["x"], st["y"])
        return {
            "done": False,
            "isComplete": False,
            "instruction": st["instruction"],
            "target_label": st["bilingualButton"],
            "targetLabel": st["bilingualButton"],
            "bbox": bbox,
            "x": st["x"],
            "y": st["y"],
            "source": "fallback",
            "needsApiKey": not bool(key),
        }

    clean_b64 = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
    lang_label = LANG_NAMES[lang]
    hist_text = " -> ".join((history or [])[-8:]) or "None yet"
    controls_summary = json.dumps((visible_controls or [])[:35], ensure_ascii=False)

    prompt = f"""You are Waylo Saathi, a live Windows screen-understanding assistant for elderly citizens.
Overall user goal: "{task}".
Speak instruction in: {lang_label}.
Actions already completed: {hist_text}.
Active foreground window: "{window_title}" (process: "{process_name}", screen: {sw}x{sh}px).
Visible UI Automation controls on screen: {controls_summary}

Look carefully at what is ACTUALLY on the live screenshot right now:
- If the goal is already visibly completed on screen (e.g. target app/website is open and ready), set "done": true.
- If a popup or profile picker (like Chrome "Who's using Chrome?") is blocking the way, guide the user to click that first.
- If one of the visible UI Automation controls matches the next element to click, use its exact pixel bbox [left, top, right, bottom].
- Otherwise estimate normalized x, y percentages (0-100) for the exact element visible in the screenshot.

Return valid JSON only:
{{
  "done": false,
  "instruction": "short reassuring instruction in {lang_label} naming the exact English button/element",
  "target_label": "button or element label",
  "x": 50,
  "y": 50,
  "bbox": [0, 0, 0, 0]
}}"""

    try:
        if provider == "groq":
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": "meta-llama/llama-4-scout-17b-16e-instruct",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{clean_b64}"},
                                },
                            ],
                        }
                    ],
                    "temperature": 0.12,
                    "response_format": {"type": "json_object"},
                },
                timeout=20,
            )
            if not resp.ok:
                raise RuntimeError(f"Groq HTTP {resp.status_code}: {resp.text[:160]}")
            raw_text = resp.json()["choices"][0]["message"]["content"]
            vision_source = "groq_vision"
        else:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}",
                json={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"text": prompt},
                                {"inlineData": {"mimeType": "image/jpeg", "data": clean_b64}},
                            ],
                        }
                    ],
                    "generationConfig": {"temperature": 0.12, "responseMimeType": "application/json"},
                },
                timeout=20,
            )
            if not resp.ok:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}")
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            vision_source = "gemini_vision"
        parsed = json.loads(raw_text)

        done_flag = bool(parsed.get("done", parsed.get("isComplete", False)))
        lbl = str(parsed.get("target_label") or parsed.get("targetLabel") or "Target")
        x_pct = max(1.0, min(99.0, float(parsed.get("x", 50))))
        y_pct = max(1.0, min(99.0, float(parsed.get("y", 50))))

        raw_bbox = parsed.get("bbox")
        if (
            isinstance(raw_bbox, list)
            and len(raw_bbox) == 4
            and all(isinstance(v, (int, float)) for v in raw_bbox)
            and (raw_bbox[2] - raw_bbox[0]) > 4
            and (raw_bbox[3] - raw_bbox[1]) > 4
        ):
            bbox = [int(raw_bbox[0]), int(raw_bbox[1]), int(raw_bbox[2]), int(raw_bbox[3])]
            x_pct = round(((bbox[0] + bbox[2]) / 2.0 / sw) * 100.0, 2)
            y_pct = round(((bbox[1] + bbox[3]) / 2.0 / sh) * 100.0, 2)
        else:
            bbox = _pct_to_bbox(x_pct, y_pct)

        return {
            "done": done_flag,
            "isComplete": done_flag,
            "instruction": str(parsed.get("instruction") or "Click the highlighted button."),
            "target_label": lbl,
            "targetLabel": lbl,
            "bbox": bbox,
            "x": x_pct,
            "y": y_pct,
            "source": vision_source,
            "needsApiKey": False,
        }
    except Exception as exc:
        fallback = plan_task_steps(task, lang, "", db_conn)
        st = fallback["steps"][min(step_index, len(fallback["steps"]) - 1)]
        bbox = _pct_to_bbox(st["x"], st["y"])
        return {
            "done": False,
            "isComplete": False,
            "instruction": st["instruction"],
            "target_label": st["bilingualButton"],
            "targetLabel": st["bilingualButton"],
            "bbox": bbox,
            "x": st["x"],
            "y": st["y"],
            "source": "fallback",
            "error": str(exc),
        }
