"""Mini Jarvis: quando l'app va in background compare una piccola "voce" olografica — solo le corde vocali —
in un angolo dello schermo, oppure attaccata al cursore del mouse.

- Compare da sola quando la finestra di Jarvis è ridotta a icona (a voce, o quando apre app e siti).
- Sparisce appena Jarvis torna in primo piano.
- Modalità "angolo": clic = riporta Jarvis a schermo intero; trascina = sposta (la posizione viene ricordata).
- Modalità "cursore": segue il mouse ed è "trasparente ai clic" (non intralcia mai).
- Si anima in base allo stato: ascolto (respiro leggero), elaborazione (onda che scorre), risposta (barre vive
  guidate dal volume reale della voce, se disponibile), stand-by (linea spenta).

Gira in un thread dell'app (jarvis_app.py) con tkinter, incluso in Python per Windows.
"""
from __future__ import annotations

import math
import random
import threading
import time

# Stato condiviso, aggiornato dal server (server.py → MINI)
STATE = {"state": "idle", "level": 0.0, "t": 0.0, "agent": False}

N_BARS = 26
KEY = "#010203"          # colore "chiave": diventa trasparente


# ---------------------------------------------------------------- animazione (pura, testabile)
def bar_heights(state: str, t: float, level: float | None, n: int = N_BARS, seed: list[float] | None = None) -> list[float]:
    """Altezze delle barre (0-1). level=None → nessun dato audio recente: uso un ritmo sintetico."""
    seed = seed or [0.0] * n
    out = []
    mid = (n - 1) / 2
    for i in range(n):
        d = abs(i - mid) / mid                        # 0 al centro, 1 ai bordi
        env = math.cos(d * math.pi / 2) ** 1.4        # le barre centrali sono più alte, come una voce
        if state == "speaking":
            lv = level if level is not None else 0.42 + 0.3 * abs(math.sin(t * 6.1)) * (0.6 + 0.4 * math.sin(t * 2.3 + 1))
            wob = 0.55 + 0.45 * math.sin(t * 13 + i * 0.9 + seed[i] * 6)
            h = 0.12 + env * min(1.0, lv * 1.35) * wob
        elif state == "thinking":
            wave = 0.5 + 0.5 * math.sin(t * 7 - i * 0.55)
            h = 0.1 + env * 0.45 * wave ** 3
        elif state == "listening":
            h = 0.08 + env * (0.1 + 0.06 * math.sin(t * 2.2 + i * 0.35))
        elif state == "standby":
            h = 0.05 + env * 0.03 * (0.5 + 0.5 * math.sin(t * 0.9))
        else:
            h = 0.06 + env * 0.06
        out.append(max(0.03, min(1.0, h)))
    return out


def _mix(hex_color: str, k: float) -> str:
    """Scurisce un colore verso il nero (k=1 originale, k=0 nero): per il finto bagliore."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (max(2, int(r * k)), max(2, int(g * k)), max(3, int(b * k)))


# ---------------------------------------------------------------- finestra
class Mini(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="mini-jarvis")
        self.visible = False
        self.drag = None
        self.seed = [random.random() for _ in range(N_BARS)]
        self.cur = [0.05] * N_BARS
        self.cfg_at = 0.0
        self.cfg = {"mode": "angolo", "corner": "basso-destra", "opacity": 85, "accent": "#00e5ff", "x": -1, "y": -1}
        self.check_at = 0.0
        self.minimized = False
        self.cx = self.cy = None

    # ---- impostazioni (PERSONALIZZA → ASPETTO)
    def _load_cfg(self):
        try:
            import settings
            s = settings.load()
            a = s["appearance"]
            accent = a["accent"]
            try:
                import server
                if server.brain.mode == "therapist":
                    accent = "#ffb36b"
            except Exception:  # noqa: BLE001
                pass
            self.cfg = {"mode": a.get("mini", "angolo"), "corner": a.get("mini_corner", "basso-destra"),
                        "opacity": a.get("mini_opacity", 85), "accent": accent,
                        "x": a.get("mini_x", -1), "y": a.get("mini_y", -1)}
        except Exception:  # noqa: BLE001
            pass

    def run(self):
        try:
            import tkinter as tk
        except ImportError:
            print("Mini Jarvis non disponibile: tkinter non è installato con Python.")
            return
        import ctypes
        self.user32 = ctypes.windll.user32
        root = self.root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        root.attributes("-transparentcolor", KEY)
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        self.W, self.H = int(200 * self.scale), int(64 * self.scale)
        self.cv = tk.Canvas(root, width=self.W, height=self.H, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack()
        self.glow = [self.cv.create_line(0, 0, 0, 0, capstyle="round") for _ in range(N_BARS)]
        self.bars = [self.cv.create_line(0, 0, 0, 0, capstyle="round") for _ in range(N_BARS)]
        self.cv.bind("<ButtonPress-1>", self._press)
        self.cv.bind("<B1-Motion>", self._motion)
        self.cv.bind("<ButtonRelease-1>", self._release)
        self.cv.bind("<Button-3>", lambda e: self._hide())
        self._load_cfg()
        root.update_idletasks()
        try:   # escluso dagli screenshot: non disturba la vista di Jarvis né le catture dell'utente
            self.user32.SetWindowDisplayAffinity(self.user32.GetParent(root.winfo_id()), 0x11)
        except Exception:  # noqa: BLE001
            pass
        self.ct = None
        self._tick()
        root.mainloop()

    # ---- trascina / clic
    def _press(self, e):
        self.drag = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y(), False)

    def _motion(self, e):
        if not self.drag:
            return
        x0, y0, wx, wy, moved = self.drag
        if abs(e.x_root - x0) + abs(e.y_root - y0) > 5:
            moved = True
        self.drag = (x0, y0, wx, wy, moved)
        if moved:
            self.root.geometry(f"+{wx + e.x_root - x0}+{wy + e.y_root - y0}")

    def _release(self, e):
        if not self.drag:
            return
        moved = self.drag[4]
        self.drag = None
        if moved:   # ricordo la posizione scelta
            try:
                import settings
                settings.update({"appearance": {"mini_x": self.root.winfo_x(), "mini_y": self.root.winfo_y()}})
            except Exception:  # noqa: BLE001
                pass
        else:       # clic: torna Jarvis a schermo intero
            threading.Thread(target=self._restore, daemon=True).start()

    @staticmethod
    def _restore():
        try:
            import pc
            pc.jarvis_window("restore")
        except Exception:  # noqa: BLE001
            pass

    def _hide(self):
        self.visible = False
        self.root.withdraw()

    # ---- posizione
    def _place(self):
        import ctypes
        from ctypes import wintypes
        mode = self.cfg["mode"]
        if mode == "cursore":
            pt = wintypes.POINT()
            self.user32.GetCursorPos(ctypes.byref(pt))
            tx, ty = pt.x + int(26 * self.scale), pt.y + int(18 * self.scale)
            if self.cx is None:
                self.cx, self.cy = tx, ty
            self.cx += (tx - self.cx) * 0.25        # lo segue morbido, con un filo di ritardo
            self.cy += (ty - self.cy) * 0.25
            self.root.geometry(f"+{int(self.cx)}+{int(self.cy)}")
            return
        if self.drag:
            return
        if self.cfg["x"] >= 0 and self.cfg["y"] >= 0:
            self.root.geometry(f"+{self.cfg['x']}+{self.cfg['y']}")
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        m = int(24 * self.scale)
        c = self.cfg["corner"]
        x = m if "sinistra" in c else sw - self.W - m
        y = m if "alto" in c else sh - self.H - int(64 * self.scale)   # sopra la barra delle applicazioni
        self.root.geometry(f"+{x}+{y}")

    def _clickthrough(self, on: bool):
        hwnd = self.user32.GetParent(self.root.winfo_id())
        ex = self.user32.GetWindowLongW(hwnd, -20)
        ex = (ex | 0x80000 | 0x20) if on else (ex & ~0x20)
        self.user32.SetWindowLongW(hwnd, -20, ex)

    # ---- ciclo a ~40 fps
    def _tick(self):
        now = time.time()
        try:
            if now - self.cfg_at > 2:
                self.cfg_at = now
                self._load_cfg()
                self.root.attributes("-alpha", max(0.3, min(1.0, self.cfg["opacity"] / 100)))
            if now - self.check_at > 0.4:
                self.check_at = now
                import winkeys
                h = winkeys.find_jarvis_window()
                self.minimized = bool(h and self.user32.IsIconic(h))
            want = self.minimized and self.cfg["mode"] != "spento"
            if want and not self.visible:
                self.visible = True
                self.cx = None
                self._place()
                self.root.deiconify()
                self.root.attributes("-topmost", True)
                self.ct = None
            elif not want and self.visible:
                self._hide()
            if self.visible:
                ct = self.cfg["mode"] == "cursore" or STATE.get("agent", False)   # mentre l'agente clicca non intralcia
                if ct != self.ct:
                    self.ct = ct
                    self._clickthrough(ct)
                self._place()
                self._draw(now)
        except Exception as e:  # noqa: BLE001
            print("mini:", e)
        self.root.after(25, self._tick)

    def _draw(self, now: float):
        st = STATE["state"]
        lv = STATE["level"] if now - STATE["t"] < 0.35 else None
        target = bar_heights(st, now, lv, N_BARS, self.seed)
        k_up, k_down = 0.55, 0.18                       # sale veloce, scende morbido
        self.cur = [c + (t - c) * (k_up if t > c else k_down) for c, t in zip(self.cur, target)]
        accent = self.cfg["accent"]
        dim = st in ("standby", "idle")
        col = _mix(accent, 0.45 if dim else 1.0)
        gcol = _mix(accent, 0.22 if dim else 0.35)
        step = self.W / N_BARS
        w = max(2, int(step * 0.42))
        cy = self.H / 2
        for i, h in enumerate(self.cur):
            x = step * (i + 0.5)
            half = max(1.5, h * (self.H / 2 - 4 * self.scale))
            self.cv.coords(self.glow[i], x, cy - half - 2, x, cy + half + 2)
            self.cv.itemconfigure(self.glow[i], width=w + int(5 * self.scale), fill=gcol)
            self.cv.coords(self.bars[i], x, cy - half, x, cy + half)
            self.cv.itemconfigure(self.bars[i], width=w, fill=col)


_mini: Mini | None = None


def start():
    """Avvia il Mini Jarvis (solo su Windows)."""
    global _mini
    import platform
    if platform.system() != "Windows" or _mini:
        return
    _mini = Mini()
    _mini.start()
