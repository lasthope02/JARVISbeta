"""Verifica visiva delle azioni (prima/dopo), memoria dei bersagli già cliccati e richiesta di riprova.

Regole (volute dall'utente):
- Jarvis non dice mai «fatto» se lo schermo non è cambiato.
- Se non cambia nulla si ferma e chiede: «Non è cambiato nulla. Vuoi che riprovi?» — niente tentativi a raffica.
- Se l'utente dice sì, riprova con una strategia DIVERSA (agente visivo, doppio clic, tastiera…).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("jarvis.azioni")

ASK = "Nessun effetto visibile."   # solo nel registro/HUD: Jarvis NON si lamenta a voce (lo vede già l'utente)
LAST: dict = {}                  # ultima azione fatta (riuscita o no): «riprova» la rifà identica
RETRY: dict = {}                 # ultima azione senza effetto: {"kind", "target", "goal", "tried": [...], "t", "point"}
RETRY_TTL = 90.0
CACHE_PATH = Path(__file__).with_name("data") / "click_cache.json"
_CACHE: dict | None = None
_LOCK = threading.Lock()


# ------------------------------------------------------------------ prima / dopo
def sig(region=None):
    """Impronta dello schermo (grigio, 320×180) + titolo e finestra davanti."""
    try:
        from PIL import ImageGrab
        import vision
        import winkeys
        region = region or vision._monitor_of_foreground()
        img = ImageGrab.grab(bbox=region, all_screens=True).convert("L").resize((320, 180))
        h = winkeys.user32.GetForegroundWindow()
        return {"img": img, "title": winkeys.foreground_title(), "hwnd": h, "region": region}
    except Exception:  # noqa: BLE001
        return None


def diff(before, after, point=None) -> tuple[bool, str]:
    """True se è cambiato qualcosa di visibile. Guarda TUTTO lo schermo a blocchi (anche un campo piccolo che si apre
    in un angolo) e con più attenzione la zona intorno al punto cliccato."""
    if not before or not after:
        return True, "verifica non disponibile"
    if before["hwnd"] != after["hwnd"] or before["title"] != after["title"]:
        return True, f"ora in primo piano c'è «{after['title']}»"
    from PIL import ImageChops, ImageStat
    d = ImageChops.difference(before["img"], after["img"])
    W, H = d.size
    best = 0.0
    for gx in range(16):
        for gy in range(9):
            box = (gx * W // 16, gy * H // 9, (gx + 1) * W // 16, (gy + 1) * H // 9)
            best = max(best, ImageStat.Stat(d.crop(box)).mean[0])
    near = 0.0
    if point:
        l, t, r, b = before["region"]
        px, py = (point[0] - l) / max(1, r - l) * W, (point[1] - t) / max(1, b - t) * H
        box = (max(0, int(px - 25)), max(0, int(py - 18)), min(W, int(px + 25)), min(H, int(py + 18)))
        if box[2] > box[0] and box[3] > box[1]:
            near = ImageStat.Stat(d.crop(box)).mean[0]
    whole = ImageStat.Stat(d).mean[0]
    changed = best > 7 or near > 5 or whole > 1.0
    return changed, f"diff blocco {best:.1f}, vicino {near:.1f}, totale {whole:.1f}"


def wait_change(before, point=None, timeout: float = 0.9) -> tuple[bool, str]:
    """Aspetta SOLO finché serve: appena lo schermo cambia torna subito (di solito 0,1–0,3 s)."""
    if not before:
        return True, "verifica non disponibile"
    end = time.time() + timeout
    detail = ""
    while True:
        time.sleep(0.12)
        ok, detail = diff(before, sig(before["region"]), point)
        if ok or time.time() >= end:
            return ok, detail


def record(kind: str, target: str, how: str, where, t0: float, ok: bool, detail: str = ""):
    """Registro di ogni azione: cosa, su cosa, come, dove, quanto tempo, esito della verifica."""
    if isinstance(where, tuple) and len(where) == 2 and not kind.startswith(("riprova", "macro")):
        LAST.clear()
        LAST.update({"kind": kind, "target": target, "how": how, "point": (int(where[0]), int(where[1])), "t": time.time()})
    log.info("AZIONE %s «%s» via %s @%s in %.2fs → %s %s", kind, target[:60], how, where, time.time() - t0,
             ("OK" if kind.startswith("macro") else "OK (schermo cambiato)") if ok else
             ("NO" if kind.startswith("macro") else "NESSUN EFFETTO"), detail)


# ------------------------------------------------------------------ «vuoi che riprovi?»
def ask_retry(kind: str, target: str, goal: str, tried: str, point=None) -> str:
    RETRY.clear()
    RETRY.update({"kind": kind, "target": target, "goal": goal, "tried": [tried], "t": time.time(), "point": point})
    return ASK


def pending_retry() -> dict | None:
    """Cosa rifare a «riprova»: l'ultima azione senza effetto, oppure (se l'utente vede che non è andata) l'ultima azione."""
    if RETRY and time.time() - RETRY.get("t", 0) < RETRY_TTL:
        return RETRY
    RETRY.clear()
    if LAST and time.time() - LAST.get("t", 0) < RETRY_TTL:
        return {"kind": "stesso", "target": LAST.get("target", ""), "goal": "", "tried": [LAST.get("how", "")],
                "point": LAST.get("point"), "t": LAST["t"]}
    return None


YES_RE = re.compile(r"(?:(?:ok|okay|si|sì|certo|vai|dai|jarvis)[ ,]*)*(?:si|sì|riprova|riprovaci|prova ancora|ancora|rifallo|"
                    r"ritenta|prova di nuovo|fallo di nuovo|certo|vai|procedi|ok|okay)(?: pure| ancora| di nuovo| jarvis)?")
NO_RE = re.compile(r"(?:no|lascia (?:stare|perdere)|non importa|basta cosi|niente|lascia)(?: grazie| jarvis)?")


# ------------------------------------------------------------------ memoria dei bersagli cliccati
def _site_key(h) -> str:
    """Chiave della «pagina»: programma + sito (o titolo senza numeri), così l'icona si ritrova sulla stessa pagina."""
    try:
        import winkeys
        exe = winkeys.window_exe(h).lower()
        title = winkeys.window_title(h)
        site = ""
        if winkeys.is_browser(h):
            try:
                import webnav
                url = webnav.url_of(h) or ""
                m = re.match(r"(?:\w+://)?([^/]+)", url)
                site = m.group(1) if m else ""
            except Exception:  # noqa: BLE001
                site = ""
        if not site:
            site = re.sub(r"[\d()\[\]]+", "", title.split(" — ")[-1].split(" - ")[-1]).strip().lower()
        return f"{exe}|{site}"
    except Exception:  # noqa: BLE001
        return "?"


def _load():
    global _CACHE
    if _CACHE is None:
        try:
            _CACHE = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _CACHE = {}
    return _CACHE


def _save():
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(_CACHE, ensure_ascii=False, indent=0), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _norm_target(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", t.lower())).strip()


def remember(h, target: str, point):
    """Dopo un clic riuscito ricorda DOVE stava il bersaglio (in proporzione alla finestra)."""
    try:
        import winkeys
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        winkeys.user32.GetWindowRect(h, ctypes.byref(r))
        w, hh = max(1, r.right - r.left), max(1, r.bottom - r.top)
        fx, fy = (point[0] - r.left) / w, (point[1] - r.top) / hh
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return
        with _LOCK:
            c = _load()
            site = c.setdefault(_site_key(h), {})
            site[_norm_target(target)] = [round(fx, 4), round(fy, 4), int(time.time())]
            if re.search(r"\b(lente|ricerca|search|cerca)\b", _norm_target(target)):
                site["lente di ricerca"] = site[_norm_target(target)]      # la lente: la usa la macro di ricerca
            if len(c) > 300:
                for k in sorted(c, key=lambda k: max(v[2] for v in c[k].values()))[:50]:
                    c.pop(k, None)
            _save()
    except Exception:  # noqa: BLE001
        pass


def forget(h, target: str):
    with _LOCK:
        c = _load()
        c.get(_site_key(h), {}).pop(_norm_target(target), None)
        _save()


def recall(h, target: str):
    """Punto assoluto dove cliccare, se questo bersaglio è già stato cliccato con successo su questa pagina."""
    try:
        import winkeys
        import ctypes
        from ctypes import wintypes
        v = _load().get(_site_key(h), {}).get(_norm_target(target))
        if not v:
            return None
        r = wintypes.RECT()
        winkeys.user32.GetWindowRect(h, ctypes.byref(r))
        return int(r.left + v[0] * (r.right - r.left)), int(r.top + v[1] * (r.bottom - r.top))
    except Exception:  # noqa: BLE001
        return None
