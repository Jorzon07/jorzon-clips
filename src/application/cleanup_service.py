
"""Borrar clips descartados y archivos temporales.

Mantiene limpia la carpeta de trabajo: cuando un clip automático se
descarta, se borran el vídeo del Replay Buffer, su Short, la miniatura
y sus registros en la base de datos.
"""

import shutil
from pathlib import Path

from src.infrastructure.app_logging import get_logger
from src.infrastructure.database.auto_clip_repository import AutoClipRepository
from src.infrastructure.database.clip_repository import ClipRepository
from src.infrastructure.database.connection import get_connection
from src.infrastructure.database.recording_repository import RecordingRepository


log = get_logger("cleanup")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = PROJECT_ROOT / "data" / "cache"


def _remove(path):
    """Borrar un archivo si existe. Devuelve los bytes liberados."""
    if not path:
        return 0
    file = Path(path)
    try:
        if file.is_file():
            size = file.stat().st_size
            file.unlink()
            return size
    except OSError as error:
        log.warning("No se pudo borrar %s: %s", file, error)
    return 0


def folder_size(folder):
    folder = Path(folder)
    if not folder.is_dir():
        return 0
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


class CleanupService:

    def __init__(self):
        self.recordings = RecordingRepository()
        self.clips = ClipRepository()
        self.auto_clips = AutoClipRepository()

    def delete_auto_clip(self, clip):
        """Borrar un clip automático con todo lo que generó."""
        freed = 0

        recording = self.recordings.get_by_path(clip.recording_path)
        if recording is not None:
            freed += _remove(recording.thumbnail_path)
            self.recordings.delete(recording.id)
        freed += _remove(clip.recording_path)

        if clip.short_path:
            freed += self.delete_short(clip.short_path)

        with get_connection() as connection:
            connection.execute(
                "DELETE FROM markers WHERE recording_path = ?",
                (clip.recording_path,),
            )
        self.auto_clips.delete(clip.id)

        log.info(
            "Clip borrado (%s, %s/100, %.1f MB): %s",
            clip.title or "sin título", clip.score, freed / 1e6,
            Path(clip.recording_path).name,
        )
        return freed

    def delete_short(self, path):
        """Borrar un Short, su texto para publicar y su registro."""
        freed = 0
        short = self.clips.get_by_path(path)
        if short is not None:
            freed += _remove(short.thumbnail_path)
            self.clips.delete(short.id)
        freed += _remove(path)
        freed += _remove(str(Path(path).with_suffix(".txt")))
        return freed

    def delete_recording(self, path):
        """Borrar una grabación completa (tras analizarla)."""
        freed = 0
        recording = self.recordings.get_by_path(path)
        if recording is not None:
            freed += _remove(recording.thumbnail_path)
            self.recordings.delete(recording.id)
        freed += _remove(path)
        with get_connection() as connection:
            connection.execute(
                "DELETE FROM markers WHERE recording_path = ?", (path,)
            )
        log.info("Grabación completa borrada (%.2f GB): %s", freed / 1e9, Path(path).name)
        return freed

    @staticmethod
    def cache_size():
        return folder_size(CACHE_DIR)

    @staticmethod
    def clear_cache():
        """Vaciar data/cache (miniaturas de la línea de tiempo, temporales)."""
        freed = folder_size(CACHE_DIR)
        if CACHE_DIR.is_dir():
            for child in CACHE_DIR.iterdir():
                try:
                    if child.is_dir():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
                except OSError as error:
                    log.warning("No se pudo borrar %s: %s", child, error)
                    freed -= folder_size(child) if child.is_dir() else 0
        return max(0, freed)
