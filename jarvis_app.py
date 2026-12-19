"""J.A.R.V.I.S. come app desktop.

- Avvia il server in sottofondo (senza finestra nera)
- Apre Jarvis in una finestra tutta sua (Edge/Chrome in modalità app, con microfono e voce)
- Icona nell'area di notifica: Apri, Avvia con il computer, Esci

Uso:
  pythonw jarvis_app.py              avvia e apre la finestra
  pythonw jarvis_app.py --background avvia solo in sottofondo (usato all'accensione del PC)
  python  jarvis_app.py --shortcut   crea l'icona sul desktop
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
ICON = BASE / "jarvis.ico"
SYSTEM = platform.system()

# Con pythonw non esiste una console: scriviamo tutto in un file di log
NO_WINDOW_FLAG = getattr(subprocess, "CREATE_NO_WINDOW", 0)
if sys.stdout is None or sys.stderr is None or any(a in sys.argv for a in ("--background", "--login", "--restart")):
    _log = open(DATA / "jarvis.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

import config  # noqa: E402

URL = f"http://127.0.0.1:{config.PORT}/?auto=1" + (f"&token={config.ACCESS_TOKEN}" if config.ACCESS_TOKEN else "")


# ---------------------------------------------------------------- icona
def make_icon():
    from PIL import Image, ImageDraw, ImageFilter
    s = 256
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((30, 30, s - 30, s - 30), outline=(0, 229, 255, 255), width=22)
    g.ellipse((92, 92, s - 92, s - 92), fill=(0, 229, 255, 255))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img)
    d.ellipse((8, 8, s - 8, s - 8), fill=(2, 14, 22, 255))
    d.ellipse((24, 24, s - 24, s - 24), outline=(0, 229, 255, 255), width=10)
    for i in range(12):  # segmenti del reattore
        d.arc((50, 50, s - 50, s - 50), i * 30 + 4, i * 30 + 22, fill=(0, 200, 235, 255), width=16)
    d.ellipse((96, 96, s - 96, s - 96), fill=(120, 250, 255, 255))
    d.ellipse((112, 112, s - 112, s - 112), fill=(255, 255, 255, 255))
    img.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return img


def load_icon():
    from PIL import Image
    if not ICON.exists():
        return make_icon()
    return Image.open(ICON)


# ---------------------------------------------------------------- server
def server_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", config.PORT)) == 0


def kill_old_server() -> bool:
    """Chiude qualsiasi copia di Jarvis già accesa (anche vecchie versioni o avviate da start.bat)."""
    import psutil
    killed = False
    try:
        conns = psutil.net_connections(kind="tcp")
    except Exception:  # noqa: BLE001
        conns = []
    for c in conns:
        if c.laddr and c.laddr.port == config.PORT and c.status == psutil.CONN_LISTEN and c.pid and c.pid != os.getpid():
            try:
                p = psutil.Process(c.pid)
                print(f"Chiudo la copia vecchia di Jarvis (pid {c.pid}, {p.name()})")
                p.terminate()
                p.wait(5)
                killed = True
            except psutil.Error:
                pass
    for _ in range(40):
        if not server_running():
            break
        time.sleep(0.25)
    return killed


def start_server():
    import uvicorn
    import server
    uvicorn.run(server.app, host=config.HOST, port=config.PORT, log_level="warning", log_config=None)


# ---------------------------------------------------------------- finestra
def ensure_extras():
    """Installa da solo i pacchetti nuovi se mancano (es. uiautomation, che rende l'agente schermo molto più preciso)."""
    import importlib.util
    missing = [p for p in ("uiautomation",) if importlib.util.find_spec(p) is None]
    if missing and platform.system() == "Windows":
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *missing], creationflags=NO_WINDOW_FLAG, timeout=300)
        except Exception as e:  # noqa: BLE001
            print("Installazione pacchetti non riuscita:", e)


def watchdog():
    """Se il server smette di rispondere per ~30 secondi, lo riavvio da solo (l'interfaccia si ricollega in automatico)."""
    time.sleep(60)
    misses = 0
    while True:
        time.sleep(10)
        misses = 0 if server_running() else misses + 1
        if misses >= 3:
            misses = 0
            try:
                subprocess.Popen([pythonw(), str(BASE / "jarvis_app.py"), "--restart"], cwd=str(BASE),
                                 creationflags=NO_WINDOW_FLAG)
                os._exit(0)
            except Exception as e:  # noqa: BLE001
                print("Watchdog: riavvio non riuscito:", e)


def _code_stamp() -> dict:
    files = list(BASE.glob("*.py")) + list((BASE / "web").glob("*.*"))
    out = {}
    for f in files:
        try:
            out[str(f)] = f.stat().st_mtime
        except OSError:
            pass
    return out


def auto_update():
    """AGGIORNAMENTO AUTOMATICO: se i file di Jarvis cambiano (un aggiornamento appena installato), aspetta che la copia
    sia finita e si riavvia da solo. L'interfaccia si ricarica senza rifare l'intro e Jarvis dice «aggiornamento completato»."""
    time.sleep(20)
    base = _code_stamp()
    while True:
        time.sleep(2)
        now = _code_stamp()
        if now == base:
            continue
        time.sleep(3)                                   # aspetto che tutti i file siano stati copiati
        while True:
            later = _code_stamp()
            if later == now:
                break
            now = later
            time.sleep(3)
        try:
            print("Aggiornamento rilevato: riavvio")
            subprocess.Popen([pythonw(), str(BASE / "jarvis_app.py"), "--restart", "--update"], cwd=str(BASE),
                             creationflags=NO_WINDOW_FLAG)
            os._exit(0)
        except Exception as e:  # noqa: BLE001
            print("Aggiornamento automatico non riuscito:", e)
            base = now


def find_browser() -> str | None:
    if SYSTEM == "Windows":
        cands = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        ]
    elif SYSTEM == "Darwin":
        cands = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                 "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    else:
        cands = [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")]
    return next((c for c in cands if c and Path(c).exists()), None)


def open_window():
    if SYSTEM == "Windows":  # se la finestra di Jarvis è già aperta (anche ridotta a icona) la riporto davanti
        try:
            import winkeys
            hwnd = winkeys.find_jarvis_window()
            if hwnd:
                winkeys.show_window(hwnd)
                return
        except Exception:  # noqa: BLE001
            pass
    exe = find_browser()
    if not exe:
        webbrowser.open(URL)
        return
    args = [exe, f"--app={URL}", "--no-first-run", "--no-default-browser-check",
            f"--user-data-dir={DATA / 'finestra'}",  # profilo dedicato: ricorda il permesso del microfono
            "--autoplay-policy=no-user-gesture-required",
            # resta sveglio anche quando è in background o ridotto a icona (microfono, voce, animazioni)
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows", "--disable-features=CalculateNativeWinOcclusion"]
    args += ["--start-fullscreen", "--start-maximized"] if config.FULLSCREEN else ["--window-size=1600,950"]
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- avvio automatico
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_FLAG = DATA / "avvio_automatico_scelto"


def ensure_autostart():
    """Attiva l'avvio con Windows al primo lancio (poi decide l'utente dal menu dell'icona)."""
    if SYSTEM != "Windows":
        return
    if AUTOSTART_FLAG.exists():
        if autostart_enabled():
            set_autostart(True)  # aggiorna il comando se la cartella è stata spostata
        return
    set_autostart(config.AUTOSTART)
    AUTOSTART_FLAG.write_text("impostato automaticamente", "utf-8")


def pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def autostart_enabled() -> bool:
    if SYSTEM != "Windows":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "JARVIS")
            return True
    except OSError:
        return False


def set_autostart(on: bool):
    if SYSTEM != "Windows":
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            # all'accensione apre direttamente la finestra a schermo intero
            winreg.SetValueEx(k, "JARVIS", 0, winreg.REG_SZ, f'"{pythonw()}" "{BASE / "jarvis_app.py"}" --login')
        else:
            try:
                winreg.DeleteValue(k, "JARVIS")
            except OSError:
                pass


# ---------------------------------------------------------------- icona sul desktop
def create_shortcut():
    load_icon()
    if SYSTEM != "Windows":
        print("Il collegamento automatico è disponibile su Windows. Su Mac/Linux usa start.sh.")
        return
    ps = f"""
$d = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$d\\JARVIS.lnk")
$s.TargetPath = '{pythonw()}'
$s.Arguments = '"{BASE / "jarvis_app.py"}"'
$s.WorkingDirectory = '{BASE}'
$s.IconLocation = '{ICON}'
$s.Description = 'J.A.R.V.I.S. assistente personale'
$s.Save()
$m = [Environment]::GetFolderPath('Programs')
Copy-Item "$d\\JARVIS.lnk" "$m\\JARVIS.lnk" -Force
"""
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], check=True)
    print("✅ Icona J.A.R.V.I.S. creata sul desktop e nel menu Start.")


# ---------------------------------------------------------------- icona di notifica
def run_tray():
    import pystray

    def on_open(icon, item):
        open_window()

    def on_toggle(icon, item):
        set_autostart(not autostart_enabled())
        AUTOSTART_FLAG.write_text("scelto dall'utente", "utf-8")

    def on_quit(icon, item):
        icon.stop()
        os._exit(0)

    def on_restart(icon, item):
        # avvia una copia nuova (che rilegge il .env) e chiude questa; la finestra aperta si ricollega da sola
        subprocess.Popen([pythonw(), str(BASE / "jarvis_app.py"), "--restart"], cwd=str(BASE), creationflags=NO_WINDOW_FLAG)
        icon.stop()
        os._exit(0)

    items = [pystray.MenuItem("Apri J.A.R.V.I.S.", on_open, default=True)]
    if SYSTEM == "Windows":
        items.append(pystray.MenuItem("Avvia con Windows", on_toggle, checked=lambda item: autostart_enabled()))
    items += [pystray.Menu.SEPARATOR,
              pystray.MenuItem("Riavvia (ricarica impostazioni)", on_restart),
              pystray.MenuItem("Spegni J.A.R.V.I.S.", on_quit)]
    pystray.Icon("jarvis", load_icon(), "J.A.R.V.I.S.", pystray.Menu(*items)).run()


def main():
    if "--shortcut" in sys.argv:
        create_shortcut()
        return
    if "--restart" in sys.argv:  # aspetto che la copia vecchia si sia chiusa
        for _ in range(40):
            if not server_running():
                break
            time.sleep(0.25)
    if server_running():
        # una copia è già accesa: la sostituisco sempre con una nuova, così le modifiche al .env valgono subito
        kill_old_server()
    load_icon()
    try:
        ensure_autostart()
    except Exception as e:  # noqa: BLE001
        print("Avvio automatico non impostato:", e)
    if "--login" in sys.argv:
        time.sleep(8)  # all'accensione lascio a Windows il tempo di collegarsi alla rete e all'audio
    threading.Thread(target=start_server, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=auto_update, daemon=True).start()
    threading.Thread(target=ensure_extras, daemon=True).start()
    try:
        import mini
        mini.start()          # le "corde vocali" che compaiono quando Jarvis va in background
    except Exception as e:  # noqa: BLE001
        print("Mini Jarvis non avviato:", e)
    for _ in range(120):  # aspetto che il server sia pronto (Kokoro può richiedere qualche secondo)
        if server_running():
            break
        time.sleep(0.5)
    if "--background" not in sys.argv and "--restart" not in sys.argv:
        open_window()
    try:
        run_tray()
    except Exception as e:  # noqa: BLE001  — senza area di notifica resto acceso comunque
        print("Area di notifica non disponibile:", e)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
