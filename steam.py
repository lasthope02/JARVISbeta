"""Steam: entra con l'account scelto (senza la schermata di scelta account) e avvia i giochi installati per nome."""
from __future__ import annotations

import difflib
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

import psutil

import config
from tools import tool

IS_WIN = platform.system() == "Windows"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STEAMID64_BASE = 76561197960265728
SKIP = re.compile(r"redistributable|steamworks|proton|steam linux runtime|steamvr|dedicated server|sdk|benchmark", re.I)


# ---------------------------------------------------------------- lettura dei file di Steam (.vdf / .acf)
def parse_vdf(text: str) -> dict:
    root: dict = {}
    stack, key = [root], None
    for s, brace in re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text):
        if brace == "{":
            d: dict = {}
            stack[-1][key] = d
            stack.append(d)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
        elif key is None:
            key = s
        else:
            stack[-1][key] = s.replace("\\\\", "\\")
            key = None
    return root


def _ci(d: dict, k: str, default=None):
    for kk, v in d.items():
        if kk.lower() == k.lower():
            return v
    return default


def _reg(name: str):
    if not IS_WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def steam_dir() -> Path | None:
    for p in (_reg("SteamPath"), r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam",
              os.path.expanduser("~/.steam/steam"), os.path.expanduser("~/Library/Application Support/Steam")):
        if p and Path(p).exists():
            return Path(p)
    return None


def steam_exe() -> str | None:
    exe = _reg("SteamExe")
    if exe and Path(exe).exists():
        return exe
    d = steam_dir()
    if d and (d / "steam.exe").exists():
        return str(d / "steam.exe")
    return shutil.which("steam")


def accounts() -> list[dict]:
    d = steam_dir()
    f = d / "config" / "loginusers.vdf" if d else None
    if not f or not f.exists():
        return []
    users = _ci(parse_vdf(f.read_text("utf-8", "replace")), "users", {}) or {}
    out = []
    for sid, u in users.items():
        out.append({"steamid": sid, "account": _ci(u, "AccountName", ""), "name": _ci(u, "PersonaName", ""),
                    "recent": _ci(u, "MostRecent", "0") == "1", "remember": _ci(u, "RememberPassword", "0") == "1"})
    return out


def find_account(wanted: str | None) -> dict | None:
    accs = accounts()
    if not accs:
        return None
    wanted = (wanted or config.env("STEAM_ACCOUNT") or _settings_account()).strip().lower()
    if wanted:
        for a in accs:
            if wanted in (a["account"].lower(), a["name"].lower()):
                return a
        for a in accs:
            if wanted in a["account"].lower() or wanted in a["name"].lower():
                return a
    return next((a for a in accs if a["recent"]), accs[0])


def _settings_account() -> str:
    try:
        import settings
        return settings.get("info", "steam_account") or ""
    except Exception:  # noqa: BLE001
        return ""


def games() -> list[dict]:
    d = steam_dir()
    if not d:
        return []
    libs = {d}
    lf = d / "steamapps" / "libraryfolders.vdf"
    if lf.exists():
        data = _ci(parse_vdf(lf.read_text("utf-8", "replace")), "libraryfolders", {}) or {}
        for v in data.values():
            if isinstance(v, dict) and _ci(v, "path"):
                libs.add(Path(_ci(v, "path")))
    out = {}
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                st = _ci(parse_vdf(acf.read_text("utf-8", "replace")), "AppState", {}) or {}
            except OSError:
                continue
            name, appid = _ci(st, "name"), _ci(st, "appid")
            if name and appid and not SKIP.search(name):
                out[appid] = {"name": name, "appid": appid}
    return sorted(out.values(), key=lambda g: g["name"].lower())


GAME_ALIASES = {"cs2": "counter-strike 2", "cs": "counter-strike", "csgo": "counter-strike", "gta": "grand theft auto",
                "gta 5": "grand theft auto v", "gta v": "grand theft auto v", "rl": "rocket league", "rdr2": "red dead redemption 2",
                "pubg": "pubg battlegrounds", "dota": "dota 2", "tf2": "team fortress 2", "apex": "apex legends",
                "cod": "call of duty", "fc": "ea sports fc", "fifa": "ea sports fc"}


def match_game(query: str) -> tuple[dict | None, list[str]]:
    gs = games()
    q = re.sub(r"[^a-z0-9 ]", "", query.lower()).strip()
    q = re.sub(r"[^a-z0-9 ]", "", GAME_ALIASES.get(q, q))
    def key(n):
        return re.sub(r"[^a-z0-9 ]", "", n.lower())
    for g in gs:
        if key(g["name"]) == q:
            return g, []
    cont = [g for g in gs if q and (q in key(g["name"]) or q.replace(" ", "") in key(g["name"]).replace(" ", ""))]
    if cont:
        return min(cont, key=lambda g: len(g["name"])), []
    names = [key(g["name"]) for g in gs]
    close = difflib.get_close_matches(q, names, n=3, cutoff=0.5)
    if close and difflib.SequenceMatcher(None, q, close[0]).ratio() > 0.72:
        return gs[names.index(close[0])], []
    return None, [gs[names.index(c)]["name"] for c in close]


# ---------------------------------------------------------------- avvio e cambio account
def running() -> bool:
    return any((p.info["name"] or "").lower() in ("steam.exe", "steam") for p in psutil.process_iter(["name"]))


def active_account() -> dict | None:
    uid = None
    if IS_WIN:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as k:
                uid = winreg.QueryValueEx(k, "ActiveUser")[0]
        except OSError:
            uid = None
    if not uid:
        return None
    sid = str(int(uid) + STEAMID64_BASE)
    return next((a for a in accounts() if a["steamid"] == sid), None)


def _prepare_autologin(acc: dict):
    """Fa entrare Steam direttamente in questo account (come fanno i programmi per cambiare account)."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
        winreg.SetValueEx(k, "AutoLoginUser", 0, winreg.REG_SZ, acc["account"])
        winreg.SetValueEx(k, "RememberPassword", 0, winreg.REG_DWORD, 1)
    f = steam_dir() / "config" / "loginusers.vdf"
    if f.exists():
        text = f.read_text("utf-8", "replace")
        bak = f.with_name("loginusers.vdf.jarvis-backup")
        if not bak.exists():
            bak.write_text(text, "utf-8")

        def fix_block(m):
            block, is_target = m.group(0), m.group(1) == acc["steamid"]
            for field, val in (("MostRecent", "1" if is_target else "0"), ("AllowAutoLogin", "1" if is_target else None)):
                if val is None:
                    continue
                if re.search(rf'"{field}"\s+"\d"', block, re.I):
                    block = re.sub(rf'("{field}"\s+")\d(")', rf"\g<1>{val}\g<2>", block, flags=re.I)
                elif is_target:
                    block = block.rstrip()[:-1].rstrip() + f'\n\t\t"{field}"\t\t"{val}"\n\t}}'
            return block
        text = re.sub(r'"(\d{17})"\s*\{[^{}]*\}', fix_block, text)
        f.write_text(text, "utf-8")


def _shutdown_steam(exe: str, timeout: float = 20):
    subprocess.Popen([exe, "-shutdown"], creationflags=NO_WINDOW)
    end = time.time() + timeout
    while time.time() < end and running():
        time.sleep(0.5)
    if running():
        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower() == "steam.exe":
                try:
                    p.terminate()
                except psutil.Error:
                    pass
        time.sleep(2)


def ensure_steam(account: str | None = None, force_switch: bool = False) -> str:
    """Steam acceso e collegato all'account giusto. Restituisce un messaggio."""
    if not IS_WIN:
        return "ERRORE: il controllo di Steam è disponibile su Windows."
    exe = steam_exe()
    if not exe:
        return "ERRORE: Steam non risulta installato."
    acc = find_account(account)
    if running():
        cur = active_account()
        if not acc or (cur and cur["steamid"] == acc["steamid"]) or not (force_switch or account):
            return f"Steam è già aperto{' con ' + cur['name'] if cur else ''}."
        _shutdown_steam(exe)
    if acc:
        _prepare_autologin(acc)
    subprocess.Popen([exe], creationflags=NO_WINDOW)
    who = f"{acc['name'] or acc['account']}" if acc else "l'ultimo account"
    note = "" if not acc or acc["remember"] else " (Attenzione: questo account non ha la password salvata, Steam potrebbe chiederla.)"
    return f"Avvio Steam con l'account {who}.{note}"


# ---------------------------------------------------------------- strumenti per il cervello
@tool("steam_open", "Apre Steam entrando DIRETTAMENTE nell'account principale dell'utente (senza schermata di scelta account), "
      "oppure in un altro account se indicato ('apri Steam con l'account X', 'cambia account Steam').",
      {"account": {"type": "string", "description": "Nome account o nome profilo; vuoto = account principale"}})
def steam_open(account: str | None = None):
    return ensure_steam(account, force_switch=bool(account))


@tool("steam_play", "Avvia un GIOCO installato su Steam (es. 'Brawlhalla', 'Counter-Strike 2', 'Rocket League'). Usalo SEMPRE per "
      "aprire/giocare/avviare un gioco. Se Steam è chiuso lo apre con l'account principale.",
      {"game": {"type": "string"}}, ["game"])
def steam_play(game: str):
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    g, sugg = match_game(game)
    if not g:
        hint = f" Forse intendeva: {', '.join(sugg)}." if sugg else ""
        return f"ERRORE: non trovo '{game}' tra i giochi Steam installati.{hint}"
    msg = ""
    if not running():
        msg = ensure_steam() + " "
        time.sleep(2)
    os.startfile(f"steam://rungameid/{g['appid']}")  # type: ignore[attr-defined]
    return f"{msg}Avvio {g['name']}."


@tool("steam_library", "Elenca i giochi Steam installati e gli account Steam salvati sul PC.",
      {"filter": {"type": "string"}})
def steam_library(filter: str = ""):  # noqa: A002
    gs = [g["name"] for g in games() if filter.lower() in g["name"].lower()]
    accs = [f"{a['name']} ({a['account']})" for a in accounts()]
    cur = active_account()
    return {"giochi": gs[:80] or "nessuno trovato", "account": accs, "account_attivo": cur["name"] if cur else None,
            "account_principale": (find_account(None) or {}).get("name")}
