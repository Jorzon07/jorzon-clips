
import subprocess
import uuid

import imageio_ffmpeg
from src.infrastructure.paths import DATA_DIR


THUMBNAIL_DIR = DATA_DIR / "thumbnails"


class ThumbnailService:

    def __init__(self):
        THUMBNAIL_DIR.mkdir(parents=True, exist_ok=True)
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    def generate(self, video_path: str) -> str:
        output_path = THUMBNAIL_DIR / f"{uuid.uuid4().hex}.jpg"

        command = [
            self.ffmpeg,
            "-y",
            "-ss", "1",
            "-i", str(video_path),
            "-frames:v", "1",
            "-q:v", "3",
            str(output_path)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        if result.returncode != 0 or not output_path.exists():
            command[command.index("1")] = "0"
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        if result.returncode != 0 or not output_path.exists():
            raise RuntimeError(
                f"No se pudo generar la miniatura: {result.stderr[-1000:]}"
            )

        return str(output_path)
