"""Memoria visiva di Jarvis: osserva lo schermo in continuo, senza che tu glielo chieda.

Come funziona
- Ogni secondo e mezzo legge la finestra in primo piano con l'accessibilità di Windows (UI Automation):
  nomi e posizioni ESATTE di chat, pulsanti, link, schede, campi… (non fa screenshot e non manda nulla su internet).
- Ricorda le ultime finestre viste (WhatsApp, Discord, browser…), anche quando poi torni a parlare con Jarvis.
- Così, se dici «entra sulla chat di Costa» e Costa era visibile, sa già dov'è: porta davanti la finestra e clicca
  all'istante, senza guardare di nuovo e senza chiedere niente al cervello.
- Il cervello riceve un riassunto di cosa c'è sullo schermo solo quando la tua richiesta riguarda lo schermo.

Privacy: tutto resta in memoria (niente su disco), i campi password sono ignorati, la modalità ascolto lo mette in pausa,
e si spegne da PERSONALIZZA → INFO («Osserva lo schermo in continuo»).
"""
from __future__ import annotations

import logging
import platform
import re
import threading
import time

log = logging.getLogger("jarvis.watcher")
IS_WIN = platform.system() == "Windows"

MEMORY: dict[int, dict] = {}       # hwnd → {"title", "exe", "rect", "elements", "t"}
_lock = threading.Lock()
MAX_WINDOWS = 8
_started = False


# ---------------------------------------------------------------- lettura
def _window_info(hwnd: int) -> tuple[str, str, tuple[int, int, int, int]] | None:
    import ctypes
    from ctypes import wintypes

    import psutil
    u = ctypes.windll.user32
    if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
        return None
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(hwnd, buf, 512)
    title = buf.value.strip()
    if not title or "j.a.r.v.i.s" in title.lower():
        return None
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    if r.right - r.left < 120 or r.bottom - r.top < 120:
        return None
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        exe = psutil.Process(pid.value).name().lower().removesuffix(".exe")
    except Exception:  # noqa: BLE001
        exe = ""
    if exe in ("python", "pythonw", "explorer") and title.lower() in ("program manager", "tk"):
        return None
    return title, exe, (r.left, r.top, r.right, r.bottom)


def scan(hwnd: int, budget: float = 0.8) -> dict | None:
    """Legge una finestra e aggiorna la memoria. Restituisce la voce di memoria."""
    import vision
    info = _window_info(hwnd)
    if not info:
        return None
    title, exe, rect = info
    els = vision.ui_elements(rect, budget=budget, limit=160, hwnd=hwnd)
    entry = {"title": title, "exe": exe, "rect": rect, "elements": els, "t": time.time()}
    with _lock:
        MEMORY[hwnd] = entry
        if len(MEMORY) > MAX_WINDOWS:            # tengo solo le finestre viste più di recente
            for h in sorted(MEMORY, key=lambda k: MEMORY[k]["t"])[:len(MEMORY) - MAX_WINDOWS]:
                MEMORY.pop(h, None)
    return entry


def _loop():
    import ctypes
    u = ctypes.windll.user32
    last_hwnd, last_scan = 0, 0.0
    while True:
        try:
            import settings
            if settings.get("info", "screen_watch") and not _paused():
                h = u.GetForegroundWindow()
                now = time.time()
                # finestra nuova → la leggo subito; stessa finestra → la riaggiorno ogni 3 s (chat che scorrono, pagine…)
                if h and (h != last_hwnd or now - last_scan > 3):
                    if scan(h):
                        last_scan = now
                    last_hwnd = h
                with _lock:                         # dimentico le finestre chiuse
                    for k in [k for k in MEMORY if not u.IsWindow(k)]:
                        MEMORY.pop(k, None)
        except Exception as e:  # noqa: BLE001
            log.debug("osservatore: %s", e)
        time.sleep(1.5)


def _paused() -> bool:
    try:
        import server
        return server.brain.mode == "therapist"
    except Exception:  # noqa: BLE001
        return False


def start():
    global _started
    if IS_WIN and not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True, name="osservatore-schermo").start()


# ---------------------------------------------------------------- ricerca
APP_WORDS = {"whatsapp": "whatsapp", "discord": "discord", "telegram": "telegram", "spotify": "spotify", "steam": "steam",
             "firefox": "firefox", "chrome": "chrome", "edge": "msedge", "teams": "teams", "youtube": "youtube"}


def _norm(s: str) -> list[str]:
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w ]", " ", s).split()


def find(target: str, app: str | None = None) -> tuple[int, dict] | None:
    """Cerca nella memoria visiva l'elemento che si chiama `target` (prima il nome esatto, poi l'inizio, poi parole).
    app: 'whatsapp', 'discord'… per restringere la ricerca a quella finestra."""
    want = _norm(target)
    if not want:
        return None
    with _lock:
        wins = sorted(MEMORY.items(), key=lambda kv: kv[1]["t"], reverse=True)
    best = None
    for rank, (h, w) in enumerate(wins):
        if app and app not in w["exe"] and app not in w["title"].lower():
            continue
        for e in w["elements"]:
            name = _norm(e["name"])
            if not name:
                continue
            if name == want:
                q = 4
            elif name[:len(want)] == want:                        # «Costa Ieri ciao…» per «Costa»
                q = 3
            elif len(want) >= 2 and all(x in name for x in want):
                q = 1
            else:
                continue
            kind = {"ListItemControl": 3, "ButtonControl": 2, "HyperlinkControl": 2, "TabItemControl": 2,
                    "TreeItemControl": 2, "MenuItemControl": 2}.get(e["type"], 0)
            score = (q, -rank, kind, -e["rect"][1])
            if not best or score > best[0]:
                best = (score, h, e)
    if not best or best[0][0] < 1:
        return None
    return best[1], best[2]


def click(target: str, app: str | None = None) -> str | None:
    """Clicca un elemento già visto. Restituisce il messaggio per l'utente, oppure None se non l'ha mai visto."""
    if not IS_WIN:
        return None
    hit = find(target, app)
    if not hit:
        return None
    h, e = hit
    import winkeys
    winkeys.show_window(h)                     # porto davanti la finestra (anche se c'era Jarvis a schermo intero)
    time.sleep(0.35)
    fresh = scan(h, budget=0.6)                # ricontrollo la posizione: la finestra potrebbe essersi spostata
    if fresh:
        again = find(target, app or fresh["exe"])
        if again and again[0] == h:
            e = again[1]
    l, t, r, b = e["rect"]
    winkeys.click((l + r) // 2, (t + b) // 2)
    try:
        import tools
        tools.CTX["app"] = (MEMORY.get(h, {}).get("title", ""), time.time())
        tools.auto_background()
    except Exception:  # noqa: BLE001
        pass
    words = e["name"].split()
    n = len(_norm(target))
    return " ".join(words[:n]) if _norm(" ".join(words[:n])) == _norm(target) else " ".join(words[:4])


def summary(max_names: int = 30) -> str:
    """Riassunto di quello che Jarvis ha visto ultimamente (per il cervello)."""
    with _lock:
        wins = sorted(MEMORY.values(), key=lambda w: w["t"], reverse=True)[:3]
    out = []
    for w in wins:
        names = []
        for e in w["elements"]:
            n = e["name"][:40]
            if e["type"] != "TextControl" and n and n not in names:
                names.append(n)
        age = int(time.time() - w["t"])
        out.append(f"«{w['title'][:50]}» (visto {age} s fa): " + ", ".join(names[:max_names]))
    return " | ".join(out)
