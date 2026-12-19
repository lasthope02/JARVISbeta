/* J.A.R.V.I.S. — Intro OLOGRAFICA: HUD futuristico su nero ossidiana, nucleo energetico 3D al centro,
   pannelli olografici in vetro tutt'intorno, impulso di energia ogni 4 secondi. Disegnata in tempo reale (60fps).

   SCALETTA (secondi)
   0.0–1.2   Nero ossidiana. Una scanline laser attraversa lo schermo, nasce la scintilla del nucleo.
   1.2–3.4   Il nucleo si assembla: la mesh geodetica si disegna, gli anelli giroscopici entrano e prendono velocità,
             i nodi della rete compaiono, i pannelli olografici si materializzano con un tremolio.
   4.0       IMPULSO 1 — onda d'energia dal nucleo: i nodi si accendono, i pannelli fanno una lettura dati rapida.
   4.0–8.0   Rotazione continua con parallasse 3D, telemetria viva, forma d'onda che reagisce al suono.
   8.0       IMPULSO 2.
   9.0–11.6  Titolo J.A.R.V.I.S. e controlli di sistema reali.
   12.0      IMPULSO 3 (finale, più forte) — lampo, poi l'intro si dissolve nell'interfaccia. */
(() => {
"use strict";
const FX = window.FX = window.FX || {};
const TAU = Math.PI * 2, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t;
const seg = (t, a, b) => clamp((t - a) / (b - a), 0, 1), eOut = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const eIO = t => { t = clamp(t, 0, 1); return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
function seeded(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const R = seeded(2026);
const PULSES = [4, 8, 12];
const MONO = '"Share Tech Mono", "Consolas", "Courier New", monospace', HEAD = 'Orbitron, "Share Tech Mono", monospace';

/* ------------------------------------------------------------ geometria 3D */
function rotate(p, ax, ay, az) {
  let [x, y, z] = p, c, s;
  c = Math.cos(ay); s = Math.sin(ay); [x, z] = [x * c + z * s, -x * s + z * c];
  c = Math.cos(ax); s = Math.sin(ax); [y, z] = [y * c - z * s, y * s + z * c];
  c = Math.cos(az); s = Math.sin(az); [x, y] = [x * c - y * s, x * s + y * c];
  return [x, y, z];
}
function geodesic() {  // icosaedro suddiviso una volta: 42 vertici, 120 spigoli
  const p = (1 + Math.sqrt(5)) / 2, n = v => { const l = Math.hypot(...v); return v.map(c => c / l); };
  let V = [[-1, p, 0], [1, p, 0], [-1, -p, 0], [1, -p, 0], [0, -1, p], [0, 1, p], [0, -1, -p], [0, 1, -p], [p, 0, -1], [p, 0, 1], [-p, 0, -1], [-p, 0, 1]].map(n);
  let F = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]];
  const cache = {}, mid = (a, b) => { const k = a < b ? a + "_" + b : b + "_" + a; if (cache[k] != null) return cache[k];
    V.push(n(V[a].map((c, i) => (c + V[b][i]) / 2))); return cache[k] = V.length - 1; };
  const F2 = []; F.forEach(([a, b, c]) => { const ab = mid(a, b), bc = mid(b, c), ca = mid(c, a); F2.push([a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]); });
  const E = new Set(); F2.forEach(([a, b, c]) => [[a, b], [b, c], [c, a]].forEach(([i, j]) => E.add(i < j ? i + "," + j : j + "," + i)));
  return { V, E: [...E].map(e => e.split(",").map(Number)) };
}
const GEO = geodesic();
const OCTA = { V: [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], E: [[0, 2], [0, 3], [0, 4], [0, 5], [1, 2], [1, 3], [1, 4], [1, 5], [2, 4], [2, 5], [3, 4], [3, 5]] };

/* ------------------------------------------------------------ suono */
function sound(ctx) {
  const nul = new Proxy({}, { get: () => () => {} });
  if (!ctx) return { sfx: nul, analyser: null };
  const out = ctx.createGain(); out.gain.value = .8; const comp = ctx.createDynamicsCompressor(); const an = ctx.createAnalyser(); an.fftSize = 1024;
  comp.connect(out); out.connect(an); an.connect(ctx.destination);
  const nb = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate); { const d = nb.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
  const T = () => ctx.currentTime;
  const env = (g, t, a, p, d) => { g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(p, t + a); g.gain.exponentialRampToValueAtTime(.0001, t + a + d); };
  const osc = (type, f1, f2, t, a, p, d, det = 0) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.detune.value = det; o.frequency.setValueAtTime(f1, t);
    if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + a + d); env(g, t, a, p, d); o.connect(g); g.connect(comp); o.start(t); o.stop(t + a + d + .1); return o; };
  const noise = (type, f, q, t, a, p, d) => { const s = ctx.createBufferSource(), fl = ctx.createBiquadFilter(), g = ctx.createGain(); s.buffer = nb; s.loop = true;
    fl.type = type; fl.frequency.value = f; fl.Q.value = q; env(g, t, a, p, d); s.connect(fl); fl.connect(g); g.connect(comp); s.start(t); s.stop(t + a + d + .1); return fl; };
  const sfx = {
    drone(d) { const t = T(), f = ctx.createBiquadFilter(), g = ctx.createGain(); f.type = "lowpass"; f.frequency.setValueAtTime(220, t); f.frequency.linearRampToValueAtTime(900, t + d * .8);
      g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.07, t + 2.5); g.gain.setValueAtTime(.07, t + d - 1.2); g.gain.exponentialRampToValueAtTime(.0001, t + d);
      [55, 55.4, 82.4, 110.3].forEach((fr, i) => { const o = ctx.createOscillator(); o.type = i < 2 ? "sawtooth" : "triangle"; o.frequency.value = fr; o.connect(f); o.start(t); o.stop(t + d + .1); });
      f.connect(g); g.connect(comp); },
    sweep() { const t = T(); const fl = noise("bandpass", 300, 6, t, .5, .12, .6); fl.frequency.exponentialRampToValueAtTime(7000, t + 1); osc("sine", 1800, 3600, t + .2, .01, .04, .5); },
    tick(f = 2200, v = .035) { osc("square", f, 0, T(), .001, v, .025); },
    chatter(n = 14, span = .7) { for (let i = 0; i < n; i++) osc("square", 1600 + Math.random() * 2600, 0, T() + Math.random() * span, .001, .02, .02); },
    pulse(big) { const t = T(); osc("sine", big ? 110 : 90, 32, t, .005, big ? .9 : .6, 1.1); noise("lowpass", 1800, .6, t, .01, big ? .35 : .2, .9);
      const fl = noise("bandpass", 600, 2, t, .05, .12, 1); fl.frequency.exponentialRampToValueAtTime(5000, t + .9);
      [880, 1318.5, 1760].forEach((fr, i) => osc("sine", fr, 0, t + .04 + i * .05, .01, .04, 1.2)); },
    chord() { const t = T(); [110, 164.8, 220, 277.2, 329.6, 440, 659.3].forEach((f, i) => osc(i % 2 ? "triangle" : "sine", f, 0, t + i * .04, .12, .055, 3.2, (Math.random() - .5) * 8)); },
  };
  return { sfx, analyser: an };
}

/* ------------------------------------------------------------ INTRO */
FX.holoIntro = function ({ ctx = null, checks = [], title = "J.A.R.V.I.S.", subtitle = "" } = {}) {
  return new Promise(resolve => {
    const boot = document.getElementById("boot"), cv = document.getElementById("introCanvas"), c = cv.getContext("2d");
    const titleEl = document.getElementById("introTitle"), subEl = document.getElementById("introSub"), chkEl = document.getElementById("introChecks");
    titleEl.textContent = ""; subEl.textContent = ""; chkEl.innerHTML = ""; boot.classList.add("running", "holo");
    const { sfx, analyser } = sound(ctx);
    const acc = FX.accent || [0, 229, 255], CY = acc.join(","), ICE = "184,236,255", AMB = "255,181,71";
    const bloom = document.createElement("canvas"), bc = bloom.getContext("2d");
    const scan = document.createElement("canvas");
    let W, H, dpr, S, cx, cy, done = false, t0 = performance.now(), last = t0;
    function resize() {
      dpr = Math.min(devicePixelRatio || 1, 1.5); W = cv.width = Math.round(innerWidth * dpr); H = cv.height = Math.round(innerHeight * dpr);
      S = Math.min(W, H) * .2; cx = W / 2; cy = H * .44; bloom.width = Math.ceil(W / 4); bloom.height = Math.ceil(H / 4);
      scan.width = 4; scan.height = Math.round(3 * dpr); const sc = scan.getContext("2d"); sc.fillStyle = "rgba(0,0,0,0)"; sc.clearRect(0, 0, 4, scan.height);
      sc.fillStyle = `rgba(${CY},.045)`; sc.fillRect(0, 0, 4, Math.max(1, Math.round(dpr)));
    }
    resize(); addEventListener("resize", resize);
    sfx.drone(13.6);

    // anelli giroscopici: raggio, inclinazioni, velocità (alcuni in senso contrario), colore
    const RINGS = [
      { r: 1.18, ax: 1.25, ay: .2, sp: .55, col: CY, w: 2.2, dash: [14, 5], ticks: 72 },
      { r: 1.34, ax: .35, ay: 1.1, sp: -.42, col: ICE, w: 1.4, dash: [3, 4], ticks: 0 },
      { r: 1.5, ax: 1.9, ay: -.7, sp: .3, col: AMB, w: 1.8, dash: [40, 10, 4, 10], ticks: 36 },
      { r: 1.02, ax: -.6, ay: .9, sp: -.8, col: CY, w: 3.4, dash: [60, 26], ticks: 0 },
      { r: 1.66, ax: .9, ay: 2.4, sp: -.2, col: ICE, w: 1, dash: [], ticks: 120 },
    ];
    const PARTS = Array.from({ length: 340 }, () => ({ r: lerp(.28, 1.45, R() ** .7), ax: R() * TAU, ay: R() * TAU, u: R() * TAU, sp: (R() - .5) * 1.6, s: R() * 1.8 + .6, amber: R() < .08 }));
    const NODES = Array.from({ length: 46 }, () => { const a = R() * TAU, b = Math.acos(R() * 2 - 1), d = lerp(1.9, 3.2, R());
      return { p: [Math.sin(b) * Math.cos(a) * d, Math.cos(b) * d * .62, Math.sin(b) * Math.sin(a) * d], d, lit: 0, born: lerp(1.6, 3.4, R()) }; });
    const LINKS = []; NODES.forEach((n, i) => { const near = NODES.map((m, j) => [j, Math.hypot(...n.p.map((v, k) => v - m.p[k]))]).filter(([j]) => j !== i).sort((a, b) => a[1] - b[1]).slice(0, 2);
      near.forEach(([j]) => { if (!LINKS.some(([a, b]) => (a === j && b === i))) LINKS.push([i, j]); }); });

    // pannelli olografici (posizioni relative allo schermo)
    const sess = (Math.random() * 0xffff | 0).toString(16).toUpperCase().padStart(4, "0") + "-" + (Math.random() * 0xffff | 0).toString(16).toUpperCase().padStart(4, "0");
    const PANELS = [
      { id: "tele", x: .035, y: .13, w: .2, h: .27, side: -1, title: "TELEMETRIA", born: 1.6 },
      { id: "wave", x: .035, y: .44, w: .2, h: .22, side: -1, title: "ANALISI AUDIO", born: 2.0 },
      { id: "diag", x: .765, y: .13, w: .2, h: .27, side: 1, title: "DIAGNOSTICA", born: 1.8 },
      { id: "orbit", x: .765, y: .44, w: .2, h: .22, side: 1, title: "COORDINATE ORBITALI", born: 2.2 },
      { id: "top", x: .33, y: .035, w: .34, h: .06, side: 0, title: "", born: 1.3 },
      { id: "log", x: .3, y: .855, w: .4, h: .11, side: 0, title: "FLUSSO DATI", born: 2.6 },
    ];
    const tele = [["CPU NUCLEO", 23.4, "%", 1], ["MEMORIA", 7.8, " GB", 1], ["RETE ↓", 128, " MB/s", 0], ["TEMP CORE", 41.2, " °C", 1], ["LATENZA", 12, " ms", 0], ["FLUSSO ENERGIA", 3.42, " GW", 2]];
    const diag = [["NUCLEO", .92], ["RETE NEURALE", .86], ["SINTESI VOCALE", .78], ["SENSORI", .95], ["SCUDI", .64]];
    const diagV = diag.map(() => 0);
    const logLines = []; const HEX = "0123456789ABCDEF";
    const hex = n => Array.from({ length: n }, () => HEX[Math.random() * 16 | 0]).join("");
    const LOGMSG = ["SYNC NODE 0x", "HANDSHAKE ", "CALIBRA GIROSCOPIO ", "MESH GEODETICA ", "BUFFER AUDIO ", "MATRICE NEURALE ", "LINK SATELLITE ", "VERIFICA FIRMA "];
    const pushLog = () => { logLines.push(`> ${LOGMSG[Math.random() * LOGMSG.length | 0]}${hex(4)} ${".".repeat(4 + (Math.random() * 6 | 0))} ${Math.random() < .9 ? "OK" : "RETRY"}`); if (logLines.length > 30) logLines.shift(); };
    let lastPulse = -10, readout = 0, nextLog = 0, sparkline = Array.from({ length: 60 }, () => Math.random());
    const fired = {}, once = (k, f) => { if (!fired[k]) { fired[k] = 1; f(); } };
    const skip = () => finish(true); boot.addEventListener("click", skip, { once: true });
    const keySkip = e => { if (["Escape", " ", "Enter"].includes(e.key)) finish(true); }; addEventListener("keydown", keySkip);
    function finish(sk) { if (done) return; done = true; removeEventListener("keydown", keySkip); removeEventListener("resize", resize);
      boot.classList.add("hide"); boot.classList.remove("running"); setTimeout(() => { boot.classList.remove("holo"); c.clearRect(0, 0, W, H); }, 1000); resolve(sk); }

    const proj = (p, cam) => { const q = rotate(p, cam.ax, cam.ay, cam.az), z = q[2] + 4.2, f = 3.4 / z; return [cx + q[0] * f * S * cam.zoom, cy + q[1] * f * S * cam.zoom, q[2], f]; };
    const dAlpha = z => clamp(.25 + .75 * (1 - (z + 1.7) / 3.4), .12, 1);

    // ---------------- pannello in vetro (glassmorphism) con angoli, intestazione e scanline interna
    function panel(P, t, alpha, draw) {
      const x = P.x * W, y = P.y * H + Math.sin(t * 1.3 + P.x * 9) * 3 * dpr, w = P.w * W, h = P.h * H;
      c.save(); c.globalAlpha = alpha;
      c.translate(x + w / 2, y + h / 2); c.transform(1, P.side * .045, 0, 1, 0, 0); c.translate(-w / 2, -h / 2);   // leggera prospettiva verso il centro
      const gg = c.createLinearGradient(0, 0, w, h); gg.addColorStop(0, "rgba(40,90,120,.16)"); gg.addColorStop(1, "rgba(5,20,30,.30)");
      c.fillStyle = gg; c.fillRect(0, 0, w, h);
      c.strokeStyle = `rgba(${CY},.35)`; c.lineWidth = 1 * dpr; c.strokeRect(.5, .5, w - 1, h - 1);
      c.strokeStyle = `rgba(${CY},.95)`; c.lineWidth = 2 * dpr; const k = 12 * dpr;                                                 // angoli
      [[0, 0, 1, 1], [w, 0, -1, 1], [0, h, 1, -1], [w, h, -1, -1]].forEach(([px, py, sx, sy]) => { c.beginPath(); c.moveTo(px, py + sy * k); c.lineTo(px, py); c.lineTo(px + sx * k, py); c.stroke(); });
      c.fillStyle = "rgba(255,255,255,.06)"; c.fillRect(0, 0, w, 1.5 * dpr);                                                         // riflesso del vetro
      if (P.title) { c.fillStyle = `rgba(${CY},.95)`; c.font = `700 ${10.5 * dpr}px ${HEAD}`; c.textBaseline = "top"; c.fillText(spaced(P.title), 12 * dpr, 10 * dpr);
        c.fillStyle = `rgba(${CY},.5)`; c.fillRect(12 * dpr, 27 * dpr, w - 24 * dpr, 1 * dpr);
        c.fillStyle = `rgba(${AMB},.9)`; c.fillRect(w - 26 * dpr, 11 * dpr, 6 * dpr, 6 * dpr); }
      c.save(); c.beginPath(); c.rect(0, 0, w, h); c.clip();
      const sy = ((t * .35 + P.x) % 1) * (h + 60 * dpr) - 30 * dpr; const sg = c.createLinearGradient(0, sy - 30 * dpr, 0, sy + 2);
      sg.addColorStop(0, `rgba(${CY},0)`); sg.addColorStop(1, `rgba(${CY},.12)`); c.fillStyle = sg; c.fillRect(0, sy - 30 * dpr, w, 32 * dpr);
      draw(w, h); c.restore(); c.restore();
    }
    const spaced = s => s.split("").join(String.fromCharCode(8202));
    const scramble = (txt, amt) => amt <= 0 ? txt : txt.replace(/[0-9A-F]/g, ch => Math.random() < amt ? HEX[Math.random() * 16 | 0] : ch);

    function frame(now) {
      if (done) return;
      const t = window.__introTime != null ? window.__introTime : (now - t0) / 1000, dt = Math.min(.05, (now - last) / 1000); last = now;
      // impulso ogni 4 secondi
      PULSES.forEach((p, i) => { if (t >= p) once("pulse" + i, () => { lastPulse = p; readout = 1; sfx.pulse(i === PULSES.length - 1); sfx.chatter(18, .7); for (let k = 0; k < 6; k++) pushLog(); }); });
      const pt = t - lastPulse, waveR = pt >= 0 && pt < 1.6 ? eOut(pt / 1.6) * 3.6 : -1, pulseGlow = pt >= 0 && pt < 1 ? 1 - pt : 0;
      readout = Math.max(0, readout - dt * 1.6);
      const build = eIO(seg(t, 1.1, 3.4)), intro = seg(t, 0, 1.2), endF = seg(t, 12.2, 13.4);
      const cam = { ax: -.32 + Math.sin(t * .23) * .12, ay: t * .18, az: Math.sin(t * .17) * .05, zoom: lerp(.55, 1, eOut(seg(t, .8, 3.2))) * (1 + endF * .35) };

      c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = "source-over"; c.globalAlpha = 1;
      c.fillStyle = "#020306"; c.fillRect(0, 0, W, H);                                                                    // nero ossidiana
      const bgG = c.createRadialGradient(cx, cy, 0, cx, cy, Math.max(W, H) * .7); bgG.addColorStop(0, `rgba(${CY},${.07 * build + .1 * pulseGlow})`); bgG.addColorStop(.5, "rgba(10,20,40,.08)"); bgG.addColorStop(1, "rgba(0,0,0,0)");
      c.fillStyle = bgG; c.fillRect(0, 0, W, H);
      // griglia di fondo in prospettiva (pavimento olografico)
      c.strokeStyle = `rgba(${CY},${.07 * build})`; c.lineWidth = 1 * dpr; c.beginPath();
      for (let i = -12; i <= 12; i++) { c.moveTo(cx + i * 40 * dpr, H * .78); c.lineTo(cx + i * 260 * dpr, H * 1.05); }
      for (let i = 0; i < 7; i++) { const yy = H * .78 + Math.pow(i / 6, 1.8) * H * .27; c.moveTo(0, yy); c.lineTo(W, yy); } c.stroke();

      c.globalCompositeOperation = "lighter";
      // ---------------- rete di nodi (dietro al nucleo)
      const NP = NODES.map(n => proj(n.p, cam));
      NODES.forEach(n => { if (waveR > 0 && Math.abs(n.d - waveR) < .25) n.lit = 1; n.lit = Math.max(0, n.lit - dt * 1.3); });
      LINKS.forEach(([a, b]) => { const A = NP[a], B = NP[b], na = NODES[a], nb = NODES[b], vis = seg(t, Math.max(na.born, nb.born), Math.max(na.born, nb.born) + .5);
        if (vis <= 0) return; const L = Math.max(na.lit, nb.lit); c.strokeStyle = L > .05 ? `rgba(${CY},${(.15 + L * .75) * vis})` : `rgba(${ICE},${.1 * vis * dAlpha(A[2])})`;
        c.lineWidth = (1 + L * 1.5) * dpr; c.beginPath(); c.moveTo(A[0], A[1]); c.lineTo(B[0], B[1]); c.stroke(); });
      NODES.forEach((n, i) => { const P = NP[i], vis = seg(t, n.born, n.born + .4); if (vis <= 0) return; const rr = (2 + n.lit * 5) * dpr * P[3];
        c.fillStyle = n.lit > .05 ? `rgba(255,255,255,${(.5 + n.lit * .5) * vis})` : `rgba(${ICE},${.45 * vis * dAlpha(P[2])})`; c.beginPath(); c.arc(P[0], P[1], rr, 0, TAU); c.fill();
        if (n.lit > .1) { c.strokeStyle = `rgba(${CY},${n.lit * .6})`; c.lineWidth = 1 * dpr; c.beginPath(); c.arc(P[0], P[1], rr * 3, 0, TAU); c.stroke(); } });

      // ---------------- nucleo: bagliore
      const pulseC = 1 + pulseGlow * .6 + Math.sin(t * 9) * .04, coreR = S * cam.zoom * (.05 + .25 * eOut(seg(t, .3, 2.6))) * pulseC;
      let g = c.createRadialGradient(cx, cy, 0, cx, cy, coreR * 2.6); g.addColorStop(0, "rgba(255,255,255,.95)"); g.addColorStop(.18, `rgba(${ICE},.85)`); g.addColorStop(.45, `rgba(${CY},.35)`); g.addColorStop(1, `rgba(${CY},0)`);
      c.fillStyle = g; c.beginPath(); c.arc(cx, cy, coreR * 2.6, 0, TAU); c.fill();

      // ---------------- mesh geodetiche (esterna e interna in controrotazione)
      [[GEO, .78, 1, CY], [OCTA, .46, -1.7, AMB]].forEach(([M, sc, spin, col], mi) => {
        const P = M.V.map(v => proj(rotate(v.map(k => k * sc), t * .35 * spin, t * .5 * spin, 0), cam));
        const n = Math.floor(M.E.length * seg(t, 1.2 + mi * .4, 3 + mi * .4));
        for (let i = 0; i < n; i++) { const [a, b] = M.E[i], A = P[a], B = P[b], z = (A[2] + B[2]) / 2;
          c.strokeStyle = `rgba(${col},${(mi ? .55 : .42) * dAlpha(z) + pulseGlow * .3})`; c.lineWidth = (mi ? 1.6 : 1.1) * dpr; c.beginPath(); c.moveTo(A[0], A[1]); c.lineTo(B[0], B[1]); c.stroke(); }
        if (!mi) P.forEach(p => { if (seg(t, 1.2, 3) > .9) { c.fillStyle = `rgba(${ICE},${.7 * dAlpha(p[2])})`; c.fillRect(p[0] - 1.5 * dpr, p[1] - 1.5 * dpr, 3 * dpr, 3 * dpr); } });
      });

      // ---------------- anelli giroscopici
      RINGS.forEach((rg, i) => {
        const vis = eOut(seg(t, 1.3 + i * .22, 2.3 + i * .22)); if (vis <= 0) return;
        const spin = t * rg.sp * (.4 + build * .6) * (1 + pulseGlow * 1.5), N = 120, pts = [];
        for (let k = 0; k <= N; k++) { const u = k / N * TAU * vis; pts.push(proj(rotate(rotate([Math.cos(u + spin) * rg.r, Math.sin(u + spin) * rg.r, 0], rg.ax, rg.ay, 0), 0, 0, 0), cam)); }
        c.lineWidth = rg.w * dpr; c.setLineDash(rg.dash.map(d => d * dpr));
        for (let k = 0; k < N * vis; k++) { const A = pts[k], B = pts[k + 1]; if (!B) break; c.strokeStyle = `rgba(${rg.col},${(.25 + .75 * dAlpha(A[2])) * (.7 + pulseGlow * .3)})`;
          c.beginPath(); c.moveTo(A[0], A[1]); c.lineTo(B[0], B[1]); c.stroke(); }
        c.setLineDash([]);
        if (rg.ticks) for (let k = 0; k < rg.ticks * vis; k++) { const u = k / rg.ticks * TAU + spin, a = proj(rotate([Math.cos(u) * rg.r, Math.sin(u) * rg.r, 0], rg.ax, rg.ay, 0), cam),
          b = proj(rotate([Math.cos(u) * rg.r * (k % 6 ? 1.035 : 1.07), Math.sin(u) * rg.r * (k % 6 ? 1.035 : 1.07), 0], rg.ax, rg.ay, 0), cam);
          c.strokeStyle = `rgba(${rg.col},${.6 * dAlpha(a[2])})`; c.lineWidth = 1 * dpr; c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.stroke(); }
        // marcatore che corre sull'anello
        const m = proj(rotate([Math.cos(spin * 2.2) * rg.r, Math.sin(spin * 2.2) * rg.r, 0], rg.ax, rg.ay, 0), cam);
        c.fillStyle = `rgba(255,255,255,${.9 * dAlpha(m[2]) * vis})`; c.beginPath(); c.arc(m[0], m[1], 3 * dpr * m[3], 0, TAU); c.fill();
      });

      // ---------------- particelle di dati in orbita
      PARTS.forEach(p => { p.u += p.sp * dt * (1 + pulseGlow * 3); const vis = seg(t, 1 + p.r, 2 + p.r); if (vis <= 0) return;
        const q = proj(rotate([Math.cos(p.u) * p.r, Math.sin(p.u) * p.r, 0], p.ax, p.ay, 0), cam), a = dAlpha(q[2]) * vis;
        c.fillStyle = p.amber ? `rgba(${AMB},${a})` : `rgba(${ICE},${a * .8})`; const s = p.s * dpr * q[3]; c.fillRect(q[0] - s / 2, q[1] - s / 2, s, s); });

      // ---------------- onda dell'impulso
      if (waveR > 0) for (let k = 0; k < 3; k++) { const rr = (waveR - k * .18) * S * cam.zoom * 1.05; if (rr <= 0) continue;
        c.strokeStyle = `rgba(${k ? ICE : CY},${(1 - waveR / 3.6) * (.8 - k * .22)})`; c.lineWidth = (6 - k * 2) * dpr; c.beginPath(); c.ellipse(cx, cy, rr, rr * .92, 0, 0, TAU); c.stroke(); }
      if (pulseGlow > .7) { c.fillStyle = `rgba(${ICE},${(pulseGlow - .7) * .25})`; c.fillRect(0, 0, W, H); }

      // ---------------- mirino attorno al nucleo
      c.strokeStyle = `rgba(${CY},${.6 * build})`; c.lineWidth = 1.2 * dpr; const RR = S * cam.zoom * 1.5;
      for (let i = 0; i < 4; i++) { const a = i * TAU / 4 + t * .1; c.beginPath(); c.arc(cx, cy, RR, a, a + .55); c.stroke(); }
      c.font = `${9.5 * dpr}px ${MONO}`; c.fillStyle = `rgba(${CY},${.75 * build})`; c.textAlign = "center";
      c.fillText(`AZ ${(t * 37.3 % 360).toFixed(1).padStart(5, "0")}°  EL ${(23 + Math.sin(t) * 4).toFixed(2)}°`, cx, cy - RR - 10 * dpr);
      c.globalAlpha = 1 - seg(t, 8.6, 9);  // lascia spazio al titolo
      c.fillText(`ENERGIA NUCLEO ${(96 + pulseGlow * 4 + Math.sin(t * 3)).toFixed(1)}%`, cx, cy + RR + 18 * dpr); c.textAlign = "left"; c.globalAlpha = 1;

      // ---------------- pannelli olografici
      c.globalCompositeOperation = "source-over";
      const td = analyser ? new Uint8Array(analyser.fftSize) : null, fd = analyser ? new Uint8Array(analyser.frequencyBinCount) : null;
      if (analyser) { analyser.getByteTimeDomainData(td); analyser.getByteFrequencyData(fd); }
      if (t > nextLog) { pushLog(); nextLog = t + (readout > 0 ? .04 : .35); }
      sparkline.push(.35 + .3 * Math.sin(t * 2) + Math.random() * .25 + readout * .4); sparkline.shift();
      PANELS.forEach(P => {
        const life = seg(t, P.born, P.born + .5), flick = life < 1 ? (Math.random() < .5 ? .3 : 1) * life : 1;
        const a = flick * (1 - endF); if (a <= .01) return;
        panel(P, t, a, (w, h) => {
          const fs = 11 * dpr, lh = fs * 1.55, x0 = 12 * dpr, y0 = 38 * dpr; c.font = `${fs}px ${MONO}`; c.textBaseline = "top";
          if (P.id === "tele") tele.forEach(([lab, v, u, d], i) => { const val = v * (1 + Math.sin(t * 1.7 + i) * .04 + readout * (Math.random() - .5) * .5);
            c.fillStyle = `rgba(${ICE},.75)`; c.fillText(lab, x0, y0 + i * lh); c.fillStyle = i === 3 && readout > .3 ? `rgba(${AMB},1)` : `rgba(${CY},1)`;
            const txt = scramble(val.toFixed(d) + u, readout * .8); c.textAlign = "right"; c.fillText(txt, w - x0, y0 + i * lh); c.textAlign = "left"; });
          if (P.id === "tele") { c.strokeStyle = `rgba(${CY},.8)`; c.lineWidth = 1.2 * dpr; c.beginPath();
            sparkline.forEach((v, i) => { const xx = x0 + i / 59 * (w - 2 * x0), yy = h - 10 * dpr - v * (h - y0 - 6.4 * lh - 12 * dpr); i ? c.lineTo(xx, yy) : c.moveTo(xx, yy); }); c.stroke(); }
          if (P.id === "wave") { const mid = y0 + (h - y0) * .38; c.strokeStyle = `rgba(${CY},.95)`; c.lineWidth = 1.4 * dpr; c.beginPath();
            for (let i = 0; i < 128; i++) { const v = td ? (td[i * 4] - 128) / 128 : Math.sin(i * .3 + t * 8) * .2; const amp = (.25 + readout * .9 + pulseGlow * .6);
              const xx = x0 + i / 127 * (w - 2 * x0), yy = mid + (v * 2.4 + Math.sin(i * .21 + t * 6) * .08) * amp * (h - y0) * .3; i ? c.lineTo(xx, yy) : c.moveTo(xx, yy); } c.stroke();
            const nb = 32, bw = (w - 2 * x0) / nb; for (let i = 0; i < nb; i++) { const v = fd ? fd[2 + i * 3] / 255 : .2 + Math.abs(Math.sin(t * 5 + i)) * .5;
              const bh = (v * .9 + .05 + readout * Math.random() * .4) * (h - y0) * .42; c.fillStyle = i % 9 === 4 ? `rgba(${AMB},.9)` : `rgba(${CY},.75)`; c.fillRect(x0 + i * bw + 1, h - 8 * dpr - bh, bw - 2 * dpr, bh); } }
          if (P.id === "diag") diag.forEach(([lab, target], i) => { diagV[i] += ((readout > .5 ? 1 : target * seg(t, P.born, P.born + 1.5)) - diagV[i]) * .08;
            const yy = y0 + i * lh * 1.1; c.fillStyle = `rgba(${ICE},.75)`; c.fillText(lab, x0, yy); c.textAlign = "right"; c.fillStyle = `rgba(${CY},1)`;
            c.fillText(scramble((diagV[i] * 100).toFixed(0).padStart(3, "0") + "%", readout), w - x0, yy); c.textAlign = "left";
            const bw2 = w - 2 * x0; c.fillStyle = `rgba(${CY},.15)`; c.fillRect(x0, yy + fs * 1.15, bw2, 3 * dpr);
            c.fillStyle = target < .7 ? `rgba(${AMB},.95)` : `rgba(${CY},.95)`; c.fillRect(x0, yy + fs * 1.15, bw2 * diagV[i], 3 * dpr); });
          if (P.id === "orbit") { const rr = (h - y0) * .36, ox = x0 + rr + 4 * dpr, oy = y0 + (h - y0) * .5;
            c.strokeStyle = `rgba(${CY},.45)`; c.lineWidth = 1 * dpr; [1, .66, .33].forEach(k => { c.beginPath(); c.arc(ox, oy, rr * k, 0, TAU); c.stroke(); });
            c.beginPath(); c.moveTo(ox - rr, oy); c.lineTo(ox + rr, oy); c.moveTo(ox, oy - rr); c.lineTo(ox, oy + rr); c.stroke();
            c.strokeStyle = `rgba(${AMB},.8)`; c.beginPath(); c.ellipse(ox, oy, rr * .9, rr * .4, .5, 0, TAU); c.stroke();
            const sa = t * 1.3, sx = ox + Math.cos(sa) * rr * .9 * Math.cos(.5) - Math.sin(sa) * rr * .4 * Math.sin(.5), sy2 = oy + Math.cos(sa) * rr * .9 * Math.sin(.5) + Math.sin(sa) * rr * .4 * Math.cos(.5);
            c.fillStyle = "#fff"; c.beginPath(); c.arc(sx, sy2, 3 * dpr, 0, TAU); c.fill();
            c.save(); c.translate(ox, oy); c.rotate(t * 2); const sw = c.createLinearGradient(0, 0, rr, 0); sw.addColorStop(0, `rgba(${CY},.0)`); sw.addColorStop(1, `rgba(${CY},.4)`);
            c.fillStyle = sw; c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, rr, -.35, 0); c.closePath(); c.fill(); c.restore();
            const tx = ox + rr + 14 * dpr; c.fillStyle = `rgba(${CY},1)`;
            [`LAT ${(41.4902 + Math.sin(t * .4) * .0003).toFixed(4)}° N`, `LON ${(13.8277 + Math.cos(t * .4) * .0003).toFixed(4)}° E`, `ALT ${(408.2 + Math.sin(t) * .4).toFixed(1)} km`,
             `VEL ${(7.66 + Math.sin(t * .7) * .01).toFixed(3)} km/s`, `INC ${(51.64).toFixed(2)}°`].forEach((l, i) => c.fillText(scramble(l, readout * .7), tx, y0 + i * lh * .95)); }
          if (P.id === "top") { c.font = `${10 * dpr}px ${MONO}`; c.fillStyle = `rgba(${CY},.95)`; const d = new Date();
            c.fillText(`J.A.R.V.I.S. // INTERFACCIA OLOGRAFICA v5.0   ·   SESSIONE ${sess}   ·   ${d.toLocaleTimeString("it-IT")}`, x0, h / 2 - 5 * dpr);
            c.fillStyle = `rgba(${AMB},.9)`; c.fillRect(w - 18 * dpr, h / 2 - 3 * dpr, 6 * dpr, 6 * dpr); }
          if (P.id === "log") { c.font = `${10 * dpr}px ${MONO}`; const rows = Math.floor((h - y0) / (11 * dpr)); logLines.slice(-rows).forEach((l, i, arr) => {
            c.fillStyle = i === arr.length - 1 ? "rgba(255,255,255,.95)" : l.endsWith("RETRY") ? `rgba(${AMB},.85)` : `rgba(${CY},${.4 + .6 * i / arr.length})`; c.fillText(l, x0, y0 + i * 11 * dpr); }); }
        });
      });

      // ---------------- bloom (bagliore al neon): copia sfocata a 1/4 della risoluzione sommata sopra
      bc.globalCompositeOperation = "copy"; bc.filter = `blur(${3}px)`; bc.drawImage(cv, 0, 0, bloom.width, bloom.height); bc.filter = "none";
      c.globalCompositeOperation = "lighter"; c.globalAlpha = .55 + pulseGlow * .2; c.drawImage(bloom, 0, 0, W, H); c.globalAlpha = 1;
      // ---------------- scanlines laser finissime + una scanline che scorre
      c.globalCompositeOperation = "source-over"; c.fillStyle = c.createPattern(scan, "repeat"); c.fillRect(0, 0, W, H);
      const ly = ((t * .22) % 1.2 - .1) * H; const lg = c.createLinearGradient(0, ly - 40 * dpr, 0, ly); lg.addColorStop(0, `rgba(${CY},0)`); lg.addColorStop(1, `rgba(${CY},.12)`);
      c.fillStyle = lg; c.fillRect(0, ly - 40 * dpr, W, 40 * dpr); c.fillStyle = `rgba(${ICE},.35)`; c.fillRect(0, ly, W, 1 * dpr);
      // avvio: buio, poi la scanline che "accende" lo schermo
      if (intro < 1) { c.fillStyle = `rgba(2,3,6,${1 - intro})`; c.fillRect(0, 0, W, H); const sy = intro * H; c.fillStyle = `rgba(${ICE},.9)`; c.fillRect(0, sy, W, 2 * dpr); once("sweep", () => sfx.sweep()); }
      if (t > 12 && t < 12.2) { c.fillStyle = `rgba(230,250,255,${(1 - seg(t, 12, 12.2)) * .28})`; c.fillRect(0, 0, W, H); }
      if (endF > 0) { c.fillStyle = `rgba(2,3,6,${endF * .5})`; c.fillRect(0, 0, W, H); }
      // ticchettii mentre si assemblano i pannelli
      if (t > 1.3 && t < 3.4 && Math.random() < .25) sfx.tick(1800 + Math.random() * 1600, .02);

      // ---------------- titolo e controlli di sistema
      if (t >= 9) {
        once("title", () => { boot.classList.add("titled"); sfx.chord(); });
        const tp = clamp((t - 9) / .9, 0, 1), n = Math.floor(tp * title.length), glyphs = "▓▒░<>/\\|#%&@$01";
        let s = ""; for (let i = 0; i < title.length; i++) s += i < n || title[i] === "." ? title[i] : (i < n + 3 ? glyphs[Math.random() * glyphs.length | 0] : " ");
        if (titleEl.textContent !== s) { titleEl.textContent = s; if (n > (fired.n || 0)) { fired.n = n; sfx.tick(900 + n * 80, .04); } }
        if (tp >= 1) subEl.textContent = subtitle.slice(0, Math.floor(seg(t, 9.9, 10.6) * subtitle.length));
        const per = 1.4 / Math.max(1, checks.length);
        checks.forEach((ch, i) => { if (t >= 10.1 + i * per) once("chk" + i, () => { const d = document.createElement("div");
          d.innerHTML = `<span class="ok">${ch.ok === false ? "✗" : "✓"}</span> ${ch.label}`; if (ch.ok === false) d.classList.add("bad"); chkEl.appendChild(d); sfx.tick(ch.ok === false ? 300 : 2100, .04); }); });
      }
      if (t >= 13.4) return finish(false);
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
};
})();
