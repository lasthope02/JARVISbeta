// Jarvis Link — content script: SOLO LETTURA. Elenca gli elementi interattivi visibili nella pagina con nome e posizione.
// Non clicca, non scrive, non legge mai i campi password (ne riporta solo l'esistenza).
(() => {
  const B = typeof browser !== "undefined" ? browser : chrome;
  if (window.__jarvisLink) return; window.__jarvisLink = true;

  const SEL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=menuitem],' +
              '[role=tab],[role=option],[role=checkbox],[role=switch],[role=searchbox],[role=textbox],[role=combobox],' +
              '[contenteditable=""],[contenteditable=true],[onclick],[tabindex]:not([tabindex="-1"]),video,[aria-haspopup]';
  const HINTS = [["search|cerca|ricerca|lens|magnif|lente", "cerca"], ["play|riproduci|watch|guarda", "riproduci"],
                 ["pause|pausa", "pausa"], ["close|chiudi|dismiss", "chiudi"], ["menu|hamburger", "menu"],
                 ["fullscreen|full-screen|schermo", "schermo intero"], ["next|avanti|successiv", "avanti"],
                 ["prev|back|indietro|precedent", "indietro"], ["profile|account|avatar|user", "profilo"],
                 ["volume|mute|muto", "volume"], ["settings|impostazioni|gear", "impostazioni"], ["share|condividi", "condividi"],
                 ["like|mipiace", "mi piace"], ["notif|bell|campanella", "notifiche"], ["cart|carrello", "carrello"]];

  function txt(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function nameOf(el) {
    const al = el.getAttribute("aria-label"); if (txt(al)) return txt(al);
    const lb = el.getAttribute("aria-labelledby");
    if (lb) { const t = lb.split(/\s+/).map(id => (document.getElementById(id) || {}).textContent || "").join(" "); if (txt(t)) return txt(t); }
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      if (el.type === "password") return "(campo password)";
      const lab = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      return txt(el.getAttribute("placeholder")) || txt(lab && lab.textContent) || txt(el.getAttribute("title")) ||
             (["button", "submit", "reset"].includes(el.type) ? txt(el.value) : "") || "";
    }
    if (el.tagName === "IMG") return txt(el.alt) || txt(el.title);
    const t = txt(el.innerText || el.textContent); if (t && t.length <= 90) return t;
    if (t) return t.slice(0, 80);
    const img = el.querySelector("img[alt]"); if (img && txt(img.alt)) return txt(img.alt);
    const st = el.querySelector("svg title"); if (st && txt(st.textContent)) return txt(st.textContent);
    return txt(el.getAttribute("title"));
  }
  function hintOf(el) {
    const bag = [el.id, typeof el.className === "string" ? el.className : (el.className && el.className.baseVal) || "",
                 el.getAttribute("name"), el.getAttribute("data-testid"), el.getAttribute("data-uia"), el.getAttribute("href") || "",
                 el.getAttribute("aria-label") || "", (el.querySelector("use") || {}).getAttribute ? (el.querySelector("use").getAttribute("href") || el.querySelector("use").getAttribute("xlink:href") || "") : ""
                ].join(" ").toLowerCase();
    for (const [re, word] of HINTS) if (new RegExp(re).test(bag)) return word;
    return "";
  }
  function role(el) {
    const r = el.getAttribute("role"); if (r) return r;
    const t = el.tagName;
    if (t === "A") return "link"; if (t === "BUTTON" || t === "SUMMARY") return "button";
    if (t === "INPUT") return ["button", "submit", "reset", "image"].includes(el.type) ? "button" :
                              (["checkbox", "radio"].includes(el.type) ? el.type : "textbox");
    if (t === "TEXTAREA") return "textbox"; if (t === "SELECT") return "combobox"; if (t === "VIDEO") return "video";
    if (el.isContentEditable) return "textbox";
    return "button";
  }
  function visible(el, r) {
    if (r.width < 4 || r.height < 4) return false;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || parseFloat(cs.opacity) < 0.05) return false;
    // davvero in cima? (non coperto da popup/overlay): controllo il centro della parte visibile
    const cx = Math.min(Math.max((r.left + r.right) / 2, 1), innerWidth - 1);
    const cy = Math.min(Math.max((r.top + r.bottom) / 2, 1), innerHeight - 1);
    const top = document.elementFromPoint(cx, cy);
    return !!top && (top === el || el.contains(top) || top.contains(el));
  }
  function viewport() {
    const dpr = window.devicePixelRatio || 1;
    const sx = typeof window.mozInnerScreenX === "number" ? window.mozInnerScreenX : null;
    const sy = typeof window.mozInnerScreenY === "number" ? window.mozInnerScreenY : null;
    return { dpr, innerWidth, innerHeight, outerWidth, outerHeight, screenX: window.screenX, screenY: window.screenY,
             mozX: sx, mozY: sy };
  }
  function elements(args) {
    const max = Math.min(args.max || 300, 600);
    const out = []; const seen = new Set();
    for (const el of document.querySelectorAll(SEL)) {
      if (out.length >= max) break;
      if (el.closest("[aria-hidden=true]") || el.disabled) continue;
      const r = el.getBoundingClientRect();
      if (!visible(el, r)) continue;
      const k = Math.round(r.left / 4) + ":" + Math.round(r.top / 4) + ":" + Math.round(r.width / 4);
      if (seen.has(k)) continue; seen.add(k);
      const nm = nameOf(el), hint = hintOf(el);
      out.push({ role: role(el), name: nm.slice(0, 90), hint, tag: el.tagName.toLowerCase(),
                 x: Math.max(0, r.left), y: Math.max(0, r.top), w: Math.min(r.right, innerWidth) - Math.max(0, r.left),
                 h: Math.min(r.bottom, innerHeight) - Math.max(0, r.top) });
    }
    return out;
  }
  function focusInfo() {
    let a = document.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    if (!a || a === document.body) return { editable: false };
    const editable = (a.tagName === "INPUT" && !["button", "submit", "checkbox", "radio", "hidden", "password", "file", "image", "reset"].includes(a.type)) ||
                     a.tagName === "TEXTAREA" || a.isContentEditable;
    const isPwd = a.tagName === "INPUT" && a.type === "password";
    const r = a.getBoundingClientRect();
    return { editable: editable && !isPwd, password: isPwd, name: nameOf(a).slice(0, 60), hint: hintOf(a),
             value: editable && !isPwd ? String(a.value != null ? a.value : a.textContent || "").slice(0, 200) : "",
             x: r.left, y: r.top, w: r.width, h: r.height };
  }
  B.runtime.onMessage.addListener((msg, _sender, reply) => {
    if (!msg || !msg.jarvis) return;
    let data;
    try {
      if (msg.cmd === "elements") data = { elements: elements(msg.args || {}), viewport: viewport(), title: document.title, url: location.href };
      else if (msg.cmd === "focus") data = { focus: focusInfo(), viewport: viewport(), title: document.title, url: location.href };
      else data = { error: "comando sconosciuto" };
    } catch (e) { data = { error: String(e && e.message || e) }; }
    reply(data);
    return true;
  });
})();
