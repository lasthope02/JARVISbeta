"""Sintesi vocale: Kokoro (locale, naturale) e Edge TTS (online, veloce), più la voce del browser come ultima risorsa.

- Kokoro usa la versione ONNX (kokoro-onnx): niente PyTorch, il modello (~340 MB) si scarica al primo avvio.
- Se è installato onnxruntime-directml, Kokoro usa la SCHEDA VIDEO (molto più veloce).
- All'avvio misura quanto è veloce Kokoro su questo PC: in modalità "auto", se è troppo lento per
  parlare senza pause, usa Edge.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid

import httpx

import config

log = logging.getLogger("jarvis.tts")

MODELS_DIR = config.BASE / "models"
MODEL_URLS = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
LANG = {"i": "it", "a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "p": "pt-br", "j": "ja", "z": "cmn", "h": "hi"}
MAX_RTF = 0.6  # Kokoro deve generare 1 secondo di voce in meno di 0,6 secondi per parlare senza pause


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>|~]+", "", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)
    text = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", text)
    # il suo nome si pronuncia «giàrvis» (le voci italiane leggerebbero «iarvis» o lo sillaberebbero lettera per lettera)
    text = re.sub(r"\bJ\.\s?A\.\s?R\.\s?V\.\s?I\.\s?S\b\.?", "Giàrvis", text, flags=re.I)
    text = re.sub(r"\bjarvis\b", "Giàrvis", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _download_models():
    MODELS_DIR.mkdir(exist_ok=True)
    for name, url in MODEL_URLS.items():
        dest = MODELS_DIR / name
        if dest.exists() and dest.stat().st_size > 1_000_000:
            continue
        log.info("Scarico il modello vocale %s (solo la prima volta, attendere)...", name)
        tmp = dest.with_suffix(".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
            r.raise_for_status()
            total, done, last = int(r.headers.get("content-length", 0)), 0, -10
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    done += len(chunk)
                    if total and (pct := done * 100 // total) >= last + 10:
                        last = pct
                        log.info("   %s: %d%%", name, pct)
        tmp.replace(dest)


class TTS:
    def __init__(self):
        self._kokoro = None
        self.kokoro_device = ""
        self.kokoro_rtf: float | None = None  # secondi di calcolo per secondo di voce
        self.edge_ok = False
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ avvio
    def init(self):
        try:
            import edge_tts  # noqa: F401
            self.edge_ok = True
        except ImportError:
            pass
        if config.TTS_ENGINE in ("auto", "kokoro"):
            try:
                self._load_kokoro()
            except ImportError:
                log.info("Kokoro non installato (pip install -r requirements-kokoro.txt per la voce locale)")
            except Exception as e:  # noqa: BLE001
                log.warning("Kokoro non disponibile (%s)", e)
        log.info("Voce: %s%s", self.engine,
                 f" (Kokoro su {self.kokoro_device}: {self.kokoro_rtf:.2f}s di calcolo per 1s di voce)" if self._kokoro else "")

    def _load_kokoro(self):
        import onnxruntime as ort
        from kokoro_onnx import Kokoro
        _download_models()
        model = str(MODELS_DIR / "kokoro-v1.0.onnx")
        voices = str(MODELS_DIR / "voices-v1.0.bin")
        avail = ort.get_available_providers()
        opts = ort.SessionOptions()
        try:
            import psutil
            opts.intra_op_num_threads = max(1, psutil.cpu_count(logical=False) or os.cpu_count() or 4)
        except Exception:  # noqa: BLE001
            pass
        providers = ["CPUExecutionProvider"]
        self.kokoro_device = "processore"
        for gpu, label in (("CUDAExecutionProvider", "scheda video NVIDIA"), ("DmlExecutionProvider", "scheda video")):
            if gpu in avail:
                providers = [gpu, "CPUExecutionProvider"]
                self.kokoro_device = label
                break
        session = ort.InferenceSession(model, sess_options=opts, providers=providers)
        self._kokoro = Kokoro.from_session(session, voices)
        # prova di velocità (serve anche a "scaldare" il modello)
        self._kokoro.create("Sistemi pronti.", voice="im_nicola", lang="it")
        t0 = time.time()
        samples, sr = self._kokoro.create("Buonasera signore, tutti i sistemi sono operativi.", voice="im_nicola", lang="it")
        self.kokoro_rtf = (time.time() - t0) / max(0.1, len(samples) / sr)

    # ------------------------------------------------------------ scelta del motore
    @property
    def kokoro_fast(self) -> bool:
        return self._kokoro is not None and (self.kokoro_rtf or 9) <= MAX_RTF

    @property
    def engine(self) -> str:
        """Il motore effettivamente usato adesso."""
        try:
            import settings
            choice = settings.get("voice", "engine")
        except Exception:  # noqa: BLE001
            choice = "auto"
        if choice == "kokoro" and self._kokoro:
            return "kokoro"
        if choice == "edge" and self.edge_ok:
            return "edge"
        if self.kokoro_fast:
            return "kokoro"
        if self.edge_ok:
            return "edge"
        return "kokoro" if self._kokoro else "browser"

    @property
    def available(self) -> list[str]:
        return [e for e, ok in (("kokoro", self._kokoro is not None), ("edge", self.edge_ok)) if ok]

    def info(self) -> dict:
        return {"engine": self.engine, "available": self.available, "kokoro_device": self.kokoro_device,
                "kokoro_rtf": round(self.kokoro_rtf, 2) if self.kokoro_rtf else None, "kokoro_fast": self.kokoro_fast}

    # ------------------------------------------------------------ sintesi
    def _kokoro_synth(self, text: str, path):
        import soundfile as sf
        import settings
        v = settings.load()["voice"]
        voice = v["kokoro_voice"] or config.KOKORO_VOICE
        lang = LANG.get(voice[:1], LANG.get(config.KOKORO_LANG, "it"))
        samples, sr = self._kokoro.create(text, voice=voice, speed=v["speed"], lang=lang)
        sf.write(str(path), samples, sr)

    async def synth(self, text: str) -> str | None:
        """Restituisce l'URL dell'audio generato, oppure None (il browser parlerà da solo)."""
        text = clean_for_speech(text)
        engine = self.engine
        if not text or engine == "browser":
            return None
        ext = "wav" if engine == "kokoro" else "mp3"
        cache = None
        if len(text) <= 90:   # frasi brevi e ricorrenti ("Fatto.", "In pausa."): sintetizzate una volta sola
            import hashlib
            import settings
            v = settings.load()["voice"]
            key = f"{engine}|{v['kokoro_voice'] if engine == 'kokoro' else v['edge_voice']}|{v['speed']}|{v['pitch']}|{text}"
            cache = config.AUDIO_DIR / f"c_{hashlib.sha1(key.encode()).hexdigest()[:20]}.{ext}"
            if cache.exists() and cache.stat().st_size > 0:
                return f"/audio/{cache.name}"
        path = cache or config.AUDIO_DIR / f"{uuid.uuid4().hex}.{ext}"
        try:
            if engine == "kokoro":
                async with self._lock:  # una sintesi alla volta: il modello usa già tutti i core
                    await asyncio.to_thread(self._kokoro_synth, text, path)
            else:
                import edge_tts
                import settings
                v = settings.load()["voice"]
                await edge_tts.Communicate(text, v["edge_voice"] or config.EDGE_VOICE,
                                           rate=f"{round((v['speed'] - 1) * 100):+d}%",
                                           pitch=f"{v['pitch']:+d}Hz").save(str(path))
        except Exception as e:  # noqa: BLE001
            log.warning("Sintesi vocale fallita (%s): uso la voce del browser", e)
            return None
        self._cleanup()
        return f"/audio/{path.name}"

    async def synth_robot(self, text: str) -> str | None:
        """Voce d'avvio profonda e robotica: Edge maschile, molto grave e lenta (l'effetto metallico lo aggiunge il browser)."""
        text = clean_for_speech(text)
        if not text:
            return None
        path = config.AUDIO_DIR / f"{uuid.uuid4().hex}.mp3"
        try:
            import edge_tts
            import settings
            voice = config.env("ROBOT_VOICE_EN", "en-GB-RyanNeural") if settings.en() else config.env("ROBOT_VOICE", "it-IT-DiegoNeural")
            await edge_tts.Communicate(text, voice, rate="+4%",
                                       pitch="-22Hz").save(str(path))
            return f"/audio/{path.name}"
        except Exception as e:  # noqa: BLE001
            log.info("voce robotica non disponibile (%s): uso la voce normale", e)
            return await self.synth(text)

    async def prewarm(self, phrases: list[str]):
        """All'avvio prepara in sottofondo le frasi più usate: poi partono all'istante."""
        await asyncio.sleep(8)
        for p in phrases:
            try:
                await self.synth(p)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _cleanup(max_age: int = 3600):
        now = time.time()
        for f in config.AUDIO_DIR.iterdir():
            try:
                limit = 7 * 86400 if f.name.startswith("c_") else max_age   # la cache dura una settimana
                if now - f.stat().st_mtime > limit:
                    f.unlink(missing_ok=True)
            except OSError:
                pass
