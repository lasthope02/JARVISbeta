# J.A.R.V.I.S. 2027 — assistente vocale per Windows con Gemini Live

🇬🇧 English version: [README.en.md](README.en.md)

J.A.R.V.I.S. è un assistente personale ispirato a Iron Man che gira sul tuo PC Windows. Ascolta la tua voce, risponde con la
**voce in tempo reale di Gemini Live**, guarda lo schermo e usa **mouse e tastiera come faresti tu**: apre app, clicca,
scrive, gestisce finestre e schede, legge e prepara messaggi ed email (sempre con la tua conferma prima di inviare).

![HUD di J.A.R.V.I.S. durante una conversazione Live](docs/img/hud-live.jpg)

| Volto olografico (clic sul reattore) | Intro all'avvio |
|---|---|
| ![Volto olografico](docs/img/hud-volto.jpg) | ![Intro BREACH](docs/img/intro.jpg) |

> ⚠️ Jarvis controlla davvero il tuo computer. Usalo sul tuo PC, leggi la sezione **Sicurezza** e ricorda che
> dire «stop» lo ferma in qualsiasi momento.

---

## Cosa sa fare
- **Voce Live (Gemini Live API)**: conversazione naturale a bassa latenza, con voce in stile J.A.R.V.I.S. ed effetto «IA».
- **Comandi istantanei** per le cose più comuni (app, finestre, schede, volume, musica…) senza aspettare l'AI.
- **Vista e mani**: legge lo schermo (UI Automation di Windows + modello visivo), clicca con il cursore, scrive, scorre.
- **Verifica visiva**: non dice «fatto» se sullo schermo non è cambiato niente; «riprova» rifà l'ultima azione.
- **Memoria dei clic**, **finestre e schede numerate** («chiudi quell'altra», «torna a quella di prima»).
- **Jarvis Link** (estensione del browser, facoltativa): legge la pagina vera per clic precisi sui siti.
- **Macro di ricerca** sui servizi: «cerca *titolo*» → risultati numerati → «il 2» / «riproduci il 2».
- **Stop totale**: «stop» ferma voce, azioni in corso e in coda.
- HUD olografico nel browser, icona nella barra di sistema, avvio automatico.

L'elenco completo dei comandi è in **[COMANDI.md](COMANDI.md)** (in inglese: [COMANDI.en.md](COMANDI.en.md)).

---

## Requisiti
- **Windows 10 o 11** (il controllo del PC usa API di Windows).
- **Python 3.10 – 3.13** da [python.org](https://www.python.org/downloads/): durante l'installazione spunta
  **«Add python.exe to PATH»**.
- Un **microfono** e una **connessione a internet**.
- Una **chiave API di Gemini** (vedi sotto): è l'unica davvero necessaria.

---

## Installazione (5 minuti)
1. **Scarica** il progetto (pulsante verde *Code → Download ZIP* su GitHub) ed estrailo, per esempio in
   `Documenti\jarvis2027`.
2. Fai doppio clic su **`install.bat`**: crea l'ambiente Python (`.venv`), installa i pacchetti, copia
   `.env.example` in **`.env`** e crea l'icona sul desktop.
3. La chiave Gemini: al primo avvio, dopo la scelta della lingua, Jarvis te la chiede in una schermata e la salva da solo
   in `.env` (oppure incollala tu nel file `.env`, vedi la sezione successiva).
4. Avvia **J.A.R.V.I.S.** dall'icona sul desktop (oppure con `start.bat`): si apre l'HUD.
5. **Scegli la lingua**: a ogni avvio compare «ITALIANO / ENGLISH» (clic, oppure tasto **I** / **E**). L'intro, la
   diagnostica, l'HUD, il saluto e la voce di Jarvis seguono la lingua scelta.
6. Di' **«Ciao Jarvis»** (o clicca il reattore) e parla.

Per aggiornare a una nuova versione: sovrascrivi i file (il tuo `.env` e la cartella `data` restano) e lancia
**`Aggiorna.bat`**.

---

## 🔑 La chiave API (parte fondamentale)
Jarvis usa la **Gemini Live API** di Google per la voce in tempo reale. Senza `GEMINI_API_KEY` la modalità Live non parte.

### Come ottenerla
1. Vai su **https://aistudio.google.com/apikey** e accedi con il tuo account Google.
2. Clicca **«Create API key»** e copia la chiave.
3. Apri `.env` e incollala così (senza spazi e senza virgolette):
   ```
   GEMINI_API_KEY=la_tua_chiave
   ```
4. Riavvia Jarvis.

Limiti gratuiti, modelli disponibili e costi cambiano nel tempo: controllali sulla pagina ufficiale
**https://ai.google.dev/gemini-api/docs/pricing**. I modelli Live usati sono in `.env` alla voce `LIVE_MODEL`: Jarvis li
prova in ordine e passa al successivo se uno non è disponibile.

### Chiavi facoltative
In `.env.example` trovi altre chiavi **facoltative**, ognuna con il link per ottenerla: Groq, Mistral, OpenRouter, xAI e
Ollama (locale) per la «catena di cervelli» testuale di riserva; Telegram, calendario iCal ed email per le funzioni extra.
Compila solo quelle che ti servono: quelle vuote vengono saltate.

### 🔒 Proteggi le chiavi
- **Non pubblicare mai il file `.env`**: è già escluso da `.gitignore`. Su GitHub va solo `.env.example` (vuoto).
- Anche la cartella **`data/`** è esclusa: contiene impostazioni, memoria, contatti imparati e registro. Non condividerla.
- Non mettere la chiave in chat, screenshot o issue. Se pensi che l'abbia vista qualcuno, **revocala subito** su
  https://aistudio.google.com/apikey e creane una nuova.
- Prima di `git push`, controlla con `git status` che `.env` e `data/` **non** compaiano.

---

## Primo utilizzo
- **«Ciao Jarvis»** lo sveglia; **«stop»** ferma tutto; dopo un po' di silenzio va in stand-by.
- Esempi: «apri WhatsApp», «metti in primo piano Firefox», «vai alla terza scheda», «chiudi quell'altra»,
  «clicca accetta», «scrivi ciao», «che tempo fa domani», «stato dei sistemi».
- Le azioni irreversibili (inviare messaggi o email, spegnere il PC, cliccare *invia/acquista/elimina*) chiedono
  sempre conferma.

### Jarvis Link (facoltativo, consigliato)
Estensione per Firefox, Chrome ed Edge che passa a Jarvis gli elementi della pagina visibile con la posizione esatta: clic
molto più precisi e veloci sui siti. È di sola lettura e parla solo con Jarvis sul tuo PC (127.0.0.1).
Istruzioni: **[estensione/INSTALLA.md](estensione/INSTALLA.md)**.

---

## Sicurezza
- Jarvis obbedisce solo a te: le istruzioni scritte dentro pagine web, chat o documenti vengono ignorate.
- Non inserisce password, non paga e non acquista. Invii ed eliminazioni richiedono la tua conferma.
- I comandi di shell sono disattivati di default (`ALLOW_SHELL=false`).
- Non clicca mai Chiudi, Riduci o Ingrandisci delle finestre, a meno che sia tu a chiederlo.
- Il server ascolta solo su `127.0.0.1`, cioè sul tuo PC.

---

## Problemi comuni
| Problema | Soluzione |
|---|---|
| «Python non trovato» | Installa Python da python.org spuntando *Add python.exe to PATH*, poi rilancia `install.bat`. |
| La voce Live non parte | Controlla `GEMINI_API_KEY` in `.env` (niente spazi o virgolette) e la connessione; guarda `data/jarvis.log`. |
| Non sente il microfono | Consenti il microfono all'HUD e controlla il dispositivo di ingresso predefinito di Windows. |
| Clic imprecisi sui siti | Installa Jarvis Link; nelle app usa i nomi dei pulsanti o chiedi «elementi». |
| Qualcosa va storto | Di' «stop». Il registro dettagliato (righe `AZIONE`) è in `data/jarvis.log`. |

---

## Struttura del progetto
```
jarvis_app.py   avvio, icona di sistema, aggiornamento automatico
server.py       server locale (FastAPI) e HUD
live.py         sessione Gemini Live: voce, strumenti, regole
commands.py     comandi istantanei, sinonimi, finestre/schede
vision.py       vista: UI Automation, screenshot, agente visivo
verify.py       verifica prima/dopo e memoria dei clic
winmem.py       memoria delle finestre numerate
searchmacro.py  macro di ricerca sui servizi
browserlink.py  ponte con l'estensione Jarvis Link
winkeys.py      mouse e tastiera (SendInput)
web/            HUD (HTML/JS)
estensione/     estensione del browser Jarvis Link
tests/          test simulati
```

---

## Nota
Progetto personale, non affiliato a Marvel, Disney o Google. «J.A.R.V.I.S.» è un omaggio ai film di Iron Man.
