// Jarvis Link — background: tiene aperto un canale SOLO con Jarvis sul PC (ws://127.0.0.1:8765/ext)
// e inoltra le sue domande alla scheda attiva. Non invia nulla ad altri server, non modifica le pagine.
const B = typeof browser !== "undefined" ? browser : chrome;
const URL_JARVIS = "ws://127.0.0.1:8765/ext";
let ws = null, retry = 1000;

function connect() {
  try { ws = new WebSocket(URL_JARVIS); } catch (e) { schedule(); return; }
  ws.onopen = () => { retry = 1000; ws.send(JSON.stringify({ type: "hello", agent: navigator.userAgent, version: "1.0.0" })); };
  ws.onclose = () => { ws = null; schedule(); };
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
  ws.onmessage = async (ev) => {
    let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (!msg || !msg.id || !msg.cmd) return;
    let out;
    try { out = await handle(msg.cmd, msg.args || {}); }
    catch (e) { out = { error: String(e && e.message || e) }; }
    try { ws && ws.readyState === 1 && ws.send(JSON.stringify({ type: "reply", id: msg.id, data: out })); } catch (e) {}
  };
}
function schedule() { setTimeout(connect, retry); retry = Math.min(retry * 2, 8000); }

async function activeTab() {
  const tabs = await B.tabs.query({ active: true, lastFocusedWindow: true });
  return tabs && tabs[0];
}
function sendToTab(tabId, payload) {
  return new Promise((resolve) => {
    try {
      const p = B.tabs.sendMessage(tabId, payload, (r) => resolve(r || { error: (B.runtime.lastError || {}).message || "nessuna risposta" }));
      if (p && p.then) p.then((r) => resolve(r || { error: "nessuna risposta" }), (e) => resolve({ error: String(e) }));
    } catch (e) { resolve({ error: String(e) }); }
  });
}
async function handle(cmd, args) {
  if (cmd === "ping") return { ok: true };
  const tab = await activeTab();
  if (!tab) return { error: "nessuna scheda attiva" };
  const r = await sendToTab(tab.id, { jarvis: true, cmd, args });
  if (r && typeof r === "object") { r.tab = { id: tab.id, index: tab.index, title: tab.title, url: tab.url }; }
  return r;
}
connect();
// Chrome: il service worker si addormenta; un ping periodico lo tiene sveglio finché il canale è aperto
setInterval(() => { try { ws && ws.readyState === 1 && ws.send('{"type":"keepalive"}'); } catch (e) {} }, 20000);
