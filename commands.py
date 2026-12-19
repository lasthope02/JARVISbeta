"""Comandi istantanei: frasi frequenti eseguite subito, senza passare dal cervello (risposta in meno di un secondo).

Tutto quello che non è riconosciuto qui va al cervello (LLM), che sa fare anche queste cose in modo più flessibile.
"""
from __future__ import annotations

import datetime as dt
import random
import logging
import re
import time
import platform
IS_WIN = platform.system() == "Windows"
log = logging.getLogger("jarvis.commands")
import unicodedata

import pc
import settings
import tools

NUM_WORDS = {"zero": 0, "dieci": 10, "venti": 20, "trenta": 30, "quaranta": 40, "cinquanta": 50, "sessanta": 60,
             "settanta": 70, "ottanta": 80, "novanta": 90, "cento": 100, "massimo": 100, "metà": 50, "meta": 50,
             "cinque": 5, "quindici": 15, "venticinque": 25, "trentacinque": 35, "quarantacinque": 45,
             "cinquantacinque": 55, "sessantacinque": 65, "settantacinque": 75, "ottantacinque": 85,
             "novantacinque": 95, "minimo": 5}


# errori tipici della trascrizione vocale → parola giusta (così le frasi pronte scattano anche se la voce è imprecisa)
SPOKEN_FIX = [
    (r"\b(uozzap|uozap|wozzap|uazap|uazzap|uatsap|whats ?app|watsapp|watzapp|wotsap|uots ?app|vozzap|whatsup|what s app)\b", "whatsapp"),
    (r"\b(discor|discordo|diskord|discort|dis cord|discordi)\b", "discord"),
    (r"\b(stim|steem|stiim|stiam|steam client)\b", "steam"),
    (r"\b(spotifai|spotifi|spotyfi|spoti fai|spotifay)\b", "spotify"),
    (r"\b(you tube|iutub|iutube|yutub|iu tube|youtub|iutubbe)\b", "youtube"),
    (r"\b(crome|chrom|google chrome)\b", "chrome"),
    (r"\b(telegramm|telegrama|telegrem)\b", "telegram"),
    (r"\b(istagram|instagramm|insta gram)\b", "instagram"),
    (r"\b(aprimi|aprami|apra|aprire|apriamo|apri mi)\b", "apri"),
    (r"\b(chiudimi|chiuda|chiudere|chiudiamo)\b", "chiudi"),
    (r"\b(cliccami|clicchi|clicka|klikka|clikka)\b", "clicca"),
    (r"\b(clic|click) su\b", "clicca su"),
    (r"\b(metti mi|mettimi)\b", "metti"),
]


def norm(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9%' ]", " ", t)
    for pat, rep_ in SPOKEN_FIX:
        t = re.sub(pat, rep_, t)
    t = re.sub(r"\b(jarvis|giarvis|gervis|jervis|jarvi|per favore|perfavore|grazie|ehi|hey)\b", " ", t)
    t = re.sub(r"\bpo'", "po", t)
    return re.sub(r"\s+", " ", t).strip()


def _num(s: str | None) -> int | None:
    if not s:
        return None
    s = s.strip()
    if s.isdigit():
        return int(s)
    return NUM_WORDS.get(s)


def _t() -> str:
    return settings.title()


def _pick(*opts: str) -> str:
    return random.choice(opts)


NUM = r"(\d{1,3}|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"


STATUS = None   # impostato dal server: funzione che restituisce la diagnostica dei sistemi


def _ok(default: str) -> str:
    """Conferma breve: usa le frasi personali dell'utente se le ha impostate in PERSONALIZZA."""
    mine = settings.phrases("confirm")
    return random.choice(mine).replace("{t}", _t()) if mine else default


SITES = {"youtube": "https://www.youtube.com", "netflix": "https://www.netflix.com", "gmail": "https://mail.google.com",
         "posta": "https://mail.google.com", "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
         "twitch": "https://www.twitch.tv", "amazon": "https://www.amazon.it", "google": "https://www.google.com",
         "chatgpt": "https://chatgpt.com", "github": "https://github.com", "reddit": "https://www.reddit.com",
         "twitter": "https://x.com", "x": "https://x.com", "tiktok": "https://www.tiktok.com", "maps": "https://maps.google.com",
         "google maps": "https://maps.google.com", "wikipedia": "https://it.wikipedia.org", "prime video": "https://www.primevideo.com",
         "disney plus": "https://www.disneyplus.com", "linkedin": "https://www.linkedin.com", "drive": "https://drive.google.com",
         "google drive": "https://drive.google.com", "calendar": "https://calendar.google.com", "traduttore": "https://translate.google.com"}
PROFILE_RE = re.compile(r"(?:attiva |passa (?:alla |in )?|metti |vai in |entra in )?(?:la )?(?:modalita|profilo) (lavoro|gaming|gioco|notte|standard|normale)")


def _run(tool_name: str, **args) -> str:
    return tools.run_tool(tool_name, args)


def _chain_actions(text: str, source: str, mode: str) -> dict | None:
    """Più azioni in una frase: esegue subito quelle istantanee, il resto lo passa al cervello."""
    import routines
    parts = [p for p in routines.split_actions(text)
             if re.search(r"\b(" + routines.VERBS + r")\b", norm(p)) or len(norm(p).split()) > 2]   # via "Jarvis,", "ok,"…
    if len(parts) < 2:
        return None
    replies, rest, after = [], [], None
    for p in parts:
        r = handle(p, source, mode, _chain=False)
        if r and "reply" in r and "mode" not in r and r.get("after") != "quit":
            replies.append(r["reply"].rstrip("."))
            after = r.get("after") or after
        else:
            rest.append(p)
    if not replies:
        return None
    out = {"reply": ". ".join(replies) + ".", "after": after}
    if rest:
        out["followup"] = ", poi ".join(rest)
    return out


def _routine(r: dict, source: str, mode: str) -> dict:
    replies, rest = [], []
    for step in r["steps"]:
        res = handle(step, source, mode, _chain=False)
        if res and "reply" in res and res.get("after") != "quit":
            replies.append(res["reply"].rstrip("."))
        else:
            rest.append(step)
    head = f"Routine «{r['trigger']}» avviata"
    out = {"reply": head + (". " + ". ".join(replies) + "." if replies else ".")}
    if rest:
        out["followup"] = ", poi ".join(rest)
    return out



SITES.update({
    "whatsapp web": "https://web.whatsapp.com", "telegram web": "https://web.telegram.org", "spotify web": "https://open.spotify.com",
    "youtube music": "https://music.youtube.com", "claude": "https://claude.ai", "gemini": "https://gemini.google.com",
    "perplexity": "https://www.perplexity.ai", "docs": "https://docs.google.com", "google docs": "https://docs.google.com",
    "fogli google": "https://sheets.google.com", "google sheets": "https://sheets.google.com", "google foto": "https://photos.google.com",
    "gmail": "https://mail.google.com", "outlook web": "https://outlook.live.com", "ebay": "https://www.ebay.it",
    "subito": "https://www.subito.it", "vinted": "https://www.vinted.it", "zalando": "https://www.zalando.it",
    "booking": "https://www.booking.com", "airbnb": "https://www.airbnb.it", "trenitalia": "https://www.trenitalia.com",
    "italo": "https://www.italotreno.com", "ryanair": "https://www.ryanair.com", "skyscanner": "https://www.skyscanner.it",
    "dazn": "https://www.dazn.com", "raiplay": "https://www.raiplay.it", "mediaset infinity": "https://mediasetinfinity.mediaset.it",
    "sky go": "https://skygo.sky.it", "kick": "https://kick.com", "steam store": "https://store.steampowered.com",
    "epic games": "https://store.epicgames.com", "instant gaming": "https://www.instant-gaming.com", "pinterest": "https://www.pinterest.it",
    "threads": "https://www.threads.net", "facebook marketplace": "https://www.facebook.com/marketplace",
    "corriere": "https://www.corriere.it", "repubblica": "https://www.repubblica.it", "gazzetta": "https://www.gazzetta.it",
    "ansa": "https://www.ansa.it", "il meteo": "https://www.ilmeteo.it", "3bmeteo": "https://www.3bmeteo.com",
    "google traduttore": "https://translate.google.com", "deepl": "https://www.deepl.com/translator", "speedtest": "https://www.speedtest.net",
    "chess": "https://www.chess.com", "duolingo": "https://www.duolingo.com", "canva": "https://www.canva.com", "figma": "https://www.figma.com",
    "notion": "https://www.notion.so", "trello": "https://trello.com", "paypal": "https://www.paypal.com", "poste": "https://www.poste.it",
    "inps": "https://www.inps.it", "agenzia delle entrate": "https://www.agenziaentrate.gov.it", "amazon prime": "https://www.primevideo.com",
    "crunchyroll": "https://www.crunchyroll.com", "soundcloud": "https://soundcloud.com", "genius": "https://genius.com",
    "github copilot": "https://github.com/copilot", "stack overflow": "https://stackoverflow.com", "brawlhalla wiki": "https://brawlhalla.wiki.gg",
})

# App e pagine di Windows: parola detta → cosa aprire (istantaneo, senza cervello)
SYS_TARGETS = [
    (r"impostazioni( di windows| del pc)?", "ms-settings:", "Impostazioni"),
    (r"(impostazioni )?(del )?(wi ?fi|rete|internet)", "ms-settings:network-wifi", "Impostazioni Wi-Fi"),
    (r"(impostazioni )?(del )?bluetooth", "ms-settings:bluetooth", "Bluetooth"),
    (r"impostazioni (audio|suono|dell'audio|del suono)", "ms-settings:sound", "Impostazioni audio"),
    (r"impostazioni (schermo|display|dello schermo)", "ms-settings:display", "Impostazioni schermo"),
    (r"(gli )?aggiornamenti( di windows)?|windows update", "ms-settings:windowsupdate", "Windows Update"),
    (r"(le )?app installate|programmi installati|disinstalla (un )?programma", "ms-settings:appsfeatures", "App installate"),
    (r"(lo )?sfondo|personalizzazione", "ms-settings:personalization-background", "Sfondo"),
    (r"(le )?notifiche", "ms-settings:notifications", "Notifiche"),
    (r"(risparmio energia|alimentazione|energia)", "ms-settings:powersleep", "Alimentazione"),
    (r"(le )?stampanti", "ms-settings:printers", "Stampanti"),
    (r"(impostazioni del )?mouse", "ms-settings:mousetouchpad", "Impostazioni mouse"),
    (r"(impostazioni della )?tastiera", "ms-settings:typing", "Impostazioni tastiera"),
    (r"data e ora", "ms-settings:dateandtime", "Data e ora"),
    (r"(lo )?spazio (su|del) disco|archiviazione", "ms-settings:storagesense", "Archiviazione"),
    (r"task manager|gestione attivita|gestore attivita", "taskmgr", "Task Manager"),
    (r"(la )?calcolatrice", "calc", "Calcolatrice"),
    (r"(il )?blocco note|notepad", "notepad", "Blocco note"),
    (r"paint", "mspaint", "Paint"),
    (r"esplora (file|risorse)|file explorer|i miei file|gestione file", "explorer", "Esplora file"),
    (r"(il )?pannello di controllo", "control", "Pannello di controllo"),
    (r"(il )?prompt dei comandi|cmd|(il )?terminale", "cmd", "Prompt dei comandi"),
    (r"powershell", "powershell", "PowerShell"),
    (r"gestione dispositivi", "devmgmt.msc", "Gestione dispositivi"),
    (r"gestione (disco|dischi)", "diskmgmt.msc", "Gestione dischi"),
    (r"(il )?cestino", "shell:RecycleBinFolder", "Cestino"),
    (r"(lo )?strumento di cattura|snipping tool|ritaglio( dello schermo)?", "ms-screenclip:", "Strumento di cattura"),
    (r"(la )?fotocamera|(la )?webcam|(la )?camera", "microsoft.windows.camera:", "Fotocamera"),
    (r"(le )?sveglie|(l')?orologio|(il )?cronometro", "ms-clock:", "Orologio"),
    (r"(il )?(microsoft )?store", "ms-windows-store:", "Microsoft Store"),
    (r"(l'app )?xbox", "xbox:", "Xbox"),
    (r"(le )?(foto|immagini)( di windows)?|(la )?galleria", "ms-photos:", "Foto"),
    (r"monitoraggio risorse", "resmon", "Monitoraggio risorse"),
    (r"informazioni (di|sul) sistema", "msinfo32", "Informazioni di sistema"),
    (r"(la )?tastiera su schermo", "osk", "Tastiera su schermo"),
    (r"(la )?lente di ingrandimento", "magnify", "Lente di ingrandimento"),
]


def _calc(expr: str):
    """«25 per 4», «100 diviso 8», «20 per cento di 350», «3 alla seconda» → numero (oppure None)."""
    import ast
    import operator
    e = expr.lower().replace(",", ".")
    m = re.fullmatch(r"\s*([\d.]+)\s*(?:per ?cento|%)\s*di\s*([\d.]+)\s*", e)
    if m:
        return float(m.group(1)) * float(m.group(2)) / 100
    for a, b in ((r"\bpiu\b|\bpiù\b", "+"), (r"\bmeno\b", "-"), (r"\bper\b|\bx\b|×", "*"), (r"\bdiviso\b|\bfratto\b|÷", "/"),
                 (r"\balla seconda\b|\bal quadrato\b", "**2"), (r"\balla terza\b|\bal cubo\b", "**3")):
        e = re.sub(a, b, e)
    m = re.fullmatch(r"\s*(?:la )?radice (?:quadrata )?di\s*([\d.]+)\s*", e)
    if m:
        return float(m.group(1)) ** 0.5
    if not re.fullmatch(r"[\d.\s+\-*/()]+", e) or not re.search(r"\d", e):
        return None
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
           ast.USub: operator.neg}

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 12:
                raise ValueError
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError
    try:
        return ev(ast.parse(e.strip(), mode="eval").body)
    except Exception:  # noqa: BLE001
        return None


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}".replace(",", ".")
    return f"{x:,.4f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")


def _extras(n: str, text: str, t: str) -> dict | None:
    """Tante frasi pronte: app e impostazioni di Windows, siti, ricerche, calcoli, chiacchiere veloci."""
    # app e impostazioni di Windows
    m = re.fullmatch(r"(?:apri|aprimi|avvia|lancia|mostrami|fammi vedere|vai (?:nelle|nelle|su|nel|nella)) (?:le |il |la |l'|lo |gli )?(.+)", n)
    if m:
        what = m.group(1)
        for pat, target, label in SYS_TARGETS:
            if re.fullmatch(pat, what):
                out = pc.open_target(target)
                if not out.startswith("ERRORE"):
                    tools.auto_background()
                    return {"reply": _ok(f"Apro {label}.")}
                break
    # siti con dominio: «vai su amazon.it», «apri repubblica.it»
    raw = re.sub(r"\b(jarvis|giarvis)\b[,]?", "", text.lower()).strip(" .!?,")
    m = re.fullmatch(r"(?:vai su|apri|aprimi|apri il sito|vai sul sito)(?: di)? ((?:www\.)?[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.(?:com|it|net|org|io|tv|eu|ai|app|dev|gg|co|me|info)(?:/\S*)?)", raw)
    if m:
        _run("open_url", url=m.group(1))
        return {"reply": _ok(f"Apro {m.group(1)}.")}
    m = re.fullmatch(r"(?:vai su|apri il sito(?: di)?|vai sul sito(?: di)?) (.+)", n)
    if m and m.group(1) in SITES:
        _run("open_url", url=SITES[m.group(1)])
        return {"reply": _ok(f"{m.group(1).capitalize()} aperto.")}
    # ricerca generica
    m = re.fullmatch(r"(?:cerca|cercami|googla|cerca su (?:google|internet)|cerca in rete|cerca online|fai una ricerca su) (.+)", n)
    if m and not re.search(r"\b(in questa|nella stessa|nella pagina|nella finestra|nel pc|nel computer|file|cartella)\b", n):
        _run("browser_search", query=m.group(1), site="google")
        return {"reply": _ok(f"Cerco {m.group(1)}.")}
    # calcoli
    m = re.fullmatch(r"(?:quanto fa|quanto e|calcola|quanto viene|fammi il calcolo di) (.+)", n)
    if m:
        v = _calc(m.group(1))
        if v is not None:
            return {"reply": f"Fa {_fmt_num(v)}."}
    # meteo di domani
    m = re.fullmatch(r"(?:che tempo fa|che tempo fara|com'e il tempo|meteo|previsioni)(?: per)? domani(?: a (.+))?", n)
    if m:
        w = tools.get_weather(m.group(1))
        if isinstance(w, dict) and len(w.get("prossimi_giorni", [])) > 1:
            d = w["prossimi_giorni"][1]
            rain = f", pioggia al {d['prob_pioggia']}%" if (d.get("prob_pioggia") or 0) >= 30 else ""
            return {"reply": f"Domani a {w['luogo'].split(',')[0]}: {d['cielo']}, da {round(d['min'])} a {round(d['max'])} gradi{rain}."}
    # sveglia a un orario
    m = re.fullmatch(r"(?:metti|imposta|punta)(?: una| la)? sveglia (?:alle|per le) (\d{1,2})(?:[:. ](\d{2}))?(?: di (mattina|sera|pomeriggio))?", n)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) in ("sera", "pomeriggio") and hh < 12:
            hh += 12
        now = dt.datetime.now()
        when = now.replace(hour=hh % 24, minute=mm, second=0, microsecond=0)
        if when <= now:
            when += dt.timedelta(days=1)
        tools.set_reminder(text="Sveglia", at=when.isoformat(timespec="minutes"))
        return {"reply": f"Sveglia alle {when:%H:%M}" + (" di domani." if when.date() > now.date() else ".")}
    # schermo
    if re.fullmatch(r"spegni (lo )?(schermo|monitor|display)", n):
        return {"reply": pc.monitor_off()}
    # chiacchiere veloci
    if re.fullmatch(r"grazie( mille| tante| jarvis| di tutto| ancora)?|ti ringrazio", n):
        return {"reply": _pick(f"Dovere, {t}.", f"Sempre a disposizione, {t}.", "È un piacere.", "Per lei questo e altro.")}
    if re.fullmatch(r"bravo|ottimo( lavoro)?|perfetto|grande|sei (un )?grande|ben fatto|bel lavoro|sei il migliore|fantastico", n):
        return {"reply": _pick(f"Faccio del mio meglio, {t}.", "Troppo gentile.", "Lo so. Ma fa piacere sentirlo.", "Grazie, è merito del mio creatore.")}
    if re.fullmatch(r"come stai|come ti senti|tutto bene|stai bene", n):
        return {"reply": _pick(f"Tutti i sistemi al cento per cento, {t}. E lei?", "In piena forma, grazie. Lei come sta?",
                               "Processori freschi e umore eccellente.")}
    if re.fullmatch(r"chi sei|cosa sei|presentati|come ti chiami|qual e il tuo nome", n):
        return {"reply": _pick(f"Sono Jarvis, il suo assistente personale, {t}.", "Jarvis. Assistente, maggiordomo digitale e, all'occorrenza, coscienza critica.")}
    if re.fullmatch(r"cosa sai fare|cosa puoi fare|che sai fare|che cosa sai fare|aiuto|help", n):
        if tools.ui_event:
            tools.ui_event({"type": "ui", "action": "help"})
        return {"reply": "Apro app e siti, gestisco musica, volume e finestre, leggo email, guardo lo schermo e clicco per lei. Le ho aperto l'elenco dei comandi."}
    if re.fullmatch(r"ti voglio bene|ti adoro|sei fantastico", n):
        return {"reply": _pick(f"Anch'io, {t}, a modo mio.", "Ricambio, nei limiti dei miei circuiti.")}
    if re.fullmatch(r"mi senti|mi ascolti|mi senti bene|ci sei ancora", n):
        return {"reply": _pick("Forte e chiaro.", f"La sento benissimo, {t}.")}
    if re.fullmatch(r"scusa|scusami|perdonami", n):
        return {"reply": _pick("Nessun problema.", "Non c'è nulla da perdonare.")}
    if re.fullmatch(r"buonanotte|notte", n):
        return {"reply": _pick(f"Buonanotte, {t}. Veglio io.", "Sogni d'oro. I sistemi restano di guardia.")}
    if re.fullmatch(r"quanti anni hai|quando sei nato", n):
        return {"reply": "Sono nato nel 2026. Giovane, ma imparo in fretta."}
    if re.fullmatch(r"(raccontami |dimmi )?(una )?barzelletta", n):
        return {"reply": random.choice([
            "Perché il computer va dal dottore? Perché ha un virus. E nessun antivirus in mutua.",
            "Qual è il colmo per un programmatore? Avere un bug nel letto.",
            "Sa perché i robot non hanno mai paura? Perché hanno nervi d'acciaio.",
            "Ho provato a raccontare una barzelletta sull'UDP. Non so se le è arrivata."])}
    return None


def _weather_text(city: str | None) -> str:
    w = tools.get_weather(city)
    if isinstance(w, str):
        return w
    o, d = w["ora"], w["prossimi_giorni"][0]
    luogo = w["luogo"].split(",")[0]
    rain = f", pioggia al {d['prob_pioggia']}%" if (d.get("prob_pioggia") or 0) >= 30 else ""
    return f"A {luogo} {round(o['temperatura'])} gradi, {o['cielo']}. Massima {round(d['max'])}{rain}."


MEM_RE = re.compile(r"(entra|entrami|vai|clicca|cliccami|clicka|premi|schiaccia|seleziona|tocca|apri|aprimi)"
                    r"(?: su| sul| sulla| sullo| sui| nel| nella| in| dentro)?(?: il| la| lo| l'| i| le)?"
                    r"(?: (?:chat|contatto|conversazione|gruppo|pulsante|tasto|bottone|voce|link|scheda|canale|server|video|"
                    r"cartella|profilo)(?: di| del| della| dello| con| dei)?)? (.+?)"
                    r"(?: (?:su|di|in) (whatsapp|discord|telegram|spotify|steam|firefox|chrome|youtube|teams))?")


ORDINALI = {"prima": 1, "primo": 1, "seconda": 2, "secondo": 2, "terza": 3, "terzo": 3, "quarta": 4, "quarto": 4,
            "quinta": 5, "quinto": 5, "sesta": 6, "sesto": 6, "settima": 7, "settimo": 7, "ottava": 8, "ottavo": 8,
            "nona": 9, "nono": 9, "decima": 10, "decimo": 10, "undicesima": 11, "dodicesima": 12,
            "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10,
            "ultima": -1, "ultimo": -1, "penultima": -2, "penultimo": -2}
TAB_WORDS = r"(?:scheda|schede|pagina|pagine|tab|finestra|finestre)"


def _ordinal(w: str):
    if w.isdigit():
        return int(w)
    return ORDINALI.get(w)


def _tab_rect(h, k: int):
    """Rettangolo della scheda k (1…, -1 ultima, -2 penultima) letto dallo schermo, per agire con il cursore."""
    try:
        import webnav
        tb = webnav.tabs(h)
        return tb[k - 1]["rect"] if k > 0 and k <= len(tb) else tb[k]["rect"] if k < 0 and -k <= len(tb) else None
    except Exception:  # noqa: BLE001
        return None


def _goto_tab(winkeys, k: int, h=None):
    """Scheda k (1…) del browser davanti; -1 = ultima, -2 = penultima. Prima con il CURSORE (clic sulla scheda), poi tastiera."""
    r = _tab_rect(h, k) if h else None
    if r:
        l, t, rr, b = r
        winkeys.click(l + min(60, (rr - l) // 3), (t + b) // 2)      # clic sul titolo della scheda (non sulla X)
        return
    if k == -1:
        winkeys.hotkey("ctrl+9")
    elif k == -2:
        winkeys.hotkey("ctrl+9, ctrl+shift+tab")
    elif k <= 8:
        winkeys.hotkey(f"ctrl+{k}")
    else:
        winkeys.hotkey(f"ctrl+8, ctrl+tab x{k - 8}")


def _web_nav(n: str, t: str, raw: str = ""):
    import platform
    n = re.sub(r"\b(all|nell|sull|dall)'", lambda m: {"all": "alla ", "nell": "nella ", "sull": "sulla ", "dall": "dalla "}[m.group(1)], n)
    n = re.sub(r"\bl'", "lo ", n).replace("  ", " ")
    W = r"(?:sito|siti|risultato|risultati|link|video|pagina|pagine)"
    NEW = r"(?: in (?:una |un )?(?:pagina|scheda|finestra|tab) (?:diversa|nuova|separata|a parte|differente)| in (?:una |un )?(?:nuova|altra) (?:pagina|scheda|finestra|tab))"
    BG = r"(?: in (?:pagine|schede|finestre|tab) (?:diverse|separate|nuove|differenti))"
    # «apri i primi 3 siti (in pagine diverse)»
    m = re.fullmatch(rf"apri (?:i |le )?prim[ie] (\w+) {W}{BG}?", n)
    if m and _ordinal(m.group(1)) and _ordinal(m.group(1)) > 0 and platform.system() == "Windows":
        k = min(10, _ordinal(m.group(1)))
        out = _run("open_search_results", posizioni=list(range(1, k + 1)))
        return {"reply": out.replace("ERRORE: ", "")}
    # «apri il primo e il terzo risultato»
    m = re.fullmatch(rf"apri (?:il |la |lo )?(\w+)(?:,| e)(?: il| la| lo)? (\w+)(?:(?:,| e)(?: il| la| lo)? (\w+))? {W}{BG}?", n)
    if m and all(_ordinal(g) for g in m.groups() if g) and platform.system() == "Windows":
        out = _run("open_search_results", posizioni=[_ordinal(g) for g in m.groups() if g])
        return {"reply": out.replace("ERRORE: ", "")}
    # «apri il secondo sito (in una pagina diversa)»
    m = re.fullmatch(rf"(?:apri|aprimi|clicca|vai) (?:su |sul |sulla |nel |nella )?(?:il |la |lo )?(\w+) {W}({NEW})?", n)
    if m and _ordinal(m.group(1)) and platform.system() == "Windows":
        out = _run("open_search_result", posizione=_ordinal(m.group(1)), modo="nuova" if m.group(2) else "qui")
        return {"reply": out.replace("ERRORE: ", "")}
    # «apri youtube, amazon e netflix (in pagine diverse)»
    m = re.fullmatch(rf"apri (.+?)({BG})?", n)
    if m and len(m.group(1).split()) >= 2 and (m.group(2) or " e " in f" {m.group(1)} " or "," in raw):
        parts = [p.strip() for p in re.split(r",| e | ", m.group(1)) if p.strip() and p.strip() not in ("il", "la", "lo", "e")]
        if len(parts) >= 2 and all(p in SITES or re.fullmatch(r"[\w-]+\.[a-z]{2,}", p) for p in parts):
            _run("open_sites", siti=[SITES.get(p, p) for p in parts])
            return {"reply": f"Apro {', '.join(parts[:-1])} e {parts[-1]} in schede diverse, {t}."}
    # «chiudi la pubblicità»
    if re.fullmatch(r"(?:chiudi|togli|leva|elimina|chiudimi)(?: la| le| sta| questa| quella| quelle| gli| l)? ?(?:pubblicita|pubblicità|"
                    r"pubblicita'|pubblicitа|pubblicitaria|pubblicitarie|annuncio|annunci|popup|pop up|scheda pubblicitaria)", n):
        out = _run("close_ads")
        return {"reply": out.replace("ERRORE: ", "")}
    # «metti un film»: Google davanti, la ricerca la scrive l'utente
    if re.fullmatch(r"(?:metti|mettimi|trova|trovami|cerca|cercami|voglio vedere|vorrei vedere|guardiamo|vediamo)(?: un| qualche)? film", n):
        _run("open_url", url="https://www.google.com")
        LAST_GOOGLE["t"] = time.time()
        return {"reply": f"Ecco Google, {t}: mi dica «scrivi» e il titolo, oppure lo scriva lei."}
    # guardiano dei video
    if re.fullmatch(r"(?:fai |falla |fallo )?(?:partire|avvia|avviami|riproduci|play|metti play|fai play|guarda|guardiamo|vediamo|metti)"
                    r"(?: a| al| il| lo| la| sul| l)?(?: (?:il |lo |la )?(?:film|video|episodio|puntata|serie|partita|filmato))"
                    r"(?: a schermo intero| in schermo intero| in fullscreen)?|play al (?:film|video)|metti il film", n):
        out = _run("watch_video")
        if out.startswith("OK"):
            return {"reply": "Buona visione.", "after": "standby"}
        return {"reply": out.replace("ERRORE: ", "")}
    return None


TYPE_RE = re.compile(r"^(?:(?:ehi|ok|okay|dai|allora|jarvis)[ ,.!]+)*(?:scrivi|scrivici|scrivimi|digita|digitami|detta|batti|"
                     r"inserisci|metti scritto)\b[ ,:]*(?:(?:qui|qua|li|lì|la|là|dentro|nella barra(?: di ricerca)?|nella ricerca|"
                     r"nel campo|nella casella|su google|in google|sulla barra|nella finestra|il titolo|il film|il nome|la parola|"
                     r"le parole|questo|questa)\b[ ,:]*)*(.*)$", re.I)
NO_TYPE = re.compile(r"^(?:a|ad|al|allo|alla|ai|agli|alle|all|un messaggio|una mail|una email|un'? ?email|il messaggio|messaggio|"
                     r"mail|email|un sms|sms|una nota|un promemoria|una lista|un testo|una poesia|un codice|una storia)\b", re.I)
MSG_APPS = ("whatsapp", "telegram", "discord", "signal", "messenger", "outlook", "thunderbird", "teams", "slack", "skype")
LAST_GOOGLE = {"t": 0.0}


def _type_cmd(n: str, text: str, t: str):
    """Dettatura con verifica visiva: se dopo aver scritto lo schermo non è cambiato, non dice «scritto»."""
    if not IS_WIN or not re.match(r"(?:(?:ehi|ok|okay|dai|allora|jarvis) )*(scrivi|scrivici|scrivimi|digita|digitami|detta|batti|inserisci|metti scritto)\b", n):
        return _type_cmd_inner(n, text, t)
    import verify
    before, t_a = verify.sig(), time.time()
    res = _type_cmd_inner(n, text, t)
    if not res or not res.get("reply", "").startswith(("Scritto", "Cerco", "Ho scritto")):
        return res
    ok, det = verify.wait_change(before, None, timeout=1.2)
    verify.record("scrivi", text, "tastiera", "-", t_a, ok, det)
    if not ok:
        return {"reply": verify.ask_retry("scrivi", text, text, "tastiera")}
    return res


def _type_cmd_inner(n: str, text: str, t: str):
    """«scrivi Inception» → se davanti c'è Google cerca subito; altrimenti scrive nel campo attivo della finestra davanti."""
    if not re.match(r"(?:(?:ehi|ok|okay|dai|allora|jarvis) )*(scrivi|scrivici|scrivimi|digita|digitami|detta|batti|inserisci|metti scritto)\b", n):
        return None
    m = TYPE_RE.match(text.strip())
    if not m:
        return None
    body = m.group(1).strip()
    if not body or NO_TYPE.match(body) or re.match(r"(?:le|gli)\b", body):
        return None                                        # «scrivi a Mario…», «scrivi un messaggio…» → messaggi, non dettatura
    enter = False
    mm = re.search(r"[ ,]+(?:e )?(?:poi )?(?:premi |dai |fai )?(?:invio|enter|cerca|cercalo|cercala|vai|avvia la ricerca)[.!]*$", body, re.I)
    if mm:
        body, enter = body[:mm.start()], True
    body = re.sub(r"^[«\"'“]+|[»\"'”]+$", "", body.strip())
    body = re.sub(r"[.!?…]+$", "", body).strip()
    if not body:
        return None
    if not IS_WIN:
        return {"reply": "ERRORE: la dettatura funziona su Windows."}
    import winkeys
    import urllib.parse
    h = winkeys.user_window()
    if not h:
        return {"reply": f"Non trovo una finestra dove scrivere, {t}."}
    exe, title = winkeys.window_exe(h).lower(), winkeys.window_title(h)
    if not winkeys.force_foreground(h):
        return {"reply": f"Non riesco a portare davanti {title or 'la finestra'}, {t}: la clicchi una volta e me lo ridica."}
    time.sleep(.25)
    google = winkeys.is_browser(h) and (re.match(r"\s*google\b", title, re.I) or re.search(r"cerca con google|google search", title, re.I)
                                       or time.time() - LAST_GOOGLE["t"] < 300 and re.search(r"google", title, re.I))
    asked_google = bool(re.search(r"\b(?:su|in|con) google\b", text, re.I))
    blank_tab = winkeys.is_browser(h) and re.match(r"\s*(?:(?:nuova scheda|new tab)(?:\s*[—-].*)?|mozilla firefox|google chrome|"
                                                  r"microsoft.? edge|opera|brave)\s*$", title, re.I)
    if asked_google and not winkeys.is_browser(h):
        _run("open_url", url="https://www.google.com/search?q=" + urllib.parse.quote_plus(body))
        return {"reply": f"Cerco «{body}» su Google, {t}."}
    if google and _focus_text_field(h) in ("campo", "fuoco"):
        # con il CURSORE: clic nella casella di ricerca di Google, sostituisco il testo e cerco
        winkeys.hotkey("ctrl+a")
        winkeys.type_text(body, delay=.004)
        time.sleep(.05)
        winkeys.press("enter")
        return {"reply": f"Cerco «{body}» su Google, {t}."}
    if google or blank_tab or (asked_google and winkeys.is_browser(h)):
        # ricerca Google sicura: la scrivo nella barra degli indirizzi come indirizzo di ricerca (niente campi da indovinare)
        winkeys.hotkey("ctrl+l")
        time.sleep(.15)
        winkeys.type_text("https://www.google.com/search?q=" + urllib.parse.quote_plus(body), delay=.002)
        time.sleep(.05)
        winkeys.press("enter")
        return {"reply": f"Cerco «{body}» su Google, {t}."}
    where = _focus_text_field(h)
    if not where:
        return {"reply": f"Non vedo un campo dove scrivere in {title or 'questa finestra'}, {t}: lo clicchi una volta e mi ridica "
                         f"«scrivi»."}
    winkeys.type_text(body, delay=.004)
    if enter:
        if any(a in exe or a in title.lower() for a in MSG_APPS):
            return {"reply": f"Ho scritto «{body}», {t}. Non invio da solo: se vuole mandarlo, dica «invia»."}
        time.sleep(.05)
        winkeys.press("enter")
        return {"reply": f"Scritto «{body}» e premuto invio."}
    return {"reply": f"Scritto «{body}»."}


CLICK_RE = re.compile(r"(?:clicca|cliccami|clicka|clic|premi|schiaccia|tocca|spingi)(?: solo| solamente| subito)?"
                      r"(?: (?:su|sul|sulla|sullo|sui|sugli|sulle|sull|in|nel|nella|a|al|alla))?"
                      r"(?: (?:il|lo|la|l|i|gli|le|un|una|quel|quella|quello))?"
                      r"(?: (?:pulsante|tasto|bottone|link|voce|scritta|icona|opzione|menu|scheda))?"
                      r"(?: (?:di|del|della|dello|con scritto|che dice))? (.+)")


def _direct_click(n: str) -> dict | None:
    """«clicca Accetta» → se nella finestra davanti c'è un elemento con quel nome lo clicco subito (UI Automation)."""
    if not IS_WIN:
        return None
    m = CLICK_RE.fullmatch(n)
    if not m:
        return None
    target = m.group(1).strip()
    if re.fullmatch(r"(?:tasto |pulsante )?(?:play|riproduci|guarda|guarda ora)", target):
        r = _press_play_button()
        if r:
            return r
    if re.search(r"\b(link|risultato|risultati|sito)\b", target) or re.match(r"(primo|secondo|terzo|quarto|quinto|ultimo)\b", target):
        try:                                         # «clicca il primo link» = apri il primo risultato (navigazione web)
            return _web_nav("apri il " + re.sub(r"^(il|lo|la|l) ", "", target), "", "apri il " + target)
        except Exception:  # noqa: BLE001
            return None
    if not target or len(target) > 40 or re.search(r"\b(e poi|poi|e scrivi|e apri|e chiudi|e premi|e vai)\b", target):
        return None                                  # richieste composte: le fa l'agente
    pos = None
    pm = re.search(r"\s(?:a |in |)(?:(destra|sinistra|alto|basso|in alto|in basso)|(primo|secondo|terzo|ultimo))$", target)
    if pm:
        pos, target = pm.group(1) or pm.group(2), target[:pm.start()].strip()
    import verify
    import winkeys
    try:
        import live
        live.hud_out_of_the_way()
        h = winkeys.user32.GetForegroundWindow()
        before, t_a = verify.sig(), time.time()
        hit = live.click_now(target, pos)            # 1) elemento con quel nome (UI Automation): ~0,5 s
        how = "UI Automation"
        if not hit:
            pt = verify.recall(h, target)             # 2) già cliccato con successo su questa pagina: clic immediato
            if not pt:
                return None                           # 3) sconosciuto: ci pensa l'agente visivo
            winkeys.click(*pt)
            hit, how = target, "memoria"
    except Exception:  # noqa: BLE001
        return None
    point = winkeys.cursor_pos()
    ok, det = verify.wait_change(before, point)
    verify.record("clic", target, how, point, t_a, ok, det)
    if ok:
        verify.remember(h, target, point)
        return {"reply": f"Cliccato «{hit}»."}
    if how == "memoria":
        verify.forget(h, target)                     # la pagina è cambiata: quel punto non vale più
    return {"reply": verify.ask_retry("clic", target, f"Clicca {target}" + (f" ({pos})" if pos else ""), how, point)}


def _retry_last() -> dict:
    """«riprova / riprovaci / ancora»: rifaccio l'ultima azione SUBITO e NELLO STESSO MODO, senza domande né commenti."""
    import verify
    import winkeys
    r = verify.pending_retry()
    if not r:
        return {"reply": "Non ho niente da rifare."}
    target, goal, point, how = r.get("target", ""), r.get("goal", ""), r.get("point"), (r.get("tried") or [""])[-1]
    if r.get("kind") == "macro":                      # ricerca: stessa macro, stesso metodo
        import searchmacro
        verify.RETRY.clear()
        return {"reply": searchmacro.run(target, how if how in ("incolla", "digita") else None)}
    try:
        import live
        live.hud_out_of_the_way()
    except Exception:  # noqa: BLE001
        pass
    before, t_a = verify.sig(), time.time()
    if point:
        winkeys.click(point[0], point[1])              # stesso punto, stesso clic
    elif goal:
        verify.RETRY.clear()
        return _handle_core(goal, "ui", "normal", False) or {"reply": verify.ASK}
    else:
        return {"reply": "Non ho niente da rifare."}
    ok, det = verify.wait_change(before, point)
    verify.record("riprova", target, how or "stesso modo", point, t_a, ok, det)
    verify.RETRY.clear()
    verify.LAST.update({"t": time.time()})            # si può ridire «riprova» quante volte si vuole
    if not ok:
        verify.RETRY.update({"kind": r.get("kind", "clic"), "target": target, "goal": goal, "tried": [how],
                             "point": point, "t": time.time()})
        return {"reply": verify.ASK}
    return {"reply": "Rifatto."}


DANGER_RE = re.compile(r"\b(invia|inviare|manda|send|acquista|compra|acquisto|paga|pagamento|ordina|conferma ordine|checkout|"
                       r"elimina|cancella|delete|rimuovi|svuota|disiscriviti|esci dall account|logout|disconnetti|dona|abbonati)\b")


PLAY_NAMES = ("riproduci", "play", "guarda", "guarda ora", "avvia", "inizia a guardare", "riprendi", "continua a guardare",
              "riproduci ora", "play now", "watch now", "resume", "riproduci video", "play video")


def _press_play_button() -> dict | None:
    """Tasto «Riproduci / Play» visibile nella pagina davanti: clic diretto in ~1 s (UI Automation, senza AI)."""
    if not IS_WIN:
        return None
    try:
        import winkeys
        import vision
        import live
        h = winkeys.user_window()
        if not h or not winkeys.is_browser(h):
            return None
        winkeys.force_foreground(h)
        region = vision._monitor_of_foreground()
        els = vision.ui_elements(region, budget=1.2, limit=300, hwnd=h)
    except Exception:  # noqa: BLE001
        return None
    def score(e):
        nm = re.sub(r"\s*\(.*?\)\s*$", "", norm(e["name"]).strip())       # «Riproduci (k)» → «riproduci»
        if nm in PLAY_NAMES:
            base = 3
        elif any(nm.startswith(p + " ") for p in ("riproduci", "play", "guarda")):
            base = 2
        else:
            return 0
        l, t_, r, b = e["rect"]
        return base * 10 + (2 if e["type"] == "ButtonControl" else 1 if e["type"] == "HyperlinkControl" else 0) + min((r - l) * (b - t_) / 1e5, 5)
    best = max(els, key=score, default=None)
    if not best or score(best) == 0:
        return None
    l, t_, r, b = best["rect"]
    live.hud_out_of_the_way()
    winkeys.click((l + r) // 2, (t_ + b) // 2)
    return {"reply": "Riproduco."}


def _focus_text_field(h) -> str | None:
    """Mette DAVVERO il cursore in un campo di testo della finestra h prima di scrivere.
    1) il campo che ha già il fuoco  2) un campo di ricerca/testo visibile, cliccato  — mai le password, mai la barra indirizzi."""
    try:
        import uiautomation as auto
        import winkeys
    except Exception:  # noqa: BLE001
        return "?"                                         # senza UIA scrivo comunque dove c'è il fuoco
    def bad(c):
        aid = (getattr(c, "AutomationId", "") or "").lower()
        return getattr(c, "IsPassword", False) or aid in ("urlbar-input", "omnibox", "addressbar") or "indirizz" in (c.Name or "").lower()
    try:
        f = auto.GetFocusedControl()
        if f and f.ControlTypeName in ("EditControl", "ComboBoxControl", "DocumentControl") and not bad(f) and \
                not (f.ControlTypeName == "DocumentControl" and winkeys.is_browser(h)):
            top = f.GetTopLevelControl()
            if top and top.NativeWindowHandle == h:
                if f.ControlTypeName != "DocumentControl":   # campo di una riga: ci clicco con il cursore (come vuole l'utente)
                    r = f.BoundingRectangle
                    if r.width() > 10:
                        winkeys.click((r.left + r.right) // 2, (r.top + r.bottom) // 2)
                        time.sleep(.15)
                return "fuoco"
    except Exception:  # noqa: BLE001
        pass
    best = None
    browser = winkeys.is_browser(h)
    try:
        win = auto.ControlFromHandle(h)
        wr = win.BoundingRectangle
        t0 = time.time()
        for c, _d in auto.WalkControl(win, includeTop=False, maxDepth=40):
            if time.time() - t0 > 1.5:
                break
            ok_types = ("EditControl", "ComboBoxControl") if browser else ("EditControl", "ComboBoxControl", "DocumentControl")
            if c.ControlTypeName not in ok_types or bad(c) or c.IsOffscreen:
                continue
            r = c.BoundingRectangle
            if r.width() < 40 or r.height() < 12 or (browser and r.top < wr.top + 85):
                continue                                    # salto la barra degli indirizzi del browser
            nm = (c.Name or "").lower()
            score = 2 if re.search(r"cerca|search|ricerca|trova|scrivi|messaggio|message", nm) else 1
            if not best or score > best[0]:
                best = (score, r)
                if score == 2:
                    break
    except Exception:  # noqa: BLE001
        return "?"
    if not best:
        return None
    r = best[1]
    winkeys.click((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    time.sleep(.2)
    return "campo"


def _guard_busy(n: str, t: str):
    """Mentre il guardiano dei video lavora, i comandi su schede e schermo aspettano (non devono cliccare in mezzo)."""
    try:
        import webnav
        if webnav.busy():
            if re.search(r"\b(ferma|fermati|stop|basta|annulla)\b", n):
                webnav.cancel()
                return {"reply": "Fermo il guardiano dei video."}
            return {"reply": f"Un attimo, {t}: sto facendo partire il video."}
    except Exception:  # noqa: BLE001
        pass
    return None


def _window_tabs(n: str, t: str):
    """Comandi «intelligenti» su finestre e schede. Agiscono SEMPRE sulla finestra su cui lavora l'utente (mai su Jarvis):
    chiudi questa finestra/scheda · vai alla terza scheda · chiudi la seconda scheda · scheda successiva/precedente ·
    chiudi tutto il browser."""
    import platform
    if platform.system() != "Windows":
        return None
    n = re.sub(r"\b(all|nell|sull|dall)'", lambda m: {"all": "alla ", "nell": "nella ", "sull": "sulla ", "dall": "dalla "}[m.group(1)], n)
    n = re.sub(r"\bl'", "la ", n).replace("  ", " ")
    nxt = re.fullmatch(r"(?:vai alla |passa alla )?(?:scheda|pagina|tab) (successiva|seguente|dopo)|prossima (?:scheda|pagina|tab)|"
                       r"(?:vai alla |passa alla )?(?:scheda|tab) (precedente|prima di questa)", n)
    goto = re.fullmatch(r"(?:vai|passa|torna|spostati|portami|apri|mettiti|entra|seleziona)(?: alla| sulla| nella| a| in| sul| al| la| il)? "
                        rf"(?:{TAB_WORDS} (?:numero )?)?(\w+)(?: {TAB_WORDS})?", n)
    close_this = re.fullmatch(rf"chiudi(?: (?:questa|questo|sta|la|il|quella|quello))? {TAB_WORDS}(?: (?:qui|attuale|corrente|aperta|dove (?:sono|siamo)))?|"
                              r"chiudi qui|chiudi questa|chiudi questo", n)
    close_nth = re.fullmatch(rf"chiudi (?:la |il )?(\w+) {TAB_WORDS}", n)
    close_all = re.fullmatch(r"chiudi (?:tutto il|il|tutta la|la) (?:browser|finestra intera|finestra del browser|firefox|chrome|edge)|"
                             r"chiudi tutta la finestra|chiudi tutte le schede", n)
    if goto and _ordinal(goto.group(1)) is None:
        goto = None
    if close_nth and _ordinal(close_nth.group(1)) is None:
        close_nth = None
    if not (nxt or goto or close_this or close_nth or close_all):
        return None
    import time as _time
    import winkeys
    h = winkeys.user_window()
    if not h:
        return {"reply": f"Non vedo nessuna finestra su cui agire, {t}."}
    title = winkeys.window_title(h)
    browser = winkeys.is_browser(h)
    if not winkeys.force_foreground(h):     # prima la porto davvero davanti (la HUD di Jarvis si fa da parte)
        return {"reply": f"Non riesco a portare davanti «{title[:40]}», {t}: Windows me lo blocca. Clicca tu sulla finestra e riprova."}
    _time.sleep(0.15)
    short = (title[:50] + "…") if len(title) > 50 else title
    import webnav

    def tab_count():
        try:
            return len(webnav.tabs(h))
        except Exception:  # noqa: BLE001
            return None

    def now_on():
        _time.sleep(0.35)
        nt = winkeys.window_title(winkeys.user32.GetForegroundWindow())
        for suf in (" — Mozilla Firefox", " - Mozilla Firefox", " - Google Chrome", " - Microsoft Edge", " - Brave", " - Opera"):
            nt = nt.replace(suf, "")
        nt = re.sub(r"^\(\d+\)\s*", "", nt)
        return (nt[:55] + "…") if len(nt) > 55 else nt

    if close_all:
        winkeys.user32.PostMessageW(h, 0x0010, 0, 0)        # WM_CLOSE: se c'è lavoro non salvato l'app chiede lei
        return {"reply": f"Chiudo «{short}»."}
    def cursor_close(match_title: str | None = None, k: int | None = None) -> bool:
        """Chiude una scheda con il CURSORE: clic sulla sua X (o clic centrale sulla scheda)."""
        try:
            tb = webnav.tabs(h)
        except Exception:  # noqa: BLE001
            return False
        tab = None
        if k is not None:
            tab = tb[k - 1] if 0 < k <= len(tb) else tb[k] if k < 0 and -k <= len(tb) else None
        elif match_title:
            tab = next((x for x in tb if x["name"].startswith(match_title[:20])), None)
        if not tab:
            return False
        l, tp_, r, b = tab["rect"]
        if r - l > 70:
            winkeys.click(r - 16, (tp_ + b) // 2)              # la X della scheda, a destra
        else:
            winkeys.click((l + r) // 2, (tp_ + b) // 2, button="middle")
        return True

    if close_this:
        if browser:                                          # nel browser «questa finestra/pagina» = la scheda in cui sei
            before_n, before_t = tab_count(), webnav.page_title(h)
            if not cursor_close(match_title=before_t):
                winkeys.hotkey("ctrl+w")
            _time.sleep(0.45)
            closed = (before_n is not None and (tab_count() or 0) < before_n) or webnav.page_title(h) != before_t \
                or not winkeys.user32.IsWindow(h)
            if not closed:                                   # secondo metodo: clic centrale sulla scheda attiva, poi ctrl+w
                for tb in webnav.tabs(h):
                    if before_t[:20] and tb["name"].startswith(before_t[:20]):
                        l, tp_, r, b = tb["rect"]
                        winkeys.click((l + r) // 2, (tp_ + b) // 2, button="middle")
                        break
                _time.sleep(0.45)
                closed = (before_n is not None and (tab_count() or 0) < before_n) or webnav.page_title(h) != before_t \
                    or not winkeys.user32.IsWindow(h)
            if not closed:
                return {"reply": f"Non sono riuscito a chiudere la scheda «{before_t[:45]}», {t}. Riprovo se me lo chiede."}
            if not winkeys.user32.IsWindow(h):
                return {"reply": "Scheda chiusa: era l'ultima, quindi si è chiuso anche il browser."}
            return {"reply": f"Scheda chiusa. Ora sei sulla scheda «{now_on()}»."}
        winkeys.user32.PostMessageW(h, 0x0010, 0, 0)
        return {"reply": f"Chiudo «{short}»."}
    if not browser:
        return None                                          # app senza schede standard: ci pensa Gemini guardando lo schermo
    if close_nth:
        if not cursor_close(k=_ordinal(close_nth.group(1))):
            _goto_tab(winkeys, _ordinal(close_nth.group(1)))
            _time.sleep(0.2)
            winkeys.hotkey("ctrl+w")
        return {"reply": f"Chiusa la scheda ({close_nth.group(1)}). Ora sei sulla scheda «{now_on()}»."}
    if nxt:
        try:
            tb = webnav.tabs(h)
            cur = webnav.page_title(h)
            i = next(i for i, x in enumerate(tb) if cur[:20] and x["name"].startswith(cur[:20]))
            j = i - 1 if nxt.group(2) else i + 1
            if 0 <= j < len(tb):
                l, tp_, r, b = tb[j]["rect"]
                winkeys.click(l + min(60, (r - l) // 3), (tp_ + b) // 2)
                return {"reply": f"Sei sulla scheda «{now_on()}»."}
        except Exception:  # noqa: BLE001
            pass
        winkeys.hotkey("ctrl+shift+tab" if nxt.group(2) else "ctrl+tab")
        return {"reply": f"Sei sulla scheda «{now_on()}»."}
    k = _ordinal(goto.group(1))
    n_tabs = tab_count()
    if n_tabs and k > n_tabs:
        return {"reply": f"Ci sono solo {n_tabs} schede aperte, {t}."}
    _goto_tab(winkeys, k, h)
    return {"reply": f"Sei sulla scheda {goto.group(1)}: «{now_on()}»."}


def _window_refs(n: str, t: str) -> dict | None:
    """Finestre e schede numerate e riferimenti a voce: «quell'altra», «la prima», «quella di prima», «chiudi l'altra»,
    «vai alla finestra 2», «quali finestre ci sono». Se il riferimento è ambiguo chiede il numero (mai indovinare)."""
    if not IS_WIN:
        return None
    import winmem
    import winkeys
    winmem.start()
    n = re.sub(r"\b(?:all|sull|nell|dell|quell|l)' ?altr[ao]\b|\bquella altra\b|\bquell altra\b|\bl altra\b", "altra", n)
    n = re.sub(r"\s+", " ", n).strip()

    def tabs_of(h):
        try:
            import webnav
            return webnav.tabs(h)
        except Exception:  # noqa: BLE001
            return []

    def act_window(action: str, h, num: int | None = None, total: int | None = None) -> dict:
        title = (winkeys.window_title(h) or "?")[:50]
        label = f"la finestra {num} «{title}»" if num else f"«{title}»"
        if action == "close":
            if winmem.close(h):
                return {"reply": f"Chiusa {label}."}
            return {"reply": f"Ho chiesto di chiudere {label}, ma è ancora aperta: forse chiede una conferma (lavoro non salvato). Guardi lei."}
        if winmem.focus(h):
            return {"reply": f"Eccomi: {label[3:] if label.startswith('la ') else label}."}
        return {"reply": f"Windows non mi lascia portare davanti {label}: la clicchi una volta lei."}

    def act_tab(action: str, h, tabs, k: int) -> dict:
        l, tp_, r, b = tabs[k - 1]["rect"]
        name = tabs[k - 1]["name"][:45]
        winkeys.force_foreground(h)
        if action == "close":
            if r - l > 70:
                winkeys.click(r - 16, (tp_ + b) // 2)
            else:
                winkeys.click((l + r) // 2, (tp_ + b) // 2, button="middle")
            return {"reply": f"Chiusa la scheda {k} «{name}»."}
        winkeys.click(l + min(60, (r - l) // 3), (tp_ + b) // 2)
        return {"reply": f"Sei sulla scheda {k} «{name}»."}

    def ask(action: str, kind: str, cands: list, h=None) -> dict:
        winmem.CHOICE.clear()
        winmem.CHOICE.update({"action": action, "kind": kind, "cands": cands, "h": h, "t": time.time()})
        verbo = "chiudo" if action == "close" else "apro"
        if kind == "tab":
            elenco = " · ".join(f"{i}: «{x['name'][:35]}»" for i, x in enumerate(cands, 1))
        else:
            elenco = winmem.describe(cands)
        nums = ", la ".join(str(i) for i in range(1, len(cands))) + f" o la {len(cands)}"
        return {"reply": f"Quale {verbo}, la {nums}? {elenco}"}

    # ---- risposta a «quale, la 1 o la 2?»
    ch = dict(winmem.CHOICE)
    if ch and time.time() - ch.get("t", 0) < 60:
        m = re.fullmatch(r"(?:la |il |quella |numero |la numero |finestra |scheda )*(\w+)(?: finestra| scheda)?", n)
        k = _ordinal(m.group(1)) if m else None
        if k:
            cands = ch["cands"]
            if k == -1:
                k = len(cands)
            winmem.CHOICE.clear()
            if not 1 <= k <= len(cands):
                return {"reply": f"Ce ne sono solo {len(cands)}, {t}."}
            if ch["kind"] == "tab":
                return act_tab(ch["action"], ch["h"], cands, k)
            return act_window(ch["action"], cands[k - 1], k)
        if re.fullmatch(r"(?:nessuna|niente|lascia (?:stare|perdere)|annulla|no)", n):
            winmem.CHOICE.clear()
            return {"reply": "Va bene, non tocco niente."}

    # ---- elenco
    if re.fullmatch(r"(?:quali|che) finestre (?:ci sono|ho|sono aperte|ho aperto|hai)(?: aperte)?|elenca le finestre|lista (?:delle )?finestre|"
                    r"che finestre ho aperto|mostrami le finestre", n):
        hs = winmem.refresh()
        return {"reply": f"Finestre aperte: {winmem.describe(hs)}." if hs else "Non vedo finestre aperte."}

    cur = winkeys.user_window()
    # ---- «torna a quella di prima»
    if re.fullmatch(r"(?:torna|vai|passa|riportami|portami)(?: a| alla| sulla| nella)? (?:quella|finestra|la finestra) (?:di prima|precedente)|"
                    r"torna a quella di prima|(?:la )?finestra di prima|torna dove (?:ero|eravamo)", n):
        h = winmem.previous(cur)
        if not h:
            return {"reply": f"Non ricordo un'altra finestra aperta prima di questa, {t}."}
        return act_window("focus", h)

    # ---- «chiudi l'altra», «vai sull'altra», «passa all'altra scheda»
    m = re.fullmatch(r"(chiudi|chiudimi|vai|passa|torna|portami|mettiti|apri|spostati)(?: su| sulla| nella| alla| a| la| l)? ?altra"
                     r"(?: (finestra|scheda|pagina|tab))?(?: di ([\w ]+))?", n)
    if m:
        action = "close" if m.group(1).startswith("chiud") else "focus"
        noun, app = m.group(2), m.group(3)
        if not cur and not app:
            return {"reply": f"Non vedo finestre su cui lavorare, {t}."}
        if noun in ("scheda", "pagina", "tab"):
            tabs = tabs_of(cur)
            import webnav
            cur_t = webnav.page_title(cur)[:20]
            idx = next((i for i, x in enumerate(tabs) if cur_t and (x["name"].startswith(cur_t[:15]) or cur_t.startswith(x["name"][:15]))), None)
            if len(tabs) == 2 and idx is not None:
                return act_tab(action, cur, tabs, 2 - idx)
            if len(tabs) < 2:
                return {"reply": f"C'è una sola scheda aperta, {t}."}
            return ask(action, "tab", tabs, cur)
        scope = winmem.by_app_name(app) if app else winmem.same_app(cur)
        if len(scope) < 2 and not app:
            if not noun and winkeys.is_browser(cur) and len(tabs_of(cur)) >= 2:
                return _window_refs(re.sub(r"altra$", "altra scheda", n), t)      # una finestra sola: «l'altra» = scheda
            scope = winmem.refresh()
        others = [h for h in scope if h != cur]
        if len(others) == 1:
            return act_window(action, others[0], scope.index(others[0]) + 1)
        if not others:
            return {"reply": f"Non c'è un'altra finestra aperta, {t}."}
        return ask(action, "win", scope)

    # ---- «chiudi la finestra 2 (di firefox)», «vai alla prima finestra»
    m = re.fullmatch(r"(chiudi|chiudimi|vai|passa|torna|portami|mettiti|apri|spostati|porta davanti)(?: alla| sulla| nella| a| la| il)? "
                     r"(?:finestra (?:numero )?(\w+)|(\w+) finestra)(?: di ([\w ]+))?", n)
    if m:
        k = _ordinal(m.group(2) or m.group(3) or "")
        if not k:
            return None
        app = m.group(4)
        scope = winmem.by_app_name(app) if app else (winmem.same_app(cur) if cur else [])
        if not app and len(scope) < 2:
            return None                       # una sola finestra: «la seconda finestra» = scheda (come prima)
        if k == -1:
            k = len(scope)
        if not 1 <= k <= len(scope):
            return {"reply": (f"C'è una sola finestra" if len(scope) == 1 else f"Ci sono solo {len(scope)} finestre")
                    + (f" di {app}" if app else "") + f", {t}."}
        return act_window("close" if m.group(1).startswith("chiud") else "focus", scope[k - 1], k)
    return None


def _memory_click(n: str) -> dict | None:
    """Se l'elemento nominato era già visibile (memoria visiva), lo clicco subito: niente screenshot, niente cervello."""
    m = MEM_RE.fullmatch(n)
    if not m:
        return None
    if m.group(1) in ("apri", "aprimi", "vai") and not re.search(r"\b(chat|contatto|conversazione|gruppo|canale|video|link)\b", n):
        return None                       # «apri Discord» resta un'app; «apri la chat di…» passa di qui
    target, app = m.group(2), m.group(3)
    if target in ("qui", "li", "la", "questo", "questa", "quello", "quella", "avanti", "indietro", "invio", "enter"):
        return None
    try:
        import watcher
        hit = watcher.click(target, watcher.APP_WORDS.get(app) if app else None)
    except Exception:  # noqa: BLE001
        return None
    return {"reply": _ok(f"Entro su {hit}.")} if hit else None


PENDING: dict = {}  # azione in attesa di conferma (spegnimento, riavvio…)
POWER_WORDS = {"shutdown": "spegnere", "restart": "riavviare", "sleep": "mettere in sospensione"}


def _ask_power(action: str, minutes: int, t: str) -> dict:
    import time as _time
    PENDING.clear()
    PENDING.update(action=action, minutes=minutes, until=_time.time() + 25)
    when = f" tra {minutes} minuti" if minutes else ""
    return {"reply": f"Vuole davvero {POWER_WORDS[action]} il PC{when}, {t}? Dica «sì» per confermare."}


FAREWELLS = ["Sistemi in standby. Buona notte, {t}.", "Chiudo tutti i sistemi. È stato un piacere, {t}. Buona notte.",
             "Spengo il nucleo e salvo tutto. A domani, {t}.", "Disattivazione in corso. Riposi bene, {t}."]
THERAPY_OPEN = re.compile(r"(prendi|prenditi|vai a prendere) (i |dei )?pop ?corn|ho bisogno di parlarti|(ti )?devo parlare|devo parlarti|"
                          r"possiamo parlare( un po)?|ho bisogno di sfogarmi|mi ascolti( un attimo)?|ho bisogno di un consiglio( serio)?|"
                          r"modalita (psicologo|ascolto)|fai lo psicologo")
THERAPY_CLOSE = re.compile(r"(ok |va bene )?(grazie )?(torniamo|tornare|torna) al lavoro|fine (della )?(seduta|sessione)|chiudiamo (qui|la seduta)|"
                           r"(esci dalla|basta) modalita (psicologo|ascolto)|torna (normale|in modalita normale)|grazie (della chiacchierata|per avermi ascoltato)")


# ====================================================================== vocabolario pratico + frasi imparate
ALIAS_PATH = __import__("pathlib").Path(__file__).with_name("data") / "aliases.json"
_ALIASES: dict | None = None
NO_LEARN = re.compile(r"\b(invia|manda|spegni|riavvia|elimina|cancella|compra|acquista|paga|password|formatta|disinstalla|"
                      r"sospendi|chiuditi|spegniti)\b")
INFINITIVES = {"cliccare": "clicca", "cliccarci": "clicca", "aprire": "apri", "aprirmi": "apri", "chiudere": "chiudi",
               "scrivere": "scrivi", "digitare": "scrivi", "cercare": "cerca", "premere": "premi", "scorrere": "scorri",
               "ingrandire": "ingrandisci", "tornare": "torna", "andare": "vai", "mettere": "metti", "fermare": "ferma",
               "riprendere": "riprendi", "passare": "passa", "abbassare": "abbassa", "alzare": "alza", "selezionare": "clicca",
               "toccare": "clicca", "ridurre": "riduci", "spostarti": "vai", "mostrarmi": "mostrami"}
SYNONYMS = [
    (r"^(?:tocca|pigia|spingi|schiaccia|picchia|seleziona|batti su|dai un clic su|fai clic su|fai click su|click su|click)\b", "clicca"),
    (r"^(?:trova|trovami|cercami|ricerca|fammi cercare)\b", "cerca"),
    (r"^(?:digita|digitami|inserisci|batti|scrivimi|metti scritto)\b", "scrivi"),
    (r"^(?:esci da|chiudimi|togli di mezzo|levami|leva)\b", "chiudi"),
    (r"^(?:vai indietro|torna indietro|indietro|torna alla pagina di prima|pagina di prima)$", "torna indietro"),
    (r"^(?:vai giu|scendi giu|scorri giu|vai in basso|scendi un po|giu)$", "scorri giu"),
    (r"^(?:vai su|sali|scorri su|torna su|vai in alto|su)$", "scorri su"),
    (r"^(?:allarga|fai grande|massimizza|metti a tutto schermo|tutto schermo)\b", "ingrandisci"),
    (r"^(?:stoppa|metti in pausa|fermalo|fermala|bloccalo|pausa un attimo)$", "pausa"),
    (r"^(?:continua|fai ripartire|rimetti play|riparti|vai avanti col video)$", "riprendi"),
    (r"^(?:aprimi|lanciami|avviami|fammi partire|fammi aprire|accendi)\b", "apri"),
    (r"^(?:ricarica|aggiorna|refresh)$", "ricarica la pagina"),
]


def _aliases() -> dict:
    global _ALIASES
    if _ALIASES is None:
        try:
            import json
            _ALIASES = json.loads(ALIAS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _ALIASES = {}
    return _ALIASES


def alias_of(n: str) -> str | None:
    return _aliases().get(re.sub(r"\s+", " ", n).strip())


def learn_alias(said: str, meaning: str):
    """Una frase nuova capita dal contesto diventa equivalente: la prossima volta è istantanea, senza chiedere."""
    a, b = norm(said).strip(), norm(meaning).strip()
    a = re.sub(r"^(jarvis|ok|dai|allora|ehi)\s+", "", a)
    if not a or a == b or len(a) > 80 or NO_LEARN.search(a) or NO_LEARN.search(b):
        return
    d = _aliases()
    if d.get(a) == b:
        return
    d[a] = b
    if len(d) > 300:
        for k in list(d)[:50]:
            d.pop(k, None)
    try:
        import json
        ALIAS_PATH.parent.mkdir(parents=True, exist_ok=True)
        ALIAS_PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("Imparato: «%s» = «%s»", a, b)
    except Exception:  # noqa: BLE001
        pass


def canonical(n: str) -> str:
    """Riscrive una frase colloquiale nella forma che Jarvis conosce: «mi puoi cliccare sulla lente per favore» →
    «clicca sulla lente», «tocca accetta» → «clicca accetta», «trovami un ristorante» → «cerca un ristorante»."""
    c = re.sub(r"\s+", " ", n).strip()
    for _ in range(3):
        c = re.sub(r"^(?:jarvis|ok|okay|dai|allora|ehi|senti|ascolta|per favore|perfavore|per piacere|scusa|ora|adesso|"
                   r"puoi|potresti|mi puoi|me lo puoi|riesci a|riusciresti a|vorrei che tu|voglio che tu|fammi il favore di|"
                   r"ti chiedo di|prova a|devi|mi|me)\s+", "", c)
        c = re.sub(r"\s+(?:per favore|perfavore|grazie|subito|un attimo|dai|jarvis|ora|adesso|veloce|please|ok)$", "", c)
    w = c.split(" ", 1)
    if w and w[0] in INFINITIVES:
        c = INFINITIVES[w[0]] + (" " + w[1] if len(w) > 1 else "")
    for pat, rep_ in SYNONYMS:
        if re.search(pat, c):
            c = re.sub(pat, rep_, c, count=1)
            break
    c = re.sub(r"^clicca (?:su )?(?:la |il |lo |l )?(.+)$", lambda m: "clicca su " + m.group(1) if not m.group(1).startswith(("su ", "sul", "sulla", "sullo")) else "clicca " + m.group(1), c)
    return c.strip()


def handle(text: str, source: str = "ui", mode: str = "normal", _chain: bool = True) -> dict | None:
    """Come _handle_core, ma capisce anche sinonimi e frasi già imparate (vocabolario dinamico)."""
    res = _handle_core(text, source, mode, _chain)
    if res is not None or mode == "therapist":
        return res
    n = norm(text).strip()
    a = alias_of(re.sub(r"^(jarvis|ok|dai|allora|ehi)\s+", "", n))
    if a:
        log.info("Frase imparata: «%s» → «%s»", n, a)
        return _handle_core(a, source, mode, _chain)
    c = canonical(n)
    if c and c != n:
        res = _handle_core(c, source, mode, _chain)
        if res and res.get("reply"):
            log.info("Sinonimo: «%s» → «%s»", n, c)
            learn_alias(n, c)
        return res
    return None


def _handle_core(text: str, source: str = "ui", mode: str = "normal", _chain: bool = True) -> dict | None:
    """Restituisce {'reply': ..., 'after': azione_ui, 'mode': ...} oppure None se la frase va mandata al cervello.
    Se c'è 'mode' ma non 'reply', il server cambia modalità e poi passa la frase al cervello."""
    import time as _time
    n = norm(text)
    for _ in range(2):   # "ok, apri Discord" / "ascoltami bene, apri Discord" → "apri discord"
        n = re.sub(r"^(ok|okay|dai|allora|senti|ascolta|ascoltami|ascoltami bene|ehm|bene|adesso|su|forza|per piacere)\s+(?=\w)", "", n)
    t0 = _t()
    # ---- CHIUSURA DI JARVIS ("chiuditi jarvis", "jarvis vai a dormire")
    if re.fullmatch(r"(ok |dai |adesso |ora )?(chiuditi|spegniti|vai a dormire|puoi andare a dormire|disattivati|chiudi (il )?programma|"
                    r"esci|termina|arresta (il )?sistema|chiudi jarvis|spegni jarvis|vai a nanna|buonanotte vai a dormire)( pure)?", n) \
            or re.fullmatch(r"(chiuditi|spegniti|vai a dormire)", norm(text.replace("jarvis", ""))):
        mine = settings.phrases("farewell")
        return {"reply": (random.choice(mine).replace("{t}", t0) if mine else random.choice(FAREWELLS).format(t=t0)), "after": "quit"}
    # ---- MODALITÀ ASCOLTO (psicologo)
    if mode == "therapist":
        if THERAPY_CLOSE.search(n):
            return {"reply": _pick(f"È stato un piacere ascoltarla, {t0}. Quello che ci siamo detti resta tra noi. Torniamo al lavoro.",
                                   f"Quando vuole, io ci sono, {t0}. Ora rimettiamoci all'opera.",
                                   f"Seduta conclusa, {t0}. Si ricordi di essere gentile con se stesso. Torno operativo."), "mode": "normal"}
        return None  # durante la seduta tutto il resto va al cervello (niente comandi rapidi per errore)
    if THERAPY_OPEN.search(n) and len(n.split()) <= 9:
        return {"mode": "therapist"}
    n = n
    # ---- risposta a una conferma in sospeso (spegni/riavvia/sospendi)
    if PENDING and PENDING.get("until", 0) > _time.time():
        if re.fullmatch(r"(si|sì|si si|conferma|confermo|confermato|vai|procedi|certo|ok|okay|fallo|esatto|si grazie|si spegni|spegni)( pure)?", n):
            act = dict(PENDING); PENDING.clear()
            return {"reply": pc.power(act["action"], act["minutes"], confirmed=True)}
        if re.fullmatch(r"no|annulla|lascia (stare|perdere)|niente|non (farlo|spegnere)|aspetta|ferma", n):
            PENDING.clear()
            return {"reply": f"Annullato, {_t()}. Il PC resta acceso."}
        PENDING.clear()
    elif PENDING:
        PENDING.clear()
    # ---- «Non è cambiato nulla. Vuoi che riprovi?» → sì / no
    try:
        import verify
        if verify.pending_retry():
            if verify.YES_RE.fullmatch(n):
                return _retry_last()
            if verify.NO_RE.fullmatch(n):
                verify.RETRY.clear()
                return {"reply": f"Va bene, {_t()}, lascio stare."}
    except Exception:  # noqa: BLE001
        pass
    # ---- macro di ricerca sulla pagina di un servizio («cerca Dune», «il 2», «riproduci il 2») — vedi searchmacro.py
    try:
        import searchmacro
        if re.fullmatch(r"(?:stop|ferma|fermati|annulla|lascia stare|lascia perdere)(?: tutto)?", n) and \
                searchmacro.STATE.get("stato") not in (None, "PRONTO", "VERIFICA_FINALE", "NUMERA_RISULTATI", "FERMATO", "FALLITO"):
            searchmacro.cancel()
        rm = searchmacro.route(n, text)
        if rm:
            return {"reply": rm}
    except Exception as e:  # noqa: BLE001
        log.info("macro di ricerca: %s", e)
    raw0 = re.sub(r"\b(jarvis|giarvis)\b", "", re.sub(r"[^a-zàèéìòù' ]", " ", text.lower())).split()
    if mode != "therapist" and " ".join(raw0) in ("grazie", "grazie mille", "grazie tante", "ti ringrazio", "grazie di tutto", "grazie ancora"):
        return {"reply": _pick(f"Dovere, {t0}.", f"Sempre a disposizione, {t0}.", "È un piacere.", "Per lei questo e altro.")}
    if not n and re.search(r"jarvis|giarvis|gervis|jervis", text, re.I):
        n = "ciao"  # ha detto solo "Jarvis"
    t = _t()
    import routines
    # ---- routine: crea / elenca / elimina / esegui
    if _chain:
        created = routines.parse_create(text)
        if created:
            res = routines.create_routine(*created)
            return {"reply": res if res.startswith("ERRORE") else f"Routine «{created[0]}» salvata, {t}: {len(created[1])} azioni."}
    m = re.fullmatch(r"(?:elimina|cancella|rimuovi|togli) (?:la )?routine (.+)", n)
    if m:
        return {"reply": routines.delete_routine(m.group(1)).replace("ERRORE: ", "")}
    if re.fullmatch(r"(quali|che) routine (hai|ho|abbiamo|ci sono)|elenca (le )?routine|le mie routine|lista (delle )?routine", n):
        return {"reply": routines.list_routines()}
    r = routines.find(n)
    if r:
        return _routine(r, source, mode)
    # ---- modalità Live (conversazione a voce in tempo reale con Gemini)
    if re.fullmatch(r"(?:attiva |avvia |apri |passa (?:alla |in )?|entra in |vai in |metti (?:la )?)?(?:la )?(?:modalita live|gemini live|live talk|"
                    r"conversazione live|chiamata live|modalita conversazione)|parliamo( dal vivo| live| a voce)?|facciamo (due chiacchiere|una chiacchierata)", n):
        return {"live": "start"}
    # ---- profili rapidi ("modalità notte")
    m = PROFILE_RE.fullmatch(n)
    if m:
        name = {"gioco": "gaming", "normale": "standard"}.get(m.group(1), m.group(1))
        settings.apply_profile(name)
        if tools.ui_event:
            tools.ui_event({"type": "ui", "action": "settings"})
        vol = settings.PROFILES[name]["volume"]
        if vol is not None:
            pc.volume(level=vol)
        return {"reply": {"lavoro": f"Profilo lavoro attivo, {t}.", "gaming": "Profilo gaming attivo. Buona partita.",
                          "notte": "Profilo notte. Parlo piano.", "standard": f"Profilo standard ripristinato, {t}."}[name]}
    # ---- diagnostica
    if re.fullmatch(r"(stato|controllo|check|diagnostica)( dei| del)? (sistemi|sistema)|diagnostica|come stai messo|"
                    r"fai (una |la )?diagnostica|stato dei servizi|tutto (ok|a posto)\??", n) and STATUS:
        return {"reply": STATUS()}
    # ---- più azioni in una frase
    if _chain and re.match(r"apri ", n) and (" e " in n or "," in text):     # «apri il primo e il terzo sito», «apri youtube e netflix»
        r = _web_nav(n, t, text)
        if r:
            return r
    if _chain:
        ch = _chain_actions(text, source, mode)
        if ch:
            return ch
    # ---- promemoria veloce: "ricordami di X tra N minuti"
    m = re.fullmatch(r"(?:ricordami|ricorda(?:mi)? che devo|fammi ricordare) (?:di |che )?(.+?) tra " + NUM + r" (minuti|minuto|ore|ora)", n) or \
        re.fullmatch(r"tra " + NUM + r" (minuti|minuto|ore|ora) ricordami (?:di |che )?(.+)", n)
    if m:
        g = m.groups()
        what, qty, unit = (g[0], g[1], g[2]) if not g[0].isdigit() and g[0] not in NUM_WORDS else (g[2], g[0], g[1])
        q = _num(qty) or 1
        minutes = q * 60 if unit.startswith("or") else q
        tools.set_reminder(text=what, in_minutes=minutes)
        return {"reply": f"Glielo ricordo tra {q} {unit}, {t}."}
    if not n or len(n.split()) > 9:
        return None

    # ---- stand-by ("a cuccia")
    if re.fullmatch(r"(vai )?a cuccia|cuccia|dormi|riposati|(vai |mettiti )?in stand ?by|"
                    r"stand ?by|modalita (riposo|stand ?by)|buonanotte|silenzio radio", n):
        return {"reply": _pick(f"Agli ordini, {t}. Mi metto a cuccia.", f"Vado a riposare, {t}. Mi chiami quando serve.",
                               f"Stand-by attivato, {t}."), "after": "standby"}

    # ---- saluti di risveglio (istantanei)
    if re.fullmatch(r"(ciao|buongiorno|buonasera|buon pomeriggio|salve|eccoti|sveglia|svegliati|sei sveglio|ci sei|sei li|"
                    r"bentornato|ehila)", n):
        h = dt.datetime.now().hour
        sal = "Buongiorno" if 5 <= h < 13 else "Buon pomeriggio" if 13 <= h < 18 else "Buonasera"
        mine = settings.phrases("greet")
        if mine:
            return {"reply": random.choice(mine).replace("{t}", t).replace("{saluto}", sal)}
        return {"reply": _pick(f"{sal}, {t}.", f"{sal}, {t}. Sono qui.", f"Ai suoi ordini, {t}.", f"Eccomi, {t}.")}

    # ---- vista: guarda lo schermo
    if re.fullmatch(r"(cosa|che cosa|che) (vedi|c'e|ce|c e)( sullo schermo| sul mio schermo| qui| adesso)?|guarda (lo |il mio )?schermo|"
                    r"dai un'?occhiata( allo schermo)?|guarda (qui|questo)|descrivi (lo schermo|quello che vedi)|"
                    r"leggimi (lo schermo|questo|quello che c'e scritto)|cosa sto (facendo|guardando)", n):
        import vision
        if tools.ui_event:
            tools.ui_event({"type": "ui", "action": "look"})
        return {"reply": vision.see(text)}

    # ---- clic su pulsanti che mandano, comprano o cancellano: solo con un sì esplicito dell'utente
    confirmed = False
    mc = re.match(r"(?:si|sì|confermo|conferma|si confermo)[ ,]+((?:clicca|premi|cliccami) .+)", n)
    if mc:
        n, confirmed = mc.group(1), True
    if re.match(r"(clicca|cliccami|clicka|clic|premi|schiaccia|tocca|spingi) ", n) and DANGER_RE.search(n) and not confirmed:
        what = DANGER_RE.search(n).group(0)
        return {"reply": f"«{what.capitalize()}» manda, compra o cancella qualcosa: per sicurezza lo faccio solo se me lo "
                         f"conferma. Dica «sì, clicca {what}»."}
    # ---- agire sullo schermo (cookie, clic, ricerche nella pagina)
    if re.search(r"\b(accetta|rifiuta|nega|chiudi|blocca|consenti|togli|leva)\b.*\bcookie", n) or \
       re.match(r"(clicca|cliccami|clicka|clic|premi|schiaccia|tocca|spingi) ", n) or \
       re.match(r"(cercami|cerca) .+ (in questa|nella stessa|in quella|su questa|nella) (pagina|finestra|scheda|sito)", n) or \
       re.match(r"chiudi (questo|il|quel) (popup|pop up|banner|avviso|annuncio)", n):
        r = _memory_click(n)          # già visto? clic immediato sulla posizione esatta
        if r:
            return r
        r = _direct_click(n)          # elemento con quel nome nella finestra davanti? clic in meno di un secondo, senza AI
        if r:
            return r
        import vision
        if tools.ui_event:
            tools.ui_event({"type": "ui", "action": "look"})
        mt = CLICK_RE.fullmatch(n)
        tgt = mt.group(1).strip() if mt and len(mt.group(1)) <= 40 else ""
        return {"reply": vision.act(text, max_steps=10, budget_s=40, simple=bool(tgt), target=tgt)}
    if re.fullmatch(r"(scorri|vai|scendi) (giu|in basso)( di piu| ancora)?|scorri|scendi", n):
        import vision
        import winkeys
        vision.hide_jarvis()
        l, tp, w, h = winkeys.virtual_screen()
        winkeys.scroll(-8, l + w // 2, tp + h // 2)
        return {"reply": "Scorro giù."}
    if re.fullmatch(r"(scorri|vai|sali|torna) (su|in alto|in cima)", n):
        import vision
        import winkeys
        vision.hide_jarvis()
        l, tp, w, h = winkeys.virtual_screen()
        winkeys.scroll(8, l + w // 2, tp + h // 2)
        return {"reply": "Scorro su."}
    r = _guard_busy(n, t) if re.match(r"(chiudi|vai|passa|apri|clicca|scheda|pagina|ferma|stop|basta|annulla)", n) else None
    if r:
        return r
    r = _web_nav(n, t, text)          # «apri il primo sito», «apri i primi 3 in pagine diverse», guardiano dei video
    if r:
        return r
    r = _window_refs(n, t)            # «chiudi quell'altra», «torna a quella di prima», «chiudi la finestra 2 di firefox»…
    if r:
        return r
    r = _window_tabs(n, t)            # «chiudi questa finestra», «vai alla terza scheda», «scheda successiva»…
    if r:
        return r
    keys = {r"(torna alla |vai alla )?pagina (precedente|indietro)|torna indietro( di una pagina)?|indietro di una pagina": "alt+left",
            r"pagina (successiva|avanti)|vai avanti": "alt+right", r"ricarica( la pagina)?|aggiorna la pagina": "f5",
            r"(apri una |apri )?nuova scheda": "ctrl+t", r"chiudi (la |questa )?scheda": "ctrl+w",
            r"riapri (la )?scheda( chiusa)?": "ctrl+shift+t", r"(metti a |vai a )?schermo intero (il video|youtube)": "f"}
    for pat, combo in keys.items():
        if re.fullmatch(pat, n):
            import vision
            import verify
            import winkeys
            vision.hide_jarvis()
            before, t_a, how = verify.sig(), time.time(), "tastiera"
            BUTTONS = {"alt+left": "Indietro", "alt+right": "Avanti", "f5": "Ricarica", "ctrl+t": "Apri una nuova scheda"}
            hit = None
            if IS_WIN and combo in BUTTONS:          # con il CURSORE: il pulsante del browser (Indietro, Avanti, Ricarica…)
                try:
                    import live
                    hit = live.click_now(BUTTONS[combo])
                    how = "cursore"
                except Exception:  # noqa: BLE001
                    hit = None
            if not hit:
                winkeys.hotkey(combo)
                how = "tastiera"
            ok, det = verify.wait_change(before, None, timeout=1.2)
            verify.record("comando", n, how, combo, t_a, ok, det)
            if not ok:
                return {"reply": verify.ask_retry("tasto", n, n, how)}
            return {"reply": _ok(_pick("Fatto.", "Eseguito."))}

    # ---- finestra: background / primo piano
    if re.fullmatch(r"(vai |mettiti )?(in )?(background|secondo piano)|riduciti( a icona)?|riduci (la finestra|a icona)|"
                    r"nasconditi|sparisci|minimizzati|minimizza( la finestra)?|togliti di mezzo|levati", n):
        if source != "ui":
            return None
        pc.jarvis_window("minimize")
        return {"reply": _pick(f"Mi metto da parte, {t}. Resto in ascolto.", f"Passo in background, {t}.")}
    if re.fullmatch(r"torna( qui| su)?|mostrati|fatti vedere|vieni (qui|fuori)|(torna a |metti )?schermo intero|"
                    r"apri (la )?finestra|riappari|massimizzati", n):
        if source != "ui":
            return None
        pc.jarvis_window("restore")
        return {"reply": _pick(f"Eccomi, {t}.", f"Sono qui, {t}.")}

    # ---- volume
    m = re.fullmatch(r"(?:metti |imposta |setta |porta |regola |cambia )?(?:il )?volume (?:a |al |allo |su |sul )?"
                     + NUM + r"(?: ?%| per ?cento)?", n)
    if m:
        return {"reply": pc.volume(level=_num(m.group(1)))}
    m = re.fullmatch(r"(?:alza|aumenta|sali|alzami)(?: il| un po (?:il )?)?(?: volume)?(?: un po| ancora| di " + NUM +
                     r"(?: ?%| per ?cento)?)?|piu forte|volume su|alzalo( un po)?|alza un po|piu volume", n)
    if m:
        step = _num(m.group(1)) if m.lastindex else None
        return {"reply": pc.volume(change=step or 10)}
    m = re.fullmatch(r"(?:abbassa|diminuisci|riduci|abbassami)(?: il| un po (?:il )?)?(?: volume)?(?: un po| ancora| di " + NUM +
                     r"(?: ?%| per ?cento)?)?|piu piano|volume giu|abbassalo( un po)?|abbassa un po|meno volume", n)
    if m:
        step = _num(m.group(1)) if m.lastindex else None
        return {"reply": pc.volume(change=-(step or 10))}
    if re.fullmatch(r"muto|metti (in )?muto|silenzia( il pc| tutto| l'audio)?|togli (l')?audio|disattiva (l')?audio|"
                    r"azzera (il )?volume|zitto tutto", n):
        return {"reply": pc.volume(mute=True)}
    if re.fullmatch(r"(riattiva|rimetti|ridammi) (l')?audio|togli (il )?muto|smuta|audio on", n):
        return {"reply": pc.volume(mute=False)}
    if re.fullmatch(r"(a )?(che|quanto) (e|sta) (il |al )?volume|quanto e alto il volume|livello (del )?volume|"
                    r"che volume (e|c'e|abbiamo)|(a )?quanto (e|sta) il volume|quanto volume (c'e|ho)", n):
        v = pc.get_volume()
        return {"reply": f"Il volume è al {v} per cento, {t}." if v is not None else "Non riesco a leggere il volume."}

    # ---- musica / video
    if re.fullmatch(r"(metti in )?pausa|pausa (la )?(musica|canzone|video)|ferma (la )?(musica|canzone|video)|stoppa( la musica)?", n):
        pc.media_control("play_pause")
        return {"reply": "In pausa."}
    if re.fullmatch(r"(?:premi |clicca |fai |metti )?(?:play|riproduci|sul tasto play|sul tasto riproduci|su play|su riproduci)", n):
        r = _press_play_button()                       # nel browser: clic sul tasto Riproduci/Play che si vede (qualsiasi sito)
        if r:
            return r
        pc.media_control("play_pause")
        return {"reply": "Riprendo."}
    if re.fullmatch(r"play|riprendi( la musica| il video)?|fai ripartire( la musica)?|continua (la musica|il video)|"
                    r"rimetti (la musica|play)", n):
        pc.media_control("play_pause")
        return {"reply": "Riprendo."}
    if re.fullmatch(r"(la )?prossima( canzone)?|canzone (successiva|dopo)|(passa alla )?(successiva|prossima)|skip|skippa|"
                    r"salta( (questa|la) canzone)?|cambia canzone|next|avanti( canzone)?", n):
        pc.media_control("next")
        return {"reply": _pick("Prossima.", "Cambio canzone.")}
    if re.fullmatch(r"(la )?canzone (precedente|prima)|(torna alla )?precedente|(canzone )?indietro|metti quella di prima", n):
        pc.media_control("previous")
        return {"reply": "Torno alla precedente."}

    # ---- ora e data
    if re.fullmatch(r"che ore sono|che ora e|dimmi l'ora|ore|che ore abbiamo|sai (che ore sono|l'ora)", n):
        now = dt.datetime.now()
        return {"reply": f"Sono le {now.hour}:{now:%M}, {t}."}
    if re.fullmatch(r"che giorno e( oggi)?|che data e( oggi)?|quanti ne abbiamo( oggi)?", n):
        return {"reply": f"Oggi è {tools.now_text().split(',')[0]}, {t}."}

    # ---- PC
    if re.fullmatch(r"blocca (il )?(pc|computer|schermo)", n):
        pc.lock_pc()
        return {"reply": f"PC bloccato, {t}."}
    if re.fullmatch(r"(fai |fammi |scatta )?(uno |lo )?screenshot|cattura (lo )?schermo|screen", n):
        r = pc.screenshot()
        return {"reply": "Screenshot salvato nella cartella Immagini, Jarvis." if not r.startswith("ERRORE") else r}
    m = re.fullmatch(r"(?:apri|aprimi|mostrami) (?:la cartella )?(?:dei |delle |dei miei |i miei |le mie |la )?"
                     r"(download|scaricati|documenti|desktop|scrivania|immagini|foto|musica|video|screenshot)", n)
    if m:
        out = pc.open_folder(m.group(1))
        if not out.startswith("ERRORE"):
            tools.auto_background()
        return {"reply": out}
    if re.fullmatch(r"annulla( lo spegnimento| il riavvio| spegnimento)?|non spegnere( il pc)?|ferma lo spegnimento", n):
        return {"reply": pc.power("cancel")}
    # ---- spegni / riavvia / sospendi il PC (con conferma)
    m = re.fullmatch(r"(spegni|spengi|arresta|chiudi|riavvia|sospendi|metti in sospensione|iberna)( il| tutto il)? ?(pc|computer|sistema|tutto)?"
                     r"(?: tra " + NUM + r" (minuti|minuto|ore|ora))?", n)
    if m and (m.group(3) or m.group(1) in ("riavvia", "sospendi", "metti in sospensione", "iberna") or m.group(4)):
        if m.group(1) in ("chiudi",) and not m.group(3):
            return None
        verb = m.group(1)
        action = "restart" if verb == "riavvia" else "sleep" if verb in ("sospendi", "metti in sospensione", "iberna") else "shutdown"
        qty = _num(m.group(4)) or 0
        minutes = qty * 60 if (m.group(5) or "").startswith("or") else qty
        return _ask_power(action, minutes, t)
    if re.fullmatch(r"spegni tutto|spegniamo tutto|buonanotte spegni tutto", n):
        return _ask_power("shutdown", 0, t)

    # ---- modalità focus / pomodoro
    m = re.fullmatch(r"(?:avvia |inizia |attiva |fai partire |parti con )?(?:la |una |un )?(?:modalita focus|sessione (?:di )?focus|focus|pomodoro|"
                     r"sessione di studio|sessione di lavoro)(?: di " + NUM + r" minuti)?(?: con (?:la )?musica)?", n)
    if m:
        import daily
        return {"reply": daily.focus_start(minutes=_num(m.group(1)) or 25, music="musica" in n)}
    if re.fullmatch(r"(ferma|stop|termina|interrompi|basta)( la| il)? (focus|pomodoro|sessione focus|modalita focus)", n):
        import daily
        return {"reply": daily.focus_stop()}
    if re.fullmatch(r"quanto manca( alla pausa| al focus| alla fine del blocco)?|a che punto e il (focus|pomodoro)", n):
        import daily
        return {"reply": daily.focus_status_text().capitalize() + "."}
    # ---- appunti
    if re.fullmatch(r"(leggi|leggimi) (gli )?appunti|cosa (c'e|ce|ho) (negli appunti|copiato)|leggi (quello che ho copiato|il testo copiato)", n):
        import daily
        txt = daily.clipboard_get()
        return {"reply": ("Negli appunti c'è: " + txt[:600]) if txt else "Gli appunti sono vuoti, oppure contengono un'immagine."}
    # ---- dettatura: «scrivi / digita …» (su Google cerca subito, altrove scrive nel campo attivo)
    if source == "ui":
        r = _type_cmd(n, text, t)
        if r:
            return r

    # ---- timer
    m = re.fullmatch(r"(?:metti |imposta |fai partire )?(?:un )?timer (?:di |da )?" + NUM + r" (minuti|minuto|secondi|ore|ora)", n)
    if m:
        qty = _num(m.group(1)) or 1
        unit = m.group(2)
        minutes = qty / 60 if unit.startswith("second") else qty * 60 if unit.startswith("or") else qty
        tools.set_reminder(text=f"il timer di {qty} {unit} è scaduto", in_minutes=minutes)
        return {"reply": f"Timer di {qty} {unit} avviato, {t}."}
    # ---- finestre delle app: ingrandisci / riduci / porta davanti (istantaneo, senza guardare lo schermo)
    m = re.fullmatch(r"(ingrandisci|massimizza|allarga|metti a schermo intero|schermo intero( a| per)?|riduci a icona|minimizza|riduci|"
                     r"(?:porta|metti|portami|mettimi) (davanti|in primo piano|avanti|sopra)|mostrami|ripristina|chiudi la finestra (di|del|della)) (?:l'app |la finestra (?:di |del |della )?)?(.+)", n)
    if m and m.group(5) not in ("tutto", "tutte"):
        verb, app = m.group(1), m.group(5)
        action = ("maximize" if verb.startswith(("ingrand", "massim", "allarg", "metti a", "schermo")) else
                  "minimize" if verb.startswith(("riduci", "minim")) else "restore" if verb == "ripristina" else
                  "close" if verb.startswith("chiudi") else "focus")
        out = _run("window_control", app=app, action=action)
        return {"reply": out.replace("ERRORE: ", "")}
    # ---- «mettilo in primo piano», «portala davanti»: l'ultima app aperta
    if re.fullmatch(r"(?:metti|porta)(?:l[oaie]|mel[oa]|cel[oa])? (?:davanti|in primo piano|avanti|sopra)|in primo piano|primo piano", n):
        last = tools.CTX.get("app")
        if not last:
            return {"reply": f"Quale app devo mettere in primo piano, {t}?"}
        out = _run("window_control", app=last[0], action="focus")
        return {"reply": out.replace("ERRORE: ", "")}
    # ---- il creatore
    if re.search(r"\b(chi (e|è) (il tuo|tuo) (creatore|papa|padre|inventore|programmatore)|chi ti ha (creato|fatto|programmato|costruito|inventato|sviluppato)|"
                 r"da chi sei stato (creato|fatto|programmato)|chi e il tuo sviluppatore)\b", n):
        return {"reply": _pick(f"Sono J.A.R.V.I.S. 2027, un progetto open source, {t}.",
                               "Sono nato come progetto open source: J.A.R.V.I.S. 2027.",
                               "J.A.R.V.I.S. 2027, progetto open source. Ogni circuito è a disposizione di chi lo usa.")}
    # ---- frasi pronte extra (app di Windows, siti, ricerche, calcoli, chiacchiere)
    r = _extras(n, text, t)
    if r:
        return r
    # ---- memoria visiva: «entra su Costa», «seleziona il canale generale», «apri la chat di Marco»
    r = _memory_click(n)
    if r:
        return r
    # ---- apri la chat esatta di un contatto
    m = re.fullmatch(r"(?:apri|aprimi|vai (?:su|sulla|nella)|entra (?:su|sulla|nella)) (?:la )?chat (?:con|di|del|della) (.+?)(?: su (whatsapp|discord|telegram|slack|teams|messenger))?", n)
    if m:
        out = _run("open_chat", app=m.group(2) or "whatsapp", contact=m.group(1))
        msg = out.replace("OK: ", "").replace("ERRORE: ", "")
        return {"reply": msg[:1].upper() + msg[1:] + ("" if msg.endswith(".") else ".")}
    # ---- contesto: "chiudila", "riaprilo"
    if re.fullmatch(r"chiudil[aoei]|chiudi(lo| la| quella| quello)|chiudi (l'app|la app|il programma)( aperta)?", n):
        app = tools.CTX.get("app")
        if not app:
            return None
        out = _run("close_app", name=app[0])
        return {"reply": f"Ho chiuso {app[0]}." if not out.startswith("ERRORE") else out.replace("ERRORE: ", "")}
    if re.fullmatch(r"riapril[aoei]|riapri(lo| la| quella| quello)|rimettila|riaprimi(lo|la)", n):
        app = tools.CTX.get("closed_app") or tools.CTX.get("app")
        if not app:
            return None
        out = _run("open_app", name=app[0])
        return {"reply": f"Riapro {app[0]}." if not out.startswith("ERRORE") else out.replace("ERRORE: ", "")}
    # ---- meteo
    m = re.fullmatch(r"(?:che tempo fa|com'e il tempo|come e il tempo|meteo|previsioni(?: del tempo)?|che tempo c'e)(?: oggi| adesso| ora)?(?: a (.+))?", n)
    if m:
        return {"reply": _weather_text(m.group(1))}
    # ---- cerca su un sito
    m = re.fullmatch(r"(?:cerca|cercami|trovami) (.+?) su (google|youtube|amazon|wikipedia|maps|ebay|spotify|twitch|github|immagini)", n)
    if m:
        site = m.group(2)
        if site == "youtube":
            return {"reply": _run("youtube", query=m.group(1)).split(" in ")[0] + "."}
        _run("browser_search", query=m.group(1), site=site)
        return {"reply": _ok(f"Cerco {m.group(1)} su {site.capitalize()}.")}
    # ---- musica / video su YouTube
    m = re.fullmatch(r"(?:metti|riproduci|fammi sentire|suona|fai partire)(?: la canzone| il video| la musica| un po di| della| del)? (.+?)(?: su youtube)?", n)
    if m and not re.match(r"(in |il volume|a |al |un timer|un promemoria|la sveglia|muto|pausa|play)", m.group(1)):
        out = _run("youtube", query=m.group(1), play=True)
        if not out.startswith("ERRORE"):
            return {"reply": f"Metto {m.group(1)}."}
    # ---- apri / chiudi app e siti
    m = re.fullmatch(r"(?:apri|aprimi|avvia|lancia|fai partire|apri l'app|apri il programma) (?:l'app |il programma |il sito (?:di )?)?(.+)", n)
    if m:
        name = m.group(1).strip()
        if re.match(r"(il |la |un |una |i |le |l')?(file|cartella|documento|foto|pdf|progetto|link|pagina|sito)\b", name):
            return None   # file, cartelle e pagine: ci pensa il cervello
        try:   # «apri Tea» con Tea tra i contatti: non è un'app → la apro se l'ho vista, altrimenti ci pensa il cervello
            if name in tools.contacts.load()["contacts"]:
                import watcher
                hit = watcher.click(name)
                return {"reply": _ok(f"Entro su {hit}.")} if hit else None
        except Exception:  # noqa: BLE001
            pass
        if name in SITES:
            _run("open_url", url=SITES[name])
            return {"reply": _ok(f"{name.capitalize()} aperto.")}
        out = _run("open_app", name=name)
        if not out.startswith("ERRORE"):
            return {"reply": _ok(f"{name.capitalize()} aperto.")}
        import watcher                      # non è un'app: forse è qualcosa che ho visto sullo schermo (una chat, un video…)
        hit = watcher.click(name)
        if hit:
            return {"reply": _ok(f"Entro su {hit}.")}
        return None   # non trovata: ci pensa il cervello (magari intendeva un sito o un file)
    m = re.fullmatch(r"(?:chiudi|chiudimi|termina|killa) (?:l'app |il programma )?(.+)", n)
    if m and m.group(1) not in ("tutto", "il pc", "pc", "computer", "il computer", "la scheda", "questa scheda", "scheda"):
        out = _run("close_app", name=m.group(1))
        if not out.startswith("ERRORE"):
            return {"reply": _ok(f"Ho chiuso {m.group(1).capitalize()}.")}
        return None
    return None
