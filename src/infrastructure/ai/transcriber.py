
"""Transcripción local con faster-whisper.

El modelo se descarga de internet la primera vez (small ≈ 460 MB) y
después funciona sin conexión. Usa la GPU NVIDIA si está disponible y,
si falla, la CPU.
"""

import subprocess
import threading

import imageio_ffmpeg
import numpy as np


SAMPLE_RATE = 16000


def load_audio(media_path):
    """Extraer el audio a 16 kHz mono con FFmpeg.

    faster-whisper decodifica con PyAV, y sus versiones nuevas (15+)
    rompen con el error "open() got an unexpected keyword argument
    'metadata_errors'". Usando el FFmpeg que ya trae la app evitamos
    depender de la versión de PyAV instalada.
    """
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-i", str(media_path),
        "-vn",
        "-ac", "1",
        "-ar", str(SAMPLE_RATE),
        "-f", "f32le",
        "-",
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            "No se pudo extraer el audio del clip: "
            + (message[-300:] or "error desconocido")
        )

    audio = np.frombuffer(result.stdout, dtype=np.float32)

    if audio.size == 0:
        raise RuntimeError("El clip no tiene pista de audio.")

    return audio


class Transcriber:

    def __init__(self, model_name="small", language="es"):
        self.model_name = model_name
        self.language = language or None

        self._model = None
        self._device = None
        self._lock = threading.Lock()

    @property
    def device(self):
        return self._device

    def _load(self, device):
        from faster_whisper import WhisperModel

        compute_type = "float16" if device == "cuda" else "int8"
        self._model = WhisperModel(
            self.model_name, device=device, compute_type=compute_type
        )
        self._device = device

    def _ensure_model(self):
        if self._model is not None:
            return

        try:
            self._load("cuda")
        except Exception:
            self._load("cpu")

    def transcribe(self, media_path):
        """Devolver {"language", "segments": [{start, end, text, words}]}."""
        with self._lock:
            self._ensure_model()

            try:
                return self._run(media_path)
            except Exception:
                if self._device != "cuda":
                    raise
                # Las librerías de CUDA pueden faltar y solo fallar al
                # transcribir: repetir en la CPU.
                self._model = None
                self._load("cpu")
                return self._run(media_path)

    def _run(self, media_path):
        segments, info = self._model.transcribe(
            load_audio(media_path),
            language=self.language,
            beam_size=5 if self._device == "cuda" else 1,
            vad_filter=True,
            word_timestamps=True,
            # Evita que Whisper repita frases en bucle.
            condition_on_previous_text=False,
        )

        result = []

        for segment in segments:
            words = [
                {
                    "word": word.word.strip(),
                    "start": float(word.start),
                    "end": float(word.end),
                }
                for word in (segment.words or [])
                if word.word.strip()
            ]

            result.append({
                "start": float(segment.start),
                "end": float(segment.end),
                "text": segment.text.strip(),
                "words": words,
            })

        return {"language": info.language, "segments": result}
