/* J.A.R.V.I.S. — VOLTO olografico (clic sul reattore per alternare reattore ⇄ volto) + INGRANAGGI di sfondo.

   VOLTO: maschera corazzata originale di Jarvis, a sfaccettature, disegnata dal vivo su canvas:
   - due "lenti" esagonali con iridi meccaniche che ruotano (si stringono quando ascolta, brillano quando parla);
   - una griglia-bocca a barre che si muove con la voce reale (analizzatore audio);
   - linee di scansione topografiche, polvere olografica, linea di scansione quando elabora, micro-glitch;
   - si materializza dall'alto quando appare. Colori = accento della HUD.
   INGRANAGGI: meccanismo di ingranaggi che si incastrano, quasi trasparenti, dietro all'interfaccia;
   girano piano, accelerano quando Jarvis elabora o parla. Solo CSS/SVG: costano quasi zero. */
(() => {
"use strict";
const TAU = Math.PI * 2;
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const acc = () => ((window.FX && FX.accent) || [0, 229, 255]).join(",");
let state = "idle", level = 0, lvlS = 0, on = false, shownAt = 0, cv = null, c = null, raf = 0, dust = [];

/* ------------------------------------------------------------------ INGRANAGGI */
function gearPath(teeth, r, depth) {
  const pts = [], tw = TAU / teeth;
  for (let i = 0; i < teeth; i++) {
    const a = i * tw;
    [[0, r], [tw * .18, r], [tw * .28, r + depth], [tw * .62, r + depth], [tw * .72, r], [tw, r]].forEach(([da, rr]) =>
      pts.push([Math.cos(a + da) * rr, Math.sin(a + da) * rr]));
  }
  return "M" + pts.map(p => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L") + "Z";
}
function gearSVG(teeth, r) {
  const d = r * 0.16;
  let spokes = "";
  for (let i = 0; i < 6; i++) { const a = i / 6 * TAU; spokes += `<line x1="${(Math.cos(a) * r * .25).toFixed(1)}" y1="${(Math.sin(a) * r * .25).toFixed(1)}" x2="${(Math.cos(a) * r * .72).toFixed(1)}" y2="${(Math.sin(a) * r * .72).toFixed(1)}"/>`; }
  return `<path d="${gearPath(teeth, r, d)}"/><circle r="${(r * .8).toFixed(1)}"/><circle r="${(r * .22).toFixed(1)}"/><circle r="${(r * .1).toFixed(1)}"/>${spokes}`;
}
function buildGears() {
  if (document.getElementById("gears")) return;
  // treni di ingranaggi che si incastrano: [cx%, cy%, raggio px, denti, verso]
  const G = [[6, 22, 150, 24, 1], [17.5, 9, 92, 15, -1], [4, 58, 70, 12, -1],
             [94, 80, 170, 28, -1], [82, 95, 96, 16, 1], [97, 46, 78, 13, 1],
             [50, 104, 120, 20, 1], [62, 96, 60, 10, -1], [38, -4, 110, 18, -1], [72, 4, 64, 11, 1]];
  const box = document.createElement("div");
  box.id = "gears";
  box.innerHTML = G.map(([x, y, r, t, dir], i) => {
    const sp = (t * 3.2).toFixed(1);               // stesso passo dei denti → girano "incastrati"
    return `<svg class="gear" style="left:${x}%;top:${y}%;width:${r * 2.4}px;height:${r * 2.4}px;margin:-${r * 1.2}px 0 0 -${r * 1.2}px;` +
      `animation-duration:${sp}s;animation-direction:${dir > 0 ? "normal" : "reverse"};opacity:${(i % 3 === 0 ? .075 : .05)}" ` +
      `viewBox="${-r * 1.2} ${-r * 1.2} ${r * 2.4} ${r * 2.4}">${gearSVG(t, r)}</svg>`;
  }).join("");
  const st = document.createElement("style");
  st.textContent = `
  #gears{position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden}
  #gears .gear{position:absolute;fill:none;stroke:rgb(var(--accent-rgb,0,229,255));stroke-width:1.6;
    animation:gearSpin linear infinite;will-change:transform;transition:opacity 1s}
  @keyframes gearSpin{to{transform:rotate(360deg)}}
  body.st-thinking #gears .gear,body.st-speaking #gears .gear{animation-duration:calc(var(--gs,1) * 6s)!important}
  body.standby #gears .gear{opacity:.025!important;animation-play-state:paused}
  body.horror-boot #gears{display:none}
  @media (prefers-reduced-motion:reduce){#gears .gear{animation:none}}
  /* reattore ⇄ volto */
  #faceCv{position:absolute;inset:4%;width:92%;height:92%;pointer-events:none;opacity:0;transform:scale(.92);
    transition:opacity .6s ease,transform .8s cubic-bezier(.2,.9,.2,1);z-index:5}
  .reactor.face-on #faceCv{opacity:1;transform:none}
  .reactor .rx-core,.reactor [data-ring=r3],.reactor [data-ring=r5],.reactor .rx-glass,.reactor .rx-flare,.reactor [data-ring=r2],.reactor #spec{transition:opacity .5s}
  .reactor.face-on .rx-core,.reactor.face-on [data-ring=r3],.reactor.face-on [data-ring=r5],.reactor.face-on .rx-glass,
  .reactor.face-on .rx-flare,.reactor.face-on [data-ring=r2],.reactor.face-on #spec{opacity:0!important}`;
  document.head.appendChild(st);
  const bg = document.getElementById("bgCanvas");
  if (bg && bg.parentNode) bg.parentNode.insertBefore(box, bg.nextSibling); else document.body.prepend(box);
}

/* ------------------------------------------------------------------ VOLTO */
// maschera a sfaccettature (coordinate relative al centro, 1 = raggio del reattore)
const HEAD = [[0, -.46], [.2, -.43], [.33, -.33], [.38, -.12], [.36, .06], [.3, .2], [.2, .34], [.09, .43], [0, .46],
              [-.09, .43], [-.2, .34], [-.3, .2], [-.36, .06], [-.38, -.12], [-.33, -.33], [-.2, -.43]];
const PLATES = [ // linee delle piastre: fronte, zigomi, tempie, mento
  [[-.25, -.25], [0, -.17], [.25, -.25]], [[0, -.46], [0, -.17]], [[-.33, -.33], [-.25, -.25]], [[.33, -.33], [.25, -.25]],
  [[-.38, -.12], [-.24, .02], [-.3, .2]], [[.38, -.12], [.24, .02], [.3, .2]], [[-.24, .02], [-.08, .1], [.08, .1], [.24, .02]],
  [[-.2, .34], [-.1, .3], [.1, .3], [.2, .34]], [[0, .3], [0, .46]]];

function hexPath(x, y, r, rot = 0) {
  c.beginPath();
  for (let i = 0; i < 6; i++) { const a = rot + i / 6 * TAU; i ? c.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r) : c.moveTo(x + Math.cos(a) * r, y + Math.sin(a) * r); }
  c.closePath();
}

function draw(now) {
  raf = requestAnimationFrame(draw);
  if (!on || document.hidden) return;
  const dpr = Math.min(devicePixelRatio || 1, 2), W = cv.clientWidth * dpr, H = cv.clientHeight * dpr;
  if (!W) return;
  if (cv.width !== W) { cv.width = W; cv.height = H; }
  const t = now / 1000, A = acc(), R = Math.min(W, H) / 2 * 1.38, cx = W / 2, cy = H / 2 * 0.96;
  lvlS += (level - lvlS) * .35;
  const speak = state === "speaking", think = state === "thinking", listen = state === "listening";
  const appear = Math.min(1, (now - shownAt) / 900);
  c.clearRect(0, 0, W, H);
  c.save();
  // materializzazione dall'alto
  c.beginPath(); c.rect(0, 0, W, H * appear); c.clip();
  const br = 1 + Math.sin(t * 1.6) * .008 + lvlS * .012;
  c.translate(cx, cy); c.scale(br, br);
  if (Math.random() < .015) c.translate((Math.random() - .5) * R * .03, 0);   // micro-glitch
  const P = ([x, y]) => [x * R, y * R];
  // sagoma della maschera
  c.beginPath(); HEAD.forEach((p, i) => { const [x, y] = P(p); i ? c.lineTo(x, y) : c.moveTo(x, y); }); c.closePath();
  const g = c.createLinearGradient(0, -R * .5, 0, R * .5);
  g.addColorStop(0, `rgba(${A},.13)`); g.addColorStop(.6, `rgba(${A},.05)`); g.addColorStop(1, `rgba(${A},.1)`);
  c.fillStyle = g; c.fill();
  c.lineWidth = 2 * dpr; c.strokeStyle = `rgba(${A},.85)`; c.shadowColor = `rgba(${A},.8)`; c.shadowBlur = 12 * dpr; c.stroke();
  c.shadowBlur = 0;
  // linee topografiche che scorrono dentro la maschera
  c.save(); c.clip();
  c.lineWidth = 1 * dpr; c.strokeStyle = `rgba(${A},.1)`;
  for (let k = -12; k <= 12; k++) {
    const yy = ((k * .045 + (t * .02) % .045)) * R;
    c.beginPath();
    for (let x = -R * .4; x <= R * .4; x += R * .04) { const z = Math.cos(x / R * 3.2) * R * .03; x === -R * .4 ? c.moveTo(x, yy + z) : c.lineTo(x, yy + z); }
    c.stroke();
  }
  // linea di scansione quando elabora
  if (think) { const sy = (((t * .7) % 1) * 1 - .5) * R; const sg = c.createLinearGradient(0, sy - R * .08, 0, sy);
    sg.addColorStop(0, `rgba(${A},0)`); sg.addColorStop(1, `rgba(${A},.35)`); c.fillStyle = sg; c.fillRect(-R, sy - R * .08, R * 2, R * .08); }
  c.restore();
  // piastre
  c.lineWidth = 1.3 * dpr; c.strokeStyle = `rgba(${A},.5)`;
  PLATES.forEach(line => { c.beginPath(); line.forEach((p, i) => { const [x, y] = P(p); i ? c.lineTo(x, y) : c.moveTo(x, y); }); c.stroke(); });
  // occhi: lenti esagonali con iride meccanica
  const glow = speak ? .75 + lvlS * .25 : listen ? .65 + Math.sin(t * 4) * .12 : think ? .55 + Math.sin(t * 9) * .2 : .45 + Math.sin(t * 1.3) * .08;
  const blink = (t % 6.3) < .12 ? Math.abs(((t % 6.3) / .12) * 2 - 1) : 1;
  [-1, 1].forEach(s => {
    const ex = s * .135 * R, ey = -.06 * R, er = .07 * R;
    c.save(); c.translate(ex, ey); c.scale(1, blink);
    hexPath(0, 0, er, Math.PI / 6);
    const eg = c.createRadialGradient(0, 0, 0, 0, 0, er);
    eg.addColorStop(0, `rgba(255,255,255,${glow})`); eg.addColorStop(.35, `rgba(${A},${glow})`); eg.addColorStop(1, `rgba(${A},.08)`);
    c.fillStyle = eg; c.shadowColor = `rgba(${A},1)`; c.shadowBlur = 22 * dpr * glow; c.fill(); c.shadowBlur = 0;
    c.lineWidth = 1.6 * dpr; c.strokeStyle = `rgba(${A},.95)`; c.stroke();
    // iride: anello tratteggiato che ruota (si stringe quando ascolta)
    const ir = er * (listen ? .48 : speak ? .62 : .56);
    c.setLineDash([er * .16, er * .12]); c.lineDashOffset = -t * er * (think ? 2.4 : .8) * s;
    c.beginPath(); c.arc(0, 0, ir, 0, TAU); c.strokeStyle = `rgba(255,255,255,${.55 + glow * .4})`; c.lineWidth = 1.2 * dpr; c.stroke();
    c.setLineDash([]);
    c.beginPath(); c.arc(0, 0, er * .14, 0, TAU); c.fillStyle = `rgba(255,255,255,.95)`; c.fill();
    c.restore();
  });
  // bocca: griglia a barre che si muove con la voce
  const bars = 11, bw = R * .022, gap = R * .012, total = bars * bw + (bars - 1) * gap, by = .2 * R;
  for (let i = 0; i < bars; i++) {
    const d = Math.abs(i - (bars - 1) / 2) / ((bars - 1) / 2), env = Math.exp(-d * d * 2.2);
    const n = .5 + .5 * Math.sin(t * 17 + i * 1.9) * Math.sin(t * 7.3 - i * .7);
    const h = R * (.012 + (speak ? env * (.03 + lvlS * .09) * (.4 + .6 * n) : listen ? env * .012 * (1 + Math.sin(t * 5 + i)) : .004));
    const x = -total / 2 + i * (bw + gap);
    c.fillStyle = `rgba(${A},${.45 + (speak ? .5 * env : .2)})`;
    c.fillRect(x, by - h, bw, h * 2);
  }
  c.restore();
  // polvere olografica che si stacca dai bordi
  if (dust.length < 46 && Math.random() < .4) {
    const p = HEAD[Math.random() * HEAD.length | 0];
    dust.push({ x: cx + p[0] * R, y: cy + p[1] * R, vx: p[0] * (.4 + Math.random()) * dpr, vy: (p[1] - .3) * (.4 + Math.random()) * dpr, a: .7 });
  }
  dust = dust.filter(d => (d.a -= .012) > 0);
  dust.forEach(d => { d.x += d.vx; d.y += d.vy; c.fillStyle = `rgba(${A},${d.a})`; c.fillRect(d.x, d.y, 2 * dpr, 2 * dpr); });
}

const FACE = window.FACE = {
  init() {
    buildGears();
    const r = document.getElementById("reactor");
    if (!r || document.getElementById("faceCv")) return;
    cv = document.createElement("canvas"); cv.id = "faceCv"; c = cv.getContext("2d");
    r.appendChild(cv);
    let saved = false;
    try { saved = localStorage.getItem("jarvisFace") === "1"; } catch (_) {}
    if (saved) FACE.show(true, true);
    if (!reduced) raf = requestAnimationFrame(draw);
  },
  show(v, quiet) {
    on = !!v; shownAt = performance.now();
    const r = document.getElementById("reactor"); if (r) r.classList.toggle("face-on", on);
    try { localStorage.setItem("jarvisFace", on ? "1" : "0"); } catch (_) {}
    if (reduced && on && c) draw(performance.now());
  },
  toggle() { FACE.show(!on); return on; },
  state(s) {
    state = s;
    document.body.classList.remove("st-idle", "st-listening", "st-thinking", "st-speaking", "st-standby");
    document.body.classList.add("st-" + s);
  },
  level(v) { level = Math.max(0, Math.min(1, v || 0)); },
  get on() { return on; },
};
if (document.readyState === "loading") addEventListener("DOMContentLoaded", FACE.init); else FACE.init();
})();
