# J.A.R.V.I.S. 2027 — command list (English)

🇮🇹 Full Italian list: [COMANDI.md](COMANDI.md)

Jarvis listens and answers in **Italian**: the left column shows what to **say** (Italian), the right column what happens.
⚡ = instant command (runs in about half a second, without waiting for the AI). Gemini Live understands free speech too,
so you don't need the exact words.

## Wake up, sleep, stop
| Say | What happens |
|---|---|
| «Ciao Jarvis» · «Buongiorno Jarvis» ⚡ · 😗 whistle · reactor button | Wakes up from standby |
| «Stand-by» · «A cuccia» ⚡ · 👏👏 double clap | Goes to standby (stays on) |
| «Chiuditi Jarvis» · «Spegniti» ⚡ | Says goodbye and closes completely |
| **«Stop»** · «Fermati» · «Annulla tutto» ⚡ | **Full stop**: silence, cancels running and queued actions |
| «Riprova» · «Riprovaci» · «Ancora» ⚡ | Repeats the last action exactly the same way |

After about 3 minutes of silence it goes to standby by itself.

## Apps, websites, folders
| Say | What happens |
|---|---|
| «Apri WhatsApp / Discord / Spotify / Steam» ⚡ | Opens the app and brings it to the front |
| «Chiudi Spotify» ⚡ | Closes the app |
| «Apri YouTube / Gmail / Netflix» ⚡ | Opens the website (70+ ready-made sites) |
| «Vai su amazon.it» ⚡ | Opens any address |
| «Cerca scarpe Nike su Amazon» | Searches inside a site |
| «Apri la cartella download» ⚡ | Opens the folder |
| «Apri le impostazioni del Wi-Fi» ⚡ | Opens Windows Settings pages |

## Windows and tabs
| Say | What happens |
|---|---|
| «Metti in primo piano Firefox» ⚡ | Brings the window to the front |
| «Ingrandisci / Riduci a icona WhatsApp» ⚡ | Maximize / minimize |
| «Chiudi questa scheda» · «Chiudi la prima scheda» ⚡ | Closes the current / first tab (with the cursor) |
| «Vai alla terza scheda» · «Scheda successiva / precedente» ⚡ | Switches tab |
| «Chiudi quell'altra» · «Chiudi l'altra» ⚡ | Closes the *other* window of the same app; if there are more, asks «la 1 o la 2?» |
| «Torna a quella di prima» ⚡ | Back to the previous window |
| «Vai alla finestra 2 di Firefox» ⚡ | Numbered windows (in opening order) |
| «Quali finestre ci sono» ⚡ | Lists open windows with their numbers |

## Clicking, typing, screen
| Say | What happens |
|---|---|
| «Clicca accetta» · «Tocca accedi» · «Premi il tasto blu» ⚡ | Moves the cursor and clicks (named buttons first, then click memory, then the vision agent) |
| «Clicca il primo link» · «Clicca sul secondo risultato» ⚡ | Opens that search result |
| «Scrivi ciao» · «Digita Inception» ⚡ | Clicks into the text field and types; on Google it searches |
| «Scorri giù» · «Torna su» ⚡ | Scrolls |
| «Torna indietro» · «Ricarica» ⚡ | Browser back / reload (cursor on the browser buttons) |
| «Cosa vedi?» · «Leggimi questo errore» | Looks at the screen and answers |
| «Premi Ctrl+Shift+S» · «Tab tre volte» | Any key or shortcut |
| «Riproduci» · «Play» ⚡ | Clicks the visible Play button on the page, otherwise the media key |

Jarvis **never says "done" if nothing changed on screen**, never clicks a window's Close/Minimize/Maximize buttons unless
you ask, and asks for confirmation before clicking *send / buy / delete* («sì, clicca invia»).

## Search on a service (search macro)
| Say | What happens |
|---|---|
| «Cerca Dune» · «Voglio vedere Dune» · «Nella lente scrivi Dune» | One click on the search icon (remembered), types the title with the keyboard, Enter, then numbered results |
| «Clicca la lente» (no title) | Asks «Cosa cerco?» *before* clicking |
| «Il 2» · «Numero 2» · «Riproduci il 2» · «Apri Dune» | Opens / plays that result |

## Volume and music
| Say | What happens |
|---|---|
| «Alza / Abbassa il volume» · «Volume a 30» · «Muto» ⚡ | PC volume |
| «Metti Pianeti di Ultimo» | Finds and plays the song on YouTube |
| «Pausa» · «Riprendi» · «Prossima» · «Precedente» ⚡ | Media controls |
| «Metti un film» ⚡ | Opens Google so you can type what to watch |

## Messages and email (always with confirmation)
| Say | What happens |
|---|---|
| «Manda un messaggio a Marco su WhatsApp: arrivo» | Reads it back, asks «Invio?», then sends |
| «Leggimi le email non lette» · «Rispondi a Marco che va bene» | Gmail (if configured in `.env`) |

## Day, time, PC
| Say | What happens |
|---|---|
| «Che ore sono?» · «Timer di 10 minuti» ⚡ | Time and timers |
| «Ricordami tra 20 minuti di uscire» | Spoken reminder |
| «Che tempo fa domani?» | Weather |
| «Dammi il report» | Daily briefing |
| «Fai uno screenshot» · «Blocca il PC» ⚡ | PC actions |
| «Spegni il PC» ⚡ | Asks for confirmation first |
| «Stato dei sistemi» ⚡ | Brain, voice, Jarvis Link, CPU/RAM, uptime |

## Jarvis Link (browser extension)
With the extension connected, Jarvis reads the real page in the browser: exact positions, real names and even unnamed icons
(«cerca (icona lente…)», «riproduci (icona play)»). Install: [estensione/INSTALLA.md](estensione/INSTALLA.md).
