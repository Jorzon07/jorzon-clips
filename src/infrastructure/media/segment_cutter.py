
"""Recortar un fragmento de un vídeo largo en un archivo aparte."""

import subprocess
from pathlib import Path

import imageio_ffmpeg

from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.encoder_settings import video_encoder_args


log = get_logger("cutter")


def cut_segment(source, output, start, duration, use_gpu=True):
    """Recortar [start, start+duration] de source en output (MP4).

    Se vuelve a codificar para que el corte sea exacto (copiando el
    vídeo, el corte caería en el fotograma clave anterior y los tiempos
    de los subtítulos no cuadrarían).
    """
    source = Path(source)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    encoders = ["h264_nvenc", "libx264"] if use_gpu else ["libx264"]
    last_error = ""

    for encoder in encoders:
        # Intermedio: se vuelve a codificar al hacer el Short.
        video_args = video_encoder_args(
            encoder, "intermediate", x264_preset="veryfast"
        )
        command = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-ss", f"{float(start):.3f}",
            "-i", str(source),
            "-t", f"{float(duration):.3f}",
            "-map", "0:v:0", "-map", "0:a:0?",
            *video_args,
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(output),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0 and output.is_file():
            return output

        last_error = (result.stderr or "").strip()[-400:]
        log.warning("Recorte con %s falló: %s", encoder, last_error)

    raise RuntimeError(f"No se pudo recortar el fragmento: {last_error}")
