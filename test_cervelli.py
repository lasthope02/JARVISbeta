"""Diagnosi: prova ogni cervello configurato e mostra il motivo preciso di eventuali errori."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))


def _pause():
    try:
        input("\nPremi INVIO per chiudere...")
    except EOFError:
        pass


# Se è stato aperto con il Python "di sistema" (doppio clic sul .py), rilancio con quello di Jarvis
VENV_PY = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if VENV_PY.exists() and Path(sys.executable).resolve() != VENV_PY.resolve() and "--no-relaunch" not in sys.argv:
    try:
        sys.exit(subprocess.call([str(VENV_PY), str(Path(__file__).resolve()), "--no-relaunch"]))
    except Exception as e:  # noqa: BLE001
        print("Impossibile usare il Python di Jarvis:", e)

import logging  # noqa: E402
import re  # noqa: E402
import traceback  # noqa: E402

logging.disable(logging.CRITICAL)

try:
    import config  # noqa: E402
    from brain import PRESETS, gemini_generate  # noqa: E402
except Exception:  # noqa: BLE001
    print("ERRORE nel caricare Jarvis:\n")
    traceback.print_exc()
    print("\nControlla di aver installato Jarvis (install.bat) e di avviare questo test dalla cartella jarvis.")
    _pause()
    sys.exit(1)

HINTS = {
    401: "Chiave non valida: ricopiala dalla console del fornitore, senza spazi né virgolette.",
    403: "Accesso negato: la chiave non ha i permessi, l'API non è attiva sul progetto, oppure l'account non ha crediti.",
    404: "Modello inesistente: controlla il nome del modello nel file .env.",
    429: "Limite gratuito esaurito per questo modello (se il dettaglio dice 'limit: 0' il modello non è gratuito per il tuo account).",
}


def mask(k: str) -> str:
    return f"{k[:6]}…{k[-4:]} ({len(k)} caratteri)" if len(k) > 12 else f"'{k}' (troppo corta?)"


def test_openai(name, url, key, model):
    from openai import OpenAI
    c = OpenAI(base_url=url, api_key=key, max_retries=0, timeout=40)
    extra = {"reasoning_effort": "low"} if "gpt-oss" in model else {}
    r = c.chat.completions.create(model=model, messages=[{"role": "user", "content": "Rispondi solo: OK"}], max_tokens=400, **extra)
    return (r.choices[0].message.content or "").strip()


def main():
    print("\n=== DIAGNOSI CERVELLI DI J.A.R.V.I.S. ===\n")
    chain = list(config.LLM_CHAIN or [config.LLM_PROVIDER])
    print("Catena nel .env:", ", ".join(chain), "\n")
    i = 0
    while i < len(chain):
        name = chain[i].lower()
        i += 1
        if name == "gemini":
            from brain import GEMINI_MODELS
            gm = [m.strip() for m in config.env("GEMINI_MODEL", GEMINI_MODELS).split(",") if m.strip()]
            if len(gm) > 1:
                chain[i:i] = [f"gemini:{m}" for m in gm[1:]]
            url, key_var, key, model = None, "GEMINI_API_KEY", config.env("GEMINI_API_KEY"), gm[0]
        elif name.startswith("gemini:"):
            url, key_var, key, model = None, "GEMINI_API_KEY", config.env("GEMINI_API_KEY"), name.split(":", 1)[1]
            name = "gemini"
        elif name in PRESETS or name.split(":", 1)[0] in PRESETS:
            base_name = name.split(":", 1)[0]
            url, key_var, model_var, default = PRESETS[base_name]
            key = config.env(key_var)
            if ":" in name and name.startswith(base_name + ":"):
                model = name.split(":", 1)[1]
            else:
                ms = [m.strip() for m in config.env(model_var, default).split(",") if m.strip()]
                model = ms[0]
                chain[i:i] = [f"{base_name}:{m}" for m in ms[1:]]
            name = base_name
        elif name == "anthropic":
            url, key_var, key, model = None, "ANTHROPIC_API_KEY", config.ANTHROPIC_API_KEY, config.ANTHROPIC_MODEL
        elif name in ("ollama", "openai"):
            url, key_var, key, model = config.OPENAI_BASE_URL, "OPENAI_API_KEY", config.OPENAI_API_KEY or "x", config.OPENAI_MODEL
        else:
            print(f"[{name}] fornitore sconosciuto\n")
            continue
        print(f"[{name.upper()}]  modello: {model}")
        if not key:
            print(f"   ⏭  nessuna chiave in {key_var}: saltato\n")
            continue
        if name == "ollama":
            try:
                import httpx
                httpx.get(url.rstrip("/") + "/models", timeout=1.5)
            except Exception:  # noqa: BLE001
                print("   ⏭  Ollama non è installato o non è avviato: saltato (è normale se non lo usi)\n")
                continue
        if name != "ollama" and (key != key.strip().strip('"').strip("'") or " " in key):
            print("   ⚠  la chiave contiene spazi o virgolette: toglili nel .env")
        if name != "ollama":
            print(f"   chiave: {mask(key)}")
        try:
            if name == "gemini":
                import httpx
                d = gemini_generate(httpx.Client(timeout=40), key, model,
                                    {"contents": [{"role": "user", "parts": [{"text": "Rispondi solo: OK"}]}]})
                out = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"] if not p.get("thought"))
            elif name == "anthropic":
                import anthropic
                r = anthropic.Anthropic(api_key=key).messages.create(
                    model=model, max_tokens=20, messages=[{"role": "user", "content": "Rispondi solo: OK"}])
                out = r.content[0].text
            else:
                out = test_openai(name, url, key, model)
            print(f"   ✅ FUNZIONA  (risposta: {out[:40]!r})\n")
        except Exception as e:  # noqa: BLE001
            status = getattr(e, "status_code", None)
            msg = re.sub(r"\s+", " ", str(getattr(e, "body", None) or e))[:400]
            if "ACCESS_TOKEN_TYPE_UNSUPPORTED" in msg or "Invalid Auth key" in msg:
                print("   👉 Problema noto di alcune chiavi AQ. nuove: creane una nuova in AI Studio dentro un progetto nuovo e attendi qualche minuto.")
            print(f"   ❌ ERRORE {status or type(e).__name__}")
            print(f"   dettaglio: {msg}")
            if status in HINTS:
                print(f"   👉 {HINTS[status]}")
            print()
    print("=== POSTA (Gmail) ===\n")
    if not (config.EMAIL_ADDRESS and config.EMAIL_PASSWORD):
        print("   ⏭  non configurata (EMAIL_ADDRESS / EMAIL_PASSWORD nel .env)\n")
    else:
        print(f"   indirizzo: {config.EMAIL_ADDRESS}")
        try:
            import tools
            m = tools._imap()
            m.select("INBOX", readonly=True)
            _, data = m.search(None, "UNSEEN")
            m.logout()
            print(f"   ✅ FUNZIONA  ({len(data[0].split())} email non lette)\n")
        except Exception as e:  # noqa: BLE001
            print(f"   ❌ ERRORE: {e}")
            if "AUTHENTICATIONFAILED" in str(e).upper() or "credentials" in str(e).lower():
                print("   👉 Serve una 'password per le app' (16 lettere), NON la password normale di Gmail:")
                print("      myaccount.google.com/apppasswords  (richiede la verifica in due passaggi attiva)")
            print()
    print("Mandami questa schermata se qualcosa non è chiaro.")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        print("\nERRORE imprevisto durante il test:\n")
        traceback.print_exc()
    _pause()
