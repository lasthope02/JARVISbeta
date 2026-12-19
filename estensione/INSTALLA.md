# Jarvis Link — installazione dell'estensione

Jarvis Link fa leggere a Jarvis la pagina vera del browser: pulsanti, link, campi e anche le icone senza nome (es. la lente
di ricerca), con la posizione esatta. Così il cursore clicca nel punto giusto, in un attimo, senza indovinare da uno
screenshot. È **di sola lettura**, parla **solo con Jarvis sul tuo PC** (127.0.0.1) e non legge mai le password.

Quando è collegata, nel registro di Jarvis compare `Jarvis Link collegato (moz-extension)` e
«Jarvis, stato dei sistemi» dice «Jarvis Link collegato a Firefox».

## Firefox — prova veloce (resta finché chiudi Firefox)
1. Apri `about:debugging#/runtime/this-firefox`
2. «Carica componente aggiuntivo temporaneo…»
3. Scegli il file `estensione\firefox\manifest.json` dentro la cartella jarvis.

## Firefox — per sempre (una volta sola, gratis)
Firefox installa per sempre solo estensioni firmate da Mozilla. La firma per uso personale è automatica:
1. Vai su https://addons.mozilla.org/developers/ e accedi con un account Mozilla (gratis).
2. «Invia un nuovo componente aggiuntivo» → scegli **«Per conto mio» (On your own / self-distribution)**:
   così non viene pubblicata, la firma serve solo a te.
3. Carica il file `estensione\jarvis-link-firefox.zip`.
4. Dopo la verifica automatica (di solito pochi minuti) scarica il file `.xpi` firmato e trascinalo in Firefox → «Aggiungi».

## Chrome / Edge
1. Apri `chrome://extensions` (Edge: `edge://extensions`) e attiva **Modalità sviluppatore**.
2. «Carica estensione non pacchettizzata» → scegli la cartella `estensione\chrome`.

## Se non si collega
- Jarvis deve essere acceso (il server è su http://127.0.0.1:8765).
- L'estensione riprova da sola ogni pochi secondi: dopo aver avviato Jarvis aspetta 10 secondi.
- Le pagine interne del browser (about:, chrome://, negozio estensioni) non si possono leggere: lì Jarvis usa la vista
  come prima.
