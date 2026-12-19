"""Gli strumenti di J.A.R.V.I.S.

Per aggiungere una capacità nuova basta scrivere una funzione e decorarla con @tool:
il cervello la vedrà automaticamente e saprà quando usarla.
"""
from __future__ import annotations

import ast
import copy
import datetime as dt
import email
import imaplib
import io
import json
import math
import operator
import os
import platform
import re
import smtplib
import subprocess
import threading
import time
import uuid
import webbrowser
from email.header import decode_header, make_header
from email.mime.text import MIMEText
from pathlib import Path

import httpx
import psutil

import config

TOOLS: dict[str, dict] = {}
ui_event = None  # impostato dal server: manda comandi all'interfaccia (es. stand-by)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def tool(name: str, description: str, params: dict | None = None, required: list | None = None):
    def deco(fn):
        TOOLS[name] = {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": params or {}, "required": required or []},
            "fn": fn,
        }
        return fn
    return deco


# Tempo massimo per ogni strumento: se non risponde, Jarvis avvisa e va avanti invece di restare bloccato.
TOOL_TIMEOUTS = {"screen_action": 120, "watch_video": 160, "close_ads": 15, "open_search_results": 25, "open_search_result": 15, "look_at_screen": 45, "daily_report": 30, "search_files": 20, "fetch_webpage": 20,
                 "send_message": 30, "steam_play": 30, "steam_open": 30, "open_app": 20, "read_emails": 25, "search_emails": 25,
                 "read_email": 20, "send_email": 25, "reply_email": 25, "calendar_events": 20, "dictate": 40, "focus_mode": 20,
                 "run_shell": 60, "web_search": 15, "youtube": 15}
_pool = None

# Contesto recente: ultima app, file, contatto, sito… (per capire "chiudila", "riaprilo", "mandalo di nuovo")
CTX: dict[str, tuple[str, float]] = {}


def _note_context(name: str, args: dict, out: str):
    if out.startswith("ERRORE"):
        return
    now = time.time()
    a = args or {}
    if name in ("open_app",) and a.get("name"):
        CTX["app"] = (a["name"], now)
    elif name == "steam_play" and (a.get("game") or a.get("name")):
        CTX["app"] = (a.get("game") or a.get("name"), now)
    elif name == "close_app" and CTX.get("app") and CTX["app"][0].lower() == str(a.get("name", "")).lower():
        CTX["closed_app"] = CTX.pop("app")
    elif name == "open_file" and (a.get("path") or a.get("name")):
        CTX["file"] = (a.get("path") or a.get("name"), now)
    elif name == "send_message" and a.get("contact"):
        CTX["contact"] = (f"{a['contact']} su {a.get('app', '')}".strip(), now)
    elif name in ("send_email", "reply_email") and a.get("to"):
        CTX["contact"] = (f"{a['to']} via email", now)
    elif name == "youtube" and a.get("query"):
        CTX["site"] = (f"YouTube: {a['query']}", now)
    elif name == "open_url" and a.get("url"):
        CTX["site"] = (a["url"], now)
    elif name in ("browser_search", "web_search") and a.get("query"):
        CTX["search"] = (a["query"], now)
    if name in ("open_chat", "send_message", "learn_contact") and a.get("contact"):
        OPEN_CHAT[str(a.get("app") or "whatsapp").lower().strip()] = (str(a["contact"]), now)


OPEN_CHAT: dict[str, tuple[str, float]] = {}    # app -> (contatto della chat aperta per ultima, quando)


def context_text() -> str:
    labels = {"app": "ultima app aperta", "closed_app": "ultima app chiusa", "file": "ultimo file", "contact": "ultimo contatto",
              "site": "ultimo sito/video", "search": "ultima ricerca"}
    now = time.time()
    return "; ".join(f"{labels[k]}: {v}" for k, (v, t) in CTX.items() if now - t < 3600)


def run_tool(name: str, args: dict | None) -> str:
    global _pool
    t = TOOLS.get(name)
    if not t:
        return f"ERRORE: strumento '{name}' inesistente."
    if _pool is None:
        from concurrent.futures import ThreadPoolExecutor
        _pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")
    fut = _pool.submit(t["fn"], **(args or {}))
    limit = TOOL_TIMEOUTS.get(name, 15)
    try:
        out = fut.result(timeout=limit)
    except TimeoutError:
        return (f"ERRORE: lo strumento {name} non ha risposto entro {limit} secondi (forse sta ancora lavorando "
                "in background). Avvisa l'utente in una frase e prosegui.")
    except Exception as e:  # noqa: BLE001
        return f"ERRORE durante {name}: {type(e).__name__}: {e}"
    if not isinstance(out, str):
        out = json.dumps(out, ensure_ascii=False, default=str)
    _note_context(name, args or {}, out)
    if name in NAV_TOOLS and not out.startswith("ERRORE"):
        auto_background()
    return out[:8000]


NAV_TOOLS = {"open_app", "open_url", "browser_search", "youtube", "steam_play", "steam_open", "open_file", "open_folder"}


def auto_background():
    """Dopo aver aperto un'app o un sito, Jarvis si fa da parte: si riduce a icona e resta il Mini Jarvis nell'angolo."""
    try:
        import settings
        if not settings.get("info", "auto_background"):
            return
        import pc
        threading.Timer(0.6, pc.jarvis_window, ["minimize"]).start()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- archivio JSON
class Store:
    def __init__(self, path: Path, default):
        self.path, self.default, self.lock = path, default, threading.RLock()

    def load(self):
        with self.lock:
            try:
                return json.loads(self.path.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                return copy.deepcopy(self.default)

    def save(self, data):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
            tmp.replace(self.path)


memory = Store(config.DATA / "memory.json", {"facts": []})
reminders = Store(config.DATA / "reminders.json", {"items": []})


# ---------------------------------------------------------------- tempo e sistema
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]


def now_text() -> str:
    n = dt.datetime.now()
    return f"{GIORNI[n.weekday()]} {n.day} {MESI[n.month - 1]} {n.year}, ore {n:%H:%M}"


@tool("get_datetime", "Restituisce data, giorno della settimana e ora attuali.")
def get_datetime():
    return now_text()


def quick_stats() -> dict:
    """Statistiche leggere per l'HUD (chiamata ogni 2 secondi)."""
    b = psutil.sensors_battery()
    vm = psutil.virtual_memory()
    du = psutil.disk_usage(os.path.abspath(os.sep))
    return {
        "cpu": psutil.cpu_percent(interval=None),
        "ram": vm.percent,
        "disk": du.percent,
        "battery": None if b is None else {
            "percent": round(b.percent),
            "plugged": bool(b.power_plugged),
            "secsleft": b.secsleft if isinstance(b.secsleft, int) and b.secsleft > 0 else None,
        },
        "uptime": int(time.time() - psutil.boot_time()),
        "os": f"{platform.system()} {platform.release()}",
    }


@tool("system_status", "Stato del computer: batteria (percentuale, in carica, autonomia), CPU, RAM, disco, uptime, sistema operativo.")
def system_status():
    s = quick_stats()
    s["cpu"] = psutil.cpu_percent(interval=0.4)
    vm = psutil.virtual_memory()
    s["ram_usata_gb"] = round(vm.used / 1e9, 1)
    s["ram_totale_gb"] = round(vm.total / 1e9, 1)
    s["uptime_ore"] = round(s.pop("uptime") / 3600, 1)
    if s["battery"] and s["battery"]["secsleft"]:
        s["battery"]["autonomia_min"] = s["battery"].pop("secsleft") // 60
    top = sorted(psutil.process_iter(["name", "cpu_percent", "memory_percent"]),
                 key=lambda p: p.info.get("memory_percent") or 0, reverse=True)[:5]
    s["processi_piu_pesanti"] = [p.info["name"] for p in top]
    return s


# ---------------------------------------------------------------- matematica
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {k: getattr(math, k) for k in ("sqrt", "sin", "cos", "tan", "log", "log10", "exp", "floor", "ceil", "radians", "degrees")}
_FUNCS.update(abs=abs, round=round, min=min, max=max, pi=math.pi, e=math.e)


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _FUNCS:
        return _FUNCS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("espressione non consentita")


@tool("calculate", "Calcola con precisione un'espressione matematica (es. '(1250*0.22)+sqrt(16)').",
      {"expression": {"type": "string"}}, ["expression"])
def calculate(expression: str):
    return str(_eval(ast.parse(expression.replace("^", "**").replace(",", "."), mode="eval").body))


# ---------------------------------------------------------------- meteo
METEO = {0: "sereno", 1: "prevalentemente sereno", 2: "parzialmente nuvoloso", 3: "coperto", 45: "nebbia", 48: "nebbia gelata",
         51: "pioviggine leggera", 53: "pioviggine", 55: "pioviggine intensa", 61: "pioggia leggera", 63: "pioggia",
         65: "pioggia forte", 71: "neve leggera", 73: "neve", 75: "neve forte", 80: "rovesci", 81: "rovesci forti",
         82: "rovesci violenti", 95: "temporale", 96: "temporale con grandine", 99: "temporale forte con grandine"}


@tool("get_weather", "Meteo attuale e previsioni dei prossimi 3 giorni per una città (predefinita: la città dell'utente).",
      {"city": {"type": "string", "description": "Nome della città"}})
def get_weather(city: str | None = None):
    import settings
    city = city or settings.get("info", "city")
    with httpx.Client(timeout=12) as c:
        g = c.get("https://geocoding-api.open-meteo.com/v1/search",
                  params={"name": city, "count": 1, "language": "it"}).json()
        if not g.get("results"):
            return f"Città '{city}' non trovata."
        p = g["results"][0]
        w = c.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto", "forecast_days": 3,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        }).json()
    cur, d = w["current"], w["daily"]
    return {
        "luogo": f"{p['name']}, {p.get('country', '')}",
        "ora": {"temperatura": cur["temperature_2m"], "percepita": cur["apparent_temperature"],
                "umidita": cur["relative_humidity_2m"], "vento_kmh": cur["wind_speed_10m"],
                "cielo": METEO.get(cur["weather_code"], "variabile")},
        "prossimi_giorni": [{"data": d["time"][i], "cielo": METEO.get(d["weather_code"][i], "variabile"),
                             "min": d["temperature_2m_min"][i], "max": d["temperature_2m_max"][i],
                             "prob_pioggia": d["precipitation_probability_max"][i]} for i in range(len(d["time"]))],
    }


# ---------------------------------------------------------------- web
@tool("web_search", "Cerca sul web informazioni aggiornate (notizie, fatti, prezzi, risultati...). Restituisce titoli, link ed estratti.",
      {"query": {"type": "string"}, "max_results": {"type": "integer", "default": 5}}, ["query"])
def web_search(query: str, max_results: int = 5):
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS
    res = DDGS().text(query, max_results=max_results, region="it-it")
    return [{"titolo": r.get("title"), "url": r.get("href"), "estratto": r.get("body")} for r in res]


@tool("fetch_webpage", "Legge il testo di una pagina web dato l'URL (per approfondire un risultato di ricerca).",
      {"url": {"type": "string"}}, ["url"])
def fetch_webpage(url: str):
    from bs4 import BeautifulSoup
    r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 Jarvis"})
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        t.decompose()
    text = re.sub(r"\n\s*\n+", "\n", soup.get_text("\n")).strip()
    return text[:7000]


# ---------------------------------------------------------------- browser e siti
BROWSER_PATHS = {
    "firefox": [r"%ProgramFiles%\Mozilla Firefox\firefox.exe", r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
                r"%LocalAppData%\Mozilla Firefox\firefox.exe"],
    "chrome": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
               r"%LocalAppData%\Google\Chrome\Application\chrome.exe"],
    "edge": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"],
    "brave": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
              r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"],
    "opera": [r"%LocalAppData%\Programs\Opera\opera.exe", r"%LocalAppData%\Programs\Opera GX\opera.exe"],
}
MAC_NAMES = {"firefox": "Firefox", "chrome": "Google Chrome", "edge": "Microsoft Edge", "brave": "Brave Browser", "opera": "Opera"}
LINUX_CMDS = {"firefox": ["firefox"], "chrome": ["google-chrome", "google-chrome-stable", "chromium"],
              "edge": ["microsoft-edge"], "brave": ["brave-browser"], "opera": ["opera"]}


BLANK_TABS = {"nuova scheda", "new tab", "mozilla firefox", "google chrome", "microsoft edge", "", "pagina iniziale", "home"}


def _reuse_blank_tab(url: str) -> bool:
    """Se davanti c'è un browser su una scheda VUOTA, apro lì invece di creare un'altra scheda (niente schede in più)."""
    try:
        import webnav
        import winkeys
        h = winkeys.user_window()
        if not h or not winkeys.is_browser(h) or webnav.page_title(h).strip().lower() not in BLANK_TABS:
            return False
        if not winkeys.force_foreground(h):
            return False
        winkeys.hotkey("ctrl+l")
        time.sleep(0.15)
        winkeys.type_text(url)
        time.sleep(0.1)
        winkeys.press("enter")
        return True
    except Exception:  # noqa: BLE001
        return False


def open_in_browser(url: str) -> str:
    """Apre un indirizzo nel browser scelto nel menu PERSONALIZZA (predefinito: Firefox)."""
    import shutil
    import settings
    choice = settings.get("info", "browser")
    system = platform.system()
    if system == "Windows" and _reuse_blank_tab(url):
        return f"{choice or 'browser'} (nella scheda vuota)"
    if choice in BROWSER_PATHS:
        if system == "Windows":
            exe = next((p for p in (os.path.expandvars(x) for x in BROWSER_PATHS[choice]) if os.path.exists(p)), None)
            if exe:
                subprocess.Popen([exe, "-new-tab", url] if choice == "firefox" else [exe, url], creationflags=NO_WINDOW)
                return choice
        elif system == "Darwin":
            if subprocess.run(["open", "-a", MAC_NAMES[choice], url]).returncode == 0:
                return choice
        else:
            exe = next((shutil.which(c) for c in LINUX_CMDS[choice] if shutil.which(c)), None)
            if exe:
                subprocess.Popen([exe, url], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return choice
    webbrowser.open(url)
    return "browser predefinito"


@tool("open_url", "Apre un sito nel browser dell'utente (Firefox). Es.: 'apri youtube' -> youtube.com, 'apri netflix' -> netflix.com, "
      "'apri gmail' -> mail.google.com. Per cercare qualcosa usa browser_search o youtube.",
      {"url": {"type": "string", "description": "Indirizzo o nome del sito, es. youtube.com"}}, ["url"])
def open_url(url: str):
    url = url.strip()
    if not re.match(r"^https?://", url):
        if "." not in url:
            url += ".com"
        url = "https://" + url
    used = open_in_browser(url)
    _browser_front_later()
    return f"Aperto {url} in {used}."


def _browser_front_later(wait: float = 8.0):
    """Dopo aver aperto un sito porta il browser DAVVERO in primo piano (davanti al HUD di Jarvis e a tutto il resto)."""
    if platform.system() != "Windows":
        return
    import settings
    name = settings.get("info", "browser") or "firefox"

    def job():
        import winkeys
        end = time.time() + wait
        time.sleep(0.6)
        while time.time() < end:
            h = winkeys.find_app_window(name) or winkeys.find_app_window("firefox")
            if h:
                time.sleep(0.3)                       # lascia aprire la scheda
                for _ in range(3):
                    winkeys.force_foreground(h)
                    time.sleep(0.35)
                    if winkeys.user32.GetForegroundWindow() == h:
                        return
            time.sleep(0.3)
    threading.Thread(target=job, daemon=True).start()


SEARCH_SITES = {
    "google": "https://www.google.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "immagini": "https://www.google.com/search?tbm=isch&q={q}",
    "maps": "https://www.google.com/maps/search/{q}",
    "wikipedia": "https://it.wikipedia.org/w/index.php?search={q}",
    "amazon": "https://www.amazon.it/s?k={q}",
    "ebay": "https://www.ebay.it/sch/i.html?_nkw={q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "twitch": "https://www.twitch.tv/search?term={q}",
    "notizie": "https://news.google.com/search?q={q}&hl=it&gl=IT&ceid=IT:it",
    "traduttore": "https://translate.google.com/?sl=auto&tl=it&text={q}",
    "github": "https://github.com/search?q={q}",
}


@tool("browser_search", "Fa una ricerca dentro un sito e apre i risultati nel browser dell'utente, così li vede sullo schermo. "
      "Siti: google, youtube, immagini, maps, wikipedia, amazon, ebay, spotify, twitch, notizie, traduttore, github.",
      {"query": {"type": "string"}, "site": {"type": "string", "enum": list(SEARCH_SITES), "default": "google"}}, ["query"])
def browser_search(query: str, site: str = "google"):
    from urllib.parse import quote_plus
    url = SEARCH_SITES.get(site, SEARCH_SITES["google"]).format(q=quote_plus(query))
    used = open_in_browser(url)
    return f"Aperta la ricerca di '{query}' su {site} in {used}."


def _youtube_first(query: str):
    """Trova il primo video dei risultati di YouTube (senza chiavi API)."""
    r = httpx.get("https://www.youtube.com/results", params={"search_query": query, "hl": "it", "gl": "IT"},
                  headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
                           "Accept-Language": "it-IT,it;q=0.9"},
                  cookies={"CONSENT": "YES+cb", "SOCS": "CAI"}, timeout=15, follow_redirects=True)
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,3000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', r.text, re.S)
    if m:
        return m.group(1), json.loads(f'"{m.group(2)}"')
    m = re.search(r'"videoId":"([\w-]{11})"', r.text)
    return (m.group(1), None) if m else (None, None)


@tool("youtube", "YouTube nel browser dell'utente. play=true fa PARTIRE SUBITO il primo video (per 'metti', 'riproduci', "
      "'fammi sentire', 'fai partire' una canzone o un video). play=false apre solo l'elenco dei risultati (per 'cercami', "
      "'fammi vedere dei video di'). Se l'utente ha appena aperto YouTube e poi chiede di cercare qualcosa, usa questo strumento.",
      {"query": {"type": "string", "description": "Cosa cercare, es. 'Ultimo Pianeti' o 'canzoni anni 80'"},
       "play": {"type": "boolean", "description": "true = riproduci subito il primo risultato"}}, ["query"])
def youtube(query: str, play: bool = False):
    from urllib.parse import quote_plus
    if play:
        try:
            vid, title = _youtube_first(query)
        except Exception:  # noqa: BLE001
            vid, title = None, None
        if vid:
            used = open_in_browser(f"https://www.youtube.com/watch?v={vid}")
            return f"In riproduzione su YouTube ({used}): {title or query}."
    used = open_in_browser(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
    return f"Aperti i risultati di YouTube per '{query}' in {used}."


# ---------------------------------------------------------------- app del computer
APP_ALIASES = {"vscode": "visual studio code", "vs code": "visual studio code", "esplora risorse": "esplora file",
               "explorer": "esplora file", "impostazioni di windows": "impostazioni", "calcolatore": "calcolatrice",
               "blocco note": "blocco note", "notepad": "blocco note", "browser": "microsoft edge", "edge": "microsoft edge",
               "chrome": "google chrome", "posta": "outlook", "terminale": "terminale", "prompt": "prompt dei comandi"}
_apps_cache: tuple[float, list] | None = None


def _windows_apps() -> list[tuple[str, str]]:
    """Tutte le app del menu Start (anche quelle del Microsoft Store come WhatsApp, Spotify, Netflix…)."""
    global _apps_cache
    if _apps_cache and time.time() - _apps_cache[0] < 600:
        return _apps_cache[1]
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                       capture_output=True, text=True, encoding="utf-8", timeout=30, creationflags=NO_WINDOW)
    data = json.loads(r.stdout or "[]")
    if isinstance(data, dict):
        data = [data]
    apps = [(a["Name"], a["AppID"]) for a in data if a.get("Name") and a.get("AppID")]
    _apps_cache = (time.time(), apps)
    return apps


def _match_app(name: str, apps: list[tuple[str, str]]):
    import difflib
    n = APP_ALIASES.get(name.lower().strip(), name.lower().strip())
    low = [(a[0].lower(), a) for a in apps]
    for ln, a in low:
        if ln == n:
            return a, []
    # niente corrispondenze "a pezzetti": «Tea» NON deve aprire TeamViewer (è successo davvero)
    def word_start(ln):   # una parola del nome inizia con la richiesta e ne copre almeno metà («spoti» → Spotify)
        return any(w.startswith(n) and len(n) / len(w) >= 0.5 for w in re.split(r"[\s\-_.]+", ln) if w)
    good = [a for ln, a in low if len(n) >= 4 and word_start(ln)]
    good = good or [a for ln, a in low if ln.split()[0] == n]          # prima parola identica (es. «steam»)
    if good:
        return min(good, key=lambda a: len(a[0])), []
    close = difflib.get_close_matches(n, [ln for ln, _ in low], n=3, cutoff=0.55)
    if close and len(n) >= 5 and difflib.SequenceMatcher(None, n, close[0]).ratio() > 0.82:
        return next(a for ln, a in low if ln == close[0]), []
    return None, [next(a[0] for ln, a in low if ln == c) for c in close]


@tool("open_app", "Apre DAVVERO un'applicazione installata sul computer (es. 'WhatsApp', 'Spotify', 'Calcolatrice', 'Steam', "
      "'Visual Studio Code'). Usalo SEMPRE quando l'utente chiede di aprire/avviare un programma. "
      "Per i SITI (YouTube, Netflix, Gmail, Instagram…) usa invece open_url.",
      {"name": {"type": "string", "description": "Nome dell'app come appare nel menu Start"}}, ["name"])
def open_app(name: str):
    system = platform.system()
    if system == "Windows":
        import steam
        if name.lower().strip() in ("steam", "steam client"):
            return steam.ensure_steam()
        app, suggestions = _match_app(name, _windows_apps())
        if not app or app[1].startswith("steam://"):
            g, _ = steam.match_game(name)
            if g:
                return steam.steam_play(g["name"])
        if not app:
            hint = f" Forse intendeva: {', '.join(suggestions)}." if suggestions else ""
            return f"ERRORE: nessuna app chiamata '{name}' è installata su questo PC.{hint}"
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app[1]}"], creationflags=NO_WINDOW)
        _bring_front_later(app[0], name)
        return f"Aperta l'app {app[0]} in primo piano."
    if system == "Darwin":
        r = subprocess.run(["open", "-a", name], capture_output=True, text=True)
        if r.returncode:
            return f"ERRORE: non trovo l'app '{name}': {r.stderr.strip()}"
        return f"Aperta l'app {name}."
    try:
        subprocess.Popen([name.lower().replace(" ", "-")], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        r = subprocess.run(["gtk-launch", name], capture_output=True, text=True)
        if r.returncode:
            return f"ERRORE: non trovo l'app '{name}'."
    return f"Aperta l'app {name}."


def _bring_front_later(*names: str, wait: float = 9.0):
    """Dopo l'apertura porta DAVVERO l'app in primo piano (anche se era già aperta, ridotta a icona o dietro ad altre finestre).
    Gira in background così la risposta resta istantanea."""
    def job():
        import winkeys
        end = time.time() + wait
        time.sleep(0.5)
        while time.time() < end:
            for n in names:
                h = winkeys.find_app_window(n) if n else None
                if h:
                    time.sleep(0.25)                  # lascia finire l'animazione di apertura
                    winkeys.show_window(h)
                    time.sleep(0.4)
                    if winkeys.user32.GetForegroundWindow() != h:   # secondo tentativo (Windows a volte blocca il primo)
                        winkeys.show_window(h)
                    return
            time.sleep(0.3)
    threading.Thread(target=job, daemon=True).start()


@tool("close_app", "Chiude un'applicazione aperta (es. 'WhatsApp', 'Spotify'). Se è un programma dove l'utente potrebbe avere "
      "lavoro non salvato (Word, Excel, editor…) chiedi prima conferma.",
      {"name": {"type": "string"}}, ["name"])
def close_app(name: str):
    n = re.sub(r"[^a-z0-9]", "", APP_ALIASES.get(name.lower().strip(), name.lower()))
    if len(n) < 3 or n in ("explorer", "esplorafile", "windows", "system"):
        return "ERRORE: nome non valido o app di sistema che non posso chiudere."
    me = os.getpid()
    # il nome del programma deve INIZIARE con quello richiesto (prima: «tea» chiudeva anche Steam e TeamViewer)
    def exe(p):
        return re.sub(r"[^a-z0-9]", "", (p.info["name"] or "").lower().removesuffix(".exe"))
    procs = [p for p in psutil.process_iter(["name", "pid"])
             if p.info["pid"] != me and not (p.info["name"] or "").lower().startswith(("python", "jarvis"))]
    victims = [p for p in procs if exe(p) == n] or [p for p in procs if exe(p).startswith(n) and len(n) >= 4]
    if len({exe(p) for p in victims}) > 2:
        return f"ERRORE: '{name}' corrisponde a più programmi diversi ({', '.join(sorted({exe(p) for p in victims})[:5])}): sii più preciso."
    if not victims:
        return f"ERRORE: '{name}' non risulta aperta."
    for p in victims:
        try:
            p.terminate()
        except psutil.Error:
            pass
    return f"Chiusa {name} ({len(victims)} processi)."


@tool("list_apps", "Elenca le app installate che contengono un certo testo nel nome (utile se open_app non trova l'app).",
      {"filter": {"type": "string"}})
def list_apps(filter: str = ""):  # noqa: A002
    if platform.system() != "Windows":
        return "Disponibile solo su Windows."
    f = filter.lower()
    return sorted({a[0] for a in _windows_apps() if f in a[0].lower()})[:60] or "Nessuna app trovata."


# ---------------------------------------------------------------- messaggi nelle app (WhatsApp, Discord…)
contacts = Store(config.DATA / "contacts.json", {"contacts": {}})

# Come si cerca una chat in ogni app: (titolo della finestra, tasti per aprire la ricerca)
MESSAGE_APPS = {
    "whatsapp": ("WhatsApp", ("ctrl", "f")),
    "discord": ("Discord", ("ctrl", "k")),
    "slack": ("Slack", ("ctrl", "k")),
    "telegram": ("Telegram", ("ctrl", "f")),
    "teams": ("Teams", ("ctrl", "e")),
    "messenger": ("Messenger", ("ctrl", "k")),
}


@tool("save_contact", "Salva il numero di telefono di un contatto (serve per WhatsApp: con il numero l'invio è sicuro al 100%).",
      {"name": {"type": "string"}, "phone": {"type": "string", "description": "Numero con prefisso, es. +39 333 1234567"}},
      ["name", "phone"])
def save_contact(name: str, phone: str):
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 8:
        return "ERRORE: numero non valido."
    if len(digits) == 10 and digits.startswith("3"):
        digits = "39" + digits  # cellulare italiano senza prefisso
    c = contacts.load()
    c["contacts"][name.strip().lower()] = {"name": name.strip(), "phone": digits}
    contacts.save(c)
    return f"Salvato {name}: +{digits}."


def _phone_for(contact: str):
    if re.fullmatch(r"[+\d\s-]{8,}", contact.strip()):
        d = re.sub(r"\D", "", contact)
        return "39" + d if len(d) == 10 and d.startswith("3") else d
    c = contacts.load()["contacts"].get(contact.strip().lower())
    return c["phone"] if c else None


COMPOSER_NAMES = ("scrivi un messaggio", "type a message", "messaggio", "message", "scrivi", "invia un messaggio")


def _header_shows(title: str, contact: str) -> bool | None:
    """Controllo ISTANTANEO (UI Automation) che la chat aperta sia proprio quella: il nome nell'intestazione in alto.
    True = sì · False = è aperta un'altra chat · None = non riesco a leggerlo (allora decide la vista)."""
    import vision
    import winkeys
    h = winkeys.find_window(title)
    if not h:
        return None
    wl, wt, wr, wb = _win_rect(h)
    top = wt + 0.13 * (wb - wt)
    # solo la fascia alta della finestra: così l'elenco delle chat non "consuma" la lettura prima dell'intestazione
    els = vision.ui_elements((wl, wt, wr, int(top) + 10), budget=2.0, limit=700)
    if not els:
        return None
    heads = [e for e in els if (e["rect"][1] + e["rect"][3]) // 2 < top and e["name"].strip()
             and (e["rect"][0] + e["rect"][2]) // 2 > wl + 0.12 * (wr - wl)]
    if any(vision._same_name(e["name"], contact) for e in heads):
        return True
    return False if heads else None


def _click_composer(title: str) -> bool:
    """Clicca il campo «Scrivi un messaggio» in basso, così il testo va SEMPRE nel posto giusto (mai nella ricerca)."""
    import vision
    import winkeys
    h = winkeys.find_window(title)
    if not h:
        return False
    wl, wt, wr, wb = _win_rect(h)
    best = None
    for e in vision.ui_elements((wl, wt, wr, wb), budget=1.2, limit=250):
        l, t, r, b = e["rect"]
        if (t + b) // 2 < wt + 0.7 * (wb - wt):
            continue
        nm = e["name"].strip().lower()
        score = (2 if any(n in nm for n in COMPOSER_NAMES) else 0) + (1 if e["type"] in ("EditControl", "DocumentControl") else 0)
        if score and (not best or score > best[0] or (score == best[0] and r - l > best[1]["rect"][2] - best[1]["rect"][0])):
            best = (score, e)
    if best:
        l, t, r, b = best[1]["rect"]
        winkeys.click((l + r) // 2, (t + b) // 2)
    else:                                    # ripiego: centro-basso della conversazione
        winkeys.click(int(wl + (wr - wl) * 0.62), int(wb - max(45, (wb - wt) * 0.04)))
    time.sleep(0.25)
    return True


def _plain(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def _chat_name(item: str) -> str:
    """Dal testo di una voce dell'elenco chat («Anna❤️ 20:30 0:03…») tengo solo il nome."""
    t = re.split(r"\s(?:\d{1,2}[:.]\d{2}|ieri|oggi|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica|\d{1,2}/\d{1,2})\b",
                 item, maxsplit=1, flags=re.I)[0]
    return t.strip()[:40]


def _resolve_contact(title: str, spoken: str) -> str:
    """Il nome detto a voce può arrivare storpiato («Ana» per «Anna❤️»): lo confronto con le chat visibili
    nell'app e con i contatti salvati, tollerando lettere sbagliate ed emoji, e restituisco il nome vero."""
    import difflib
    want = _plain(spoken)
    if not want:
        return spoken
    cands: dict[str, str] = {}
    try:
        for v in contacts.load()["contacts"].values():
            cands[_plain(v.get("name", ""))] = v.get("name", "")
    except Exception:  # noqa: BLE001
        pass
    try:
        import vision
        import winkeys
        h = winkeys.find_window(title) if title else None
        if h:
            wl, wt, wr, wb = _win_rect(h)
            for e in vision.ui_elements((wl, wt, wl + int((wr - wl) * 0.45), wb), budget=1.5, limit=400):
                if e["type"] in ("ListItemControl", "TextControl", "DataItemControl", "TreeItemControl", "ButtonControl"):
                    nm = _chat_name(e["name"])
                    if 2 <= len(nm) <= 40:
                        cands.setdefault(_plain(nm), nm)
    except Exception:  # noqa: BLE001
        pass
    if want in cands:
        return re.sub(r"[^\w .'-]", "", cands[want]).strip() or spoken
    scored = []
    nw = len(want.split())
    for pl, real in cands.items():
        if not pl:
            continue
        head = " ".join(pl.split()[:max(1, nw)])          # «Anna» vs «anna» anche se il nome vero è più lungo
        r = max(difflib.SequenceMatcher(None, want, pl).ratio(), difflib.SequenceMatcher(None, want, head).ratio())
        scored.append((r, real))
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 0.74 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05):
        return re.sub(r"[^\w .'-]", "", scored[0][1]).strip() or spoken
    return spoken


def _same_name_safe(a: str, b: str) -> bool:
    import vision
    return vision._same_name(a, b) or vision._same_name(b, a)


def _open_chat(app: str, contact: str) -> str:
    """Apre la chat ESATTA: cerca il nome, sceglie tra i risultati la voce che si chiama proprio così (UI Automation),
    poi controlla con la vista l'intestazione. Se qualcosa non torna, lascia lavorare l'agente schermo.
    Restituisce "OK…" oppure "ERRORE…"."""
    import vision
    import winkeys
    title, search_keys = MESSAGE_APPS[app]
    if not winkeys.find_window(title):
        r = open_app(app)
        if r.startswith("ERRORE"):
            return r
        time.sleep(4.0)
    if not winkeys.focus(title, 10):
        return f"ERRORE: non riesco a portare {title} in primo piano."
    real = _resolve_contact(title, contact)
    if real != contact:
        print(f"contatto: «{contact}» → «{real}»")
        contact = real
    head = _header_shows(title, contact)
    if head:                                 # la chat giusta è GIÀ aperta: niente ricerca
        return f"OK: chat «{contact}» già aperta su {title} (verificata)"
    last = OPEN_CHAT.get(app)
    if head is None and last and vision._same_name(last[0], contact) and time.time() - last[1] < 1800:
        return f"OK: chat «{contact}» già aperta su {title} (aperta da me poco fa)"
    winkeys.press("esc")
    time.sleep(0.2)
    winkeys.press(*search_keys)
    time.sleep(0.5)
    winkeys.press("ctrl", "a")
    winkeys.type_text(contact)
    time.sleep(1.6)  # tempo per far comparire i risultati
    pos = None
    for _ in range(3):
        pos = vision.find_chat_item(contact)
        if pos:
            break
        time.sleep(0.7)
    if pos:
        winkeys.click(*pos)
    else:
        winkeys.press("enter")
    time.sleep(1.2)
    if title.lower() not in winkeys.foreground_title().lower():
        return f"ERRORE: {title} non è più in primo piano."
    ok = _header_shows(title, contact)
    if ok is None:
        ok = vision.chat_is_open(title, contact)
    if ok is False:
        winkeys.press("esc")
        res = vision.act(f"Nell'app {title} apri la chat che si chiama ESATTAMENTE «{contact}» (non nomi simili): cercala "
                         "nella casella di ricerca e clicca il risultato giusto. Fai done quando l'intestazione della chat "
                         f"mostra «{contact}». Se il contatto non esiste, fail.")
        ok = _header_shows(title, contact)
        if ok is None:
            ok = vision.chat_is_open(title, contact)
        if not ok:
            return f"ERRORE: non trovo una chat che si chiami esattamente «{contact}» su {title}. ({res})"
    return f"OK: chat «{contact}» aperta su {title}" + (" (verificata)" if ok else " (non verificata: vista non disponibile)")


PHONE_RE = re.compile(r"\+\s?\d[\d\s\-]{7,16}\d")


def _win_rect(hwnd) -> tuple[int, int, int, int]:
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _read_phone_on_screen(contact: str, win: tuple[int, int, int, int], left_edge: int) -> str | None:
    """Legge il numero dal pannello «Info contatto»: prima UI Automation (istantaneo), poi la vista.
    left_edge = dove finisce l'elenco delle chat (i numeri a sinistra sono di altre chat e vanno ignorati)."""
    import vision
    for _ in range(3):                                   # il pannello può metterci un attimo ad aprirsi
        for e in vision.ui_elements(win, budget=2.0, limit=250):
            l, t, r, b = e["rect"]
            if (l + r) // 2 < left_edge:
                continue
            m = PHONE_RE.search(e["name"])
            if m:
                return m.group(0)
        time.sleep(0.6)
    try:
        _img, small, _k = vision._snap(win)
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=85)
        d = vision._parse_json(vision.ask_models(
            "", buf.getvalue(),
            f"Screenshot di WhatsApp con il pannello delle informazioni del contatto «{contact}». Leggi il SUO numero di telefono "
            "(con prefisso, es. +39 333 123 4567), non numeri dell'elenco chat a sinistra. "
            'Rispondi SOLO con JSON {"numero": "..."} oppure {"numero": ""} se non lo vedi.', json_mode=True))
        m = PHONE_RE.search(str(d.get("numero", "")))
        return m.group(0) if m else None
    except Exception as e:  # noqa: BLE001
        print("lettura numero con la vista non riuscita:", e)
        return None


INFO_NAMES = ("info contatto", "contact info", "info gruppo", "group info", "dati contatto")
MENU_NAMES = ("menu", "altre opzioni", "more options", "opzioni", "menu della chat")


def _find_el(win, pred, budget: float = 1.6):
    import vision
    best = None
    for e in vision.ui_elements(win, budget=budget, limit=250):
        if pred(e):
            l, t, r, b = e["rect"]
            if not best or (l + r) > (best["rect"][0] + best["rect"][2]):   # a parità, il più a destra
                best = e
    return best


def _center(e) -> tuple[int, int]:
    l, t, r, b = e["rect"]
    return (l + r) // 2, (t + b) // 2


def _open_contact_info(contact: str, win) -> tuple[bool, int]:
    """Apre «Info contatto» della chat aperta. 3 strade, dalla più veloce: nome in alto → menu ⋮ → agente.
    Restituisce (aperto?, bordo destro dell'elenco chat)."""
    import vision
    import winkeys
    wl, wt, wr, wb = win
    top = wt + 0.12 * (wb - wt)
    left_edge = wl + int(0.15 * (wr - wl))
    # 0) il menu è già aperto (come nello screenshot)? clicco subito «Info contatto»
    e = _find_el(win, lambda e: e["name"].strip().lower() in INFO_NAMES, 1.0)
    if e:
        winkeys.click(*_center(e))
        return True, left_edge
    # 1) il nome del contatto nell'intestazione in alto (la voce più a destra con quel nome, nella fascia alta)
    head = _find_el(win, lambda e: vision._same_name(e["name"], contact) and (e["rect"][1] + e["rect"][3]) // 2 < top)
    if head:
        left_edge = max(left_edge, head["rect"][0] - 60)
        winkeys.click(*_center(head))
        time.sleep(1.0)
        if _find_el(win, lambda e: PHONE_RE.search(e["name"]) and _center(e)[0] > left_edge, 1.2) \
                or _find_el(win, lambda e: e["name"].strip().lower() in INFO_NAMES, .8):
            return True, left_edge
    # 2) menu ⋮ in alto a destra → «Info contatto»
    menu = _find_el(win, lambda e: e["type"] in ("ButtonControl", "MenuItemControl") and e["name"].strip().lower() in MENU_NAMES
                    and _center(e)[1] < top and _center(e)[0] > wl + (wr - wl) // 2)
    if menu:
        winkeys.click(*_center(menu))
        time.sleep(0.7)
        e = _find_el(win, lambda e: e["name"].strip().lower() in INFO_NAMES, 1.2)
        if e:
            winkeys.click(*_center(e))
            return True, left_edge
        winkeys.press("esc")
    # 3) ultima risorsa: l'agente che guarda lo schermo
    vision.act(f"WhatsApp, chat «{contact}» aperta. Apri le informazioni del contatto: clicca il pulsante con i tre puntini "
               "in alto a destra e poi la voce «Info contatto» (oppure clicca il nome in alto). Fai done appena vedi il "
               "pannello con il numero di telefono.", max_steps=8, budget_s=40)
    return True, left_edge


@tool("learn_contact", "IMPARA il numero di un contatto WhatsApp guardando il PC: apre la sua chat, apre «Info contatto», "
      "legge il numero e lo salva. Da quel momento scrivergli o aprire la sua chat è istantaneo e sicuro. Usalo per "
      "'registra il contatto di Costa', 'salvati il numero di Marco', 'apri info contatto e salvalo', 'impara chi è Tea'.",
      {"contact": {"type": "string", "description": "Nome della chat come appare in WhatsApp"}}, ["contact"])
def learn_contact(contact: str):
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    contact = contact.strip()
    if PHONE_RE.fullmatch(contact) or re.fullmatch(r"[\d\s+-]{9,}", contact):
        return save_contact(contact, contact)
    known = _phone_for(contact)
    if known:
        return f"Conosco già {contact}: +{known}."
    import winkeys
    h = winkeys.find_window("WhatsApp")
    import vision
    already = False                       # chat già aperta davanti (come nello screenshot)? allora non la riapro
    if h and "whatsapp" in winkeys.foreground_title().lower():
        w0 = _win_rect(h)
        already = bool(_find_el(w0, lambda e: vision._same_name(e["name"], contact)
                                and _center(e)[1] < w0[1] + 0.12 * (w0[3] - w0[1]), 1.2))
    if not already:
        r = _open_chat("whatsapp", contact)
        if r.startswith("ERRORE"):
            return r
        h = winkeys.find_window("WhatsApp")
    if not h:
        return "ERRORE: non trovo la finestra di WhatsApp."
    win = _win_rect(h)
    _ok, left_edge = _open_contact_info(contact, win)
    time.sleep(1.0)
    phone = _read_phone_on_screen(contact, win, left_edge)
    winkeys.press("esc")
    if not phone:
        return (f"ERRORE: ho aperto le info di «{contact}» ma non vedo un numero (forse è un gruppo, o il numero è nascosto). "
                "Puoi dettarmelo tu: «il numero di " + contact + " è …».")
    out = save_contact(contact, phone)
    return out + " Da ora scrivergli è istantaneo."


@tool("open_chat", "Apre su WhatsApp/Discord/Telegram/Slack/Teams/Messenger la chat con un contatto o gruppo, scegliendo il nome "
      "ESATTO (non nomi simili). Usalo per 'apri la chat con Tea', 'vai sulla chat di Marco'.",
      {"app": {"type": "string", "enum": list(MESSAGE_APPS)}, "contact": {"type": "string"}}, ["app", "contact"])
def open_chat(app: str, contact: str):
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    app = app.lower().strip()
    if app not in MESSAGE_APPS:
        return f"ERRORE: app non supportata. Posso usare: {', '.join(MESSAGE_APPS)}."
    phone = _phone_for(contact) if app == "whatsapp" else None
    if phone:                                   # numero già imparato: apro la chat giusta direttamente, senza cercare
        import winkeys
        os.startfile(f"whatsapp://send?phone={phone}")  # type: ignore[attr-defined]
        time.sleep(1.5)
        winkeys.focus("WhatsApp", 6)
        return f"OK: chat «{contact}» aperta su WhatsApp (numero salvato, apertura diretta)"
    return _open_chat(app, contact)


@tool("send_message", "Invia DAVVERO un messaggio a una persona o a un gruppo in un'app del PC: whatsapp, discord, slack, telegram, "
      "teams, messenger. Jarvis apre l'app, cerca la chat per nome, scrive e invia. PRIMA ripeti all'utente app, destinatario "
      "e testo esatto e chiedi conferma; poi chiamalo con confirmed=true. Scrivi il testo come lo scriverebbe l'utente "
      "(es. 'digli che arrivo' -> 'Arrivo'). Per Telegram verso l'utente stesso usa send_telegram.",
      {"app": {"type": "string", "enum": list(MESSAGE_APPS)},
       "contact": {"type": "string", "description": "Nome della chat/contatto come appare nell'app, o numero di telefono"},
       "text": {"type": "string"},
       "confirmed": {"type": "boolean", "description": "true solo dopo il sì esplicito dell'utente"}},
      ["app", "contact", "text", "confirmed"])
def send_message(app: str, contact: str, text: str, confirmed: bool = False):
    if not confirmed:
        return "Invio bloccato: ripeti all'utente destinatario e testo e chiedi conferma."
    if platform.system() != "Windows":
        return "ERRORE: l'invio automatico di messaggi è disponibile solo su Windows."
    import winkeys
    from urllib.parse import quote
    app = app.lower().strip()
    if app not in MESSAGE_APPS:
        return f"ERRORE: app non supportata. Posso usare: {', '.join(MESSAGE_APPS)}."
    title, _keys = MESSAGE_APPS[app]

    # chat giusta già aperta davanti? allora scrivo lì, senza riaprire né cercare
    if winkeys.find_window(title) and winkeys.focus(title, 4):
        contact = _resolve_contact(title, contact)
        head = _header_shows(title, contact)
        last = OPEN_CHAT.get(app)
        recent = last and _same_name_safe(last[0], contact) and time.time() - last[1] < 1800
        if head or (head is None and recent):
            _click_composer(title)
            if title.lower() in winkeys.foreground_title().lower():
                winkeys.type_text(text)
                time.sleep(0.25)
                winkeys.press("enter")
                return f"Messaggio inviato su {title} a «{contact}» (chat già aperta)."

    # WhatsApp con numero noto: apertura diretta della chat giusta (il metodo più sicuro)
    phone = _phone_for(contact) if app == "whatsapp" else None
    if phone:
        os.startfile(f"whatsapp://send?phone={phone}&text={quote(text)}")  # type: ignore[attr-defined]
        time.sleep(3.0)
        if not winkeys.focus(title, 8):
            return "ERRORE: non riesco a portare WhatsApp in primo piano. Il messaggio è scritto ma non inviato."
        time.sleep(0.6)
        if _header_shows(title, contact) is False:
            return f"ERRORE: si è aperta un'altra chat invece di «{contact}». Messaggio NON inviato."
        _click_composer(title)
        winkeys.press("end")
        winkeys.press("enter")
        return f"Messaggio inviato su WhatsApp a {contact}."

    r = _open_chat(app, contact)
    if r.startswith("ERRORE"):
        return r + " Messaggio NON inviato."
    if title.lower() not in winkeys.foreground_title().lower():  # sicurezza: mai scrivere nella finestra sbagliata
        return f"ERRORE: {title} non è più in primo piano, invio annullato."
    _click_composer(title)                   # il testo va nel campo del messaggio, mai nella casella di ricerca
    if title.lower() not in winkeys.foreground_title().lower():
        return f"ERRORE: {title} non è più in primo piano, invio annullato."
    winkeys.type_text(text)
    time.sleep(0.3)
    winkeys.press("enter")
    return f"Messaggio inviato su {title} a «{contact}» ({r.split('(')[-1].rstrip(')') if '(' in r else 'ok'})."


@tool("write_in_open_chat", "Scrive e INVIA un messaggio nella chat GIÀ APERTA davanti, in QUALSIASI app di messaggistica "
      "(WhatsApp, Discord, Telegram, Messenger, Instagram/Facebook nel browser…): clicca il campo per scrivere, digita, Invio. "
      "Usalo quando la chat giusta è già aperta sullo schermo (es. dopo 'apri la chat di Costa' → 'scrivile ciao'): NON "
      "ricerca il contatto. Come send_message: prima ripeti testo e destinatario e chiedi conferma, poi confirmed=true.",
      {"text": {"type": "string"}, "confirmed": {"type": "boolean"},
       "app": {"type": "string", "description": "Facoltativo: whatsapp, discord, telegram… (se manca uso la finestra davanti)"}},
      ["text"])
def write_in_open_chat(text: str, confirmed: bool = False, app: str = ""):
    if not confirmed:
        return "Invio bloccato: ripeti all'utente testo e destinatario e chiedi conferma."
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import winkeys
    try:
        import live
        live.hud_out_of_the_way()
    except Exception:  # noqa: BLE001
        pass
    key = app.lower().strip()
    title = MESSAGE_APPS.get(key, (app or "", None))[0]
    if title:
        if not winkeys.focus(title, 6):
            return f"ERRORE: non trovo {title} aperto. Messaggio NON inviato."
    else:
        title = winkeys.foreground_title()
        if not title:
            return "ERRORE: non vedo nessuna finestra davanti. Messaggio NON inviato."
    who = ""
    last = OPEN_CHAT.get(key) if key else None
    if last:
        who = last[0]
    _click_composer(title)
    if title.lower() not in winkeys.foreground_title().lower():
        return f"ERRORE: {title} non è più in primo piano, invio annullato."
    winkeys.type_text(text)
    time.sleep(0.25)
    winkeys.press("enter")
    return f"Messaggio inviato nella chat aperta su {title}" + (f" ({who})" if who else "") + "."


@tool("open_search_result", "Apre il risultato N della pagina che l'utente sta guardando nel browser (risultati di Google/Bing, "
      "video di YouTube, link principali): 'apri il primo sito', 'apri il terzo risultato', 'apri l'ultimo video'. "
      "modo: qui (stessa scheda), nuova (scheda nuova in primo piano: 'in una pagina diversa'), sfondo (scheda nuova dietro).",
      {"posizione": {"type": "integer", "description": "1 = primo, 2 = secondo… -1 = ultimo"},
       "modo": {"type": "string", "enum": ["qui", "nuova", "sfondo"]}}, ["posizione"])
def open_search_result(posizione: int, modo: str = "qui"):
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import webnav
    return webnav.open_result(int(posizione), modo or "qui")


@tool("open_search_results", "Apre PIÙ risultati della pagina nel browser, ognuno in una scheda diversa: 'apri i primi 3 siti in "
      "pagine diverse', 'apri il primo e il quarto risultato'.",
      {"posizioni": {"type": "array", "items": {"type": "integer"}, "description": "Es. [1,2,3]"}}, ["posizioni"])
def open_search_results(posizioni: list):
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import webnav
    return webnav.open_results([int(p) for p in posizioni][:10])


@tool("open_sites", "Apre più siti insieme, ognuno in una scheda diversa: 'apri youtube, amazon e netflix in pagine diverse'.",
      {"siti": {"type": "array", "items": {"type": "string"}}}, ["siti"])
def open_sites(siti: list):
    done = [open_url(x) for x in siti[:8] if str(x).strip()]
    return f"Aperti {len(done)} siti in schede diverse." if done else "ERRORE: nessun sito da aprire."


@tool("close_ads", "Chiude le pubblicità aperte nel browser (schede e finestre di scommesse, popup, promo nate cliccando sul "
      "video) e torna sulla scheda del video. Non chiude mai la scheda del video. Per 'chiudi la pubblicità'.", {})
def close_ads():
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import webnav
    if webnav.busy():
        return "Il guardiano dei video ci sta già pensando lui."
    return webnav.close_ads()


@tool("watch_video", "GUARDIANO DEI VIDEO: nella pagina aperta nel browser fa partire il video o il film, CHIUDE le pubblicità che "
      "si aprono al clic (nuove schede, finestre, reindirizzamenti a scommesse ecc.) e riprova finché il video parte davvero, "
      "poi lo mette a schermo intero e verifica più volte. Usalo per 'fai partire il film', 'avvia il video', 'metti il film a "
      "schermo intero'. Dopo il successo Jarvis dice solo «Buona visione» e va in stand-by.", {})
def watch_video():
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import webnav
    return webnav.watch_video()


@tool("window_control", "Gestisce la finestra di un'app aperta SENZA guardare lo schermo (istantaneo): maximize (ingrandisci/schermo "
      "intero), minimize (riduci a icona), restore (ripristina), close (chiudi la finestra), focus (porta in primo piano). "
      "Usalo per 'ingrandisci WhatsApp', 'riduci Discord', 'porta davanti Spotify'.",
      {"app": {"type": "string"}, "action": {"type": "string", "enum": ["maximize", "minimize", "restore", "close", "focus"]}},
      ["app", "action"])
def window_control(app: str, action: str):
    if platform.system() != "Windows":
        return "ERRORE: disponibile solo su Windows."
    import winkeys
    h = winkeys.find_app_window(app)
    if not h and action in ("focus", "maximize", "restore"):
        r = open_app(app)                     # nascosta nel vassoio o chiusa: la riapro (e va in primo piano)
        if r.startswith("ERRORE"):
            return f"ERRORE: non trovo una finestra aperta di '{app}'."
        if action == "focus":
            return f"{app} in primo piano."
        for _ in range(20):
            time.sleep(0.4)
            h = winkeys.find_app_window(app)
            if h:
                break
    if not h:
        return f"ERRORE: non trovo una finestra aperta di '{app}'."
    winkeys.window_action(h, action)
    return {"maximize": f"{app} ingrandita.", "minimize": f"{app} ridotta a icona.", "restore": f"{app} ripristinata.",
            "close": f"Finestra di {app} chiusa.", "focus": f"{app} in primo piano."}[action]


@tool("run_shell", "Esegue un comando nel terminale del computer e ne restituisce l'output. Chiedi conferma all'utente prima di comandi che modificano o cancellano file.",
      {"command": {"type": "string"}}, ["command"])
def run_shell(command: str):
    if not config.ALLOW_SHELL:
        return "Il terminale è disattivato. L'utente può attivarlo con ALLOW_SHELL=true nel file .env."
    r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=60)
    return f"exit={r.returncode}\n{(r.stdout + r.stderr)[-6000:]}"


# ---------------------------------------------------------------- memoria a lungo termine
@tool("remember", "Memorizza in modo permanente un'informazione sull'utente o una preferenza (es. 'il mio colore preferito è il blu').",
      {"fact": {"type": "string"}}, ["fact"])
def remember(fact: str):
    m = memory.load()
    m["facts"].append({"id": uuid.uuid4().hex[:6], "fact": fact, "date": dt.date.today().isoformat()})
    memory.save(m)
    return "Memorizzato."


@tool("recall", "Cerca tra le informazioni memorizzate. Senza query restituisce tutto.", {"query": {"type": "string"}})
def recall(query: str | None = None):
    facts = memory.load()["facts"]
    if query:
        words = [w for w in query.lower().split() if len(w) > 2]
        facts = [f for f in facts if any(w in f["fact"].lower() for w in words)] or facts
    return facts or "Nessuna informazione memorizzata."


@tool("forget", "Cancella un'informazione memorizzata dato il suo id.", {"id": {"type": "string"}}, ["id"])
def forget(id: str):  # noqa: A002
    m = memory.load()
    before = len(m["facts"])
    m["facts"] = [f for f in m["facts"] if f["id"] != id]
    memory.save(m)
    return "Dimenticato." if len(m["facts"]) < before else "Id non trovato."


@tool("save_memo", "Salva un memo di riepilogo ('punto della situazione') in un file Markdown: utile per riprendere un progetto in una nuova chat.",
      {"title": {"type": "string"}, "content": {"type": "string", "description": "Testo completo del memo in Markdown"}},
      ["title", "content"])
def save_memo(title: str, content: str):
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-")[:40] or "memo"
    path = config.MEMO_DIR / f"{dt.datetime.now():%Y%m%d-%H%M}-{slug}.md"
    path.write_text(f"# {title}\n\n_{now_text()}_\n\n{content}\n", "utf-8")
    return f"Memo salvato in {path}"


# ---------------------------------------------------------------- promemoria
@tool("set_reminder", "Imposta un promemoria che Jarvis annuncerà a voce (e su Telegram). Usa 'in_minutes' per tempi relativi oppure 'at' per un orario preciso.",
      {"text": {"type": "string"},
       "in_minutes": {"type": "number", "description": "Tra quanti minuti"},
       "at": {"type": "string", "description": "Data/ora ISO locale, es. 2026-12-14T18:30"},
       "repeat": {"type": "string", "enum": ["none", "daily", "weekly"], "default": "none"}},
      ["text"])
def set_reminder(text: str, in_minutes: float | None = None, at: str | None = None, repeat: str = "none"):
    if in_minutes is not None:
        when = dt.datetime.now() + dt.timedelta(minutes=float(in_minutes))
    elif at:
        when = dt.datetime.fromisoformat(at)
        if when.tzinfo:
            when = when.astimezone().replace(tzinfo=None)
    else:
        return "Serve 'in_minutes' oppure 'at'."
    r = reminders.load()
    item = {"id": uuid.uuid4().hex[:6], "text": text, "when": when.isoformat(timespec="minutes"), "repeat": repeat}
    r["items"].append(item)
    reminders.save(r)
    return f"Promemoria impostato per {when:%d/%m alle %H:%M} (id {item['id']})."


@tool("list_reminders", "Elenca i promemoria attivi.")
def list_reminders():
    items = sorted(reminders.load()["items"], key=lambda i: i["when"])
    return items or "Nessun promemoria attivo."


@tool("cancel_reminder", "Cancella un promemoria dato il suo id.", {"id": {"type": "string"}}, ["id"])
def cancel_reminder(id: str):  # noqa: A002
    r = reminders.load()
    r["items"] = [i for i in r["items"] if i["id"] != id]
    reminders.save(r)
    return "Promemoria cancellato."


def pop_due_reminders() -> list[dict]:
    r = reminders.load()
    now, due, keep = dt.datetime.now(), [], []
    for i in r["items"]:
        when = dt.datetime.fromisoformat(i["when"])
        if when <= now:
            due.append(i)
            step = {"daily": 1, "weekly": 7}.get(i.get("repeat"))
            if step:
                while when <= now:
                    when += dt.timedelta(days=step)
                keep.append({**i, "when": when.isoformat(timespec="minutes")})
        else:
            keep.append(i)
    if due:
        r["items"] = keep
        reminders.save(r)
    return due


# ---------------------------------------------------------------- calendario
def _local(v):
    if isinstance(v, dt.datetime):
        return v.astimezone().replace(tzinfo=None) if v.tzinfo else v
    return dt.datetime.combine(v, dt.time.min)


@tool("calendar_events", "Legge gli appuntamenti del calendario dell'utente.",
      {"days": {"type": "integer", "default": 1, "description": "Quanti giorni leggere"},
       "start_offset_days": {"type": "integer", "default": 0, "description": "0=da oggi, 1=da domani..."},
       "only_keyword": {"type": "boolean", "default": False, "description": "Solo eventi con la parola chiave Jarvis nel titolo"}})
def calendar_events(days: int = 1, start_offset_days: int = 0, only_keyword: bool = False):
    if not config.CALENDAR_ICS:
        return "Calendario non configurato (CALENDAR_ICS nel file .env)."
    import icalendar
    import recurring_ical_events

    src = config.CALENDAR_ICS
    if src.startswith(("http://", "https://", "webcal://")):
        data = httpx.get(src.replace("webcal://", "https://"), timeout=20, follow_redirects=True).content
    else:
        data = Path(src).expanduser().read_bytes()
    cal = icalendar.Calendar.from_ical(data)
    start = dt.datetime.combine(dt.date.today() + dt.timedelta(days=start_offset_days), dt.time.min)
    end = start + dt.timedelta(days=max(1, days))
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        title = str(ev.get("SUMMARY", "(senza titolo)"))
        if only_keyword and config.CALENDAR_KEYWORD.lower() not in title.lower():
            continue
        s = ev.get("DTSTART").dt
        all_day = not isinstance(s, dt.datetime)
        sl = _local(s)
        out.append({"titolo": title, "inizio": sl, "giorno": f"{GIORNI[sl.weekday()]} {sl.day} {MESI[sl.month - 1]}",
                    "ora": "tutto il giorno" if all_day else f"{sl:%H:%M}",
                    "luogo": str(ev.get("LOCATION", "")) or None})
    out.sort(key=lambda e: e["inizio"])
    for e in out:
        e.pop("inizio")
    return out or "Nessun appuntamento nel periodo richiesto."


# ---------------------------------------------------------------- email (Gmail o qualsiasi casella IMAP)
def _hdr(v):
    return str(make_header(decode_header(v or "")))


def _email_ready():
    if not (config.EMAIL_ADDRESS and config.EMAIL_PASSWORD):
        return ("Email non configurata. Serve EMAIL_ADDRESS e una 'password per le app' di Google in EMAIL_PASSWORD "
                "nel file .env (myaccount.google.com/apppasswords).")
    return None


def _imap():
    m = imaplib.IMAP4_SSL(config.IMAP_HOST, timeout=25)
    m.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD.replace(" ", ""))
    return m


def _body(msg) -> str:
    plain, html = "", ""
    for part in msg.walk():
        if part.get_filename():
            continue
        ct = part.get_content_type()
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        if ct == "text/plain" and not plain:
            plain = text
        elif ct == "text/html" and not html:
            html = text
    if not plain and html:
        from bs4 import BeautifulSoup
        plain = BeautifulSoup(html, "html.parser").get_text("\n")
    return re.sub(r"\n\s*\n+", "\n", plain).strip()


def _all_mail(m) -> str:
    """Cartella 'Tutti i messaggi' di Gmail (il nome cambia con la lingua): la trovo dal suo contrassegno \\All."""
    try:
        _, boxes = m.list()
        for line in boxes or []:
            t = line.decode("utf-8", "replace")
            if "\\All" in t:
                return t[t.rfind(' "') + 1:].strip() if t.endswith('"') else t.split(" ")[-1]
    except Exception:  # noqa: BLE001
        pass
    return "INBOX"


def _summaries(m, uids: list[bytes]) -> list[dict]:
    out = []
    for uid in uids:
        _, data = m.uid("fetch", uid, "(BODY.PEEK[]<0.40000>)")
        if not data or not isinstance(data[0], tuple):
            continue
        msg = email.message_from_bytes(data[0][1])
        preview = re.sub(r"\s+", " ", _body(msg))[:240]
        out.append({"id": uid.decode(), "da": _hdr(msg["From"]), "oggetto": _hdr(msg["Subject"]), "data": msg["Date"],
                    "anteprima": preview})
    return out


@tool("read_emails", "Elenca le ultime email (Gmail): mittente, oggetto, anteprima e id. unread_only=true per solo le non lette.",
      {"limit": {"type": "integer", "default": 5}, "unread_only": {"type": "boolean", "default": True}})
def read_emails(limit: int = 5, unread_only: bool = True):
    if err := _email_ready():
        return err
    m = _imap()
    try:
        m.select("INBOX", readonly=True)
        _, data = m.uid("search", None, "UNSEEN" if unread_only else "ALL")
        uids = data[0].split()[-int(limit):][::-1]
        return _summaries(m, uids) or "Nessuna email da leggere."
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


@tool("search_emails", "Cerca tra le email con la ricerca di Gmail: es. 'from:amazon', 'fattura', 'subject:biglietti', "
      "'newer_than:7d', 'from:marco is:unread', 'has:attachment'.",
      {"query": {"type": "string"}, "limit": {"type": "integer", "default": 8}}, ["query"])
def search_emails(query: str, limit: int = 8):
    if err := _email_ready():
        return err
    m = _imap()
    try:
        if "gmail" in config.IMAP_HOST:
            m.select(_all_mail(m), readonly=True)
            _, data = m.uid("search", None, "X-GM-RAW", '"' + query.replace('"', "") + '"')
        else:
            m.select("INBOX", readonly=True)
            _, data = m.uid("search", "CHARSET", "UTF-8", "TEXT", query.encode())
        uids = data[0].split()[-int(limit):][::-1]
        return _summaries(m, uids) or f"Nessuna email trovata per '{query}'."
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _fetch_full(uid: str, folder: str | None = None):
    m = _imap()
    try:
        for f in ([folder] if folder else []) + ["INBOX", _all_mail(m)]:
            if m.select(f, readonly=True)[0] != "OK":
                continue
            _, data = m.uid("fetch", uid, "(BODY.PEEK[])")
            if data and isinstance(data[0], tuple):
                return email.message_from_bytes(data[0][1])
        return None
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


@tool("read_email", "Legge il testo completo di un'email dato l'id (ottenuto da read_emails o search_emails).",
      {"id": {"type": "string"}}, ["id"])
def read_email(id: str):  # noqa: A002
    if err := _email_ready():
        return err
    msg = _fetch_full(id)
    if not msg:
        return "ERRORE: email non trovata."
    return {"da": _hdr(msg["From"]), "a": _hdr(msg["To"]), "oggetto": _hdr(msg["Subject"]), "data": msg["Date"],
            "testo": _body(msg)[:6000],
            "allegati": [_hdr(p.get_filename()) for p in msg.walk() if p.get_filename()]}


def _smtp_send(msg):
    with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=25) as s:
        s.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD.replace(" ", ""))
        s.send_message(msg)


@tool("send_email", "Invia un'email a nome dell'utente. PRIMA leggi all'utente destinatario, oggetto e testo e ottieni un 'sì' esplicito.",
      {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
       "confirmed": {"type": "boolean", "description": "true solo se l'utente ha confermato esplicitamente"}},
      ["to", "subject", "body", "confirmed"])
def send_email(to: str, subject: str, body: str, confirmed: bool = False):
    if not confirmed:
        return "Invio bloccato: serve la conferma esplicita dell'utente."
    if err := _email_ready():
        return err
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, config.EMAIL_ADDRESS, to
    _smtp_send(msg)
    return f"Email inviata a {to}."


@tool("reply_email", "Risponde a un'email (dato l'id) restando nella stessa conversazione. PRIMA leggi all'utente il testo "
      "della risposta e ottieni un 'sì' esplicito.",
      {"id": {"type": "string"}, "body": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["id", "body", "confirmed"])
def reply_email(id: str, body: str, confirmed: bool = False):  # noqa: A002
    if not confirmed:
        return "Invio bloccato: serve la conferma esplicita dell'utente."
    if err := _email_ready():
        return err
    orig = _fetch_full(id)
    if not orig:
        return "ERRORE: email originale non trovata."
    to = orig.get("Reply-To") or orig["From"]
    subj = _hdr(orig["Subject"])
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subj if subj.lower().startswith("re:") else f"Re: {subj}"
    msg["From"], msg["To"] = config.EMAIL_ADDRESS, to
    if orig["Message-ID"]:
        msg["In-Reply-To"] = orig["Message-ID"]
        msg["References"] = ((orig["References"] or "") + " " + orig["Message-ID"]).strip()
    _smtp_send(msg)
    return f"Risposta inviata a {_hdr(to)}."


# ---------------------------------------------------------------- telegram
def telegram_send(text: str, audio_path: Path | None = None) -> str:
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return "Telegram non configurato."
    base = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
    with httpx.Client(timeout=30) as c:
        c.post(f"{base}/sendMessage", data={"chat_id": config.TELEGRAM_CHAT_ID, "text": text[:4000]})
        if audio_path and audio_path.exists() and audio_path.suffix in (".mp3", ".ogg", ".m4a"):
            with open(audio_path, "rb") as f:
                c.post(f"{base}/sendVoice", data={"chat_id": config.TELEGRAM_CHAT_ID}, files={"voice": f})
    return "Messaggio Telegram inviato."


@tool("send_telegram", "Invia un messaggio Telegram al telefono dell'utente.", {"text": {"type": "string"}}, ["text"])
def send_telegram(text: str):
    return telegram_send(text)


# strumenti per il controllo del PC (volume, musica, finestra, spegnimento…)
import pc  # noqa: E402,F401
import steam  # noqa: E402,F401
import vision  # noqa: E402,F401
import daily  # noqa: E402,F401
import routines  # noqa: E402,F401
