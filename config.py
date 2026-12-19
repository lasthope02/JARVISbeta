"""Configurazione di J.A.R.V.I.S. — tutti i valori arrivano dal file .env"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

BASE = Path(__file__).resolve().parent

# Su Windows: coordinate dello schermo in pixel reali anche con il ridimensionamento al 125/150% (serve per cliccare nel punto giusto)
if os.name == "nt":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass
if load_dotenv:
    load_dotenv(BASE / ".env", override=True)

DATA = BASE / "data"
AUDIO_DIR = DATA / "audio"
MEMO_DIR = DATA / "memo"
for d in (DATA, AUDIO_DIR, MEMO_DIR):
    d.mkdir(parents=True, exist_ok=True)


def env(key: str, default: str = "") -> str:
    return (os.getenv(key) or default).strip()


def env_bool(key: str, default: bool = False) -> bool:
    return env(key, "1" if default else "0").lower() in ("1", "true", "yes", "si", "sì", "on")


# --- Identità ---
USER_NAME = env("USER_NAME", "")
USER_TITLE = env("USER_TITLE", "signore")
CITY = env("CITY", "Roma")

# --- Cervello (LLM) ---
# anthropic  -> Claude (consigliato)
# openai     -> qualsiasi API compatibile OpenAI: OpenAI, Ollama (gratis, locale), Gemini, Groq...
LLM_PROVIDER = env("LLM_PROVIDER", "anthropic").lower()
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-sonnet-5-5")
OPENAI_BASE_URL = env("OPENAI_BASE_URL", "http://localhost:11434/v1")
OPENAI_API_KEY = env("OPENAI_API_KEY", "ollama")
OPENAI_MODEL = env("OPENAI_MODEL", "qwen2.5:7b")
MAX_HISTORY = int(env("MAX_HISTORY", "10"))
# Catena di cervelli in ordine di preferenza: se uno esaurisce i limiti, passa al successivo.
# Valori: gemini, groq, grok,  mistral, openrouter, anthropic, ollama, openai
LLM_CHAIN = [p.strip() for p in env("LLM_CHAIN").split(",") if p.strip()]
# Riserve automatiche: in coda alla catena aggiunge ogni altro fornitore di cui hai messo la chiave
# (così un limite raggiunto su Groq non ti lascia mai senza risposta). AUTO_FALLBACK=false per disattivarle.
AUTO_FALLBACK = env("AUTO_FALLBACK", "true").lower() in ("1", "true", "yes", "si", "sì", "on")
if AUTO_FALLBACK and LLM_CHAIN:
    for _p, _k in (("groq", "GROQ_API_KEY"), ("gemini", "GEMINI_API_KEY"), ("openrouter", "OPENROUTER_API_KEY"),
                   ("mistral", "MISTRAL_API_KEY")):
        if _p not in LLM_CHAIN and env(_k):
            LLM_CHAIN.append(_p)
# Modello "veloce" per le domande semplici (vuoto = scelto da solo tra quelli della catena, es. gpt-oss-20b)
FAST_MODEL = env("FAST_MODEL", "")

# --- Voce ---
TTS_ENGINE = env("TTS_ENGINE", "auto").lower()  # auto | kokoro | edge | browser
KOKORO_LANG = env("KOKORO_LANG", "i")
KOKORO_VOICE = env("KOKORO_VOICE", "im_nicola")
KOKORO_SPEED = float(env("KOKORO_SPEED", "1.0"))
EDGE_VOICE = env("EDGE_VOICE", "it-IT-DiegoNeural")
EDGE_RATE = env("EDGE_RATE", "+5%")
EDGE_PITCH = env("EDGE_PITCH", "-4Hz")

# --- Telegram ---
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID")
TELEGRAM_VOICE = env_bool("TELEGRAM_VOICE", True)

# --- Calendario e briefing ---
CALENDAR_ICS = env("CALENDAR_ICS")  # URL iCal segreto o percorso di un file .ics
CALENDAR_KEYWORD = env("CALENDAR_KEYWORD", "Jarvis")
BRIEFING_TIMES = [t.strip() for t in env("BRIEFING_TIMES", "08:00,20:00").split(",") if t.strip()]

# --- Email ---
EMAIL_ADDRESS = env("EMAIL_ADDRESS")
EMAIL_PASSWORD = env("EMAIL_PASSWORD")
IMAP_HOST = env("IMAP_HOST", "imap.gmail.com")
SMTP_HOST = env("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(env("SMTP_PORT", "465"))

# --- Ascolto ---
STANDBY_SECONDS = int(env("STANDBY_SECONDS", "120"))
WAKE_WORDS = [w.strip() for w in env("WAKE_WORDS",
              "jarvis,ciao jarvis,come va jarvis,buonasera jarvis,buongiorno jarvis,che mi dici jarvis,ehi jarvis").split(",") if w.strip()]

# --- App desktop ---
FULLSCREEN = env_bool("FULLSCREEN", True)
AUTOSTART = env_bool("AUTOSTART", True)

# --- Sistema ---
BATTERY_ALERT = int(env("BATTERY_ALERT", "20"))
ALLOW_SHELL = env_bool("ALLOW_SHELL", False)
HOST = env("HOST", "127.0.0.1")
PORT = int(env("PORT", "8765"))
ACCESS_TOKEN = env("ACCESS_TOKEN")
