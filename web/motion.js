/* =====================================================================
   motion.js — Motore di animazione del reattore di J.A.R.V.I.S.

   Principi:
   • UN SOLO requestAnimationFrame per tutto il reattore (prima erano 2 loop + 6 animazioni CSS).
   • Si animano SOLO transform e opacity: ogni anello è un livello separato che la scheda video
     ruota/sposta senza ridisegnare nulla (niente box-shadow, width, filter che cambiano a ogni frame).
   • Movimento guidato dagli stati dell'agente: idle · listening · thinking · speaking · standby · offline.
   • Fisica a molla (pulsazione ω + smorzamento ζ) invece di transizioni lineari: accelerazioni
     morbide, uscite smorzate, rimbalzo solo dove serve (ascolto "elastico").
   • Audio-reattivo: bassi → nucleo, medi → bagliore, direttamente sui transform (zero re-render).
   • Rispetta prefers-reduced-motion.

   API (window.Motion):
     Motion.setState(stato)      chiamato da setState() dell'interfaccia
     Motion.ripple(x, y, grande) onda d'urto nel punto (coordinate dello schermo)
     Motion.splash()             scossone liquido (clic sul reattore)
     Motion.tokens               tutti i parametri, modificabili al volo
   ===================================================================== */
(() => {
  "use strict";
  const FX = window.FX = window.FX || {};

  /* ------------------------------------------------------------ TOKENS */
  const T = {
    // velocità di base degli anelli in gradi/secondo (il segno è il verso)
    ringSpeed: { r1: 9, ticks: 6, r4: -12, r2: -20, r3: 40, r5: 0 },
    // moltiplicatori per stato ("*" = tutti gli anelli non elencati)
    stateSpeed: {
      idle:      { "*": 0.55 },
      listening: { "*": 1.1, r3: 1.4 },
      thinking:  { "*": 1.9, r3: 6.4, r2: 4.5, r4: 2.6 },
      speaking:  { "*": 1.25, r3: 1.6 },
      standby:   { "*": 0.3 },
      offline:   { "*": 0.18 },
    },
    stagger: 0.06,                       // s tra un anello e il successivo al cambio di stato (dall'interno all'esterno)
    spin: { w: 4.2, z: 1 },              // molla della velocità di rotazione: ζ=1 → accelera senza rimbalzi
    core: {                              // molla della scala del nucleo, per stato
      idle:      { w: 5,  z: 1 },
      listening: { w: 20, z: 0.5 },      // elastico: segue la voce con un piccolo rimbalzo
      thinking:  { w: 14, z: 0.8 },
      speaking:  { w: 26, z: 0.62 },     // scatto in entrata, uscita smorzata
      standby:   { w: 3,  z: 1 },
      offline:   { w: 3,  z: 1 },
    },
    glow: { idle: 0.28, listening: 0.42, thinking: 0.5, speaking: 0.55, standby: 0.1, offline: 0.06 },
    glowSpring: { w: 9, z: 1 },
    breath: { idle: 4.2, standby: 7, therapist: 6 },             // periodo del respiro (s)
    // micro-pause meccaniche asimmetriche: [periodo, durata, sfasamento] in secondi
    pauses: { ticks: [3.7, 0.45, 0], r4: [5.3, 0.55, 1.9], r1: [7.9, 0.7, 4.1] },
    glitch: { every: [0.45, 1.3], len: [0.06, 0.11], px: 2.2 },  // solo in "thinking"
    scanSpeed: 260,                      // gradi/s del fascio di scansione in "thinking"
    parallax: 16,                        // spostamento massimo (unità del viewBox 200)
    tilt: 16,                            // inclinazione 3D massima (gradi)
    follow: 6,                           // reattività dell'inseguimento del mouse (1/s)
    audio: { low: [1, 4], mid: [5, 22] },// bande in bin dell'AnalyserNode (fft 256 → ~187 Hz per bin)
    reducedSpeed: 0.12,                  // con prefers-reduced-motion
    liquid: false,                       // effetto "gocce"/liquido al passaggio del mouse (disattivato su richiesta)
    ripples: false,                      // onde ai clic e al passaggio
  };

  /* ------------------------------------------------------------ utilità */
  const TAU = Math.PI * 2;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  // molla di secondo ordine (Eulero semi-implicito, sotto-passi fissi = stabile a 60, 120 o 240 Hz)
  function spring(s, target, w, z, dt) {
    const n = Math.max(1, Math.ceil(dt * 240)), h = dt / n;
    for (let i = 0; i < n; i++) {
      s.v += (w * w * (target - s.x) - 2 * z * w * s.v) * h;
      s.x += s.v * h;
    }
    return s.x;
  }
  const lerpK = (rate, dt) => 1 - Math.exp(-rate * dt);   // interpolazione indipendente dal frame rate

  /* ------------------------------------------------------------ elementi */
  const R = document.getElementById("reactor");
  if (!R) return;
  const stack = document.getElementById("rxStack");
  const coreEl = document.getElementById("rxCore");
  const hot = R.querySelector(".core-hot");
  const flare = R.querySelector(".rx-flare");
  const scan = R.querySelector(".rx-scan");
  const ripLayer = document.getElementById("ripples");
  const noise = document.getElementById("liqNoise"), map = document.getElementById("liqMap");
  const rings = [...R.querySelectorAll(".rx-layer")].map((el, i, all) => ({
    el, id: el.dataset.ring, d: +el.dataset.d || 0,
    order: all.length - 1 - i,           // l'interno parte per primo
    angle: Math.random() * 360, spd: { x: 0, v: 0 }, target: 0, next: 0, switchAt: 0,
    last: "",
  }));
  const r3 = rings.find(r => r.id === "r3"), r5 = rings.find(r => r.id === "r5");

  /* ------------------------------------------------------------ stato */
  let state = "offline", stateT = 0, now = performance.now() / 1000;
  const core = { x: 1, v: 0 }, glow = { x: 0, v: 0 }, scanA = { x: 0, v: 0 };
  let scanAngle = 0, lvlLow = 0, lvlMid = 0, lvlMic = 0;
  let glitchUntil = 0, nextGlitch = 0, gx = 0, gy = 0;
  let px = 0, py = 0, mx = -1, my = -1, hover = false, liq = 0, liqT = 0, splash = 0, lastRip = 0, lx = 0, ly = 0, frameN = 0;
  let rect = R.getBoundingClientRect(), rectAt = 0, unit = rect.width / 200;
  const src = { out: null, mic: null };
  const fbuf = new Uint8Array(128), tbuf = new Uint8Array(256);
  let lastTilt = "", lastCore = "", lastFlare = -1, lastHot = -1, lastScan = "", lastScanO = -1, lastR5O = -1;

  // riduci movimento
  const mq = matchMedia("(prefers-reduced-motion: reduce)");
  let RM = mq.matches; FX.reduced = RM;
  mq.addEventListener?.("change", e => { RM = e.matches; FX.reduced = RM; setState(state, true); });

  // le stesse sorgenti audio dello spettro (voce di Jarvis e microfono)
  if (FX.spectrum && FX.spectrum.setSources) {
    const orig = FX.spectrum.setSources.bind(FX.spectrum);
    FX.spectrum.setSources = (o, m) => { if (o) src.out = o; if (m) src.mic = m; orig(o, m); };
  }

  function speedFor(id, s) {
    const tbl = T.stateSpeed[s] || T.stateSpeed.idle;
    const mult = (id in tbl ? tbl[id] : tbl["*"]) * (RM ? T.reducedSpeed : 1);
    return T.ringSpeed[id] * mult;
  }

  function setState(s, force) {
    if (s === state && !force) return;
    state = s; stateT = now;
    for (const r of rings) { r.next = speedFor(r.id, s); r.switchAt = now + r.order * T.stagger; }
    if (s === "thinking") nextGlitch = now + rnd(0.15, 0.4);
  }

  /* ------------------------------------------------------------ audio */
  function avg(buf, [a, b]) { let s = 0; for (let i = a; i <= b; i++) s += buf[i]; return s / ((b - a + 1) * 255); }
  function readAudio(dt) {
    let low = 0, mid = 0, mic = 0;
    if (state === "speaking") {
      if (src.out) { src.out.getByteFrequencyData(fbuf); low = avg(fbuf, T.audio.low) * 1.3; mid = avg(fbuf, T.audio.mid) * 1.8; }
      if (low + mid < 0.01) {                       // voce del browser (senza analizzatore): ritmo sintetico
        low = 0.32 + 0.2 * Math.sin(now * 10.7) + 0.12 * Math.sin(now * 6.3 + 1);
        mid = 0.3 + 0.18 * Math.sin(now * 13.1 + 2);
      }
    } else if (state === "listening" && src.mic) {
      src.mic.getByteTimeDomainData(tbuf);
      let s = 0; for (let i = 0; i < tbuf.length; i++) { const x = (tbuf[i] - 128) / 128; s += x * x; }
      mic = Math.sqrt(s / tbuf.length) * 5;
    }
    // attacco rapido, rilascio lento: niente sfarfallio
    const att = lerpK(28, dt), rel = lerpK(7, dt);
    lvlLow += (clamp(low, 0, 1) - lvlLow) * (low > lvlLow ? att : rel);
    lvlMid += (clamp(mid, 0, 1) - lvlMid) * (mid > lvlMid ? att : rel);
    lvlMic += (clamp(mic, 0, 1) - lvlMic) * (mic > lvlMic ? att : rel);
  }

  /* ------------------------------------------------------------ mouse e onde */
  addEventListener("mousemove", e => { mx = e.clientX; my = e.clientY; }, { passive: true });
  document.addEventListener("mouseleave", () => { mx = -1; });
  addEventListener("resize", () => { rectAt = 0; });

  function ripple(cx, cy, big) {
    if (RM || !ripLayer || !T.ripples) return;
    const b = R.getBoundingClientRect(), s = b.width / R.offsetWidth || 1, d = document.createElement("div");  // compensa lo zoom
    d.className = "ripple" + (big ? " big" : "");
    d.style.left = ((cx - b.left) / s) + "px"; d.style.top = ((cy - b.top) / s) + "px";
    d.style.setProperty("--rs", big ? 22 : rnd(7, 11));
    d.addEventListener("animationend", () => d.remove(), { once: true });
    ripLayer.appendChild(d);
  }

  /* ------------------------------------------------------------ ciclo */
  let last = performance.now();
  function frame(ms) {
    requestAnimationFrame(frame);
    if (document.hidden) { last = ms; return; }
    const dt = Math.min(0.05, (ms - last) / 1000); last = ms; now = ms / 1000; frameN++;
    const spd = FX.speed || 1;
    const therapist = document.body.classList.contains("therapist");

    if (now - rectAt > 1) { rect = R.getBoundingClientRect(); rectAt = now; unit = (R.offsetWidth || rect.width) / 200; }
    readAudio(dt);

    /* --- puntatore: inclinazione 3D + parallasse --- */
    let tx = 0, ty = 0; hover = false;
    if (mx >= 0 && !RM) {
      const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2, reach = Math.max(innerWidth, innerHeight) * 0.6;
      tx = clamp((mx - cx) / reach, -1, 1); ty = clamp((my - cy) / reach, -1, 1);
      hover = Math.hypot(mx - cx, my - cy) < rect.width / 2 * 1.02;
      if (hover && now - lastRip > 0.11 && Math.abs(mx - lx) + Math.abs(my - ly) > 6) { lastRip = now; lx = mx; ly = my; ripple(mx, my, false); }
    }
    const kf = lerpK(T.follow, dt); px += (tx - px) * kf; py += (ty - py) * kf;
    const k = state === "standby" ? 0.4 : 1;
    const tilt = `perspective(1100px) rotateY(${(px * T.tilt * k).toFixed(2)}deg) rotateX(${(-py * T.tilt * k).toFixed(2)}deg)`;
    if (tilt !== lastTilt) { R.style.transform = tilt; lastTilt = tilt; }

    /* --- glitch (solo elaborazione) --- */
    let glitching = false;
    if (state === "thinking" && !RM) {
      if (now >= nextGlitch) {
        glitchUntil = now + rnd(...T.glitch.len); nextGlitch = now + rnd(...T.glitch.every);
        gx = rnd(-1, 1) * T.glitch.px; gy = rnd(-1, 1) * T.glitch.px;
      }
      glitching = now < glitchUntil;
    }

    /* --- anelli: velocità a molla, micro-pause, parallasse --- */
    for (const r of rings) {
      if (now >= r.switchAt) r.target = r.next;
      spring(r.spd, r.target * spd, T.spin.w, T.spin.z, dt);
      let f = 1;
      const p = T.pauses[r.id];
      if (p && !RM && state !== "thinking") {
        const ph = (now + p[2]) % p[0];
        if (ph < p[1]) f = 1 - 0.9 * Math.sin(Math.PI * ph / p[1]) ** 2;   // frenata e ripartenza morbide
      }
      r.angle = (r.angle + r.spd.x * f * dt) % 360;
      let ox = px * r.d * T.parallax * k * unit, oy = py * r.d * T.parallax * k * unit, sc = 1;
      if (glitching && r === r3) { ox += gx * unit; oy += gy * unit; }
      if (r === r5) sc = 1 + (state === "listening" ? lvlMic * 0.07 : state === "speaking" ? lvlMid * 0.05 : 0);
      const tf = `translate3d(${ox.toFixed(2)}px,${oy.toFixed(2)}px,0) rotate(${r.angle.toFixed(2)}deg)` + (sc !== 1 ? ` scale(${sc.toFixed(4)})` : "");
      if (tf !== r.last) { r.el.style.transform = tf; r.last = tf; }
    }

    /* --- anello interno: opacità per stato --- */
    if (r5) {
      let o = 0.6;
      if (state === "listening") o = 0.55 + 0.25 * (0.5 + 0.5 * Math.sin(now * TAU / 1.2)) + lvlMic * 0.4;
      else if (state === "speaking") o = 0.6 + lvlMid * 0.4;
      else if (state === "standby" || state === "offline") o = 0.35;
      o = Math.round(clamp(o, 0, 1) * 100) / 100;
      if (o !== lastR5O) { r5.el.style.opacity = o; lastR5O = o; }
    }

    /* --- nucleo: scala a molla guidata dallo stato e dall'audio --- */
    const bp = therapist ? T.breath.therapist : state === "standby" ? T.breath.standby : T.breath.idle;
    const breath = Math.sin(now * TAU / bp);
    let target = 1;
    switch (state) {
      case "idle":      target = 1 + 0.035 * breath; break;
      case "listening": target = 1 + 0.018 * breath + lvlMic * 0.24; break;
      case "thinking":  target = 0.95 + 0.022 * Math.sin(now * TAU * 1.6); break;
      case "speaking":  target = 1 + lvlLow * 0.26; break;
      case "standby":   target = 0.96 + 0.03 * breath; break;
      default:          target = 0.9;
    }
    if (RM) target = 1;
    const cs = T.core[state] || T.core.idle;
    const s = spring(core, target, cs.w, cs.z, dt);
    const cx = px * 0.09 * k * unit * 200, cy = py * 0.09 * k * unit * 200;
    const ctf = `translate3d(${cx.toFixed(2)}px,${cy.toFixed(2)}px,0) scale(${s.toFixed(4)})`;
    if (ctf !== lastCore) { coreEl.style.transform = ctf; lastCore = ctf; }

    /* --- bagliore: opacità di livelli pre-renderizzati (niente box-shadow animate) --- */
    let g = T.glow[state] ?? 0.3;
    if (state === "speaking") g += lvlMid * 0.45;
    else if (state === "listening") g += lvlMic * 0.35;
    else if (state === "thinking") g += 0.08 * Math.sin(now * 9);
    else if (state === "idle") g += 0.06 * breath;
    if (glitching) g *= 0.55;
    if (RM) g = (T.glow[state] ?? 0.3) + (state === "speaking" ? lvlMid * 0.25 : 0);
    const gv = Math.round(clamp(spring(glow, g, T.glowSpring.w, T.glowSpring.z, dt), 0, 1) * 1000) / 1000;
    if (gv !== lastFlare) { flare.style.opacity = gv; lastFlare = gv; }
    const hv = Math.round(clamp(state === "speaking" ? 0.35 + lvlMid * 0.65 : gv * 0.7, 0, 1) * 100) / 100;
    if (hot && hv !== lastHot) { hot.style.opacity = hv; lastHot = hv; }

    /* --- fascio di scansione (elaborazione) --- */
    if (scan) {
      const so = Math.round(clamp(spring(scanA, state === "thinking" && !RM ? 1 : 0, 10, 1, dt), 0, 1) * 100) / 100;
      if (so !== lastScanO) { scan.style.opacity = so; lastScanO = so; }
      if (so > 0.01) {
        scanAngle = (scanAngle + T.scanSpeed * spd * dt) % 360;
        const ox = px * 0.6 * T.parallax * k * unit + (glitching ? gx * unit : 0), oy = py * 0.6 * T.parallax * k * unit + (glitching ? gy * unit : 0);
        const st = `translate3d(${ox.toFixed(2)}px,${oy.toFixed(2)}px,0) rotate(${scanAngle.toFixed(1)}deg)`;
        if (st !== lastScan) { scan.style.transform = st; lastScan = st; }
      }
    }

    /* --- effetto liquido: filtro attivo solo al passaggio, aggiornato a 30 Hz --- */
    if (!RM && T.liquid && noise && map) {
      liq += ((hover ? 1 : 0) + splash - liq) * lerpK(hover ? 5 : 4.4, dt); splash *= Math.exp(-4.4 * dt);
      liqT += dt * (1 + liq * 2);
      if (liq > 0.01) {
        if (!stack.classList.contains("liquid")) stack.classList.add("liquid");
        if (frameN % 2 === 0) {
          noise.setAttribute("baseFrequency", `${(0.010 + Math.sin(liqT * 0.7) * 0.003).toFixed(4)} ${(0.016 + Math.cos(liqT * 0.9) * 0.004).toFixed(4)}`);
          map.setAttribute("scale", (liq * 26 + Math.sin(liqT * 3) * liq * 6).toFixed(1));
        }
      } else if (stack.classList.contains("liquid")) { stack.classList.remove("liquid"); map.setAttribute("scale", "0"); }
    }
  }

  setState("offline", true);
  for (const r of rings) { r.target = r.next; r.spd.x = r.next; }
  requestAnimationFrame(frame);

  window.Motion = {
    setState, ripple,
    splash() { splash = 1; },
    tokens: T,
    get levels() { return { low: lvlLow, mid: lvlMid, mic: lvlMic }; },
    get state() { return state; },
  };
})();
