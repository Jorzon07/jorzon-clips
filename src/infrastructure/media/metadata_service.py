
from pathlib import Path
import cv2

from src.infrastructure.media.media_probe import probe_duration


SUPPORTED_FORMATS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm"
}


class MetadataService:

    def extract(self, file_path: str) -> dict:
        path = Path(file_path)

        if not path.is_file():
            raise FileNotFoundError(
                f"No existe el archivo: {path}"
            )

        if path.suffix.lower() not in SUPPORTED_FORMATS:
            raise ValueError("Formato de vídeo no compatible.")

        capture = cv2.VideoCapture(str(path))

        try:
            if not capture.isOpened():
                raise ValueError(
                    "No se pudo abrir el archivo como vídeo."
                )

            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))

            if width <= 0 or height <= 0:
                raise ValueError("Resolución de vídeo inválida.")

            if fps <= 0:
                raise ValueError("No se pudo determinar los FPS.")

            # La duración del contenedor es fiable; la estimación
            # de OpenCV solo se usa si FFmpeg no la encuentra.
            duration = probe_duration(path)

            if duration is None:
                if frame_count <= 0:
                    raise ValueError(
                        "No se pudo determinar la duración."
                    )
                duration = frame_count / fps

            fourcc_value = int(
                capture.get(cv2.CAP_PROP_FOURCC)
            )

            codec = "".join(
                chr((fourcc_value >> (8 * index)) & 0xFF)
                for index in range(4)
            ).strip("\x00").upper()

            return {
                "duration": duration,
                "width": width,
                "height": height,
                "fps": fps,
                "codec": codec or "Desconocido",
                "file_size": path.stat().st_size
            }

        finally:
            capture.release()
