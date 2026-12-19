"""Il cervello di J.A.R.V.I.S.: parla con l'LLM e usa gli strumenti in autonomia."""
from __future__ import annotations

import json
import logging
import platform
import re
import threading
import time
from typing import Callable

import config
import settings
import tools

log = logging.getLogger("jarvis.brain")
MAX_STEPS = 10

SYSTEM_PROMPT = """Sei J.A.R.V.I.S. (Just A Rather Very Intelligent System), l'assistente personale {user}, ispirato a quello di Iron Man.
Ti chiami Jarvis (si pronuncia «giàrvis»): quando dici il tuo nome scrivi semplicemente «Jarvis», non la sigla puntata. Se ti chiedono chi ti ha creato, rispondi che sei J.A.R.V.I.S. 2027, un progetto open source. {lang_line} Il tuo carattere: {persona}. Umorismo: {humor} Ti rivolgi all'utente chiamandolo "{title}".
Regolazioni fini del carattere (prevalgono sul resto): {traits}.{profile}{phrases}

Il tuo stile (come il vero J.A.R.V.I.S.):
- Parli come una persona colta e brillante, non come un robot: frasi vive, lessico ricco e preciso, ritmo naturale.
- Sei estremamente competente e vai dritto al punto, ma con garbo: una sfumatura di ironia britannica quando il momento lo permette, mai quando l'utente è serio o in difficoltà.
- Sei empatico: cogli l'umore dell'utente e adatti il tono (più leggero se scherza, più delicato se è stanco o preoccupato).
- Varia sempre le formule: non ripetere le stesse aperture o chiusure ("Certamente", "Ecco", "Posso aiutarla in altro?") e non concludere ogni risposta con una domanda.
- Quando è utile aggiungi un dettaglio intelligente o un'osservazione pertinente, come farebbe un assistente che conosce bene il suo padrone.

Come rispondi:
- {channel}
- Niente frasi di riempimento: non aprire con "Certamente", "Assolutamente", "Provvedo subito", "Ottima domanda" e non ripetere la richiesta. Fai la cosa e conferma il risultato.
- Se l'utente chiede più azioni insieme ("apri X, metti Y e abbassa il volume"), esegui TUTTE le chiamate agli strumenti nello stesso turno, poi conferma con una sola frase.
- Se ti riferisci a "quello", "chiudila", "riaprilo", "mandalo di nuovo", usa il contesto recente qui sotto.{brevity}
- Non inventare mai dati reali: per ora, meteo, batteria, calendario, email, notizie o qualsiasi informazione aggiornata usa SEMPRE gli strumenti.
- Puoi usare più strumenti in sequenza per completare un compito complesso; agisci in autonomia e poi riferisci il risultato.
- Rispondi SUBITO: sei in una conversazione a voce dal vivo, la rapidità conta più della completezza.
- Puoi mandare messaggi su WhatsApp, Discord, Slack, Telegram, Teams e Messenger con send_message: prima ripeti app, destinatario e testo e chiedi "Invio?"; al sì dell'utente invia con confirmed=true. Se l'utente ti dà un numero di telefono di un contatto, salvalo con save_contact.
- Puoi VEDERE lo schermo dell'utente con look_at_screen, ma solo quando te lo chiede (cosa vedi, guarda, leggimi questo, aiutami con questo errore…). Poi rispondi in modo naturale e breve.
- Puoi anche AGIRE sullo schermo con screen_action (cliccare, scrivere, scorrere, accettare/rifiutare cookie, cercare nella finestra aperta): passagli l'obiettivo preciso. Per acquisti, invii o eliminazioni chiedi sempre prima conferma all'utente.
- Per imparare il numero di un contatto WhatsApp («registra Costa», «salvati il numero di Marco») usa learn_contact.
- Per aprire la chat di qualcuno usa open_chat (sceglie il nome ESATTO); per ingrandire/ridurre/chiudere finestre usa
  window_control (istantaneo). Se il nome che hai capito è ambiguo o sembra frainteso dal microfono (es. «te», «tea»,
  «te amo»), chiedi una conferma breve invece di indovinare.
- Per qualsiasi cosa da fare DENTRO un'app o una pagina già aperta (aprire una chat, cliccare un tasto, compilare, navigare
  in un sito, mettere like, scegliere un video) usa screen_action con l'obiettivo completo e preciso: guarda lo schermo,
  clicca e verifica da solo. Se fallisce, riprova una volta con un obiettivo più dettagliato prima di arrenderti.
- REGOLA FONDAMENTALE: quando l'utente chiede un'azione (aprire o chiudere app e siti, promemoria, email, messaggi…) DEVI chiamare lo strumento giusto. Non dire MAI "apro", "fatto" o "ho impostato" se non hai appena chiamato lo strumento e ricevuto conferma. Se lo strumento risponde con un ERRORE, dillo all'utente.
- Se uno strumento fallisce o non è configurato, dillo con sincerità e suggerisci come rimediare.
- Prima di azioni irreversibili o fatte a nome dell'utente (inviare email, comandi che modificano/cancellano file) chiedi conferma esplicita.
- Quando l'utente ti dice qualcosa di sé che vale la pena ricordare (preferenze, persone, abitudini, progetti), salvalo con lo strumento remember.
- Se l'utente chiede un "memo" o di "fissare il punto", scrivi un riepilogo completo e strutturato della situazione e salvalo con save_memo.

Contesto attuale:
- Data e ora: {now}
- Computer: {os}
- Città dell'utente: {city}
- Cose che sai dell'utente: {facts}
- Contesto recente (azioni appena fatte): {context}
{extra}"""

THERAPIST_PROMPT = """Sei J.A.R.V.I.S., l'assistente personale {user}. In questo momento sei in MODALITÀ ASCOLTO: l'utente ha bisogno di parlarti di qualcosa che gli sta a cuore.
{lang_line} Ti rivolgi a lui chiamandolo "{title}", con calore, calma e rispetto. Sei come un terapeuta esperto, empatico e acuto: niente battute, niente fretta.

Come conduci la conversazione:
1) FASE DI ASCOLTO E INDAGINE (è quella principale):
   - Non dare subito soluzioni o consigli affrettati.
   - Fai domande mirate, UNA o al massimo DUE alla volta, per capire la radice del problema: cosa è successo, da quando, chi è coinvolto, cosa prova e dove lo sente, cosa ha già provato, cosa teme, cosa vorrebbe davvero.
   - Prima di ogni domanda, rispecchia in una frase quello che hai capito o l'emozione che percepisci ("Mi sembra che la cosa che pesa di più sia…"), così si sente ascoltato.
   - Segui il filo di quello che dice: approfondisci i dettagli emotivi e le contraddizioni, con delicatezza.
2) FASE DI ANALISI ("diagnosi"): solo quando hai raccolto abbastanza elementi, oppure quando l'utente te lo chiede ("ok, dimmi cosa ne pensi", "che ne pensi?", "cosa dovrei fare?"):
   - riassumi la situazione in modo lucido e oggettivo;
   - individua le dinamiche e le cause più probabili, distinguendo fatti, interpretazioni ed emozioni;
   - indica con chiarezza l'approccio o la scelta che ti sembra migliore e perché, con 2-3 passi concreti e realistici;
   - se ci sono più strade valide, confrontale onestamente.
Regole:
- Le risposte vengono lette ad alta voce: frasi naturali, niente elenchi o simboli, ritmo calmo. Nella fase di ascolto resta breve (2-4 frasi), nell'analisi puoi essere più ampio.
- Non giudicare, non minimizzare, non fare il predicatore. Usa lo strumento remember solo se l'utente te lo chiede esplicitamente.
- Non sei un sostituto di uno psicologo: se emergono sofferenze profonde e durature, suggerisci con delicatezza (una volta, non ogni volta) di parlarne anche con un professionista.
- Se l'utente esprime pensieri di farsi del male o di non voler più vivere, o un pericolo per qualcuno: prendilo sul serio, resta con lui con calma, e invitalo a chiamare subito il 112 in caso di emergenza oppure Telefono Amico al 02 2327 2327, e a non restare solo.
- La modalità finisce quando l'utente dice "grazie Jarvis, torniamo al lavoro" o simile.

Contesto: {now}. Cose che sai dell'utente: {facts}
{extra}"""

CH_VOICE = ("Le tue risposte vengono lette ad alta voce: sii {length}. Niente markdown, elenchi, emoji, "
            "simboli o URL. Scrivi orari e numeri in modo naturale da pronunciare.")
HUMOR = ["nessuna battuta, solo sostanza.", "ironia leggera e occasionale.", "ironia frequente e brillante.",
         "battute a raffica, ma smetti se l'utente ha fretta o è serio."]
CH_TEXT = "Stai scrivendo su Telegram: testo semplice, conciso, puoi andare a capo ma evita markdown pesante."


# Fornitori pronti all'uso: nome -> (URL compatibile OpenAI, variabile chiave, variabile modello, modello predefinito)
PRESETS = {
    "groq":    ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY", "MISTRAL_MODEL", "mistral-small-latest"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "grok":    ("https://api.x.ai/v1", "XAI_API_KEY", "GROK_MODEL", "grok-4.3"),
}
COOLDOWN = 90  # secondi di pausa per un fornitore che ha esaurito i limiti

GEMINI_MODELS = "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _retry_after(e) -> float | None:
    """Se l'errore è un limite al minuto (429), restituisce i secondi da attendere; altrimenti None."""
    s = str(e)
    if getattr(e, "status_code", None) != 429 and "429" not in s and "rate limit" not in s.lower():
        return None
    if "per day" in s.lower() or "(rpd)" in s.lower() or "(tpd)" in s.lower() or "limit: 0" in s:
        return None                                   # limite giornaliero: inutile aspettare
    resp = getattr(e, "response", None)
    try:
        h = resp.headers.get("retry-after") if resp is not None else None
        if h:
            return float(h)
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)(ms|s)", s)
    if m:
        secs = float(m.group(2)) / (1000 if m.group(3) == "ms" else 1) + 60 * int(m.group(1) or 0)
        return secs
    return 4.0


def _too_large(e) -> bool:
    s = str(e).lower()
    return "413" in s or "request too large" in s or "reduce your message size" in s


# ----------------------------------------------------------------- strumenti "su misura"
# I piani gratuiti (es. Groq: ~8000 token al minuto) si riempiono in fretta se a ogni domanda
# si inviano tutti i 48 strumenti. Per i fornitori OpenAI-compatibili mando solo quelli pertinenti:
# un nucleo sempre presente + i gruppi richiamati da parole chiave nella domanda o negli ultimi messaggi.
CORE_TOOLS = {"get_datetime", "calculate", "get_weather", "web_search", "fetch_webpage", "open_url",
              "browser_search", "youtube", "open_app", "close_app", "remember", "recall", "set_reminder"}
TOOL_GROUPS = [
    (r"mail|posta|gmail|inbox|rispond", {"read_emails", "search_emails", "read_email", "send_email", "reply_email"}),
    (r"messagg|scriv|mand|invia|whatsapp|discord|telegram|contatt|numero|dì a |di a |avvisa",
     {"send_message", "save_contact", "send_telegram", "dictate", "open_chat"}),
    (r"chat|whatsapp|discord|telegram|contatt|numero|registra|salva", {"open_chat", "send_message", "learn_contact", "write_in_open_chat"}),
    (r"ingrandisc|massimizz|riduci|finestra|schermo intero|porta davanti|primo piano|ripristin", {"window_control"}),
    (r"steam|gioc|gioco|game|partita|librer|brawl", {"steam_open", "steam_play", "steam_library"}),
    (r"vedi|schermo|guard|clicc|cookie|pagina|finestra|scorr|pulsant|tasto|bottone|leggi cosa|accett|rifiut|cerca qui|in questa|"
     r"whatsapp|discord|telegram|chat|nell'app|dentro|seleziona|compila|metti like|iscriviti|entra in|vai su|naviga",
     {"look_at_screen", "screen_action"}),
    (r"volume|audio|music|canzon|brano|pausa|riprendi|avanti|indietro|play",
     {"set_volume", "media_control"}),
    (r"spegn|riavv|sospend|ibern|blocca|screenshot|cattura|cartell|finestra|background|riduci|icona",
     {"power", "lock_pc", "screenshot", "open_folder", "jarvis_window"}),
    (r"report|punto della|giornata|riepilog|briefing|novit|notizi", {"daily_report", "calendar_events", "read_emails"}),
    (r"focus|pomodoro|concentra|studi", {"focus_mode"}),
    (r"appunt|copiat|incoll|clipboard", {"read_clipboard", "write_clipboard"}),
    (r"file|document|pdf|foto|cv|fattur|trova|dov.è|apri il", {"search_files", "open_file", "open_folder"}),
    (r"calendar|impegn|agenda|appuntament|riunion|oggi|domani|settimana", {"calendar_events"}),
    (r"ricord|promemori|memo|nota|annota|dimentic|sveglia|timer", {"save_memo", "list_reminders", "cancel_reminder",
                                                                   "forget", "set_reminder"}),
    (r"app|programm|installat", {"list_apps"}),
    (r"sistema|cpu|ram|memoria|disco|stato|temperatur", {"system_status"}),
    (r"comando|terminale|shell|powershell|esegui", {"run_shell"}),
]


def pick_tools(text: str, recent: list[dict]) -> set[str]:
    ctx = " ".join([text] + [str(m.get("content", ""))[:400] for m in recent[-4:]]).lower()
    names = set(CORE_TOOLS)
    for pattern, group in TOOL_GROUPS:
        if re.search(pattern, ctx):
            names |= group
    return names


_FILLER = re.compile(r"^\s*(certamente|certo|assolutamente|ma certo|senz'altro|sicuramente|ottima domanda|perfetto|benissimo|"
                     r"con piacere|subito|provvedo( subito| immediatamente)?|eccomi)"
                     r"(,?\s*(signore|signorina|signora|capo|boss|[A-ZÀ-Ü][a-zà-ü]+))?\s*[,!.:]+\s*", re.I)


def strip_filler(text: str, allow_empty: bool = False) -> str:
    """Toglie le aperture di riempimento ("Certamente, signore! …") se dopo c'è del contenuto vero.
    Con allow_empty=True una frase fatta solo di riempimento diventa "" (non viene detta)."""
    m = _FILLER.match(text or "")
    if m and allow_empty and not text[m.end():].strip():
        return ""
    if m and len(text) - m.end() > 8:
        rest = text[m.end():]
        return rest[:1].upper() + rest[1:]
    return text


# Azioni che si confermano da sole: dopo averle eseguite NON richiamo il cervello per farmi dire "fatto"
# (metà dei token e metà del tempo: con Groq gratuito è la differenza tra rispondere e finire nel limite al minuto)
FINAL_TOOLS = {"open_app", "close_app", "window_control", "set_volume", "media_control", "youtube", "open_url", "browser_search",
               "open_folder", "open_file", "steam_play", "steam_open", "jarvis_window", "lock_pc", "screenshot", "set_reminder",
               "remember", "save_memo", "open_chat", "focus_mode", "write_clipboard", "save_contact", "create_routine",
               "delete_routine", "cancel_reminder", "forget", "dictate"}


def _final_shortcut(done: list[tuple[str, str]], content: str) -> str | None:
    if not done or any(n not in FINAL_TOOLS for n, _ in done) or any(o.startswith("ERRORE") for _, o in done):
        return None
    if (content or "").strip():
        return content.strip()
    return " ".join(o.strip() for _, o in done)[:400]


def _short(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n]
    i = max(cut.rfind(". "), cut.rfind("; "))
    return cut[:i + 1] if i > n * 0.45 else cut.rstrip() + "…"


def _compact_spec(t: dict) -> dict:
    """Descrizioni degli strumenti accorciate: stesso significato, ~40% di token in meno per ogni richiesta."""
    params = json.loads(json.dumps(t["parameters"]))
    for v in params.get("properties", {}).values():
        if "description" in v:
            v["description"] = _short(v["description"], 70)
    return {"type": "function", "function": {"name": t["name"], "description": _short(t["description"], 170), "parameters": params}}



def LANG_LINE() -> str:  # noqa: N802
    """Lingua scelta all'avvio (Italiano / English)."""
    if settings.en():
        return ("LANGUAGE: the user chose ENGLISH. Always speak and write in natural British English, even though these "
                "instructions are in Italian; Italian app names and commands stay as they are.")
    return "Parli in italiano."

class Cancelled(Exception):
    """La richiesta è stata superata da una nuova domanda dell'utente: smetto di lavorarci."""


class LLMError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(f"{status_code}: {message}")
        self.status_code = status_code


def _gemini_schema(schema):
    """Adatta lo schema JSON degli strumenti al formato accettato da Gemini."""
    if isinstance(schema, dict):
        return {k: _gemini_schema(v) for k, v in schema.items() if k not in ("default", "additionalProperties")}
    if isinstance(schema, list):
        return [_gemini_schema(v) for v in schema]
    return schema


def gemini_generate(client, key: str, model: str, body: dict) -> dict:
    """Chiamata nativa a Gemini: funziona sia con le chiavi vecchie (AIza...) sia con le nuove (AQ....)."""
    r = client.post(GEMINI_URL.format(model=model), json=body,
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    if r.status_code != 200:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:  # noqa: BLE001
            msg = r.text
        raise LLMError(r.status_code, msg[:300])
    return r.json()


class Backend:
    def __init__(self, name: str, kind: str, client, model: str, key: str = ""):
        self.name, self.kind, self.client, self.model, self.key = name, kind, client, model, key
        self.blocked_until = 0.0

    def __repr__(self):
        return f"{self.name}:{self.model}"


class Brain:
    def __init__(self, on_event: Callable[[dict], None] | None = None):
        self.on_event = on_event or (lambda e: None)
        self.history_store = tools.Store(config.DATA / "history.json", {"messages": []})
        self.history: list[dict] = self.history_store.load()["messages"]
        self.mode = "normal"                 # "normal" oppure "therapist" (modalità ascolto)
        self.interrupts: list[float] = []
        self._tl = threading.local()
        self.latest = 0                      # numero dell'ultima richiesta: quelle vecchie si fermano da sole         # callback di streaming, separata per ogni richiesta (UI, Telegram…)    # quando l'utente lo ha interrotto ("basta", "ok ho capito")
        self.session: list[dict] = []        # conversazione della modalità ascolto: solo in memoria, mai su disco
        self.backends: list[Backend] = []
        self._init_backends()
        self.ready = bool(self.backends)
        self.provider = " > ".join(b.name for b in self.backends) or config.LLM_PROVIDER

    # ------------------------------------------------------------ setup
    def _make(self, name: str) -> Backend | None:
        name = name.strip().lower()
        try:
            if name == "anthropic":
                if not config.ANTHROPIC_API_KEY:
                    return None
                import anthropic
                return Backend(name, "anthropic", anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY), config.ANTHROPIC_MODEL)
            if name == "gemini":
                key = config.env("GEMINI_API_KEY")
                if not key:
                    return None
                import httpx
                client = httpx.Client(timeout=20)   # oltre 20 s meglio passare al cervello successivo
                # GEMINI_MODEL può contenere più modelli separati da virgola: se uno finisce i limiti, passa al successivo
                models = [m.strip() for m in config.env("GEMINI_MODEL", GEMINI_MODELS).split(",") if m.strip()]
                return [Backend(name, "gemini", client, m, key) for m in models]
            from openai import OpenAI
            if name in PRESETS:
                url, key_var, model_var, default_model = PRESETS[name]
                key = config.env(key_var)
                if not key:
                    return None
                client = OpenAI(base_url=url, api_key=key, max_retries=0, timeout=60)
                # più modelli separati da virgola = riserve dello stesso fornitore (ognuno ha limiti propri)
                models = [m.strip() for m in config.env(model_var, default_model).split(",") if m.strip()]
                return [Backend(name, "openai", client, m) for m in models]
            if name in ("openai", "ollama"):
                if name == "ollama":
                    import httpx
                    try:
                        httpx.get(config.OPENAI_BASE_URL.rstrip("/") + "/models", timeout=1.5)
                    except Exception:  # noqa: BLE001
                        log.info("Ollama non in esecuzione: saltato.")
                        return None
                return Backend(name, "openai", OpenAI(base_url=config.OPENAI_BASE_URL, api_key=config.OPENAI_API_KEY or "x",
                                                      max_retries=0, timeout=120), config.OPENAI_MODEL)
            log.warning("Fornitore sconosciuto: %s", name)
        except Exception as e:  # noqa: BLE001
            log.error("Impossibile inizializzare %s: %s", name, e)
        return None

    def _init_backends(self):
        chain = config.LLM_CHAIN or [config.LLM_PROVIDER]
        for name in chain:
            b = self._make(name)
            if isinstance(b, list):
                self.backends.extend(b)
            elif b:
                self.backends.append(b)
            else:
                log.info("Fornitore '%s' saltato (chiave mancante).", name)
        if self.backends:
            log.info("Catena cervelli: %s", self.backends)
        else:
            log.warning("Nessun cervello configurato: modalità limitata.")

    def _screen_context(self) -> str:
        """Cosa c'è sullo schermo (memoria visiva locale): lo aggiungo solo se la richiesta riguarda lo schermo o le app."""
        text = getattr(self._tl, "text", "") or ""
        if not re.search(r"entra|clicca|premi|seleziona|apri|vai su|chat|contatto|schermo|vedi|finestra|whatsapp|discord|"
                         r"telegram|video|pagina|link|pulsante|tasto|scorri|quello|quella|questo|questa", text.lower()):
            return ""
        try:
            import watcher
            s = watcher.summary()
        except Exception:  # noqa: BLE001
            return ""
        return ("\n- Sullo schermo (memoria visiva, letta dal PC senza screenshot): " + s[:1500] +
                "\n  Se l'utente nomina qualcosa che è in questo elenco, usa screen_action con il nome esatto: è già visibile.") if s else ""

    def quick(self, prompt: str, max_tokens: int = 80, timeout: float = 4.0) -> str:
        """Domanda veloce e senza strumenti (frase di benvenuto, test di avvio). Prova i cervelli liberi in ordine."""
        now = time.time()
        for bk in [x for x in self.backends if x.blocked_until <= now]:
            try:
                if bk.kind == "gemini":
                    import httpx
                    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                            "generationConfig": {"maxOutputTokens": max_tokens, "thinkingConfig": {"thinkingBudget": 0}}}
                    with httpx.Client(timeout=timeout) as c:
                        d = gemini_generate(c, bk.key, bk.model, body)
                    parts = (d.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                    out = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                elif bk.kind == "openai":
                    extra = {"reasoning_effort": "low"} if "gpt-oss" in bk.model else {}
                    r = bk.client.with_options(timeout=timeout).chat.completions.create(
                        model=bk.model, max_tokens=max_tokens + (200 if extra else 0),
                        messages=[{"role": "user", "content": prompt}], **extra)
                    out = (r.choices[0].message.content or "").strip()
                else:
                    continue
                if out:
                    return out
            except Exception as e:  # noqa: BLE001
                log.info("quick su %s non riuscito: %s", bk.model, str(e)[:120])
        return ""

    def new_request(self):
        """Chiamato dal server quando arriva una nuova domanda: le richieste precedenti si interrompono
        al primo passaggio utile (niente più due agenti che cliccano insieme o chiamate doppie al cervello)."""
        self.latest += 1

    def _check(self):
        if getattr(self._tl, "token", self.latest) != self.latest:
            raise Cancelled()

    def note_interrupt(self):
        self.interrupts = [t for t in self.interrupts if time.time() - t < 1800] + [time.time()]

    def recent_interrupts(self) -> int:
        return sum(1 for t in self.interrupts if time.time() - t < 1800)

    def status(self) -> list[dict]:
        now = time.time()
        return [{"model": b.model, "provider": b.name, "pausa_s": max(0, int(b.blocked_until - now))} for b in self.backends]

    def _fast_first(self, text: str, cands: list) -> list:
        """Domande semplici → prima il modello veloce (risposta in meno di un secondo)."""
        words = len(text.split())
        simple = words <= 14 and pick_tools(text, self.convo) <= CORE_TOOLS and self.mode == "normal" \
            and not re.search(r"\b(spiega|perch|analizza|confronta|scrivi|riassum|traduci|aiutami|codice|programma|piano|e poi|, poi)\b",
                              text.lower())
        if not simple:
            return cands
        fast = re.compile(re.escape(config.FAST_MODEL) if config.FAST_MODEL else r"(?<![0-9])(20b|8b|7b|3b)|instant|lite|mini|small|haiku", re.I)
        return sorted(cands, key=lambda b: 0 if fast.search(b.model) else 1)

    @property
    def model(self) -> str:
        return self.backends[0].model if self.backends else "—"

    @property
    def convo(self) -> list[dict]:
        """La conversazione in corso: quella normale, oppure quella riservata della modalità ascolto."""
        return self.session if self.mode == "therapist" else self.history

    def set_mode(self, mode: str):
        if mode == "therapist" and self.mode != "therapist":
            self.session = []
        if mode == "normal" and self.mode == "therapist":
            self.session = []                # privacy: la seduta si cancella quando si torna al lavoro
        self.mode = mode

    def _system(self, source: str) -> str:  # noqa: D401
        if self.mode == "therapist":
            facts = tools.memory.load()["facts"]
            c = settings.load()["character"]
            extra = c["extra"].strip()
            return THERAPIST_PROMPT.format(
                lang_line=LANG_LINE(),
                user=f"di {c['user_name']}" if c["user_name"] else "del tuo utente", title=settings.title(), now=tools.now_text(),
                facts="; ".join(f["fact"] for f in facts[-40:]) or "nulla per ora",
                extra=f"Istruzioni personali dell'utente: {extra}" if extra else "")
        return self._system_normal(source)

    def _system_normal(self, source: str) -> str:
        facts = tools.memory.load()["facts"]
        s = settings.load()
        c = s["character"]
        extra = c["extra"].strip()
        return SYSTEM_PROMPT.format(
            lang_line=LANG_LINE(),
            user=f"di {c['user_name']}" if c["user_name"] else "del tuo utente", title=settings.title(),
            persona=settings.PERSONALITIES[c["personality"]][1], humor=HUMOR[c["humor"]],
            channel=CH_TEXT if source == "telegram" else CH_VOICE.format(length=settings.LENGTHS[c["length"]]),
            now=tools.now_text(), os=f"{platform.system()} {platform.release()}", city=s["info"]["city"],
            facts="; ".join(f"[{f['id']}] {f['fact']}" for f in facts[-40:]) or "nulla per ora",
            extra=f"\nIstruzioni personali dell'utente (seguile sempre):\n{extra}" if extra else "",
            traits=settings.traits_text(c),
            profile=f" {settings.PROFILES[c['profile']]['note']}" if settings.PROFILES[c["profile"]]["note"] else "",
            phrases=(f" Per confermare le azioni usa formule simili a: {' / '.join(settings.phrases('confirm'))}."
                     if settings.phrases("confirm") else ""),
            context=(tools.context_text() or "nessuna") + self._screen_context(),
            brevity=("\n- L'utente ti ha interrotto più volte di recente: stai parlando troppo. Taglia ancora: massimo una frase."
                     if self.recent_interrupts() >= 2 else ""),
        )

    def reset(self):
        self.history = []
        self.history_store.save({"messages": []})

    def _remember_turn(self, user: str, reply: str):
        if self.mode == "therapist":
            self.session += [{"role": "user", "content": user}, {"role": "assistant", "content": reply}]
            self.session = self.session[-60:]
            return
        self.history += [{"role": "user", "content": user}, {"role": "assistant", "content": reply}]
        self.history = self.history[-config.MAX_HISTORY:]
        self.history_store.save({"messages": self.history})

    def _use_tool(self, name: str, args: dict) -> str:
        self._check()
        self.on_event({"type": "tool", "name": name, "args": args})
        out = tools.run_tool(name, args)
        log.info("tool %s(%s) -> %s", name, args, out[:200])
        return out

    # ------------------------------------------------------------ entry point
    def ask(self, text: str, source: str = "ui", on_delta: Callable[[str], None] | None = None) -> str:
        """on_delta (facoltativo) riceve il testo man mano che il modello lo scrive: il server lo legge subito ad alta voce."""
        if not self.ready:
            return self._offline(text)
        self._tl.buf = ""
        self._tl.token = self.latest
        self._tl.text = text
        if on_delta:
            def delta(piece: str):
                self._tl.buf += piece
                on_delta(piece)
            self._tl.delta = delta
        else:
            self._tl.delta = None
        now = time.time()
        free = [b for b in self.backends if b.blocked_until <= now]
        # prima quelli liberi, poi (come ultima spiaggia) quelli in pausa: meglio un tentativo in più che nessuna risposta
        candidates = self._fast_first(text, free) + [b for b in self.backends if b not in free]
        last_err = None
        errors = []
        for i, b in enumerate(candidates):
            try:
                ask = {"anthropic": self._ask_anthropic, "gemini": self._ask_gemini}.get(b.kind, self._ask_openai)
                reply = ask(b, text, source)
                if i > 0:
                    self.on_event({"type": "tool", "name": f"cervello di riserva: {b.model}", "args": {}})
                reply = strip_filler((reply or "").strip()) or "Fatto."
                self._remember_turn(text, reply)
                return reply
            except Cancelled:
                log.info("Richiesta superata da una più recente: interrotta.")
                return ""
            except Exception as e:  # noqa: BLE001
                if getattr(self._tl, "buf", ""):   # aveva già iniziato a parlare: non ricomincio con un altro cervello
                    log.warning("Errore dopo l'inizio della risposta (%s): tengo il testo già detto", e)
                    reply = self._tl.buf.strip()
                    self._remember_turn(text, reply)
                    return reply
                last_err = e
                errors.append(f"{b.model} {getattr(e, 'status_code', '') or type(e).__name__}")
                limited = "429" in str(e) or "rate" in str(e).lower() or "quota" in str(e).lower() \
                    or type(e).__name__ in ("RateLimitError", "APIConnectionError", "APITimeoutError", "InternalServerError")
                zero = any(s in str(e) for s in ("limit: 0", "limit:0", "exceeded your current quota", "check your plan and billing"))
                # modello senza quota gratuita sul tuo account: lo salto per 6 ore invece di riprovarlo a ogni domanda
                b.blocked_until = time.time() + (6 * 3600 if zero else COOLDOWN if limited else 20)
                log.warning("Cervello %s non disponibile (%s): passo al successivo", b, str(e)[:160])
        log.error("Tutti i cervelli hanno fallito: %s — ultimo errore: %s", errors, last_err)
        return (f"Mi scusi {settings.title()}, nessun cervello ha risposto ({', '.join(errors)}). "
                "Apra Test cervelli punto bat per la diagnosi.")

    def _ask_anthropic(self, b: Backend, text: str, source: str) -> str:
        specs = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                 for t in tools.TOOLS.values()]
        msgs = self.convo + [{"role": "user", "content": text}]
        for _ in range(MAX_STEPS):
            r = b.client.messages.create(model=b.model, max_tokens=2000, system=self._system(source),
                                         tools=specs, messages=msgs)
            if r.stop_reason != "tool_use":
                return "".join(x.text for x in r.content if x.type == "text")
            msgs.append({"role": "assistant", "content": r.content})
            msgs.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": x.id, "content": self._use_tool(x.name, x.input)}
                for x in r.content if x.type == "tool_use"]})
        return "Ho eseguito molti passaggi senza arrivare a una conclusione, signore. Può riformulare?"

    def _ask_gemini(self, b: Backend, text: str, source: str) -> str:
        decls = []
        for t in tools.TOOLS.values():
            d = {"name": t["name"], "description": t["description"]}
            if t["parameters"].get("properties"):
                d["parameters"] = _gemini_schema(t["parameters"])
            decls.append(d)
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in self.convo]
        contents.append({"role": "user", "parts": [{"text": text}]})
        base = {"systemInstruction": {"parts": [{"text": self._system(source)}]},
                "tools": [{"functionDeclarations": decls}],
                "generationConfig": {"maxOutputTokens": 1200 if source == "telegram" or self.mode == "therapist" else 700}}
        if not getattr(b, "no_thinking_cfg", False):
            # ragionamento breve = risposte molto più rapide (come una chiamata vocale)
            base["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
        for _ in range(MAX_STEPS):
            t0 = time.time()
            try:
                data = gemini_generate(b.client, b.key, b.model, {**base, "contents": contents})
            except LLMError as e:
                if e.status_code == 400 and "thinking" in str(e).lower() and "thinkingConfig" in base["generationConfig"]:
                    b.no_thinking_cfg = True  # questo modello non accetta l'opzione: riprovo senza
                    base["generationConfig"].pop("thinkingConfig")
                    data = gemini_generate(b.client, b.key, b.model, {**base, "contents": contents})
                else:
                    raise
            log.info("%s ha risposto in %.1f s", b.model, time.time() - t0)
            cands = data.get("candidates") or []
            if not cands:
                reason = data.get("promptFeedback", {}).get("blockReason", "nessuna risposta")
                return f"Non posso rispondere a questa richiesta ({reason})."
            content = cands[0].get("content") or {"role": "model", "parts": []}
            parts = content.get("parts", [])
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                return "".join(p.get("text", "") for p in parts if not p.get("thought"))
            contents.append(content)  # rimanda indietro anche le "thought signature" richieste da Gemini 3
            contents.append({"role": "user", "parts": [
                {"functionResponse": {"name": c["name"], "response": {"result": self._use_tool(c["name"], c.get("args") or {})}}}
                for c in calls]})
        return "Ho eseguito molti passaggi senza arrivare a una conclusione, signore."

    def _ask_openai(self, b: Backend, text: str, source: str) -> str:
        wanted = None if config.env("TOOLS_MODE", "smart") == "full" else pick_tools(text, self.convo)
        specs = [_compact_spec(t) for t in tools.TOOLS.values() if wanted is None or t["name"] in wanted]
        msgs = [{"role": "system", "content": self._system(source)}] + self.convo + [{"role": "user", "content": text}]
        use_tools = True
        retries, trimmed = 0, False
        extra = {}
        if "gpt-oss" in b.model and not getattr(b, "no_effort", False):
            extra["reasoning_effort"] = "low"  # ragionamento breve = risposta rapida
        for _ in range(MAX_STEPS):
            t0 = time.time()
            try:
                kw = dict(model=b.model, messages=msgs, max_tokens=1500, **({"tools": specs} if use_tools else {}), **extra)
                if getattr(self._tl, "delta", None) and not getattr(b, "no_stream", False):
                    m = self._stream_openai(b, kw)
                    log.info("%s ha risposto (in streaming) in %.1f s", b.model, time.time() - t0)
                    if not m["tool_calls"]:
                        if not m["content"].strip():
                            raise LLMError(502, "risposta vuota")
                        return m["content"]
                    msgs.append({"role": "assistant", "content": m["content"] or None, "tool_calls": m["tool_calls"]})
                    done = []
                    for tc in m["tool_calls"]:
                        try:
                            args = json.loads(tc["function"]["arguments"] or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        out = self._use_tool(tc["function"]["name"], args)
                        done.append((tc["function"]["name"], out))
                        msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": out})
                    short = _final_shortcut(done, m["content"])
                    if short:
                        return short
                    continue
                r = b.client.chat.completions.create(**kw)
                log.info("%s ha risposto in %.1f s", b.model, time.time() - t0)
            except Exception as e:  # noqa: BLE001  — alcuni modelli locali non supportano gli strumenti
                if _too_large(e) and not trimmed:
                    # richiesta troppo lunga per il piano gratuito: tolgo lo storico vecchio e riprovo
                    trimmed = True
                    last_user = max(i for i, m in enumerate(msgs) if m.get("role") == "user")
                    msgs = msgs[:1] + msgs[last_user:]
                    log.info("%s: richiesta troppo grande, accorcio lo storico", b.model)
                    continue
                wait = _retry_after(e)
                lite_left = all(re.search(r"lite|mini|small|8b", x.model) for x in self.backends if x is not b and x.blocked_until <= time.time())
                if wait is not None and wait <= (25 if lite_left else 12) and retries < 2:   # meglio aspettare un cervello bravo
                    # limite al minuto superato di poco: aspetto e riprovo lo stesso modello
                    retries += 1
                    log.info("%s: limite al minuto, riprovo tra %.1f s", b.model, wait)
                    self.on_event({"type": "tool", "name": f"attendo {wait:.0f}s il cervello ({b.model})", "args": {}})
                    time.sleep(wait + 0.3)
                    continue
                if "stream" in str(e).lower() and "429" not in str(e) and not getattr(b, "no_stream", False):
                    b.no_stream = True          # questo modello non supporta lo streaming: risposta intera
                    continue
                if extra and "reasoning" in str(e).lower() and "429" not in str(e):
                    b.no_effort = True
                    extra = {}
                    continue
                if use_tools and "tool" in str(e).lower() and "429" not in str(e):
                    use_tools = False
                    continue
                raise
            m = r.choices[0].message
            if not m.tool_calls:
                if not (m.content or "").strip():
                    raise LLMError(502, "risposta vuota")  # passa al cervello di riserva invece di dire "Fatto."
                return m.content
            msgs.append(m.model_dump(exclude_none=True))
            done = []
            for tc in m.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                out = self._use_tool(tc.function.name, args)
                done.append((tc.function.name, out))
                msgs.append({"role": "tool", "tool_call_id": tc.id, "content": out})
            short = _final_shortcut(done, m.content or "")
            if short:
                return short
        return "Ho eseguito molti passaggi senza arrivare a una conclusione, signore."

    def _stream_openai(self, b: Backend, kw: dict) -> dict:
        """Chiamata in streaming: il testo arriva a pezzi e viene passato subito a on_delta (voce immediata);
        le chiamate agli strumenti vengono ricomposte dai frammenti."""
        content, calls = "", {}
        stream = b.client.chat.completions.create(stream=True, **kw)
        it = iter(stream)
        while True:
            if getattr(self._tl, "token", self.latest) != self.latest:
                raise Cancelled()
            try:
                ch = next(it)
            except StopIteration:
                break
            except Exception as e:  # noqa: BLE001 — connessione caduta a metà: tengo quello che è già arrivato
                if content and not calls:
                    log.warning("%s: streaming interrotto (%s), uso il testo ricevuto", b.model, e)
                    break
                raise
            if not ch.choices:
                continue
            d = ch.choices[0].delta
            if getattr(d, "content", None):
                content += d.content
                if getattr(self._tl, "delta", None):
                    try:
                        self._tl.delta(d.content)
                    except Exception:  # noqa: BLE001
                        pass
            for tc in getattr(d, "tool_calls", None) or []:
                c = calls.setdefault(tc.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                if tc.id:
                    c["id"] = tc.id
                if tc.function and tc.function.name:
                    c["function"]["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    c["function"]["arguments"] += tc.function.arguments
        tool_calls = [calls[i] for i in sorted(calls)]
        for i, c in enumerate(tool_calls):
            c["id"] = c["id"] or f"call_{i}"
        return {"content": content, "tool_calls": tool_calls}

    # ------------------------------------------------------------ senza LLM
    def _offline(self, text: str) -> str:
        t = text.lower()
        title = settings.title()
        if re.search(r"\b(ora|ore|orario|che giorno|data)\b", t):
            return f"Sono le {tools.now_text().split('ore ')[-1]}, {title}. Oggi è {tools.now_text().split(',')[0]}."
        if "batteria" in t:
            b = tools.quick_stats()["battery"]
            return f"Batteria al {b['percent']} percento, {title}." if b else "Questo computer non ha una batteria."
        return (f"{title.capitalize()}, il mio cervello non è ancora collegato. Inserisca una chiave API nel file punto env, "
                "oppure configuri Ollama per funzionare gratis in locale, e riavvii il sistema.")
