
"""Renderizar un clip como Short vertical 1080x1920 con FFmpeg.

Formatos:
- "camara": cámara arriba y juego abajo (necesita la posición de la cámara).
- "desenfocado": vídeo completo sobre un fondo desenfocado.

Los subtítulos se queman con libass. FFmpeg se ejecuta dentro de una
carpeta temporal y se le pasan rutas relativas: así se evitan los
problemas de escapar rutas de Windows ("C:\\...") en los filtros.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from src.domain.services.subtitles import (
    build_ass,
    phrase_chunks,
    relative_chunks,
)
from src.domain.services.vertical_layout import (
    OUT_H,
    blurred_filter,
    stacked_filter,
    stacked_layout,
)
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import (
    music_audio_filter,
    music_input_args,
)
from src.infrastructure.media.disk_space import check_space_for_render
from src.infrastructure.media.encoder_settings import video_encoder_args
from src.infrastructure.media.media_probe import probe_duration, probe_has_audio
from src.infrastructure.paths import DATA_DIR


log = get_logger("shorts")

WORK_DIR = DATA_DIR / "cache" / "shorts"

# Fuentes gruesas habituales: (archivo, nombre de la fuente).
FONT_CANDIDATES = [
    (Path("C:/Windows/Fonts/ariblk.ttf"), "Arial Black"),
    (Path("C:/Windows/Fonts/impact.ttf"), "Impact"),
    (Path("C:/Windows/Fonts/arialbd.ttf"), "Arial"),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), "DejaVu Sans"),
]


def _find_font():
    for path, name in FONT_CANDIDATES:
        if path.is_file():
            return path, name
    return None, None


def write_subtitles(folder, chunks, center_y, karaoke=True):
    """Crear subs.ass (y la fuente) en folder y devolver el filtro de
    FFmpeg. FFmpeg debe ejecutarse con folder como carpeta de trabajo:
    así se evitan las rutas de Windows dentro del filtro."""
    folder = Path(folder)
    font_path, font_name = _find_font()

    ass = build_ass(chunks, center_y, karaoke=karaoke)
    if font_name:
        ass = ass.replace("Arial Black", font_name, 1)
    (folder / "subs.ass").write_text(ass, encoding="utf-8")

    if font_path:
        (folder / "fonts").mkdir(exist_ok=True)
        shutil.copy(font_path, folder / "fonts" / font_path.name)
        return "ass=subs.ass:fontsdir=fonts"
    return "ass=subs.ass"


def render_short(
    source,
    output,
    start,
    end,
    input_size,
    layout="camara",
    camera_rect=None,
    words=None,
    subtitles=True,
    use_gpu=True,
    chunks=None,
    karaoke=True,
    music=None,
):
    """Crear el Short. Devuelve la ruta del archivo creado.

    music: MusicOptions con la música de fondo (o None).

    chunks: frases corregidas a mano (tiempos del archivo, formato de
    phrase_chunks). Si no se dan, se crean a partir de words.
    """
    source = Path(source).resolve()
    output = Path(output).resolve()
    duration = float(end) - float(start)

    if not source.is_file():
        raise FileNotFoundError(f"No existe el vídeo: {source}")
    if duration <= 0.5:
        raise ValueError("El fragmento es demasiado corto.")

    in_w, in_h = input_size

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    check_space_for_render(
        source, probe_duration(source), duration, WORK_DIR, output
    )

    with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_name:
        temp = Path(temp_name)

        use_camera = layout == "camara" and camera_rect is not None
        stacked = stacked_layout(in_w, in_h, camera_rect) if use_camera else None

        subtitles_filter = None
        if not subtitles:
            chunks = []
        else:
            if chunks is None:
                chunks = phrase_chunks(words or [], float(start), float(end))
            chunks = relative_chunks(chunks, float(start), float(end))

        if chunks:
            # Con cámara, los subtítulos van en la unión; si no, en el
            # tercio inferior.
            center_y = stacked.seam_y if stacked else int(OUT_H * 0.72)
            subtitles_filter = write_subtitles(temp, chunks, center_y, karaoke)

        graph = (
            stacked_filter(stacked, subtitles_filter)
            if stacked
            else blurred_filter(subtitles_filter)
        )

        music_args = []
        audio_map = ["-map", "0:a:0?"]
        if music is not None:
            music_args = music_input_args(music)
            graph += ";" + music_audio_filter(
                duration, music, has_audio=probe_has_audio(source)
            )
            audio_map = ["-map", "[aout]"]

        temporary_output = temp / "short.mp4"
        encoders = ["h264_nvenc", "libx264"] if use_gpu else ["libx264"]
        last_error = ""

        for encoder in encoders:
            video_args = video_encoder_args(encoder, "final", x264_preset="medium")

            command = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{float(start):.3f}",
                "-i", str(source),
                *music_args,
                "-t", f"{duration:.3f}",
                "-filter_complex", graph,
                "-map", "[vout]",
                *audio_map,
                *video_args,
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart",
                "short.mp4",
            ]

            result = subprocess.run(
                command,
                cwd=temp,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=900,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            if result.returncode == 0 and temporary_output.is_file():
                shutil.move(str(temporary_output), str(output))
                log.info(
                    "Short creado (%s, %s, %d subtítulos): %s",
                    "cámara" if stacked else "desenfocado", encoder,
                    len(chunks), output.name,
                )
                return output

            last_error = (result.stderr or "").strip()[-600:]
            log.warning("FFmpeg falló con %s: %s", encoder, last_error)

        raise RuntimeError(f"FFmpeg no pudo crear el Short: {last_error}")
