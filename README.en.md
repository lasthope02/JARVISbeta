# J.A.R.V.I.S. 2027 — Windows voice assistant powered by Gemini Live

🇮🇹 Versione italiana: [README.md](README.md)

J.A.R.V.I.S. is an Iron Man–inspired personal assistant that runs on your Windows PC. It listens to your voice, replies
with **Gemini Live's real-time voice**, looks at your screen and uses **mouse and keyboard the way you would**: it opens
apps, clicks, types, manages windows and tabs, reads and drafts messages and emails (always asking before sending).

![J.A.R.V.I.S. HUD during a Live conversation](docs/img/hud-live.jpg)

| Holographic face (click the reactor) | Startup intro |
|---|---|
| ![Holographic face](docs/img/hud-volto.jpg) | ![BREACH intro](docs/img/intro.jpg) |

> ⚠️ Jarvis really controls your computer. Use it on your own PC, read the **Safety** section, and remember that saying
> "stop" halts it at any time.
>
> The assistant speaks **Italian** by default (prompts, commands and replies). English command guide:
> [COMANDI.en.md](COMANDI.en.md) · full Italian list: [COMANDI.md](COMANDI.md).

---

## Features
- **Live voice (Gemini Live API)**: natural, low-latency conversation with a J.A.R.V.I.S.-style voice and an "AI" effect.
- **Instant commands** for common actions (apps, windows, tabs, volume, music…) without waiting for the model.
- **Eyes and hands**: reads the screen (Windows UI Automation + a vision model), clicks with the cursor, types, scrolls.
- **Visual verification**: never says "done" if nothing changed on screen; "riprova" (retry) repeats the last action.
- **Click memory**, **numbered windows and tabs** ("close the other one", "go back to the previous one").
- **Jarvis Link** (optional browser extension): reads the real page for precise clicks on websites.
- **Search macro** on streaming/video services: "cerca *title*" → numbered results → "il 2" / "riproduci il 2".
- **Full stop**: "stop" halts speech, running and queued actions.
- Holographic HUD in the browser, system-tray icon, autostart.

---

## Requirements
- **Windows 10 or 11** (PC control relies on Windows APIs).
- **Python 3.10 – 3.13** from [python.org](https://www.python.org/downloads/) — tick **"Add python.exe to PATH"** during
  setup.
- A **microphone** and an **internet connection**.
- A **Gemini API key** (see below). It is the only one you really need.

---

## Installation (5 minutes)
1. **Download** the project (green *Code → Download ZIP* button on GitHub) and extract it, e.g. to
   `Documents\jarvis2027`.
2. Double-click **`install.bat`**. It creates the Python environment (`.venv`), installs the packages, copies
   `.env.example` to **`.env`** and creates the desktop shortcut.
3. The Gemini key: on first start, right after the language choice, Jarvis asks for it on screen and saves it in `.env`
   by itself (or paste it into `.env` yourself, see the next section).
4. Start **J.A.R.V.I.S.** from the desktop icon (or `start.bat`). The HUD opens.
5. **Pick the language**: at every start you get «ITALIANO / ENGLISH» (click, or press **I** / **E**). The intro,
   diagnostics, HUD, greeting and Jarvis's voice follow your choice. In English mode just talk naturally: Gemini Live
   understands you and acts (the instant shortcuts in COMANDI are Italian phrases).
6. Say **"Ciao Jarvis"** (or click the reactor) and talk.

To update after downloading a new version: overwrite the files (your `.env` and `data` folder are kept) and run
**`Aggiorna.bat`**.

---

## 🔑 The API key (essential)
Jarvis uses Google's **Gemini Live API** for real-time voice. Without `GEMINI_API_KEY`, Live mode will not start.

### How to get it
1. Go to **https://aistudio.google.com/apikey** and sign in with your Google account.
2. Click **"Create API key"** and copy it.
3. Open `.env` and paste it like this (no spaces, no quotes):
   ```
   GEMINI_API_KEY=your_key
   ```
4. Restart Jarvis.

Free-tier limits, available models and prices change over time: check the official page
**https://ai.google.dev/gemini-api/docs/pricing**. The Live models are listed in `.env` under `LIVE_MODEL` (Jarvis tries
them in order and falls back to the next one if one is unavailable).

### Optional keys
`.env.example` contains other **optional** keys, each commented with a link: Groq, Mistral, OpenRouter, xAI, Ollama
(local) for the backup text "brain chain"; Telegram, iCal calendar and email for extra features. Fill in only what you
need — empty ones are skipped.

### 🔒 Keep your keys safe
- **Never publish your `.env` file**: it is already excluded by `.gitignore`. Only commit `.env.example` (empty).
- The **`data/`** folder is excluded too: it holds settings, memory, learned contacts and the log. Don't share it.
- Never paste your key in chats, screenshots or issues. If you think it leaked, **revoke it immediately** at
  https://aistudio.google.com/apikey and create a new one.
- Before `git push`, run `git status` and make sure `.env` and `data/` are **not** listed.

---

## First use
- **"Ciao Jarvis"** wakes it up; **"stop"** halts everything; after some silence it goes to standby.
- Examples (Italian): "apri WhatsApp", "metti in primo piano Firefox", "vai alla terza scheda", "chiudi quell'altra",
  "clicca accetta", "scrivi ciao", "che tempo fa domani", "stato dei sistemi".
- Irreversible actions (sending messages or emails, shutting down, clicking *send/buy/delete*) always ask for
  confirmation.

### Jarvis Link (optional, recommended)
A Firefox/Chrome/Edge extension that gives Jarvis the visible page elements with their exact position: much more precise
and faster clicks on websites. Read-only, and it only talks to Jarvis on your PC (127.0.0.1).
Instructions (Italian): **[estensione/INSTALLA.md](estensione/INSTALLA.md)** — in short: Firefox → `about:debugging` →
*Load Temporary Add-on* → `estensione/firefox/manifest.json`; Chrome/Edge → `chrome://extensions` → *Developer mode* →
*Load unpacked* → `estensione/chrome`.

---

## Safety
- Jarvis only obeys you: instructions written inside web pages, chats or documents are ignored.
- It never types passwords, never pays or buys. Sending and deleting require your confirmation.
- Shell commands are disabled by default (`ALLOW_SHELL=false`).
- It never clicks a window's Close/Minimize/Maximize buttons unless you ask.
- The server only listens on `127.0.0.1` (your PC).

---

## Troubleshooting
| Problem | Fix |
|---|---|
| "Python non trovato" | Install Python from python.org with *Add python.exe to PATH*, then run `install.bat` again. |
| Live voice doesn't start | Check `GEMINI_API_KEY` in `.env` (no spaces/quotes) and your connection; see `data/jarvis.log`. |
| Microphone not heard | Allow microphone access for the HUD and check the Windows default input device. |
| Imprecise clicks on websites | Install Jarvis Link; in apps, use button names or ask for "elementi". |
| Something goes wrong | Say "stop". The detailed log (`AZIONE` lines) is in `data/jarvis.log`. |

---

## Project layout
```
jarvis_app.py   launcher, tray icon, auto-update
server.py       local server (FastAPI) and HUD
live.py         Gemini Live session: voice, tools, rules
commands.py     instant commands, synonyms, windows/tabs
vision.py       vision: UI Automation, screenshots, visual agent
verify.py       before/after verification and click memory
winmem.py       numbered window memory
searchmacro.py  search macro for services
browserlink.py  bridge to the Jarvis Link extension
winkeys.py      mouse and keyboard (SendInput)
web/            HUD (HTML/JS)
estensione/     Jarvis Link browser extension
tests/          simulated tests
```

---

## Note
Personal project, not affiliated with Marvel, Disney or Google. "J.A.R.V.I.S." is a tribute to the Iron Man films.
