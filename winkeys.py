"""Tastiera e finestre di Windows (senza librerie esterne): serve a Jarvis per scrivere nelle app come faresti tu."""
from __future__ import annotations

import ctypes
import platform
import time

IS_WIN = platform.system() == "Windows"

VK = {"enter": 0x0D, "invio": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "ctrl": 0x11, "control": 0x11, "shift": 0x10,
      "alt": 0x12, "win": 0x5B, "down": 0x28, "up": 0x26, "left": 0x25, "right": 0x27, "giu": 0x28, "su": 0x26,
      "backspace": 0x08, "delete": 0x2E, "canc": 0x2E, "space": 0x20, "spazio": 0x20, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "pgup": 0x21, "pgdn": 0x22}
VK.update({chr(c).lower(): c for c in range(0x41, 0x5B)})          # a-z
VK.update({str(d): 0x30 + d for d in range(10)})                    # 0-9
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})                # f1-f24
VK.update({"windows": 0x5B, "start": 0x5B, "menu": 0x5D, "apps": 0x5D, "contestuale": 0x5D, "insert": 0x2D, "ins": 0x2D,
           "printscreen": 0x2C, "stamp": 0x2C, "prtsc": 0x2C, "capslock": 0x14, "numlock": 0x90, "scrolllock": 0x91,
           "pause": 0x13, "pausa_tasto": 0x13, "del": 0x2E, "return": 0x0D, "bksp": 0x08, "sinistra": 0x25, "destra": 0x27,
           "arrowleft": 0x25, "arrowright": 0x27, "arrowup": 0x26, "arrowdown": 0x28, "fine": 0x23, "inizio": 0x24,
           "lwin": 0x5B, "rwin": 0x5C, "lctrl": 0xA2, "rctrl": 0xA3, "lshift": 0xA0, "rshift": 0xA1, "lalt": 0xA4, "ralt": 0xA5, "altgr": 0xA5,
           "volumeup": 0xAF, "volume_su": 0xAF, "volumedown": 0xAE, "volume_giu": 0xAE, "volumemute": 0xAD, "muto": 0xAD,
           "medianext": 0xB0, "mediaprev": 0xB1, "mediastop": 0xB2, "mediaplay": 0xB3, "playpause": 0xB3,
           "browserback": 0xA6, "browserforward": 0xA7, "browserrefresh": 0xA8,
           "plus": 0xBB, "piu": 0xBB, "minus": 0xBD, "meno": 0xBD, "comma": 0xBC, "virgola": 0xBC, "period": 0xBE, "punto": 0xBE,
           "num0": 0x60, "num1": 0x61, "num2": 0x62, "num3": 0x63, "num4": 0x64, "num5": 0x65, "num6": 0x66, "num7": 0x67,
           "num8": 0x68, "num9": 0x69, "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D, "decimal": 0x6E, "divide": 0x6F})
# tasti "estesi": senza questo flag alcune app li confondono con il tastierino numerico
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0xA3, 0xA5, 0x6F, 0x2C,
            0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3, 0xA6, 0xA7, 0xA8}

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    def _send(items):
        arr = (INPUT * len(items))(*items)
        user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))

    def _k(vk=0, scan=0, flags=0):
        return INPUT(type=1, ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0))


def vk_of(key: str) -> tuple[int, bool]:
    """Codice del tasto (+ se serve Maiusc). Accetta nomi («enter», «f5», «win») o un carattere qualsiasi («?», «@», «è»)."""
    k = key.strip().lower()
    if k in VK:
        return VK[k], False
    if len(key.strip()) == 1 and IS_WIN:
        r = user32.VkKeyScanW(ctypes.c_wchar(key.strip()))
        if r != -1 and r & 0xFF != 0xFF:
            return r & 0xFF, bool(r & 0x100)
    raise KeyError(key)


def _kx(c, up=False):
    return _k(c, flags=(2 if up else 0) | (1 if c in EXTENDED else 0))


def press(*keys: str):
    """Combinazione di tasti, es. press('ctrl', 'k')."""
    codes = []
    for k in keys:
        c, sh = vk_of(k)
        if sh and VK["shift"] not in codes:
            codes.append(VK["shift"])
        codes.append(c)
    _send([_kx(c) for c in codes] + [_kx(c, True) for c in reversed(codes)])
    time.sleep(0.08)


def hold(key: str, seconds: float):
    """Tiene premuto un tasto (o una combinazione «shift+w») per qualche secondo, es. per giochi o selezioni lunghe."""
    codes = [vk_of(k)[0] for k in key.replace(" ", "").split("+") if k]
    _send([_kx(c) for c in codes])
    try:
        time.sleep(max(0.05, min(10.0, seconds)))
    finally:
        _send([_kx(c, True) for c in reversed(codes)])


def keys(spec: str) -> list[str]:
    """Sequenze complete: «ctrl+c, ctrl+v» · «tab x3» · «down*5» · «win+shift+s» · «alt+f4». Restituisce cosa ha premuto."""
    import re as _re
    done = []
    for part in [p.strip() for p in _re.split(r"[,;]| poi | then ", spec) if p.strip()]:
        n = 1
        m = _re.match(r"^(.*?)\s*(?:x|\*|×)\s*(\d{1,2})$", part)
        if m:
            part, n = m.group(1).strip(), min(50, int(m.group(2)))
        ks = [k for k in part.replace(" ", "").split("+") if k] if part not in ("+",) else ["plus"]
        for _ in range(n):
            press(*ks)
            time.sleep(0.05)
        done.append(part + (f" ×{n}" if n > 1 else ""))
    return done


def type_text(text: str, delay: float = 0.004):
    """Scrive qualsiasi testo (accenti ed emoji compresi). Gli a capo diventano spazi, per non inviare a metà."""
    text = text.replace("\r", " ").replace("\n", " ")
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        cu = int.from_bytes(data[i:i + 2], "little")
        _send([_k(scan=cu, flags=4), _k(scan=cu, flags=4 | 2)])
        if delay:
            time.sleep(delay)


def foreground_title() -> str:
    h = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, buf, 512)
    return buf.value


def find_window(title_part: str):
    title_part = title_part.lower()
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if title_part in buf.value.lower() and "j.a.r.v.i.s" not in buf.value.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def focus(title_part: str, timeout: float = 8.0) -> bool:
    """Porta in primo piano la finestra il cui titolo contiene title_part."""
    end = time.time() + timeout
    while time.time() < end:
        hwnd = find_window(title_part)
        if hwnd:
            if user32.IsIconic(hwnd):          # SOLO se ridotta a icona: così una finestra massimizzata resta a schermo intero
                user32.ShowWindow(hwnd, 9)
            elif not user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, 5)
            _send([_k(VK["alt"]), _k(VK["alt"], flags=2)])  # sblocca il cambio di finestra in primo piano
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.35)
            if title_part.lower() in foreground_title().lower():
                return True
        time.sleep(0.4)
    return False


def find_jarvis_window():
    """La finestra dell'app di Jarvis (il titolo è esattamente J.A.R.V.I.S.)."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value.strip() == "J.A.R.V.I.S.":
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def show_window(hwnd):
    """Riporta una finestra in primo piano (anche se era ridotta a icona)."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    else:
        user32.ShowWindow(hwnd, 5)
    _send([_k(VK["alt"]), _k(VK["alt"], flags=2)])
    user32.SetForegroundWindow(hwnd)


BROWSERS = ("firefox", "chrome", "msedge", "brave", "opera", "vivaldi", "arc", "zen", "librewolf", "waterfox")


def window_exe(hwnd) -> str:
    import psutil
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower()
    except Exception:  # noqa: BLE001
        return ""


def window_title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value.strip()


def user_window():
    """La finestra su cui sta lavorando l'utente: quella davanti, oppure — se davanti c'è la HUD di Jarvis — quella subito
    sotto. Mai Jarvis, la barra delle applicazioni, il desktop o le finestrelle di servizio."""
    jw = find_jarvis_window()

    def ok(h):
        if not h or h == jw or not user32.IsWindowVisible(h) or user32.IsIconic(h) or user32.GetWindow(h, 4):
            return False
        if user32.GetWindowLongW(h, -20) & 0x80:          # WS_EX_TOOLWINDOW (Mini Jarvis, overlay…)
            return False
        t = window_title(h)
        return bool(t) and t not in ("Program Manager", "J.A.R.V.I.S.") and "j.a.r.v.i.s" not in t.lower()

    h = user32.GetForegroundWindow()
    if ok(h):
        return h
    h = user32.GetWindow(h or jw or user32.GetForegroundWindow(), 2)   # GW_HWNDNEXT: scendo nell'ordine delle finestre
    for _ in range(400):
        if not h:
            break
        if ok(h):
            return h
        h = user32.GetWindow(h, 2)
    return None


def force_foreground(h, tries: int = 4) -> bool:
    """Porta DAVVERO una finestra in primo piano (Windows spesso blocca SetForegroundWindow): se davanti c'è la HUD di
    Jarvis si riduce a icona, poi uso il trucco dell'input condiviso tra thread. True = ora è davanti."""
    if not h:
        return False
    jw = find_jarvis_window()
    if jw and user32.GetForegroundWindow() == jw and h != jw:
        user32.ShowWindow(jw, 6)
        time.sleep(0.35)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for _ in range(tries):
        if user32.GetForegroundWindow() == h:
            return True
        if user32.IsIconic(h):
            user32.ShowWindow(h, 9)
        fg = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        me = k32.GetCurrentThreadId()
        attached = bool(fg_tid and fg_tid != me and user32.AttachThreadInput(me, fg_tid, True))
        try:
            _send([_k(VK["alt"]), _k(VK["alt"], flags=2)])
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
            user32.SetActiveWindow(h)
        finally:
            if attached:
                user32.AttachThreadInput(me, fg_tid, False)
        time.sleep(0.25)
    return user32.GetForegroundWindow() == h


def is_browser(hwnd) -> bool:
    exe = window_exe(hwnd)
    return any(exe.startswith(b) for b in BROWSERS)


# ---------------------------------------------------------------- mouse
def virtual_screen() -> tuple[int, int, int, int]:
    """(sinistra, alto, larghezza, altezza) di tutti i monitor insieme, in pixel reali."""
    g = user32.GetSystemMetrics
    return g(76), g(77), g(78), g(79)


def _mouse(flags: int, data: int = 0):
    _send([INPUT(type=0, mi=MOUSEINPUT(dx=0, dy=0, mouseData=data & 0xFFFFFFFF, dwFlags=flags, time=0, dwExtraInfo=0))])


def glide(x: int, y: int, ms: float = 170):
    """Sposta il cursore in modo fluido e visibile fino a (x, y): curva morbida, accelera e frena come una mano vera."""
    import ctypes
    from ctypes import wintypes
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    x0, y0, x, y = p.x, p.y, int(x), int(y)
    dist = ((x - x0) ** 2 + (y - y0) ** 2) ** .5
    if dist < 3:
        return
    steps = max(8, min(28, int(dist / 40)))
    dur = min(.32, max(.09, ms / 1000 * (0.6 + dist / 2000)))
    # leggera curva (punto di controllo spostato di lato) per un movimento naturale
    cx, cy = (x0 + x) / 2 - (y - y0) * .08, (y0 + y) / 2 + (x - x0) * .08
    for i in range(1, steps + 1):
        t = i / steps
        e = t * t * (3 - 2 * t)                                   # accelera e frena
        px = (1 - e) ** 2 * x0 + 2 * (1 - e) * e * cx + e * e * x
        py = (1 - e) ** 2 * y0 + 2 * (1 - e) * e * cy + e * e * y
        user32.SetCursorPos(int(px), int(py))
        time.sleep(dur / steps)
    user32.SetCursorPos(x, y)


CAPTION_NAMES = ("chiudi", "close", "riduci a icona", "minimize", "minimizza", "ingrandisci", "maximize", "ripristina",
                 "restore", "ripristina giù", "restore down")
LAST_BLOCK: dict = {}


def caption_hit(x: int, y: int) -> str | None:
    """Il punto è un pulsante della barra del titolo (Chiudi / Riduci / Ingrandisci) di una finestra?
    1) chiedo alla finestra stessa (WM_NCHITTEST), 2) UI Automation sul punto, vicino al bordo alto della finestra."""
    try:
        pt = wintypes.POINT(int(x), int(y))
        h = user32.WindowFromPoint(pt)
        root = user32.GetAncestor(h, 2) if h else 0
        if not root:
            return None
        lp = (int(y) & 0xFFFF) << 16 | (int(x) & 0xFFFF)
        ht = user32.SendMessageW(root, 0x0084, 0, lp)
        if ht in (20, 21):
            return "Chiudi"
        if ht in (8, 9):
            return "Riduci/Ingrandisci"
        r = wintypes.RECT()
        user32.GetWindowRect(root, ctypes.byref(r))
        if int(y) - r.top > 60 or r.right - int(x) > 260:
            return None                                  # i pulsanti della finestra stanno in alto a destra
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            c = auto.ControlFromPoint(int(x), int(y))
            nm = (c.Name or "").strip().lower() if c else ""
            if c and c.ControlTypeName == "ButtonControl" and nm in CAPTION_NAMES:
                return c.Name
    except Exception:  # noqa: BLE001
        return None
    return None


def click(x: int, y: int, button: str = "left", double: bool = False, allow_caption: bool = False):
    """Clic con il cursore. NON clicca mai Chiudi/Riduci/Ingrandisci di una finestra, salvo allow_caption=True
    (solo quando l'utente ha chiesto proprio di chiudere/ridurre una finestra)."""
    if not allow_caption:
        cap = caption_hit(x, y)
        if cap:
            LAST_BLOCK.update({"x": int(x), "y": int(y), "what": cap, "t": time.time()})
            import logging
            logging.getLogger("jarvis.azioni").info("AZIONE BLOCCATA clic su «%s» della finestra @(%d, %d)", cap, x, y)
            return False
    try:
        glide(x, y)
    except Exception:  # noqa: BLE001
        user32.SetCursorPos(int(x), int(y))
    time.sleep(0.06)
    down, up = {"right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}.get(button, (0x0002, 0x0004))
    for _ in range(2 if double else 1):
        _mouse(down)
        time.sleep(0.04)
        _mouse(up)
        time.sleep(0.09)
    return True


def mouse_button(button: str = "left", up: bool = False):
    flags = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[button]
    _mouse(flags[1] if up else flags[0])


def click_mod(x: int, y: int, mods=("ctrl",)):
    """Clic tenendo premuti dei tasti (es. ctrl+maiusc+clic = apri il link in una scheda nuova e vai lì)."""
    glide(x, y)
    time.sleep(0.05)
    codes = [VK[m] for m in mods]
    _send([_kx(c) for c in codes])
    try:
        time.sleep(0.04)
        mouse_button("left")
        time.sleep(0.04)
        mouse_button("left", up=True)
    finally:
        time.sleep(0.04)
        _send([_kx(c, True) for c in reversed(codes)])


def drag(x1: int, y1: int, x2: int, y2: int, button: str = "left"):
    """Trascina: preme su (x1,y1), si sposta fluido fino a (x2,y2), rilascia. Per spostare file, finestre, cursori, selezioni."""
    glide(x1, y1)
    time.sleep(0.08)
    mouse_button(button)
    time.sleep(0.12)
    glide(x2, y2, ms=380)
    time.sleep(0.12)
    mouse_button(button, up=True)


def cursor_pos() -> tuple[int, int]:
    from ctypes import wintypes as _w
    p = _w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def scroll(amount: int, x: int | None = None, y: int | None = None):
    """amount > 0 = su, < 0 = giù (in 'scatti' della rotellina)."""
    if x is not None and y is not None:
        try:
            glide(x, y)
        except Exception:  # noqa: BLE001
            user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
    for _ in range(abs(int(amount))):
        _mouse(0x0800, 120 if amount > 0 else -120)
        time.sleep(0.04)


def hotkey(combo: str):
    """Es. 'ctrl+l', 'alt+left', 'enter', 'ctrl+shift+t', anche sequenze 'ctrl+a, ctrl+c' e ripetizioni 'tab x3'."""
    try:
        return keys(combo)
    except KeyError:
        ks = [k.strip().lower() for k in combo.replace(" ", "+").split("+") if k.strip()]
        ks = [k for k in ks if k in VK]
        if ks:
            press(*ks)
        return ks


def find_app_window(name: str):
    """Finestra di un'app cercando nel titolo O nel nome del programma (es. 'whatsapp', 'discord', 'spotify')."""
    import psutil
    n = name.lower().strip()
    best = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):   # 4 = GW_OWNER: salto i popup
            return True
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        title = buf.value.strip()
        if not title or "j.a.r.v.i.s" in title.lower():
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            exe = psutil.Process(pid.value).name().lower()
        except Exception:  # noqa: BLE001
            exe = ""
        tl = title.lower()
        score = 3 if tl == n else 2 if tl.startswith(n) or exe.startswith(n) else 1 if n in tl.split(" - ")[-1] or n in exe else 0
        if score:
            best.append((score, hwnd))
        return True

    user32.EnumWindows(cb, 0)
    return max(best)[1] if best else None


def window_action(hwnd, action: str):
    """maximize / minimize / restore / close / focus."""
    if action == "maximize":
        user32.ShowWindow(hwnd, 3)
        _send([_k(VK["alt"]), _k(VK["alt"], flags=2)])
        user32.SetForegroundWindow(hwnd)
    elif action == "minimize":
        user32.ShowWindow(hwnd, 6)
    elif action == "restore":
        user32.ShowWindow(hwnd, 9)
    elif action == "close":
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    else:
        show_window(hwnd)
