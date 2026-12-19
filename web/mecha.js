/* J.A.R.V.I.S. — Intro "MECHA": 12 secondi di animazione anime in cel-shading, disegnata in tempo reale (60fps).
   Mecha originale, hangar al tramonto sotto la pioggia, carrellata dal basso, accensione, propulsori, lama al plasma, scatto.

   SCALETTA (secondi)
   0.0–0.6  Nero. Pioggia e tuono in lontananza. Testo di sistema che lampeggia.
   0.6–3.6  INQUADRATURA 1 — carrellata lenta dal basso verso l'abitacolo. Hangar bagnato al tramonto, lampi nel cielo.
   3.6–4.5  INQUADRATURA 2 — primissimo piano su testa e abitacolo: il visore si accende, sfiati di vapore idraulico.
   4.5–4.95 WHIP-PAN — panoramica a frusta con sfocatura di movimento.
   4.95–6.8 INQUADRATURA 3 — tre quarti: le prese dei propulsori sulle spalle si aprono e si accendono (scossa di camera).
   6.8–8.0 INQUADRATURA 4 — il braccio si alza, la lama al plasma si accende ed estende.
   8.0–9.2 INQUADRATURA 5 — caricamento e SCATTO verso la camera: scie, linee di velocità, scintille, scossa.
   9.2–9.35 IMPACT FRAME — fotogramma a colori invertiti in stile anime.
   9.35–10.3 Fendente: la lama taglia lo schermo, che si divide in due.
   10.3–12.6 Titolo J.A.R.V.I.S. e controlli di sistema, poi l'interfaccia. */
(() => {
"use strict";
const FX = window.FX = window.FX || {};
const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t;
const seg = (t, a, b) => clamp((t - a) / (b - a), 0, 1);
const eIO = t => { t = clamp(t, 0, 1); return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const eOut = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3), eIn = t => Math.pow(clamp(t, 0, 1), 3);
const rnd = (a, b) => a + Math.random() * (b - a);
function seeded(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

/* ------------------------------------------------------------------ SUONI (sintetizzati, niente file) */
function sound(ctx) {
  if (!ctx) return new Proxy({}, { get: () => () => {} });
  const out = ctx.createGain(); out.gain.value = .85; const comp = ctx.createDynamicsCompressor(); comp.connect(out); out.connect(ctx.destination);
  const nb = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate); { const d = nb.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
  const T = () => ctx.currentTime;
  const env = (g, t, a, p, d) => { g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(p, t + a); g.gain.exponentialRampToValueAtTime(.0001, t + a + d); };
  const noise = (type, f, q, t, a, p, d, rate = 1) => { const s = ctx.createBufferSource(), fl = ctx.createBiquadFilter(), g = ctx.createGain();
    s.buffer = nb; s.loop = true; s.playbackRate.value = rate; fl.type = type; fl.frequency.value = f; fl.Q.value = q; env(g, t, a, p, d);
    s.connect(fl); fl.connect(g); g.connect(comp); s.start(t); s.stop(t + a + d + .1); return fl; };
  const osc = (type, f1, f2, t, a, p, d) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.frequency.setValueAtTime(f1, t);
    if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + a + d); env(g, t, a, p, d); o.connect(g); g.connect(comp); o.start(t); o.stop(t + a + d + .1); return o; };
  return {
    rain(d) { const t = T(); noise("highpass", 1800, .3, t, 1.2, .07, d); noise("bandpass", 600, .5, t, 1.5, .05, d, .6); },
    thunder() { const t = T() + .15; noise("lowpass", 180, .8, t, .3, .5, 2.6, .5); osc("sine", 55, 30, t, .2, .25, 2.2); },
    servo(t0 = 0) { const t = T() + t0; osc("sawtooth", 90, 260, t, .05, .05, .6); noise("bandpass", 2500, 4, t, .01, .06, .25); },
    powerUp() { const t = T(); const o = osc("sawtooth", 80, 1400, t, 1.1, .12, .5); const lfo = ctx.createOscillator(), lg = ctx.createGain();
      lfo.frequency.value = 18; lg.gain.value = 40; lfo.connect(lg); lg.connect(o.frequency); lfo.start(t); lfo.stop(t + 1.8);
      osc("sine", 220, 880, t + .9, .02, .18, 1.2); osc("sine", 330, 1320, t + .95, .02, .1, 1.1); },
    hiss(t0 = 0, p = .25) { const t = T() + t0; noise("highpass", 3500, .5, t, .02, p, .9); },
    ignite() { const t = T(); noise("lowpass", 300, .7, t, .05, .7, 1.6); osc("sine", 70, 40, t, .01, .5, .9); noise("bandpass", 1200, .6, t, .08, .35, 1.8);
      noise("lowpass", 900, .4, t + .2, .4, .3, 3.4); },
    blade() { const t = T(); osc("sawtooth", 110, 220, t, .02, .18, .6); osc("square", 55, 110, t, .02, .12, .5); noise("bandpass", 4000, 2, t, .005, .35, .4);
      const h = osc("sawtooth", 98, 0, t + .3, .2, .06, 1.2); },
    charge() { const t = T(); noise("bandpass", 400, 1.5, t, .25, .25, .1); osc("sawtooth", 60, 240, t, .25, .15, .15); },
    whoosh(t0 = 0, p = .35) { const t = T() + t0; const f = noise("bandpass", 500, 1.4, t, .25, p, .35); f.frequency.exponentialRampToValueAtTime(3500, t + .5); },
    boom() { const t = T(); osc("sine", 120, 26, t, .005, 1, 1.3); noise("lowpass", 2500, .5, t, .002, .8, 1.1); noise("highpass", 5000, .5, t, .002, .25, .4); },
    slash() { const t = T(); const f = noise("bandpass", 1500, 3, t, .01, .6, .45); f.frequency.exponentialRampToValueAtTime(9000, t + .3); osc("sine", 2400, 1200, t, .005, .12, .5); },
    chord() { const t = T(); [110, 164.8, 220, 329.6, 440, 659.3].forEach((f, i) => osc(i % 2 ? "triangle" : "sine", f, 0, t + i * .03, .08, .07, 3)); },
    tick(f = 1600) { osc("sine", f, 0, T(), .002, .05, .06); },
  };
}

/* ------------------------------------------------------------------ IL MECHA (originale) */
// Coordinate del mecha: suolo y=0, in alto y negativa. Altezza totale ~1000.
const PAL = { ink: "#0a0c12", armor: "#e2e6ee", armorS: "#8f9aae", armorD: "#5b6577", frame: "#353b48", frameS: "#1c2029",
  accent: "#ff5b1f", accentS: "#9e3210", gold: "#f4c542", glass: "#0d1420" };
const SC = seeded(7); const SCUFFS = Array.from({ length: 26 }, () => [SC() * 2 - 1, SC(), SC() * 2 - 1, SC()]);

function makeRig(p) {
  // p: pose. Giunti in coordinate locali del mecha (suolo y=0, altezza ~1100).
  const P = [0, -575 + (p.crouch || 0) * 50];
  const J = (o, a, len) => [o[0] - Math.sin(a) * len, o[1] + Math.cos(a) * len];
  const r = { P };
  r.hipR = [P[0] - 82, P[1] + 12]; r.hipL = [P[0] + 82, P[1] + 12];
  const sh = 290 - (p.crouch || 0) * 40;
  r.kneeR = J(r.hipR, p.legR[0], 265); r.ankR = J(r.kneeR, p.legR[1], sh);
  r.kneeL = J(r.hipL, p.legL[0], 265); r.ankL = J(r.kneeL, p.legL[1], sh);
  r.shR = [P[0] - 188, P[1] - 350]; r.shL = [P[0] + 188, P[1] - 350];
  r.elR = J(r.shR, p.armR[0], 200); r.haR = J(r.elR, p.armR[0] + p.armR[1], 190);
  r.elL = J(r.shL, p.armL[0], 200); r.haL = J(r.elL, p.armL[0] + p.armL[1], 190);
  r.neck = [P[0], P[1] - 392]; r.head = [P[0] + (p.headX || 0), P[1] - 418];
  return r;
}

const POSE_IDLE = { legR: [.1, -.04], legL: [-.1, .04], armR: [.2, -.1], armL: [-.2, .1], crouch: 0, headX: 0 };
function mixPose(a, b, t) {
  const o = {}; for (const k in a) o[k] = Array.isArray(a[k]) ? a[k].map((v, i) => lerp(v, b[k][i], t)) : lerp(a[k], b[k] ?? a[k], t); return o;
}

/* Disegnatore: trasforma i punti (locale parte -> mecha -> mondo -> prospettiva) e li dipinge in cel-shading */
function Painter(c) {
  const st = { mx: 0, my: 0, ms: 1, lean: 0, turn: 0, persp: 0, flip: false, k: 1, mode: "full", ghost: "", alpha: 1, light: [-1, -1] };
  function W(x, y) {  // mecha -> mondo
    if (st.turn) x = x < 0 ? x * (1 + st.turn * .08) : x * (1 - st.turn * .42);
    const pv = -520; const ca = Math.cos(st.lean), sa = Math.sin(st.lean);
    let dx = x, dy = y - pv; let X = dx * ca - dy * sa, Y = dx * sa + dy * ca + pv;
    X = st.mx + X * st.ms; Y = st.my + Y * st.ms;
    if (st.persp) { const h = Math.max(0, -Y); const s = 1 / (1 + st.persp * h); X = st.mx + (X - st.mx) * s; Y = -h * s * (1 + st.persp * 520); }
    if (st.flip) Y = -Y * .92;
    return [X, Y];
  }
  function path(pts) { c.beginPath(); pts.forEach((q, i) => i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1])); c.closePath(); }
  const tf = (o, a, pts) => { const ca = Math.cos(a), sa = Math.sin(a); return pts.map(([x, y]) => W(o[0] + x * ca - y * sa, o[1] + x * sa + y * ca)); };
  function part(o, a, local, fill, shade, opt = {}) {
    const pts = tf(o, a, local), px = 1 / st.k;
    if (st.mode === "ghost") { path(pts); c.fillStyle = st.ghost; c.fill(); return pts; }
    path(pts); c.fillStyle = shade; c.fill();                         // 1) ombra piena
    const so = (opt.shadow ?? 9) * st.ms;
    c.save(); path(pts); c.clip();
    c.save(); c.translate(st.light[0] * so, st.light[1] * so); path(pts); c.fillStyle = fill; c.fill(); c.restore();   // 2) zona illuminata
    if (opt.rim !== false && st.rim) {                                // 3) luce di contorno calda (bordi a sinistra)
      c.save(); c.translate((opt.rimW || 5) * st.ms, 0); c.lineWidth = 9 * px * 1.7; c.strokeStyle = st.rim; path(pts); c.stroke(); c.restore(); }
    if (st.rim2 && opt.rim !== false) {                               //    e fredda dei propulsori (bordi a destra)
      c.save(); c.translate(-6 * st.ms, 0); c.lineWidth = 9 * px * 1.7; c.strokeStyle = st.rim2; path(pts); c.stroke(); c.restore(); }
    c.restore();
    if (opt.lines) {                                                  // 4) linee dei pannelli
      c.lineWidth = 1.6 * px * 1.6; c.strokeStyle = opt.lineCol || "rgba(10,12,18,.65)";
      opt.lines.forEach(l => { const q = tf(o, a, l); c.beginPath(); c.moveTo(q[0][0], q[0][1]); for (let i = 1; i < q.length; i++) c.lineTo(q[i][0], q[i][1]); c.stroke(); });
    }
    if (opt.glow) {                                                   // 5) parti luminose
      opt.glow.forEach(([g, col]) => { const q = tf(o, a, g); path(q); c.fillStyle = col; c.fill(); });
    }
    path(pts); c.lineWidth = (opt.ink || 3.2) * px * 1.7; c.strokeStyle = PAL.ink; c.lineJoin = "round"; c.stroke();  // 6) contorno a china
    return pts;
  }
  return { st, W, part, tf, path, ctx: c };
}

function drawMecha(P, pose, fx) {
  // fx: { visor 0-1, vents 0-1, thrust 0-1, glow "r,g,b", t }
  const r = makeRig(pose), part = P.part, A = PAL, g = fx.glow, gl = a => `rgba(${g},${a})`;
  const ang = (a, b) => Math.atan2(-(b[0] - a[0]), b[1] - a[1]);
  const vent = fx.vents, vg = gl(.2 + .8 * vent);
  const mir = (pts, s) => pts.map(([x, y]) => [x * s, y]);

  // --- ali-propulsori dorsali (dietro a tutto), con due ugelli in punta
  [[-1, r.shR], [1, r.shL]].forEach(([s, sh]) => {
    const base = [sh[0] - s * 70, sh[1] - 10];
    part(base, s * .62, mir([[-28, 0], [30, 0], [44, -200], [26, -300], [-6, -330], [-22, -230]], s), A.frame, A.frameS,
      { shadow: 7, lines: [[[0, -20], [14, -280]], [[-18, -120], [34, -130]]],
        glow: [[[[-2 * s, -300], [24 * s, -292], [28 * s, -270], [0, -276]], vg], [[[-10 * s, -240], [30 * s, -236], [32 * s, -222], [-12 * s, -226]], vg]] });
    part(base, s * .62, mir([[22, -60], [40, -62], [44, -190], [30, -196]], s), A.accent, A.accentS, { shadow: 3, ink: 2 });
  });

  const leg = (hip, knee, ank, side) => {
    const a1 = ang(hip, knee), a2 = ang(knee, ank);
    part(hip, a1, [[-44, 0], [44, 0], [48, 130], [38, 265], [-38, 265], [-48, 130]], A.frame, A.frameS,          // telaio coscia
      { lines: [[[-26, 40], [-24, 230]], [[26, 40], [24, 230]]] });
    part(hip, a1, [[side * 46, 50], [side * 60, 50], [side * 58, 220], [side * 48, 220]], "#a9b2c2", "#4a5262", { shadow: 3, ink: 2 }); // pistone
    part(hip, a1, [[-58, 14], [50, 4], [60, 150], [36, 232], [-30, 240], [-62, 140]], A.armor, A.armorS,        // corazza coscia
      { shadow: 13, lines: [[[-56, 90], [56, 82]], [[-4, 10], [0, 232]]], glow: [[[[-48, 110], [-22, 108], [-24, 120], [-48, 122]], A.accent]] });
    part(knee, a2, [[-50, -10], [50, -10], [64, 165], [72, 250], [58, 296], [-58, 296], [-72, 250], [-64, 165]], A.armor, A.armorS,   // stinco
      { shadow: 14, lines: [[[-66, 170], [66, 170]], [[-34, 20], [-40, 160]], [[34, 20], [40, 160]], [[-60, 250], [60, 250]]],
        glow: [[[[-52, 186], [52, 186], [50, 198], [-50, 198]], A.accent], [[[-18, 210], [18, 210], [14, 240], [-14, 240]], vg],
               [[[side * 64, 200], [side * 74, 205], [side * 70, 240], [side * 62, 236]], vg]] });
    part(knee, a2, [[-44, -54], [44, -54], [56, 2], [0, 56], [-56, 2]], A.armor, A.armorS, { shadow: 8, lines: [[[0, -48], [0, 40]]] });   // ginocchiera
    part(knee, a2, [[-10, -40], [10, -40], [0, -96]], A.accent, A.accentS, { shadow: 3, ink: 2.2 });                                      // punta
    part(ank, 0, [[-62, 0], [62, 0], [82, 32], [104, 74], [-92, 74], [-76, 34]], A.frame, A.frameS, { lines: [[[-70, 52], [92, 52]]] });   // piede
    part(ank, 0, [[-44, -8], [48, -8], [70, 36], [-52, 36]], A.armor, A.armorS, { shadow: 6 });
  };
  const arm = (sh, el, ha, side, a1, a2) => {
    part(sh, a1, [[-30, 0], [30, 0], [34, 200], [-34, 200]], A.frame, A.frameS, { lines: [[[-16, 30], [-16, 180]], [[16, 30], [16, 180]]] });
    part(sh, a1, [[side * 28, 40], [side * 42, 40], [side * 40, 170], [side * 30, 170]], "#a9b2c2", "#4a5262", { shadow: 3, ink: 2 });
    part(el, a2, [[-42, -14], [44, -14], [62, 110], [50, 190], [-46, 190], [-58, 100]], A.armor, A.armorS,   // avambraccio corazzato
      { shadow: 12, lines: [[[-50, 60], [54, 56]], [[-52, 130], [58, 126]]],
        glow: [[[[side * 30, 4], [side * 46, 4], [side * 52, 100], [side * 36, 100]], A.accent], [[[-20, 150], [20, 150], [18, 172], [-18, 172]], vg]] });
    part(el, a2, [[-24, -30], [24, -30], [30, 6], [-30, 6]], A.frame, A.frameS, { shadow: 3 });              // gomito
    part(ha, a2, [[-32, 0], [32, 0], [40, 62], [-40, 62]], A.frame, A.frameS, { lines: [[[-30, 22], [30, 22]], [[-34, 42], [34, 42]]] });
  };
  arm(r.shL, r.elL, r.haL, 1, ang(r.shL, r.elL), ang(r.elL, r.haL));
  leg(r.hipL, r.kneeL, r.ankL, 1);
  leg(r.hipR, r.kneeR, r.ankR, -1);

  // --- bacino e gonnellino corazzato
  part(r.P, 0, [[-92, -42], [92, -42], [104, 22], [56, 56], [-56, 56], [-104, 22]], A.frame, A.frameS, { lines: [[[-86, 4], [86, 4]]] });
  part(r.P, 0, [[-50, -12], [50, -12], [38, 118], [0, 150], [-38, 118]], A.armor, A.armorS,
    { shadow: 10, lines: [[[0, -6], [0, 140]]], glow: [[[[-26, 34], [26, 34], [22, 48], [-22, 48]], A.accent]] });
  [-1, 1].forEach(s => part([r.P[0] + s * 110, r.P[1] - 6], s * .16, mir([[-30, -24], [36, -24], [44, 132], [-26, 110]], s), A.armor, A.armorS,
    { shadow: 9, lines: [[[0, -10], [s * 8, 100]]], glow: [[[[s * 6, 70], [s * 28, 72], [s * 30, 84], [s * 6, 82]], A.accent]] }));
  // --- addome stretto e petto a V (l'abitacolo è nel petto)
  part(r.P, 0, [[-58, -36], [58, -36], [50, -150], [-50, -150]], A.frame, A.frameS,
    { lines: [[[-50, -66], [50, -66]], [[-50, -96], [50, -96]], [[-50, -126], [50, -126]], [[0, -36], [0, -150]]] });
  const chest = [[-62, -138], [62, -138], [152, -192], [198, -284], [154, -364], [72, -396], [-72, -396], [-154, -364], [-198, -284], [-152, -192]];
  part(r.P, 0, chest, A.armor, A.armorS, {
    shadow: 15, lines: [[[-152, -192], [-70, -230]], [[152, -192], [70, -230]], [[-198, -284], [-90, -270]], [[198, -284], [90, -270]],
      [[-154, -364], [-74, -330]], [[154, -364], [74, -330]]],
    glow: [[[[-150, -214], [-96, -236], [-98, -250], [-150, -230]], gl(.25 + .75 * vent)], [[[150, -214], [96, -236], [98, -250], [150, -230]], gl(.25 + .75 * vent)],
           [[[-176, -290], [-140, -284], [-146, -300]], A.accent], [[[176, -290], [140, -284], [146, -300]], A.accent]] });
  part(r.P, 0, [[-52, -338], [52, -338], [44, -226], [0, -194], [-44, -226]], A.accent, A.accentS,         // portello abitacolo
    { shadow: 9, lines: [[[0, -332], [0, -200]], [[-48, -280], [48, -280]]],
      glow: [[[[-32, -322], [32, -322], [28, -310], [-28, -310]], gl(.12 + .88 * fx.visor)]] });
  if (P.st.mode !== "ghost") {                                                                              // graffi di battaglia
    const c2 = P.ctx; c2.lineWidth = 2 / (P.st.k || 1) * 1.7; c2.strokeStyle = "rgba(255,255,255,.6)";
    SCUFFS.forEach(sc => { const q = P.tf(r.P, 0, [[sc[0] * 150, -200 - sc[1] * 150], [sc[0] * 150 + 8 + sc[2] * 16, -200 - sc[1] * 150 + 3 + sc[3] * 8]]);
      c2.beginPath(); c2.moveTo(q[0][0], q[0][1]); c2.lineTo(q[1][0], q[1][1]); c2.stroke(); });
  }
  part(r.P, 0, [[-74, -392], [74, -392], [52, -428], [-52, -428]], A.frame, A.frameS, { shadow: 4 });       // colletto
  // --- testa piccola e cattiva: visore a V, pinne laterali
  const H = r.head;
  part(H, 0, [[-42, -8], [42, -8], [50, -58], [28, -100], [0, -110], [-28, -100], [-50, -58]], A.armor, A.armorS,
    { shadow: 8, lines: [[[0, -106], [0, -76]]] });
  part(H, 0, [[-38, -70], [0, -56], [38, -70], [34, -50], [0, -38], [-34, -50]], A.glass, "#04070b",
    { shadow: 2, glow: [[[[-34, -66], [0, -53], [34, -66], [31, -54], [0, -43], [-31, -54]], gl(fx.visor)]] });
  part(H, 0, [[-16, -8], [16, -8], [12, 14], [-12, 14]], A.frame, A.frameS, { shadow: 2 });                // mento
  [-1, 1].forEach(s => part(H, 0, mir([[46, -62], [104, -136], [92, -88], [60, -42]], s), A.accent, A.accentS, { shadow: 4, ink: 2.4 }));
  // --- spallacci a strati con prese dei propulsori
  [[-1, r.shR], [1, r.shL]].forEach(([s, sh]) => {
    part([sh[0], sh[1] + 10], 0, mir([[-14, -84], [122, -104], [182, -40], [166, 58], [84, 92], [-6, 44]], s), A.armor, A.armorS, {
      shadow: 15, lines: [[[s * 4, -70], [s * 130, -54]], [[s * 170, 6], [s * 70, 50]]],
      glow: [[[[s * 14, -72], [s * 108, -88], [s * 112, -74], [s * 18, -60]], vg], [[[s * 22, -50], [s * 118, -64], [s * 120, -52], [s * 26, -38]], vg],
             [[[s * 128, 4], [s * 156, 10], [s * 150, 34], [s * 124, 28]], A.accent]] });
    part([sh[0], sh[1] + 10], 0, mir([[50, 52], [170, 46], [156, 120], [72, 128]], s), A.armor, A.armorS, { shadow: 9, lines: [[[s * 60, 90], [s * 160, 84]]] });
  });
  arm(r.shR, r.elR, r.haR, -1, ang(r.shR, r.elR), ang(r.elR, r.haR));
  return r;
}

/* ------------------------------------------------------------------ EFFETTI */
function flame(c, x, y, ang, len, wid, g, k, t) {
  const fl = len * (0.85 + 0.15 * Math.sin(t * 60) + Math.random() * .1);
  c.save(); c.translate(x, y); c.rotate(ang); c.globalCompositeOperation = "lighter";
  const gr = c.createRadialGradient(0, 0, 0, 0, 0, wid * 3); gr.addColorStop(0, `rgba(${g},.6)`); gr.addColorStop(1, `rgba(${g},0)`);
  c.fillStyle = gr; c.beginPath(); c.arc(0, 0, wid * 3, 0, TAU); c.fill();
  [[1, `rgba(${g},.45)`], [.62, `rgba(${g},.85)`], [.32, "rgba(255,255,255,.95)"]].forEach(([s, col]) => {
    c.beginPath(); c.moveTo(-wid * s, 0); c.quadraticCurveTo(-wid * s * .7, fl * s * .5, 0, fl * s); c.quadraticCurveTo(wid * s * .7, fl * s * .5, wid * s, 0);
    c.closePath(); c.fillStyle = col; c.fill(); });
  // diamanti d'urto (shock diamonds)
  for (let i = 1; i < 4; i++) { c.fillStyle = "rgba(255,255,255,.55)"; c.beginPath(); c.ellipse(0, fl * i * .22, wid * .25, wid * .12, 0, 0, TAU); c.fill(); }
  c.restore();
}
function blade(c, x, y, ang, len, g, k, t) {
  if (len <= 1) return;
  c.save(); c.translate(x, y); c.rotate(ang); c.globalCompositeOperation = "lighter"; c.lineCap = "round";
  const j = () => (Math.random() - .5) * 6;
  [[70, `rgba(${g},.12)`], [38, `rgba(${g},.35)`], [20, `rgba(${g},.8)`], [8, "rgba(255,255,255,1)"]].forEach(([w, col]) => {
    c.lineWidth = w + Math.sin(t * 40) * w * .08; c.strokeStyle = col; c.beginPath(); c.moveTo(0, 0); c.lineTo(j(), len); c.stroke(); });
  c.restore();
  c.save(); c.translate(x, y); c.rotate(ang); c.fillStyle = PAL.frame; c.strokeStyle = PAL.ink; c.lineWidth = 3 / k * 1.7;  // impugnatura
  c.fillRect(-16, -50, 32, 70); c.strokeRect(-16, -50, 32, 70); c.fillStyle = PAL.accent; c.fillRect(-16, -10, 32, 10); c.restore();
}

/* ------------------------------------------------------------------ SCENA: hangar al tramonto */
function Scene(c) {
  const R = seeded(42);
  const city = Array.from({ length: 70 }, (_, i) => ({ x: -1500 + i * 44 + R() * 20, w: 30 + R() * 60, h: 80 + R() * 380, lights: Math.floor(R() * 8) }));
  const lamps = Array.from({ length: 7 }, (_, i) => -1200 + i * 400);
  function sky(t, flash) {
    const g = c.createLinearGradient(0, -1700, 0, -120);
    g.addColorStop(0, "#160a2e"); g.addColorStop(.45, "#5a1f5e"); g.addColorStop(.75, "#e0573a"); g.addColorStop(1, "#ffb347");
    c.fillStyle = g; c.fillRect(-1300, -1700, 2600, 1600);
    if (flash > 0) { c.fillStyle = `rgba(220,220,255,${flash * .55})`; c.fillRect(-1300, -1700, 2600, 1600); }
    // nubi a strisce
    c.fillStyle = "rgba(30,10,45,.55)"; for (let i = 0; i < 9; i++) { const y = -1550 + i * 120, x = ((t * 18 + i * 260) % 2800) - 1400; c.fillRect(x, y, 900, 24); c.fillRect(x - 1500, y + 40, 700, 16); }
    // sole basso
    const s = c.createRadialGradient(300, -260, 10, 300, -260, 420); s.addColorStop(0, "rgba(255,240,200,.95)"); s.addColorStop(.12, "rgba(255,190,110,.6)"); s.addColorStop(1, "rgba(255,120,60,0)");
    c.fillStyle = s; c.fillRect(-1300, -1000, 2600, 900);
    // città lontana
    city.forEach(b => { c.fillStyle = "#24122f"; c.fillRect(b.x, -150 - b.h, b.w, b.h);
      c.fillStyle = "rgba(255,210,140,.7)"; for (let i = 0; i < b.lights; i++) c.fillRect(b.x + 6 + (i * 13) % (b.w - 10), -150 - b.h + 14 + i * 31 % b.h, 4, 6); });
  }
  function hangar(t, flash, glowCol, thrust) {
    // muro di fondo e portone aperto sul tramonto
    c.fillStyle = "#0d0f17"; c.fillRect(-4200, -3000, 8400, 3000);
    for (let x = -4200; x < 4200; x += 160) { c.fillStyle = x % 320 ? "#10131c" : "#0b0d14"; c.fillRect(x, -3000, 150, 3000); }   // lamiere
    c.save(); c.beginPath(); c.rect(-820, -1420, 1640, 1420); c.clip(); sky(t, flash);
    if (flash > .5) { c.strokeStyle = "rgba(230,230,255,.9)"; c.lineWidth = 7; c.beginPath(); let x = -300 + (t * 997 % 300), y = -1420; c.moveTo(x, y);
      while (y < -500) { x += rnd(-60, 60); y += rnd(40, 90); c.lineTo(x, y); } c.stroke(); }
    c.restore();
    // ante del portone aperte a metà, con strisce di pericolo
    [-1, 1].forEach(s => { const x = s < 0 ? -1180 : 820; c.fillStyle = "#151925"; c.fillRect(x, -1420, 360, 1420);
      c.strokeStyle = "#0a0c12"; c.lineWidth = 8; for (let y = -1380; y < 0; y += 120) { c.beginPath(); c.moveTo(x, y); c.lineTo(x + 360, y); c.stroke(); }
      c.fillStyle = "rgba(255,150,80,.35)"; c.fillRect(s < 0 ? x + 352 : x, -1420, 8, 1420); });
    c.save(); c.beginPath(); c.rect(-830, -1470, 1660, 50); c.clip(); c.fillStyle = "#151515"; c.fillRect(-830, -1470, 1660, 50);
    c.fillStyle = "#e8c53a"; for (let i = -40; i < 40; i++) { c.beginPath(); c.moveTo(i * 60, -1470); c.lineTo(i * 60 + 30, -1470); c.lineTo(i * 60 - 20, -1420); c.lineTo(i * 60 - 50, -1420); c.fill(); } c.restore();
    // capriate del soffitto
    c.strokeStyle = "#07080d"; c.lineWidth = 30; c.beginPath();
    for (let x = -4000; x < 4000; x += 300) { c.moveTo(x, -2600); c.lineTo(x + 300, -2200); c.moveTo(x + 300, -2600); c.lineTo(x, -2200); }
    c.moveTo(-4000, -2200); c.lineTo(4000, -2200); c.moveTo(-4000, -2600); c.lineTo(4000, -2600); c.stroke();
    // file di luci al soffitto
    for (let x = -3600; x <= 3600; x += 400) { c.fillStyle = "rgba(255,240,215,.9)"; c.fillRect(x - 50, -2180, 100, 16);
      const g = c.createLinearGradient(0, -2170, 0, -300); g.addColorStop(0, "rgba(255,225,180,.14)"); g.addColorStop(1, "rgba(255,225,180,0)");
      c.fillStyle = g; c.beginPath(); c.moveTo(x - 50, -2170); c.lineTo(x + 50, -2170); c.lineTo(x + 380, -100); c.lineTo(x - 380, -100); c.closePath(); c.fill(); }
    // gru a ponte con gancio
    c.fillStyle = "#0a0c12"; c.fillRect(-3000, -1980, 6000, 60); c.fillStyle = "#e8c53a"; c.fillRect(-500, -1990, 360, 80);
    c.strokeStyle = "#0a0c12"; c.lineWidth = 8; c.beginPath(); c.moveTo(-320, -1910); c.lineTo(-320, -1560); c.stroke(); c.fillStyle = "#0a0c12"; c.fillRect(-350, -1570, 60, 50);
  }
  function towers(t, thrust, glowCol) {
    // torri di manutenzione ai lati del mecha, con passerelle su più piani e luci
    [-1, 1].forEach(s => { const x0 = s * 470, w = 340, xa = s < 0 ? x0 - w : x0;
      c.fillStyle = "#0b0d14";
      [xa, xa + w - 26].forEach(x => c.fillRect(x, -1500, 26, 1500));
      for (let y = -1400; y < 0; y += 330) {
        c.fillRect(xa, y, w, 26);                                          // piano della passerella
        c.fillStyle = "#e8c53a"; for (let i = 0; i < w; i += 40) c.fillRect(xa + i, y + 22, 20, 4); c.fillStyle = "#0b0d14";
        c.strokeStyle = "#0b0d14"; c.lineWidth = 7; c.beginPath(); c.moveTo(xa, y - 70); c.lineTo(xa + w, y - 70);
        for (let x = xa; x <= xa + w; x += 56) { c.moveTo(x, y - 70); c.lineTo(x, y); } c.moveTo(xa, y); c.lineTo(xa + w, y + 330); c.stroke();
        const lx = s < 0 ? xa + w - 30 : xa + 30;                          // lampada verso il mecha
        c.fillStyle = "rgba(255,235,200,.95)"; c.fillRect(lx - 8, y + 30, 16, 10);
        const lg = c.createRadialGradient(lx, y + 40, 2, lx, y + 40, 140); lg.addColorStop(0, "rgba(255,220,170,.35)"); lg.addColorStop(1, "rgba(255,220,170,0)");
        c.fillStyle = lg; c.fillRect(lx - 140, y - 100, 280, 280); c.fillStyle = "#0b0d14";
      }
      c.fillStyle = "rgba(255,140,70,.45)"; c.fillRect(s < 0 ? xa + w - 4 : xa, -1500, 4, 1500);          // controluce
      if (thrust > 0) { c.fillStyle = `rgba(${glowCol},${.35 * thrust})`; c.fillRect(s < 0 ? xa + w - 6 : xa, -1500, 6, 1500); }
    });
  }
  function floor(t, glowCol, glowAmt) {
    const g = c.createLinearGradient(0, 0, 0, 900); g.addColorStop(0, "#2a1f31"); g.addColorStop(.5, "#120f1a"); g.addColorStop(1, "#07070c");
    c.fillStyle = g; c.fillRect(-3200, 0, 6400, 1200);
    // riflesso del cielo sul pavimento bagnato (strisce verticali tremolanti)
    c.save(); c.globalCompositeOperation = "lighter";
    for (let x = -1200; x < 1200; x += 18) { const h = 140 + 260 * Math.abs(Math.sin(x * .013 + 2)), w = 8 + 6 * Math.sin(x * .07 + t * 4);
      const gg = c.createLinearGradient(0, 0, 0, h); gg.addColorStop(0, "rgba(255,140,80,.32)"); gg.addColorStop(1, "rgba(120,40,120,0)"); c.fillStyle = gg; c.fillRect(x, 0, w, h); }
    if (glowAmt > 0) { const rg = c.createRadialGradient(0, 30, 10, 0, 30, 900); rg.addColorStop(0, `rgba(${glowCol},${.35 * glowAmt})`); rg.addColorStop(1, `rgba(${glowCol},0)`);
      c.fillStyle = rg; c.fillRect(-1200, 0, 2400, 900); }
    c.restore();
    // segnaletica a terra in prospettiva
    c.strokeStyle = "rgba(232,197,58,.55)"; c.lineWidth = 10; c.beginPath();
    for (let i = -4; i <= 4; i++) { c.moveTo(i * 120, 0); c.lineTo(i * 520, 1100); } c.stroke();
    c.strokeStyle = "rgba(232,197,58,.35)"; c.beginPath(); c.moveTo(-1600, 260); c.lineTo(1600, 260); c.moveTo(-2400, 620); c.lineTo(2400, 620); c.stroke();
  }
  return { hangar, floor, towers };
}

/* ------------------------------------------------------------------ INTRO MECHA */
FX.mechaIntro = function ({ ctx = null, checks = [], title = "J.A.R.V.I.S.", subtitle = "" } = {}) {
  return new Promise(resolve => {
    const boot = document.getElementById("boot"), cv = document.getElementById("introCanvas");
    const c = cv.getContext("2d"), sfx = sound(ctx);
    const titleEl = document.getElementById("introTitle"), subEl = document.getElementById("introSub"), chkEl = document.getElementById("introChecks");
    titleEl.textContent = ""; subEl.textContent = ""; chkEl.innerHTML = ""; boot.classList.add("running");
    const off = document.createElement("canvas"), oc = off.getContext("2d");  // per lo split finale
    let W, H, dpr, done = false;
    const resize = () => { dpr = Math.min(devicePixelRatio || 1, 1.5); W = cv.width = Math.round(innerWidth * dpr); H = cv.height = Math.round(innerHeight * dpr); off.width = W; off.height = H; };
    resize(); addEventListener("resize", resize);
    const P = Painter(c), S = Scene(c), fired = {}, once = (k, f) => { if (!fired[k]) { fired[k] = 1; f(); } };
    const acc = FX.accent || [0, 229, 255], G = acc.join(",");
    const rain = Array.from({ length: 520 }, () => ({ x: Math.random(), y: Math.random(), l: rnd(.02, .07), v: rnd(1.4, 2.6), z: Math.random() }));
    const parts = [];   // scintille e vapore
    const ghosts = [];  // scie del dash
    const spark = (x, y, n, sp = 900, col = "255,200,120") => { for (let i = 0; i < n; i++) { const a = rnd(0, TAU); parts.push({ x, y, vx: Math.cos(a) * rnd(.2, 1) * sp, vy: Math.sin(a) * rnd(.2, 1) * sp - 200, life: rnd(.3, .8), age: 0, kind: "spark", col }); } };
    const steam = (x, y, n, dir = -1) => { for (let i = 0; i < n; i++) parts.push({ x: x + rnd(-25, 25), y, vx: rnd(-140, 140), vy: dir * rnd(60, 220), life: rnd(.7, 1.4), age: 0, kind: "steam", r: rnd(10, 26) }); };
    const t0 = performance.now(); let last = t0;
    sfx.rain(12.5);
    const skip = () => finish(true); boot.addEventListener("click", skip, { once: true });
    const keySkip = e => { if (["Escape", " ", "Enter"].includes(e.key)) finish(true); }; addEventListener("keydown", keySkip);
    function finish(sk) { if (done) return; done = true; removeEventListener("keydown", keySkip); removeEventListener("resize", resize);
      boot.classList.add("hide"); boot.classList.remove("running"); setTimeout(() => c.clearRect(0, 0, W, H), 1000); resolve(sk); }

    // pose chiave
    const BLADE_POSE = { legR: [.2, -.12], legL: [-.24, .16], armR: [.3, -.25], armL: [-.85, -.45], crouch: .18, headX: 5 };
    const CHARGE_POSE = { legR: [.34, -.38], legL: [-.36, .42], armR: [.7, -1.1], armL: [-1.45, -.7], crouch: .55, headX: 9 };

    function frame(now) {
      if (done) return;
      const t = window.__introTime != null ? window.__introTime : (now - t0) / 1000, dt = Math.min(.05, (now - last) / 1000); last = now;  // __introTime: solo per i test
      c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = "source-over"; c.globalAlpha = 1;
      c.fillStyle = "#000"; c.fillRect(0, 0, W, H);

      // ---------- regia: camera, pose, effetti in base al tempo
      let cam = { x: 0, y: -520, z: 1, rot: 0 }, persp = 0, turn = 0, pose = POSE_IDLE, mx = 0, ms = 1, lean = 0;
      let visor = 0, vents = .15, thrust = 0, bladeLen = 0, shake = 0, flash = 0, whip = 0, speed = 0, invert = false, dark = 1;
      if (t < .6) dark = t / .6 * .25;
      if (t < 3.6) {                                   // 1) carrellata dal basso
        const p = eIO(seg(t, .4, 3.6)); cam = { x: lerp(0, -10, p), y: lerp(-560, -900, p), z: lerp(.82, 1.75, p), rot: lerp(.02, 0, p) }; persp = lerp(.0006, .00032, p);
        dark = Math.min(1, t / .8);
        once("thunder", () => sfx.thunder()); if (t > 1.25 && t < 1.45) flash = 1 - seg(t, 1.25, 1.45); if (t > 2.6 && t < 2.72) flash = .7;
        once("servo1", () => sfx.servo(2.2));
      } else if (t < 4.5) {                            // 2) primissimo piano, accensione
        const p = eOut(seg(t, 3.6, 4.5)); cam = { x: lerp(-30, 10, p), y: lerp(-950, -975, p), z: lerp(3.0, 3.35, p), rot: 0 }; persp = .00018;
        visor = eOut(seg(t, 3.85, 4.05)) * (t < 4.05 ? (Math.random() > .4 ? 1 : .2) : 1); vents = .15 + .85 * seg(t, 3.9, 4.3);
        once("power", () => sfx.powerUp()); once("hiss", () => { sfx.hiss(.25); }); if (t > 3.95) once("steam1", () => { steam(-70, -970, 26); steam(70, -970, 26); steam(-200, -930, 14); steam(200, -930, 14); });
        if (t > 3.88 && t < 4.0) flash = .5;
      } else if (t < 4.95) {                           // whip-pan
        whip = seg(t, 4.5, 4.95); const w1 = eIn(seg(whip, 0, .5)), w2 = 1 - eOut(seg(whip, .5, 1));
        if (whip < .5) { cam = { x: w1 * 2600, y: -935, z: 3.35 - w1 * 1.5, rot: w1 * .05 }; persp = .00018; visor = 1; vents = 1; }
        else { cam = { x: 160 - w2 * 2600, y: -860, z: .82, rot: -w2 * .05 }; turn = .35; visor = 1; vents = 1; }
        once("whoosh1", () => sfx.whoosh(0, .45));
      } else if (t < 6.8) {                            // 3) tre quarti, propulsori
        const p = eIO(seg(t, 4.95, 6.8)); cam = { x: lerp(160, 140, p), y: lerp(-860, -880, p), z: lerp(.82, .9, p), rot: 0 }; turn = .35; visor = 1; vents = 1;
        thrust = eOut(seg(t, 5.35, 5.7)); pose = mixPose(POSE_IDLE, BLADE_POSE, eIO(seg(t, 5.5, 6.3)) * .35);
        if (t > 5.35) { once("ignite", () => { sfx.ignite(); }); shake = (1 - seg(t, 5.35, 6.0)) * 22; }
        if (t > 5.3 && t < 5.42) flash = .35;
      } else if (t < 8.0) {                            // 4) lama al plasma
        const p = eIO(seg(t, 6.8, 8)); cam = { x: lerp(140, 280, p), y: lerp(-880, -700, p), z: lerp(.9, 1.15, p), rot: lerp(0, -.035, p) }; turn = .35; visor = 1; vents = 1; thrust = .85;
        pose = mixPose(POSE_IDLE, BLADE_POSE, .35 + .65 * eIO(seg(t, 6.8, 7.25)));
        bladeLen = eOut(seg(t, 7.28, 7.6)); once("servo2", () => sfx.servo()); if (t > 7.28) once("blade", () => sfx.blade());
        if (t > 7.28 && t < 7.4) flash = .45; shake = t > 7.28 ? (1 - seg(t, 7.28, 7.7)) * 10 : 0;
      } else if (t < 9.2) {                            // 5) carica e SCATTO verso la camera
        const pc = eIO(seg(t, 8.0, 8.35)), pd = eIn(seg(t, 8.35, 9.15));
        turn = .35 * (1 - pd); visor = 1; vents = 1; thrust = 1 + pd * .8; bladeLen = 1;
        pose = mixPose(BLADE_POSE, CHARGE_POSE, Math.max(pc, pd)); lean = lerp(-.05 * pc, .22, pd);
        ms = 1 + pd * 2.2; mx = pd * 120;
        cam = { x: lerp(280, 220, pc) + mx * .6, y: lerp(-700, -680, pc) * (1 - pd) + (-860 * ms + 120) * pd, z: lerp(1.15, 1.05, pc) / (1 + pd * (ms - 1) * .62), rot: lerp(-.035, .04, pd) };
        speed = pd; shake = pc * 6 + pd * 28;
        once("charge", () => sfx.charge()); if (t > 8.35) once("dash", () => sfx.whoosh(0, .7));
        if (pd > 0 && Math.random() < .7) ghosts.push({ ms, mx, lean, pose, life: .25, age: 0 });
      } else if (t < 9.35) {                           // impact frame
        invert = true; shake = 40; ms = 3.2; mx = 120; lean = .22; pose = CHARGE_POSE; visor = 1; vents = 1; thrust = 1.8; bladeLen = 1;
        cam = { x: 200, y: -860 * 3.2 + 160, z: .62, rot: .05 }; once("boom", () => { sfx.boom(); spark(0, -300, 80, 2200, "255,255,255"); });
      }

      // ---------- disegno della scena (tutte le inquadrature fino al fendente)
      if (t < 9.35) {
        const baseK = H / 1150, k = cam.z * baseK, sx = (Math.random() - .5) * shake * dpr, sy = (Math.random() - .5) * shake * dpr;
        c.setTransform(1, 0, 0, 1, 0, 0); c.translate(W / 2 + sx, H / 2 + sy); c.rotate(cam.rot); c.scale(k, k); c.translate(-cam.x, -cam.y);
        P.st.k = k / dpr * 1.0;
        // sfondo con parallasse
        c.save(); c.translate(cam.x * .55, cam.y * .35); S.hangar(t, flash, G, thrust); c.restore();
        c.save(); c.translate(cam.x * .2, cam.y * .12); S.towers(t, thrust, G); c.restore();
        S.floor(t, G, thrust * .8 + bladeLen * .4);
        // luce di contorno: calda dal portone, fredda quando si accendono i propulsori
        Object.assign(P.st, { persp, turn, mx, my: 0, ms, lean, light: [1.25, -1.05], mode: "full", alpha: 1,
          rim: `rgba(255,${150 - thrust * 40},${80 + thrust * 120},${.75})`, rim2: thrust > .2 ? `rgba(${G},${Math.min(.7, thrust * .5)})` : "" });
        const fx = { visor, vents, thrust, blade: bladeLen, glow: G, t };
        // riflesso sul pavimento bagnato
        if (t < 8.6) { c.save(); c.globalAlpha = .22; P.st.flip = true; drawMecha(P, pose, fx); P.st.flip = false; c.restore();
          c.fillStyle = "rgba(10,8,18,.35)"; for (let y = 6; y < 700; y += 14) c.fillRect(-1500, y, 3000, 5); }
        // scie (afterimage) del dash
        for (let i = ghosts.length - 1; i >= 0; i--) { const gh = ghosts[i]; gh.age += dt; if (gh.age > gh.life) { ghosts.splice(i, 1); continue; }
          Object.assign(P.st, { mode: "ghost", ghost: `rgba(${G},${.28 * (1 - gh.age / gh.life)})`, ms: gh.ms, mx: gh.mx - 40, lean: gh.lean });
          drawMecha(P, gh.pose, fx); }
        Object.assign(P.st, { mode: "full", ms, mx, lean });
        // fiamme dei propulsori (dietro al mecha)
        const rig = makeRig(pose);
        if (thrust > 0) { c.save();
          [[-1, rig.shR], [1, rig.shL]].forEach(([s, sh]) => {
            const base = [sh[0] - s * 70, sh[1] - 10], aa = s * .62, ca = Math.cos(aa), sa = Math.sin(aa);
            const loc = (x, y) => P.W(base[0] + x * ca - y * sa, base[1] + x * sa + y * ca);
            const tip = loc(10 * s, -300), dirA = Math.atan2(tip[1] - loc(10 * s, -100)[1], tip[0] - loc(10 * s, -100)[0]) - Math.PI / 2;
            flame(c, tip[0], tip[1], dirA, (520 + speed * 700) * Math.min(1.6, thrust) * ms, 46 * ms * Math.min(1, thrust), G, k, t + s);
            const t2 = loc(10 * s, -230); flame(c, t2[0], t2[1], dirA + s * .25, 300 * Math.min(1.6, thrust) * ms, 30 * ms * Math.min(1, thrust), G, k, t); });
          // luce dei propulsori sulla scena
          const cg = P.W(0, -900), amb = c.createRadialGradient(cg[0], cg[1], 50, cg[0], cg[1], 1400 * ms);
          amb.addColorStop(0, `rgba(${G},${.28 * Math.min(1, thrust)})`); amb.addColorStop(1, `rgba(${G},0)`);
          c.globalCompositeOperation = "lighter"; c.fillStyle = amb; c.fillRect(cg[0] - 1600 * ms, cg[1] - 1600 * ms, 3200 * ms, 3200 * ms); c.globalCompositeOperation = "source-over";
          c.restore(); }
        const r = drawMecha(P, pose, fx);
        // sfiati dalle prese sulle spalle
        if (thrust > 0) [[-1, r.shR], [1, r.shL]].forEach(([s, sh]) => { const q = P.W(sh[0] + s * 60, sh[1] - 70);
          flame(c, q[0], q[1], Math.PI + s * .25, 120 * thrust * ms, 18 * ms, G, k, t + s); });
        // lama al plasma dalla mano sinistra del mecha
        if (bladeLen > 0) { const dx = r.haL[0] - r.elL[0], dy = r.haL[1] - r.elL[1], dl = Math.hypot(dx, dy);
          const h = P.W(r.haL[0] + dx / dl * 40, r.haL[1] + dy / dl * 40), e = P.W(r.haL[0] + dx / dl * 400, r.haL[1] + dy / dl * 400);
          const a = Math.atan2(e[1] - h[1], e[0] - h[0]) - Math.PI / 2; blade(c, h[0], h[1], a, 820 * ms * bladeLen, G, k, t);
          if (Math.random() < .5) spark(h[0], h[1], 2, 500, G); }
        // scintille dai piedi durante lo scatto
        if (speed > .1) { const f1 = P.W(r.ankR[0], r.ankR[1] + 70), f2 = P.W(r.ankL[0], r.ankL[1] + 70); spark(f1[0], f1[1], 3, 1300); spark(f2[0], f2[1], 3, 1300); }
        // particelle
        for (let i = parts.length - 1; i >= 0; i--) { const p = parts[i]; p.age += dt; if (p.age > p.life) { parts.splice(i, 1); continue; }
          p.x += p.vx * dt; p.y += p.vy * dt; const a = 1 - p.age / p.life;
          if (p.kind === "spark") { p.vy += 1600 * dt; c.globalCompositeOperation = "lighter"; c.strokeStyle = `rgba(${p.col},${a})`; c.lineWidth = 3 / P.st.k;
            c.beginPath(); c.moveTo(p.x, p.y); c.lineTo(p.x - p.vx * .025, p.y - p.vy * .025); c.stroke(); }
          else { c.globalCompositeOperation = "source-over"; const rr = p.r * (1 + p.age * 2.2);
            const sg = c.createRadialGradient(p.x, p.y, 0, p.x, p.y, rr); sg.addColorStop(0, `rgba(215,220,235,${a * .22})`); sg.addColorStop(1, "rgba(215,220,235,0)");
            c.fillStyle = sg; c.beginPath(); c.arc(p.x, p.y, rr, 0, TAU); c.fill(); } }
        c.globalCompositeOperation = "source-over";

        // ---------- effetti in coordinate di schermo
        c.setTransform(1, 0, 0, 1, 0, 0);
        // pioggia (due strati), inclinata
        c.globalCompositeOperation = "lighter";
        rain.forEach(d => { d.y += d.v * dt * (whip ? .3 : 1); d.x += d.v * dt * .12; if (d.y > 1.05) { d.y = -.05; d.x = Math.random(); } if (d.x > 1.02) d.x -= 1.04;
          const len = d.l * H * (whip ? .3 : 1) * (.6 + d.z), x = d.x * W, y = d.y * H;
          c.strokeStyle = `rgba(200,215,255,${.08 + d.z * .22})`; c.lineWidth = (.6 + d.z * 1.6) * dpr; c.beginPath(); c.moveTo(x, y); c.lineTo(x + whip * 260 * dpr + len * .12, y + len); c.stroke(); });
        c.globalCompositeOperation = "source-over";
        // sfocatura di movimento del whip-pan
        if (whip > 0) { const b = Math.sin(whip * Math.PI); c.globalAlpha = .35;
          for (let i = 1; i <= 6; i++) c.drawImage(cv, -i * 28 * b * dpr, 0); c.globalAlpha = 1;
          c.fillStyle = `rgba(255,255,255,${b * .12})`; for (let i = 0; i < 60; i++) c.fillRect(0, Math.random() * H, W, rnd(1, 3) * dpr); }
        // linee di velocità anime
        if (speed > .05) { c.save(); c.translate(W * .55, H * .42); c.globalCompositeOperation = "lighter";
          for (let i = 0; i < 90 * speed; i++) { const a = rnd(0, TAU), r0 = rnd(.18, .4) * W, r1 = r0 + rnd(.3, .7) * W;
            c.strokeStyle = Math.random() < .2 ? `rgba(${G},${.5 * speed})` : `rgba(255,255,255,${.35 * speed})`; c.lineWidth = rnd(1, 4) * dpr;
            c.beginPath(); c.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); c.lineTo(Math.cos(a) * r1, Math.sin(a) * r1); c.stroke(); } c.restore(); }
        // lampi bianchi
        if (flash > 0) { c.fillStyle = `rgba(255,255,255,${flash * .5})`; c.fillRect(0, 0, W, H); }
        // vignetta e barre cinema
        const vg = c.createRadialGradient(W / 2, H / 2, H * .35, W / 2, H / 2, H * .95); vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, "rgba(0,0,0,.7)");
        c.fillStyle = vg; c.fillRect(0, 0, W, H);
        // IMPACT FRAME: colori invertiti e desaturati, linee a china
        if (invert) { c.globalCompositeOperation = "difference"; c.fillStyle = "#fff"; c.fillRect(0, 0, W, H);
          c.globalCompositeOperation = "saturation"; c.fillStyle = "#808080"; c.fillRect(0, 0, W, H); c.globalCompositeOperation = "source-over";
          c.save(); c.translate(W * .55, H * .45); c.strokeStyle = "#000"; for (let i = 0; i < 70; i++) { const a = rnd(0, TAU), r0 = rnd(.15, .3) * W;
            c.lineWidth = rnd(2, 9) * dpr; c.beginPath(); c.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); c.lineTo(Math.cos(a) * W, Math.sin(a) * W); c.stroke(); } c.restore(); }
        if (dark < 1) { c.fillStyle = `rgba(0,0,0,${1 - dark})`; c.fillRect(0, 0, W, H); }
        // salvo l'ultimo fotogramma per il fendente
        if (t > 9.15) { oc.setTransform(1, 0, 0, 1, 0, 0); oc.drawImage(cv, 0, 0); }
      }

      // ---------- 6) FENDENTE e schermo diviso in due
      if (t >= 9.35) {
        const p = seg(t, 9.35, 9.6), sp = eOut(seg(t, 9.6, 10.3));
        once("slash", () => sfx.slash());
        // la linea del taglio va dall'alto a destra al basso a sinistra
        const ax = W * 1.05, ay = -H * .05, bx = -W * .05, by = H * 1.05, nx = (by - ay), ny = -(bx - ax), nl = Math.hypot(nx, ny), ux = nx / nl, uy = ny / nl;
        const sepa = sp * H * .7;
        [[1], [-1]].forEach(([s]) => { c.save(); c.beginPath();
          if (s > 0) { c.moveTo(ax, ay); c.lineTo(bx, by); c.lineTo(W * 2, H * 2); c.lineTo(W * 2, -H); }
          else { c.moveTo(ax, ay); c.lineTo(bx, by); c.lineTo(-W, H * 2); c.lineTo(-W, -H); }
          c.closePath(); c.translate(ux * sepa * s, uy * sepa * s); c.clip(); c.globalAlpha = 1 - sp * .6; c.drawImage(off, 0, 0); c.restore(); });
        // la lama di luce
        const cx = lerp(ax, bx, p), cy = lerp(ay, by, p); c.globalCompositeOperation = "lighter"; c.lineCap = "round";
        [[60, `rgba(${G},.18)`], [26, `rgba(${G},.6)`], [9, "rgba(255,255,255,1)"]].forEach(([w, col]) => {
          c.lineWidth = w * dpr * (1 - sp * .7); c.strokeStyle = col; c.beginPath(); c.moveTo(ax, ay); c.lineTo(cx, cy); c.stroke(); });
        if (p < 1) spark(cx, cy, 0);
        c.globalCompositeOperation = "source-over";
        if (t > 9.35 && t < 9.45) { c.fillStyle = "rgba(255,255,255,.6)"; c.fillRect(0, 0, W, H); }
      }
      // ---------- 7) TITOLO e controlli di sistema
      if (t >= 10.1) {
        once("title", () => { boot.classList.add("titled"); sfx.chord(); });
        const tp = clamp((t - 10.1) / .8, 0, 1), n = Math.floor(tp * title.length), glyphs = "▓▒░<>/\\|#%&@$01";
        let s = ""; for (let i = 0; i < title.length; i++) s += i < n || title[i] === "." ? title[i] : (i < n + 3 ? glyphs[Math.floor(Math.random() * glyphs.length)] : " ");
        if (titleEl.textContent !== s) { titleEl.textContent = s; if (n > (fired.n || 0)) { fired.n = n; sfx.tick(900 + n * 70); } }
        if (tp >= 1) subEl.textContent = subtitle.slice(0, Math.floor(seg(t, 10.9, 11.5) * subtitle.length));
        const per = 1.2 / Math.max(1, checks.length);
        checks.forEach((ch, i) => { if (t >= 11 + i * per) once("chk" + i, () => { const d = document.createElement("div");
          d.innerHTML = `<span class="ok">${ch.ok === false ? "✗" : "✓"}</span> ${ch.label}`; if (ch.ok === false) d.classList.add("bad"); chkEl.appendChild(d); sfx.tick(ch.ok === false ? 300 : 1900); }); });
      }
      if (t >= 12.7) return finish(false);
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
};
})();
