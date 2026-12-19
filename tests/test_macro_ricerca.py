"""Scenari della macro di ricerca con finestre, appunti e pagina SIMULATI (nessuna pagina reale). Avvio: python tests/test_macro_ricerca.py"""
import os, sys, tempfile, pathlib, types, time, logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
os.environ.update(GROQ_API_KEY="x", LLM_CHAIN="groq")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import settings; settings.PATH = pathlib.Path(tempfile.mktemp())
ev=[]; S={"field":False,"val":"","url":"https://servizio.example/browse","title":"Servizio — Mozilla Firefox","fg":7,"cursor":(0,0),"open_after":0.05,"clicks":0}
class U:
    GetForegroundWindow=staticmethod(lambda: S["fg"])
    IsWindow=staticmethod(lambda w: w==7 or not S.get("closed9"))
    IsWindowVisible=staticmethod(lambda w: w==7 or not S.get("closed9"))
wk=types.ModuleType("winkeys"); wk.user32=U
wk.user_window=lambda: S["fg"]; wk.is_browser=lambda h: True; wk.window_title=lambda h: S["title"]; wk.window_exe=lambda h:"firefox.exe"
wk.force_foreground=lambda h,tries=4: S.update({"fg":h}) or True if h==9 else True; wk.cursor_pos=lambda: S["cursor"]; wk.foreground_title=lambda: S["title"]
POP={"left":0}
def click(x,y,button="left",double=False):
    S["clicks"]+=1; S["cursor"]=(x,y); ev.append(("CLIC",x,y)); S["t_click"]=time.time()
    if POP["left"]>0 and (x,y)==(2360,145):          # il sito apre una scheda nuova a questo clic
        POP["left"]-=1; TABS["n"]+=1; S["title"]="Pagina aperta da sola — Mozilla Firefox"; S["t_click"]=time.time()+99
def glide(x,y,ms=170): S["cursor"]=(x,y); ev.append(("glide",x,y))
def hotkey(c):
    ev.append(("tasti",c))
    if c=="ctrl+w" and S["fg"]==9: S["closed9"]=True; S["fg"]=7
    elif c=="ctrl+w" and TABS["n"]>2: TABS["n"]-=1; S["title"]="Servizio — Mozilla Firefox"; S["t_click"]=time.time()
def press(k): ev.append(("tasto",k)); 
def type_text(t,delay=0): ev.append(("digita",t))
wk.click=click; wk.glide=glide; wk.hotkey=hotkey; wk.press=press; wk.type_text=type_text
sys.modules["winkeys"]=wk
import searchmacro as M, verify, webnav, vision, commands
commands.IS_WIN=True; M.IS_WIN=True
verify.CACHE_PATH=pathlib.Path(tempfile.mktemp())
CLIP={"v":"testo dell'utente"}
M._clip_formats=lambda: [13]; M.clip_get=lambda: CLIP["v"]
def cs(t): CLIP["v"]=t; ev.append(("appunti",t)); return True
M.clip_set=cs
def fe(h):
    if S.get("t_click") and time.time()-S["t_click"]>=S["open_after"]: return (S["field"], S["val"])
    return (False,"")
M._focused_edit=fe
TABS={"n":2}
M._tab_count=lambda h: TABS["n"]
M._browser_windows=lambda h: {7}
webnav.url_of=lambda h: S["url"]
M._site_url=lambda h: S["url"]
M._site=lambda h: "servizio.example"
verify.recall=lambda h,t: (2360,145) if t==M.LENS_KEY else None
verify.sig=lambda region=None: {"img":None,"title":"x","hwnd":7,"region":(0,0,2560,1440)}
SIGCH={"v":False}
verify.diff=lambda a,b,point=None: (SIGCH["v"],"mock")
verify.wait_change=lambda b,p=None,timeout=0.9: (True,"mock")
TILES=[{"name":"Dune","type":"HyperlinkControl","rect":(100,400,400,600)},{"name":"Dune: Parte Due","type":"HyperlinkControl","rect":(420,400,720,600)}]
vision._monitor_of_foreground=lambda: (0,0,2560,1440)
vision.ui_elements=lambda region,budget=1,limit=1,hwnd=None: (TILES if region[1]==0 else [{"name":"Riproduci","type":"ButtonControl","rect":(500,520,600,560)}])
CALLS={"model":0}
vision.ask_models=lambda *a,**k: CALLS.__setitem__("model",CALLS["model"]+1)
def scen(name, phrase, setup=None):
    ev.clear(); S.update({"clicks":0,"t_click":0}); setup and setup()
    t=time.time(); r=commands.handle(phrase,"ui","normal"); dt=time.time()-t
    print(f"\n### {name}  ({dt*1000:.0f} ms)\n  frase: {phrase!r}\n  risposta: {r}\n  eventi: {ev}\n  clic mouse: {S['clicks']}  modelli: {CALLS['model']}  appunti dopo: {CLIP['v']!r}")
def ok_field():
    S.update({"field":True,"val":"","open_after":0.05}); S["url_after"]=True
# 1 ricerca senza pubblicità: l'URL cambia dopo l'invio
orig_press=wk.press
def press2(k):
    ev.append(("tasto",k))
    if k=="enter":
        q=[e[1] for e in ev if e[0]=="digita"] or [e[1] for e in ev if e[0]=="appunti"][:1]
        S["url"]="https://servizio.example/search?q="+(q[-1] if q else "").replace(" ","+")
wk.press=press2
scen("1 ricerca", "cerca Dune", ok_field)
scen("5 titolo mancante", "clicca la lente")
scen("5b risposta titolo", "Dune Parte Due")
S["url"]="https://servizio.example/browse"
scen("4 campo senza fuoco (nessuna scorciatoia nota) → niente mouse", "cerca Matrix", lambda: S.update({"field":False}))
scen("10 sì → cambia metodo", "sì", lambda: S.update({"field":True,"val":"vecchio"}))
S["url"]="https://servizio.example/browse"
def stopper():
    S.update({"field":True,"val":""})
    import threading; threading.Timer(0.01, M.cancel).start(); S["open_after"]=0.3
scen("9 stop durante l'attesa", "cerca Dune", stopper)
S["url"]="https://servizio.example/search?q=Dune"; S["open_after"]=0.05
M.number_results(7)
scen("7 scelta «il 2»", "il 2")
M.number_results(7)
scen("7b «riproduci il 1» (passaggio)", "riproduci il 1")
M.number_results(7); SIGCH["v"]=True
scen("8 schermata cambiata", "il 2")
SIGCH["v"]=False
def sw():
    S.update({"field":False})
    import threading; threading.Timer(0.02, lambda: S.update({"fg":9})).start()
scen("11 finestra nuova del browser dopo il clic → Ctrl+W e torna", "cerca Alien", sw)

S["url"]="https://servizio.example/browse"; S["fg"]=7
scen("2 una scheda nuova al clic", "cerca Dune", lambda: (S.update({"field":True,"val":"","open_after":0.05}), POP.update({"left":1})))
S["url"]="https://servizio.example/browse"
scen("3 scheda nuova a ogni clic (limite 5)", "cerca Dune", lambda: (S.update({"field":True,"val":"","open_after":0.05}), POP.update({"left":99})))
POP["left"]=0
