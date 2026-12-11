
import uuid
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg

from src.domain.models.clip import Clip
from src.infrastructure.media.media_probe import probe_duration
from src.infrastructure.database.clip_repository import ClipRepository
from src.infrastructure.paths import DATA_DIR


class ClipLibraryService:

    def __init__(self):

        self.repository = ClipRepository()
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()


        self.clips_directory = DATA_DIR / "clips"
        self.thumbnails_directory = (
            DATA_DIR / "thumbnails" / "clips"
        )

        self.clips_directory.mkdir(parents=True, exist_ok=True)
        self.thumbnails_directory.mkdir(parents=True, exist_ok=True)

    def register_clip(self, path, source_recording_path):

        clip_path = Path(path).resolve()

        if not clip_path.is_file():
            raise FileNotFoundError(
                "No se encontró el archivo del clip."
            )

        existing = self.repository.get_by_path(str(clip_path))

        if existing:
            return existing

        capture = cv2.VideoCapture(str(clip_path))

        try:
            if not capture.isOpened():
                raise RuntimeError(
                    "No se pudo leer la información del clip."
                )

            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = capture.get(cv2.CAP_PROP_FPS)
            frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)

            duration = probe_duration(clip_path)

            if duration is None:
                if fps <= 0 or frame_count <= 0:
                    raise RuntimeError(
                        "No se pudo determinar la duración del clip."
                    )
                duration = frame_count / fps

        finally:
            capture.release()

        thumbnail_path = self._generate_thumbnail(clip_path)

        clip = Clip(
            id=None,
            name=clip_path.stem,
            path=str(clip_path),
            source_recording_path=str(
                Path(source_recording_path).resolve()
            ),
            duration=duration,
            width=width,
            height=height,
            fps=fps,
            file_size=clip_path.stat().st_size,
            thumbnail_path=thumbnail_path
        )

        clip.id = self.repository.create(clip)

        return clip

    def _generate_thumbnail(self, clip_path):

        thumbnail = (
            self.thumbnails_directory
            / f"{uuid.uuid4().hex}.jpg"
        )

        command = [
            self.ffmpeg,
            "-y",
            "-ss", "0.5",
            "-i", str(clip_path),
            "-frames:v", "1",
            "-q:v", "3",
            str(thumbnail)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        if result.returncode != 0 or not thumbnail.is_file():
            return None

        return str(thumbnail)

    def get_all_clips(self):
        return self.repository.get_all()

    def delete_clip(self, clip):

        self.repository.delete(clip.id)

        clip_path = Path(clip.path)

        if clip_path.is_file():
            clip_path.unlink()

        if clip.thumbnail_path:
            thumbnail = Path(clip.thumbnail_path)

            if thumbnail.is_file():
                thumbnail.unlink()
