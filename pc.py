"""Controllo del PC: volume, musica, finestra di Jarvis, blocco, spegnimento, screenshot."""
from __future__ import annotations

import datetime as dt
import os
import platform
import subprocess
import time
from pathlib import Path

import tools
from tools import tool

IS_WIN = platform.system() == "Windows"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VK_VOL_MUTE, VK_VOL_DOWN, VK_VOL_UP = 0xAD, 0xAE, 0xAF
VK_NEXT, VK_PREV, VK_STOP, VK_PLAY = 0xB0, 0xB1, 0xB2, 0xB3


def _vk(code: int, times: int = 1):
    import winkeys
    for _ in range(times):
        winkeys._send([winkeys._k(code), winkeys._k(code, flags=2)])
        time.sleep(0.01)


# ---------------------------------------------------------------- volume
def _endpoint():
    """Controllo del volume di Windows (pycaw). None se non disponibile."""
    try:
        import comtypes
        comtypes.CoInitialize()
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        ep = getattr(dev, "EndpointVolume", None)
        if ep is None:  # versioni vecchie di pycaw
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            ep = cast(iface, POINTER(IAudioEndpointVolume))
        return ep
    except Exception:  # noqa: BLE001
        return None


def get_volume() -> int | None:
    if not IS_WIN:
        return None
    ep = _endpoint()
    if ep is None:
        return None
    try:
        return round(ep.GetMasterVolumeLevelScalar() * 100)
    except Exception:  # noqa: BLE001
        return None


def volume(level: int | None = None, change: int | None = None, mute: bool | None = None) -> str:
    if not IS_WIN:
        return "ERRORE: il controllo del volume è disponibile su Windows."
    ep = _endpoint()
    if mute is not None:
        if ep:
            ep.SetMute(1 if mute else 0, None)
        else:
            _vk(VK_VOL_MUTE)
        return "Audio disattivato." if mute else "Audio riattivato."
    if ep is not None:
        cur = round(ep.GetMasterVolumeLevelScalar() * 100)
        new = level if level is not None else cur + (change or 0)
        new = max(0, min(100, int(new)))
        ep.SetMute(0, None)
        ep.SetMasterVolumeLevelScalar(new / 100, None)
        return f"Volume al {new} per cento."
    # senza pycaw: tasti multimediali (ogni pressione = 2%)
    if level is not None:
        _vk(VK_VOL_DOWN, 50)
        _vk(VK_VOL_UP, max(0, min(100, int(level))) // 2)
        return f"Volume al {max(0, min(100, int(level)))} per cento."
    step = int(change or 0)
    _vk(VK_VOL_UP if step > 0 else VK_VOL_DOWN, max(1, abs(step) // 2))
    return "Volume alzato." if step > 0 else "Volume abbassato."


@tool("set_volume", "Volume del PC (di sistema). level=0..100 per impostarlo, change=+10/-10 per alzarlo o abbassarlo, "
      "mute=true/false per togliere o rimettere l'audio.",
      {"level": {"type": "integer"}, "change": {"type": "integer"}, "mute": {"type": "boolean"}})
def set_volume(level: int | None = None, change: int | None = None, mute: bool | None = None):
    return volume(level, change, mute)


# ---------------------------------------------------------------- musica
@tool("media_control", "Controlla la musica o il video in riproduzione (Spotify, YouTube, qualsiasi lettore): "
      "play_pause, next (canzone successiva), previous (precedente), stop.",
      {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"]}}, ["action"])
def media_control(action: str):
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    code = {"play_pause": VK_PLAY, "next": VK_NEXT, "previous": VK_PREV, "stop": VK_STOP}.get(action)
    if not code:
        return "ERRORE: azione sconosciuta."
    _vk(code)
    return {"play_pause": "Play/pausa.", "next": "Canzone successiva.", "previous": "Canzone precedente.",
            "stop": "Riproduzione fermata."}[action]


# ---------------------------------------------------------------- finestra di Jarvis
def jarvis_window(action: str) -> str:
    """minimize / restore / standby / wake. Le ultime due le esegue l'interfaccia."""
    if action in ("standby", "wake"):
        if tools.ui_event:
            tools.ui_event({"type": "ui", "action": action})
        return "Stand-by." if action == "standby" else "Riattivato."
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    import winkeys
    hwnd = winkeys.find_jarvis_window()
    if not hwnd:
        return "ERRORE: non trovo la finestra di Jarvis."
    if action == "minimize":
        winkeys.user32.ShowWindow(hwnd, 6)
        return "Ridotto a icona."
    winkeys.show_window(hwnd)
    return "Finestra in primo piano."


@tool("jarvis_window", "Controlla Jarvis stesso: standby (va a riposo/'a cuccia'), minimize (va in background, si riduce a "
      "icona), restore (torna in primo piano a schermo intero).",
      {"action": {"type": "string", "enum": ["standby", "minimize", "restore"]}}, ["action"])
def jarvis_window_tool(action: str):
    return jarvis_window(action)


# ---------------------------------------------------------------- PC
@tool("lock_pc", "Blocca il PC (schermata di accesso).")
def lock_pc():
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    import ctypes
    ctypes.windll.user32.LockWorkStation()
    return "PC bloccato."


@tool("power", "Spegne, riavvia o sospende il PC, anche con ritardo. Chiedi SEMPRE conferma prima (confirmed=true solo dopo il sì). "
      "action=cancel annulla uno spegnimento programmato.",
      {"action": {"type": "string", "enum": ["shutdown", "restart", "sleep", "cancel"]},
       "minutes": {"type": "integer", "description": "Tra quanti minuti (0 = subito)"},
       "confirmed": {"type": "boolean"}}, ["action"])
def power(action: str, minutes: int = 0, confirmed: bool = False):
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    if action == "cancel":
        subprocess.run(["shutdown", "/a"], creationflags=NO_WINDOW)
        return "Spegnimento programmato annullato."
    if not confirmed:
        return "Bloccato: chiedi conferma all'utente."
    secs = max(0, int(minutes or 0)) * 60
    if action == "sleep":
        if secs:
            subprocess.Popen(["cmd", "/c", f"timeout /t {secs} /nobreak >nul & rundll32.exe powrprof.dll,SetSuspendState 0,1,0"],
                             creationflags=NO_WINDOW)
        else:
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=NO_WINDOW)
        return f"PC in sospensione {'tra ' + str(minutes) + ' minuti' if secs else 'adesso'}."
    flag = "/s" if action == "shutdown" else "/r"
    subprocess.run(["shutdown", flag, "/t", str(max(secs, 10))], creationflags=NO_WINDOW)
    what = "Spengo" if action == "shutdown" else "Riavvio"
    if secs:
        return f"{what} il PC tra {minutes} minuti. Di' «annulla lo spegnimento» se cambi idea."
    return f"{what} il PC tra 10 secondi. Di' «annulla» per fermarmi."


@tool("screenshot", "Fa uno screenshot dello schermo e lo salva nella cartella Immagini\\Jarvis.")
def screenshot():
    from PIL import ImageGrab
    folder = Path.home() / "Pictures" / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot-{dt.datetime.now():%Y%m%d-%H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return f"Screenshot salvato in {path}."


@tool("open_folder", "Apre una cartella in Esplora file: download, documenti, desktop, immagini, musica, video, screenshot.",
      {"name": {"type": "string"}}, ["name"])
def open_folder(name: str):
    n = name.lower().strip()
    home = Path.home()
    m = {"download": "Downloads", "scaricati": "Downloads", "documenti": "Documents", "desktop": "Desktop",
         "scrivania": "Desktop", "immagini": "Pictures", "foto": "Pictures", "musica": "Music", "video": "Videos",
         "screenshot": "Pictures/Jarvis"}
    key = next((k for k in m if k in n), None)
    path = home / m[key] if key else Path(os.path.expanduser(name))
    if not path.exists():
        return f"ERRORE: la cartella '{name}' non esiste."
    if IS_WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open" if platform.system() == "Linux" else "open", str(path)])
    return f"Aperta la cartella {path.name}."


# ---------------------------------------------------------------- app di sistema e impostazioni (istantanee)
def open_target(target: str) -> str:
    """Apre un'app di Windows, una pagina delle Impostazioni (ms-settings:…) o una cartella speciale."""
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    import os
    try:
        os.startfile(target)  # type: ignore[attr-defined]
        return "ok"
    except OSError as e:
        return f"ERRORE: {e}"


def monitor_off() -> str:
    """Spegne lo schermo (si riaccende muovendo il mouse o premendo un tasto)."""
    if not IS_WIN:
        return "ERRORE: disponibile su Windows."
    import ctypes
    ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
    return "Schermo spento."
