
import subprocess
import uuid

from pathlib import Path
import imageio_ffmpeg


PROJECT_ROOT = Path(__file__).resolve().parents[3]
THUMBNAIL_DIR = PROJECT_ROOT / "data" / "thumbnails"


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
            timeout=60
        )

        if result.returncode != 0 or not output_path.exists():
            command[command.index("1")] = "0"
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=60
            )

        if result.returncode != 0 or not output_path.exists():
            raise RuntimeError(
                f"No se pudo generar la miniatura: {result.stderr[-1000:]}"
            )

        return str(output_path)
