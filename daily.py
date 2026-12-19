"""Funzioni per la vita di tutti i giorni: report su richiesta, modalità focus (pomodoro), appunti, ricerca file, dettatura."""
from __future__ import annotations

import datetime as dt
import os
import platform
import re
import subprocess
import threading
import time
import unicodedata
from pathlib import Path

import httpx

import config
import tools
from tools import tool

IS_WIN = platform.system() == "Windows"


def _min(n: int) -> str:
    return f"{n} minuto" if n == 1 else f"{n} minuti"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ================================================================ 1) REPORT / BRIEFING SU RICHIESTA
def news_headlines(n: int = 5) -> list[str]:
    """Titoli principali di Google News Italia (nessuna chiave necessaria)."""
    import xml.etree.ElementTree as ET
    r = httpx.get("https://news.google.com/rss?hl=it&gl=IT&ceid=IT:it", timeout=12, follow_redirects=True)
    items = ET.fromstring(r.content).findall(".//item")
    out = []
    for it in items[:n]:
        title = (it.findtext("title") or "").strip()
        out.append(re.sub(r"\s+-\s+[^-]+$", "", title))  # toglie il nome della testata in fondo
    return out


@tool("daily_report", "Il REPORT della giornata ('dammi il report', 'fammi il punto della giornata', 'briefing'): data e ora, meteo, "
      "impegni di oggi, promemoria, email non lette e notizie principali. Poi raccontalo in modo scorrevole e brillante.")
def daily_report():
    rep: dict = {"data_ora": tools.now_text()}
    jobs = {
        "meteo": lambda: tools.get_weather(),
        "impegni_oggi": lambda: tools.calendar_events(days=1),
        "promemoria": lambda: [r for r in tools.reminders.load()["items"] if r["when"][:10] == dt.date.today().isoformat()] or "nessuno per oggi",
        "notizie": lambda: news_headlines(5),
        "email_non_lette": lambda: _unread_count(),
        "focus": lambda: focus_status_text(),
    }
    results: dict = {}

    def run(k, f):
        try:
            results[k] = f()
        except Exception as e:  # noqa: BLE001
            results[k] = f"non disponibile ({type(e).__name__})"
    threads = [threading.Thread(target=run, args=(k, f)) for k, f in jobs.items()]   # tutto in parallelo: report rapido
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=15)
    rep.update(results)
    return rep


def _unread_count():
    if not (config.EMAIL_ADDRESS and config.EMAIL_PASSWORD):
        return "posta non configurata"
    m = tools._imap()
    try:
        m.select("INBOX", readonly=True)
        _, data = m.search(None, "UNSEEN")
        return len(data[0].split())
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


# ================================================================ 2) MODALITÀ FOCUS / POMODORO
FOCUS: dict = {}
DISTRACTIONS = [a.strip() for a in config.env("FOCUS_DISTRACTIONS", "discord,whatsapp,steam,telegram,instagram,tiktok").split(",") if a.strip()]


def focus_start(minutes: int = 25, break_minutes: int = 5, cycles: int = 4, music: bool = False, block: bool = False) -> str:
    minutes, break_minutes, cycles = max(1, int(minutes)), max(1, int(break_minutes)), max(1, min(12, int(cycles)))
    FOCUS.clear()
    FOCUS.update(phase="focus", cycle=1, cycles=cycles, minutes=minutes, brk=break_minutes,
                 ends=time.time() + minutes * 60, started=time.time())
    extra = []
    if block:
        closed = [a for a in DISTRACTIONS if not str(tools.run_tool("close_app", {"name": a})).startswith("ERRORE")]
        extra.append(f"Ho chiuso le distrazioni: {', '.join(closed)}." if closed else "Nessuna app di distrazione aperta.")
    if music:
        tools.run_tool("youtube", {"query": "lofi hip hop radio beats to relax study", "play": True})
        extra.append("Musica di concentrazione avviata.")
    plan = f"{cycles} {'blocco' if cycles == 1 else 'blocchi'} da {_min(minutes)} con pause di {_min(break_minutes)}"
    return f"Modalità focus attiva: {plan}. Il primo blocco finisce alle {dt.datetime.fromtimestamp(FOCUS['ends']):%H:%M}. " + " ".join(extra)


def focus_stop() -> str:
    if not FOCUS:
        return "Non c'è nessuna sessione focus attiva."
    done = int((time.time() - FOCUS["started"]) / 60)
    FOCUS.clear()
    return f"Sessione focus terminata dopo {done} minuti."


def focus_status_text() -> str:
    if not FOCUS:
        return "nessuna sessione focus"
    left = max(0, int(FOCUS["ends"] - time.time()))
    what = "di concentrazione" if FOCUS["phase"] == "focus" else "di pausa"
    return f"blocco {FOCUS['cycle']} di {FOCUS['cycles']}: mancano {left // 60} minuti e {left % 60} secondi {what}"


def focus_brief() -> dict | None:
    """Per l'interfaccia (contatore in alto)."""
    if not FOCUS:
        return None
    return {"phase": FOCUS["phase"], "left": max(0, int(FOCUS["ends"] - time.time())), "cycle": FOCUS["cycle"], "cycles": FOCUS["cycles"]}


def focus_tick() -> list[str]:
    """Chiamata dal server ogni pochi secondi: restituisce gli annunci da fare quando cambia fase."""
    if not FOCUS or time.time() < FOCUS["ends"]:
        return []
    if FOCUS["phase"] == "focus":
        if FOCUS["cycle"] >= FOCUS["cycles"]:
            n = FOCUS["cycles"]
            FOCUS.clear()
            return [f"Ultimo blocco completato: {n} su {n}. Ottimo lavoro, signore. Sessione focus conclusa, si meriti una pausa vera."]
        FOCUS.update(phase="break", ends=time.time() + FOCUS["brk"] * 60)
        return [f"Fine del blocco {FOCUS['cycle']}. Pausa di {_min(FOCUS['brk'])}: si alzi, beva un bicchiere d'acqua, riposi gli occhi."]
    FOCUS.update(phase="focus", cycle=FOCUS["cycle"] + 1, ends=time.time() + FOCUS["minutes"] * 60)
    return [f"Pausa finita. Blocco {FOCUS['cycle']} di {FOCUS['cycles']}: {_min(FOCUS['minutes'])} di concentrazione, si parte."]


@tool("focus_mode", "Modalità FOCUS / pomodoro: blocchi di lavoro concentrato con pause, avvisi a voce. action=start|stop|status. "
      "block=true chiude le app che distraggono (Discord, WhatsApp, Steam…), music=true avvia musica lofi di concentrazione.",
      {"action": {"type": "string", "enum": ["start", "stop", "status"]}, "minutes": {"type": "integer", "default": 25},
       "break_minutes": {"type": "integer", "default": 5}, "cycles": {"type": "integer", "default": 4},
       "music": {"type": "boolean"}, "block": {"type": "boolean"}}, ["action"])
def focus_mode(action: str, minutes: int = 25, break_minutes: int = 5, cycles: int = 4, music: bool = False, block: bool = False):
    if action == "start":
        return focus_start(minutes, break_minutes, cycles, music, block)
    if action == "stop":
        return focus_stop()
    return focus_status_text()


# ================================================================ 3) APPUNTI (CLIPBOARD)
def clipboard_get() -> str:
    if IS_WIN:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                           capture_output=True, text=True, encoding="utf-8", timeout=10, creationflags=NO_WINDOW)
        return (r.stdout or "").strip()
    for cmd in (["pbpaste"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "-b"]):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
        except (FileNotFoundError, subprocess.SubprocessError):
            continue
    return ""


def clipboard_set(text: str) -> None:
    if IS_WIN:
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                       input=text, text=True, encoding="utf-8", timeout=10, creationflags=NO_WINDOW)
        return
    for cmd in (["pbcopy"], ["xclip", "-selection", "clipboard"]):
        try:
            subprocess.run(cmd, input=text, text=True, timeout=5)
            return
        except FileNotFoundError:
            continue


@tool("read_clipboard", "Legge il testo copiato negli APPUNTI dell'utente (Ctrl+C). Usalo per 'leggi gli appunti', 'riassumi/traduci/"
      "correggi quello che ho copiato', 'cosa c'è negli appunti'.")
def read_clipboard():
    txt = clipboard_get()
    return txt[:8000] if txt else "Gli appunti sono vuoti (o contengono un'immagine)."


@tool("write_clipboard", "Copia un testo negli APPUNTI dell'utente, pronto da incollare con Ctrl+V (es. una traduzione, una risposta, un testo corretto).",
      {"text": {"type": "string"}}, ["text"])
def write_clipboard(text: str):
    clipboard_set(text)
    return "Copiato negli appunti: può incollarlo con Ctrl+V."


# ================================================================ 4) RICERCA FILE
def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _user_dirs() -> list[Path]:
    h = Path.home()
    names = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive", "Scrivania", "Documenti", "Immagini", "Musica"]
    return [h / n for n in names if (h / n).exists()]


@tool("search_files", "Cerca file e cartelle sul PC per nome (Desktop, Documenti, Download, Immagini, Musica, Video, OneDrive). "
      "Restituisce i percorsi: poi puoi aprirne uno con open_file. Utile per 'trovami il file…', 'dov'è la fattura…'.",
      {"query": {"type": "string", "description": "Parte del nome, es. 'fattura luce' o 'cv'"},
       "extension": {"type": "string", "description": "Opzionale, es. pdf, docx, jpg"}}, ["query"])
def search_files(query: str, extension: str | None = None):
    words = [_fold(w) for w in query.split() if w.strip()]
    ext = ("." + extension.lower().lstrip(".")) if extension else None
    found, scanned, t0 = [], 0, time.time()
    skip = {"node_modules", ".git", "appdata", "$recycle.bin", ".venv", "__pycache__"}
    for root in _user_dirs():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if _fold(d) not in skip and not d.startswith(".")]
            for name in filenames + dirnames:
                scanned += 1
                f = _fold(name)
                if all(w in f for w in words) and (not ext or f.endswith(ext)):
                    p = Path(dirpath) / name
                    try:
                        mt = p.stat().st_mtime
                    except OSError:
                        mt = 0
                    found.append((mt, str(p)))
            if time.time() - t0 > 8 or scanned > 250000:
                break
    found.sort(reverse=True)
    if not found:
        return f"Nessun file trovato con '{query}'."
    return [{"percorso": p, "modificato": dt.datetime.fromtimestamp(m).strftime("%d/%m/%Y %H:%M")} for m, p in found[:15]]


@tool("open_file", "Apre un file o una cartella con il programma predefinito, dato il percorso completo (da search_files).",
      {"path": {"type": "string"}}, ["path"])
def open_file(path: str):
    p = Path(os.path.expanduser(path))
    if not p.exists():
        return "ERRORE: il percorso non esiste."
    if IS_WIN:
        os.startfile(p)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open" if platform.system() == "Linux" else "open", str(p)])
    return f"Aperto {p.name}."


# ================================================================ 5) DETTATURA
@tool("dictate", "DETTATURA: scrive un testo nella finestra/app che c'è sotto Jarvis, dove si trova il cursore (documento, chat, "
      "campo di ricerca…). Usalo per 'scrivi qui…', 'detta…', 'scrivi nella finestra…'. Jarvis si riduce a icona per farlo.",
      {"text": {"type": "string"}, "enter": {"type": "boolean", "description": "true per premere Invio alla fine"}}, ["text"])
def dictate(text: str, enter: bool = False):
    if not IS_WIN:
        return "ERRORE: la dettatura è disponibile su Windows."
    import vision
    import winkeys
    vision.hide_jarvis()
    time.sleep(.3)
    winkeys.type_text(text, delay=.006)
    if enter:
        winkeys.press("enter")
    return "Scritto."
