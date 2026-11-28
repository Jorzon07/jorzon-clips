
import re
import subprocess

import imageio_ffmpeg


_DURATION_PATTERN = re.compile(
    r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)"
)


def probe_duration(file_path):
    """Leer la duración real del contenedor con FFmpeg.

    OpenCV calcula la duración como fotogramas / fps, y con los MKV
    o los vídeos de fps variable que graba OBS el número de
    fotogramas suele ser una estimación. FFmpeg lee la duración
    del propio contenedor. Devuelve None si no se pudo leer.
    """
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-i", str(file_path)
    ]

    try:
        # Sin archivo de salida FFmpeg termina con error,
        # pero imprime la información del vídeo igualmente.
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    match = _DURATION_PATTERN.search(result.stderr or "")

    if not match:
        return None

    hours, minutes, seconds = match.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    return duration if duration > 0 else None


def probe_has_audio(file_path):
    """True si el archivo tiene al menos una pista de audio.

    Si no se puede leer, se supone que sí (es lo normal en una
    grabación de OBS) para no perder el audio original."""
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(file_path)]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    except (OSError, subprocess.TimeoutExpired):
        return True

    output = result.stderr or ""
    if "Stream #" not in output:
        return True
    return re.search(r"Stream #\S+.*: Audio:", output) is not None


_FPS_PATTERN = re.compile(r"Stream #\S+.*: Video:.*?(\d+(?:\.\d+)?) fps")


def probe_fps(file_path):
    """Fotogramas por segundo del vídeo, o None si no se pudo leer."""
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(file_path)]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    match = _FPS_PATTERN.search(result.stderr or "")
    return float(match.group(1)) if match else None
