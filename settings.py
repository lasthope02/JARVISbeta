"""Impostazioni modificabili dal menu PERSONALIZZA (salvate in data/settings.json).

I valori del file .env fanno da base; quelli scelti dal menu hanno la precedenza.
"""
from __future__ import annotations

import copy
import json
import re
import threading

import config

PATH = config.DATA / "settings.json"
_lock = threading.RLock()

PERSONALITIES = {
    "maggiordomo": ("Maggiordomo britannico",
                    "elegante, calmo e impeccabile come un maggiordomo britannico, con un filo di ironia garbata"),
    "stark": ("Ironico alla Tony Stark",
              "brillante, spiritoso e ironico, con battute pronte e un pizzico di sfacciataggine alla Tony Stark, ma sempre efficiente"),
    "amico": ("Amico fidato",
              "caloroso, informale e alla mano, come un amico fidato; dai del tu all'utente e usa un linguaggio colloquiale"),
    "professionale": ("Professionale",
                      "formale, preciso e professionale, essenziale e senza battute"),
    "sarcastico": ("Sarcastico",
                   "sarcastico e pungente, con umorismo secco e frecciatine, ma mai offensivo e sempre davvero d'aiuto"),
    "motivatore": ("Motivatore",
                   "energico, positivo e motivante come un coach, sempre pronto a spronare l'utente"),
    "zen": ("Calmo e zen",
            "pacato, sereno e rassicurante, con un tono riflessivo e gentile"),
}

LENGTHS = {
    "operativo": ("operativo: per le azioni conferma in al massimo 6-8 parole (es. «Discord aperto.», «Volume al 30.»); "
                  "per le domande rispondi in una o due frasi dirette, senza preamboli né domande finali. "
                  "Approfondisci solo se l'utente dice «spiegami», «perché» o «dimmi di più»"),
    "breve": "brevissimo: una o due frasi al massimo",
    "normale": "conciso ma mai secco: di norma da due a quattro frasi ben costruite, con personalità",
    "dettagliata": "esauriente quando serve, anche diverse frasi, ma sempre scorrevole da ascoltare",
}

VOICES = {
    "kokoro": [("im_nicola", "Nicola · maschile"), ("if_sara", "Sara · femminile")],
    "edge": [("it-IT-DiegoNeural", "Diego · maschile"), ("it-IT-GiuseppeMultilingualNeural", "Giuseppe · maschile"),
             ("it-IT-IsabellaNeural", "Isabella · femminile"), ("it-IT-ElsaNeural", "Elsa · femminile")],
    "browser": [("auto", "Voce di sistema")],
}

# Cursori del carattere (0-10): ognuno diventa una riga di istruzioni per il cervello
TRAITS = {
    "formality":  ("Formalità", ["informale e colloquiale, dai del tu", "abbastanza informale", "cortese ma rilassato",
                                 "formale ed elegante", "formalissimo, da maggiordomo di corte"]),
    "irony":      ("Ironia", ["mai ironico", "ironia rarissima", "un filo di ironia ogni tanto", "ironico spesso", "ironia costante e brillante"]),
    "sarcasm":    ("Sarcasmo", ["mai sarcastico", "sarcasmo appena accennato", "qualche frecciatina", "pungente",
                                "sarcastico e tagliente (mai offensivo)"]),
    "warmth":     ("Calore", ["distaccato e neutro", "cordiale", "caloroso", "affettuoso", "molto affettuoso e protettivo"]),
    "confidence": ("Sicurezza", ["prudente, esprimi i dubbi", "misurato", "sicuro", "molto deciso", "assertivo: dai la tua risposta senza esitare"]),
    "initiative": ("Iniziativa", ["fai solo quello che ti chiedono, mai proposte", "proponi qualcosa solo se è davvero utile",
                                 "ogni tanto suggerisci il passo successivo", "proponi spesso idee e passi successivi",
                                 "anticipa sempre i bisogni dell'utente"]),
}


def traits_text(c: dict) -> str:
    out = []
    for k, (_, levels) in TRAITS.items():
        v = max(0, min(10, int(c.get(k, 5))))
        out.append(levels[min(4, v * 5 // 11)])
    return "; ".join(out)


# Profili rapidi ("Jarvis, modalità notte"): cambiano carattere, voce e (volendo) il volume del PC
PROFILES = {
    "standard": {"label": "Standard", "patch": {}, "note": "", "volume": None},
    "lavoro":   {"label": "Lavoro", "patch": {"character": {"length": "operativo", "formality": 7, "irony": 2, "sarcasm": 0,
                                                             "initiative": 4}},
                 "note": "Profilo LAVORO: preciso, efficiente, zero battute, priorità alla produttività.", "volume": None},
    "gaming":   {"label": "Gaming", "patch": {"character": {"length": "operativo", "formality": 2, "irony": 7, "sarcasm": 5,
                                                             "initiative": 2}},
                 "note": "Profilo GAMING: rapidissimo, tono da compagno di squadra, gergo da gamer, non disturbare durante la partita.",
                 "volume": None},
    "notte":    {"label": "Notte", "patch": {"character": {"length": "operativo", "irony": 2, "sarcasm": 0, "warmth": 7},
                                             "voice": {"speed": 0.92}},
                 "note": "Profilo NOTTE: parla piano, con calma, frasi cortissime.", "volume": 25},
}
PROFILE_KEYS = {"character": ["length", "formality", "irony", "sarcasm", "warmth", "confidence", "initiative"], "voice": ["speed"]}

BROWSERS = {"firefox": "Firefox", "chrome": "Google Chrome", "edge": "Microsoft Edge", "brave": "Brave",
            "opera": "Opera", "predefinito": "Browser predefinito di Windows"}

DEFAULTS = {
    "appearance": {"accent": "#00e5ff", "grid": 50, "scanlines": True, "glow": 70, "speed": 1.0, "scale": 1.0,
                   "intro": "horror", "fx": 60, "hudfx": True,
                   "mini": "angolo", "mini_corner": "basso-destra", "mini_opacity": 85, "mini_x": -1, "mini_y": -1,
                   "show_left": True, "show_right": True, "show_quick": True},
    "character": {"personality": "maggiordomo", "length": "operativo", "user_name": config.USER_NAME,
                  "user_title": config.USER_TITLE, "humor": 1, "extra": "",
                  "formality": 6, "irony": 4, "sarcasm": 1, "warmth": 5, "confidence": 7, "initiative": 3,
                  "greet_phrases": "", "confirm_phrases": "", "farewell_phrases": "", "profile": "standard"},
    "voice": {"engine": "auto", "kokoro_voice": config.KOKORO_VOICE, "edge_voice": config.EDGE_VOICE, "speed": 1.2,
              "pitch": int(re.sub(r"[^-+0-9]", "", config.EDGE_PITCH) or 0), "robot_boot": True, "live_voice": "Charon", "live_fx": True, "live_fx_amount": 40, "live_style": "jarvis"},
    "listening": {"standby_seconds": config.STANDBY_SECONDS, "wake_words": ", ".join(config.WAKE_WORDS),
                  "barge_in": True, "fast_end": True, "clap": True, "clap_sens": 1.0},
    "info": {"city": config.CITY, "briefing_times": ", ".join(config.BRIEFING_TIMES), "browser": config.env("BROWSER", "firefox"),
             "steam_account": config.env("STEAM_ACCOUNT", ""), "screen_vision": True, "proactive": True,
             "auto_background": True, "screen_watch": True, "live_screen": True,
             "lang": "it"},
}


# Voce BLOCCATA: non si cambia né da PERSONALIZZA né a voce (tutte le modifiche passano da qui e vengono riportate a questi valori).
# Live: Charon, tono J.A.R.V.I.S., filtro IA al 40%. Riserva (Edge): Giuseppe, tono -16, velocità 1,2.
LOCKED_VOICE = {"live_voice": "Charon", "live_style": "jarvis", "live_fx": True, "live_fx_amount": 40,
                "engine": "edge", "edge_voice": "it-IT-GiuseppeMultilingualNeural", "speed": 1.2, "pitch": -16,
                "robot_boot": True}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for sec, vals in (extra or {}).items():
        if sec in out and isinstance(vals, dict):
            out[sec].update({k: v for k, v in vals.items() if k in out[sec]})
    return out


def load() -> dict:
    with _lock:
        try:
            saved = json.loads(PATH.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            saved = {}
        if saved and saved.get("_v", 1) < 6:  # aggiornamenti: intro olografica (v3), risposte "operative" (v4)
            if saved.get("_v", 1) < 3:
                saved.setdefault("appearance", {})["intro"] = "hud"
            if saved.get("_v", 1) < 4:
                ch = saved.setdefault("character", {})
                if ch.get("length", "normale") == "normale":
                    ch["length"] = "operativo"
            if saved.get("_v", 1) < 5:
                vo = saved.setdefault("voice", {})      # v5: velocità della voce 1,2x (scelta dell'utente)
                vo["speed"] = 1.2
            saved.setdefault("appearance", {})["intro"] = "horror"   # v6: intro BREACH (horror cyberpunk a pixel)
            saved["_v"] = 6
            try:
                PATH.write_text(json.dumps(saved, ensure_ascii=False, indent=2), "utf-8")
            except OSError:
                pass
        out = _merge(DEFAULTS, saved)
        out["voice"].update(LOCKED_VOICE)        # voce fissa anche per impostazioni vecchie o modificate a mano
        return out


def _clean(s: dict) -> dict:
    a, c, v, li, inf = s["appearance"], s["character"], s["voice"], s["listening"], s["info"]
    if inf.get("lang") not in ("it", "en"):
        inf["lang"] = "it"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(a["accent"])):
        a["accent"] = DEFAULTS["appearance"]["accent"]
    if a["intro"] not in ("horror", "hud", "mecha", "completa", "breve", "nessuna"):
        a["intro"] = "horror"
    a["hudfx"] = bool(a.get("hudfx", True))
    for k, lo, hi in (("grid", 0, 100), ("glow", 0, 100), ("fx", 0, 100)):
        a[k] = max(lo, min(hi, int(a[k])))
    a["speed"] = max(0.25, min(3.0, float(a["speed"])))
    if a.get("mini") not in ("angolo", "cursore", "spento"):
        a["mini"] = "angolo"
    if a.get("mini_corner") not in ("basso-destra", "basso-sinistra", "alto-destra", "alto-sinistra"):
        a["mini_corner"] = "basso-destra"
        a["mini_x"] = a["mini_y"] = -1
    a["mini_opacity"] = max(30, min(100, int(a.get("mini_opacity", 85))))
    a["mini_x"], a["mini_y"] = int(a.get("mini_x", -1)), int(a.get("mini_y", -1))
    a["scale"] = max(0.6, min(1.6, float(a["scale"])))
    if c["personality"] not in PERSONALITIES:
        c["personality"] = "maggiordomo"
    if c["length"] not in LENGTHS:
        c["length"] = "normale"
    c["humor"] = max(0, min(3, int(c["humor"])))
    for k in TRAITS:
        c[k] = max(0, min(10, int(c.get(k, 5))))
    for k in ("greet_phrases", "confirm_phrases", "farewell_phrases"):
        c[k] = str(c.get(k, ""))[:600]
    if c.get("profile") not in PROFILES:
        c["profile"] = "standard"
    li["barge_in"] = bool(li.get("barge_in", True))
    li["fast_end"] = bool(li.get("fast_end", True))
    li["clap"] = bool(li.get("clap", True))
    li["clap_sens"] = max(0.4, min(2.5, float(li.get("clap_sens", 1.0))))
    inf["proactive"] = bool(inf.get("proactive", True))
    inf["auto_background"] = bool(inf.get("auto_background", True))
    inf["screen_watch"] = bool(inf.get("screen_watch", True))
    inf["live_screen"] = bool(inf.get("live_screen", True))
    c["extra"] = str(c["extra"])[:1500]
    c["user_title"] = str(c["user_title"]).strip()[:40] or "signore"
    c["user_name"] = str(c["user_name"]).strip()[:40]
    v["speed"] = max(0.6, min(1.6, float(v["speed"])))
    if v["engine"] not in ("auto", "kokoro", "edge"):
        v["engine"] = "auto"
    v["pitch"] = max(-20, min(20, int(v["pitch"])))
    v["robot_boot"] = bool(v.get("robot_boot", True))
    if v.get("live_voice") not in ("Charon", "Orus", "Fenrir", "Puck", "Kore", "Aoede", "Zephyr", "Leda",
                                   "Iapetus", "Algenib", "Rasalgethi", "Sadaltager", "Schedar", "Umbriel"):
        v["live_voice"] = "Charon"
    v["live_fx"] = bool(v.get("live_fx", True))
    try:
        v["live_fx_amount"] = max(0, min(100, int(v.get("live_fx_amount", 85))))
    except (TypeError, ValueError):
        v["live_fx_amount"] = 85
    if v.get("live_style") not in ("jarvis", "naturale"):
        v["live_style"] = "jarvis"
    v.update(LOCKED_VOICE)                       # voce fissa
    li["standby_seconds"] = max(15, min(3600, int(li["standby_seconds"])))
    times = [f"{int(h):02d}:{m}" for h, m in re.findall(r"\b(\d{1,2})[:.]([0-5]\d)\b", str(inf["briefing_times"])) if int(h) < 24]
    inf["briefing_times"] = ", ".join(dict.fromkeys(times))  # vuoto = nessun briefing
    inf["city"] = str(inf["city"]).strip()[:60] or config.CITY
    inf["steam_account"] = str(inf.get("steam_account", "")).strip()[:64]
    inf["screen_vision"] = bool(inf.get("screen_vision", True))
    if inf["browser"] not in BROWSERS:
        inf["browser"] = "firefox"
    return s


def update(changes: dict) -> dict:
    with _lock:
        s = _clean(_merge(load(), changes))
        PATH.write_text(json.dumps({**s, "_v": 6}, ensure_ascii=False, indent=2), "utf-8")
        return s


def reset() -> dict:
    with _lock:
        PATH.unlink(missing_ok=True)
        return load()


# ---------------------------------------------------------------- scorciatoie
def get(section: str, key: str):
    return load()[section][key]


def title() -> str:
    t = get("character", "user_title")
    if lang() == "en" and t.strip().lower() in ("signore", "signora", "capo", "sir", ""):
        return "sir"
    return t


def lang() -> str:
    """Lingua scelta all'avvio: "it" oppure "en"."""
    try:
        return get("info", "lang") or "it"
    except Exception:  # noqa: BLE001
        return "it"


def en() -> bool:
    return lang() == "en"


def wake_words() -> list[str]:
    return [w.strip() for w in get("listening", "wake_words").split(",") if w.strip()]


def briefing_times() -> list[str]:
    return [t.strip() for t in get("info", "briefing_times").split(",") if t.strip()]


def options() -> dict:
    """Le scelte disponibili, per costruire il menu."""
    return {"personalities": {k: v[0] for k, v in PERSONALITIES.items()},
            "lengths": {"operativo": "Operativo", "breve": "Breve", "normale": "Normale", "dettagliata": "Dettagliata"},
            "profiles": {k: v["label"] for k, v in PROFILES.items()},
            "voices": {k: dict(v) for k, v in VOICES.items()}, "browsers": BROWSERS}


def phrases(kind: str) -> list[str]:
    """Frasi personali dell'utente (saluto, conferma, congedo), separate da | o a capo."""
    raw = get("character", f"{kind}_phrases")
    return [p.strip() for p in re.split(r"[|\n]", raw) if p.strip()]


def apply_profile(name: str) -> dict:
    """Attiva un profilo: salva i valori attuali (per tornare indietro) e applica quelli del profilo."""
    with _lock:
        s = load()
        try:
            saved = json.loads(PATH.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            saved = {}
        base = saved.get("_profile_base")
        if s["character"]["profile"] == "standard" or not base:
            base = {sec: {k: s[sec][k] for k in keys} for sec, keys in PROFILE_KEYS.items()}
        patch = copy.deepcopy(base) if name == "standard" else copy.deepcopy(PROFILES[name]["patch"])
        if name != "standard":
            for sec, keys in PROFILE_KEYS.items():     # parto dai valori di base, poi applico il profilo
                patch[sec] = {**base.get(sec, {}), **patch.get(sec, {})}
        patch.setdefault("character", {})["profile"] = name
        new = _clean(_merge(s, patch))
        out = {**new, "_v": 6}
        if name != "standard":
            out["_profile_base"] = base
        PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf-8")
        return new
