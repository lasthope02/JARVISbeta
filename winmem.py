"""Memoria delle finestre aperte, in ordine: «finestra 1, finestra 2…», «quell'altra», «quella di prima».

Ogni finestra dell'utente riceve un numero nell'ordine in cui è comparsa (per programma: Firefox 1, Firefox 2…).
Quando una si chiude, le altre scalano. Un piccolo thread annota anche quale finestra era davanti prima, così
«torna a quella di prima» funziona. Nelle chiusure, se il riferimento è ambiguo, Jarvis CHIEDE il numero.
"""
from __future__ import annotations

import logging
import platform
import threading
import time

log = logging.getLogger("jarvis.finestre")
IS_WIN = platform.system() == "Windows"

ORDER: list[int] = []            # hwnd nell'ordine di comparsa
FG_HISTORY: list[int] = []       # ultime finestre state davanti (la più recente in fondo)
CHOICE: dict = {}                # domanda in sospeso «quale, la 1 o la 2?»: {"action", "cands", "t"}
_STARTED = False
_LOCK = threading.Lock()


def _visible_user_windows() -> list[int]:
    """Finestre «vere» dell'utente, nell'ordine Z (davanti → dietro). Niente Jarvis, niente finestre di servizio."""
    import ctypes
    from ctypes import wintypes
    import winkeys
    u = winkeys.user32
    jw = winkeys.find_jarvis_window()
    out: list[int] = []
    dwm = ctypes.WinDLL("dwmapi")

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if h == jw or not u.IsWindowVisible(h) or u.GetWindow(h, 4) or (u.GetWindowLongW(h, -20) & 0x80):
            return True
        cloaked = ctypes.c_int(0)                               # finestre «fantasma» delle app di Windows
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        t = winkeys.window_title(h)
        if not t or t in ("Program Manager", "J.A.R.V.I.S.", "Impostazioni", "Settings") or "j.a.r.v.i.s" in t.lower():
            return True
        out.append(h)
        return True

    u.EnumWindows(cb, 0)
    return out


def refresh() -> list[int]:
    """Aggiorna l'ordine: le nuove in fondo, le chiuse tolte. Restituisce l'ordine attuale."""
    if not IS_WIN:
        return []
    try:
        live = _visible_user_windows()
    except Exception:  # noqa: BLE001
        return list(ORDER)
    with _LOCK:
        alive = set(live)
        ORDER[:] = [h for h in ORDER if h in alive]
        for h in reversed(live):                                # quelle mai viste: in fondo (la più «vecchia» prima)
            if h not in ORDER:
                ORDER.append(h)
        FG_HISTORY[:] = [h for h in FG_HISTORY if h in alive]
        return list(ORDER)


def _watch():
    import winkeys
    while True:
        try:
            h = winkeys.user_window()
            if h and (not FG_HISTORY or FG_HISTORY[-1] != h):
                with _LOCK:
                    if h in FG_HISTORY:
                        FG_HISTORY.remove(h)
                    FG_HISTORY.append(h)
                    del FG_HISTORY[:-20]
                    if h not in ORDER:
                        ORDER.append(h)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)


def start():
    global _STARTED
    if _STARTED or not IS_WIN:
        return
    _STARTED = True
    refresh()
    threading.Thread(target=_watch, daemon=True, name="winmem").start()


def app_of(h) -> str:
    import winkeys
    return winkeys.window_exe(h).lower().replace(".exe", "")


def same_app(h) -> list[int]:
    """Le finestre dello stesso programma di h, numerate nell'ordine di comparsa."""
    a = app_of(h)
    return [x for x in refresh() if app_of(x) == a]


def by_app_name(name: str) -> list[int]:
    import winkeys
    n = name.lower().replace(" ", "")
    return [h for h in refresh() if n in app_of(h).replace(" ", "") or n in winkeys.window_title(h).lower().replace(" ", "")]


def describe(hs: list[int]) -> str:
    import winkeys
    return " · ".join(f"{i}: «{(winkeys.window_title(h) or '?')[:45]}»" for i, h in enumerate(hs, 1))


def previous(current: int | None) -> int | None:
    """La finestra che era davanti prima di quella attuale."""
    refresh()
    for h in reversed(FG_HISTORY):
        if h != current:
            return h
    return None


def close(h) -> bool:
    """Chiude con il CURSORE: porta davanti la finestra e clicca la sua X; se non la trova, chiusura normale
    (WM_CLOSE: se c'è lavoro non salvato è il programma a chiedere)."""
    import winkeys
    import ctypes
    from ctypes import wintypes
    winkeys.force_foreground(h)
    time.sleep(0.15)
    clicked = False
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(h)
            for c, _d in auto.WalkControl(win, maxDepth=6):
                if c.ControlTypeName == "ButtonControl" and (c.Name or "").strip().lower() in ("chiudi", "close"):
                    r = c.BoundingRectangle
                    wr = wintypes.RECT()
                    winkeys.user32.GetWindowRect(h, ctypes.byref(wr))
                    if r.width() > 5 and r.top - wr.top < 60:       # la X della barra del titolo
                        winkeys.click((r.left + r.right) // 2, (r.top + r.bottom) // 2, allow_caption=True)
                        clicked = True
                        break
    except Exception:  # noqa: BLE001
        clicked = False
    if not clicked:
        winkeys.user32.PostMessageW(h, 0x0010, 0, 0)
    for _ in range(12):
        time.sleep(0.12)
        if not winkeys.user32.IsWindow(h) or not winkeys.user32.IsWindowVisible(h):
            refresh()
            return True
    return False


def focus(h) -> bool:
    import winkeys
    return winkeys.force_foreground(h)
