"""Navigazione web e GUARDIANO DEI VIDEO.

NAVIGAZIONE (funziona su Google, Bing, DuckDuckGo, YouTube e nelle pagine normali)
- «apri il primo sito», «apri il terzo risultato», «apri l'ultimo link»
- «apri il secondo sito in una pagina nuova»      → nuova scheda, in primo piano
- «apri i primi 3 siti in pagine diverse»         → 3 schede nuove, resti dove sei
- «apri youtube, amazon e netflix in pagine diverse»
I risultati si leggono con UI Automation (i link veri della pagina, in ordine dall'alto), senza screenshot né AI.

GUARDIANO DEI VIDEO («fai partire il film», «avvia il video a schermo intero»)
1. trova il lettore video nella pagina (vista) e ricorda scheda, indirizzo e finestre aperte;
2. clicca play; se il clic apre una PUBBLICITÀ (nuova scheda, nuova finestra o la pagina che salta su un altro sito)
   la chiude / torna indietro e riprova, finché il video parte davvero (controlla che l'immagine si muova);
3. mette a schermo intero (tasto F, poi doppio clic) e verifica che lo sia;
4. ricontrolla più volte che il video stia andando, poi Jarvis dice solo «Buona visione» e va in stand-by.
Non chiude MAI la tua scheda: solo quelle nate dopo il clic.
"""
from __future__ import annotations

import logging
import re
import time

log = logging.getLogger("jarvis.web")

NAV_SKIP = {"immagini", "video", "notizie", "shopping", "maps", "libri", "voli", "finanza", "tutti", "strumenti", "accedi",
            "impostazioni", "privacy", "termini", "altro", "ricerca avanzata", "feedback", "guida", "images", "news",
            "sign in", "settings", "more", "tools", "pagina successiva", "successivo", "indietro", "avanti", "home",
            "salta al contenuto principale", "assistenza per l'accessibilità", "brevi", "short", "shorts"}
SUFFIXES = (" — Mozilla Firefox", " - Mozilla Firefox", " - Google Chrome", " - Microsoft Edge", " - Microsoft\u200b Edge",
            " - Brave", " - Opera", " - Vivaldi")
MOTION = 2.2          # differenza media (0-255) tra due istantanee: sopra = l'immagine si muove = il video va
AUDIO = 0.015         # picco audio del browser (0-1): sopra = si sente il video
BUSY = {"on": False, "since": 0.0, "cancel": False}
LAST_GUARD: dict = {}


def busy() -> bool:
    """True mentre il guardiano lavora: in quel momento nessun altro deve toccare mouse, tastiera o schede."""
    return BUSY["on"] and time.time() - BUSY["since"] < 180


def cancel():
    BUSY["cancel"] = True


class Stop(Exception):
    pass


def _check_cancel():
    if BUSY["cancel"]:
        raise Stop()


def _norm_tab(n: str) -> str:
    n = re.sub(r"^\(\d+\)\s*", "", n or "")
    n = re.sub(r"^[▶🔊🔇•\s]+", "", n)
    return re.sub(r"\s+", " ", n).strip().lower()[:60]


def browser_audio(exe: str, secs: float = 1.0) -> float | None:
    """Volume reale che esce dal browser in questo momento (0-1). None se non si può misurare."""
    try:
        import comtypes
        comtypes.CoInitialize()
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        base = exe.lower().removesuffix(".exe")
        meters = []
        for sess in AudioUtilities.GetAllSessions():
            try:
                if sess.Process and sess.Process.name().lower().removesuffix(".exe") == base:
                    meters.append(sess._ctl.QueryInterface(IAudioMeterInformation))
            except Exception:  # noqa: BLE001
                continue
        if not meters:
            return 0.0
        peak = 0.0
        for _ in range(10):
            peak = max(peak, max(m.GetPeakValue() for m in meters))
            time.sleep(secs / 10)
        return peak
    except Exception as e:  # noqa: BLE001
        log.info("audio del browser non misurabile: %s", e)
        return None


def is_playing(h, box) -> str | None:
    """«audio» se si sente il video, «immagine» se si muove; None se è fermo."""
    import winkeys
    a = browser_audio(winkeys.window_exe(h))
    if a is not None and a > AUDIO:
        return "audio"
    if motion(box) > MOTION:
        return "immagine"
    return None


def note(msg: str):
    """Conferma visibile nel Registro live della HUD."""
    log.info(msg)
    try:
        import tools
        if tools.ui_event:
            tools.ui_event({"type": "tool", "name": msg, "args": {}})
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ browser, schede, indirizzo
def browser_window():
    import winkeys
    h = winkeys.user_window()
    if h and winkeys.is_browser(h):
        return h
    ws = browser_windows()
    return next(iter(ws)) if ws else None


def browser_windows() -> set:
    import ctypes
    from ctypes import wintypes
    import winkeys
    out = set()
    jw = winkeys.find_jarvis_window()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if h != jw and winkeys.user32.IsWindowVisible(h) and not winkeys.user32.GetWindow(h, 4) and winkeys.window_title(h) \
                and winkeys.is_browser(h):
            out.add(h)
        return True
    winkeys.user32.EnumWindows(cb, 0)
    return out


def page_title(h) -> str:
    import winkeys
    t = winkeys.window_title(h)
    for s in SUFFIXES:
        t = t.replace(s, "")
    return re.sub(r"^\(\d+\)\s*", "", t).strip()


def rect(h):
    import tools
    return tools._win_rect(h)


def tabs(h) -> list[dict]:
    import vision
    l, t, r, b = rect(h)
    els = vision.ui_elements((l, t, r, t + 120), budget=1.2, limit=150, hwnd=h)
    return sorted([e for e in els if e["type"] == "TabItemControl"], key=lambda e: e["rect"][0])


def url_of(h) -> str | None:
    """Indirizzo della scheda attiva (barra degli indirizzi via UI Automation)."""
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(h)
            for c, _d in auto.WalkControl(win, maxDepth=14):
                if c.ControlTypeName != "EditControl":
                    continue
                aid, nm = (c.AutomationId or "").lower(), (c.Name or "").lower()
                if aid in ("urlbar-input",) or "indirizz" in nm or "address" in nm:
                    try:
                        return c.GetValuePattern().Value
                    except Exception:  # noqa: BLE001
                        return None
    except Exception:  # noqa: BLE001
        return None
    return None


def domain(u: str | None) -> str:
    m = re.match(r"^(?:\w+://)?(?:www\.)?([^/:?#]+)", u or "")
    return (m.group(1) if m else "").lower()


# ------------------------------------------------------------------ risultati di ricerca / link
def _clean_name(nm: str) -> str:
    nm = nm.replace("\n", " ")
    nm = re.split(r"\s+https?://|\s+www\.|\s›", nm)[0]
    return re.sub(r"\s+", " ", nm).strip()[:90]


def results(h) -> list[dict]:
    """I link principali della pagina, nell'ordine in cui li legge una persona (dall'alto)."""
    import vision
    l, t, r, b = rect(h)
    els = vision.ui_elements((l, t + 110, l + int((r - l) * 0.8), b), budget=2.2, limit=500, hwnd=h)
    links = [e for e in els if e["type"] == "HyperlinkControl" and len(e["name"].strip()) >= 12
             and e["name"].strip().lower() not in NAV_SKIP]
    page = page_title(h).lower()
    if "youtube" in page:                       # titoli dei video: link larghi e bassi (non le miniature)
        pool = [e for e in links if e["rect"][2] - e["rect"][0] >= 160 and e["rect"][3] - e["rect"][1] <= 100
                and not re.fullmatch(r"[\d:., ]+(minut\w*|second\w*|ore)?.*", e["name"].strip().lower())]
    else:
        rich = [e for e in links if re.search(r"https?://|www\.|›|\.(com|it|org|net|tv|eu|io)\b", e["name"])]
        pool = rich if len(rich) >= 2 else links
    pool.sort(key=lambda e: (e["rect"][1], e["rect"][0]))
    out: list[dict] = []
    for e in pool:
        nm = _clean_name(e["name"])
        if len(nm) < 4:
            continue
        if any(abs(e["rect"][1] - o["rect"][1]) < 30 or nm.lower() == o["title"].lower() for o in out):
            continue
        out.append({**e, "title": nm})
    return out


def _pick(lst: list, k: int):
    if not lst:
        return None
    if k < 0:
        return lst[k] if -k <= len(lst) else None
    return lst[k - 1] if 1 <= k <= len(lst) else None


def open_result(k: int, mode: str = "qui") -> str:
    """mode: qui (stessa scheda) · nuova (nuova scheda in primo piano) · sfondo (nuova scheda dietro)."""
    import winkeys
    h = browser_window()
    if not h:
        return "ERRORE: non vedo un browser aperto."
    winkeys.force_foreground(h)
    time.sleep(0.2)
    res = results(h)
    e = _pick(res, k)
    if not e:
        return f"ERRORE: in questa pagina vedo solo {len(res)} risultati." if res else "ERRORE: non trovo link da aprire in questa pagina."
    l, t, r, b = e["rect"]
    x, y = (l + min(r, l + 260)) // 2, (t + b) // 2           # sul testo del titolo, non sullo spazio vuoto a destra
    if mode == "nuova":
        winkeys.click_mod(x, y, ("ctrl", "shift"))
    elif mode == "sfondo":
        winkeys.click(x, y, button="middle")
    else:
        winkeys.click(x, y)
    where = {"nuova": " in una scheda nuova", "sfondo": " in una scheda dietro"}.get(mode, "")
    return f"Apro «{e['title']}»{where}."


def open_results(ks: list[int]) -> str:
    import winkeys
    h = browser_window()
    if not h:
        return "ERRORE: non vedo un browser aperto."
    winkeys.force_foreground(h)
    time.sleep(0.2)
    res = results(h)
    opened = []
    for k in ks:
        e = _pick(res, k)
        if not e:
            continue
        l, t, r, b = e["rect"]
        winkeys.click((l + min(r, l + 260)) // 2, (t + b) // 2, button="middle")
        opened.append(e["title"])
        time.sleep(0.35)
    if not opened:
        return "ERRORE: non trovo risultati da aprire in questa pagina."
    return f"Aperti in {len(opened)} schede: " + " · ".join(f"«{o[:40]}»" for o in opened) + "."


# ------------------------------------------------------------------ guardiano dei video
def _grab(box, size=(96, 54)):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=box, all_screens=True).convert("L").resize(size)


def motion(box, pairs: int = 2, gap: float = 0.55) -> float:
    """Quanto si muove l'immagine dentro box (il minimo su più coppie: deve muoversi SEMPRE, non solo una volta)."""
    from PIL import ImageChops, ImageStat
    vals = []
    for _ in range(pairs):
        a = _grab(box)
        time.sleep(gap)
        b = _grab(box)
        vals.append(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])
    return min(vals)


def find_player(h) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    """Riquadro del lettore video e punto del tasto play. Prima con la vista, altrimenti il centro della pagina."""
    import io
    import vision
    l, t, r, b = rect(h)
    box = (l + int((r - l) * .1), t + int((b - t) * .2), r - int((r - l) * .1), b - int((b - t) * .1))
    play = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
    try:
        _img, small, _k = vision._snap((l, t, r, b))
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=80)
        d = vision._parse_json(vision.ask_models(
            "", buf.getvalue(),
            "Screenshot di una pagina web con un video o un film. Trova il LETTORE VIDEO principale (non le pubblicità, non le "
            "miniature) e il suo pulsante play. Coordinate da 0 a 1000 sull'immagine. Rispondi SOLO JSON: "
            '{"trovato": true/false, "x1": .., "y1": .., "x2": .., "y2": .., "play_x": .., "play_y": ..}', json_mode=True))
        if d.get("trovato"):
            W, H = r - l, b - t
            fx = lambda v: int(l + float(v) / 1000 * W)   # noqa: E731
            fy = lambda v: int(t + float(v) / 1000 * H)   # noqa: E731
            bx = (fx(d["x1"]), fy(d["y1"]), fx(d["x2"]), fy(d["y2"]))
            if bx[2] - bx[0] > 120 and bx[3] - bx[1] > 80:
                box = bx
                play = (fx(d.get("play_x", (d["x1"] + d["x2"]) / 2)), fy(d.get("play_y", (d["y1"] + d["y2"]) / 2)))
    except Exception as e:  # noqa: BLE001
        log.info("lettore video: uso il centro della pagina (%s)", e)
    return box, play


def is_fullscreen(h) -> bool:
    import ctypes
    from ctypes import wintypes
    import winkeys
    l, t, r, b = rect(h)

    class MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    mi = MI()
    mi.cbSize = ctypes.sizeof(MI)
    mon = winkeys.user32.MonitorFromWindow(h, 2)
    winkeys.user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    m = mi.rcMonitor
    covers = abs(l - m.left) <= 3 and abs(t - m.top) <= 3 and abs(r - m.right) <= 3 and abs(b - m.bottom) <= 3
    return covers and not tabs(h)          # a schermo intero la barra delle schede sparisce


class Guard:
    """Ricorda com'era il browser prima del clic, per riconoscere (e chiudere) SOLO ciò che apre la pubblicità.
    La scheda del video è protetta: non viene mai chiusa, anche se il suo titolo cambia."""

    def __init__(self, h):
        self.h = h
        self.title = page_title(h)
        self.url = url_of(h)
        self.dom = domain(self.url)
        ts = tabs(h)
        self.tab_names = [_norm_tab(x["name"]) for x in ts]
        self.count = len(ts)
        me = _norm_tab(self.title)
        self.home_idx = next((i for i, x in enumerate(ts) if me[:25] and _norm_tab(x["name"]).startswith(me[:25])), None)
        self.windows = browser_windows()
        self.at = time.time()

    def home_alive(self) -> bool:
        import winkeys
        if not winkeys.user32.IsWindow(self.h):
            return False
        ts = tabs(self.h)
        return not ts or len(ts) >= self.count or any(_norm_tab(x["name"]).startswith(_norm_tab(self.title)[:20]) for x in ts)

    def clean(self) -> list[str]:
        import winkeys
        closed = []
        # 1) finestre nuove (popup / pop-under)
        for w in browser_windows() - self.windows:
            closed.append(page_title(w)[:40] or "finestra pubblicitaria")
            winkeys.user32.PostMessageW(w, 0x0010, 0, 0)
        # 2) schede nuove: solo quelle IN PIÙ rispetto a prima, mai la scheda del video
        ts = tabs(self.h)
        extra = len(ts) - self.count
        if extra > 0:
            left = list(self.tab_names)
            me = _norm_tab(self.title)[:25]
            victims = []
            for i, tb in enumerate(ts):
                nm = _norm_tab(tb["name"])
                if nm in left:
                    left.remove(nm)
                    continue
                if (self.home_idx is not None and i == self.home_idx) or (me and nm.startswith(me)):
                    continue                                   # è la scheda del video
                victims.append(tb)
            for tb in victims[-extra:]:                        # al massimo quante ne sono comparse
                l, t, r, b = tb["rect"]
                winkeys.click((l + r) // 2, (t + b) // 2, button="middle")      # clic centrale sulla scheda = la chiude
                closed.append(tb["name"][:40] or "scheda pubblicitaria")
                time.sleep(0.3)
        # 3) siamo sulla scheda del video?
        me = _norm_tab(self.title)[:20]
        if me and not _norm_tab(page_title(self.h)).startswith(me):
            for tb in tabs(self.h):
                if _norm_tab(tb["name"]).startswith(me):
                    l, t, r, b = tb["rect"]
                    winkeys.click((l + r) // 2, (t + b) // 2)
                    time.sleep(0.4)
                    break
        # 4) la scheda del video è saltata su un altro sito (reindirizzamento pubblicitario): torno indietro una volta
        now = url_of(self.h)
        if self.dom and now and domain(now) and domain(now) != self.dom:
            closed.append(f"reindirizzamento a {domain(now)}")
            winkeys.force_foreground(self.h)
            winkeys.hotkey("alt+left")
            time.sleep(1.6)
        if closed:
            winkeys.force_foreground(self.h)
            time.sleep(0.3)
        return closed


def close_ads() -> str:
    """«Chiudi la pubblicità»: chiude schede e finestre aperte dalla pubblicità e torna sulla scheda del video."""
    import winkeys
    g = LAST_GUARD.get("g")
    if g and time.time() - g.at < 1800 and winkeys.user32.IsWindow(g.h):
        closed = g.clean()
    else:
        h = browser_window()
        if not h:
            return "ERRORE: non vedo un browser aperto."
        closed = []
        ads = re.compile(r"scommess|bet|casin[oò]|bonus|slot|vinci|hai vinto|promo|offerta|sponsor|advert|\bads?\b|click|download|"
                         r"dating|incontri|crypto|trading|premio|lotteria", re.I)
        for w in browser_windows() - {h}:
            if ads.search(page_title(w)):
                closed.append(page_title(w)[:40])
                winkeys.user32.PostMessageW(w, 0x0010, 0, 0)
        for tb in reversed(tabs(h)):
            if ads.search(tb["name"]):
                l, t, r, b = tb["rect"]
                winkeys.click((l + r) // 2, (t + b) // 2, button="middle")
                closed.append(tb["name"][:40])
                time.sleep(0.3)
    if not closed:
        return "Non vedo pubblicità aperte."
    return "Chiusa pubblicità: " + ", ".join(closed)[:120] + "."


def links_visible(h) -> int:
    import vision
    l, t, r, b = rect(h)
    return sum(1 for e in vision.ui_elements((l, t, r, b), budget=1.0, limit=200, hwnd=h) if e["type"] == "HyperlinkControl")


def _covers(h) -> bool:
    import ctypes
    from ctypes import wintypes
    import winkeys
    l, t, r, b = rect(h)

    class MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    mi = MI()
    mi.cbSize = ctypes.sizeof(MI)
    winkeys.user32.GetMonitorInfoW(winkeys.user32.MonitorFromWindow(h, 2), ctypes.byref(mi))
    m = mi.rcMonitor
    return abs(l - m.left) <= 3 and abs(t - m.top) <= 3 and abs(r - m.right) <= 3 and abs(b - m.bottom) <= 3


def fullscreen_kind(h) -> str | None:
    """«video» = il lettore riempie lo schermo (giusto) · «pagina» = tutta la pagina a schermo intero (F11, sbagliato)."""
    if not _covers(h) or tabs(h):
        return None
    return "video" if links_visible(h) < 6 else "pagina"


def is_fullscreen(h) -> bool:
    return fullscreen_kind(h) == "video"


def _fs_button(h, box):
    import vision
    for e in vision.ui_elements(box, budget=1.0, limit=120, hwnd=h):
        if e["type"] == "ButtonControl" and re.search(r"schermo intero|full ?screen|tutto schermo", e["name"], re.I):
            return e
    return None


def watch_video(max_tries: int = 8) -> str:
    BUSY.update(on=True, since=time.time(), cancel=False)
    try:
        return _watch()
    except Stop:
        return "Fermato: mi ha chiesto di smettere."
    finally:
        BUSY["on"] = False


def _watch(max_tries: int = 8) -> str:
    import winkeys
    try:
        import vision
        vision.cancel_agent()                     # nessun altro agente deve cliccare mentre lavoro io
    except Exception:  # noqa: BLE001
        pass
    h = browser_window()
    if not h:
        return "ERRORE: non vedo un browser aperto con il video."
    note("🎬 Guardiano video: analizzo la pagina")
    winkeys.force_foreground(h)
    time.sleep(0.3)
    if fullscreen_kind(h) == "pagina":            # qualcuno ha premuto F11: torno alla pagina normale
        winkeys.press("f11")
        time.sleep(1.0)
    g = Guard(h)
    LAST_GUARD["g"] = g
    box, play = find_player(h)
    note("🎯 Lettore video individuato")
    ads = 0

    def clean():
        nonlocal ads
        closed = g.clean()
        if closed:
            ads += len(closed)
            note("🚫 Chiusa pubblicità: " + ", ".join(closed)[:80])
        if not g.home_alive():
            raise RuntimeError("la scheda del video non c'è più")
        return closed

    # 1) far partire il video: un clic alla volta, sempre controllando prima e dopo
    how = None
    deadline = time.time() + 75
    try:
        for i in range(1, max_tries + 1):
            _check_cancel()
            clean()
            how = is_playing(h, box)
            if how:
                break
            if time.time() > deadline:
                break
            note(f"🖱 Clic su play (tentativo {i})")
            winkeys.force_foreground(h)
            winkeys.click(*play)
            time.sleep(2.2)
            _check_cancel()
            if clean():
                continue                          # quel clic l'ha preso la pubblicità: niente altri clic finché non è pulito
            how = is_playing(h, box)
            if how:
                break
            if i % 3 == 0:                        # alcuni lettori partono solo con la tastiera
                winkeys.press("space")
                time.sleep(1.3)
                how = is_playing(h, box)
                if how:
                    break
    except RuntimeError as e:
        return f"ERRORE: mi fermo, {e} (forse l'ha chiusa una pubblicità). Riapri il video e riprovo."
    if not how:
        return (f"ERRORE: dopo {max_tries} tentativi il video non parte" + (f" (ho chiuso {ads} pubblicità)" if ads else "")
                + ". Probabilmente serve un clic su un pulsante preciso: guardalo tu.")
    note("▶ Il video è partito (" + ("si sente l'audio" if how == "audio" else "l'immagine si muove") + ")")

    # 2) schermo intero DEL VIDEO (mai F11 della pagina): tasto F → pulsante del lettore → doppio clic
    full = False
    for step in ("tasto F", "pulsante schermo intero", "doppio clic", "doppio clic"):
        _check_cancel()
        winkeys.force_foreground(h)
        if step == "tasto F":
            winkeys.press("f")
        elif step == "pulsante schermo intero":
            btn = _fs_button(h, box)
            if not btn:
                continue
            l, t, r, b = btn["rect"]
            winkeys.click((l + r) // 2, (t + b) // 2)
        else:
            winkeys.click((box[0] + box[2]) // 2, (box[1] + box[3]) // 2, double=True)
        time.sleep(1.4)
        try:
            clean()
        except RuntimeError as e:
            return f"ERRORE: mi fermo, {e}."
        kind = fullscreen_kind(h)
        if kind == "pagina":                      # è andata a schermo intero la pagina, non il video: annullo
            winkeys.press("f11")
            time.sleep(1.0)
            continue
        if kind == "video":
            full = True
            note(f"⛶ Schermo intero del video confermato ({step})")
            break
    # 3) conferma finale: deve sentirsi o muoversi (il doppio clic a volte mette in pausa: in quel caso riprendo)
    import vision
    scr = vision._monitor_of_foreground() if full else box
    how = is_playing(h, scr)
    if not how:
        winkeys.press("space")
        time.sleep(1.3)
        how = is_playing(h, scr)
    if not how:
        return "ERRORE: il video si è fermato: premi play tu oppure dimmi di riprovare."
    note("✔ Conferma finale: " + ("si sente il film" if how == "audio" else "il film scorre") + (" a schermo intero" if full else ""))
    if full:
        return "OK: video avviato a schermo intero, confermato" + (f" (chiuse {ads} pubblicità)" if ads else "") + "."
    return ("OK parziale: il video va" + (f" (chiuse {ads} pubblicità)" if ads else "")
            + " ma questo lettore non si mette a schermo intero da solo.")
