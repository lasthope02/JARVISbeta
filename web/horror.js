/* J.A.R.V.I.S. — Intro «BREACH»: hacker, cyberpunk, a pixel veri, horror e aggressiva (~9,5 s).

   Tutto viene disegnato su un buffer a bassa risoluzione (≈ 400 px di larghezza) e ingrandito SENZA smussare:
   i pixel si vedono davvero. Sopra: aberrazione cromatica RGB, strappi di glitch, scanline CRT, vignetta, scossoni.

   SCALETTA (secondi)
   0.0–0.6   Accensione CRT: lampo orizzontale, neve statica, ronzio.
   0.6–2.9   VIOLAZIONE: pioggia di esadecimali rossi, avvisi che lampeggiano («INTRUSIONE RILEVATA», «KERNEL PANIC»),
             dump di memoria che scorre, raffiche di glitch, colpi di basso distorto.
   2.9–5.3   L'OCCHIO: un occhio gigante a pixel si apre al centro, iride rossa con venature, pupilla a fessura che
             si dilata e scatta qua e là; intorno l'attacco: mirino che aggancia, comando sudo, decifratura del kernel
             con barra, password crackata carattere per carattere. Battito cardiaco che accelera.
   5.3–6.7   OVERRIDE: la pupilla si stringe, l'occhio implode ed esplode in migliaia di pixel; conto alla rovescia 3·2·1;
             il rosso diventa il colore di Jarvis.
   6.7–9.5   Il titolo J.A.R.V.I.S si compone a blocchi con glitch, sottotitolo, «ACCESSO CONSENTITO», lampo finale. */
(() => {
"use strict";
const FX = window.FX = window.FX || {};
const TAU = Math.PI * 2, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t;
const seg = (t, a, b) => clamp((t - a) / (b - a), 0, 1), eOut = t => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const rnd = (a, b) => a + Math.random() * (b - a), pick = a => a[Math.random() * a.length | 0];
const MONO = '"Share Tech Mono", Consolas, "Courier New", monospace', HEAD = 'Orbitron, "Share Tech Mono", monospace';
const T = { crt: .6, breach: .6, eye: 2.9, blink: 4.35, implode: 5.3, count: 5.55, title: 6.7, granted: 8.2, flash: 9.05, end: 9.5 };
const RED = [255, 28, 64];

/* ------------------------------------------------------------ suono: tutto sintetizzato, niente file */
function makeSound(ctx) {
  const none = { boom() {}, noise() {}, beat() {}, screech() {}, bit() {}, drone() {}, stop() {} };
  if (!ctx) return none;
  try {
    const out = ctx.createGain(); out.gain.value = .55;
    const sh = ctx.createWaveShaper(), curve = new Float32Array(1024);
    for (let i = 0; i < 1024; i++) { const x = i / 512 - 1; curve[i] = Math.tanh(x * 3.2); }
    sh.curve = curve; sh.oversample = "2x"; sh.connect(out); out.connect(ctx.destination);
    const nb = ctx.createBuffer(1, ctx.sampleRate * 1.5, ctx.sampleRate), nd = nb.getChannelData(0);
    for (let i = 0; i < nd.length; i++) nd[i] = Math.random() * 2 - 1;
    const now = () => ctx.currentTime;
    const env = (g, t, a, peak, d) => { g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + a); g.gain.exponentialRampToValueAtTime(0.0001, t + a + d); };
    const drones = [];
    return {
      drone(dur) {   // basso continuo che sale di tensione
        const t = now(), lp = ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.setValueAtTime(120, t); lp.frequency.linearRampToValueAtTime(900, t + dur * .55);
        lp.frequency.linearRampToValueAtTime(160, t + dur); lp.Q.value = 6;
        const g = ctx.createGain(); g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(.32, t + 1.2); g.gain.setValueAtTime(.32, t + dur - .8); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
        lp.connect(g).connect(sh);
        [41.2, 41.9, 55, 82.4].forEach((f, i) => { const o = ctx.createOscillator(); o.type = i === 3 ? "square" : "sawtooth"; o.frequency.setValueAtTime(f, t);
          o.frequency.linearRampToValueAtTime(f * 1.06, t + dur * .55); o.connect(lp); o.start(t); o.stop(t + dur); drones.push(o); });
      },
      noise(len = .12, freq = 2500, vol = .5) {   // raffica di glitch
        const t = now(), s = ctx.createBufferSource(); s.buffer = nb; const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = freq; bp.Q.value = .9;
        const g = ctx.createGain(); env(g, t, .004, vol, len); s.connect(bp).connect(g).connect(sh); s.start(t, Math.random()); s.stop(t + len + .05);
      },
      boom(vol = .9) {   // colpo di sub-basso
        const t = now(), o = ctx.createOscillator(); o.type = "sine"; o.frequency.setValueAtTime(110, t); o.frequency.exponentialRampToValueAtTime(28, t + .5);
        const g = ctx.createGain(); env(g, t, .005, vol, .6); o.connect(g).connect(sh); o.start(t); o.stop(t + .7); this.noise(.25, 180, .35);
      },
      beat(vol = .8) {   // battito cardiaco: tum-tum
        [0, .17].forEach((d, i) => { const t = now() + d, o = ctx.createOscillator(); o.type = "sine"; o.frequency.setValueAtTime(70, t); o.frequency.exponentialRampToValueAtTime(34, t + .16);
          const g = ctx.createGain(); env(g, t, .004, vol * (i ? .7 : 1), .2); o.connect(g).connect(out); o.start(t); o.stop(t + .3); });
      },
      screech(dur = .9) {   // stridio quando l'occhio si apre
        const t = now(), o = ctx.createOscillator(), o2 = ctx.createOscillator(), lfo = ctx.createOscillator(), lg = ctx.createGain();
        o.type = "sawtooth"; o2.type = "square"; o.frequency.setValueAtTime(900, t); o.frequency.exponentialRampToValueAtTime(3100, t + dur);
        o2.frequency.setValueAtTime(913, t); o2.frequency.exponentialRampToValueAtTime(3170, t + dur);
        lfo.frequency.value = 23; lg.gain.value = 120; lfo.connect(lg); lg.connect(o.frequency); lg.connect(o2.frequency);
        const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 2200; bp.Q.value = 2.5;
        const g = ctx.createGain(); env(g, t, .05, .22, dur); o.connect(bp); o2.connect(bp); bp.connect(g).connect(sh);
        [o, o2, lfo].forEach(x => { x.start(t); x.stop(t + dur + .1); });
      },
      bit(f) {   // bip a 8 bit
        const t = now(), o = ctx.createOscillator(); o.type = "square"; o.frequency.value = f || pick([220, 277, 330, 440, 554, 880, 1760]);
        const g = ctx.createGain(); env(g, t, .002, .09, .06); o.connect(g).connect(out); o.start(t); o.stop(t + .1);
      },
      stop() { drones.forEach(o => { try { o.stop(); } catch (_) {} }); },
    };
  } catch (_) { return none; }
}

/* ------------------------------------------------------------ testo a pixel netti (soglia sull'alfa) */
function pixelText(text, px, color, font = HEAD, weight = 900) {
  const c = document.createElement("canvas"), x = c.getContext("2d");
  x.font = `${weight} ${px}px ${font}`; const w = Math.ceil(x.measureText(text).width) + 4, h = Math.ceil(px * 1.3);
  c.width = w; c.height = h; x.font = `${weight} ${px}px ${font}`; x.textBaseline = "middle"; x.fillStyle = "#fff"; x.fillText(text, 2, h / 2);
  const id = x.getImageData(0, 0, w, h), d = id.data, [r, g, b] = color;
  for (let i = 0; i < d.length; i += 4) { const on = d[i + 3] > 110; d[i] = r; d[i + 1] = g; d[i + 2] = b; d[i + 3] = on ? 255 : 0; }
  x.putImageData(id, 0, 0); return c;
}

FX.horrorIntro = function ({ ctx = null, title = "J.A.R.V.I.S", subtitle = "", lang = "it" } = {}) {
  const EN = lang === "en";
  return new Promise(resolve => {
    const boot = document.getElementById("boot"), cv = document.getElementById("introCanvas"), c = cv.getContext("2d");
    ["introTitle", "introSub", "introChecks"].forEach(id => { const e = document.getElementById(id); if (e) e.textContent = ""; });
    boot.classList.add("running", "horror"); document.body.classList.add("horror-boot");
    const snd = makeSound(ctx);
    const ACC = FX.accent || [0, 229, 255];
    const buf = document.createElement("canvas"), b = buf.getContext("2d");          // mondo a bassa risoluzione
    const tint = document.createElement("canvas"), tc = tint.getContext("2d");      // copia per un canale di colore
    const eyeC = document.createElement("canvas"), ec = eyeC.getContext("2d");
    let W, H, BW, BH, K, done = false, t0 = performance.now(), last = t0, shake = 0, glitchT = 0, flash = 0;
    let vign = null, lines = null;
    function resize() {
      const dpr = Math.min(devicePixelRatio || 1, 1.5);
      W = cv.width = Math.round(innerWidth * dpr); H = cv.height = Math.round(innerHeight * dpr);
      BW = 400; BH = Math.round(BW * H / W); K = W / BW;
      buf.width = tint.width = BW; buf.height = tint.height = BH;
      vign = c.createRadialGradient(W / 2, H / 2, Math.min(W, H) * .25, W / 2, H / 2, Math.max(W, H) * .72);
      vign.addColorStop(0, "rgba(0,0,0,0)"); vign.addColorStop(1, "rgba(0,0,0,.85)");
      lines = document.createElement("canvas"); lines.width = 2; lines.height = Math.max(3, Math.round(K)); const lc = lines.getContext("2d");
      lc.fillStyle = "rgba(0,0,0,.42)"; lc.fillRect(0, 0, 2, Math.max(1, Math.round(K / 3)));
      lines = c.createPattern(lines, "repeat");
    }
    resize(); addEventListener("resize", resize);

    /* --------- materiale di scena */
    const HEX = "0123456789ABCDEF", GLY = "アイウエオカキクケコサシスセソタチツテトナニヌネノ01<>/\\#$%&*+=?!";
    const cols = Array.from({ length: 66 }, (_, i) => ({ x: i * 6 + 2, y: rnd(-120, 0), v: rnd(40, 130), len: 6 + (Math.random() * 14 | 0) }));
    const WARN = EN ? ["!! INTRUSION DETECTED !!", "KERNEL PANIC 0xDEADBEEF", "MEMORY CORRUPTED", "FIREWALL: BREACHED", "ROOTKIT ACTIVE",
                       "SEGFAULT @ 0x7FFE09A1", "CONTROL LOST", "PROTOCOL 7 · RED", "YOU ARE NOT ALONE"]
                    : ["!! INTRUSIONE RILEVATA !!", "KERNEL PANIC 0xDEADBEEF", "MEMORIA CORROTTA", "FIREWALL: VIOLATO", "ROOTKIT ATTIVO",
                       "SEGFAULT @ 0x7FFE09A1", "CONTROLLO PERSO", "PROTOCOLLO 7 · ROSSO", "NON SEI SOLO"];
    let warns = [], dump = [], nextWarn = T.breach, nextBit = T.breach, nextGlitch = .7;
    for (let i = 0; i < 40; i++) dump.push(hexLine());
    function hexLine() { let s = "0x" + (Math.random() * 0xFFFFFF | 0).toString(16).toUpperCase().padStart(6, "0") + " "; for (let i = 0; i < 6; i++) s += HEX[Math.random() * 16 | 0] + HEX[Math.random() * 16 | 0] + " "; return s; }
    const titleBmp = pixelText(title, 34, [255, 255, 255]);
    const titleRed = pixelText(title, 34, RED);
    const subBmp = pixelText(subtitle || "JUST A RATHER VERY INTELLIGENT SYSTEM", 8, ACC, MONO, 700);
    const grant = pixelText(EN ? "ACCESS GRANTED" : "ACCESSO CONSENTITO", 9, [57, 255, 136], MONO, 700);
    const CMD = "> sudo ./override --target=jarvis.core --payload=root --force";
    const PASS = "J4RV1S::R00T";
    const breachBmp = pixelText("SYSTEM BREACH", 26, RED);
    const digits = ["3", "2", "1"].map(d => pixelText(d, 90, [255, 255, 255]));
    let parts = null, look = { x: 0, y: 0, tx: 0, ty: 0, next: 0 };
    const fired = {};
    const once = (k, fn) => { if (!fired[k]) { fired[k] = 1; fn(); } };

    const skip = () => finish(true);
    boot.addEventListener("click", skip, { once: true });
    const keySkip = e => { if (e.key === "Escape" || e.key === " " || e.key === "Enter") finish(true); };
    addEventListener("keydown", keySkip);
    function finish(sk) {
      if (done) return; done = true; snd.stop();
      removeEventListener("keydown", keySkip); removeEventListener("resize", resize);
      boot.classList.add("hide"); boot.classList.remove("running");
      setTimeout(() => { boot.classList.remove("horror"); document.body.classList.remove("horror-boot"); c.clearRect(0, 0, W, H); }, 1000);
      resolve(sk);
    }
    snd.drone(T.end);

    /* --------- l'occhio, disegnato pixel per pixel */
    function drawEye(t, open, pupil, hueMix) {
      const ew = Math.round(BW * .46), eh = Math.round(ew * .46);
      eyeC.width = ew; eyeC.height = eh;
      const id = ec.createImageData(ew, eh), d = id.data, cx = ew / 2, cy = eh / 2, ir = eh * .43;
      const ix = cx + look.x * ew * .16, iy = cy + look.y * eh * .12;
      const col = (r, g, b2) => [lerp(r, ACC[0], hueMix), lerp(g, ACC[1], hueMix), lerp(b2, ACC[2], hueMix)];
      for (let y = 0; y < eh; y++) for (let x = 0; x < ew; x++) {
        const nx = (x - cx) / (ew / 2), ny = (y - cy) / (eh / 2), lid = (1 - nx * nx) * open;
        if (Math.abs(ny) > lid) continue;
        const i = (y * ew + x) * 4, edge = Math.abs(ny) > lid - .09;
        const dx = x - ix, dy = y - iy, r = Math.hypot(dx, dy), a = Math.atan2(dy, dx);
        let c3;
        if (edge) c3 = [60, 0, 8];
        else if (r < ir) {
          const slit = Math.abs(dx) < ir * pupil * Math.sqrt(Math.max(0, 1 - (dy / ir) ** 2));
          if (slit) c3 = [0, 0, 0];
          else { const streak = .55 + .45 * Math.sin(a * 23 + r * .9) * Math.sin(a * 7 - t * 2), k = r / ir;
            c3 = col(lerp(255, 120, k) * streak + 40, lerp(40, 0, k) * streak, lerp(60, 10, k) * streak);
            if (k > .9) c3 = [20, 0, 4]; }
          if (r < 2.2 && Math.abs(dx + ir * .35) < 2 && Math.abs(dy + ir * .35) < 2) c3 = [255, 255, 255];
        } else {
          const vein = Math.sin(a * 13 + r * .35 + Math.sin(r * .2) * 2) > .93 && r > ir * 1.2;
          const shade = 1 - Math.abs(nx) * .7 - Math.abs(ny) * .4;
          c3 = vein ? [190, 10, 30] : [lerp(40, 210, shade), lerp(10, 190, shade), lerp(12, 180, shade)];
        }
        d[i] = c3[0]; d[i + 1] = c3[1]; d[i + 2] = c3[2]; d[i + 3] = 255;
      }
      ec.putImageData(id, 0, 0);
      return { w: ew, h: eh, d };
    }

    /* --------- glitch sul canvas finale: strappi orizzontali */
    function tear(n, maxDx) {
      for (let i = 0; i < n; i++) {
        const y = Math.random() * H | 0, h = rnd(2, H * .06) | 0, dx = rnd(-maxDx, maxDx) * K;
        c.drawImage(cv, 0, y, W, h, dx, y, W, h);
        if (Math.random() < .35) { c.fillStyle = Math.random() < .5 ? `rgba(${RED},.35)` : `rgba(${ACC},.3)`; c.fillRect(0, y, W, Math.max(1, h / 4)); }
      }
    }
    /* --------- canale colorato (per l'aberrazione cromatica) */
    function channel(color) {
      tc.globalCompositeOperation = "copy"; tc.drawImage(buf, 0, 0);
      tc.globalCompositeOperation = "multiply"; tc.fillStyle = color; tc.fillRect(0, 0, BW, BH);
      tc.globalCompositeOperation = "destination-in"; tc.drawImage(buf, 0, 0); tc.globalCompositeOperation = "source-over";
      return tint;
    }
    const center = (bmp, y, a = 1, sc = 1, dx = 0) => { b.globalAlpha = a; b.drawImage(bmp, Math.round(BW / 2 - bmp.width * sc / 2 + dx), Math.round(y - bmp.height * sc / 2), Math.round(bmp.width * sc), Math.round(bmp.height * sc)); b.globalAlpha = 1; };

    /* --------- interfaccia di attacco attorno all'occhio: mirino, comando, decifratura, password crackata */
    function hackUI(t, tt, ex, ey, ew, eh) {
      const G = "57,255,136", A = ACC.join(","), pad = lerp(40, 6, eOut(seg(tt, .2, 1.1))) | 0;
      // mirino che si stringe sul bersaglio
      const x0 = ex - pad, y0 = ey - pad, x1 = ex + ew + pad, y1 = ey + eh + pad, L = 12;
      b.fillStyle = tt > 1.1 && ((t * 8) | 0) % 2 ? `rgb(${RED})` : `rgb(${G})`;
      [[x0, y0, 1, 1], [x1, y0, -1, 1], [x0, y1, 1, -1], [x1, y1, -1, -1]].forEach(([x, y, sx, sy]) => {
        b.fillRect(sx > 0 ? x : x - L, y - (sy > 0 ? 0 : 1), L, 1); b.fillRect(x - (sx > 0 ? 0 : 1), sy > 0 ? y : y - L, 1, L); });
      // linea di scansione che passa sull'occhio
      const sy = ey + ((tt * 1.6) % 1) * eh;
      b.fillStyle = `rgba(${G},.55)`; b.fillRect(ex, sy | 0, ew, 1); b.fillStyle = `rgba(${G},.12)`; b.fillRect(ex, (sy | 0) - 6, ew, 6);
      // etichette del bersaglio
      b.font = `6px ${MONO}`; b.textBaseline = "top"; b.fillStyle = `rgb(${G})`;
      b.fillText(EN ? "TARGET: JARVIS.CORE" : "TARGET: NUCLEO.JARVIS", x0, y0 - 9);
      b.fillText((EN ? "BIOMETRICS 0x" : "BIOMETRIA 0x") + ((t * 977) % 65536 | 0).toString(16).toUpperCase().padStart(4, "0"), x1 - 64, y0 - 9);
      b.fillText(tt > 1.1 ? (EN ? "LOCK ■ ACQUIRED" : "LOCK ■ AGGANCIATO") : (EN ? "LOCK □ SEARCHING…" : "LOCK □ RICERCA…"), x0, y1 + 3);
      b.fillText(`X:${(look.x * 999 | 0)} Y:${(look.y * 999 | 0)}`, x1 - 44, y1 + 3);
      // comando digitato in alto
      const n = Math.min(CMD.length, (tt * 34) | 0);
      b.font = `7px ${MONO}`; b.fillStyle = `rgb(${G})`; b.fillText(CMD.slice(0, n) + (((t * 4) | 0) % 2 ? "█" : ""), 8, 8);
      // decifratura con barra
      const p = clamp(seg(t, T.eye + .4, T.implode - .15), 0, 1), cells = 24, full = Math.round(p * cells);
      const by = 20, bar = "[" + "█".repeat(full) + "░".repeat(cells - full) + "] " + String(Math.round(p * 100)).padStart(3) + "%";
      b.font = `7px ${MONO}`; const label = EN ? "DECRYPTING KERNEL " : "DECIFRO KERNEL ", tw = b.measureText(label + bar).width;
      b.fillStyle = `rgb(${A})`; b.fillText(label, 8, by); b.fillStyle = `rgb(${G})`; b.fillText(bar, 8 + b.measureText(label).width, by);
      // password che si cracca carattere per carattere
      const ok = Math.floor(seg(t, T.eye + .8, T.implode - .2) * PASS.length);
      let pw = ""; for (let i = 0; i < PASS.length; i++) pw += i < ok ? PASS[i] : GLY[Math.random() * GLY.length | 0];
      const pl = "PASSWORD: ", pw2 = b.measureText(pl + pw).width;
      b.fillStyle = `rgb(${A})`; b.fillText(pl, 8, by + 10); b.fillStyle = ok >= PASS.length ? `rgb(${G})` : `rgb(${RED})`;
      b.fillText(pw, 8 + b.measureText(pl).width, by + 10);
      if (ok > (look.lastOk || 0)) { look.lastOk = ok; snd.bit(1200 + ok * 90); }
    }

    function frame(now) {
      if (done) return;
      const t = (now - t0) / 1000, dt = Math.min(.05, (now - last) / 1000); last = now;
      if (t >= T.end) return finish(false);
      b.fillStyle = "#000"; b.fillRect(0, 0, BW, BH);
      b.textBaseline = "top";

      /* 1 — accensione CRT */
      if (t < T.crt) {
        const k = seg(t, 0, T.crt), h = Math.max(1, BH * eOut(seg(t, .15, T.crt)));
        once("crt", () => { snd.noise(.5, 600, .5); snd.bit(110); });
        const id = b.createImageData(BW, BH), d = id.data;
        for (let i = 0; i < d.length; i += 4) { const v = Math.random() * 255 * (1 - k) * .8; d[i] = v; d[i + 1] = v; d[i + 2] = v; d[i + 3] = 255; }
        b.putImageData(id, 0, 0);
        b.fillStyle = `rgba(255,255,255,${1 - k * .6})`; b.fillRect(0, BH / 2 - h / 2, BW, Math.max(1, Math.min(h, 2 + k * 6)));
      }

      /* 2 — violazione: pioggia, avvisi, dump (resta sotto anche dopo, sempre più debole) */
      if (t >= T.breach && t < T.title + .4) {
        const fade = 1 - seg(t, T.implode, T.title + .4), red = `rgba(${RED},`;
        b.font = `8px ${MONO}`;
        cols.forEach(cl => {
          cl.y += cl.v * dt * (t > T.eye ? .55 : 1);
          if (cl.y - cl.len * 8 > BH) { cl.y = rnd(-40, 0); cl.v = rnd(40, 130); }
          for (let j = 0; j < cl.len; j++) {
            const y = cl.y - j * 8; if (y < -8 || y > BH) continue;
            b.fillStyle = j === 0 ? `rgba(255,220,225,${.9 * fade})` : red + (.75 * (1 - j / cl.len) * fade) + ")";
            b.fillText(Math.random() < .08 ? pick(GLY) : GLY[(j * 7 + (cl.x | 0)) % GLY.length], cl.x, y);
          }
        });
        // dump di memoria a destra
        if (Math.random() < .5) { dump.shift(); dump.push(hexLine()); }
        b.fillStyle = `rgba(${RED},${.5 * fade})`; b.font = `6px ${MONO}`;
        dump.forEach((s, i) => b.fillText(s, BW - 118, 4 + i * 6));
        // avvisi che lampeggiano
        if (t > nextWarn && t < T.implode) { nextWarn = t + rnd(.18, .45);
          warns.push({ s: pick(WARN), x: rnd(6, BW * .45), y: rnd(38, BH - 40), t, life: rnd(.5, 1.1) }); snd.bit(); if (warns.length > 6) warns.shift(); }
        warns = warns.filter(w => t - w.t < w.life);
        warns.forEach(w => { if (((t * 12) | 0) % 3 === 0) return;
          b.font = `bold 8px ${MONO}`; const tw = b.measureText(w.s).width + 8;
          b.fillStyle = `rgba(${RED},.85)`; b.fillRect(w.x, w.y, tw, 12); b.fillStyle = "#000"; b.fillText(w.s, w.x + 4, w.y + 2); });
        if (t > nextBit && t < T.eye) { nextBit = t + rnd(.07, .16); snd.bit(); }
        if (t < T.eye) {
          const fl = Math.random() < .85 ? 1 : 0;
          center(breachBmp, BH * .5, fl, 1, Math.random() < .2 ? rnd(-8, 8) : 0);
          once("breachBoom", () => { snd.boom(); shake = 1; glitchT = .35; });
        }
      }

      /* 3 — l'occhio */
      if (t >= T.eye && t < T.implode + .25) {
        once("eye", () => { snd.screech(1.1); snd.boom(.7); shake = .8; glitchT = .4; });
        const tt = t - T.eye;
        let open = eOut(seg(t, T.eye, T.eye + .7));
        const bl = seg(t, T.blink, T.blink + .22); if (bl > 0 && bl < 1) open *= Math.abs(1 - bl * 2);
        if (t > T.implode) open *= 1 - seg(t, T.implode, T.implode + .25);
        if (now > look.next) { look.next = now + rnd(260, 900); look.tx = rnd(-1, 1); look.ty = rnd(-.8, .8); }
        look.x += (look.tx - look.x) * Math.min(1, dt * 22); look.y += (look.ty - look.y) * Math.min(1, dt * 22);
        const pupil = t < T.implode ? lerp(.16, .5, .5 + .5 * Math.sin(tt * 2.3)) : lerp(.5, .03, seg(t, T.implode - .2, T.implode + .1));
        const mix = seg(t, T.implode - .3, T.implode + .2);
        const E = drawEye(tt, Math.max(.02, open), pupil, mix);
        const ex = Math.round(BW / 2 - E.w / 2) + (Math.random() < .08 ? rnd(-4, 4) | 0 : 0), ey = Math.round(BH * .47 - E.h / 2);
        b.drawImage(eyeC, ex, ey);
        // battito
        const beatEvery = lerp(.75, .32, seg(t, T.eye, T.implode));
        if (!look.beatAt || t - look.beatAt > beatEvery) { look.beatAt = t; snd.beat(); shake = Math.max(shake, .25); }
        if (t < T.implode) hackUI(t, tt, ex, ey, E.w, E.h);
        // l'occhio implode → pixel che volano via
        if (t >= T.implode && !parts) {
          parts = [];
          for (let y = 0; y < E.h; y += 2) for (let x = 0; x < E.w; x += 2) {
            const i = (y * E.w + x) * 4; if (E.d[i + 3] < 200) continue;
            const a = Math.atan2(y - E.h / 2, x - E.w / 2), sp = rnd(60, 260);
            parts.push({ x: ex + x, y: ey + y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, r: E.d[i], g: E.d[i + 1], b: E.d[i + 2] });
          }
          snd.boom(1); snd.noise(.6, 1200, .6); shake = 1.4; glitchT = .5; flash = .6;
        }
      }
      if (parts) {
        const k = 1 - seg(t, T.implode, T.title + .6);
        parts.forEach(p => { p.x += p.vx * dt; p.y += p.vy * dt; p.vx *= .985; p.vy = p.vy * .985 + 30 * dt;
          b.fillStyle = `rgba(${lerp(p.r, ACC[0], .6) | 0},${lerp(p.g, ACC[1], .6) | 0},${lerp(p.b, ACC[2], .6) | 0},${k})`; b.fillRect(p.x | 0, p.y | 0, 2, 2); });
      }

      /* 4 — conto alla rovescia */
      if (t >= T.count && t < T.title) {
        const step = Math.min(2, ((t - T.count) / ((T.title - T.count) / 3)) | 0), loc = ((t - T.count) / ((T.title - T.count) / 3)) % 1;
        once("c" + step, () => { snd.bit(step === 2 ? 1760 : 880); snd.noise(.08, 4000, .4); glitchT = .12; shake = .5; });
        center(digits[step], BH * .5, 1 - loc * .7, lerp(1.25, .9, eOut(loc)), Math.random() < .15 ? rnd(-5, 5) : 0);
      }

      /* 5 — titolo */
      if (t >= T.title) {
        once("title", () => { snd.boom(1); snd.noise(.4, 300, .5); shake = 1.1; glitchT = .45; flash = .5; });
        const k = seg(t, T.title, T.title + .9), y = BH * .44;
        // costruzione a colonne di blocchi
        const cols2 = Math.ceil(titleBmp.width * eOut(k));
        const tx = Math.round(BW / 2 - titleBmp.width / 2), ty = Math.round(y - titleBmp.height / 2);
        for (let x = 0; x < cols2; x += 4) {
          const off = k < 1 && Math.random() < .25 ? rnd(-6, 6) | 0 : 0;
          b.drawImage(titleRed, x, 0, 4, titleRed.height, tx + x + 2, ty + off + 1, 4, titleRed.height);
          b.drawImage(titleBmp, x, 0, 4, titleBmp.height, tx + x, ty + off, 4, titleBmp.height);
        }
        // "beta"
        if (k >= 1) { b.font = `bold 7px ${MONO}`; b.fillStyle = `rgb(${ACC})`; b.fillText("beta", tx + titleBmp.width + 2, ty + 4); }
        const ks = seg(t, T.title + .7, T.title + 1.4);
        if (ks > 0) { b.save(); b.beginPath(); b.rect(0, 0, BW / 2 - subBmp.width / 2 + subBmp.width * ks, BH); b.clip(); center(subBmp, y + titleBmp.height * .62, 1); b.restore(); }
        // linee che incorniciano
        const lw = BW * .36 * eOut(seg(t, T.title + .3, T.title + 1.1));
        b.fillStyle = `rgba(${ACC},.8)`; b.fillRect(BW / 2 - lw, y - titleBmp.height * .75, lw * 2, 1); b.fillRect(BW / 2 - lw, y + titleBmp.height * .95, lw * 2, 1);
        if (t >= T.granted) {
          once("granted", () => { snd.bit(1319); setTimeout(() => snd.bit(1760), 90); });
          center(grant, y + titleBmp.height * 1.35, ((t * 5) | 0) % 2 || t > T.granted + .6 ? 1 : 0);
        }
        if (t >= T.flash) once("flash", () => { flash = 1; snd.noise(.3, 5000, .3); });
      }

      /* --------- composizione finale con pixel veri + aberrazione cromatica */
      shake = Math.max(0, shake - dt * 3); glitchT = Math.max(0, glitchT - dt); flash = Math.max(0, flash - dt * 2.4);
      if (t > nextGlitch && t < T.flash) { nextGlitch = t + rnd(.35, 1.1); glitchT = Math.max(glitchT, rnd(.05, .18)); if (t > T.breach) snd.noise(rnd(.04, .12), rnd(800, 5000), .3); }
      const sx = (Math.random() - .5) * shake * 14 * K / 4, sy = (Math.random() - .5) * shake * 10 * K / 4;
      const ab = (glitchT > 0 ? 3 : .8) + shake * 2;
      c.imageSmoothingEnabled = false;
      c.globalCompositeOperation = "source-over"; c.fillStyle = "#000"; c.fillRect(0, 0, W, H);
      c.globalCompositeOperation = "lighter";
      c.drawImage(channel("#ff0000"), sx - ab * K / 3, sy, W, H);
      c.drawImage(channel("#00ff00"), sx, sy, W, H);
      c.drawImage(channel("#0000ff"), sx + ab * K / 3, sy + (glitchT > 0 ? K / 2 : 0), W, H);
      c.globalCompositeOperation = "source-over";
      if (glitchT > 0) tear(4 + (glitchT * 30 | 0), 22);
      c.fillStyle = lines; c.fillRect(0, 0, W, H);
      c.fillStyle = vign; c.fillRect(0, 0, W, H);
      if (Math.random() < .06) { c.fillStyle = "rgba(255,255,255,.04)"; c.fillRect(0, 0, W, H); }
      if (flash > 0) { c.fillStyle = `rgba(255,255,255,${flash})`; c.fillRect(0, 0, W, H); }
      if (t > T.flash) { c.fillStyle = `rgba(0,0,0,${seg(t, T.flash + .1, T.end)})`; c.fillRect(0, 0, W, H); }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
};
})();
