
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

# Segundos que cada trozo de un vídeo largo empieza antes de donde acabó
# el anterior: así una frase cortada en el límite se vuelve a oír entera.
CHUNK_OVERLAP = 10.0


def load_audio(media_path, start=None, duration=None):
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
        *(["-ss", f"{float(start):.3f}"] if start else []),
        "-i", str(media_path),
        *(["-t", f"{float(duration):.3f}"] if duration else []),
        # Solo la pista 1 de OBS (la mezcla). Si grabas varias pistas,
        # FFmpeg podría elegir otra (p. ej. solo Discord o solo juego).
        "-map", "0:a:0",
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

    if audio.size == 0 and start is None:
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

    def transcribe_long(self, media_path, duration, chunk_seconds=600,
                        progress=None, should_stop=None, resume=None,
                        checkpoint=None):
        """Transcribir un vídeo largo por trozos de 10 minutos.

        Cargar 3 horas de audio de golpe ocuparía ~700 MB de memoria.
        progress(fracción) se llama tras cada trozo.

        resume: {"offset", "segments", "language"} de una transcripción
        a medias (se sigue desde offset). checkpoint(estado) se llama
        tras cada trozo con ese mismo formato, para poder guardarlo.
        """
        segments = list((resume or {}).get("segments") or [])
        language = (resume or {}).get("language") or self.language
        offset = float((resume or {}).get("offset") or 0.0)
        duration = float(duration)
        if offset and progress:
            progress(min(1.0, offset / duration))

        # Hasta dónde llega lo ya transcrito: lo del solape que ya se
        # tenía no se repite.
        kept_until = segments[-1]["end"] if segments else 0.0

        while offset < duration:
            if should_stop and should_stop():
                raise InterruptedError("Análisis cancelado.")

            length = min(chunk_seconds, duration - offset)
            start = max(0.0, offset - CHUNK_OVERLAP) if offset else 0.0
            end = offset + length
            last = end >= duration
            audio = load_audio(media_path, start=start, duration=end - start)

            if audio.size:
                with self._lock:
                    self._ensure_model()
                    try:
                        part = self._run_audio(audio, should_stop)
                    except InterruptedError:
                        raise
                    except Exception:
                        if self._device != "cuda":
                            raise
                        self._model = None
                        self._load("cpu")
                        part = self._run_audio(audio, should_stop)

                language = part["language"]
                for segment in part["segments"]:
                    segment["start"] += start
                    segment["end"] += start
                    for word in segment["words"]:
                        word["start"] += start
                        word["end"] += start
                    # Ya transcrito en el trozo anterior.
                    if segment["start"] < kept_until - 0.05:
                        continue
                    # Puede estar cortado por el final del trozo, y el
                    # siguiente lo oye entero: se deja para él.
                    if not last and segment["start"] >= end - CHUNK_OVERLAP \
                            and segment["end"] > end - 0.5:
                        continue
                    segments.append(segment)
                    kept_until = segment["end"]

            offset += length
            if checkpoint:
                checkpoint({
                    "offset": offset, "segments": segments,
                    "language": language,
                })
            if progress:
                progress(min(1.0, offset / duration))

        return {"language": language, "segments": segments}

    def _run(self, media_path):
        return self._run_audio(load_audio(media_path))

    def _run_audio(self, audio, should_stop=None):
        segments, info = self._model.transcribe(
            audio,
            language=self.language,
            beam_size=5 if self._device == "cuda" else 1,
            vad_filter=True,
            word_timestamps=True,
            # Evita que Whisper repita frases en bucle.
            condition_on_previous_text=False,
        )

        result = []

        for segment in segments:
            # Whisper va decodificando según se leen los segmentos:
            # así una pausa no espera a que acabe el trozo entero.
            if should_stop and should_stop():
                raise InterruptedError("Pausado.")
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
