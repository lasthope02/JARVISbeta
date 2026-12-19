"""Jarvis Link: il ponte con l'estensione del browser (cartella `estensione/`).

L'estensione legge la pagina visibile (pulsanti, link, campi, icone anche SENZA nome, con un indizio tipo «cerca»/«riproduci»)
e la passa a Jarvis su ws://127.0.0.1:8765/ext. Qui le posizioni della pagina diventano pixel dello schermo, così il
cursore clicca esattamente sull'elemento invece di indovinare da uno screenshot.

Sicurezza: si accettano SOLO connessioni con origine moz-extension:// o chrome-extension:// (una pagina web qualsiasi non
può fingersi l'estensione); l'estensione è di sola lettura e non riporta mai il contenuto dei campi password.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import platform
import time

log = logging.getLogger("jarvis.link")
IS_WIN = platform.system() == "Windows"

_STATE: dict = {"ws": None, "loop": None, "agent": "", "since": 0.0, "last_ok": 0.0}
_PENDING: dict[int, asyncio.Future] = {}
_IDS = itertools.count(1)
ROLE_TYPE = {"link": "HyperlinkControl", "button": "ButtonControl", "textbox": "EditControl", "searchbox": "EditControl",
             "combobox": "ComboBoxControl", "checkbox": "CheckBoxControl", "radio": "RadioButtonControl",
             "switch": "CheckBoxControl", "tab": "TabItemControl", "menuitem": "MenuItemControl", "option": "ListItemControl",
             "video": "ButtonControl"}
HINT_NAMES = {"cerca": "cerca (icona lente di ingrandimento, ricerca)", "riproduci": "riproduci (icona play)", "pausa": "pausa (icona)",
              "chiudi": "chiudi (icona X della pagina)", "menu": "menu (icona)", "schermo intero": "schermo intero (icona)",
              "avanti": "avanti (icona)", "indietro": "indietro (icona)", "profilo": "profilo (icona)",
              "volume": "volume (icona)", "impostazioni": "impostazioni (icona)", "condividi": "condividi (icona)",
              "mi piace": "mi piace (icona)", "notifiche": "notifiche (icona)", "carrello": "carrello (icona)"}


# ------------------------------------------------------------------ lato server (asyncio)
async def serve(websocket):
    """Endpoint /ext del server: una sola estensione alla volta (l'ultima che si collega)."""
    origin = (websocket.headers.get("origin") or "").lower()
    if not origin.startswith(("moz-extension://", "chrome-extension://")):
        log.warning("Jarvis Link: rifiutata connessione da origine %r", origin)
        await websocket.close(code=1008)
        return
    await websocket.accept()
    _STATE.update({"ws": websocket, "loop": asyncio.get_running_loop(), "since": time.time()})
    log.info("Jarvis Link collegato (%s)", origin.split("://")[0])
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("type") == "hello":
                _STATE["agent"] = str(msg.get("agent", ""))[:120]
            elif msg.get("type") == "reply":
                fut = _PENDING.pop(int(msg.get("id", 0)), None)
                if fut and not fut.done():
                    fut.set_result(msg.get("data"))
    except Exception:  # noqa: BLE001
        pass
    finally:
        if _STATE.get("ws") is websocket:
            _STATE["ws"] = None
            log.info("Jarvis Link scollegato")


async def _ask(cmd: str, args: dict, timeout: float):
    ws = _STATE.get("ws")
    if not ws:
        return None
    i = next(_IDS)
    fut = asyncio.get_running_loop().create_future()
    _PENDING[i] = fut
    try:
        await ws.send_text(json.dumps({"id": i, "cmd": cmd, "args": args}))
        return await asyncio.wait_for(fut, timeout)
    except Exception:  # noqa: BLE001
        return None
    finally:
        _PENDING.pop(i, None)


def connected() -> bool:
    return _STATE.get("ws") is not None


def request(cmd: str, args: dict | None = None, timeout: float = 0.8):
    """Domanda sincrona all'estensione (dai thread di Jarvis). None se non collegata o se non risponde in tempo."""
    loop = _STATE.get("loop")
    if not _STATE.get("ws") or not loop:
        return None
    try:
        if asyncio.get_running_loop() is loop:
            return None                                  # mai bloccare il ciclo del server da dentro se stesso
    except RuntimeError:
        pass
    try:
        out = asyncio.run_coroutine_threadsafe(_ask(cmd, args or {}, timeout), loop).result(timeout + 0.3)
    except Exception:  # noqa: BLE001
        return None
    if out and not out.get("error"):
        _STATE["last_ok"] = time.time()
    return out


# ------------------------------------------------------------------ pagina → schermo
def _win_rect(h):
    import ctypes
    from ctypes import wintypes
    import winkeys
    r = wintypes.RECT()
    winkeys.user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def viewport_origin(vp: dict, h) -> tuple[float, float, float] | None:
    """(x0, y0, scala): angolo in alto a sinistra della pagina sullo schermo e pixel di schermo per pixel CSS.
    Firefox dà la posizione esatta (mozInnerScreenX/Y); per gli altri browser la ricavo dalla finestra. Se il risultato
    non sta dentro la finestra, NON lo uso (meglio nessun elemento che un clic nel punto sbagliato)."""
    try:
        wl, wt, wr, wb = _win_rect(h)
    except Exception:  # noqa: BLE001
        return None
    dpr = float(vp.get("dpr") or 1)
    iw, ih = float(vp.get("innerWidth") or 0), float(vp.get("innerHeight") or 0)
    cands = []
    if vp.get("mozX") is not None and vp.get("mozY") is not None:
        cands.append((float(vp["mozX"]) * dpr, float(vp["mozY"]) * dpr, dpr))
    ow = float(vp.get("outerWidth") or 0)
    if ow > 0:
        k = (wr - wl) / ow                               # pixel di finestra per pixel CSS (qualsiasi DPI)
        vw, vh = iw * k, ih * k
        side = max(0.0, ((wr - wl) - vw) / 2)
        cands.append((wl + side, wb - side - vh, k))
    for x0, y0, k in cands:
        if wl - 12 <= x0 and y0 >= wt - 12 and x0 + iw * k <= wr + 12 and y0 + ih * k <= wb + 12:
            return x0, y0, k
    log.info("Jarvis Link: posizione della pagina incoerente con la finestra, non la uso (%s)", cands)
    return None


def _same_window(data: dict, h) -> bool:
    """La scheda che ha risposto è proprio quella della finestra davanti? (titolo della finestra = titolo della pagina)"""
    try:
        import winkeys
        wt = (winkeys.window_title(h) or "").lower()
        pt = (data.get("title") or (data.get("tab") or {}).get("title") or "").lower().strip()
        return not pt or wt.startswith(pt[:40]) or pt[:40] in wt
    except Exception:  # noqa: BLE001
        return False


def elements(h, region=None) -> list[dict] | None:
    """Elementi della pagina visibile in coordinate di schermo, nel formato di vision.ui_elements
    ({"type","name","rect"} + "hint", "web"). None = estensione non disponibile (si usa UI Automation come prima)."""
    if not connected() or not h:
        return None
    data = request("elements", {"max": 400})
    if not data or data.get("error") or not _same_window(data, h):
        return None
    org = viewport_origin(data.get("viewport") or {}, h)
    if not org:
        return None
    x0, y0, k = org
    out = []
    for e in data.get("elements") or []:
        l, t = x0 + e["x"] * k, y0 + e["y"] * k
        r, b = l + e["w"] * k, t + e["h"] * k
        if region:
            cx, cy = (l + r) / 2, (t + b) / 2
            if not (region[0] <= cx < region[2] and region[1] <= cy < region[3]):
                continue
        name = (e.get("name") or "").strip()
        hint = e.get("hint") or ""
        if not name:
            name = HINT_NAMES.get(hint, "")
        elif hint and hint not in name.lower():
            name = f"{name} ({hint})"
        if not name and e.get("role") not in ("textbox", "searchbox"):
            name = "(icona senza nome)"
        out.append({"type": ROLE_TYPE.get(e.get("role"), "ButtonControl"), "name": name[:90] or "(campo senza nome)",
                    "rect": (int(l), int(t), int(r), int(b)), "hint": hint, "web": True})
    return out


def viewport_rect(h) -> tuple[int, int, int, int] | None:
    data = request("focus")
    if not data or data.get("error"):
        return None
    vp = data.get("viewport") or {}
    org = viewport_origin(vp, h)
    if not org:
        return None
    x0, y0, k = org
    return int(x0), int(y0), int(x0 + vp["innerWidth"] * k), int(y0 + vp["innerHeight"] * k)


def focus(h) -> dict | None:
    """Campo con il fuoco nella pagina: {"editable", "password", "name", "value"} (mai il contenuto delle password)."""
    if not connected():
        return None
    data = request("focus", timeout=0.4)
    if not data or data.get("error") or not _same_window(data, h):
        return None
    return data.get("focus")


def status() -> dict:
    return {"collegato": connected(), "browser": "Firefox" if "firefox" in _STATE.get("agent", "").lower() else
            ("Chrome/Edge" if _STATE.get("agent") else ""), "da": _STATE.get("since")}
