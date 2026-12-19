/* J.A.R.V.I.S. — strato effetti della HUD («HUD FX»): un solo canvas sopra l'interfaccia, mai sopra i menu.
   - Anelli tattici attorno al reattore: segmenti rotanti, corona di tacche, radar che spazza, satelliti a pixel.
   - Onde d'urto dal reattore quando Jarvis parla; ping quando ascolta; tutto accelera quando elabora.
   - Pioggia di dati esadecimali nella colonna centrale, angoli tattici con contatori, raggio di scansione periodico.
   - Lampi leggeri del colore della HUD a ogni cambio di stato, senza scossoni.
   Leggero: niente filtri CSS pesanti, risoluzione limitata, rallenta in stand-by e si ferma se la finestra è nascosta.
   Rispetta «riduci movimento» e si spegne da PERSONALIZZA → ASPETTO → «Effetti HUD extra». */
(() => {
"use strict";
const TAU = Math.PI * 2, rnd = (a, b) => a + Math.random() * (b - a), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const MONO = '"Share Tech Mono", Consolas, monospace';
const HEX = "0123456789ABCDEF";
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

const cv = document.createElement("canvas");
cv.id = "hudfx";
Object.assign(cv.style, { position: "fixed", inset: "0", width: "100vw", height: "100vh", zIndex: "30", pointerEvents: "none" });
const c = cv.getContext("2d");
let W = 0, H = 0, dpr = 1, on = !reduced, state = "idle", stateAt = 0, glitchT = 0, last = performance.now();
let rx = null, stageR = null, links = [], rectAt = 0, nextWave = 0, nextScan = 4, scanT = -1;
const waves = [], rain = [], sats = Array.from({ length: 5 }, (_, i) => ({ a: i / 5 * TAU, sp: rnd(.25, .6) * (i % 2 ? 1 : -1), ring: i % 2 }));
const spin = { a: 0, b: 0, c: 0, sweep: 0 };

function resize() {
  dpr = Math.min(devicePixelRatio || 1, 1.25);
  W = cv.width = Math.round(innerWidth * dpr); H = cv.height = Math.round(innerHeight * dpr);
  rain.length = 0;
  for (let x = 0; x < W; x += 16 * dpr) rain.push({ x, y: rnd(-H, 0), v: rnd(30, 110) * dpr, s: Array.from({ length: 14 }, () => HEX[Math.random() * 16 | 0]) });
}
function rects() {
  const r = document.getElementById("reactor"), st = document.querySelector(".stage");
  if (r) { const b = r.getBoundingClientRect(); rx = b.width ? { x: (b.left + b.width / 2) * dpr, y: (b.top + b.height / 2) * dpr, r: b.width / 2 * dpr } : null; }
  if (st) { const b = st.getBoundingClientRect(); stageR = { l: b.left * dpr, r: b.right * dpr, t: b.top * dpr, b: b.bottom * dpr }; }
  // collegamenti reattore → pannelli (bordo interno di ogni pannello visibile)
  const old = links; links = [];
  if (rx) document.querySelectorAll("main>aside .panel").forEach((p, i) => {
    const b = p.getBoundingClientRect(); if (!b.width || !b.height) return;
    const left = b.right * dpr < rx.x, px = (left ? b.right : b.left) * dpr, py = (b.top + Math.min(b.height / 2, 60)) * dpr;
    const a = Math.atan2(py - rx.y, px - rx.x), sx = rx.x + Math.cos(a) * rx.r * 1.4, sy = rx.y + Math.sin(a) * rx.r * 1.4;
    const ex = px + (left ? 6 : -6) * dpr, mx = lerpN(sx, ex, .55);
    const pts = [[sx, sy], [mx, sy], [mx, py], [ex, py]];
    let len = 0; for (let k = 1; k < pts.length; k++) len += Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]);
    links.push({ pts, len, ph: old[i] ? old[i].ph : Math.random() });
  });
}
const lerpN = (a, b, t) => a + (b - a) * t;
function along(pts, d) {
  for (let k = 1; k < pts.length; k++) { const [x0, y0] = pts[k - 1], [x1, y1] = pts[k], L = Math.hypot(x1 - x0, y1 - y0);
    if (d <= L) return [x0 + (x1 - x0) * d / L, y0 + (y1 - y0) * d / L]; d -= L; }
  return pts[pts.length - 1];
}
const ORBIT = " J.A.R.V.I.S · NUCLEO NEURALE · ONLINE · VISTA ATTIVA · GEMINI LIVE · ";
function accent() { const a = (window.FX && FX.accent) || [0, 229, 255]; return a.join(","); }

const HUDFX = window.HUDFX = {
  state(s) {
    if (s === state) return;
    const prev = state; state = s; stateAt = performance.now() / 1000;
    if (!on) return;
    glitchT = s === "speaking" || prev === "standby" || s === "standby" ? .28 : .16;
    if (s === "speaking") { waves.push({ t: 0, k: 1 }); nextWave = .5; }
    if (s === "listening") waves.push({ t: 0, k: .8 });
  },
  pulse(k = 1) { if (on) waves.push({ t: 0, k }); },
  enable(v) { const was = on; on = !!v && !reduced; cv.style.display = on ? "" : "none";
    const sc = document.getElementById("hfxScan"); if (sc) sc.classList.toggle("off", !on); if (was) return; if (on) { last = performance.now(); requestAnimationFrame(frame); } },
};

function ring(x, y, r, a0, a1, w, col) { c.beginPath(); c.arc(x, y, r, a0, a1); c.lineWidth = w; c.strokeStyle = col; c.stroke(); }

function frame(now) {
  if (!on) return;
  requestAnimationFrame(frame);
  if (document.hidden || document.body.classList.contains("horror-boot")) { last = now; return; }
  const standby = state === "standby" || document.body.classList.contains("standby");
  const dtRaw = (now - last) / 1000;
  if (standby && dtRaw < 1 / 20) return;                 // in stand-by bastano 20 fps
  const dt = Math.min(.05, dtRaw); last = now;
  const t = now / 1000;
  if (t - rectAt > .5) { rectAt = t; rects(); }
  c.clearRect(0, 0, W, H);
  const A = accent(), dim = standby ? .35 : 1;
  const speed = state === "speaking" ? 2.6 : state === "thinking" ? 4 : state === "listening" ? 1.3 : 1;
  spin.a += dt * .35 * speed; spin.b -= dt * .12 * speed; spin.c += dt * .2 * speed; spin.sweep += dt * TAU / (state === "thinking" ? 1.2 : 4);

  /* pioggia di dati nella colonna centrale */
  if (stageR) {
    c.save(); c.beginPath(); c.rect(stageR.l, stageR.t, stageR.r - stageR.l, stageR.b - stageR.t); c.clip();
    c.font = `${11 * dpr}px ${MONO}`; c.textBaseline = "top";
    const ra = (state === "speaking" ? .11 : state === "thinking" ? .14 : .055) * dim;
    rain.forEach(d => {
      if (d.x < stageR.l || d.x > stageR.r) return;
      d.y += d.v * dt * (state === "thinking" ? 2.4 : 1);
      if (d.y > H) { d.y = rnd(-300, 0) * dpr; }
      if (Math.random() < .05) d.s[Math.random() * d.s.length | 0] = HEX[Math.random() * 16 | 0];
      d.s.forEach((ch, j) => { c.fillStyle = `rgba(${A},${ra * (1 - j / d.s.length) * (j ? 1 : 2.2)})`; c.fillText(ch, d.x, d.y - j * 13 * dpr); });
    });
    c.restore();
  }

  /* anelli tattici attorno al reattore */
  if (rx && rx.r > 10) {
    const { x, y, r } = rx, red = state === "speaking";
    c.save(); c.globalAlpha = dim;
    // collegamenti di energia ai pannelli, con impulsi che viaggiano
    c.lineWidth = 1 * dpr;
    links.forEach(l => {
      c.strokeStyle = `rgba(${A},.16)`; c.beginPath(); l.pts.forEach(([px, py], k) => k ? c.lineTo(px, py) : c.moveTo(px, py)); c.stroke();
      l.ph = (l.ph + dt * .35 * speed) % 1;
      for (let q = 0; q < 2; q++) { const [px, py] = along(l.pts, ((l.ph + q * .5) % 1) * l.len);
        const gl = c.createRadialGradient(px, py, 0, px, py, 7 * dpr); gl.addColorStop(0, `rgba(${A},.9)`); gl.addColorStop(1, `rgba(${A},0)`);
        c.fillStyle = gl; c.fillRect(px - 7 * dpr, py - 7 * dpr, 14 * dpr, 14 * dpr); }
      const [ex, ey] = l.pts[l.pts.length - 1]; c.fillStyle = `rgba(${A},.7)`; c.fillRect(ex - 2 * dpr, ey - 2 * dpr, 4 * dpr, 4 * dpr);
    });
    // testo che orbita
    c.font = `600 ${9 * dpr}px ${MONO}`; c.fillStyle = `rgba(${A},.5)`; c.textAlign = "center"; c.textBaseline = "middle";
    const R2 = r * 1.5, step = 11 * dpr / R2;
    for (let i = 0; i < ORBIT.length; i++) {
      const a = -spin.c * .6 + i * step - Math.PI / 2; if (Math.sin(a) > .35) continue;   // solo l'arco in alto, non copre la piattaforma
      c.save(); c.translate(x + Math.cos(a) * R2, y + Math.sin(a) * R2); c.rotate(a + Math.PI / 2); c.fillText(ORBIT[i], 0, 0); c.restore();
    }
    c.textAlign = "left"; c.textBaseline = "alphabetic";
    // A: tre archi spessi rotanti
    for (let i = 0; i < 3; i++) { const a = spin.a + i * TAU / 3; ring(x, y, r * 1.12, a, a + .9 + Math.sin(t * 2 + i) * .15 * speed, 2.2 * dpr, `rgba(${A},.75)`); }
    // B: corona di tacche
    c.lineWidth = 1 * dpr;
    for (let i = 0; i < 120; i++) {
      const a = spin.b + i / 120 * TAU, long = i % 10 === 0, r1 = r * 1.2, r2 = r1 + (long ? 9 : 4) * dpr;
      c.strokeStyle = `rgba(${A},${long ? .7 : .28})`; c.beginPath(); c.moveTo(x + Math.cos(a) * r1, y + Math.sin(a) * r1); c.lineTo(x + Math.cos(a) * r2, y + Math.sin(a) * r2); c.stroke();
    }
    // C: anello tratteggiato esterno
    c.setLineDash([2 * dpr, 7 * dpr]); ring(x, y, r * 1.36, spin.c, spin.c + TAU, 1 * dpr, `rgba(${A},.45)`); c.setLineDash([]);
    // radar che spazza
    const g = c.createConicGradient ? c.createConicGradient(spin.sweep - .6, x, y) : null;
    if (g) { g.addColorStop(0, `rgba(${A},0)`); g.addColorStop(.095, `rgba(${A},${state === "thinking" ? .22 : .12})`); g.addColorStop(.1, `rgba(${A},0)`); g.addColorStop(1, `rgba(${A},0)`);
      c.beginPath(); c.arc(x, y, r * 1.34, 0, TAU); c.arc(x, y, r * 1.14, 0, TAU, true); c.fillStyle = g; c.fill("evenodd"); }
    // satelliti a pixel con etichetta
    c.font = `${9 * dpr}px ${MONO}`;
    sats.forEach((s, i) => {
      s.a += s.sp * dt * speed; const rr = r * (s.ring ? 1.36 : 1.12), sx = x + Math.cos(s.a) * rr, sy = y + Math.sin(s.a) * rr, z = 3 * dpr;
      c.fillStyle = `rgba(${A},.95)`; c.fillRect(sx - z / 2, sy - z / 2, z, z);
      if (i < 3) { c.fillStyle = `rgba(${A},.55)`; c.fillText(((t * 37 + i * 911) % 4096 | 0).toString(16).toUpperCase().padStart(3, "0"), sx + 6 * dpr, sy - 4 * dpr); }
    });
    // onde d'urto
    if (red) { nextWave -= dt; if (nextWave <= 0) { nextWave = rnd(.7, 1.1); waves.push({ t: 0, k: rnd(.55, .8) }); } }
    for (let i = waves.length - 1; i >= 0; i--) {
      const w = waves[i]; w.t += dt / 1.1; if (w.t >= 1) { waves.splice(i, 1); continue; }
      const k = 1 - Math.pow(1 - w.t, 3), rr = r * (1 + k * .9 * w.k);
      ring(x, y, rr, 0, TAU, (1.6 - w.t) * dpr, `rgba(${A},${(1 - w.t) * .32})`);
    }
    c.restore();
  }

  /* angoli tattici con contatori */
  const m = 22 * dpr, L = (34 + Math.sin(t * 1.7) * 6) * dpr;
  c.strokeStyle = `rgba(${A},${.6 * dim})`; c.lineWidth = 1.5 * dpr; c.font = `${10 * dpr}px ${MONO}`; c.fillStyle = `rgba(${A},${.55 * dim})`;
  [[m, m, 1, 1], [W - m, m, -1, 1], [m, H - m, 1, -1], [W - m, H - m, -1, -1]].forEach(([x, y, sx, sy], i) => {
    c.beginPath(); c.moveTo(x, y + sy * L); c.lineTo(x, y); c.lineTo(x + sx * L, y); c.stroke();
    if (sy > 0) return;                                  // in alto ci sono orologio e pulsanti: solo la staffa
    const txt = ["SYS", "NET", "MEM", "I/O"][i] + " 0x" + ((t * (13 + i * 7) + i * 4099) % 65536 | 0).toString(16).toUpperCase().padStart(4, "0");
    c.textAlign = sx > 0 ? "left" : "right"; c.textBaseline = sy > 0 ? "top" : "bottom";
    c.fillText(txt, x + sx * 8 * dpr, y + sy * 8 * dpr);
  });
  c.textAlign = "left"; c.textBaseline = "alphabetic";

  /* raggio di scansione periodico */
  if (t > nextScan && scanT < 0 && !standby) { scanT = 0; nextScan = t + rnd(7, 11); }
  if (scanT >= 0) {
    scanT += dt / 1.4; const yy = scanT * H;
    const sg = c.createLinearGradient(0, yy - 40 * dpr, 0, yy);
    sg.addColorStop(0, `rgba(${A},0)`); sg.addColorStop(1, `rgba(${A},.13)`);
    c.fillStyle = sg; c.fillRect(0, yy - 40 * dpr, W, 40 * dpr); c.fillStyle = `rgba(${A},.5)`; c.fillRect(0, yy, W, 1 * dpr);
    if (scanT >= 1) scanT = -1;
  }

  /* glitch al cambio di stato */
  if (glitchT > 0) {
    glitchT -= dt;
    for (let i = 0; i < 7; i++) {
      const y = Math.random() * H, h = rnd(1, 5) * dpr, x = Math.random() * W * .6, w = rnd(.1, .5) * W;
      c.fillStyle = `rgba(${A},${rnd(.08, .28)})`; c.fillRect(x, y, w, h);
    }
  }
}

function boot() {
  document.body.appendChild(cv); const sc = document.createElement("div"); sc.id = "hfxScan"; document.body.appendChild(sc); resize(); addEventListener("resize", () => { resize(); rects(); });
  const st = document.createElement("style");
  st.textContent = `
  #hfxScan{position:fixed;inset:0;z-index:29;pointer-events:none;
    background:repeating-linear-gradient(0deg,rgba(0,0,0,.16) 0 1px,transparent 1px 3px);mix-blend-mode:multiply;animation:hfxFl 6s steps(60) infinite}
  @keyframes hfxFl{0%,100%{opacity:.55}50%{opacity:.7}52%{opacity:.4}54%{opacity:.65}}
  body.horror-boot #hfxScan,#hfxScan.off{display:none}
  body.horror-boot #post .term{border-color:rgba(255,30,70,.6)!important;box-shadow:0 0 30px rgba(255,30,70,.35)!important}
  body.horror-boot #post .tout{color:#ff3b5c!important;text-shadow:0 0 6px rgba(255,40,80,.7)}
  body.horror-boot #post .tl.ok .st{color:#39ff88}
  @media (prefers-reduced-motion:reduce){#hfxScan{animation:none}}`;
  document.head.appendChild(st);
  if (on) requestAnimationFrame(frame); else cv.style.display = "none";
}
if (document.body) boot(); else addEventListener("DOMContentLoaded", boot);
})();
