"""
Waylo Saathi — Live Screen-Observing Windows Red-Dot Agent
------------------------------------------------------------
1. Per-Monitor DPI Awareness: ctypes.windll.shcore.SetProcessDpiAwareness(2) at startup
2. Live Screen-Observation Loop (observe -> decide -> act):
   - analyze_current_screen(goal, completed_history) reads active foreground window title,
     process name (psutil), and live UI Automation controls (Foreground + Shell_TrayWnd).
   - Escalates via Layer 2 (RapidOCR on-device OCR) and Layer 3 (Gemini Vision via
     /api/waylo-vision) whenever a target element is missing from the UIA tree.
   - Returns { "done": bool, "instruction": ..., "target_label": ..., "bbox": [L, T, R, B] }.
3. Transparent click-through pulsing red dot (tkinter + WS_EX_TRANSPARENT + WS_EX_TOPMOST)
4. Dual-verification advance loop (pynput ±25px click + 300ms foreground/UI/diff polling)
5. Terminal debug logging of foreground window, detection layer, and bounding box per step.
"""

import asyncio
import base64
import ctypes
import ctypes.wintypes
import io
import math
import os
import queue
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 1. Fix Windows DPI Scaling Mismatch BEFORE tkinter or uiautomation
# ---------------------------------------------------------------------------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import numpy as np
import psutil
import requests
import tkinter as tk
import uiautomation as auto
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel
from pynput import mouse

try:
    import mss
except ImportError:
    mss = None

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    RapidOCR = None

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    import pygame
except ImportError:
    pygame = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None


VOICE_MAP = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "kn": "kn-IN-SapnaNeural",
    "ta": "ta-IN-PallaviNeural",
}

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000

PORTAL_BASE_URL = os.environ.get("WAYLO_PORTAL_URL", "http://127.0.0.1:5000")
LOCAL_CACHE_DB = Path(__file__).resolve().parent / "waylo_cache.db"


class StartPayload(BaseModel):
    task: str
    language: str = "en"
    voiceSpeed: float = 0.8
    apiKey: str = ""
    steps: List[Dict[str, Any]] = []


class LocalElementCache:
    """Layer 4 local SQLite cache & self-correction store."""

    def __init__(self, db_path: Path = LOCAL_CACHE_DB) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS element_cache (
                    element_key TEXT PRIMARY KEY,
                    target_label TEXT NOT NULL,
                    x_pct REAL NOT NULL,
                    y_pct REAL NOT NULL,
                    hits INTEGER NOT NULL DEFAULT 1,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()
            conn.close()

    def lookup(self, target_label: str, app_name: str = "") -> Optional[Tuple[float, float]]:
        if not target_label.strip():
            return None
        key = f"{app_name.strip().lower()}::{target_label.strip().lower()}"
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            row = conn.execute(
                "SELECT x_pct, y_pct FROM element_cache WHERE element_key = ?", (key,)
            ).fetchone()
            conn.close()
        if row:
            return (float(row[0]), float(row[1]))
        return None

    def save_correction(
        self, target_label: str, x_pct: float, y_pct: float, app_name: str = ""
    ) -> None:
        if not target_label.strip():
            return
        key = f"{app_name.strip().lower()}::{target_label.strip().lower()}"
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                """
                INSERT INTO element_cache (element_key, target_label, x_pct, y_pct, hits)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(element_key) DO UPDATE SET
                    x_pct = excluded.x_pct,
                    y_pct = excluded.y_pct,
                    hits = element_cache.hits + 1,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, target_label.strip(), float(x_pct), float(y_pct)),
            )
            conn.commit()
            conn.close()


class SpeechEngine:
    """Speaks step instructions in en/hi/kn/ta at 0.8x elderly-friendly speed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mixer_ready = False
        if pygame is not None:
            try:
                pygame.mixer.init()
                self._mixer_ready = True
            except Exception:
                self._mixer_ready = False

    def speak(self, text: str, language: str = "en", speed: float = 0.8) -> None:
        if not text.strip():
            return
        threading.Thread(
            target=self._speak_worker, args=(text, language, speed), daemon=True
        ).start()

    def _speak_worker(self, text: str, language: str, speed: float) -> None:
        with self._lock:
            if edge_tts is not None and self._mixer_ready:
                try:
                    voice = VOICE_MAP.get(language, "en-IN-NeerjaNeural")
                    rate_pct = int(round((speed - 1.0) * 100))
                    rate_str = f"{rate_pct:+d}%"
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
                    tmp_path = tmp.name
                    tmp.close()

                    async def _synth() -> None:
                        comm = edge_tts.Communicate(text, voice, rate=rate_str)
                        await comm.save(tmp_path)

                    asyncio.run(_synth())
                    pygame.mixer.music.load(tmp_path)
                    pygame.mixer.music.play()
                    while pygame.mixer.music.get_busy():
                        time.sleep(0.08)
                    pygame.mixer.music.unload()
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
                    return
                except Exception:
                    pass

            if pyttsx3 is not None:
                try:
                    eng = pyttsx3.init()
                    eng.setProperty("rate", 140 if speed < 0.9 else 175)
                    eng.say(text)
                    eng.runAndWait()
                except Exception:
                    pass


class WayloWindowsController:
    """Live Screen-Observation Controller (observe -> decide -> act)."""

    def __init__(self, ui_queue: "queue.Queue[Tuple[str, Any]]") -> None:
        self.ui_queue = ui_queue
        self.speech = SpeechEngine()
        self.cache = LocalElementCache()
        self.lock = threading.Lock()

        self.ocr_engine = None
        if RapidOCR is not None:
            try:
                self.ocr_engine = RapidOCR()
            except Exception:
                self.ocr_engine = None

        self.active = False
        self.goal = ""
        self.language = "en"
        self.voice_speed = 0.8
        self.api_key = ""
        self.hint_steps: List[Dict[str, Any]] = []
        self.completed_history: List[str] = []
        self.step_count = 0
        self.last_observe_at = 0.0
        self.observing = False

        self.detection_layer = "UIA"
        self.last_fg_hwnd = 0
        self.last_fg_title = ""
        self.last_process = ""

        self.dot_x = -100
        self.dot_y = -100
        self.target_bbox: Optional[List[int]] = None
        self.current_decision: Optional[Dict[str, Any]] = None
        self.baseline_crop: Optional[np.ndarray] = None
        self.last_miss_click: Optional[Tuple[int, int, float]] = None

        self._start_listeners()

    # ------------------------------------------------------------------
    # Live Window & UIA Context Reader
    # ------------------------------------------------------------------
    def _get_foreground_meta(self) -> Tuple[int, str, str]:
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if not hwnd:
                return (0, "", "")
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value or ""

            pid = ctypes.wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = ""
            if pid.value:
                try:
                    proc_name = psutil.Process(pid.value).name()
                except Exception:
                    proc_name = ""
            return (int(hwnd), title, proc_name)
        except Exception:
            return (0, "", "")

    def _collect_controls(
        self, root: Any, max_depth: int = 7, limit: int = 60
    ) -> List[Dict[str, Any]]:
        controls: List[Dict[str, Any]] = []
        if root is None:
            return controls
        try:
            queue_items: List[Tuple[Any, int]] = [(root, 0)]
            while queue_items and len(controls) < limit:
                node, depth = queue_items.pop(0)
                if depth > max_depth:
                    continue
                try:
                    name = (node.Name or "").strip()
                    auto_id = (node.AutomationId or "").strip()
                    ctype = (node.ControlTypeName or "").replace("Control", "")
                    rect = node.BoundingRectangle
                    if (name or auto_id) and rect and rect.width() > 2 and rect.height() > 2:
                        controls.append(
                            {
                                "name": name[:80],
                                "automationId": auto_id[:60],
                                "controlType": ctype,
                                "bbox": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                            }
                        )
                    if depth < max_depth:
                        for child in node.GetChildren():
                            queue_items.append((child, depth + 1))
                except Exception:
                    continue
        except Exception:
            pass
        return controls

    def _read_live_window_context(self) -> Dict[str, Any]:
        hwnd, title, proc_name = self._get_foreground_meta()
        controls: List[Dict[str, Any]] = []

        try:
            with auto.UIAutomationInitializerInThread():
                fg = auto.GetForegroundControl()
                if fg is not None:
                    controls.extend(self._collect_controls(fg, max_depth=6, limit=45))

                tray = auto.Control(searchDepth=2, ClassName="Shell_TrayWnd")
                if tray.Exists(0.1):
                    controls.extend(self._collect_controls(tray, max_depth=6, limit=30))
        except Exception:
            pass

        return {
            "hwnd": hwnd,
            "window_title": title,
            "process_name": proc_name,
            "controls": controls,
        }

    # ------------------------------------------------------------------
    # Live Screen Observation & Decision (observe -> decide -> act)
    # ------------------------------------------------------------------
    def analyze_current_screen(
        self, goal: str, completed_history: List[str]
    ) -> Dict[str, Any]:
        """Observe live Windows context, check UIA -> OCR -> Gemini Vision, return single next action."""
        sw = max(320, ctypes.windll.user32.GetSystemMetrics(0))
        sh = max(240, ctypes.windll.user32.GetSystemMetrics(1))

        ctx = self._read_live_window_context()
        title = ctx["window_title"]
        proc = ctx["process_name"]
        controls = ctx["controls"]

        print(
            f"[WAYLO OBSERVE] fg_window='{title}' process='{proc}' "
            f"controls={len(controls)} history_len={len(completed_history)} ai_key={bool(self.api_key)}"
        )

        # 1. Try Layer 1 (Live UIA Context-Aware Decision)
        decision = self._decide_from_live_uia(goal, completed_history, title, proc, controls)
        layer = "UIA"

        # 2. Try Layer 2 (On-Device OCR Fallback) if UIA didn't locate a target
        if decision is None:
            ocr_decision = self._decide_via_ocr(goal, completed_history, title, proc)
            if ocr_decision is not None:
                decision = ocr_decision
                layer = "OCR"

        # 3. Escalate to Layer 3 (Live Screenshot + Groq/Gemini Vision /api/waylo-vision)
        if decision is None:
            vision_decision = self._escalate_to_gemini_vision(
                goal, completed_history, title, proc, controls, sw, sh
            )
            if vision_decision is not None:
                decision = vision_decision
                src = vision_decision.get("source", "")
                layer = f"Vision({src})" if src in ("gemini_vision", "groq_vision") else "Cache/Fallback"

        if decision is None:
            decision = {
                "done": False,
                "instruction": "Click the highlighted area to continue.",
                "target_label": "Target",
                "bbox": [sw // 2 - 30, sh // 2 - 30, sw // 2 + 30, sh // 2 + 30],
            }
            layer = "Fallback"

        bbox = decision.get("bbox") or [sw // 2 - 25, sh // 2 - 25, sw // 2 + 25, sh // 2 + 25]
        print(
            f"[WAYLO DECIDE]  layer='{layer}' target='{decision.get('target_label')}' "
            f"bbox={bbox} done={decision.get('done')} instr='{decision.get('instruction')}'"
        )

        decision["layer"] = layer
        decision["window_title"] = title
        decision["process_name"] = proc
        return decision

    def _find_control_match(
        self, controls: List[Dict[str, Any]], candidates: List[str]
    ) -> Optional[Dict[str, Any]]:
        cands = [c.lower() for c in candidates if c]
        for pass_exact in (True, False):
            for ctrl in controls:
                n = (ctrl.get("name") or "").lower()
                aid = (ctrl.get("automationId") or "").lower()
                for cand in cands:
                    if pass_exact:
                        if n == cand or aid == cand:
                            return ctrl
                    else:
                        if cand in n or cand in aid:
                            return ctrl
        return None

    def _decide_from_live_uia(
        self,
        goal: str,
        history: List[str],
        title: str,
        proc: str,
        controls: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        g = goal.lower()
        t_low = title.lower()
        p_low = proc.lower()

        # Check Chrome Profile Picker popup ("Who's using Chrome?")
        if "chrome" in p_low and ("who's using chrome" in t_low or "profile" in t_low):
            prof = self._find_control_match(controls, ["Person", "Profile", "Continue", "Guest"])
            if prof:
                return {
                    "done": False,
                    "instruction": "Click your Chrome profile first to open the browser.",
                    "target_label": prof["name"] or "Chrome Profile",
                    "bbox": prof["bbox"],
                }

        # Goal: Open YouTube / Search on YouTube
        if "youtube" in g:
            if "youtube" in t_low and "chrome" in p_low:
                return {
                    "done": True,
                    "instruction": "YouTube is already open on your screen!",
                    "target_label": "YouTube",
                    "bbox": [0, 0, 0, 0],
                }
            if "chrome" in p_low:
                addr = self._find_control_match(controls, ["Address and search bar", "OmniboxViewViews", "Search"])
                if addr:
                    return {
                        "done": False,
                        "instruction": "Chrome is open! Click the Address Bar and type youtube.com, then press Enter.",
                        "target_label": "Address Bar",
                        "bbox": addr["bbox"],
                    }
            # Otherwise look for Chrome on taskbar
            chrome_btn = self._find_control_match(controls, ["Google Chrome", "Chrome"])
            if chrome_btn:
                return {
                    "done": False,
                    "instruction": "Click Google Chrome on your taskbar.",
                    "target_label": "Google Chrome",
                    "bbox": chrome_btn["bbox"],
                }

        # Goal: Dark Mode / Windows Settings
        if "dark" in g or "setting" in g or "personaliz" in g:
            if "systemsettings" in p_low or "settings" in t_low:
                if "dark" in g or "personaliz" in g:
                    dark_el = self._find_control_match(controls, ["Dark"])
                    if dark_el and ("color" in t_low or any("Personalization" in h for h in history)):
                        return {
                            "done": False,
                            "instruction": "Click Dark to enable Dark Mode.",
                            "target_label": "Dark",
                            "bbox": dark_el["bbox"],
                        }
                    colors_el = self._find_control_match(controls, ["Colors"])
                    if colors_el:
                        return {
                            "done": False,
                            "instruction": "Click Colors in Personalization.",
                            "target_label": "Colors",
                            "bbox": colors_el["bbox"],
                        }
                    pers_el = self._find_control_match(controls, ["Personalization"])
                    if pers_el:
                        return {
                            "done": False,
                            "instruction": "Click Personalization on the left sidebar.",
                            "target_label": "Personalization",
                            "bbox": pers_el["bbox"],
                        }
                elif len(history) > 0:
                    return {
                        "done": True,
                        "instruction": "Windows Settings is open!",
                        "target_label": "Settings",
                        "bbox": [0, 0, 0, 0],
                    }

            # Start Menu open -> look for Settings icon
            settings_el = self._find_control_match(controls, ["Settings"])
            if settings_el and ("start" in t_low or "search" in t_low or "shellexperience" in p_low or "startmenu" in p_low):
                return {
                    "done": False,
                    "instruction": "Click Settings in the Start Menu.",
                    "target_label": "Settings",
                    "bbox": settings_el["bbox"],
                }

            start_el = self._find_control_match(controls, ["StartButton", "Start"])
            if start_el:
                return {
                    "done": False,
                    "instruction": "Click the Start button on your Windows taskbar.",
                    "target_label": "Start",
                    "bbox": start_el["bbox"],
                }

        # Goal: Wi-Fi
        if "wifi" in g or "wi-fi" in g or "network" in g:
            connect_el = self._find_control_match(controls, ["Connect"])
            if connect_el:
                return {
                    "done": False,
                    "instruction": "Click Connect to join the Wi-Fi network.",
                    "target_label": "Connect",
                    "bbox": connect_el["bbox"],
                }
            wifi_el = self._find_control_match(controls, ["Manage Wi-Fi connections", "Wi-Fi"])
            if wifi_el and "controlcenter" in p_low:
                return {
                    "done": False,
                    "instruction": "Click Wi-Fi to view available networks.",
                    "target_label": "Wi-Fi",
                    "bbox": wifi_el["bbox"],
                }
            tray_el = self._find_control_match(controls, ["ControlCenterButton", "Quick Settings", "SystemTrayIcon"])
            if tray_el:
                return {
                    "done": False,
                    "instruction": "Click the Wi-Fi / Volume tray in the bottom-right taskbar.",
                    "target_label": "Quick Settings",
                    "bbox": tray_el["bbox"],
                }

        # Match against any provided hint_steps next candidate if its UIA control is visible live
        step_idx = min(len(history), max(0, len(self.hint_steps) - 1))
        if self.hint_steps:
            st = self.hint_steps[step_idx]
            names = [str(n) for n in (st.get("uiElementNames") or [st.get("buttonEnglish", "")]) if n]
            match = self._find_control_match(controls, names)
            if match:
                return {
                    "done": False,
                    "instruction": st.get("instruction") or f"Click {match['name']}",
                    "target_label": st.get("bilingualButton") or match["name"],
                    "bbox": match["bbox"],
                }

        return None

    def _decide_via_ocr(
        self, goal: str, history: List[str], title: str, proc: str
    ) -> Optional[Dict[str, Any]]:
        if self.ocr_engine is None or not self.hint_steps:
            return None
        step_idx = min(len(history), len(self.hint_steps) - 1)
        st = self.hint_steps[step_idx]
        candidates = [
            str(n).strip().lower()
            for n in ((st.get("uiElementNames") or []) + [st.get("buttonEnglish", "")])
            if str(n).strip()
        ]
        if not candidates:
            return None

        shot = self._capture_screen_pil()
        if shot is None:
            return None
        try:
            results, _ = self.ocr_engine(np.array(shot))
            for box, text, conf in (results or []):
                t_low = str(text or "").strip().lower()
                if not t_low or float(conf or 0) < 0.58:
                    continue
                if any(c in t_low or t_low in c for c in candidates if len(c) >= 3):
                    xs = [int(pt[0]) for pt in box]
                    ys = [int(pt[1]) for pt in box]
                    return {
                        "done": False,
                        "instruction": st.get("instruction") or f"Click {text}",
                        "target_label": st.get("bilingualButton") or text,
                        "bbox": [min(xs), min(ys), max(xs), max(ys)],
                    }
        except Exception:
            pass
        return None

    def _escalate_to_gemini_vision(
        self,
        goal: str,
        history: List[str],
        title: str,
        proc: str,
        controls: List[Dict[str, Any]],
        sw: int,
        sh: int,
    ) -> Optional[Dict[str, Any]]:
        shot = self._capture_screen_pil()
        if shot is None:
            return None
        try:
            scale = min(1.0, 1280.0 / shot.width)
            resized = shot.resize((int(shot.width * scale), int(shot.height * scale)))
            buf = io.BytesIO()
            resized.save(buf, format="JPEG", quality=72)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")

            resp = requests.post(
                f"{PORTAL_BASE_URL}/api/waylo-vision",
                json={
                    "task": goal,
                    "imageBase64": b64,
                    "mimeType": "image/jpeg",
                    "lang": self.language,
                    "currentStepIndex": len(history),
                    "history": history,
                    "windowTitle": title,
                    "processName": proc,
                    "visibleControls": controls[:30],
                    "screenWidth": sw,
                    "screenHeight": sh,
                    "apiKey": self.api_key,
                },
                timeout=15,
            )
            data = resp.json()
            res = data.get("result") or {}
            bbox = res.get("bbox")
            if not (isinstance(bbox, list) and len(bbox) == 4):
                cx = int((float(res.get("x", 50)) / 100.0) * sw)
                cy = int((float(res.get("y", 50)) / 100.0) * sh)
                bbox = [cx - 25, cy - 25, cx + 25, cy + 25]

            return {
                "done": bool(res.get("done", res.get("isComplete", False))),
                "instruction": str(res.get("instruction") or "Click the highlighted button."),
                "target_label": str(res.get("target_label") or res.get("targetLabel") or "Target"),
                "bbox": [int(v) for v in bbox],
                "source": res.get("source", "fallback"),
            }
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Screen Capture & Region Diff Helpers
    # ------------------------------------------------------------------
    def _capture_screen_pil(self) -> Optional[Image.Image]:
        if mss is not None:
            try:
                with mss.mss() as sct:
                    mon = sct.monitors[1]
                    raw = sct.grab(mon)
                    return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            except Exception:
                pass
        try:
            from PIL import ImageGrab

            return ImageGrab.grab()
        except Exception:
            return None

    def _grab_region_array(self, bbox: List[int]) -> Optional[np.ndarray]:
        try:
            left, top, right, bottom = bbox
            pad = 24
            sw = ctypes.windll.user32.GetSystemMetrics(0)
            sh = ctypes.windll.user32.GetSystemMetrics(1)
            l = max(0, left - pad)
            t = max(0, top - pad)
            r = min(sw, right + pad)
            b = min(sh, bottom + pad)
            if r <= l or b <= t:
                return None
            if mss is not None:
                with mss.mss() as sct:
                    shot = sct.grab({"left": l, "top": t, "width": r - l, "height": b - t})
                    return np.asarray(shot)[:, :, :3][::4, ::4].astype(np.int16)
        except Exception:
            pass
        return None

    # ------------------------------------------------------------------
    # Dual-Verification Advance Loop (pynput + 300ms screen/UIA poll)
    # ------------------------------------------------------------------
    def _start_listeners(self) -> None:
        def on_click(x: int, y: int, button: mouse.Button, pressed: bool) -> None:
            if not pressed or button != mouse.Button.left:
                return
            with self.lock:
                if not self.active or self.observing:
                    return
                now = time.time()
                if now - self.last_observe_at < 0.45:
                    return

                hit = False
                if self.target_bbox is not None:
                    l, t, r, b = self.target_bbox
                    if (l - 25) <= x <= (r + 25) and (t - 25) <= y <= (b + 25):
                        hit = True
                elif abs(x - self.dot_x) <= 25 and abs(y - self.dot_y) <= 25:
                    hit = True

                if not hit:
                    self.last_miss_click = (x, y, now)
                    return

            # User clicked the red dot target -> wait 350ms for UI transition, then re-observe live screen!
            threading.Timer(0.35, self._advance_and_observe).start()

        listener = mouse.Listener(on_click=on_click)
        listener.daemon = True
        listener.start()

        threading.Thread(target=self._state_poll_loop, daemon=True).start()

    def _state_poll_loop(self) -> None:
        """Continuous 300ms foreground window + cropped-region diff polling."""
        while True:
            time.sleep(0.30)
            with self.lock:
                if not self.active or self.observing:
                    continue
                prev_hwnd = self.last_fg_hwnd
                prev_title = self.last_fg_title
                cur_bbox = self.target_bbox
                base_crop = self.baseline_crop
                since_obs = time.time() - self.last_observe_at
                miss_click = self.last_miss_click
                cur_dec = self.current_decision

            if since_obs < 0.8:
                continue

            hwnd, title, _ = self._get_foreground_meta()
            if hwnd and (hwnd != prev_hwnd or title != prev_title):
                # Active window or title changed (e.g. Start opened, Chrome navigated, popup appeared)
                self._advance_and_observe(record_previous=False)
                continue

            if cur_bbox is not None and base_crop is not None:
                cur_crop = self._grab_region_array(cur_bbox)
                if cur_crop is not None and cur_crop.shape == base_crop.shape:
                    mean_diff = float(np.mean(np.abs(cur_crop - base_crop)))
                    if mean_diff > 18.0 and miss_click and (time.time() - miss_click[2]) < 3.0:
                        if cur_dec:
                            self._maybe_record_self_correction(cur_dec, miss_click)
                        self._advance_and_observe()

    def _maybe_record_self_correction(
        self, decision: Dict[str, Any], miss_click: Tuple[int, int, float]
    ) -> None:
        mx, my, m_time = miss_click
        if time.time() - m_time > 3.5:
            return
        sw = max(1, ctypes.windll.user32.GetSystemMetrics(0))
        sh = max(1, ctypes.windll.user32.GetSystemMetrics(1))
        x_pct = round((mx / sw) * 100.0, 2)
        y_pct = round((my / sh) * 100.0, 2)
        label = str(decision.get("target_label") or "")
        if not label:
            return
        self.cache.save_correction(label, x_pct, y_pct, decision.get("process_name", ""))
        try:
            requests.post(
                f"{PORTAL_BASE_URL}/api/waylo-feedback",
                json={
                    "targetLabel": label,
                    "appName": decision.get("process_name", ""),
                    "x": x_pct,
                    "y": y_pct,
                },
                timeout=2,
            )
        except Exception:
            pass

    def start_task(self, payload: StartPayload) -> Dict[str, Any]:
        with self.lock:
            self.goal = payload.task.strip()
            self.language = payload.language or "en"
            self.voice_speed = float(payload.voiceSpeed or 0.8)
            self.api_key = (
                payload.apiKey
                or os.environ.get("GROQ_API_KEY", "")
                or os.environ.get("GEMINI_API_KEY", "")
            )
            self.hint_steps = payload.steps or []
            self.completed_history = []
            self.step_count = 0
            self.active = bool(self.goal)
            self.last_miss_click = None

        if self.active:
            threading.Thread(
                target=self._observe_decide_act, daemon=True
            ).start()
        return {"ok": True, "goal": self.goal}

    def stop_task(self) -> Dict[str, Any]:
        with self.lock:
            self.active = False
            self.target_bbox = None
            self.baseline_crop = None
            self.current_decision = None
        self.ui_queue.put(("hide", None))
        return {"ok": True}

    def _advance_and_observe(self, record_previous: bool = True) -> Dict[str, Any]:
        with self.lock:
            if not self.active or self.observing:
                return {"ok": False}
            if record_previous and self.current_decision:
                instr = str(self.current_decision.get("instruction") or "")
                if instr and (not self.completed_history or self.completed_history[-1] != instr):
                    self.completed_history.append(instr)
            self.last_miss_click = None

        threading.Thread(target=self._observe_decide_act, daemon=True).start()
        return {"ok": True}

    def _observe_decide_act(self) -> None:
        with self.lock:
            if not self.active or self.observing:
                return
            self.observing = True
            goal = self.goal
            history = list(self.completed_history)
            lang = self.language
            speed = self.voice_speed

        try:
            decision = self.analyze_current_screen(goal, history)
            hwnd, title, proc = self._get_foreground_meta()

            if decision.get("done"):
                with self.lock:
                    self.active = False
                    self.target_bbox = None
                    self.current_decision = decision
                    self.last_observe_at = time.time()
                self.ui_queue.put(("hide", None))
                self.speech.speak(str(decision.get("instruction") or "Task complete!"), lang, speed)
                return

            bbox = decision["bbox"]
            cx = (bbox[0] + bbox[2]) // 2
            cy = (bbox[1] + bbox[3]) // 2
            crop = self._grab_region_array(bbox)

            with self.lock:
                if not self.active:
                    return
                self.step_count += 1
                step_num = self.step_count
                self.dot_x, self.dot_y = cx, cy
                self.target_bbox = bbox
                self.baseline_crop = crop
                self.current_decision = decision
                self.detection_layer = str(decision.get("layer") or "UIA")
                self.last_fg_hwnd = hwnd
                self.last_fg_title = title
                self.last_process = proc
                self.last_observe_at = time.time()

            self.ui_queue.put(
                (
                    "show",
                    {
                        "x": cx,
                        "y": cy,
                        "stepNum": step_num,
                        "label": f"{decision.get('target_label', 'Click')} [{self.detection_layer}]",
                        "instruction": decision.get("instruction", ""),
                    },
                )
            )
            self.speech.speak(str(decision.get("instruction") or ""), lang, speed)
        finally:
            with self.lock:
                self.observing = False


class RedDotOverlayUI:
    """Transparent click-through tkinter window drawing the pulsing red dot + bilingual pill."""

    CHROMA = "#FF00FF"

    def __init__(self, ui_queue: "queue.Queue[Tuple[str, Any]]") -> None:
        self.ui_queue = ui_queue
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", self.CHROMA)

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self.root.geometry(f"{self.screen_w}x{self.screen_h}+0+0")
        self.root.configure(bg=self.CHROMA)

        self.canvas = tk.Canvas(
            self.root,
            width=self.screen_w,
            height=self.screen_h,
            bg=self.CHROMA,
            highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self._make_click_through()

        self.visible = False
        self.dot_x = 0
        self.dot_y = 0
        self.step_num = 1
        self.label = ""
        self.phase = 0.0

        self.root.after(40, self._tick)

    def _make_click_through(self) -> None:
        self.root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
        if hwnd == 0:
            hwnd = self.root.winfo_id()
        ex_style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd,
            GWL_EXSTYLE,
            ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE,
        )

    def _tick(self) -> None:
        while not self.ui_queue.empty():
            cmd, data = self.ui_queue.get_nowait()
            if cmd == "show" and isinstance(data, dict):
                self.visible = True
                self.dot_x = int(data["x"])
                self.dot_y = int(data["y"])
                self.step_num = int(data["stepNum"])
                self.label = str(data["label"])
                self.root.attributes("-topmost", True)
            elif cmd == "hide":
                self.visible = False

        self.canvas.delete("all")
        if self.visible:
            self.phase = (self.phase + 0.18) % (math.pi * 2)
            pulse = (math.sin(self.phase) * 0.5) + 0.5
            r_ring = int(18 + pulse * 14)

            x, y = self.dot_x, self.dot_y
            self.canvas.create_oval(
                x - r_ring, y - r_ring, x + r_ring, y + r_ring, outline="#E8341A", width=4
            )
            self.canvas.create_oval(x - 16, y - 16, x + 16, y + 16, fill="#FFFFFF", outline="")
            self.canvas.create_oval(x - 13, y - 13, x + 13, y + 13, fill="#E8341A", outline="")
            self.canvas.create_text(
                x, y, text=str(self.step_num), fill="#FFFFFF", font=("Segoe UI", 10, "bold")
            )

            pill_text = f"Step {self.step_num}: {self.label}"
            pw = max(155, len(pill_text) * 9 + 28)
            ph = 34
            px = max(12, min(self.screen_w - pw - 12, x - pw // 2))
            py = y - ph - 26 if y > self.screen_h - 120 else y + 26
            self.canvas.create_rectangle(
                px, py, px + pw, py + ph, fill="#111111", outline="#E8341A", width=2
            )
            self.canvas.create_text(
                px + pw // 2,
                py + ph // 2,
                text=pill_text,
                fill="#FFFFFF",
                font=("Segoe UI", 10, "bold"),
            )

        self.root.after(40, self._tick)

    def run(self) -> None:
        self.root.mainloop()


def create_app(controller: WayloWindowsController) -> FastAPI:
    app = FastAPI(title="Waylo Live Screen-Observing Windows Agent")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {
            "ok": True,
            "app": "waylo-windows-agent",
            "active": controller.active,
            "goal": controller.goal,
            "stepCount": controller.step_count,
            "detectionLayer": controller.detection_layer,
            "foregroundWindow": controller.last_fg_title,
            "processName": controller.last_process,
            "ocrEnabled": controller.ocr_engine is not None,
        }

    @app.post("/start")
    def start(payload: StartPayload) -> Dict[str, Any]:
        return controller.start_task(payload)

    @app.post("/stop")
    def stop() -> Dict[str, Any]:
        return controller.stop_task()

    @app.post("/next")
    def next_step() -> Dict[str, Any]:
        return controller._advance_and_observe()

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                await websocket.send_json(
                    {
                        "active": controller.active,
                        "goal": controller.goal,
                        "stepCount": controller.step_count,
                        "dotX": controller.dot_x,
                        "dotY": controller.dot_y,
                        "bbox": controller.target_bbox,
                        "detectionLayer": controller.detection_layer,
                        "foregroundWindow": controller.last_fg_title,
                        "processName": controller.last_process,
                    }
                )
                await asyncio.sleep(0.30)
        except WebSocketDisconnect:
            pass

    return app


def main() -> None:
    ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
    controller = WayloWindowsController(ui_queue)
    app = create_app(controller)

    server_thread = threading.Thread(
        target=lambda: uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning"),
        daemon=True,
    )
    server_thread.start()

    print("Waylo Live Screen-Observing Agent listening on http://127.0.0.1:8765")
    overlay = RedDotOverlayUI(ui_queue)
    overlay.run()


if __name__ == "__main__":
    main()
