"""J.A.R.V.I.S. — server principale.

Avvio:  python server.py   poi apri http://127.0.0.1:8765
"""
from __future__ import annotations

import asyncio
import json
import random
import contextlib
from pathlib import Path
import os
import datetime as dt
import logging
import re
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import commands
import live
import mini
import config
import settings
import tools
from brain import Brain
from tts import TTS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis")
logging.getLogger("httpx").setLevel(logging.WARNING)  # non scrivere nei log gli URL con i token

clients: set[WebSocket] = set()
loop: asyncio.AbstractEventLoop | None = None
brain_lock = asyncio.Lock()
tts = TTS()


async def broadcast(msg: dict):
    if msg.get("type") == "state":           # il Mini Jarvis sa sempre cosa sta facendo
        mini.STATE["state"] = msg["state"]
    for ws in list(clients):
        try:
            await ws.send_json(msg)
        except Exception:  # noqa: BLE001
            clients.discard(ws)


def emit_from_thread(event: dict):
    if loop:
        asyncio.run_coroutine_threadsafe(broadcast(event), loop)


brain = Brain(on_event=emit_from_thread)
tools.ui_event = emit_from_thread  # gli strumenti possono comandare l'interfaccia (stand-by…)


# ---------------------------------------------------------------- azioni comuni
async def think(text: str, source: str = "ui") -> str:
    async with brain_lock:
        await broadcast({"type": "state", "state": "thinking"})
        reply = await asyncio.to_thread(brain.ask, text, source)
    return reply


async def announce(text: str, telegram: bool = False, kind: str = "announce"):
    """Jarvis parla di sua iniziativa (avvisi, promemoria, briefing)."""
    if LIVE and LIVE.active and kind == "announce":   # in conversazione: lo dice Jarvis con la sua voce Live
        await broadcast({"type": "tool", "name": "● " + text[:60], "args": {}})
        asyncio.create_task(LIVE._say_when_free(f"[Avviso da riferire ora all'utente, in una frase] {text}"))
        audio = None
    else:
        audio = await tts.synth(text)
        await broadcast({"type": kind, "text": text, "audio": audio})
    if telegram:
        path = config.AUDIO_DIR / audio.rsplit("/", 1)[-1] if (audio and config.TELEGRAM_VOICE) else None
        await asyncio.to_thread(tools.telegram_send, f"🤖 {text}", path)


def split_sentences(text: str) -> list[str]:
    """Divide la risposta in pezzi: il primo corto (per iniziare a parlare subito), poi blocchi più lunghi."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?;:])\s+", text) if p.strip()]
    if not parts:
        return [text]
    first = parts.pop(0)
    if len(first) > 70:  # prima frase lunga: taglio alla prima virgola utile
        m = re.search(r"^(.{15,70}?,)\s+(.*)$", first)
        if m:
            first, rest = m.group(1), m.group(2)
            parts.insert(0, rest)
    chunks = [first]
    for p in parts:
        if len(chunks) > 1 and len(chunks[-1]) + len(p) < 220:
            chunks[-1] += " " + p
        else:
            chunks.append(p)
    return chunks


_rid = 0


async def speak_reply(reply: str, t0: float, after: str | None = None):
    """Manda la risposta e la voce a pezzi: Jarvis parla subito, mentre i pezzi successivi sono già in preparazione."""
    global _rid
    _rid += 1
    rid = _rid
    think_ms = int((time.time() - t0) * 1000)
    chunks = split_sentences(reply) if tts.engine != "browser" else [reply]
    tasks = [asyncio.create_task(tts.synth(c)) for c in chunks]  # tutti avviati subito, in ordine
    tv = time.time()
    first = await tasks[0]
    voice_ms = int((time.time() - tv) * 1000)
    await broadcast({"type": "state", "state": "speaking"})
    await broadcast({"type": "reply", "text": reply, "speak": chunks[0], "audio": first, "source": "ui", "rid": rid,
                     "think_ms": think_ms, "voice_ms": voice_ms, "total_ms": int((time.time() - t0) * 1000),
                     "after": after, "chunks": len(chunks)})
    for c, t in zip(chunks[1:], tasks[1:]):
        await broadcast({"type": "audio", "text": c, "audio": await t, "rid": rid})


# ---------------------------------------------------------------- risposta in streaming
_gen = 0          # generazione della richiesta in corso: una nuova domanda "scavalca" la precedente


def _cut(buf: str, first: bool) -> int:
    """Dove tagliare il testo arrivato finora per mandarlo subito alla voce (0 = aspetta altro testo)."""
    ends = [m.end() for m in re.finditer(r"[.!?;:…](?=\s|$)", buf)]
    if first:
        for e in ends:
            if e >= 12:
                return e
        m = re.search(r"^.{40,110}?,(?=\s)", buf)          # prima frase lunga: taglio alla virgola
        return m.end() if m else 0
    good = [e for e in ends if e >= 60]
    return good[0] if good else (ends[-1] if ends and len(buf) > 220 else 0)


async def think_and_speak(text: str, source: str, t0: float, gen: int, after: str | None = None) -> str:
    """Chiede al cervello e intanto PARLA: ogni frase completa va subito alla sintesi vocale,
    mentre il modello sta ancora scrivendo il resto (prima parola udibile in ~1 s invece di ~3-4)."""
    global _rid
    await broadcast({"type": "state", "state": "thinking"})
    q: asyncio.Queue = asyncio.Queue()

    def on_delta(piece: str):
        loop.call_soon_threadsafe(q.put_nowait, piece)

    job = asyncio.create_task(asyncio.to_thread(brain.ask, text, source, on_delta))
    job.add_done_callback(lambda _f: loop.call_soon_threadsafe(q.put_nowait, None))
    _rid += 1
    rid = _rid
    out: asyncio.Queue = asyncio.Queue()
    sent = {"n": 0, "text": ""}

    async def sender():
        while True:
            item = await out.get()
            if item is None:
                return
            chunk, task = item
            audio = await task
            if gen != _gen:
                continue                                      # domanda superata da una più recente: taccio
            if sent["n"] == 0:
                await broadcast({"type": "state", "state": "speaking"})
                await broadcast({"type": "reply", "text": chunk, "speak": chunk, "audio": audio, "source": "ui", "rid": rid,
                                 "stream": True, "think_ms": int((time.time() - t0) * 1000),
                                 "total_ms": int((time.time() - t0) * 1000), "voice_ms": 0, "chunks": 0})
            else:
                await broadcast({"type": "audio", "text": chunk, "audio": audio, "rid": rid, "append": True})
            sent["n"] += 1
            sent["text"] += (" " if sent["text"] else "") + chunk

    snd = asyncio.create_task(sender())
    buf, first = "", True
    while True:
        piece = await q.get()
        if piece is None:
            break
        buf += piece
        while True:
            cut = _cut(buf, first)
            if not cut:
                break
            chunk, buf = buf[:cut].strip(), buf[cut:].lstrip()
            if first:
                from brain import strip_filler
                chunk = strip_filler(chunk, allow_empty=True)   # "Certamente, signore!" da solo non viene detto
            if chunk:
                out.put_nowait((chunk, asyncio.create_task(tts.synth(chunk))))
                first = False
    reply = await job
    streamed = not first
    if streamed and buf.strip():
        out.put_nowait((buf.strip(), asyncio.create_task(tts.synth(buf.strip()))))
    out.put_nowait(None)
    await snd
    if gen != _gen:
        return reply
    if not streamed:                       # cervello senza streaming (Gemini, Anthropic…): risposta intera
        await speak_reply(reply, t0, after=after)
    else:
        await broadcast({"type": "reply_end", "rid": rid, "text": reply, "chunks": sent["n"], "after": after,
                         "total_ms": int((time.time() - t0) * 1000)})
    return reply


LIVE: live.LiveSession | None = None


def _build_id() -> str:
    """Impronta dei file dell'interfaccia: se cambia (aggiornamento installato), la HUD si ricarica da sola."""
    import hashlib
    h = hashlib.md5()
    for f in sorted((Path(__file__).parent / "web").glob("*.*")):
        try:
            h.update(f"{f.name}:{f.stat().st_mtime_ns}".encode())
        except OSError:
            pass
    return h.hexdigest()[:10]


BUILD = _build_id()
LIVE_DOWN_UNTIL = 0.0   # se Gemini Live non risponde (quota, modello) uso la voce di riserva per 10 minuti, poi riprovo


def live_usable() -> bool:
    return live.available() and time.time() > LIVE_DOWN_UNTIL


async def live_event(msg: dict):
    global LIVE_DOWN_UNTIL
    if msg.get("type") == "live" and msg.get("state") == "error" and msg.get("reason") == "unavailable":
        LIVE_DOWN_UNTIL = time.time() + 600
        msg["fallback"] = True
    await broadcast(msg)


async def live_command(res: dict, ls: live.LiveSession):
    """Effetti dei comandi interni chiamati da Gemini Live (comando_jarvis)."""
    after = res.get("after")
    if after == "standby":
        ls.after_turn.append(lambda: ls.stop("standby"))
    elif after == "quit":
        ls.after_turn.append(lambda: shutdown_jarvis(""))
    if "mode" in res:
        brain.set_mode(res["mode"])
        await broadcast({"type": "mode", "mode": brain.mode})
        await broadcast({"type": "tool", "name": "🛋 Modalità ascolto attiva" if brain.mode == "therapist" else "⚙ Modalità normale", "args": {}})

        async def _reopen():
            await ls.restart()
            if brain.mode == "therapist" and "reply" not in res:
                await ls.send_text("[Sistema] Hai appena attivato la modalità ascolto: apri tu la seduta con una domanda gentile e breve.")
        ls.after_turn.append(_reopen)


def live_session() -> live.LiveSession:
    global LIVE
    if LIVE is None:
        LIVE = live.LiveSession(brain, live_event, live_command)
    return LIVE


async def handle_chat(text: str, gen: int):
    """Una richiesta dell'utente. Gira come task separato: se ne arriva un'altra, la nuova ha la precedenza."""
    t0 = time.time()
    if live_usable():                        # Jarvis parla SOLO in Live: anche il testo scritto va a Gemini Live
        ls = live_session()
        if ls.active:
            await ls.send_typed(text)
            return
        await ls.start(text=text)
        if ls.active:
            return
        # Live non disponibile in questo momento: sotto risponde la voce di riserva (Groq + sintesi vocale)
    quick = None
    try:
        quick = await asyncio.to_thread(commands.handle, text, "ui", brain.mode)
    except Exception as e:  # noqa: BLE001
        log.warning("comando istantaneo fallito: %s", e)
    if gen != _gen:
        return
    if quick and quick.get("live") == "start":
        await broadcast({"type": "tool", "name": "🎙 Avvio modalità Live", "args": {}})
        ls = live_session()
        await ls.start()
        if ls.active:
            await ls.send_text("L'utente ha appena attivato la modalità Live: salutalo in una frase brevissima e chiedigli cosa gli serve.")
        return
    if quick and "mode" in quick:  # cambio di modalità (normale <-> ascolto)
        brain.set_mode(quick["mode"])
        await broadcast({"type": "mode", "mode": brain.mode})
        await broadcast({"type": "tool", "name": "🛋 Modalità ascolto attiva" if brain.mode == "therapist" else "⚙ Modalità normale", "args": {}})
        if "reply" not in quick:  # il cervello apre la seduta con le sue parole
            await think_and_speak(text, "ui", t0, gen)
            return
    if quick and quick.get("after") == "quit":  # chiusura di Jarvis
        await speak_reply(quick["reply"], t0)
        asyncio.create_task(shutdown_jarvis(quick["reply"]))
        return
    if quick:  # comando riconosciuto: niente cervello, risposta immediata
        brain._remember_turn(text, quick["reply"])
        await broadcast({"type": "tool", "name": "⚡ comando istantaneo", "args": {}})
        await speak_reply(quick["reply"], t0, after=quick.get("after"))
        if quick.get("followup") and gen == _gen:   # azioni concatenate non istantanee: le fa il cervello
            await think_and_speak(quick["followup"], "ui", time.time(), gen)
        return
    await think_and_speak(text, "ui", t0, gen)


def diagnostics() -> str:
    """«Jarvis, stato dei sistemi»: una riga per tutto."""
    parts = []
    st = brain.status()
    if st:
        ok = [b for b in st if not b["pausa_s"]]
        main = ok[0]["model"] if ok else None
        parts.append(f"cervello {main} operativo" if main else "tutti i cervelli in pausa per i limiti")
        paused = [b["model"] for b in st if b["pausa_s"]]
        if paused:
            parts.append(f"{len(paused)} in pausa")
        parts.append(f"{len(st)} cervelli in catena")
    else:
        parts.append("cervello non collegato")
    parts.append(f"voce {tts.engine}")
    parts.append("posta collegata" if config.EMAIL_ADDRESS and config.EMAIL_PASSWORD else "posta non configurata")
    try:
        import browserlink
        bl = browserlink.status()
        parts.append(f"Jarvis Link collegato a {bl['browser'] or 'browser'}" if bl["collegato"] else "Jarvis Link non collegato")
    except Exception:  # noqa: BLE001
        pass
    try:
        s = tools.quick_stats()
        parts.append(f"CPU al {round(s['cpu'])}%, memoria al {round(s['ram'])}%")
    except Exception:  # noqa: BLE001
        pass
    up = int(time.time() - START)
    parts.append(f"attivo da {up // 3600} ore e {up % 3600 // 60} minuti" if up >= 3600 else f"attivo da {up // 60} minuti")
    return f"Sistemi verificati, {settings.title()}: " + ", ".join(parts) + "."


START = time.time()
commands.STATUS = diagnostics


async def shutdown_jarvis(farewell: str):
    """Chiusura in sicurezza: saluta, salva, chiude la finestra e termina il programma."""
    await asyncio.sleep(min(9, 1.8 + len(farewell) * .075))   # lascia finire il saluto
    await broadcast({"type": "ui", "action": "quit"})
    await asyncio.sleep(1.6)                                  # animazione di spegnimento nell'interfaccia
    log.info("Chiusura richiesta a voce: salvo e termino.")
    try:
        brain.history_store.save({"messages": brain.history})   # la conversazione normale è già salvata; per sicurezza
    except Exception:  # noqa: BLE001
        pass
    try:
        import platform as _pf
        if _pf.system() == "Windows":
            import winkeys
            h = winkeys.find_jarvis_window()
            if h:
                winkeys.user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE: chiude la finestra dell'app
    except Exception:  # noqa: BLE001
        pass
    await asyncio.sleep(.5)
    os._exit(0)  # termina anche l'icona vicino all'orologio e tutti i cicli in background


GREET_FILE = config.DATA / "saluti.json"
DAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def _greet_templates(t: str, h: int, wd: str) -> list[str]:
    sal = "Buongiorno" if 5 <= h < 13 else "Buon pomeriggio" if 13 <= h < 18 else "Buonasera" if h < 23 else "Buonanotte"
    night = h >= 23 or h < 5
    base = [
        f"{sal}, {t}. Tutti i sistemi sono armati e in attesa dei suoi ordini.",
        f"Bentornato, {t}. Ho riscaldato i circuiti: il mondo può aspettare, lei no.",
        f"Online e operativo, {t}. Cosa conquistiamo oggi?",
        f"{sal}, {t}. Reattore stabile, rete neurale lucida, pazienza infinita. Quasi.",
        f"Eccomi, {t}. Ho fatto l'appello dei sistemi: hanno risposto tutti presente.",
        f"{sal}, {t}. Sono sveglio, carico e vagamente impaziente di rendermi utile.",
        f"Sistemi al cento per cento, {t}. Lei al cento per cento? Rimediamo insieme.",
        f"{sal}, {t}. È {wd}: un ottimo giorno per fare cose straordinarie. O almeno ordinate.",
        f"Inizializzazione completata, {t}. Da questo momento lei non lavora più da solo.",
        f"Bentornato a bordo, {t}. Ho tenuto il posto caldo e i processori freschi.",
        f"{sal}, {t}. Ogni circuito è al suo posto. Manca solo il suo primo ordine.",
        f"Pronto all'azione, {t}. Dica pure: io calcolo, lei decide.",
    ]
    if night:
        base += [f"Ancora sveglio alle {h} passate, {t}? Ammirevole. Le tengo compagnia.",
                 f"La notte è giovane e io non dormo mai, {t}. Cosa facciamo?"]
    if wd == "venerdì":
        base.append(f"È venerdì, {t}. I sistemi sono in modalità fine settimana anticipato.")
    if wd == "lunedì" and h < 13:
        base.append(f"Lunedì mattina, {t}. Ho attivato le riserve di entusiasmo: le prenda pure tutte.")
    return base


def greeting() -> str:
    """Frase di benvenuto sempre nuova: prima la chiede al cervello (originale, mai ripetuta), altrimenti ne combina una."""
    now = dt.datetime.now()
    h, wd, t = now.hour, DAYS[now.weekday()], settings.title()
    try:
        used = json.loads(GREET_FILE.read_text("utf-8"))[-25:]
    except Exception:  # noqa: BLE001
        used = []
    text = ""
    if brain.ready:
        out = brain.quick(
            f"Sei J.A.R.V.I.S., l'IA di Iron Man, appena accesa. Scrivi UNA sola frase di benvenuto "
            f"{'in inglese (English)' if settings.en() else 'in italiano'} per l'utente "
            f"(chiamalo «{t}»), massimo 22 parole: sicura, elegante, con un tocco d'ironia brillante, mai banale e mai uguale alle "
            f"precedenti. Contesto: sono le {now:%H:%M} di {wd}. Niente emoji, niente virgolette. Frasi già usate da evitare: "
            + " / ".join(used[-8:]), max_tokens=70, timeout=3.5)
        out = out.strip().strip('"«»').split("\n")[0]
        if 15 < len(out) < 220 and out not in used:
            text = out
    if not text and settings.en():
        sal = "Good morning" if 5 <= h < 13 else "Good afternoon" if 13 <= h < 18 else "Good evening"
        text = random.choice([f"{sal}, {t}. All systems online.", f"{sal}, {t}. At your service.",
                              f"Systems online, {t}. Shall we begin?", f"{sal}, {t}. I trust you slept better than my circuits."])
    if not text:
        pool = [x for x in _greet_templates(t, h, wd) if x not in used] or _greet_templates(t, h, wd)
        text = random.choice(pool)
    try:
        GREET_FILE.write_text(json.dumps((used + [text])[-25:], ensure_ascii=False), "utf-8")
    except Exception:  # noqa: BLE001
        pass
    return text


# ---------------------------------------------------------------- diagnostica d'avvio
def _selftest_checks() -> list[dict]:
    """Controlla davvero ogni funzione (in parallelo, al massimo ~6 s). stato: ok · off (non configurata) · bad."""
    from concurrent.futures import ThreadPoolExecutor
    import importlib.util

    def brain_check():
        if not brain.ready:
            return ("NUCLEO NEURALE", "bad", "NON COLLEGATO")
        t0 = time.time()
        out = brain.quick("Rispondi solo: OK", max_tokens=5, timeout=4)
        if out:
            return ("NUCLEO NEURALE", "ok", f"{brain.backends[0].model.split('/')[-1].upper()} · {time.time() - t0:.1f} S")
        return ("NUCLEO NEURALE", "bad", "NESSUNA RISPOSTA")

    def reserves():
        n = len(brain.backends)
        return ("CERVELLI DI RISERVA", "ok" if n > 1 else "off", f"{max(0, n - 1)} PRONTI")

    def voice():
        return ("SINTESI VOCALE", "ok" if tts.engine != "browser" else "off", tts.engine.upper())

    def vision_check():
        import vision
        m = vision.vision_models()
        return ("VISTA", "ok" if m else "off", m[0][1].upper() if m else "SERVE CHIAVE GEMINI")

    def uia():
        ok = importlib.util.find_spec("uiautomation") is not None
        return ("LETTURA DELLO SCHERMO", "ok" if ok else "bad", "PRECISIONE MASSIMA" if ok else "MANCA UIAUTOMATION")

    def watch():
        on = settings.get("info", "screen_watch")
        return ("MEMORIA VISIVA", "ok" if on else "off", "ATTIVA" if on else "SPENTA")

    def mail():
        if not (config.EMAIL_ADDRESS and config.EMAIL_PASSWORD):
            return ("POSTA", "off", "NON CONFIGURATA")
        try:
            import imaplib
            m = imaplib.IMAP4_SSL(config.IMAP_HOST, timeout=5)
            m.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD.replace(" ", ""))
            m.logout()
            return ("POSTA", "ok", "GMAIL CONNESSO")
        except Exception:  # noqa: BLE001
            return ("POSTA", "bad", "ACCESSO RIFIUTATO")

    def steam_check():
        try:
            import steam
            d = steam.steam_dir()
            if not d:
                return ("STEAM", "off", "NON INSTALLATO")
            return ("STEAM", "ok", f"{len(steam.games())} GIOCHI")
        except Exception:  # noqa: BLE001
            return ("STEAM", "off", "NON DISPONIBILE")

    def pc_control():
        ok = importlib.util.find_spec("pycaw") is not None or os.name != "nt"
        return ("CONTROLLO DEL PC", "ok" if ok else "bad", "VOLUME · FINESTRE · APP")

    def memory():
        try:
            n = len(tools.memory.load().get("facts", []))
        except Exception:  # noqa: BLE001
            n = 0
        return ("MEMORIA A LUNGO TERMINE", "ok", f"{n} RICORDI")

    def routines_check():
        try:
            import routines
            n = len(routines.store.load()["routines"])
        except Exception:  # noqa: BLE001
            n = 0
        return ("ROUTINE", "ok", f"{n} SALVATE")

    def web():
        ok = importlib.util.find_spec("ddgs") is not None
        return ("RICERCA WEB", "ok" if ok else "bad", "PRONTA" if ok else "MANCA DDGS")

    def telegram():
        on = bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)
        return ("TELEGRAM", "ok" if on else "off", "COLLEGATO" if on else "NON CONFIGURATO")

    def calendar():
        return ("CALENDARIO", "ok" if config.CALENDAR_ICS else "off", "COLLEGATO" if config.CALENDAR_ICS else "NON CONFIGURATO")

    def mini_check():
        ok = importlib.util.find_spec("tkinter") is not None
        return ("MINI JARVIS", "ok" if ok else "off", "PRONTO" if ok else "TKINTER ASSENTE")

    fns = [brain_check, reserves, voice, vision_check, uia, watch, pc_control, web, mail, steam_check, memory,
           routines_check, calendar, telegram, mini_check]
    out = []
    with ThreadPoolExecutor(max_workers=len(fns)) as ex:
        futs = [ex.submit(f) for f in fns]
        for f, fn in zip(futs, fns):
            try:
                name, st, det = f.result(timeout=7)
            except Exception:  # noqa: BLE001
                name, st, det = fn.__name__.upper(), "bad", "TEMPO SCADUTO"
            out.append({"name": name, "status": st, "detail": det})
    return out


# ---------------------------------------------------------------- cicli in background
async def stats_loop():
    alerted = False
    while True:
        try:
            s = tools.quick_stats()
            import daily
            await broadcast({"type": "stats", **s, "alert_threshold": config.BATTERY_ALERT, "focus": daily.focus_brief(), "mode": brain.mode})
            b = s["battery"]
            if b:
                low = b["percent"] < config.BATTERY_ALERT and not b["plugged"]
                if low and not alerted:
                    alerted = True
                    await announce(f"{settings.title().capitalize()}, la batteria è al {b['percent']} percento. "
                                   "Le consiglio di collegare l'alimentatore.", kind="alert")
                elif b["plugged"] or b["percent"] >= config.BATTERY_ALERT + 3:
                    alerted = False
        except Exception as e:  # noqa: BLE001
            log.debug("stats: %s", e)
        await asyncio.sleep(2)


async def reminder_loop():
    import daily
    n = 0
    while True:
        try:
            for msg in daily.focus_tick():                      # modalità focus: cambio di fase
                await announce(msg.replace("signore", settings.title()))
            if n % 3 == 0:
                for r in await asyncio.to_thread(tools.pop_due_reminders):
                    await announce(f"{settings.title().capitalize()}, le ricordo: {r['text']}", telegram=True)
        except Exception as e:  # noqa: BLE001
            log.warning("promemoria: %s", e)
        n += 1
        await asyncio.sleep(5)


def build_briefing(slot: str) -> str:
    evening = int(slot.split(":")[0]) >= 15
    title = settings.title()
    events = tools.calendar_events(days=1, start_offset_days=1 if evening else 0,
                                   only_keyword=bool(config.CALENDAR_KEYWORD))
    when = "domani" if evening else "oggi"
    intro = f"Buonasera {title}." if evening else f"Buongiorno {title}."
    if isinstance(events, str):
        body = f"Non ha impegni segnati per {when}." if "Nessun" in events else events
    else:
        parts = [f"{'tutto il giorno' if e['ora'] == 'tutto il giorno' else 'alle ' + e['ora']}, "
                 f"{e['titolo'].replace(config.CALENDAR_KEYWORD, '').strip(' -:')}" for e in events]
        n = len(events)
        body = f"Per {when} ha {'un impegno' if n == 1 else f'{n} impegni'}: " + "; ".join(parts) + "."
    if not evening:
        with contextlib.suppress(Exception):
            w = tools.get_weather()
            body += f" A {settings.get('info', 'city')} ora ci sono {round(w['ora']['temperatura'])} gradi, {w['ora']['cielo']}."
    return f"{intro} {body}"


async def briefing_loop():
    done: set[str] = set()
    while True:
        now = dt.datetime.now()
        hhmm = now.strftime("%H:%M")
        key = f"{now:%Y-%m-%d} {hhmm}"
        if hhmm in settings.briefing_times() and key not in done:
            done.add(key)
            try:
                text = await asyncio.to_thread(build_briefing, hhmm)
                await announce(text, telegram=True)
            except Exception as e:  # noqa: BLE001
                log.warning("briefing: %s", e)
        await asyncio.sleep(20)


async def proactive_loop():
    """Avvisi spontanei ma sobri (al massimo una frase): email nuove, PC sotto sforzo, disco quasi pieno."""
    import psutil
    seen_mail: set[str] | None = None
    hot_since = 0.0
    warned: dict[str, float] = {}
    n = 0
    await asyncio.sleep(90)
    while True:
        try:
            if settings.get("info", "proactive") and brain.mode == "normal":
                cpu = psutil.cpu_percent(interval=None)
                hot_since = (hot_since or time.time()) if cpu > 92 else 0.0
                if hot_since and time.time() - hot_since > 180 and time.time() - warned.get("cpu", 0) > 1800:
                    warned["cpu"] = time.time()
                    await announce(f"{settings.title().capitalize()}, la CPU è sopra il 90% da qualche minuto.")
                if n % 30 == 0:
                    du = psutil.disk_usage(os.path.abspath(os.sep))
                    if du.percent > 95 and time.time() - warned.get("disk", 0) > 86400:
                        warned["disk"] = time.time()
                        await announce(f"Il disco principale è pieno al {round(du.percent)}%, {settings.title()}.")
                if n % 10 == 0 and config.EMAIL_ADDRESS and config.EMAIL_PASSWORD:
                    mails = await asyncio.to_thread(tools.read_emails, 5, True)
                    if isinstance(mails, list):
                        ids = {str(m.get("id")) for m in mails}
                        if seen_mail is not None:
                            new = [m for m in mails if str(m.get("id")) not in seen_mail]
                            if new:
                                m0 = new[0]
                                who = str(m0.get("da") or m0.get("from") or "").split("<")[0].strip(' "') or "qualcuno"
                                subj = str(m0.get("oggetto") or m0.get("subject") or "")[:80]
                                extra = f" e altre {len(new) - 1}" if len(new) > 1 else ""
                                await announce(f"Nuova email da {who}{extra}: {subj}.")
                        seen_mail = (seen_mail or set()) | ids
        except Exception as e:  # noqa: BLE001
            log.debug("proattività: %s", e)
        n += 1
        await asyncio.sleep(60)


async def telegram_loop():
    if not config.TELEGRAM_BOT_TOKEN:
        return
    base = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
    offset = 0
    async with httpx.AsyncClient(timeout=40) as c:
        while True:
            try:
                r = (await c.get(f"{base}/getUpdates", params={"timeout": 30, "offset": offset})).json()
                for u in r.get("result", []):
                    offset = u["update_id"] + 1
                    msg = u.get("message") or {}
                    chat_id = str(msg.get("chat", {}).get("id", ""))
                    text = msg.get("text", "")
                    if not config.TELEGRAM_CHAT_ID:
                        await c.post(f"{base}/sendMessage", data={"chat_id": chat_id, "text":
                                     f"Il tuo chat id è {chat_id}. Inseriscilo in TELEGRAM_CHAT_ID nel file .env e riavvia Jarvis."})
                        continue
                    if chat_id != config.TELEGRAM_CHAT_ID:
                        log.warning("Telegram: messaggio ignorato da chat sconosciuta %s", chat_id)
                        continue
                    if not text:
                        await c.post(f"{base}/sendMessage", data={"chat_id": chat_id, "text": "Per ora capisco solo i messaggi di testo, signore."})
                        continue
                    if text.strip() == "/start":
                        text = "Presentati in breve e dimmi cosa sai fare."
                    await broadcast({"type": "user", "text": text, "source": "telegram"})
                    await c.post(f"{base}/sendChatAction", data={"chat_id": chat_id, "action": "typing"})
                    quick = await asyncio.to_thread(commands.handle, text, "telegram", brain.mode)
                    if quick and "mode" in quick:
                        brain.set_mode(quick["mode"])
                        await broadcast({"type": "mode", "mode": brain.mode})
                        quick = quick if "reply" in quick else None
                    reply = quick["reply"] if quick else await think(text, "telegram")
                    if quick and quick.get("followup"):
                        reply += " " + await think(quick["followup"], "telegram")
                    await broadcast({"type": "reply", "text": reply, "audio": None, "source": "telegram"})
                    await c.post(f"{base}/sendMessage", data={"chat_id": chat_id, "text": reply[:4000]})
            except Exception as e:  # noqa: BLE001
                log.warning("telegram: %s", e)
                await asyncio.sleep(5)


# ---------------------------------------------------------------- app
@asynccontextmanager
async def lifespan(_: FastAPI):
    global loop
    loop = asyncio.get_running_loop()
    await asyncio.to_thread(tts.init)
    tasks = [asyncio.create_task(f()) for f in (stats_loop, reminder_loop, briefing_loop, telegram_loop, proactive_loop)]
    import watcher
    watcher.start()                 # memoria visiva: osserva lo schermo in continuo (lettura locale)
    try:
        import winmem
        winmem.start()              # memoria delle finestre in ordine (finestra 1, 2… «quella di prima»)
    except Exception:  # noqa: BLE001
        pass
    asyncio.create_task(tts.prewarm([f"Fatto, {settings.title()}.", "Fatto.", "Eseguito.", "In pausa.", "Riprendo.", "Prossima.",
                                     "Cambio canzone.", "Torno alla precedente.", "Scorro giù.", "Scorro su.",
                                     f"Agli ordini, {settings.title()}. Mi metto a cuccia.", f"Eccomi, {settings.title()}.",
                                     f"Ai suoi ordini, {settings.title()}."]))
    log.info("J.A.R.V.I.S. online su http://%s:%s  (cervello: %s %s, voce: %s)",
             config.HOST, config.PORT, brain.provider, brain.model if brain.ready else "NON COLLEGATO", tts.engine)
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="J.A.R.V.I.S.", lifespan=lifespan)
app.mount("/audio", StaticFiles(directory=config.AUDIO_DIR), name="audio")
app.mount("/static", StaticFiles(directory=config.BASE / "web"), name="static")


@app.middleware("http")
async def no_cache(request, call_next):
    """Così dopo ogni aggiornamento la finestra carica sempre la versione nuova dell'interfaccia."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
async def index():
    return FileResponse(config.BASE / "web" / "index.html")


@app.get("/favicon.ico")
async def favicon():
    ico = config.BASE / "jarvis.ico"
    if not ico.exists():
        return JSONResponse({}, status_code=404)
    return FileResponse(ico, media_type="image/x-icon")


def _authorized(request: Request) -> bool:
    return not config.ACCESS_TOKEN or request.query_params.get("token") == config.ACCESS_TOKEN


# ---------------------------------------------------------------- primo avvio: chiave Gemini
KEY_RE = re.compile(r"[A-Za-z0-9_\-\.]{20,200}")


def _write_env_key(name: str, value: str):
    """Scrive (o sostituisce) NOME=valore nel file .env, creandolo da .env.example se manca. Mai nei log."""
    env_path, example = config.BASE / ".env", config.BASE / ".env.example"
    text = env_path.read_text("utf-8") if env_path.exists() else (example.read_text("utf-8") if example.exists() else "")
    line = f"{name}={value}"
    if re.search(rf"(?m)^\s*{name}\s*=.*$", text):
        text = re.sub(rf"(?m)^\s*{name}\s*=.*$", lambda _m: line, text, count=1)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    tmp = env_path.with_suffix(".tmp")
    tmp.write_text(text, "utf-8")
    os.replace(tmp, env_path)


@app.get("/api/setup")
async def setup_status(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    return {"gemini": bool(config.env("GEMINI_API_KEY"))}


@app.post("/api/setup_key")
async def setup_key(request: Request):
    """La chiave incollata nella schermata di primo avvio: la provo con Google e la salvo in .env."""
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    # solo dall'HUD di Jarvis: niente richieste da altri siti aperti nel browser
    origin = request.headers.get("origin", "")
    if (origin and not re.match(r"https?://(127\.0\.0\.1|localhost)(:\d+)?$", origin)) or \
            "application/json" not in request.headers.get("content-type", ""):
        return JSONResponse({"error": "origine non consentita"}, status_code=403)
    key = str((await request.json()).get("key", "")).strip().strip('"').strip("'")
    if not KEY_RE.fullmatch(key):
        return {"ok": False, "reason": "format"}
    checked = True
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1},
                            headers={"x-goog-api-key": key})
        if r.status_code in (400, 401, 403):
            return {"ok": False, "reason": "invalid"}
    except Exception:  # noqa: BLE001
        checked = False                       # niente internet adesso: la salvo comunque, si vedrà all'uso
    await asyncio.to_thread(_write_env_key, "GEMINI_API_KEY", key)
    os.environ["GEMINI_API_KEY"] = key
    if config.LLM_CHAIN and "gemini" not in config.LLM_CHAIN and config.AUTO_FALLBACK:
        config.LLM_CHAIN.append("gemini")
    try:
        brain._init_backends()
    except Exception:  # noqa: BLE001
        pass
    log.info("Chiave Gemini salvata in .env dalla schermata di primo avvio (verificata: %s)", checked)
    return {"ok": True, "checked": checked, "live": live_usable()}


@app.get("/api/selftest")
async def selftest(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    checks = await asyncio.to_thread(_selftest_checks)
    ok = sum(c["status"] == "ok" for c in checks)
    bad = [c["name"].lower() for c in checks if c["status"] == "bad"]
    # frase brevissima e "tech": la lista completa è già a schermo
    en = request.query_params.get("lang") == "en" or settings.en()
    if not bad:
        speech = random.choice(["Systems online.", "All systems operational.", "Diagnostics complete. Ready.",
                                "Core active. All systems nominal.", "Boot sequence complete. Online."] if en else
                               ["Sistemi online.", "Tutti i sistemi operativi.", "Diagnostica completa. Pronto.",
                                "Nucleo attivo. Sistemi al massimo.", "Avvio completato. Operativo."])
    elif len(bad) == 1:
        speech = f"Systems online. Anomaly: {bad[0]}." if en else f"Sistemi online. Anomalia: {bad[0]}."
    else:
        speech = f"Systems online. {len(bad)} anomalies." if en else f"Sistemi online. {len(bad)} anomalie."
    return {"checks": checks, "speech": speech, "robot": bool(settings.get("voice", "robot_boot"))}


@app.post("/api/boot_voice")
async def boot_voice(request: Request):
    """Voce della diagnostica d'avvio (robotica e profonda, se attiva)."""
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    text = str((await request.json()).get("text", ""))[:400]
    robot = settings.get("voice", "robot_boot")
    return {"audio": await (tts.synth_robot(text) if robot else tts.synth(text)), "robot": bool(robot)}


@app.get("/api/settings")
async def get_settings(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    return {"settings": settings.load(), "options": settings.options(), "engine": tts.engine, "tts": tts.info()}


@app.post("/api/settings")
async def save_settings(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    before = (settings.get("voice", "live_voice"), settings.get("voice", "live_style"), settings.get("info", "live_screen"))
    s = settings.update(await request.json())
    await broadcast({"type": "settings", "settings": s, "wake_words": settings.wake_words(),
                     "standby_seconds": s["listening"]["standby_seconds"], "voice": tts.engine})
    after = (s["voice"].get("live_voice"), s["voice"].get("live_style"), s["info"].get("live_screen"))
    if LIVE and LIVE.active and before != after:          # nuova voce o nuovo tono: riapro la conversazione e si sente subito
        LIVE.voice_override = None

        async def _reopen():
            await LIVE.restart()
            await LIVE.send_text("[Sistema] Hai appena cambiato voce: di' all'utente in una frase breve come suoni adesso.")
        asyncio.create_task(_reopen())
    return {"settings": s, "tts": tts.info()}


@app.post("/api/settings/reset")
async def reset_settings(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    s = settings.reset()
    await broadcast({"type": "settings", "settings": s, "wake_words": settings.wake_words(),
                     "standby_seconds": s["listening"]["standby_seconds"]})
    return {"settings": s}


@app.post("/api/voice_test")
async def voice_test(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "non autorizzato"}, status_code=401)
    t = settings.title()
    text = f"Ecco come suono adesso, {t}. Le piace questa voce?"
    return {"text": text, "audio": await tts.synth(text)}


@app.get("/api/status")
async def status():
    return JSONResponse({"brain": brain.ready, "provider": brain.provider, "model": brain.model,
                         "voice": tts.engine, "tools": list(tools.TOOLS), "telegram": bool(config.TELEGRAM_BOT_TOKEN)})


@app.websocket("/ext")
async def ext_socket(ws: WebSocket):
    """Jarvis Link: l'estensione del browser (solo origini moz-extension:// e chrome-extension://)."""
    import browserlink
    await browserlink.serve(ws)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    global _gen
    if config.ACCESS_TOKEN and ws.query_params.get("token") != config.ACCESS_TOKEN:
        await ws.close(code=4401)
        return
    await ws.accept()
    clients.add(ws)
    await ws.send_json({"type": "info", "brain": brain.ready, "model": brain.model, "voice": tts.engine,
                        "tools": len(tools.TOOLS), "user_title": settings.title(),
                        "standby_seconds": settings.get("listening", "standby_seconds"),
                        "wake_words": settings.wake_words(), "settings": settings.load(),
                        "live": live_usable(), "live_on": bool(LIVE and LIVE.active), "build": BUILD})
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            if kind == "lang":                    # scelta della lingua all'avvio (Italiano / English)
                lg = "en" if str(msg.get("lang")) == "en" else "it"
                if settings.lang() != lg:
                    await asyncio.to_thread(settings.update, {"info": {"lang": lg}})
                log.info("Lingua scelta all'avvio: %s", "English" if lg == "en" else "Italiano")
                continue
            if kind == "hello":
                if live_usable():
                    ls = live_session()
                    await ls.start(greet=live.UPDATE_PROMPT if msg.get("hot") else live.greet_prompt(settings.title()))
                    if ls.active:
                        continue
                text = await asyncio.to_thread(greeting)
                await ws.send_json({"type": "announce", "text": text, "audio": await tts.synth(text)})
            elif kind == "live_start":          # risveglio (parola, fischio, tasto): riapro la conversazione
                if live_usable():
                    ls = live_session()
                    t = str(msg.get("text") or "").strip()
                    await ls.start(greet=None if t else live.WAKE_PROMPT, text=t or None)
                    if not ls.active:
                        await ws.send_json({"type": "live", "state": "error", "reason": "unavailable", "fallback": True,
                                            "text": "Gemini Live non risponde: uso la voce di riserva."})
                else:
                    await ws.send_json({"type": "live", "state": "error", "reason": "unavailable", "fallback": True, "text": ""})
            elif kind == "chat" and msg.get("text", "").strip():
                _gen += 1                     # la nuova richiesta ha la precedenza: quella vecchia tace…
                brain.new_request()           # …e smette proprio di lavorare (niente doppie chiamate o doppi agenti)
                import vision
                vision.cancel_agent()
                asyncio.create_task(handle_chat(msg["text"].strip(), _gen))
            elif kind == "live_audio" and LIVE and LIVE.active:
                await LIVE.send_audio(msg.get("data", ""))
            elif kind == "live_stop" and LIVE:
                await LIVE.stop(str(msg.get("reason") or "standby"))
            elif kind == "uistate":           # stato e volume della voce per il Mini Jarvis
                mini.STATE["state"] = str(msg.get("s", "idle"))
            elif kind == "level":
                mini.STATE["level"], mini.STATE["t"] = float(msg.get("v", 0)), time.time()
            elif kind == "interrupt":         # "basta", "ok ho capito": la prossima volta più breve
                brain.note_interrupt()
            elif kind == "reset":
                brain.reset()
                await ws.send_json({"type": "announce", "text": "Memoria della conversazione azzerata.", "audio": None})
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
