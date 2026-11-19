
import hashlib
import subprocess
from pathlib import Path

import imageio_ffmpeg


class TimelineThumbnailService:
    def __init__(self):
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

        root = Path(__file__).resolve().parents[3]
        self.cache_dir = root / "data" / "cache" / "timeline"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        video_path,
        duration_ms,
        count=12,
        is_cancelled=None
    ):
        return self.generate_range(
            video_path=video_path,
            duration_ms=duration_ms,
            start_ms=0,
            end_ms=duration_ms,
            count=count,
            is_cancelled=is_cancelled
        )

    def generate_range(
        self,
        video_path,
        duration_ms,
        start_ms,
        end_ms,
        count=12,
        is_cancelled=None
    ):
        source = Path(video_path).resolve()

        if not source.is_file():
            raise FileNotFoundError(
                f"No existe el vídeo: {source}"
            )

        duration_ms = max(0, int(duration_ms))
        start_ms = max(0, int(start_ms))
        end_ms = min(duration_ms, int(end_ms))
        count = max(1, min(int(count), 30))

        if duration_ms <= 0 or end_ms <= start_ms:
            return []

        stat = source.stat()
        signature = (
            f"{source}|{stat.st_size}|{stat.st_mtime_ns}|"
            f"{duration_ms}|{start_ms}|{end_ms}|{count}|v2"
        )

        key = hashlib.sha256(
            signature.encode("utf-8")
        ).hexdigest()[:24]

        folder = self.cache_dir / key
        folder.mkdir(parents=True, exist_ok=True)

        paths = []
        interval_ms = end_ms - start_ms

        for index in range(count):
            if is_cancelled and is_cancelled():
                return []

            # Centro de cada segmento visible.
            timestamp_ms = (
                start_ms
                + (index + 0.5) * interval_ms / count
            )

            timestamp_seconds = timestamp_ms / 1000
            output = folder / f"frame_{index:03d}.jpg"

            if (
                not output.is_file()
                or output.stat().st_size == 0
            ):
                command = [
                    self.ffmpeg,
                    "-hide_banner",
                    "-loglevel", "error",
                    "-ss", f"{timestamp_seconds:.3f}",
                    "-i", str(source),
                    "-frames:v", "1",
                    "-vf",
                    "scale=160:90:"
                    "force_original_aspect_ratio=decrease,"
                    "pad=160:90:(ow-iw)/2:(oh-ih)/2",
                    "-q:v", "5",
                    "-y",
                    str(output)
                ]

                process = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                    creationflags=getattr(
                        subprocess, "CREATE_NO_WINDOW", 0
                    )
                )

                if process.returncode != 0:
                    raise RuntimeError(
                        process.stderr.strip()
                        or "Error extrayendo un fotograma."
                    )

            if (
                not output.is_file()
                or output.stat().st_size == 0
            ):
                raise RuntimeError(
                    f"No se generó el fotograma {index + 1}."
                )

            paths.append(str(output))

        return paths
