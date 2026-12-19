"""Macro di ricerca deterministica («cerca Dune» sulla pagina di un servizio: Netflix, Prime Video, Disney+, RaiPlay…).

Macchina a stati, SENZA modelli in mezzo:
  PREPARA_TITOLO → [CLIC_LENTE → ATTESA_CAMPO (→ CHIUDI_SCHEDA_NUOVA → nuovo giro)] → SCRIVI_TITOLO → INVIO → VERIFICA_FINALE → (NUMERA_RISULTATI → SCELTA_FILM)
  in qualunque punto → FALLITO / FERMATO (stop dell'utente), sempre con gli appunti ripristinati.

Regole garantite in codice:
- il mouse fa UN solo clic, sulla lente (`_click_lens`); da lì in poi la macro chiama soltanto funzioni di tastiera
  (`_keys_only`): non esiste nessuna chiamata a click() tra il clic sulla lente e l'Invio;
- il titolo è pronto (e gli appunti preparati) PRIMA del clic;
- nessuna chiamata a modelli tra il clic e l'Invio: solo segnali economici (finestra davanti, controllo con il fuoco,
  conteggio finestre/schede);
- se il clic apre da solo una nuova scheda/finestra del browser, la chiude con Ctrl+W (mai clic sul suo contenuto),
  torna alla pagina di partenza con la tastiera e riprova la lente, al massimo `max_giri_schede` volte, poi chiede;
- i risultati (quadrati dei film, tasto riproduci) NON usano coordinate memorizzate: si numerano ogni volta e si clicca
  solo se la schermata è ancora quella numerata.
"""
from __future__ import annotations

import ctypes
import logging
import platform
import re
import threading
import time

log = logging.getLogger("jarvis.azioni")
IS_WIN = platform.system() == "Windows"

DEFAULTS = {
    "timeout_campo": 1.5,        # s: attesa massima che il campo di ricerca diventi utilizzabile dopo il clic sulla lente
    "timeout_verifica": 2.0,     # s: attesa massima dei risultati dopo l'Invio
    "polling": 0.03,             # s: intervallo dei controlli (attesa attiva, niente pause fisse)
    "scrittura": "incolla",      # "incolla" (appunti + Ctrl+V) oppure "digita" (tasti senza pause)
    "ripristina_appunti": True,  # rimette negli appunti quello che c'era prima
    "max_risultati": 12,         # quanti risultati visibili numerare
    "hover_riproduci": 0.35,     # s: massimo per far comparire «riproduci» passando sopra al quadrato
    "max_giri_schede": 5,        # giri massimi «clic → si apre una scheda nuova → Ctrl+W → riprovo», poi chiede
}
LENS_KEY = "lente di ricerca"
STATE: dict = {"stato": "PRONTO"}
PENDING_TITLE: dict = {}         # «clicca la lente» senza titolo → «Cosa cerco?» (aspetto la risposta, poi clicco)
RESULTS: dict = {}               # ultima numerazione: {"hwnd", "sig", "items": [{"name", "rect"}], "t", "title"}
_CANCEL = threading.Event()
SEARCH_SHORTCUTS = {"youtube.com": "/", "www.youtube.com": "/", "m.youtube.com": "/"}   # siti con tasto «cerca» noto


class Stopped(Exception):
    pass


def cfg(key: str):
    try:
        import settings
        return (settings.load().get("macro") or {}).get(key, DEFAULTS[key])
    except Exception:  # noqa: BLE001
        return DEFAULTS[key]


def cancel():
    """«stop» / «annulla»: la macro si ferma al prossimo controllo (prima di qualsiasi passo successivo)."""
    _CANCEL.set()
    PENDING_TITLE.clear()


def _check():
    if _CANCEL.is_set():
        raise Stopped()


def _step(stato: str, cosa: str, come: str, dove, t0: float, ok: bool, det: str = ""):
    """Una riga AZIONE per ogni passo, nel formato del registro esistente (verify.record) + lo stato della macro."""
    import verify
    STATE["stato"] = stato
    verify.record(f"macro[{stato}] {cosa}", STATE.get("titolo", ""), come, dove, t0, ok, det)


# ------------------------------------------------------------------ appunti (Win32 diretto: istantaneo)
CF_UNICODETEXT = 13


def _clip_formats() -> list[int]:
    u = ctypes.windll.user32
    fmts, f = [], 0
    if not u.OpenClipboard(0):
        return fmts
    try:
        while True:
            f = u.EnumClipboardFormats(f)
            if not f:
                break
            fmts.append(f)
    finally:
        u.CloseClipboard()
    return fmts


def clip_get() -> str | None:
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalLock.restype = ctypes.c_void_p
    u.GetClipboardData.restype = ctypes.c_void_p
    if not u.OpenClipboard(0):
        return None
    try:
        h = u.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = k.GlobalLock(ctypes.c_void_p(h))
        try:
            return ctypes.wstring_at(p)
        finally:
            k.GlobalUnlock(ctypes.c_void_p(h))
    finally:
        u.CloseClipboard()


def clip_set(text: str) -> bool:
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalLock.restype = ctypes.c_void_p
    data = (text + "\0").encode("utf-16-le")
    for _ in range(10):                                  # un altro programma può avere gli appunti aperti per un attimo
        if u.OpenClipboard(0):
            break
        time.sleep(0.01)
    else:
        return False
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(0x0042, len(data))
        p = k.GlobalLock(ctypes.c_void_p(h))
        ctypes.memmove(p, data, len(data))
        k.GlobalUnlock(ctypes.c_void_p(h))
        return bool(u.SetClipboardData(CF_UNICODETEXT, ctypes.c_void_p(h)))
    finally:
        u.CloseClipboard()


# ------------------------------------------------------------------ segnali economici
def _focused_edit(h) -> tuple[bool, str]:
    """(c'è un campo di testo con il fuoco in questa finestra?, suo valore). Jarvis Link se c'è, altrimenti UI Automation."""
    try:
        import browserlink
        f = browserlink.focus(h) if browserlink.connected() else None
        if f is not None:
            return bool(f.get("editable")), str(f.get("value") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            f = auto.GetFocusedControl()
            if not f or f.ControlTypeName not in ("EditControl", "ComboBoxControl"):
                return False, ""
            if getattr(f, "IsPassword", False):
                return False, ""                         # mai scrivere in un campo password
            aid = (f.AutomationId or "").lower()
            if aid in ("urlbar-input", "omnibox", "addressbar") or "indirizz" in (f.Name or "").lower():
                return False, ""                         # la barra degli indirizzi del browser non è il campo del sito
            top = f.GetTopLevelControl()
            if top and top.NativeWindowHandle != h:
                return False, ""
            try:
                val = f.GetValuePattern().Value or ""
            except Exception:  # noqa: BLE001
                val = ""
            return True, val
    except Exception:  # noqa: BLE001
        return False, ""


def _tab_count(h) -> int | None:
    try:
        import webnav
        return len(webnav.tabs(h))
    except Exception:  # noqa: BLE001
        return None


def _site(h) -> str:
    try:
        import webnav
        url = webnav.url_of(h) or ""
        m = re.match(r"(?:\w+://)?([^/]+)", url)
        return (m.group(1) if m else "").lower()
    except Exception:  # noqa: BLE001
        return ""


# ------------------------------------------------------------------ schede/finestre aperte da sole dopo un clic
def _browser_windows(h) -> set:
    try:
        import winmem
        import winkeys
        exe = winkeys.window_exe(h)
        return {x for x in winmem._visible_user_windows() if winkeys.window_exe(x) == exe}
    except Exception:  # noqa: BLE001
        return {h}


def _new_tab_or_window(h, title_before, tabs_before, wins_before):
    """Segnali economici: c'è una scheda in più nella finestra, o una finestra del browser nuova davanti?"""
    import winkeys
    fg = winkeys.user32.GetForegroundWindow()
    if fg and fg != h and fg not in wins_before:
        try:
            if winkeys.window_exe(fg) == winkeys.window_exe(h):
                return ("finestra", fg)
        except Exception:  # noqa: BLE001
            pass
    if tabs_before is not None and winkeys.window_title(h) != title_before:
        n = _tab_count(h)
        if n is not None and n > tabs_before:
            return ("scheda", h)
    return None


def _close_new(h, popup, title_before, tabs_before, t0) -> int:
    """Chiude la scheda/finestra nuova SOLO da tastiera (Ctrl+W) e torna alla pagina di partenza senza cliccarla."""
    import winkeys
    kind, w = popup
    if kind == "finestra":
        winkeys.force_foreground(w)
        _keys_only([("hotkey", "ctrl+w")])
        for _ in range(20):
            if not winkeys.user32.IsWindow(w) or not winkeys.user32.IsWindowVisible(w):
                break
            time.sleep(0.03)
        winkeys.force_foreground(h)                      # torna la finestra di partenza (nessun clic sulla pagina)
    else:
        winkeys.force_foreground(h)
        _keys_only([("hotkey", "ctrl+w")])
        for _ in range(20):
            n = _tab_count(h)
            if n is not None and n <= tabs_before:
                break
            time.sleep(0.03)
        if winkeys.window_title(h) != title_before:      # il browser è andato su un'altra scheda: torno con la tastiera
            try:
                import webnav
                want = re.sub(r"\s+[—-]\s+[^—-]+$", "", title_before)       # titolo della pagina senza « — Firefox»
                tabs = webnav.tabs(h)
                idx = next((i for i, x in enumerate(tabs, 1) if want and x["name"].startswith(want[:20])), None)
                if idx and idx <= 8:
                    _keys_only([("hotkey", f"ctrl+{idx}")])
            except Exception:  # noqa: BLE001
                pass
    ok = winkeys.window_title(h) == title_before
    _step("CHIUDI_SCHEDA_NUOVA", f"{kind} aperta dal clic", "tastiera Ctrl+W", "ctrl+w", t0, ok,
          "di nuovo sulla pagina di partenza" if ok else f"ora: «{winkeys.window_title(h)}»")
    return 1


def _search_started(h, title) -> bool:
    import winkeys
    words = [w for w in re.findall(r"\w+", title.lower()) if len(w) > 1][:3]
    hay = re.sub(r"%20|[+_-]", " ", " ".join([winkeys.window_title(h).lower(), _site_url(h).lower()]))
    return bool(words) and all(w in hay for w in words)


# ------------------------------------------------------------------ titolo
TITLE_RE = re.compile(
    r"^(?:(?:ok|okay|dai|jarvis|allora|ehi|per favore|perfavore)[ ,]+)*"
    r"(?:(?:clicca|premi|tocca) (?:sulla |la |su )?lente(?: di (?:ricerca|ingrandimento))?(?: e)? (?:scrivi|cerca|digita|metti)|"
    r"(?:nella|sulla|con la) lente (?:scrivi|cerca|digita|metti)|"
    r"cerca(?:mi)?(?: qui| nel sito| sul sito| nella pagina| con la lente)?|trova(?:mi)?|"
    r"voglio vedere|vorrei vedere|fammi vedere|metti(?:mi)?)"
    r"(?: (?:il|lo|la|i|gli|le) (?:film|serie|serie tv|documentario|cartone|titolo))?(?: (?:il|lo|la|l'))?[ :,]+(.+?)"
    r"(?:[ ,]+(?:per favore|perfavore|grazie|subito|dai|jarvis))*[.!?]*$", re.I)
LENS_ONLY_RE = re.compile(r"^(?:(?:ok|dai|jarvis)[ ,]+)*(?:clicca|premi|tocca|apri|usa) (?:sulla |la |su |l')?(?:lente|ricerca)"
                          r"(?: di (?:ricerca|ingrandimento))?(?: per favore)?[.!]*$|^cerca(?: qui| nel sito)?[.!]*$", re.I)
NOT_TITLE = re.compile(r"^(?:in pausa|pausa|play|muto|a schermo intero|schermo intero|il volume|volume|la musica|musica|un timer|"
                       r"una sveglia|un promemoria|un film|qualche film|la canzone|un po di musica|a posto|in ordine)\b", re.I)
EXPLICIT_RE = re.compile(r"\blente\b|\bnel sito\b|\bsul sito\b|\bcerca qui\b|\bnella pagina\b", re.I)


def extract_title(text: str) -> str | None:
    m = TITLE_RE.match(text.strip())
    if not m:
        return None
    t = m.group(1).strip().strip("«»\"'“”")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+(?:per favore|perfavore|grazie)$", "", t, flags=re.I)
    if not t or len(t) > 80 or NOT_TITLE.match(t):
        return None
    if re.search(r"(?:password|passw|pin|iban|\b\d{13,19}\b|@\w)", t, re.I):
        return None                                      # mai dati personali nel campo di ricerca
    return t


# ------------------------------------------------------------------ la macro
def _click_lens(h) -> tuple[bool, str]:
    """L'UNICO clic del mouse della macro. Posizione memorizzata per questo sito; la prima volta: pulsante «Cerca»
    leggibile (UI Automation) e, solo se non c'è, l'agente visivo una volta sola — poi la posizione si ricorda."""
    import verify
    import winkeys
    t0 = time.time()
    pt = verify.recall(h, LENS_KEY)
    how = "memoria"
    if not pt:
        try:
            import vision
            region = vision._monitor_of_foreground()
            els = vision.ui_elements(region, budget=1.0, limit=250, hwnd=h)
            top_limit = region[1] + (region[3] - region[1]) * 0.3     # la lente sta in alto, nella barra del sito
            cands = [e for e in els if e["type"] in ("ButtonControl", "HyperlinkControl", "MenuItemControl")
                     and e["rect"][1] < top_limit
                     and (e.get("hint") == "cerca" or re.fullmatch(r"\s*(cerca|search|ricerca|trova|cerca titoli.*|search titles.*)"
                                                                   r"(?: \(cerca\))?\s*", e["name"], re.I))]
            if cands:
                l, t, r, b = min(cands, key=lambda e: e["rect"][1])["rect"]
                pt, how = ((l + r) // 2, (t + b) // 2), "prima individuazione (pulsante Cerca)"
        except Exception:  # noqa: BLE001
            pt = None
    if not pt:
        _step("CLIC_LENTE", "lente", "da individuare", "-", t0, False, "posizione sconosciuta")
        return False, "sconosciuta"
    winkeys.click(*pt)                                   # ← il solo clic
    STATE["lens_point"] = pt
    _step("CLIC_LENTE", "clic lente", how, pt, t0, True)
    return True, how


def _keys_only(seq: list):
    """Dopo il clic sulla lente si passa SOLO di qui: tastiera, mai mouse."""
    import winkeys
    for kind, val in seq:
        _check()
        if kind == "hotkey":
            winkeys.hotkey(val)
        elif kind == "press":
            winkeys.press(val)
        elif kind == "type":
            winkeys.type_text(val, delay=0)


def run(title: str, retry_method: str | None = None) -> str:
    """Esegue la macro completa. Restituisce la frase per l'utente."""
    import verify
    import winkeys
    _CANCEL.clear()
    PENDING_TITLE.clear()
    STATE.clear()
    STATE.update({"stato": "PREPARA_TITOLO", "titolo": title, "t": time.time()})
    t_all = time.time()
    poll = float(cfg("polling"))
    method = retry_method or cfg("scrittura")
    saved, restore = None, False
    h = winkeys.user_window()
    try:
        # ---------------- PREPARA_TITOLO: tutto pronto PRIMA del clic
        t0 = time.time()
        if not h or not winkeys.is_browser(h):
            _step("FALLITO", "finestra", "-", "-", t0, False, "nessun browser davanti")
            return "Per cercare apra prima la pagina del servizio (Netflix, Prime Video…) nel browser."
        winkeys.force_foreground(h)
        title_before, tabs_before = winkeys.window_title(h), _tab_count(h)
        if method == "incolla":
            fmts = _clip_formats() if cfg("ripristina_appunti") else []
            if fmts and any(f not in (1, 7, 13, 16) for f in fmts):
                method = "digita"                        # negli appunti c'è un'immagine/file: non li tocco, digito
            else:
                saved = clip_get() if cfg("ripristina_appunti") else None
                restore = bool(cfg("ripristina_appunti"))
                if not clip_set(title):
                    method = "digita"
        _step("PREPARA_TITOLO", f"titolo «{title}»", method, "-", t0, True,
              f"appunti salvati={saved is not None}")
        _check()

        # ---------------- giri: CLIC_LENTE → ATTESA_CAMPO (→ CHIUDI_SCHEDA_NUOVA e si riprova, max N giri)
        wins_before = _browser_windows(h)
        max_rounds = int(cfg("max_giri_schede"))
        closed_total = 0
        field, val = False, ""
        for rnd in range(1, max_rounds + 1):
            _check()
            ok, how = _click_lens(h)                     # l'unico clic del giro (dal 2° giro solo dopo aver chiuso una scheda)
            if not ok:
                return ("Non so ancora dov'è la lente su questa pagina. Me la indichi una volta dicendo «clicca sulla lente»: "
                        "la ricorderò e da lì la ricerca sarà istantanea.")
            t_click = time.time()
            t0 = time.time()
            popup = None
            end = t0 + float(cfg("timeout_campo"))
            while time.time() < end:
                _check()
                popup = _new_tab_or_window(h, title_before, tabs_before, wins_before)
                if popup:
                    break
                fg = winkeys.user32.GetForegroundWindow()
                if fg and fg != h and winkeys.user_window() != h:
                    _step("FERMATO", "finestra cambiata", "segnali", "-", t0, False, f"davanti: «{winkeys.window_title(fg)}»")
                    return "È passata davanti un'altra applicazione, quindi mi fermo per non contendermi il controllo."
                cp = winkeys.cursor_pos()
                lp = STATE.get("lens_point")
                if lp and abs(cp[0] - lp[0]) + abs(cp[1] - lp[1]) > 60:
                    _step("FERMATO", "mouse mosso dall'utente", "segnali", cp, t0, False, "non mi contendo il controllo")
                    return "Ha mosso il mouse, quindi mi fermo per non contendermi il controllo."
                field, val = _focused_edit(h)
                if field:
                    break
                time.sleep(poll)
            if popup:
                closed_total += _close_new(h, popup, title_before, tabs_before, t0)
                field, val = _focused_edit(h)            # a volte il campo si è aperto lo stesso: allora niente nuovo clic
                if field:
                    break
                continue                                 # campo non aperto: nuovo giro (nuovo clic sulla lente)
            break
        else:
            _step("FALLITO", "schede nuove a ogni clic", "segnali", "-", t_all, False,
                  f"{closed_total} schede chiuse in {max_rounds} giri")
            v = verify.ask_retry("macro", title, title, method)
            return (f"A ogni clic sulla lente si apre una nuova scheda: ne ho chiuse {closed_total} in {max_rounds} giri "
                    f"e il campo di ricerca non si è aperto. Mi fermo. {v}")
        if not field:
            sc = SEARCH_SHORTCUTS.get(_site(h))
            if sc:                                       # campo aperto ma senza fuoco: SOLO tastiera
                _keys_only([("press", sc)])
                time.sleep(0.08)
                field, val = _focused_edit(h)
            if not field:
                _step("FALLITO", "campo di ricerca", "segnali", "-", t0, False, "nessun campo con il fuoco")
                v = verify.ask_retry("macro", title, title, method)
                return f"La lente non ha aperto un campo dove scrivere (e la barra non la clicco). {v}"
        _step("ATTESA_CAMPO", "campo pronto", "UI Automation", "-", t0, True,
              f"giro {rnd}, schede chiuse {closed_total}, testo già presente: {bool(val)}")

        # ---------------- SCRIVI_TITOLO + INVIO (solo tastiera, nella stessa sequenza)
        t0 = time.time()
        seq = [("hotkey", "ctrl+a")] if val else []
        seq += [("hotkey", "ctrl+v")] if method == "incolla" else [("type", title)]
        seq += [("press", "enter")]
        _keys_only(seq)
        _step("SCRIVI_TITOLO", "titolo + Invio", method, " ".join(v for _, v in seq), t0, True,
              f"clic→Invio {time.time() - t_click:.2f}s")
        # anche l'Invio può aprire una scheda: la chiudo da tastiera e, se serve, ripeto SOLO l'Invio (stesso limite)
        for _ in range(max_rounds):
            _check()
            t0 = time.time()
            popup = None
            while time.time() < t0 + 0.35 and not popup:
                popup = _new_tab_or_window(h, title_before, tabs_before, wins_before)
                if not popup:
                    time.sleep(poll)
            if not popup:
                break
            closed_total += _close_new(h, popup, title_before, tabs_before, t0)
            if not _search_started(h, title):
                _keys_only([("press", "enter")])
                _step("INVIO", "Invio ripetuto", "tastiera", "enter", t0, True)
        STATE["schede_chiuse"] = closed_total

        # ---------------- VERIFICA_FINALE (una sola): titolo nel campo/URL/titolo della pagina + schermo cambiato
        t0 = time.time()
        words = [w for w in re.findall(r"\w+", title.lower()) if len(w) > 1][:3]
        found = False
        end = t0 + float(cfg("timeout_verifica"))
        while time.time() < end:
            _check()
            hay = " ".join([winkeys.window_title(h).lower(), _site_url(h).lower(), _focused_edit(h)[1].lower()])
            hay = re.sub(r"%20|[+_-]", " ", hay)
            if words and all(w in hay for w in words):
                found = True
                break
            time.sleep(0.1)
        _step("VERIFICA_FINALE", "risultati", "titolo/URL/campo", "-", t0, found, f"totale {time.time() - t_all:.2f}s")
        if not found:
            v = verify.ask_retry("macro", title, title, method)
            return f"La ricerca di «{title}» non è partita. {v}"
        verify.RETRY.clear()
        listing = number_results(h)
        return f"Fatto, ecco i risultati per «{title}». " + listing
    except Stopped:
        _step("FERMATO", "stop dell'utente", "-", "-", STATE.get("t", t_all), False, f"nello stato {STATE.get('stato')}")
        return "Fermo."
    except Exception as e:  # noqa: BLE001
        _step("FALLITO", "errore", "-", "-", t_all, False, str(e)[:160])
        return f"Non ci sono riuscito ({e}). Vuoi che riprovi?"
    finally:
        if restore:
            try:
                clip_set(saved or "")
            except Exception:  # noqa: BLE001
                pass


def _site_url(h) -> str:
    try:
        import webnav
        return webnav.url_of(h) or ""
    except Exception:  # noqa: BLE001
        return ""


# ------------------------------------------------------------------ risultati numerati e scelta
def number_results(h) -> str:
    """Numera i quadrati visibili (una sola lettura, senza AI). Niente coordinate memorizzate tra una schermata e l'altra."""
    import verify
    import vision
    t0 = time.time()
    try:
        region = vision._monitor_of_foreground()
        els = vision.ui_elements(region, budget=0.8, limit=400, hwnd=h)
    except Exception:  # noqa: BLE001
        els = []
    top_cut = region[1] + 150 if els else 0
    items, seen = [], set()
    for e in els:
        l, t, r, b = e["rect"]
        nm = (e["name"] or "").strip()
        if e["type"] not in ("HyperlinkControl", "ListItemControl", "ImageControl", "ButtonControl") or not nm \
                or "(icona" in nm:
            continue
        if t < top_cut or (r - l) < 90 or (b - t) < 50 or nm.lower() in seen:
            continue                                     # menu e pulsanti piccoli: non sono quadrati di film
        seen.add(nm.lower())
        items.append({"name": nm[:60], "rect": (l, t, r, b)})
    items.sort(key=lambda e: (round(e["rect"][1] / 60), e["rect"][0]))
    items = items[:int(cfg("max_risultati"))]
    RESULTS.clear()
    RESULTS.update({"hwnd": h, "sig": verify.sig(), "items": items, "t": time.time()})
    _step("NUMERA_RISULTATI", f"{len(items)} risultati", "UI Automation", "-", t0, bool(items))
    if not items:
        return "Non riesco a leggere i titoli dei risultati: me li indichi lei."
    return "Dica il numero: " + " · ".join(f"{i} {e['name']}" for i, e in enumerate(items, 1)) + "."


ORD = {"primo": 1, "prima": 1, "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4, "quinto": 5,
       "quinta": 5, "sesto": 6, "sesta": 6, "settimo": 7, "settima": 7, "ottavo": 8, "ottava": 8, "nono": 9, "nona": 9,
       "decimo": 10, "decima": 10, "uno": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8,
       "nove": 9, "dieci": 10, "ultimo": -1, "ultima": -1}
PICK_RE = re.compile(r"^(?:(riproduci|play|metti play|fai partire|guarda|avvia)(?: sul| su| il| la| lo)?|"
                     r"(?:clicca|apri|scegli|prendi|vai)(?: sul| su| il| la| lo)?|)\s*"
                     r"(?:il |la |lo |numero |film |quello |quella )*(\d{1,2}|" + "|".join(ORD) + r")(?: film| risultato)?$")


def pick(n: str) -> str | None:
    """«il 2», «numero 2», «clicca il secondo», «riproduci il 2», «apri Dune»: clic diretto sull'elemento numerato della
    STESSA schermata. Se la schermata è cambiata non clicco coordinate vecchie: rinumero e chiedo."""
    import verify
    import winkeys
    if not RESULTS or time.time() - RESULTS.get("t", 0) > 300:
        return None
    m = PICK_RE.match(n.strip())
    items = RESULTS["items"]
    k, play = None, False
    if m:
        w = m.group(2)
        k = int(w) if w.isdigit() else ORD.get(w)
        play = bool(m.group(1))
    else:
        mt = re.match(r"^(?:(riproduci|play|metti play|fai partire|guarda)|apri|clicca)(?: su| sul| il| la)? (.{3,})$", n.strip())
        if mt:
            want = mt.group(2).lower()
            hits = [i for i, e in enumerate(items, 1) if want in e["name"].lower()]
            if len(hits) == 1:
                k, play = hits[0], bool(mt.group(1))
            elif len(hits) > 1:
                return "Ce ne sono più di uno con quel nome: " + ", ".join(str(i) for i in hits) + ". Quale numero?"
    if not k:
        return None
    if k == -1:
        k = len(items)
    t0 = time.time()
    h = RESULTS["hwnd"]
    if winkeys.user_window() != h:
        return "La finestra dei risultati non è più davanti: torni lì e mi ridica il numero."
    changed, det = verify.diff(RESULTS["sig"], verify.sig())
    if changed:
        _step("SCELTA_FILM", f"film {k}", "-", "-", t0, False, "schermata cambiata: niente coordinate vecchie")
        return "La pagina è cambiata da quando ho numerato i risultati. " + number_results(h)
    if not 1 <= k <= len(items):
        return f"Ci sono {len(items)} risultati numerati."
    l, t, r, b = items[k - 1]["rect"]
    cx, cy = (l + r) // 2, (t + b) // 2
    before = verify.sig()
    if play:
        winkeys.glide(cx, cy)                            # passo sopra: su molti siti «riproduci» compare così
        end = time.time() + float(cfg("hover_riproduci"))
        btn = None
        while time.time() < end and not btn:
            btn = _play_button_inside((l, t, r, b), h)
            time.sleep(0.05)
        target = btn or (cx, cy)
        winkeys.click(*target)
        how = "riproduci al passaggio" if btn else "clic sul film"
    else:
        winkeys.click(cx, cy)
        how = "clic sul film"
    ok, det = verify.wait_change(before, (cx, cy), timeout=1.2)
    _step("SCELTA_FILM", f"film {k} «{items[k - 1]['name']}»", how, (cx, cy), t0, ok, det)
    RESULTS.clear()                                      # dopo il clic la schermata non è più quella numerata
    if not ok:
        return verify.ask_retry("clic", items[k - 1]["name"], f"clicca {items[k - 1]['name']}", how, (cx, cy))
    return f"Apro il {k}: «{items[k - 1]['name']}»."


def _play_button_inside(rect, h):
    try:
        import vision
        l, t, r, b = rect
        els = vision.ui_elements((l - 10, t - 10, r + 10, b + 10), budget=0.25, limit=40, hwnd=h)
        for e in els:
            if re.match(r"\s*(riproduci|play|guarda)\b", e["name"] or "", re.I) and e["type"] in ("ButtonControl", "HyperlinkControl"):
                el, et, er, eb = e["rect"]
                return (el + er) // 2, (et + eb) // 2
    except Exception:  # noqa: BLE001
        return None
    return None


# ------------------------------------------------------------------ instradamento dai comandi
def route(n: str, text: str) -> str | None:
    """Decide se una frase è per la macro. Restituisce la risposta, oppure None se non la riguarda."""
    if not IS_WIN:
        return None
    import verify
    import winkeys
    # risposta a «Cosa cerco?»
    if PENDING_TITLE and time.time() - PENDING_TITLE.get("t", 0) < 60:
        if re.match(r"(?:stop|annulla|lascia (?:stare|perdere)|niente|no)\b", n):
            PENDING_TITLE.clear()
            return "Va bene, non cerco niente."
        t = extract_title(text) or re.sub(r"^(?:cerca|cercami|scrivi|metti)\s+", "", text.strip(), flags=re.I).strip(" .!?")
        if t and len(t.split()) <= 10:
            return run(t)
    r = pick(n)
    if r:
        return r
    h = winkeys.user_window()
    if not h or not winkeys.is_browser(h):
        return None
    title = winkeys.window_title(h).lower()
    if re.match(r"\s*(google|nuova scheda|new tab|mozilla firefox)\b", title) or "cerca con google" in title:
        return None                                      # su Google e sulle schede vuote resta la ricerca normale
    known = verify.recall(h, LENS_KEY) is not None
    if LENS_ONLY_RE.match(n) and known:
        PENDING_TITLE.update({"t": time.time()})
        return "Cosa cerco?"                             # chiedo PRIMA di cliccare
    t = extract_title(text)
    if t and (known or EXPLICIT_RE.search(n)):
        return run(t)
    return None
