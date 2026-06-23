#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KeyMapper - Tastatur-Macro-Programm (wie Razer Synapse)

Laeuft als Hintergrund-App mit Tray-Icon (unten rechts neben der Uhr).
- Belegt Tasten mit: Remap, Text-Macro, Tastenkombi, Website-Link, Programm-Start
- Startet automatisch mit Windows und laeuft im Hintergrund weiter,
  auch wenn das Einstellungs-Fenster geschlossen wird.

Tray-Menue (Rechtsklick auf das Icon):
  - Einstellungen oeffnen   -> Konfigurations-Oberflaeche im Browser
  - Aktiviert               -> Tastenbelegung an/aus
  - Mit Windows starten     -> Autostart an/aus
  - Beenden
"""

import json
import os
import sys
import threading
import webbrowser
import subprocess
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import keyboard
except ImportError:
    sys.exit("Modul 'keyboard' fehlt:  pip install keyboard")

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("Module 'pystray'/'pillow' fehlen:  pip install pystray pillow")

try:
    import webview  # natives Fenster (kein Browser)
except ImportError:
    sys.exit("Modul 'pywebview' fehlt:  pip install pywebview")

# ---------------------------------------------------------------------------
# Pfade - funktioniert als .py UND als gebaute .exe (PyInstaller)
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    RES_DIR = sys._MEIPASS                       # eingebettete ui.html
    DATA_DIR = os.path.dirname(sys.executable)   # profile.json neben .exe
else:
    RES_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = RES_DIR

PROFILE_PATH = os.path.join(DATA_DIR, "profile.json")
UI_PATH = os.path.join(RES_DIR, "ui.html")
HOST = "127.0.0.1"
PORT_RANGE = range(8731, 8741)   # erster freier Port wird genommen
PORT = None                      # zur Laufzeit belegt
URL = None

APP_NAME = "Macro"
LEGACY_NAMES = ["KeyMapper"]  # frueherer Name -> Autostart-Eintrag aufraeumen
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# ---------------------------------------------------------------------------
# Profil
# ---------------------------------------------------------------------------
DEFAULT_PROFILE = {"enabled": True, "mappings": {}, "mappings_fn": {},
                   "hypershift_key": "caps lock", "layout": None,
                   "autostart_setup_done": False}
_lock = threading.Lock()
_hyper_active = False  # True solange die HyperShift-Taste gehalten wird


def detect_layout():
    """Liest das aktive Windows-Tastaturlayout aus -> Layout-Code (de/us/...)."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        thread_id = user32.GetWindowThreadProcessId(hwnd, None)
        hkl = user32.GetKeyboardLayout(thread_id)
        lang = hkl & 0xFFFF
        return {
            0x0407: "de", 0x0807: "de", 0x0C07: "de",   # Deutsch / AT / CH
            0x0409: "us", 0x0809: "uk",                  # English US / UK
            0x040C: "fr", 0x080C: "fr",                  # Franzoesisch
            0x0410: "it", 0x040A: "es",
        }.get(lang, "us")
    except Exception:
        return "us"


def load_profile():
    if os.path.exists(PROFILE_PATH):
        try:
            # utf-8-sig: toleriert ein evtl. vorhandenes BOM
            with open(PROFILE_PATH, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            data.setdefault("enabled", True)
            data.setdefault("mappings", {})
            data.setdefault("mappings_fn", {})
            data.setdefault("hypershift_key", "caps lock")
            data.setdefault("layout", None)
            data.setdefault("autostart_setup_done", False)
            return data
        except Exception:
            pass
    return dict(DEFAULT_PROFILE)


def save_profile(data):
    try:
        with open(PROFILE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


profile = load_profile()

# ---------------------------------------------------------------------------
# Autostart (Windows-Registry)
# ---------------------------------------------------------------------------
def _launch_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    return f'"{sys.executable}" "{os.path.abspath(__file__)}" --background'


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enable):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if enable:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Tasten-Hooks
# ---------------------------------------------------------------------------
def _make_action(action):
    t = action.get("type")
    v = action.get("value", "")
    if t in ("remap", "hotkey"):
        return lambda: keyboard.send(v)
    if t == "text":
        return lambda: keyboard.write(v)
    if t == "run":
        return lambda: subprocess.Popen(v, shell=True)
    if t == "web":
        url = v if "://" in v else "https://" + v
        # os.startfile oeffnet immer im Standard-Browser des Systems (Haupt-Browser)
        return lambda: os.startfile(url)
    return lambda: None


def _valid(action):
    return bool(action and action.get("type"))


def _hyper_handler(event):
    """Merkt sich, ob die HyperShift-Taste gerade gedrueckt ist."""
    global _hyper_active
    _hyper_active = (event.event_type == "down")


def apply_hooks():
    with _lock:
        global _hyper_active
        _hyper_active = False
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        if not profile.get("enabled", True):
            return

        base = {k: a for k, a in profile.get("mappings", {}).items() if _valid(a)}
        fn = {k: a for k, a in profile.get("mappings_fn", {}).items() if _valid(a)}
        hskey = profile.get("hypershift_key") or "caps lock"

        # HyperShift-Taste verfolgen + ihre normale Wirkung unterdruecken
        if fn:
            try:
                keyboard.hook_key(hskey, _hyper_handler, suppress=True)
            except Exception:
                pass

        for key in set(base) | set(fn):
            try:
                if key in base:
                    # Hat Basis-Belegung: ein Hook entscheidet je nach Ebene
                    base_act = _make_action(base[key])
                    fn_act = _make_action(fn[key]) if key in fn else None

                    def handler(b=base_act, f=fn_act):
                        if f and _hyper_active:
                            f()
                        else:
                            b()
                    keyboard.add_hotkey(key, handler, suppress=True,
                                        trigger_on_release=False)
                else:
                    # Nur Fn-Ebene -> als Kombi "hskey+taste"; normale Taste bleibt normal
                    keyboard.add_hotkey(hskey + "+" + key, _make_action(fn[key]),
                                        suppress=True, trigger_on_release=False)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Webserver / API (nur fuer die Einstellungs-Oberflaeche)
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                with open(UI_PATH, "r", encoding="utf-8") as f:
                    self._send(200, f.read(), "text/html")
            except FileNotFoundError:
                self._send(500, "ui.html nicht gefunden", "text/plain")
        elif self.path == "/api/profile":
            resp = dict(profile)
            resp["detected_layout"] = detect_layout()
            self._send(200, json.dumps(resp, ensure_ascii=False))
        elif self.path == "/api/ping":
            self._send(200, "macro", "text/plain")
        elif self.path == "/api/show":
            show_ui()
            self._send(200, "ok", "text/plain")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        if self.path == "/api/profile":
            try:
                new = json.loads(raw)
                profile["enabled"] = bool(new.get("enabled", True))
                profile["mappings"] = new.get("mappings", {})
                profile["mappings_fn"] = new.get("mappings_fn", {})
                profile["hypershift_key"] = new.get(
                    "hypershift_key", profile.get("hypershift_key", "caps lock"))
                profile["layout"] = new.get("layout", profile.get("layout"))
                save_profile(profile)
                apply_hooks()
                if tray_icon:
                    tray_icon.update_menu()
                self._send(200, json.dumps({"ok": True}))
            except Exception as e:
                self._send(400, json.dumps({"ok": False, "error": str(e)}))
        else:
            self._send(404, "not found", "text/plain")


def _hit(port, path, timeout=0.4):
    """Kurzer HTTP-Aufruf an eine evtl. laufende Instanz."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=timeout) as r:
            return r.read().strip()
    except Exception:
        return None


def find_running_instance():
    """Sucht eine bereits laufende Macro-Instanz im Port-Bereich."""
    for p in PORT_RANGE:
        if _hit(p, "/api/ping") == b"macro":
            return p
    return None


def start_server():
    """Bindet den ersten freien Port aus PORT_RANGE."""
    global PORT, URL
    last_err = None
    for p in PORT_RANGE:
        try:
            srv = ThreadingHTTPServer((HOST, p), Handler)
            PORT, URL = p, f"http://{HOST}:{p}/"
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv
        except OSError as e:
            last_err = e
    raise last_err


# ---------------------------------------------------------------------------
# Tray-Icon
# ---------------------------------------------------------------------------
tray_icon = None
window = None        # natives pywebview-Fenster (None = Browser-Fallback)
_quitting = False    # True = wirklich beenden (nicht nur verstecken)
_stop_event = threading.Event()  # haelt main() im Fallback-Modus am Leben


def show_ui():
    """Oberflaeche zeigen - natives Fenster oder Browser-Fallback."""
    if window is not None:
        try:
            window.show()
            window.restore()
        except Exception:
            pass
    elif URL:
        webbrowser.open(URL)


def make_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    green = (68, 214, 44, 255)
    d.rounded_rectangle([6, 16, 58, 48], radius=7, outline=green, width=3)
    for x in (15, 26, 37, 48):
        d.rounded_rectangle([x - 4, 23, x + 1, 28], radius=1, fill=green)
    d.rounded_rectangle([22, 36, 42, 41], radius=2, fill=green)  # Leertaste
    return img


def on_open(icon, item):
    show_ui()


def on_window_closing():
    """Schliessen des Fensters faengt ab: nur verstecken, App laeuft weiter."""
    if _quitting:
        return True            # echtes Beenden zulassen
    window.hide()
    return False               # Schliessen abbrechen -> nur ausblenden


def on_toggle_enabled(icon, item):
    profile["enabled"] = not profile.get("enabled", True)
    save_profile(profile)
    apply_hooks()
    icon.update_menu()


def on_toggle_autostart(icon, item):
    set_autostart(not autostart_enabled())
    icon.update_menu()


def on_quit(icon, item):
    global _quitting
    _quitting = True
    try:
        keyboard.unhook_all()
    except Exception:
        pass
    icon.stop()
    if window:
        try:
            window.destroy()
        except Exception:
            pass
    _stop_event.set()


def build_tray():
    global tray_icon
    menu = pystray.Menu(
        pystray.MenuItem("Einstellungen oeffnen", on_open, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Aktiviert", on_toggle_enabled,
                         checked=lambda i: profile.get("enabled", True)),
        pystray.MenuItem("Mit Windows starten", on_toggle_autostart,
                         checked=lambda i: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Beenden", on_quit),
    )
    tray_icon = pystray.Icon(APP_NAME, make_image(), "Macro", menu)
    return tray_icon


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
def main():
    background = "--background" in sys.argv

    # Nur eine Instanz: laeuft schon eine, deren Fenster zeigen und beenden
    existing = find_running_instance()
    if existing is not None:
        if not background:
            _hit(existing, "/api/show")
        return

    # Alte Autostart-Eintraege unter frueherem Namen entfernen
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            for legacy in LEGACY_NAMES:
                try:
                    winreg.DeleteValue(k, legacy)
                except FileNotFoundError:
                    pass
    except OSError:
        pass

    # Autostart beim allerersten Start automatisch einrichten
    if not profile.get("autostart_setup_done"):
        set_autostart(True)
        profile["autostart_setup_done"] = True
        save_profile(profile)

    apply_hooks()
    start_server()

    # Tray-Icon im Hintergrund-Thread (haelt App am Leben, Fenster ist nur Bedienung)
    icon = build_tray()
    icon.run_detached()

    # Natives Fenster erstellen. Beim Autostart versteckt starten (kein Popup),
    # beim manuellen Start sichtbar. Fehlt die WebView2-Runtime -> Browser-Fallback.
    global window
    try:
        window = webview.create_window(
            "Macro",
            URL,
            width=1060,
            height=660,
            min_size=(840, 540),
            background_color="#0a0d0b",
            hidden=background,
        )
        window.events.closing += on_window_closing
        webview.start()  # blockiert bis echtes Beenden (window.destroy)
    except Exception:
        # Kein WebView2 vorhanden: Oberflaeche im Standardbrowser, Tray haelt App aktiv
        window = None
        if not background:
            show_ui()
        _stop_event.wait()


if __name__ == "__main__":
    main()
