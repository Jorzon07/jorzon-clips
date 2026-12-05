"""Transcripciones de directos completos guardadas en disco.

Transcribir 3 horas con Whisper tarda bastante: el análisis del directo
y el vídeo de YouTube comparten la misma transcripción.
"""

import hashlib
import json
from pathlib import Path

from src.infrastructure.app_logging import get_logger
from src.infrastructure.paths import DATA_DIR


log = get_logger("transcripts")

CACHE_DIR = DATA_DIR / "cache" / "transcripts"


def _key(media_path, model, language):
    path = Path(media_path)
    try:
        stat = path.stat()
        stamp = f"{stat.st_size}:{int(stat.st_mtime)}"
    except OSError:
        stamp = "?"
    text = f"{path.resolve()}|{stamp}|{model}|{language}"
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]


def load_transcript(media_path, model, language):
    """La transcripción guardada, o None si no hay."""
    path = CACHE_DIR / f"{_key(media_path, model, language)}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_transcript(media_path, model, language, transcript):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = CACHE_DIR / f"{_key(media_path, model, language)}.json"
        path.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        log.warning("No se pudo guardar la transcripción: %s", error)


def delete_transcript(media_path, model, language):
    for suffix in (".json", ".partial.json"):
        try:
            (CACHE_DIR / f"{_key(media_path, model, language)}{suffix}").unlink()
        except OSError:
            pass


def _partial_path(media_path, model, language):
    return CACHE_DIR / f"{_key(media_path, model, language)}.partial.json"


def load_partial(media_path, model, language):
    """Transcripción a medias (al pausar o cerrar la app), o None."""
    try:
        data = json.loads(
            _partial_path(media_path, model, language).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("offset") else None


def save_partial(media_path, model, language, state):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = _partial_path(media_path, model, language)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    except OSError as error:
        log.warning("No se pudo guardar la transcripción a medias: %s", error)


def get_or_transcribe(transcriber, media_path, duration, model, language,
                      progress=None, should_stop=None):
    """Usar la transcripción guardada o transcribir y guardarla."""
    cached = load_transcript(media_path, model, language)
    if cached is not None:
        log.info("Transcripción reutilizada: %s", Path(media_path).name)
        if progress:
            progress(1.0)
        return cached
    partial = load_partial(media_path, model, language)
    if partial:
        log.info(
            "Transcripción retomada en el minuto %d: %s",
            int(partial["offset"] // 60), Path(media_path).name,
        )
    transcript = transcriber.transcribe_long(
        media_path, duration, progress=progress, should_stop=should_stop,
        resume=partial,
        checkpoint=lambda state: save_partial(media_path, model, language, state),
    )
    save_transcript(media_path, model, language, transcript)
    try:
        _partial_path(media_path, model, language).unlink()
    except OSError:
        pass
    return transcript
