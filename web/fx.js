/* J.A.R.V.I.S. — effetti visivi e sonori (intro, sfondo animato, spettro audio, testo che si scrive).
   Tutto disegnato su canvas con requestAnimationFrame: fluido a 60fps. */
(() => {
"use strict";
const TAU = Math.PI * 2, rnd = (a, b) => a + Math.random() * (b - a), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const ease = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const FX = window.FX = { accent: [0, 229, 255], intensity: 0.6, speed: 1, mode: "active", speaking: false };

function rgba(a, rgb = FX.accent) { return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`; }
function fitCanvas(c, maxDpr = 1.25) {
  const d = Math.min(window.devicePixelRatio || 1, maxDpr), w = Math.round(innerWidth * d), h = Math.round(innerHeight * d);
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  return d;
}

/* ================================================================ suoni dell'intro (WebAudio, niente file) */
function makeSfx(ctx) {
  const master = ctx.createGain(); master.gain.value = 0.75; master.connect(ctx.destination);
  const comp = ctx.createDynamicsCompressor(); comp.connect(master);
  const noiseBuf = (() => { const b = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate), d = b.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; return b; })();
  const now = () => ctx.currentTime;
  const env = (g, t, a, peak, d) => { g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + a);
    g.gain.exponentialRampToValueAtTime(0.0001, t + a + d); };
  return {
    rumble(dur) {  // basso profondo che cresce
      const t = now(), o = ctx.createOscillator(), o2 = ctx.createOscillator(), f = ctx.createBiquadFilter(), g = ctx.createGain();
      o.type = "sawtooth"; o.frequency.setValueAtTime(38, t); o.frequency.linearRampToValueAtTime(55, t + dur);
      o2.type = "sine"; o2.frequency.setValueAtTime(55, t); o2.frequency.exponentialRampToValueAtTime(220, t + dur);
      f.type = "lowpass"; f.frequency.setValueAtTime(90, t); f.frequency.exponentialRampToValueAtTime(600, t + dur);
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.32, t + dur * 0.92); g.gain.exponentialRampToValueAtTime(0.0001, t + dur + 0.15);
      o.connect(f); o2.connect(f); f.connect(g); g.connect(comp); o.start(t); o2.start(t); o.stop(t + dur + 0.2); o2.stop(t + dur + 0.2);
      const n = ctx.createBufferSource(), nf = ctx.createBiquadFilter(), ng = ctx.createGain();  // vento elettrico
      n.buffer = noiseBuf; n.loop = true; nf.type = "bandpass"; nf.Q.value = 1.2;
      nf.frequency.setValueAtTime(300, t); nf.frequency.exponentialRampToValueAtTime(4000, t + dur);
      ng.gain.setValueAtTime(0.0001, t); ng.gain.exponentialRampToValueAtTime(0.06, t + dur); ng.gain.exponentialRampToValueAtTime(0.0001, t + dur + 0.1);
      n.connect(nf); nf.connect(ng); ng.connect(comp); n.start(t); n.stop(t + dur + 0.2);
    },
    zap(power = 1) {  // scarica del fulmine
      const t = now(), n = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
      n.buffer = noiseBuf; n.playbackRate.value = rnd(0.7, 1.4); f.type = "bandpass"; f.frequency.value = rnd(1800, 5200); f.Q.value = 0.8;
      env(g, t, 0.003, 0.35 * power, rnd(0.12, 0.28)); n.connect(f); f.connect(g); g.connect(comp); n.start(t, rnd(0, 1.5)); n.stop(t + 0.4);
      const o = ctx.createOscillator(), og = ctx.createGain(); o.type = "square"; o.frequency.setValueAtTime(rnd(60, 120), t);
      env(og, t, 0.002, 0.07 * power, 0.1); o.connect(og); og.connect(comp); o.start(t); o.stop(t + 0.15);
    },
    impact() {  // accensione del reattore
      const t = now(), o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine"; o.frequency.setValueAtTime(110, t); o.frequency.exponentialRampToValueAtTime(28, t + 1.1);
      env(g, t, 0.005, 0.9, 1.2); o.connect(g); g.connect(comp); o.start(t); o.stop(t + 1.4);
      const n = ctx.createBufferSource(), f = ctx.createBiquadFilter(), ng = ctx.createGain();
      n.buffer = noiseBuf; f.type = "lowpass"; f.frequency.setValueAtTime(6000, t); f.frequency.exponentialRampToValueAtTime(200, t + 1);
      env(ng, t, 0.002, 0.45, 1.0); n.connect(f); f.connect(ng); ng.connect(comp); n.start(t); n.stop(t + 1.2);
      [220, 329.6, 440, 659.3, 880].forEach((fr, i) => {  // accordo luminoso
        const s = ctx.createOscillator(), sg = ctx.createGain(); s.type = i % 2 ? "triangle" : "sine";
        s.frequency.value = fr; s.detune.value = rnd(-6, 6); env(sg, t + 0.05 + i * 0.03, 0.05, 0.06, 2.6);
        s.connect(sg); sg.connect(comp); s.start(t); s.stop(t + 3);
      });
    },
    tick(freq = 1400, v = 0.05) {
      const t = now(), o = ctx.createOscillator(), g = ctx.createGain(); o.type = "sine"; o.frequency.value = freq;
      env(g, t, 0.002, v, 0.06); o.connect(g); g.connect(comp); o.start(t); o.stop(t + 0.1);
    },
    whoosh() {
      const t = now(), n = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
      n.buffer = noiseBuf; f.type = "bandpass"; f.Q.value = 2; f.frequency.setValueAtTime(400, t); f.frequency.exponentialRampToValueAtTime(3000, t + 0.6);
      env(g, t, 0.25, 0.12, 0.4); n.connect(f); f.connect(g); g.connect(comp); n.start(t); n.stop(t + 0.8);
    },
  };
}

/* ================================================================ fulmini */
function bolt(x1, y1, x2, y2, rough, depth) {
  let pts = [[x1, y1], [x2, y2]];
  for (let d = 0; d < depth; d++) {
    const next = [pts[0]];
    for (let i = 0; i < pts.length - 1; i++) {
      const [ax, ay] = pts[i], [bx, by] = pts[i + 1], mx = (ax + bx) / 2, my = (ay + by) / 2;
      const len = Math.hypot(bx - ax, by - ay), nx = -(by - ay) / (len || 1), ny = (bx - ax) / (len || 1), off = rnd(-1, 1) * rough * len;
      next.push([mx + nx * off, my + ny * off], pts[i + 1]);
    }
    pts = next;
  }
  return pts;
}
function makeLightning(x1, y1, x2, y2, life = 0.22) {
  const main = bolt(x1, y1, x2, y2, 0.22, 7), branches = [];
  const nb = Math.floor(rnd(1, 4));
  for (let i = 0; i < nb; i++) {
    const p = main[Math.floor(rnd(main.length * 0.2, main.length * 0.8))], ang = Math.atan2(y2 - y1, x2 - x1) + rnd(-1.1, 1.1);
    const L = Math.hypot(x2 - x1, y2 - y1) * rnd(0.15, 0.35);
    branches.push(bolt(p[0], p[1], p[0] + Math.cos(ang) * L, p[1] + Math.sin(ang) * L, 0.3, 5));
  }
  return { main, branches, born: performance.now(), life: life * 1000 };
}
function drawPath(ctx, pts) { ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]); for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]); ctx.stroke(); }
function drawLightning(ctx, L, now, scale) {
  const age = (now - L.born) / L.life; if (age > 1) return false;
  const flick = (age < 0.15 ? 1 : (Math.random() > 0.35 ? 1 - age : 0.25)) ;
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  const passes = [[16 * scale, 0.06], [7 * scale, 0.18], [2.6 * scale, 0.65], [1.1 * scale, 1]];
  passes.forEach(([w, a], i) => {
    ctx.lineWidth = w; ctx.strokeStyle = i === 3 ? `rgba(235,250,255,${a * flick})` : rgba(a * flick);
    drawPath(ctx, L.main); ctx.lineWidth = w * 0.55; L.branches.forEach(b => drawPath(ctx, b));
  });
  return true;
}

/* ================================================================ INTRO */
FX.intro = function ({ ctx = null, mode = "completa", checks = [], title = "J.A.R.V.I.S.", subtitle = "", lang = "it" } = {}) {
  if (FX.reduced) mode = "nessuna";   // prefers-reduced-motion: niente intro animata
  FX.lang = lang;
  if (mode === "horror" && FX.horrorIntro) return FX.horrorIntro({ ctx, title: "J.A.R.V.I.S", subtitle, lang });
  if (mode === "hud" && FX.holoIntro) return FX.holoIntro({ ctx, checks, title, subtitle });
  if (mode === "mecha" && FX.mechaIntro) return FX.mechaIntro({ ctx, checks, title, subtitle });
  return new Promise(resolve => {
    const boot = document.getElementById("boot"), cv = document.getElementById("introCanvas");
    if (mode === "nessuna" || !cv) { boot && boot.classList.add("hide"); return resolve(); }
    const c = cv.getContext("2d"), sfx = ctx ? makeSfx(ctx) : null;
    const k = mode === "breve" ? 2.4 : 1;  // la versione breve è la stessa, più veloce
    const T = { scan: 1.3, bolts0: 0.8, bolts1: 4.6, part0: 2.0, rings0: 2.7, ignite: 4.9, title: 5.15, checks: 5.7, end: 7.4 };
    for (const key in T) T[key] /= k;
    const titleEl = document.getElementById("introTitle"), subEl = document.getElementById("introSub"), chkEl = document.getElementById("introChecks");
    titleEl.textContent = ""; subEl.textContent = ""; chkEl.innerHTML = "";
    boot.classList.add("running");
    let W, H, S, cx, cy, dpr, done = false, t0 = performance.now(), last = t0;
    const resize = () => { dpr = fitCanvas(cv, 1.25); W = cv.width; H = cv.height; S = Math.min(W, H); cx = W / 2; cy = H / 2; };
    resize(); addEventListener("resize", resize);
    const bolts = [], parts = [], fired = {};
    for (let i = 0; i < 520; i++) parts.push({ a: rnd(0, TAU), r: rnd(0.55, 1.25), w: rnd(0.8, 2.2) * (Math.random() < .5 ? 1 : -1), s: rnd(0.8, 2.4), d: rnd(0, 0.9) });
    const once = (key, fn) => { if (!fired[key]) { fired[key] = 1; fn(); } };
    if (sfx) sfx.rumble(T.ignite);
    let nextBolt = T.bolts0;
    const skip = () => finish(true);
    boot.addEventListener("click", skip, { once: true });
    const keySkip = e => { if (e.key === "Escape" || e.key === " " || e.key === "Enter") finish(true); };
    addEventListener("keydown", keySkip);

    function finish(skipped) {
      if (done) return; done = true;
      removeEventListener("keydown", keySkip); removeEventListener("resize", resize);
      boot.classList.add("hide"); boot.classList.remove("running");
      setTimeout(() => c.clearRect(0, 0, W, H), 900);
      resolve(skipped);
    }

    function frame(now) {
      if (done) return;
      const t = (now - t0) / 1000, dt = Math.min(0.05, (now - last) / 1000); last = now;
      // scia: ogni fotogramma cancella solo in parte -> luci che lasciano traccia
      c.globalCompositeOperation = "source-over";
      c.fillStyle = t < T.ignite ? "rgba(0,2,6,0.32)" : "rgba(0,2,6,0.42)"; c.fillRect(0, 0, W, H);
      c.globalCompositeOperation = "lighter";

      // 1) linea di scansione e griglia che si accende
      if (t < T.scan + 0.4) {
        const p = ease(t / T.scan), y = p * H;
        const g = c.createLinearGradient(0, y - 120 * dpr, 0, y + 4); g.addColorStop(0, rgba(0)); g.addColorStop(1, rgba(0.35));
        c.fillStyle = g; c.fillRect(0, y - 120 * dpr, W, 124 * dpr);
        c.fillStyle = rgba(0.9); c.fillRect(0, y, W, 1.5 * dpr);
        const step = 48 * dpr; c.fillStyle = rgba(0.22);
        for (let gy = 0; gy < y; gy += step) for (let gx = (gy / step % 2) * step / 2; gx < W; gx += step) c.fillRect(gx, gy, 1.5 * dpr, 1.5 * dpr);
      }
      // mirino agli angoli
      if (t > 0.3 && t < T.ignite + 0.6) {
        const p = ease((t - 0.3) / 0.8), L = 60 * dpr * p, m = 40 * dpr; c.strokeStyle = rgba(0.6); c.lineWidth = 2 * dpr;
        [[m, m, 1, 1], [W - m, m, -1, 1], [m, H - m, 1, -1], [W - m, H - m, -1, -1]].forEach(([x, y, sx, sy]) => {
          c.beginPath(); c.moveTo(x, y + sy * L); c.lineTo(x, y); c.lineTo(x + sx * L, y); c.stroke(); });
      }

      // 2) fulmini sempre più frequenti verso il centro
      if (t > T.bolts0 && t < T.bolts1) {
        if (t >= nextBolt) {
          const prog = (t - T.bolts0) / (T.bolts1 - T.bolts0), edge = Math.floor(rnd(0, 4));
          const sx = edge === 0 ? rnd(0, W) : edge === 1 ? W : edge === 2 ? rnd(0, W) : 0, sy = edge === 0 ? 0 : edge === 1 ? rnd(0, H) : edge === 2 ? H : rnd(0, H);
          const ang = rnd(0, TAU), rr = S * rnd(0.04, 0.16);
          bolts.push(makeLightning(sx, sy, cx + Math.cos(ang) * rr, cy + Math.sin(ang) * rr, rnd(0.16, 0.3)));
          if (Math.random() < 0.35 + prog * 0.4) bolts.push(makeLightning(sx + rnd(-80, 80), sy + rnd(-80, 80), cx + rnd(-30, 30), cy + rnd(-30, 30), 0.14));
          sfx && sfx.zap(0.5 + prog * 0.7);
          c.fillStyle = rgba(0.05 + prog * 0.07); c.fillRect(0, 0, W, H);  // lampo
          nextBolt = t + rnd(0.32, 0.6) * (1 - prog * 0.78) / k;
        }
      }
      for (let i = bolts.length - 1; i >= 0; i--) if (!drawLightning(c, bolts[i], now, dpr)) bolts.splice(i, 1);

      // 3) particelle di energia che spiraleggiano verso il centro
      if (t > T.part0 && t < T.ignite + 0.1) {
        const pt = (t - T.part0) / (T.ignite - T.part0);
        parts.forEach(p => {
          if (pt < p.d * 0.6) return;
          p.a += p.w * dt * (1 + pt * 3); p.r *= 1 - dt * (0.35 + pt * 1.4);
          const x = cx + Math.cos(p.a) * p.r * S * 0.62, y = cy + Math.sin(p.a) * p.r * S * 0.62;
          c.fillStyle = Math.random() < 0.08 ? "rgba(255,255,255,0.9)" : rgba(0.75); c.fillRect(x, y, p.s * dpr, p.s * dpr);
        });
      }

      // 4) anelli del reattore che si disegnano
      if (t > T.rings0) {
        const rp = ease((t - T.rings0) / (T.ignite - T.rings0 + 0.2)), fade = t > T.ignite ? clamp(1 - (t - T.ignite) / 1.6, 0, 1) : 1;
        [[0.1, 2, 0], [0.135, 6, 1], [0.17, 1.4, 2], [0.205, 9, 3], [0.245, 1.2, 4]].forEach(([r, w, i]) => {
          const rot = t * (i % 2 ? -0.9 : 0.6) * (1 + i * 0.25);
          c.lineWidth = w * dpr; c.strokeStyle = rgba(0.75 * fade);
          if (i === 3) c.setLineDash([2 * dpr, 6 * dpr]); else if (i === 1) c.setLineDash([60 * dpr, 16 * dpr]); else c.setLineDash([]);
          c.beginPath(); c.arc(cx, cy, r * S, rot, rot + rp * TAU); c.stroke();
        });
        c.setLineDash([]);
        for (let i = 0; i < 60; i++) {  // tacche
          if (i / 60 > rp) break;
          const a = i / 60 * TAU - t * 0.25, r1 = 0.27 * S, r2 = (i % 5 ? 0.282 : 0.292) * S;
          c.strokeStyle = rgba(0.5 * fade); c.lineWidth = 2 * dpr; c.beginPath();
          c.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); c.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); c.stroke();
        }
      }
      // nucleo che si carica
      if (t > T.rings0 - 0.3) {
        const cp = clamp((t - (T.rings0 - 0.3)) / (T.ignite - T.rings0 + 0.3), 0, 1), after = t > T.ignite ? clamp(1 - (t - T.ignite) / 2.2, 0.25, 1) : 1;
        const r = S * (0.02 + cp * 0.07) * (1 + Math.sin(t * 30) * 0.04 * cp);
        const g = c.createRadialGradient(cx, cy, 0, cx, cy, r * 3.2);
        g.addColorStop(0, `rgba(255,255,255,${0.9 * cp * after})`); g.addColorStop(0.25, rgba(0.8 * cp * after)); g.addColorStop(1, rgba(0));
        c.fillStyle = g; c.beginPath(); c.arc(cx, cy, r * 3.2, 0, TAU); c.fill();
      }

      // 5) ACCENSIONE: lampo bianco, onda d'urto, fulmini a raggiera
      if (t >= T.ignite) {
        once("ignite", () => {
          sfx && sfx.impact();
          for (let i = 0; i < 14; i++) { const a = i / 14 * TAU + rnd(-0.1, 0.1), L = S * rnd(0.35, 0.75);
            bolts.push(makeLightning(cx, cy, cx + Math.cos(a) * L, cy + Math.sin(a) * L, rnd(0.25, 0.45))); }
        });
        const it = t - T.ignite;
        if (it < 0.45) {  // lampo bianco-azzurro
          c.globalCompositeOperation = "source-over"; const fa = Math.pow(1 - it / 0.45, 2);
          const fg = c.createRadialGradient(cx, cy, 0, cx, cy, Math.hypot(W, H) * 0.6);
          fg.addColorStop(0, `rgba(240,252,255,${0.95 * fa})`); fg.addColorStop(1, rgba(0.35 * fa));
          c.fillStyle = fg; c.fillRect(0, 0, W, H); c.globalCompositeOperation = "lighter"; }
        for (let i = 0; i < 3; i++) {  // onde d'urto
          const st = it - i * 0.18; if (st < 0 || st > 1.6) continue;
          const r = ease(st / 1.6) * Math.hypot(W, H) * 0.6;
          c.lineWidth = (10 - i * 3) * dpr * (1 - st / 1.6); c.strokeStyle = rgba(0.8 * (1 - st / 1.6));
          c.beginPath(); c.arc(cx, cy, r, 0, TAU); c.stroke();
        }
      }

      // 6) titolo che si "decodifica" lettera per lettera
      if (t >= T.title) {
        once("title", () => { boot.classList.add("titled"); sfx && sfx.whoosh(); });
        const tp = clamp((t - T.title) / (0.9 / k), 0, 1), n = Math.floor(tp * title.length), glyphs = "▓▒░<>/\\|#%&@$01";
        let s = "";
        for (let i = 0; i < title.length; i++) s += i < n || title[i] === "." ? title[i] : (i < n + 3 ? glyphs[Math.floor(Math.random() * glyphs.length)] : " ");
        if (titleEl.textContent !== s) { titleEl.textContent = s; if (n > (FX._lastN || 0)) { sfx && sfx.tick(900 + n * 60, 0.035); FX._lastN = n; } }
        if (tp >= 1) subEl.textContent = subtitle.slice(0, Math.floor(clamp((t - T.title - 0.9 / k) / 0.7, 0, 1) * subtitle.length));
      }
      // 7) controlli di sistema reali
      if (t >= T.checks) {
        const per = (T.end - 0.5 - T.checks) / Math.max(1, checks.length);
        checks.forEach((ch, i) => {
          if (t >= T.checks + i * per) once("chk" + i, () => {
            const d = document.createElement("div"); d.innerHTML = `<span class="ok">${ch.ok === false ? "✗" : "✓"}</span> ${ch.label}`;
            if (ch.ok === false) d.classList.add("bad"); chkEl.appendChild(d); sfx && sfx.tick(ch.ok === false ? 300 : 1800, 0.04);
          });
        });
      }
      if (t >= T.end) return finish(false);
      requestAnimationFrame(frame);
    }
    c.fillStyle = "#000"; c.fillRect(0, 0, W, H);
    requestAnimationFrame(frame);
  });
};

/* ================================================================ SFONDO ANIMATO */
FX.bg = (() => {
  let cv, c, W, H, dpr, parts = [], streams = [], rings = [], running = false, last = 0, lastRing = 0;
  function seed() {
    const n = Math.round(60 + 160 * FX.intensity);
    parts = Array.from({ length: n }, () => ({ x: rnd(0, W), y: rnd(0, H), vx: rnd(-6, 6), vy: rnd(-14, -3), s: rnd(0.6, 2.2), p: rnd(0, TAU) }));
  }
  function resize() { dpr = fitCanvas(cv, 1); W = cv.width; H = cv.height; seed(); }
  function reactorCenter() {
    const r = document.getElementById("reactor"); if (!r) return [W / 2, H / 2];
    const b = r.getBoundingClientRect(); return [(b.left + b.width / 2) * dpr, (b.top + b.height / 2) * dpr, b.width * dpr];
  }
  function frame(now) {
    if (!running) return;
    requestAnimationFrame(frame);
    if (document.hidden) { last = now; return; }
    const dt = Math.min(0.05, (now - last) / 1000) * FX.speed; last = now;
    const I = FX.intensity, standby = FX.mode === "standby";
    c.clearRect(0, 0, W, H);
    if (I <= 0.01 || FX.reduced) return;   // prefers-reduced-motion: sfondo fermo
    c.globalCompositeOperation = "lighter";
    // particelle che salgono lente e brillano
    parts.forEach(p => {
      p.x += p.vx * dt; p.y += p.vy * dt * (standby ? 0.3 : 1); p.p += dt * 2;
      if (p.y < -5) { p.y = H + 5; p.x = rnd(0, W); } if (p.x < -5) p.x = W + 5; if (p.x > W + 5) p.x = -5;
      const a = (0.25 + 0.35 * Math.sin(p.p)) * I * (standby ? 0.4 : 1);
      c.fillStyle = rgba(Math.max(0, a)); c.fillRect(p.x, p.y, p.s * dpr, p.s * dpr);
    });
    // flussi di dati verticali
    if (!standby && Math.random() < 0.02 * I * FX.speed) streams.push({ x: Math.round(rnd(0, W) / (24 * dpr)) * 24 * dpr, y: -100, v: rnd(260, 620), l: rnd(60, 220) * dpr });
    for (let i = streams.length - 1; i >= 0; i--) {
      const s = streams[i]; s.y += s.v * dt * dpr;
      const g = c.createLinearGradient(0, s.y - s.l, 0, s.y); g.addColorStop(0, rgba(0)); g.addColorStop(1, rgba(0.35 * I));
      c.fillStyle = g; c.fillRect(s.x, s.y - s.l, 1.2 * dpr, s.l); if (s.y - s.l > H) streams.splice(i, 1);
    }
    // onde che partono dal reattore quando Jarvis parla
    if (FX.speaking && now - lastRing > 420 / FX.speed) { lastRing = now; const [x, y, w] = reactorCenter(); rings.push({ x, y, r: (w || 300) * 0.32, a: 0.5 }); }
    for (let i = rings.length - 1; i >= 0; i--) {
      const r = rings[i]; r.r += 160 * dt * dpr; r.a -= dt * 0.45;
      if (r.a <= 0) { rings.splice(i, 1); continue; }
      c.lineWidth = 1.5 * dpr; c.strokeStyle = rgba(r.a * I); c.beginPath(); c.arc(r.x, r.y, r.r, 0, TAU); c.stroke();
    }
  }
  return {
    start(canvas) { cv = canvas; c = cv.getContext("2d"); resize(); addEventListener("resize", resize); if (!running) { running = true; last = performance.now(); requestAnimationFrame(frame); } },
    reseed() { if (cv) seed(); },
  };
})();

/* ================================================================ SPETTRO AUDIO attorno al reattore */
FX.spectrum = (() => {
  let cv, c, out = null, mic = null, bins = new Uint8Array(128), vals = new Float32Array(96), running = false;
  function frame(now) {
    if (!running) return; requestAnimationFrame(frame);
    if (document.hidden) return;
    const N = vals.length, W = cv.width, cx = W / 2, cy = W / 2, R = W * 0.355;
    let src = null;
    if (FX.speaking && out) src = out; else if (FX.mode === "active" && FX.listening && mic) src = mic;
    if (src) src.getByteFrequencyData(bins);
    const mul = FX.speaking ? 1 : 0.7;
    for (let i = 0; i < N; i++) {
      const bi = Math.floor(2 + Math.pow(i / N, 1.4) * 70), v = src ? (bins[bi] / 255) * mul : 0;
      const idle = FX.mode === "standby" ? 0.02 : FX.reduced ? 0.05 : 0.04 + 0.03 * Math.sin(now / 500 + i * 0.4);
      const target = Math.max(v, idle);
      vals[i] += (target - vals[i]) * (target > vals[i] ? 0.55 : 0.12);
    }
    c.clearRect(0, 0, W, W); c.globalCompositeOperation = "lighter"; c.lineCap = "round";
    for (let i = 0; i < N; i++) {
      const v = vals[(i < N / 2 ? i : N - 1 - i)], a = i / N * TAU - Math.PI / 2, len = 8 + v * W * 0.12;
      const x1 = cx + Math.cos(a) * R, y1 = cy + Math.sin(a) * R, x2 = cx + Math.cos(a) * (R + len), y2 = cy + Math.sin(a) * (R + len);
      c.lineWidth = W * 0.007; c.strokeStyle = rgba(0.25 + v * 0.75);
      c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.stroke();
      if (v > 0.35) { c.lineWidth = W * 0.0025; c.strokeStyle = `rgba(255,255,255,${(v - 0.35) * 0.9})`; c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.stroke(); }
    }
  }
  return {
    start(canvas) { cv = canvas; c = cv.getContext("2d"); if (!running) { running = true; requestAnimationFrame(frame); } },
    setSources(o, m) { if (o) out = o; if (m) mic = m; },
  };
})();

/* ================================================================ testo che si scrive */
FX.type = function (el, text, ms) {
  const total = text.length; if (!total) return;
  const dur = clamp(ms || total * 24, 300, 7000), t0 = performance.now();
  el.textContent = ""; const cursor = document.createElement("span"); cursor.className = "caret";
  const node = document.createTextNode(""); el.append(node, cursor);
  (function step(now) {
    const n = Math.floor(clamp((now - t0) / dur, 0, 1) * total);
    node.textContent = text.slice(0, n);
    const tr = el.closest(".transcript"); if (tr) tr.scrollTop = 1e9;
    if (n < total) requestAnimationFrame(step); else setTimeout(() => cursor.remove(), 600);
  })(t0);
};
})();
