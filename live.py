"""Jarvis Live: l'unico modo in cui Jarvis parla. Conversazione a voce in tempo reale con la Gemini Live API.

Come funziona
- L'interfaccia cattura il microfono (PCM 16 kHz) e lo manda al server; il server lo inoltra a Gemini su un WebSocket.
- Gemini ascolta, capisce da solo quando hai finito, risponde con la sua voce (PCM 24 kHz). Se parli sopra si zittisce.
- VEDE LO SCHERMO: ogni ~2 secondi, se lo schermo è cambiato, gli arriva un fotogramma leggero (come la condivisione
  schermo di Gemini Live). Così "clicca su Costa", "cosa dice questo errore?" funzionano senza screenshot lenti.
  Si spegne da PERSONALIZZA → INFO → «Jarvis vede lo schermo in Live». Non vede la finestra di Jarvis stessa.
- AGISCE: tutti gli strumenti di Jarvis restano disponibili (app, volume, messaggi, agente sullo schermo…) più:
    clicca(testo)          → clic istantaneo su un elemento visibile (UI Automation, zero attese)
    comando_jarvis(frase)  → routine, profili, stand-by, timer, sveglie, stato dei sistemi, modalità ascolto, chiusura…
- MAI PIÙ BLOCCATO: gli strumenti girano in parallelo alla conversazione. Se uno ci mette più di 5 secondi, Jarvis
  dice che ci sta lavorando, resta in ascolto, e quando l'azione finisce riferisce l'esito da solo.
- Sessioni lunghe: Gemini chiude la connessione dopo ~10 minuti; Jarvis la riapre da solo riprendendo il discorso.
- Stand-by: «stand-by», «a cuccia», doppio applauso, oppure 3 minuti di silenzio. Si riattiva con «Ciao Jarvis» o un fischio.

Modelli: LIVE_MODEL nel .env (anche più nomi separati da virgola, provati in ordine).
Voce: PERSONALIZZA → VOCE → «Voce di Jarvis» (Charon, Puck, Kore, Fenrir, Aoede, Orus, Zephyr…).
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import platform
import random
import re
import time

import config
import settings
import tools

log = logging.getLogger("jarvis.live")

URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
DEFAULT_MODELS = "gemini-2.5-flash-native-audio-preview-12-2025,gemini-2.5-flash-native-audio-latest,gemini-2.5-flash-native-audio-preview-09-2025"
VOICES = ["Charon", "Orus", "Fenrir", "Puck", "Kore", "Aoede", "Zephyr", "Leda"]
STOP_RE = re.compile(r"\b(fine (della )?live|chiudi (la )?live|termina (la )?live|stop live|basta live|spegni (la )?live|"
                     r"(vai |mettiti |passa )?in stand ?by|a cuccia|riposo jarvis|vai a riposare)\b")
# «stop» detto da solo = ferma TUTTO (voce, azioni in corso, azioni in coda, guardiano video, agente schermo)
KILL_RE = re.compile(r"(jarvis )?(stop|stoppa tutto|fermati|ferma|ferma tutto|fermo|fermo tutto|basta|basta cosi|basta così|"
                     r"annulla|annulla tutto|smettila|smetti|lascia stare|lascia perdere|alt|interrompi|interrompi tutto|"
                     r"non fare niente|non fare nulla)( jarvis)?( tutto| subito| ora| adesso)?")
KILL_SOON = {"ferma", "basta", "smetti", "lascia stare", "fermo"}   # potrebbero continuare («ferma la musica»): aspetto fine frase
KILL_HOLD = 6.0          # secondi in cui, dopo lo stop, qualunque nuova azione di Gemini viene rifiutata
IDLE_SECONDS = 180
FAST_WAIT = 5.0          # regola dell'utente: ogni processo al massimo 5 secondi, poi si ferma
LONG_OK = {"watch_video"}   # unica eccezione: il guardiano dei video deve aspettare che il film parta davvero
SCREEN_EVERY = 2.0       # secondi tra un controllo dello schermo e l'altro
SCREEN_KEEPALIVE = 25.0  # anche se non cambia nulla, ogni tanto un fotogramma fresco
IS_WIN = platform.system() == "Windows"
# ---- IBRIDO: la parte meccanica del vecchio Jarvis resta, perché è più veloce di qualunque AI.
# Mentre parli, Jarvis legge la trascrizione: se è un ordine "meccanico" (apri, chiudi, volume, pausa, timer, finestre,
# siti, calcoli, ora…) lo esegue SUBITO con le frasi pronte, senza aspettare che Gemini ragioni. Gemini Live fa il resto:
# parla, capisce, conversa, guarda lo schermo e fa le azioni complesse. Se poi Gemini prova a rifare la stessa azione,
# Jarvis gli risponde «già fatto» (niente doppioni).
INSTANT_RE = re.compile(
    r"^(apri|riapri|riaprila|riaprilo|chiudi|chiudila|chiudilo|avvia|lancia|metti|rimetti|alza|abbassa|volume|muto|togli|"
    r"pausa|riprendi|play|riproduci|prossima|precedente|salta|vai|passa|torna|spostati|portami|seleziona|scheda|pagina|tab|"
    r"nuova scheda|ricarica|aggiorna la pagina|indietro|cerca|ingrandisci|riduci|minimizza|massimizza|"
    r"porta|blocca|timer|sveglia|imposta|entra|clicca|accendi la|modalita (gaming|lavoro|notte|standard)|profilo|"
    r"che ore|che giorno|che data|quanto fa|calcola|quanto e|che tempo|meteo|stato dei sistemi|schermo nero|"
    r"routine|avvia la routine|buongiorno jarvis|voglio vedere|vorrei vedere|fammi vedere|nella lente|quali finestre|che finestre|elenca|chiudimi|tocca|schiaccia|pigia|seleziona|trova|trovami|cercami|scrivi|scrivici|scrivimi|digita|digitami|detta|batti|inserisci|metti scritto)\b")
LAST_USER: dict = {}       # ultima frase dell'utente (serve al controllo del mirino quando Gemini non dice cosa clicca)


def ALIAS_HIT(n: str) -> bool:
    """Frase che l'utente ha già usato e che Jarvis ha imparato (vedi commands.ALIASES)."""
    try:
        import commands
        return commands.alias_of(n) is not None
    except Exception:  # noqa: BLE001
        return False


INSTANT_DELAY = 0.32     # trascrizione ferma per tanto così = frase finita
MECH_TOOLS = {"open_app", "close_app", "set_volume", "media_control", "open_url", "browser_search", "youtube",
              "window_control", "open_chat", "clicca", "comando_jarvis", "calculate", "get_datetime", "get_weather",
              "open_folder", "lock_pc", "jarvis_window", "steam_open", "steam_play", "set_reminder", "system_status",
              "screen_action", "web_search", "mouse", "tasti", "watch_video", "open_search_result", "open_search_results",
              "open_sites"}
# strumenti che in Live non servono o hanno un'alternativa migliore
SKIP_TOOLS = {"run_shell"} if not config.ALLOW_SHELL else set()

EXTRA_TOOLS = [
    {"name": "clicca",
     "description": "CLIC ISTANTANEO su un elemento che vedi sullo schermo (contatto, chat, pulsante, link, voce di menu, "
                    "scheda). Passa il testo esatto che vedi scritto sull'elemento, es. «Costa», «Accetta tutto», «Iscriviti». "
                    "Usalo PRIMA di screen_action per i clic semplici: è immediato. Se non trova l'elemento usa screen_action.",
     "parameters": {"type": "OBJECT", "properties": {
         "testo": {"type": "STRING", "description": "Il testo scritto sull'elemento da cliccare"},
         "posizione": {"type": "STRING", "description": "Se ci sono più elementi con quel testo: destra, sinistra, alto, basso, primo, ultimo o un numero"},
         "tipo": {"type": "STRING", "enum": ["clic", "doppio_clic", "clic_destro"], "description": "Default clic"},
         "app": {"type": "STRING", "description": "Facoltativo: l'app in cui si trova (whatsapp, discord, chrome…)"}},
         "required": ["testo"]}},
    {"name": "mouse",
     "description": "MANI SUL MOUSE: sposta il cursore (in modo fluido) e clicca in un punto preciso dello schermo che VEDI "
                    "nell'ultima immagine. x e y vanno da 0 a 1000 (0,0 = angolo in alto a sinistra dell'immagine, 1000,1000 = in "
                    "basso a destra). Usalo per icone, pulsanti senza testo, miniature, punti di un gioco o di una mappa. "
                    "Per gli elementi con un testo scritto preferisci clicca(testo). Dopo il clic ricevi un'immagine nuova: controlla.",
     "parameters": {"type": "OBJECT", "properties": {
         "id": {"type": "NUMBER", "description": "Numero di un elemento dell'ultima immagine «elementi»: clic ESATTO al centro"},
         "x": {"type": "NUMBER", "description": "0-1000, orizzontale (leggi il righello sui bordi)"},
         "y": {"type": "NUMBER", "description": "0-1000, verticale (leggi il righello sui bordi)"},
         "rif": {"type": "STRING", "enum": ["schermo", "lente"], "description": "lente = x,y si riferiscono all'ultima immagine della lente (massima precisione)"},
         "azione": {"type": "STRING", "enum": ["clic", "doppio_clic", "clic_destro", "clic_centrale", "muovi", "trascina"], "description": "Default clic"},
         "x2": {"type": "NUMBER", "description": "Solo per trascina: punto di arrivo (0-1000)"}, "y2": {"type": "NUMBER"},
         "cosa": {"type": "STRING", "description": "Cosa c'è in quel punto (es. «icona del cestino»): attiva il controllo di precisione"}}}},
    {"name": "elementi",
     "description": "PRECISIONE MASSIMA: ti mostra lo schermo con TUTTI gli elementi cliccabili riquadrati e numerati, e ti dà l'elenco "
                    "dei loro nomi. Poi usa mouse(id=N) per cliccare esattamente al centro. Usalo quando devi cliccare qualcosa "
                    "di preciso e non sei sicuro delle coordinate.",
     "parameters": {"type": "OBJECT", "properties": {"motivo": {"type": "STRING"}}}},
    {"name": "lente",
     "description": "LENTE D'INGRANDIMENTO: ingrandisce una zona dello schermo a risoluzione piena (x1,y1 = angolo in alto a sinistra, "
                    "x2,y2 = in basso a destra, 0-1000 sull'ultima immagine). Per leggere testi piccoli o puntare icone minuscole; "
                    "poi mouse(x, y, rif=lente) usa le coordinate del righello della lente.",
     "parameters": {"type": "OBJECT", "properties": {"x1": {"type": "NUMBER"}, "y1": {"type": "NUMBER"},
                                                     "x2": {"type": "NUMBER"}, "y2": {"type": "NUMBER"}},
                    "required": ["x1", "y1", "x2", "y2"]}},
    {"name": "scrivi",
     "description": "Scrive un testo con la tastiera dove c'è il cursore (casella di ricerca, campo, messaggio). MAI password "
                    "o dati di pagamento. Se serve premere invio dopo, metti invio=true.",
     "parameters": {"type": "OBJECT", "properties": {"testo": {"type": "STRING"}, "invio": {"type": "BOOLEAN"}}, "required": ["testo"]}},
    {"name": "tasti",
     "description": "TASTIERA COMPLETA. Qualsiasi tasto o scorciatoia di Windows e delle app: «enter», «esc», «ctrl+c», «ctrl+shift+t», "
                    "«win+d», «win+shift+s», «alt+tab», «alt+f4», «f11», frecce, «pageup», «home», «end», «delete», «menu», «printscreen», "
                    "tasti multimediali («playpause», «volumeup»), simboli («?», «@»). Sequenze separate da virgola «ctrl+a, ctrl+c», "
                    "ripetizioni «down x5», «tab x3». Con secondi>0 il tasto resta premuto (es. giochi: «w» per 2 secondi).",
     "parameters": {"type": "OBJECT", "properties": {"combinazione": {"type": "STRING"},
                                                     "secondi": {"type": "NUMBER", "description": "Tieni premuto per tot secondi (max 10)"}},
                    "required": ["combinazione"]}},
    {"name": "scorri",
     "description": "Scorre una pagina o un elenco. Lo scorrimento avviene SOTTO IL CURSORE: indica DOVE con x,y (0-1000 "
                    "sull'ultima immagine, un punto dentro l'area da scorrere) oppure con zona. Es. elenco chat di WhatsApp: "
                    "zona=sinistra (o x≈90). Dopo guarda l'immagine nuova: se non si è mosso, prova i tasti pageup/pagedown.",
     "parameters": {"type": "OBJECT", "properties": {"direzione": {"type": "STRING", "enum": ["su", "giu"]},
                                                     "quanto": {"type": "NUMBER", "description": "1-15 scatti, default 5"},
                                                     "x": {"type": "NUMBER"}, "y": {"type": "NUMBER"},
                                                     "zona": {"type": "STRING", "enum": ["sinistra", "centro", "destra"]}},
                    "required": ["direzione"]}},
    {"name": "comando_jarvis",
     "description": "Esegue i comandi interni di Jarvis passando la frase dell'utente così com'è: stand-by / a cuccia, "
                    "chiuditi / spegniti (chiude Jarvis), routine («modalità gaming», «buongiorno»), profili, timer, sveglie, "
                    "«stato dei sistemi», modalità ascolto/psicologo e ritorno alla normale, volume rapido, meteo rapido, "
                    "calcoli, aprire siti o impostazioni di Windows. Se non sai quale strumento usare per un ordine breve, prova questo.",
     "parameters": {"type": "OBJECT", "properties": {
         "frase": {"type": "STRING", "description": "La richiesta dell'utente, testuale"}}, "required": ["frase"]}},
]


KNOWLEDGE = """
REGOLA FISSA N.1 — AGISCI CON IL CURSORE (l'utente lo vuole SEMPRE, senza doverlo ricordare):
ogni azione sullo schermo la fai muovendo il cursore e cliccando, come una persona con il mouse: per aprire, chiudere,
selezionare, cambiare scheda, premere pulsanti, scrivere in un campo (prima ci clicchi dentro con il cursore, poi scrivi).
Usa mouse() / clicca() sull'elemento giusto. Le scorciatoie da tastiera (tasti) le usi SOLO se non esiste niente da
cliccare sullo schermo o se l'utente chiede proprio un tasto. Non dire mai «fatto» se non hai cliccato davvero.

REGOLA FISSA N.1b — MAI I PULSANTI DELLA FINESTRA: la X in alto a destra dello schermo (e Riduci/Ingrandisci accanto) chiude
o riduce TUTTO il programma (Firefox, Steam…). Non cliccarla mai, a meno che l'utente chieda proprio di chiudere quel programma:
le icone dei siti (lente, menu, profilo) stanno sempre PIÙ IN BASSO, dentro la pagina. Jarvis comunque blocca quei clic.

REGOLA FISSA N.2 — NIENTE FALSI «FATTO», NIENTE LAMENTELE: dopo ogni clic, scrittura o invio leggi la riga VERIFICA. Dici
«fatto» SOLO se lo schermo è cambiato nel modo giusto. Se non è cambiato niente NON dirlo e non lamentarti: l'utente lo vede
già, resta in silenzio. Mai tentativi a raffica da solo. Quando l'utente dice «riprova», «riprovaci», «ancora», «rifallo»,
rifai SUBITO la stessa identica azione nello stesso modo, senza pensarci e senza domande.

JARVIS LINK (estensione del browser): quando è collegata, nel browser elementi() e clicca() leggono la PAGINA VERA, non lo
screenshot: nomi giusti, posizione esatta, e anche le icone senza nome con un indizio, ad esempio «cerca (icona lente di
ingrandimento, ricerca)», «riproduci (icona play)», «chiudi (icona X della pagina)». Nel browser usa SEMPRE elementi() o
clicca(testo) prima di provare coordinate a occhio.

FINESTRE E SCHEDE NUMERATE: Jarvis ricorda le finestre in ordine di apertura (finestra 1, 2… anche per programma) e le
schede da sinistra (scheda 1, 2…). Per «quell'altra», «la prima», «quella di prima», «chiudi l'altra», «vai alla finestra 2»
usa comando_jarvis con la frase dell'utente: se è ambiguo è Jarvis a chiedere «Quale chiudo, la 1 o la 2?». Tu non indovinare
mai quale chiudere.

ORIENTAMENTO: sinistra e destra sono quelle dell'utente che guarda lo schermo: sinistra = x vicino a 0, destra = x vicino a 1000;
alto = y vicino a 0. Ogni voce di elementi() riporta zona e coordinate: usale per distinguere elementi uguali, e in clicca usa
posizione (destra/sinistra/alto/basso/primo/ultimo/numero) quando il testo compare più volte.
BROWSER: le chiami sempre «schede» (non «pagine»). «Chiudi questa pagina/finestra» = chiudi la scheda in cui è l'utente.
COMPLETA SEMPRE AL 100%: dividi l'ordine in passi, eseguili tutti uno dopo l'altro senza fermarti a metà e senza chiedere
conferma per i passi intermedi. Dopo ogni azione leggi la riga VERIFICA e guarda l'immagine nuova. Di' «fatto» SOLO quando
vedi il risultato sullo schermo; se dopo 3 tentativi diversi non ci riesci, spiega con precisione cosa vedi e dove ti sei bloccato.
I comandi arrivano dalla voce e possono essere trascritti male: interpreta con buon senso nomi simili (uozzap/whats app =
WhatsApp, stim/steem = Steam, discor = Discord, spotifai = Spotify, iutub = YouTube) e parole a metà.
WINDOWS 11 (scorciatoie sicure): Win = Start · Win+S cerca · Win+E Esplora file · Win+I Impostazioni · Win+A impostazioni rapide
(wifi, bluetooth, volume) · Win+N notifiche · Win+V cronologia appunti · Win+Shift+S ritaglio schermo · Win+D desktop ·
Alt+Tab cambia finestra · Win+frecce affianca/ingrandisci · Win+Tab vista attività · Ctrl+Shift+Esc Gestione attività ·
Win+L blocca · Alt+F4 chiude la finestra attiva · Win+. emoji. Le finestre ridotte a icona si riaprono dalla barra in basso.
WHATSAPP desktop: elenco chat a SINISTRA, conversazione a DESTRA, campo «Scrivi un messaggio» in basso a destra, Invio invia.
Ctrl+F (o la casella «Cerca» in alto a sinistra) cerca chat; Ctrl+N nuova chat; menu ⋮ in alto a destra della chat →
«Info contatto». Per aprire una chat open_chat. Se la chat giusta è GIÀ aperta sullo schermo (la vedi nell'immagine o l'hai appena
aperta) e l'utente dice «scrivile/scrivigli/rispondi…», usa write_in_open_chat: NON ricercare il contatto. send_message solo
se la chat non è aperta. Vale per ogni app di messaggistica (Discord, Telegram, Messenger, Instagram…).
WEB: «apri il primo/secondo sito» → open_search_result (modo nuova se dice «in una pagina diversa»); «apri i primi 3 siti»
→ open_search_results; più siti per nome → open_sites. Per guardare un film o un video in una pagina → watch_video: chiude da
solo le pubblicità che si aprono al clic, lo avvia, lo mette a schermo intero e lo verifica; poi di' SOLO «Buona visione».
Chiamalo SUBITO: non cliccare tu «Riproduci», non premere F11 né Ctrl+W. Mentre lavora non fare NESSUN'altra azione.
«Chiudi la pubblicità» → close_ads. «Metti un film» → apre Google e l'utente scrive da solo.
DISCORD: server nella colonna più a sinistra, canali nella seconda colonna, chat al centro, membri a destra.
Ctrl+K cerca e salta a qualsiasi server/canale/persona (il modo più rapido) · Ctrl+Shift+M muta il microfono ·
Ctrl+Shift+D silenzia l'audio · Alt+Su/Giù cambia canale · Ctrl+Alt+Su/Giù cambia server · Esc segna come letto.
STEAM: se all'avvio chiede l'accesso, gli account salvati sono RIQUADRI con avatar e nome: clicca il riquadro con il nome
dell'account (elementi() o la lente se non ha testo leggibile). In alto: NEGOZIO · LIBRERIA · COMUNITÀ · nome profilo.
Giochi: usa steam_play / steam_open (protocollo steam://, istantaneo) prima di cliccare; amici e chat: steam://open/friends;
download: steam://open/downloads. Non comprare nulla e non toccare il portafoglio senza un sì esplicito.
"""


CTRL_TOKENS = re.compile(r"<\s*(?:ctrl|unused|pad|eos|bos|start_of_\w+|end_of_\w+|\|[^>|]*\|)\s*\d*\s*>", re.I)


def clean_tx(t: str) -> str:
    """Toglie dalle trascrizioni i segnali interni del modello (es. «<ctrl46>»): non sono parole."""
    return CTRL_TOKENS.sub("", t or "")


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^\w ]", " ", "".join(c for c in s if not unicodedata.combining(c)))


def models() -> list[str]:
    return [m.strip() for m in config.env("LIVE_MODEL", DEFAULT_MODELS).split(",") if m.strip()]


def available() -> bool:
    return bool(config.env("GEMINI_API_KEY"))


def screen_on() -> bool:
    v = settings.get("info", "live_screen")
    return IS_WIN and (v is None or bool(v))


# ---------------------------------------------------------------- fotogrammi dello schermo
_last_thumb = None
LAST_REGION: tuple[int, int, int, int] | None = None   # schermo dell'ultima immagine mandata a Gemini (per le coordinate)


def grab_frame(force: bool = False) -> bytes | None:
    """JPEG leggero del monitor in primo piano, solo se è cambiato (o se force). None se non c'è niente di nuovo."""
    global _last_thumb, LAST_REGION
    from PIL import ImageGrab, ImageChops, ImageStat
    import vision
    import winkeys
    try:
        fg = winkeys.user32.GetForegroundWindow()
        jw = winkeys.find_jarvis_window()
        if jw and fg == jw and not force:
            return None                               # in primo piano c'è Jarvis: niente da guardare
        region = vision._monitor_of_foreground()
        img = ImageGrab.grab(bbox=region, all_screens=True).convert("RGB")
    except Exception as e:  # noqa: BLE001
        log.debug("fotogramma: %s", e)
        return None
    thumb = img.resize((64, 36)).convert("L")
    if not force and _last_thumb is not None:
        diff = ImageStat.Stat(ImageChops.difference(thumb, _last_thumb)).mean[0]
        if diff < 1.5:
            return None
    _last_thumb = thumb
    LAST_REGION = region
    w = img.width if force else min(img.width, 1920)          # forzato = risoluzione piena dello schermo
    if img.width > w:
        img = img.resize((w, round(img.height * w / img.width)))
    annotate(img, region)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82 if force else 68)
    return buf.getvalue()


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def annotate(img, region, ruler: bool = True, cursor: bool = True):
    """Righello 0-1000 sui bordi (per dare coordinate precise) e il cursore del mouse disegnato (per sapere dov'è)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    W, H = img.size
    fs = max(11, W // 150)
    font = _font(fs)
    if ruler:
        for v in range(0, 1001, 50):
            x, y = round(v / 1000 * (W - 1)), round(v / 1000 * (H - 1))
            big = v % 100 == 0
            L = fs if big else fs // 2
            d.line([(x, 0), (x, L)], fill=(255, 0, 200, 230), width=2 if big else 1)
            d.line([(0, y), (L, y)], fill=(255, 0, 200, 230), width=2 if big else 1)
            if big and 0 < v < 1000:
                d.rectangle([x + 2, 0, x + 2 + fs * 1.9, fs + 2], fill=(0, 0, 0, 170))
                d.text((x + 3, 1), str(v), fill=(255, 120, 230, 255), font=font)
                d.rectangle([0, y + 2, fs * 1.9 + 2, y + fs + 4], fill=(0, 0, 0, 170))
                d.text((1, y + 3), str(v), fill=(255, 120, 230, 255), font=font)
    if cursor and IS_WIN:
        try:
            import winkeys
            cx, cy = winkeys.cursor_pos()
            l, t, r, b = region
            if l <= cx < r and t <= cy < b:
                px, py = (cx - l) * W / (r - l), (cy - t) * H / (b - t)
                R = max(9, W // 140)
                c = (255, 40, 40, 255)
                d.ellipse([px - R, py - R, px + R, py + R], outline=c, width=2)
                for a, b2 in (((-1.8, 0), (-.4, 0)), ((.4, 0), (1.8, 0)), ((0, -1.8), (0, -.4)), ((0, .4), (0, 1.8))):
                    d.line([(px + a[0] * R, py + a[1] * R), (px + b2[0] * R, py + b2[1] * R)], fill=c, width=2)
        except Exception:  # noqa: BLE001
            pass


LAST_MARKS: list[dict] = []                              # elementi numerati dell'ultima immagine «elementi»
LAST_ZOOM: tuple[int, int, int, int] | None = None       # zona dell'ultima «lente»


def marked_frame() -> tuple[bytes, str]:
    """Schermo intero con TUTTI gli elementi cliccabili riquadrati e numerati (Set-of-Mark) + l'elenco in testo."""
    global LAST_MARKS, LAST_REGION
    from PIL import ImageGrab, ImageDraw
    import vision
    region = vision._monitor_of_foreground()
    img = ImageGrab.grab(bbox=region, all_screens=True).convert("RGB")
    els = [e for e in vision.ui_elements(region, budget=2.5, limit=160) if e.get("name", "").strip() or e["type"] != "TextControl"]
    LAST_MARKS, LAST_REGION = els, region
    w = min(img.width, 1920)
    k = w / img.width
    if k < 1:
        img = img.resize((w, round(img.height * k)))
    d = ImageDraw.Draw(img)
    font = _font(max(12, w // 130))
    for i, e in enumerate(els, 1):
        l, t, r, b = [(v - o) * k for v, o in zip(e["rect"], (region[0], region[1], region[0], region[1]))]
        d.rectangle([l, t, r, b], outline=(255, 0, 200), width=2)
        tag = str(i)
        tw, fh = d.textlength(tag, font=font) + 6, font.size + 4
        ty = t - fh if t - fh >= 0 else t
        d.rectangle([l, ty, l + tw, ty + fh], fill=(255, 0, 200))
        d.text((l + 3, ty + 1), tag, fill=(255, 255, 255), font=font)
    annotate(img, region, ruler=False)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    TYPE_IT = getattr(vision, "TYPE_IT", {})
    def _line(i, e):
        where, nx, ny = zone(e["rect"], region)
        return f"[{i}] {TYPE_IT.get(e['type'], 'elemento')} «{e['name'][:50]}» · {where} (x={nx}, y={ny})"
    listing = "\n".join(_line(i, e) for i, e in enumerate(els, 1))
    return buf.getvalue(), listing


def lens_frame(x1: float, y1: float, x2: float, y2: float) -> bytes:
    """LENTE: ritaglia una zona (coordinate 0-1000 dell'ultima immagine) a risoluzione PIENA e la ingrandisce, con righello."""
    global LAST_ZOOM
    from PIL import ImageGrab
    import vision
    rl, rt, rr, rb = LAST_REGION or vision._monitor_of_foreground()
    xa, xb = sorted((clamp01(x1 / 1000), clamp01(x2 / 1000)))
    ya, yb = sorted((clamp01(y1 / 1000), clamp01(y2 / 1000)))
    l, r = int(rl + xa * (rr - rl)), int(rl + xb * (rr - rl))
    t, b = int(rt + ya * (rb - rt)), int(rt + yb * (rb - rt))
    if r - l < 80:
        c = (l + r) // 2; l, r = c - 40, c + 40
    if b - t < 60:
        c = (t + b) // 2; t, b = c - 30, c + 30
    LAST_ZOOM = (l, t, r, b)
    img = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True).convert("RGB")
    sc = max(1.0, min(6.0, 1280 / img.width, 900 / img.height))
    if sc > 1:
        from PIL import Image
        img = img.resize((round(img.width * sc), round(img.height * sc)), Image.LANCZOS)
    annotate(img, (l, t, r, b))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def hands(name: str, args: dict) -> str:
    """Le mani di Jarvis su mouse e tastiera (chiamate da Gemini Live, che vede lo schermo)."""
    import vision
    import winkeys
    if name == "mouse":
        az = args.get("azione") or "clic"
        hit, x, y = None, None, None
        if args.get("id") not in (None, "", 0):                       # elemento numerato: centro esatto
            try:
                e = LAST_MARKS[int(args["id"]) - 1]
                el, et, er, eb = e["rect"]
                hit, x, y = e, (el + er) / 2, (et + eb) / 2
            except (IndexError, ValueError, TypeError):
                return "ERRORE: numero non valido. Chiama prima elementi() e usa un numero dell'elenco."
        else:
            if args.get("x") is None or args.get("y") is None:
                return "ERRORE: servono id oppure x e y."
            region = (LAST_ZOOM if args.get("rif") == "lente" and LAST_ZOOM else None) or LAST_REGION or vision._monitor_of_foreground()
            l, t, r, b = region
            x = l + clamp01(float(args["x"]) / 1000) * (r - l)
            y = t + clamp01(float(args["y"]) / 1000) * (b - t)
            if az != "trascina":
                hit, x, y = _snap_to_element(x, y, LAST_REGION or region, tight=args.get("rif") == "lente")
                if not hit and az in ("clic", "doppio_clic", "clic_destro"):
                    # «guarda, punta, correggi»: clic a occhio su qualcosa senza nome → mirino sul punto e controllo
                    what = str(args.get("cosa") or LAST_USER.get("text") or "l'elemento richiesto dall'utente")
                    try:
                        full = vision._monitor_of_foreground()
                        img, _small, _k = vision._snap(full)
                        t_chk = time.time()
                        verdict, x2, y2 = vision.check_point(img, full, x, y, what)
                        log.info("AZIONE controllo punto «%s» @(%d, %d) → %s (%d, %d) in %.2fs", what[:40], x, y, verdict,
                                 x2, y2, time.time() - t_chk)
                        if verdict == "assente":
                            return (f"NON cliccato: con il mirino ho controllato e in quel punto non c'è «{what}». Usa "
                                    "elementi() oppure guarda meglio l'immagine e riprova con un altro punto.")
                        x, y = x2, y2
                    except Exception:  # noqa: BLE001
                        pass
        x, y = int(x), int(y)
        if az == "muovi":
            winkeys.glide(x, y)
        elif az == "trascina":
            region = LAST_ZOOM if args.get("rif") == "lente" and LAST_ZOOM else (LAST_REGION or vision._monitor_of_foreground())
            l, t, r, b = region
            x2 = int(l + clamp01(float(args.get("x2", 500)) / 1000) * (r - l))
            y2 = int(t + clamp01(float(args.get("y2", 500)) / 1000) * (b - t))
            winkeys.drag(x, y, x2, y2)
            return f"Trascinato da ({x}, {y}) a ({x2}, {y2}). Guarda la nuova immagine per controllare."
        else:
            btn = {"clic_destro": "right", "clic_centrale": "middle"}.get(az, "left")
            if winkeys.click(x, y, button=btn, double=az == "doppio_clic") is False:
                return (f"BLOCCATO: in ({x}, {y}) c'è il pulsante «{winkeys.LAST_BLOCK.get('what')}» della FINESTRA (barra del "
                        "titolo), non un elemento del sito. Non l'ho cliccato. L'elemento che cerchi è più in basso, dentro la "
                        "pagina: usa elementi() o rifai la lente su una zona più bassa.")
        what = f"«{hit['name'][:40]}»" if hit and hit.get("name") else f"il punto ({x}, {y})"
        return f"{'Cursore su' if az == 'muovi' else 'Cliccato'} {what}. Guarda la nuova immagine (il cerchio rosso è il cursore)."
    if name == "scrivi":
        txt = str(args.get("testo", ""))
        hud_out_of_the_way()
        winkeys.type_text(txt)
        if args.get("invio"):
            time.sleep(0.15)
            winkeys.press("enter")
        return f"Scritto «{txt[:60]}»" + (" e premuto invio." if args.get("invio") else ".")
    if name == "tasti":
        combo = str(args.get("combinazione", "")).strip()
        combo = re.sub(r"\binvio\b", "enter", re.sub(r"\bspazio\b", "space", combo, flags=re.I), flags=re.I)
        sec = float(args.get("secondi") or 0)
        try:
            if sec > 0:
                winkeys.hold(combo, sec)
                return f"Tenuto premuto {combo} per {min(10, sec):.1f} s."
            done = winkeys.keys(combo)
            return "Premuto " + ", poi ".join(done) + "."
        except KeyError as e:
            return f"ERRORE: tasto sconosciuto {e}. Usa nomi come enter, esc, tab, ctrl, alt, shift, win, f1-f24, up, down, pageup, home."
    if name == "scorri":
        n = int(max(1, min(15, float(args.get("quanto") or 5))))
        l, t, r, b = vision._monitor_of_foreground()
        try:
            fl, ft, fr, fb = __import__("tools")._win_rect(winkeys.user32.GetForegroundWindow())
        except Exception:  # noqa: BLE001
            fl, ft, fr, fb = l, t, r, b
        cx, cy = (fl + fr) // 2, (ft + fb) // 2
        if args.get("x") is not None and args.get("y") is not None:      # punto preciso visto sull'immagine
            rl, rt, rr, rb = LAST_REGION or (l, t, r, b)
            cx = int(rl + clamp01(float(args["x"]) / 1000) * (rr - rl))
            cy = int(rt + clamp01(float(args["y"]) / 1000) * (rb - rt))
        elif args.get("zona") == "sinistra":                              # es. elenco chat di WhatsApp/Discord/Telegram
            cx = fl + max(160, int((fr - fl) * .09))
        elif args.get("zona") == "destra":
            cx = fr - max(160, int((fr - fl) * .09))
        winkeys.scroll(n if args.get("direzione") == "su" else -n, cx, cy)
        return f"Scorso {'su' if args.get('direzione') == 'su' else 'giù'} di {n}."
    return "ERRORE: azione sconosciuta."


def _snap_to_element(x: float, y: float, region, tight: bool = False):
    """Se il punto cade dentro (o vicinissimo a) un elemento vero, restituisce il suo centro esatto."""
    import vision
    try:
        near = []
        l, t, r, b = region
        for e in vision.ui_elements(region, budget=1.0, limit=300):
            el, et, er, eb = e["rect"]
            dist = max(el - x, 0, x - er) + max(et - y, 0, y - eb)
            if dist <= (6 if tight else 18) and (er - el) * (eb - et) < (r - l) * (b - t) * .15:
                near.append((dist, (er - el) * (eb - et), e))
        if near:
            e = min(near, key=lambda z: (z[0], z[1]))[2]
            el, et, er, eb = e["rect"]
            if tight and not (el <= x <= er and et <= y <= eb):
                return None, x, y
            return e, (el + er) / 2, (et + eb) / 2
    except Exception:  # noqa: BLE001
        pass
    return None, x, y


def clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


SCREEN_TOOLS = {"clicca", "mouse", "scrivi", "tasti", "scorri", "elementi", "lente", "screen_action", "open_chat",
                "send_message", "learn_contact", "look_at_screen", "write_in_open_chat", "watch_video", "open_search_result",
                "open_search_results"}


def hud_out_of_the_way():
    """Se davanti c'è la HUD di Jarvis, si fa da parte (riduce a icona: resta il Mini Jarvis) e torna davanti l'app di prima.
    Senza questo, Gemini vedeva l'app sotto ma il clic finiva sulla HUD."""
    import winkeys
    try:
        jw = winkeys.find_jarvis_window()
        if jw and winkeys.user32.GetForegroundWindow() == jw:
            winkeys.user32.ShowWindow(jw, 6)           # 6 = riduci a icona e attiva la finestra successiva
            time.sleep(0.3)
        # Windows spesso «attiva» l'app sotto senza darle davvero la tastiera: gliela do io (niente più clic a mano)
        h = winkeys.user_window()
        if h and winkeys.user32.GetForegroundWindow() != h:
            winkeys.force_foreground(h)
    except Exception:  # noqa: BLE001
        pass


def screen_sig():
    """Impronta dello schermo + finestra davanti, per capire se un'azione ha avuto effetto (vedi verify.py)."""
    import verify
    return verify.sig()


def verify_after(before, wait: float = 0.9, what: str = "azione") -> str:
    """Verifica post-azione: confronta lo schermo prima/dopo (a blocchi + zona del cursore) e dice a Gemini com'è andata.
    Torna appena lo schermo cambia, quindi di solito in 0,1–0,3 s invece di un'attesa fissa."""
    if not before:
        return ""
    import verify
    import winkeys
    t0 = time.time()
    pt = winkeys.cursor_pos()
    ok, det = verify.wait_change(before, pt, timeout=wait)
    is_click = what in ("clicca", "mouse")
    verify.record(what, "", "gemini", pt if is_click else "-", t0, ok, det)
    if not ok and is_click:
        verify.RETRY.clear()
        verify.RETRY.update({"kind": "clic", "target": what, "goal": "", "tried": ["gemini"], "point": pt, "t": time.time()})
        return ("VERIFICA: non è cambiato niente sullo schermo. Non dire «fatto», non lamentarti e non riprovare da solo: "
                "resta in silenzio (l'utente lo vede già). Se l'utente dice «riprova» o «riprovaci», rifai ESATTAMENTE la "
                "stessa azione, nello stesso punto, senza domande.")
    after = verify.sig(before["region"])
    if after and before["title"] != after["title"]:
        return f"VERIFICA: ora in primo piano c'è «{after['title']}» (prima «{before['title']}»)."
    return "VERIFICA: lo schermo è cambiato. Controlla nell'immagine nuova che sia proprio il risultato voluto prima di dire fatto."


def zone(rect, region) -> tuple[str, int, int]:
    """Dove sta un elemento, come lo direbbe una persona che guarda lo schermo: «in alto a sinistra», x/y 0-1000."""
    l, t, r, b = region
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    nx, ny = int((cx - l) / max(1, r - l) * 1000), int((cy - t) / max(1, b - t) * 1000)
    h = "sinistra" if nx < 333 else "destra" if nx > 666 else "centro"
    v = "in alto" if ny < 333 else "in basso" if ny > 666 else "a metà altezza"
    return f"{v} a {h}" if h != "centro" else f"{v} al centro", nx, ny


POS_WORDS = {"sinistra": "left", "destra": "right", "alto": "top", "sopra": "top", "basso": "bottom", "sotto": "bottom",
             "primo": "first", "prima": "first", "ultimo": "last", "ultima": "last", "centro": "center"}


def _pick_by_position(cands: list[dict], pos: str | None, region) -> dict:
    """Tra più elementi con lo stesso testo sceglie quello nella posizione detta (destra/sinistra/alto/basso/primo/ultimo/N)."""
    if not pos or len(cands) == 1:
        return cands[0]
    p = _norm(str(pos))
    cx = lambda e: (e["rect"][0] + e["rect"][2]) / 2   # noqa: E731
    cy = lambda e: (e["rect"][1] + e["rect"][3]) / 2   # noqa: E731
    m = re.search(r"\d+", p)
    reading = sorted(cands, key=lambda e: (round(cy(e) / 40), cx(e)))     # ordine di lettura: righe, poi da sinistra
    if m:
        return reading[min(len(reading), max(1, int(m.group()))) - 1]
    for w, k in POS_WORDS.items():
        if w in p:
            if k == "left":
                return min(cands, key=cx)
            if k == "right":
                return max(cands, key=cx)
            if k == "top":
                return min(cands, key=cy)
            if k == "bottom":
                return max(cands, key=cy)
            if k == "first":
                return reading[0]
            if k == "last":
                return reading[-1]
            if k == "center":
                l, t, r, b = region
                return min(cands, key=lambda e: abs(cx(e) - (l + r) / 2) + abs(cy(e) - (t + b) / 2))
    return reading[0]


def click_now(target: str, posizione: str | None = None, button: str = "left", double: bool = False) -> str | None:
    """Clic immediato: rilegge ADESSO gli elementi della finestra in primo piano (menu aperti compresi) e clicca quello
    con il testo giusto. Prima il nome esatto, poi quello che inizia così, poi quello che lo contiene.
    Se ce ne sono più di uno, «posizione» decide quale (destra, sinistra, alto, basso, primo, ultimo, 2…)."""
    import vision
    import winkeys
    want = _norm(target).strip()
    if not want:
        return None
    region = vision._monitor_of_foreground()
    els = vision.ui_elements(region, budget=1.5, limit=300)
    score = lambda e: (3 if _norm(e["name"]).strip() == want else 2 if _norm(e["name"]).strip().startswith(want)  # noqa: E731
                       else 1 if want in _norm(e["name"]) else 0)
    best_s = max((score(e) for e in els), default=0)
    if best_s == 0:                         # nome capito male dalla voce («Atecuccia»): cerco il più simile
        import difflib
        def fz(e):
            nm = _norm(e["name"]).strip()
            head = " ".join(nm.split()[:max(1, len(want.split()))])
            return max(difflib.SequenceMatcher(None, want, nm).ratio(), difflib.SequenceMatcher(None, want, head).ratio())
        ranked = sorted(((fz(e), e) for e in els if e["name"].strip()), key=lambda z: -z[0])
        if not ranked or ranked[0][0] < 0.74:
            return None
        best_s = None
        cands = [ranked[0][1]]
    else:
        cands = [e for e in els if score(e) == best_s]
    inter = [e for e in cands if e["type"] != "TextControl"]
    best = _pick_by_position(inter or cands, posizione, region)
    l, t, r, b = best["rect"]
    if winkeys.click((l + r) // 2, (t + b) // 2, button=button, double=double) is False:
        return None                                          # era un pulsante della finestra (Chiudi…): non cliccato
    where, _x, _y = zone(best["rect"], region)
    extra = f" (ce n'erano {len(cands)}: ho preso quello {where})" if len(cands) > 1 else f" ({where})"
    return best["name"][:40] + extra


class LiveSession:
    """La conversazione. send_audio() riceve il microfono; on_event() manda tutto all'interfaccia;
    on_command(res) applica gli effetti dei comandi interni (stand-by, chiusura, modalità…)."""

    def __init__(self, brain, on_event, on_command=None):
        self.brain = brain
        self.on_event = on_event          # async callable(dict)
        self.on_command = on_command      # async callable(dict) -> None
        self.ws = None
        self.task: asyncio.Task | None = None
        self.active = False
        self.connecting = False
        self.handle: str | None = None
        self.model = None
        self.last_voice = time.time()
        self.user_buf = ""
        self.bot_buf = ""
        self.speaking = False
        self.restart_after_turn = False
        self.after_turn: list = []
        self._send_lock = asyncio.Lock()
        self._sess = 0                   # numero di sessione: i cicli di una sessione chiusa si fermano da soli
        self.last_frame = 0.0
        self._pending: list[str] = []
        self.voice_override: str | None = None
        self.halt_until = 0.0
        self.turn_audio = False
        self.turn_ctrl = False
        self.kill_at = 0.0
        self.kill_until = 0.0
        self.pending: dict = {}      # chiamate di Gemini in attesa di risposta: id -> (nome, task)
        self.bg: dict = {}           # azioni lente già passate in background: id -> task
        self.no_media_res = False
        self.instant_task: asyncio.Task | None = None   # azione istantanea del turno in corso
        self.instant_text = ""
        self._deb: asyncio.Task | None = None
        self.turn_tool = False                          # Gemini ha già chiamato uno strumento in questo turno

    # ------------------------------------------------------------ configurazione
    def _setup(self, model: str) -> dict:
        decls = []
        from brain import _gemini_schema
        for t in tools.TOOLS.values():
            if t["name"] in SKIP_TOOLS:
                continue
            desc = t["description"]
            if t["name"] == "look_at_screen":
                desc = ("Ti mostra ADESSO lo schermo in alta qualità (immagine nitida). Usalo quando devi leggere testi piccoli "
                        "o quando l'utente chiede «guarda», «cosa vedi», «leggimi». Poi rispondi guardando l'immagine.")
            d = {"name": t["name"], "description": desc[:400]}
            if t["parameters"].get("properties"):
                d["parameters"] = _gemini_schema(t["parameters"])
            decls.append(d)
        decls += EXTRA_TOOLS
        voice = self.voice_override or settings.get("voice", "live_voice") or "Charon"
        style = "" if settings.get("voice", "live_style") == "naturale" else (
            " COME PARLI (molto importante): sei un maggiordomo digitale di classe, in stile J.A.R.V.I.S. dei film: voce calma e "
            "profonda da baritono, dizione impeccabile, ritmo misurato e sicuro, mai urlato né entusiasta, pause eleganti. "
            "Ironia britannica sottile e asciutta, cortesia impeccabile, un filo di distacco elegante. Frasi brevi e pulite.")
        eyes = ("Vedi TUTTO lo schermo dell'utente: ti arriva un'immagine aggiornata quando cambia. Usala per capire a cosa si "
                "riferisce («questo», «quello lì», «clicca su Costa»). HAI LE MANI: clicca(testo) per qualsiasi cosa con un testo "
                "scritto (anche voci di menu come «Info contatto»); mouse(x, y 0-1000 sull'ultima immagine) per icone e punti senza "
                "testo; scrivi, tasti (tastiera completa, scorciatoie, sequenze), scorri. PRECISIONE: le immagini hanno un righello 0-1000 sui bordi e il "
                "cursore è il cerchio rosso. Per i clic che contano: 1) testo visibile → clicca(testo); 2) altrimenti elementi() e poi "
                "mouse(id=N); 3) icone minuscole → lente sulla zona e poi mouse(x, y, rif=lente). Le scorciatoie da tastiera sono spesso "
                "la strada più sicura. Lavora a passi: un'azione, guardi l'immagine nuova, la prossima, finché l'obiettivo "
                "è raggiunto; non fermarti a metà e non chiedere permesso per i passaggi intermedi. screen_action solo per compiti "
                "lunghi che non riesci a fare tu. Mai acquisti, pagamenti, password o eliminazioni senza un sì esplicito. "
                "Non descrivere lo schermo se nessuno te lo chiede. " + KNOWLEDGE) \
            if screen_on() else "Se ti serve vedere lo schermo usa look_at_screen."
        sysmsg = self.brain._system("ui") + (
            "\n\nPARLI A VOCE IN TEMPO REALE. Rispondi " + ("in inglese" if settings.en() else "in italiano") +
            ", con frasi brevi e naturali, come in una telefonata: "
            "niente elenchi, niente markdown, niente emoji. Il tuo nome si pronuncia «giàrvis». Se ti interrompono, "
            "smetti e ascolta. " + eyes + " Quando usi uno strumento, prima di chiamarlo dì al massimo due parole "
            "(«Subito.», «Ci penso io.») e dopo conferma in una frase. Se un'azione è ancora in corso riceverai più tardi "
            "un messaggio [ESITO]: riferiscilo in una frase. Per stand-by, chiusura, routine, timer e comandi rapidi usa "
            "comando_jarvis. I messaggi tra parentesi quadre vengono dal sistema, non dall'utente." + style
            + ("\n\nLANGUAGE — TOP PRIORITY: the user chose ENGLISH at startup. Speak ONLY natural British English, in the "
               "voice and manner of J.A.R.V.I.S., and call the user «sir». All the instructions above are in Italian: follow "
               "them, but always answer in English. Tool results may be in Italian: translate them when you speak."
               if settings.en() else ""))
        gen_extra = {} if self.no_media_res else {"mediaResolution": "MEDIA_RESOLUTION_HIGH"}
        setup = {
            "model": f"models/{model}",
            "generationConfig": {
                **gen_extra,
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
            "systemInstruction": {"parts": [{"text": sysmsg}]},
            "tools": [{"functionDeclarations": decls}],
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
            "realtimeInputConfig": {"automaticActivityDetection": {"silenceDurationMs": 450}},
            "contextWindowCompression": {"slidingWindow": {}},
            "sessionResumption": {"handle": self.handle} if self.handle else {},
        }
        return {"setup": setup}

    async def _connect(self):
        from websockets.asyncio.client import connect
        errors = []
        for m in ([self.model] if self.model else []) + [x for x in models() if x != self.model]:
            try:
                ws = await connect(URL, additional_headers={"x-goog-api-key": config.env("GEMINI_API_KEY")},
                                   max_size=None, open_timeout=10, ping_interval=20)
                await ws.send(json.dumps(self._setup(m)))
                first = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if "setupComplete" not in first:
                    raise RuntimeError(str(first)[:200])
                self.ws, self.model = ws, m
                log.info("Live: collegato a %s", m)
                return
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                errors.append(f"{m}: {msg[:120]}")
                log.warning("Live: %s non disponibile (%s)", m, msg[:200])
                if self.handle and "handle" in msg.lower():
                    self.handle = None
        if not self.no_media_res:
            log.warning("Live: riprovo senza la risoluzione immagini alta (non accettata dal modello)")
            self.no_media_res = True
            return await self._connect()
        if not self.voice_override and (settings.get("voice", "live_voice") or "Charon") != "Charon":
            log.warning("Live: provo con la voce Charon (la voce scelta potrebbe non esistere per questo modello)")
            self.voice_override = "Charon"
            return await self._connect()
        raise RuntimeError("; ".join(errors) or "nessun modello Live configurato")

    # ------------------------------------------------------------ ciclo di vita
    async def start(self, greet: str | None = None, text: str | None = None):
        """Avvia la conversazione. greet = istruzione di saluto per Jarvis; text = frase dell'utente da eseguire subito."""
        if self.active or self.connecting:
            if text and self.active:
                await self.send_typed(text)
            elif text:
                self._pending.append(text)       # sto ancora collegando: la frase parte appena pronto
            return
        if not available():
            await self.on_event({"type": "live", "state": "error", "text": "Per parlare con Jarvis serve la chiave Gemini nel file .env."})
            return
        self.connecting = True
        self.last_voice = time.time()
        try:
            await self._connect()
        except Exception as e:  # noqa: BLE001
            self.connecting = False
            await self.on_event({"type": "live", "state": "error", "reason": "unavailable",
                                 "text": "Gemini Live non risponde (quota o modello): uso la voce di riserva finché non torna."})
            log.warning("Live non avviata: %s", e)
            return
        self.connecting = False
        self.active = True
        self._sess += 1
        self.user_buf = self.bot_buf = ""
        await self.on_event({"type": "live", "state": "on", "model": self.model, "screen": screen_on()})
        self.task = asyncio.create_task(self._reader(self._sess))
        asyncio.create_task(self._idle_watch(self._sess))
        if IS_WIN:
            asyncio.create_task(self._screen_loop(self._sess))
        pend, self._pending = self._pending, []
        if text:
            pend.insert(0, text)
        if pend:
            for t in pend:
                await self.send_typed(t)
        elif greet:
            await self.send_text(greet)

    async def stop(self, reason: str = "user", text: str = ""):
        if not self.active:
            return
        self.active = False
        self._sess += 1
        try:
            if self.ws:
                await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        self.ws = None
        self.handle = None
        self.speaking = False
        await self.on_event({"type": "live", "state": "off", "reason": reason, "text": text})

    async def restart(self):
        """Riapre la sessione con le istruzioni aggiornate (es. modalità ascolto attivata)."""
        if not self.active:
            return
        sess = self._sess
        self._sess += 1                  # prima di chiudere: il vecchio lettore capisce che deve fermarsi
        try:
            if self.ws:
                await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        self.handle = None
        try:
            await self._connect()
        except Exception as e:  # noqa: BLE001
            self.active = False
            await self.on_event({"type": "live", "state": "error", "reason": "unavailable", "text": f"Live interrotta: {str(e)[:100]}"})
            return
        log.info("Live: sessione riaperta (%s -> %s)", sess, self._sess)
        self.task = asyncio.create_task(self._reader(self._sess))
        asyncio.create_task(self._idle_watch(self._sess))
        if IS_WIN:
            asyncio.create_task(self._screen_loop(self._sess))

    async def _idle_watch(self, sess: int):
        while self.active and sess == self._sess:
            await asyncio.sleep(5)
            if self.active and sess == self._sess and not self.speaking and time.time() - self.last_voice > IDLE_SECONDS:
                await self.stop("idle")

    # ------------------------------------------------------------ ingressi: voce, testo, schermo
    async def _send(self, obj: dict) -> bool:
        if not self.ws:
            return False
        try:
            async with self._send_lock:
                await self.ws.send(json.dumps(obj))
            return True
        except Exception:  # noqa: BLE001
            return False

    async def send_audio(self, b64: str):
        if self.active:
            await self._send({"realtimeInput": {"audio": {"data": b64, "mimeType": "audio/pcm;rate=16000"}}})

    async def send_typed(self, text: str):
        """Testo scritto dall'utente durante la conversazione: prima la parte istantanea, poi Gemini."""
        if self._deb:
            self._deb.cancel()
        task = self.instant(text)
        done = await task if task else None
        if done:
            await self.send_text(f"[Sistema] L'utente ha scritto «{text}» e l'ho già eseguito io: {done} "
                                 "Conferma in due o tre parole, non rifarlo.")
        else:
            self.instant_task = None
            await self.send_text(text)

    async def send_text(self, text: str):
        self.last_voice = time.time()
        if self.active:
            await self._send({"realtimeInput": {"text": text}})

    async def send_frame(self, force: bool = False) -> bool:
        jpg = await asyncio.to_thread(grab_frame, force)
        if not jpg or not self.active:
            return False
        self.last_frame = time.time()
        return await self._send({"realtimeInput": {"video": {"data": base64.b64encode(jpg).decode(), "mimeType": "image/jpeg"}}})

    async def _screen_loop(self, sess: int):
        global _last_thumb
        _last_thumb = None
        await asyncio.sleep(0.8)
        while self.active and sess == self._sess:
            try:
                if screen_on() and self.brain.mode != "therapist":
                    stale = time.time() - self.last_frame > SCREEN_KEEPALIVE
                    if stale:
                        _last_thumb = None
                    await self.send_frame(False)
            except Exception as e:  # noqa: BLE001
                log.debug("schermo live: %s", e)
            await asyncio.sleep(SCREEN_EVERY)

    @staticmethod
    def is_kill(text: str) -> str | None:
        n = re.sub(r"[^\w\s]", " ", _norm(text or "")).strip()
        n = re.sub(r"^(ehi |ok |dai |no |oh )+", "", re.sub(r"\s+", " ", n))
        n = re.sub(r"^((ti )?ho detto |ripeto |per favore )+", "", n).strip()
        m = KILL_RE.fullmatch(n)
        return (m.group(2) + (m.group(4) or "")).strip() if m else None

    async def kill_all(self, said: str = ""):
        """STOP totale: zittisce la voce, annulla le azioni in corso e in coda, ferma guardiano video e agente schermo."""
        if time.time() < self.kill_until:
            return
        now = time.time()
        self.kill_at, self.kill_until = now, now + KILL_HOLD
        log.info("Live: STOP TOTALE («%s») — annullo %d azioni in corso", said.strip()[:40], len(self.pending) + len(self.bg))
        # 1) le azioni che girano in thread si fermano al loro prossimo controllo
        try:
            import vision
            vision.cancel_agent()
        except Exception:  # noqa: BLE001
            pass
        try:
            import searchmacro
            searchmacro.cancel()                          # macro di ricerca: si ferma prima del passo dopo, appunti ripristinati
        except Exception:  # noqa: BLE001
            pass
        try:
            import webnav
            webnav.cancel()
        except Exception:  # noqa: BLE001
            pass
        try:
            import commands
            commands.PENDING.clear()                      # conferme in sospeso (spegni PC…) annullate
        except Exception:  # noqa: BLE001
            pass
        # 2) coda e comandi istantanei
        if self._deb:
            self._deb.cancel()
        if self.instant_task and not self.instant_task.done():
            self.instant_task.cancel()
        self.after_turn, self.restart_after_turn = [], False
        self.user_buf = self.bot_buf = ""
        self.instant_task, self.instant_text, self.turn_tool = None, "", False
        self.halt_until = 0.0
        # 3) silenzio subito nel HUD
        self.speaking = False
        await self.on_event({"type": "live_interrupted"})
        await self.on_event({"type": "tool", "name": "⛔ STOP: tutto annullato", "args": {}})
        # 4) Gemini: ogni chiamata ancora aperta riceve «annullato», poi l'ordine di fermarsi
        pend, self.pending = self.pending, {}
        bg, self.bg = self.bg, {}
        for job in bg.values():
            if not job.done():
                job.cancel()
        responses = []
        for cid, (name, job) in pend.items():
            if not job.done():
                job.cancel()
            responses.append({"id": cid, "name": name, "response": {"result": "ANNULLATO dall'utente (STOP). Non riprovare."}})
        if responses:
            try:
                await self._send({"toolResponse": {"functionResponses": responses}})
            except Exception:  # noqa: BLE001
                pass
        try:
            await self.send_text("[Sistema] L'utente ha detto STOP. Ho annullato TUTTO: azioni in corso, azioni in coda e "
                                 "richieste precedenti. Dimentica i compiti di prima: non riprenderli, non riprovare, non "
                                 "proporre niente. Rispondi SOLO «Fermo.» e resta in ascolto.")
        except Exception:  # noqa: BLE001
            pass

    async def _nudge_if_unhandled(self, u: str, task, ctrl: bool):
        born = time.time()
        if task:
            try:
                done = await asyncio.wait_for(asyncio.shield(task), FAST_WAIT + 1)
            except Exception:  # noqa: BLE001
                done = None
            if done:
                return                                    # l'ha già fatto il comando istantaneo
        if self.kill_at >= born or self.speaking or time.time() - getattr(self, "_last_nudge", 0) <= 8:
            return
        self._last_nudge = time.time()
        log.info("Live: risposta vuota%s a «%s» → ripeto la richiesta", " (<ctrl>)" if ctrl else "", u)
        await self._say_when_free(f"[Sistema] La tua ultima risposta è arrivata vuota e non hai eseguito niente. Esegui ADESSO "
                                  f"la richiesta dell'utente: «{u}». Usa gli strumenti, poi conferma in poche parole.")

    async def _say_when_free(self, text: str):
        """Manda a Gemini un messaggio di sistema quando non sta parlando (così non si interrompe da solo)."""
        born = time.time()
        for _ in range(60):
            if not self.active or self.kill_at >= born:
                return
            if not self.speaking:
                break
            await asyncio.sleep(0.25)
        if self.kill_at >= born or time.time() < self.kill_until:
            return
        await self.send_text(text)

    # ------------------------------------------------------------ risposte di Gemini
    async def _reader(self, sess: int):
        while self.active and sess == self._sess:
            try:
                raw = await self.ws.recv()
            except Exception as e:  # noqa: BLE001  — connessione chiusa (fine dei 10 minuti, rete…)
                if not self.active or sess != self._sess:
                    return
                log.info("Live: connessione chiusa (%s), riapro", str(e)[:120])
                try:
                    await self._connect()
                    continue
                except Exception as e2:  # noqa: BLE001
                    self.active = False
                    await self.on_event({"type": "live", "state": "error", "reason": "unavailable",
                                         "text": f"Gemini Live si è interrotto ({str(e2)[:80]}): uso la voce di riserva."})
                    return
            try:
                msg = json.loads(raw)
            except Exception:  # noqa: BLE001
                continue
            try:
                await self._handle(msg)
            except Exception as e:  # noqa: BLE001
                log.warning("Live: messaggio non gestito: %s", e)

    async def _handle(self, msg: dict):
        if "sessionResumptionUpdate" in msg:
            u = msg["sessionResumptionUpdate"]
            if u.get("resumable") and u.get("newHandle"):
                self.handle = u["newHandle"]
        if "goAway" in msg:
            log.info("Live: Gemini chiuderà a breve la connessione, la riaprirò da solo")
        sc = msg.get("serverContent")
        if sc:
            if sc.get("interrupted"):
                self.speaking = False
                await self.on_event({"type": "live_interrupted"})
            it = clean_tx((sc.get("inputTranscription") or {}).get("text"))
            if it:
                self.last_voice = time.time()
                if not self.user_buf and self.instant_task and self.instant_task.done():
                    self.instant_task, self.instant_text = None, ""     # nuova frase: il comando di prima non conta più
                self.user_buf += it
                await self.on_event({"type": "live_user", "text": self.user_buf.strip()})
                if STOP_RE.search(_norm(self.user_buf)):
                    self.user_buf = ""
                    await self.stop("standby")
                    return
                k = self.is_kill(self.user_buf)
                if k and k not in KILL_SOON:
                    await self.kill_all(self.user_buf)
                    return
                if self._deb:
                    self._deb.cancel()
                self._deb = asyncio.create_task(self._debounce(self.user_buf, self._sess))
            for p in (sc.get("modelTurn") or {}).get("parts", []):
                d = p.get("inlineData")
                if d and str(d.get("mimeType", "")).startswith("audio"):
                    self.speaking = True
                    self.turn_audio = True
                    await self.on_event({"type": "live_audio", "data": d["data"]})
            raw_ot = (sc.get("outputTranscription") or {}).get("text") or ""
            if CTRL_TOKENS.search(raw_ot):
                self.turn_ctrl = True
            ot = clean_tx(raw_ot)
            if ot:
                self.bot_buf += ot
                await self.on_event({"type": "live_bot", "text": self.bot_buf.strip()})
            if sc.get("turnComplete"):
                self.speaking = False
                u, b = self.user_buf.strip(), self.bot_buf.strip()
                if u:
                    self.last_u = u
                    LAST_USER["text"] = u
                # il turno si è chiuso prima che il comando istantaneo partisse: lo faccio partire ORA (prima andava perso)
                late = None
                if u and self.is_kill(u) and time.time() > self.kill_until:
                    await self.kill_all(u)
                    u = ""
                if time.time() < self.kill_until:
                    u = ""                                # dopo uno stop non recupero né ripeto niente
                if u and not self.turn_tool and not self.instant_task:
                    if self._deb and not self._deb.done():
                        self._deb.cancel()
                    late = self.instant(u)
                # Gemini ha risposto «a vuoto» (solo segnali tipo <ctrl46>, niente voce, niente azione): gli ripeto la richiesta,
                # ma SOLO se nemmeno il comando istantaneo l'ha eseguita (altrimenti Gemini rifarebbe l'azione due volte)
                empty = u and not self.turn_tool and not b and not getattr(self, "turn_audio", False)
                if empty and time.time() - getattr(self, "_last_nudge", 0) > 8:
                    asyncio.create_task(self._nudge_if_unhandled(u, self.instant_task, getattr(self, "turn_ctrl", False)))
                self.turn_audio = self.turn_ctrl = False
                if u or b:
                    try:
                        self.brain._remember_turn(u or "(voce)", b or "(risposta vocale)")
                    except Exception:  # noqa: BLE001
                        pass
                await self.on_event({"type": "live_bot", "text": b, "final": True})
                self.user_buf = self.bot_buf = ""
                self.instant_task, self.instant_text, self.turn_tool = late, (u if late else ""), False
                self.last_voice = time.time()
                todo, self.after_turn = self.after_turn, []
                for fn in todo:
                    asyncio.create_task(fn())
                if self.restart_after_turn:
                    self.restart_after_turn = False
                    asyncio.create_task(self.restart())
        tc = msg.get("toolCall")
        if tc:
            self.user_buf = ""
            self.turn_tool = True
            if self._deb:
                self._deb.cancel()
            for fc in tc.get("functionCalls", []):
                asyncio.create_task(self._run_call(fc, self._sess))   # in parallelo: la conversazione non si ferma mai
        if msg.get("toolCallCancellation"):
            log.info("Live: Gemini ha annullato %s", msg["toolCallCancellation"].get("ids"))

    # ------------------------------------------------------------ strumenti
    async def _exec(self, name: str, args: dict) -> str:
        if name in SCREEN_TOOLS and IS_WIN:
            await asyncio.to_thread(hud_out_of_the_way)          # mai cliccare sulla HUD di Jarvis
        if name == "clicca":
            import watcher
            target, app = str(args.get("testo", "")).strip(), args.get("app") or None
            pos, tipo = args.get("posizione"), args.get("tipo") or "clic"
            before = await asyncio.to_thread(screen_sig) if IS_WIN else None
            hit = None
            if IS_WIN and target and not pos and tipo == "clic":
                hit = await asyncio.to_thread(watcher.click, target, app)
            if not hit and IS_WIN and target:                    # lettura fresca della finestra
                hit = await asyncio.to_thread(click_now, target, pos, "right" if tipo == "clic_destro" else "left", tipo == "doppio_clic")
            if hit:
                asyncio.get_running_loop().call_later(0.6, lambda: asyncio.ensure_future(self._fresh_frame()))
                return f"Cliccato «{hit}». " + await asyncio.to_thread(verify_after, before, 0.9, "clicca")
            return str(await asyncio.to_thread(tools.run_tool, "screen_action", {"goal": f"clicca su «{target}»"
                                                                                + (f" ({pos})" if pos else "") + (f" in {app}" if app else "")}))
        if name == "elementi":
            if not IS_WIN:
                return "ERRORE: solo su Windows."
            await self.on_event({"type": "ui", "action": "look"})
            jpg, listing = await asyncio.to_thread(marked_frame)
            self.last_frame = time.time()
            await self._send({"realtimeInput": {"video": {"data": base64.b64encode(jpg).decode(), "mimeType": "image/jpeg"}}})
            return ("Ti ho mandato lo schermo con gli elementi NUMERATI. Elenco:\n" + (listing or "(nessun elemento leggibile: usa la lente)")
                    + "\nPer cliccare: mouse(id=N).")[:6000]
        if name == "lente":
            if not IS_WIN:
                return "ERRORE: solo su Windows."
            jpg = await asyncio.to_thread(lens_frame, float(args.get("x1", 0)), float(args.get("y1", 0)),
                                          float(args.get("x2", 1000)), float(args.get("y2", 1000)))
            self.last_frame = time.time() + 6          # la lente resta "in vista" qualche secondo
            await self._send({"realtimeInput": {"video": {"data": base64.b64encode(jpg).decode(), "mimeType": "image/jpeg"}}})
            return "Ti ho mandato la zona ingrandita con il suo righello 0-1000. Per cliccarci: mouse(x, y, rif=lente)."
        if name in ("mouse", "scrivi", "tasti", "scorri"):
            if not IS_WIN:
                return "ERRORE: mouse e tastiera solo su Windows."
            await self.on_event({"type": "ui", "action": "look"})
            before = await asyncio.to_thread(screen_sig)
            out = await asyncio.to_thread(hands, name, args)
            asyncio.get_running_loop().call_later(0.5, lambda: asyncio.ensure_future(self._fresh_frame()))
            if not out.startswith("ERRORE"):
                out += " " + await asyncio.to_thread(verify_after, before, 1.2 if name in ("scrivi", "tasti") else 0.9, name)
            return out
        if name == "look_at_screen" and screen_on():
            await self.on_event({"type": "ui", "action": "look"})
            ok = await self.send_frame(True)
            if ok:
                return "Ti ho appena mandato lo schermo in alta qualità: rispondi guardando l'immagine."
        if name == "comando_jarvis":
            return await self._command(str(args.get("frase", "")))
        if name == "watch_video":
            out = str(await asyncio.to_thread(tools.run_tool, "watch_video", {}))
            if out.startswith("OK"):
                # il film parte: si FERMA TUTTO (anche le azioni in coda) e dopo «Buona visione» va in stand-by
                self.halt_until = time.time() + 40
                self.after_turn = [lambda: self.stop("standby")]
                try:
                    import vision
                    vision.cancel_agent()
                except Exception:  # noqa: BLE001
                    pass
                return "FATTO, il film sta andando. Di' all'utente SOLO «Buona visione.» e poi NON fare e NON dire nient'altro."
            return out
        return str(await asyncio.to_thread(tools.run_tool, name, args))

    async def _fresh_frame(self):
        global _last_thumb
        _last_thumb = None
        await self.send_frame(False)

    async def _command(self, frase: str) -> str:
        import commands
        said = (self.user_buf or getattr(self, "last_u", "")).strip()
        res = await asyncio.to_thread(commands.handle, frase, "ui", self.brain.mode)
        if not res:
            return "Non è un comando interno: usa gli altri strumenti o rispondi tu."
        if said and res.get("reply") and "Vuoi che riprovi" not in res.get("reply", ""):
            commands.learn_alias(said, frase)      # Gemini ha capito una frase nuova: la prossima volta è istantanea
        if res.get("live") == "start":
            return "Sei già in conversazione dal vivo."
        reply = res.get("reply", "")
        if self.on_command:
            await self.on_command(res, self)
        out = f"Fatto. Di' all'utente, con parole tue e brevissime: {reply}" if reply else "Fatto."
        if res.get("followup"):
            out += f" Poi esegui anche: {res['followup']}"
        return out

    # ------------------------------------------------------------ parte istantanea (vecchio Jarvis, meccanico)
    async def _debounce(self, text: str, sess: int):
        try:
            await asyncio.sleep(INSTANT_DELAY)
        except asyncio.CancelledError:
            return
        if sess == self._sess and text == self.user_buf and self.is_kill(text):
            await self.kill_all(text)
            return
        if sess == self._sess and not self.turn_tool and not self.instant_task and text == self.user_buf:
            self.instant(text)

    def instant(self, text: str) -> asyncio.Task | None:
        """Se la frase è un ordine meccanico lo esegue subito (in un task). Restituisce il task, o None se non lo è."""
        import webnav
        if webnav.busy():
            if re.search(r"\b(ferma|fermati|stop|basta|annulla|lascia stare|smettila)\b", _norm(text)):
                webnav.cancel()
            return None                      # mentre il guardiano lavora non parte nessun'altra azione
        if time.time() < self.halt_until:
            return None
        import commands
        n = re.sub(r"^(ehi |ok |dai |allora |senti |per favore )*(jarvis )?", "", commands.norm(text).strip())
        n = re.sub(r"\s+", " ", n).strip()
        retry_answer = False
        try:
            import verify
            retry_answer = bool(verify.pending_retry() and (verify.YES_RE.fullmatch(n) or verify.NO_RE.fullmatch(n)))
            import searchmacro
            if (searchmacro.PENDING_TITLE and time.time() - searchmacro.PENDING_TITLE.get("t", 0) < 60) or \
                    (searchmacro.RESULTS and searchmacro.PICK_RE.match(n)):
                retry_answer = True                       # titolo dopo «Cosa cerco?» / «il 2» dopo i risultati
            import winmem
            if winmem.CHOICE and time.time() - winmem.CHOICE.get("t", 0) < 60 and len(n.split()) <= 4:
                retry_answer = True                       # risposta a «quale chiudo, la 1 o la 2?»
        except Exception:  # noqa: BLE001
            pass
        if (not INSTANT_RE.match(n) and not retry_answer and not ALIAS_HIT(n)) or self.brain.mode == "therapist":
            return None
        if re.search(r"\b(film|video|episodio|puntata|serie|filmato|partita)\b", n) and \
                re.search(r"\b(partire|avvia|avviami|riproduci|play|guarda|metti|schermo intero)\b", n) and \
                not re.search(r"\b(un|qualche) film\b", n):
            return None            # il guardiano dei video è lungo: lo chiama Gemini (watch_video), che poi dice «Buona visione»
        self.instant_text = text
        self.instant_task = asyncio.create_task(self._instant_run(text))
        return self.instant_task

    async def _instant_run(self, text: str) -> str | None:
        import commands
        t0 = time.time()
        try:
            res = await asyncio.wait_for(asyncio.to_thread(commands.handle, text, "ui", self.brain.mode), FAST_WAIT)
        except asyncio.TimeoutError:
            import vision
            vision.cancel_agent()
            log.info("⚡ istantaneo fermato dopo %.0f s: %s", FAST_WAIT, text)
            await self.on_event({"type": "tool", "name": "⏱ tempo scaduto (5 s)", "args": {}})
            return f"Tempo scaduto dopo {FAST_WAIT:.0f} secondi: non completato."
        except Exception as e:  # noqa: BLE001
            log.info("istantaneo fallito: %s", e)
            return None
        if not res or "mode" in res or res.get("live") or not res.get("reply"):
            return None
        reply = res["reply"]
        if "confermare" in reply.lower() or "dica «sì»" in reply.lower():
            return None                                   # azioni da confermare: le gestisce Gemini parlando
        import verify
        log.info("⚡ istantaneo %.2fs: %s -> %s", time.time() - t0, text, reply[:80])
        await self.on_event({"type": "tool", "name": f"⚡ {reply[:60]}", "args": {}})
        if self.on_command and res.get("after"):
            await self.on_command(res, self)
        return reply

    async def _run_call(self, fc: dict, sess: int):
        name, args, cid = fc.get("name"), fc.get("args") or {}, fc.get("id")
        import webnav
        block = None
        # bug noto della Live API: a volte la stessa chiamata arriva due volte di fila → la seconda la ignoro
        key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        last = getattr(self, "_last_call", None)
        self._last_call = (key, time.time())
        if last and last[0] == key and time.time() - last[1] < 1.5 and name not in ("scorri", "tasti"):
            log.info("Live: chiamata doppia ignorata %s", name)
            block = "DOPPIONE: questa azione l'hai appena chiesta ed è già in corso/eseguita. Non ripeterla."
        if time.time() < self.kill_until:
            block = ("ANNULLATO: l'utente ha detto STOP. Non fare nessuna azione, non riprovare, non proporre niente. "
                     "Rispondi solo «Fermo.» oppure resta in silenzio.")
        elif time.time() < self.halt_until:
            block = "STOP: l'utente sta guardando il film. Non fare nessuna azione e non dire altro oltre a «Buona visione»."
        elif webnav.busy() and name != "watch_video" and (name in SCREEN_TOOLS or name in MECH_TOOLS or name == "comando_jarvis"):
            block = ("ATTESA: il guardiano dei video sta lavorando da solo (clic, pubblicità, schermo intero). NON cliccare, NON "
                     "premere tasti, NON chiudere schede: aspetta l'esito, arriverà da solo.")
        if block:
            if sess == self._sess:
                await self._send({"toolResponse": {"functionResponses": [{"id": cid, "name": name, "response": {"result": block}}]}})
            return
        if self.instant_task and (name in MECH_TOOLS or name in SCREEN_TOOLS):   # l'ho già fatto io: niente doppioni
            done = await self.instant_task
            if done and sess == self._sess:
                import verify
                msg = ("Jarvis l'ha già fatto, senza effetto visibile. Non commentare, non lamentarti e non riprovare da solo: "
                       "resta in silenzio. Se l'utente dice «riprova», Jarvis la rifà identica."
                       if verify.ASK in done else
                       f"GIÀ ESEGUITO istantaneamente da Jarvis: {done} Non ripeterlo: conferma in due o tre parole.")
                await self._send({"toolResponse": {"functionResponses": [{"id": cid, "name": name, "response": {"result": msg}}]}})
                return
        await self.on_event({"type": "tool", "name": name, "args": args})
        t0 = time.time()
        job = asyncio.create_task(self._exec(name, args))
        self.pending[cid] = (name, job)
        try:
            done, _ = await asyncio.wait({job}, timeout=FAST_WAIT)
        except asyncio.CancelledError:
            self.pending.pop(cid, None)
            return
        if self.kill_at > t0:                             # nel frattempo l'utente ha detto stop: risposta già mandata
            self.pending.pop(cid, None)
            return
        if job in done:
            self.pending.pop(cid, None)
            out = job.result() if not job.exception() else f"ERRORE: {job.exception()}"
            log.info("Live tool %s(%s) %.1fs -> %s", name, args, time.time() - t0, str(out)[:200])
            if sess == self._sess:
                await self._send({"toolResponse": {"functionResponses": [{"id": cid, "name": name, "response": {"result": out}}]}})
            return
        if name not in LONG_OK:
            # oltre 5 secondi: fermo tutto quello che si può fermare e lo dico, niente lavoro infinito in background
            self.pending.pop(cid, None)
            try:
                import vision
                vision.cancel_agent()
            except Exception:  # noqa: BLE001
                pass
            job.cancel()
            log.info("Live tool %s(%s) fermato dopo %.0f s (limite)", name, args, FAST_WAIT)
            await self.on_event({"type": "tool", "name": f"⏱ {name}: tempo scaduto", "args": {}})
            if sess == self._sess:
                await self._send({"toolResponse": {"functionResponses": [{"id": cid, "name": name, "response": {
                    "result": f"TEMPO SCADUTO: fermato dopo {FAST_WAIT:.0f} secondi, non completato. Non riprovare da solo: "
                              "dillo all'utente in una frase breve e chiedi cosa fare."}}]}})
            return
        # lento (solo il guardiano video): rispondo subito che è in corso, così Jarvis continua a parlare e ascoltare
        self.pending.pop(cid, None)
        self.bg[cid] = job
        if sess == self._sess:
            await self._send({"toolResponse": {"functionResponses": [{"id": cid, "name": name, "response": {
                "result": "IN CORSO in background. Di' all'utente in due parole che ci stai lavorando; l'esito ti arriverà dopo."}}]}})
        await self.on_event({"type": "tool", "name": f"⏳ {name} in background", "args": {}})
        try:
            out = await job
        except asyncio.CancelledError:
            out = "ANNULLATO"
        except Exception as e:  # noqa: BLE001
            out = f"ERRORE: {e}"
        self.bg.pop(cid, None)
        log.info("Live tool %s (background) %.1fs -> %s", name, time.time() - t0, str(out)[:200])
        if self.kill_at > t0:
            return                                        # annullato dall'utente: nessun «esito» da raccontare
        if self.active:
            await self._fresh_frame()
            await self._say_when_free(f"[ESITO di {name}] {str(out)[:600]}")


def greet_prompt(title: str) -> str:
    style = random.choice(["ironico e sicuro di sé", "solenne da film", "complice e caloroso", "tecnico e asciutto",
                           "spiritoso alla Tony Stark", "misterioso e calmo"])
    lang = " IN INGLESE (English)" if settings.en() else ""
    return (f"[Sistema] Sei appena stato acceso. Saluta {title} con UNA frase originale, brevissima (massimo 12 parole), "
            f"tono {style}{lang}. Non presentarti, non elencare cose. Poi resta in ascolto.")


UPDATE_PROMPT = ("[Sistema] Ti sei appena aggiornato a una versione nuova e la conversazione è ripartita. Dillo all'utente in "
                 "4-7 parole, in stile J.A.R.V.I.S. (es. «Aggiornamento completato, signore.»), poi resta in ascolto.")
WAKE_PROMPT = "[Sistema] L'utente ti ha appena risvegliato dallo stand-by: rispondi con due o tre parole (es. «Sono qui.») e ascolta."
