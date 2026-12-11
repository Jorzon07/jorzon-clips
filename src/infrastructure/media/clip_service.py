
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import imageio_ffmpeg

from src.domain.models.export_profile import EXPORT_PROFILES
from src.domain.services.subtitles import relative_chunks
from src.domain.services.vertical_layout import stacked_filter, stacked_layout
from src.infrastructure.media.background_music import (
    music_audio_filter,
    music_input_args,
)
from src.infrastructure.media.disk_space import check_space_for_render
from src.infrastructure.media.encoder_settings import video_encoder_args
from src.infrastructure.media.media_probe import probe_duration, probe_has_audio
from src.infrastructure.paths import DATA_DIR


class ClipService:

    def __init__(self):
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        self.clips_directory = DATA_DIR / "clips"
        self.clips_directory.mkdir(parents=True, exist_ok=True)

        self.process = None
        self._lock = threading.Lock()

    def _video_filter(self, profile, subtitles=None):
        w, h = profile.width, profile.height

        if profile.mode == "horizontal":
            return (
                f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                "setsar=1"
            )

        if profile.mode == "vertical_crop":
            return (
                f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={w}:{h},setsar=1"
                + (f",{subtitles}" if subtitles else "")
            )

        if profile.mode == "vertical_blur":
            return (
                "[0:v]split=2[bg][fg];"
                f"[bg]scale={w}:{h}:"
                "force_original_aspect_ratio=increase,"
                f"crop={w}:{h},boxblur=20:2[blur];"
                f"[fg]scale={w}:{h}:"
                "force_original_aspect_ratio=decrease:flags=lanczos[front];"
                "[blur][front]overlay=(W-w)/2:(H-h)/2,"
                "setsar=1"
                + (f",{subtitles}" if subtitles else "")
                + "[vout]"
            )

        raise ValueError("Perfil de exportación desconocido.")

    def _run_ffmpeg(
        self, command, duration, progress_callback, cancel_event, cwd=None
    ):
        if cancel_event.is_set():
            raise InterruptedError("Exportación cancelada.")

        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd,
            # Sin ventana de consola al exportar (app sin consola).
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        with self._lock:
            self.process = process

        errors = []

        try:
            if cancel_event.is_set():
                process.terminate()

            for line in process.stdout:
                line = line.strip()

                if "=" not in line:
                    if line:
                        errors.append(line)
                        errors = errors[-40:]
                    continue

                key, value = line.split("=", 1)

                if key in ("out_time_us", "out_time_ms"):
                    try:
                        # FFmpeg expresa ambos campos en microsegundos.
                        elapsed = int(value) / 1_000_000
                        percentage = max(
                            0, min(99, int(elapsed / duration * 100))
                        )
                        if progress_callback:
                            progress_callback(percentage)
                    except ValueError:
                        pass

            return_code = process.wait()

            if cancel_event.is_set():
                raise InterruptedError("Exportación cancelada.")

            if return_code != 0:
                raise RuntimeError(
                    "FFmpeg falló:\n" + "\n".join(errors[-25:])
                )

        finally:
            if process.poll() is None:
                process.terminate()
                process.wait()

            if process.stdout:
                process.stdout.close()

            with self._lock:
                if self.process is process:
                    self.process = None

    def export_clip(
        self,
        input_path,
        output_path,
        start_time,
        end_time,
        progress_callback=None,
        cancel_event=None,
        profile_key="horizontal",
        use_gpu=True,
        camera_rect=None,
        input_size=None,
        subtitle_chunks=None,
        karaoke=True,
        music=None,
    ):
        """subtitle_chunks: frases con tiempos de la grabación (formato de
        phrase_chunks). Solo se usan en los formatos verticales.
        music: MusicOptions con la música de fondo (o None)."""
        cancel_event = cancel_event or threading.Event()

        source = Path(input_path).resolve()
        destination = Path(output_path).resolve()

        if not source.is_file():
            raise FileNotFoundError("No existe la grabación original.")

        if start_time < 0 or end_time <= start_time:
            raise ValueError("Intervalo de tiempo inválido.")

        if music is not None and not Path(music.path).is_file():
            raise FileNotFoundError(
                f"No existe la canción de fondo: {music.path}"
            )

        if profile_key not in EXPORT_PROFILES:
            raise ValueError("Perfil de exportación inválido.")

        if source == destination:
            raise ValueError("No puedes sobrescribir la grabación original.")

        profile = EXPORT_PROFILES[profile_key]
        duration = end_time - start_time

        destination.parent.mkdir(parents=True, exist_ok=True)
        # Se escribe junto al destino y luego se renombra: una copia.
        check_space_for_render(
            source, probe_duration(source), duration,
            destination.parent, destination, work_copies=1,
        )

        layout = None
        if profile.mode == "vertical_camera":
            if not camera_rect or not input_size:
                raise ValueError(
                    "Falta la posición de la cámara. Configúrala en "
                    "Configuración > Formato vertical."
                )
            layout = stacked_layout(input_size[0], input_size[1], camera_rect)

        # Subtítulos (solo en vertical): el .ass va en una carpeta
        # temporal que hace de carpeta de trabajo de FFmpeg.
        work_dir = None
        subtitles = None
        chunks = (
            relative_chunks(subtitle_chunks, start_time, end_time)
            if subtitle_chunks and profile.mode != "horizontal" else []
        )
        if chunks:
            from src.infrastructure.media.shorts_renderer import write_subtitles

            (DATA_DIR / "cache").mkdir(parents=True, exist_ok=True)
            work_dir = Path(
                tempfile.mkdtemp(prefix="export-", dir=DATA_DIR / "cache")
            )
            center_y = layout.seam_y if layout else int(profile.height * 0.72)
            subtitles = write_subtitles(work_dir, chunks, center_y, karaoke)

        if layout is not None:
            filter_args = [
                "-filter_complex", stacked_filter(layout, subtitles),
                "-map", "[vout]"
            ]
        elif profile.mode == "vertical_blur":
            filter_args = [
                "-filter_complex", self._video_filter(profile, subtitles),
                "-map", "[vout]"
            ]
        else:
            filter_args = [
                "-vf", self._video_filter(profile, subtitles),
                "-map", "0:v:0"
            ]

        # Audio: tal cual, o mezclado con la música de fondo.
        music_args = []
        if music is not None:
            music_args = music_input_args(music)
            audio_args = [
                "-filter_complex",
                music_audio_filter(
                    duration, music, has_audio=probe_has_audio(source)
                ),
                "-map", "[aout]",
            ]
        else:
            audio_args = ["-map", "0:a:0?"]

        # El archivo temporal evita registrar vídeos incompletos.
        temporary = destination.with_name(
            destination.stem + ".exporting.mp4"
        )

        if temporary == source:
            raise ValueError("Ruta temporal inválida.")

        encoders = (
            ["h264_nvenc", "libx264"]
            if use_gpu else ["libx264"]
        )

        try:
            for encoder in encoders:
                if cancel_event.is_set():
                    raise InterruptedError("Exportación cancelada.")

                if temporary.exists():
                    temporary.unlink()

                if progress_callback:
                    progress_callback(0)

                video_settings = video_encoder_args(
                    encoder, "final", x264_preset="medium"
                )

                command = [
                    self.ffmpeg,
                    "-y",
                    "-hide_banner",
                    "-loglevel", "warning",
                    "-ss", str(start_time),
                    "-i", str(source),
                    *music_args,
                    "-t", str(duration),
                    *filter_args,
                    *audio_args,
                    *video_settings,
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac",
                    "-b:a", "160k",
                    "-movflags", "+faststart",
                    "-progress", "pipe:1",
                    "-nostats",
                    str(temporary)
                ]

                try:
                    self._run_ffmpeg(
                        command, duration,
                        progress_callback, cancel_event, cwd=work_dir
                    )

                    if (
                        not temporary.is_file()
                        or temporary.stat().st_size == 0
                    ):
                        raise RuntimeError(
                            "FFmpeg no generó un archivo válido."
                        )

                    # Sustituir el destino solo al finalizar.
                    temporary.replace(destination)

                    if progress_callback:
                        progress_callback(100)

                    return destination

                except InterruptedError:
                    raise

                except (RuntimeError, OSError):
                    if encoder == "h264_nvenc":
                        # Reintentar por CPU si falla NVENC.
                        continue
                    raise

        finally:
            if temporary.exists():
                temporary.unlink()
            if work_dir is not None:
                shutil.rmtree(work_dir, ignore_errors=True)

    def cancel_export(self):
        with self._lock:
            process = self.process

        if process and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
