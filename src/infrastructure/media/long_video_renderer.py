"""Montar el vídeo largo de YouTube (1920x1080) con FFmpeg.

Se hace en dos pasos para no abrir el directo entero de golpe:

1. Cada grupo de trozos (y la intro y el outro) se codifica en un
   archivo aparte, con los subtítulos ya quemados. Todos usan el mismo
   códec y los mismos ajustes, así que se pueden unir sin recodificar.
2. Se unen con el demuxer concat (copiando el vídeo) y solo se vuelve
   a codificar el audio, mezclado con la música de fondo.

Así el vídeo se codifica una sola vez y FFmpeg solo lee las partes del
directo que se usan (con -ss antes de cada entrada).
"""

import contextlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from src.domain.services.long_video import batches, output_offsets, total_duration
from src.domain.services.subtitles import build_ass, phrase_chunks, relative_chunks
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import (
    music_audio_filter,
    music_input_args,
)
from src.infrastructure.media.disk_space import check_space_for_render
from src.infrastructure.media.encoder_settings import video_encoder_args
from src.infrastructure.media.media_probe import (
    probe_duration,
    probe_fps,
    probe_has_audio,
)
from src.infrastructure.media.shorts_renderer import _find_font
from src.infrastructure.paths import DATA_DIR


log = get_logger("youtube")

WORK_DIR = DATA_DIR / "cache" / "youtube"
OUT_W, OUT_H = 1920, 1080
# Subtítulos del vídeo horizontal: abajo, más pequeños que en los Shorts.
SUBTITLE_Y = int(OUT_H * 0.87)
SUBTITLE_SIZE = 64
SUBTITLE_OUTLINE = 4
# Fundido de audio en cada corte para que no haga "clic".
CUT_FADE = 0.03

_SILENCE_START = re.compile(r"silence_start:\s*(-?\d+(?:\.\d+)?)")
_SILENCE_END = re.compile(r"silence_end:\s*(-?\d+(?:\.\d+)?)")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse_silences(stderr, offset=0.0, length=None):
    """Silencios [(inicio, fin)] de la salida de silencedetect."""
    silences = []
    current = None
    for line in (stderr or "").splitlines():
        match = _SILENCE_START.search(line)
        if match:
            current = max(0.0, float(match.group(1)))
            continue
        match = _SILENCE_END.search(line)
        if match and current is not None:
            silences.append((current + offset, float(match.group(1)) + offset))
            current = None
    if current is not None and length is not None:
        silences.append((current + offset, float(length) + offset))
    return silences


def detect_silences(source, sections, noise_db=-40, min_silence=1.5,
                    should_stop=None):
    """Buscar silencios largos dentro de los tramos elegidos.

    Se mide el audio grabado (voz + juego): una jugada sin hablar pero
    con sonido no se corta. Devuelve [(inicio, fin)] del directo.
    """
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silences = []
    for section in sections:
        if should_stop and should_stop():
            raise InterruptedError("Cancelado.")
        start = float(section["start"])
        length = float(section["end"]) - start
        command = [
            ffmpeg, "-hide_banner", "-nostdin",
            "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
            "-i", str(source),
            "-map", "0:a:0", "-vn",
            "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
            "-f", "null", "-",
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=600, creationflags=_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            log.warning("No se pudieron buscar silencios: %s", error)
            continue
        silences += parse_silences(result.stderr, offset=start, length=length)
    return silences


def _video_chain(index, duration, fps):
    return (
        f"[{index}:v:0]setpts=PTS-STARTPTS,fps={fps},"
        f"scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={OUT_W}:{OUT_H}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
        f"trim=duration={duration:.3f},setpts=PTS-STARTPTS[v{index}]"
    )


def _audio_chain(index, duration, has_audio):
    if not has_audio:
        return (
            f"anullsrc=r=48000:cl=stereo,atrim=duration={duration:.3f}[a{index}]"
        )
    fade = min(CUT_FADE, duration / 4)
    return (
        f"[{index}:a:0]aresample=48000,"
        "aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"asetpts=PTS-STARTPTS,apad,atrim=duration={duration:.3f},"
        f"afade=t=in:st=0:d={fade:.3f},"
        f"afade=t=out:st={duration - fade:.3f}:d={fade:.3f}[a{index}]"
    )


def part_graph(inputs, fps, subtitles_filter=None):
    """filter_complex de una parte: une sus entradas en [vout][aout].

    inputs: [(duración, tiene_audio)] en el orden de las entradas.
    """
    chains = []
    pairs = ""
    for index, (duration, has_audio) in enumerate(inputs):
        chains.append(_video_chain(index, duration, fps))
        chains.append(_audio_chain(index, duration, has_audio))
        pairs += f"[v{index}][a{index}]"
    chains.append(f"{pairs}concat=n={len(inputs)}:v=1:a=1[cv][aout]")
    chains.append(f"[cv]{subtitles_filter}[vout]" if subtitles_filter else "[cv]null[vout]")
    return ";".join(chains)


def batch_subtitles(words, start, end):
    """Frases de los subtítulos de una parte, con tiempos de esa parte."""
    chunks = phrase_chunks(words, start, end, max_words=7, max_chars=42)
    return relative_chunks(chunks, start, end)


class LongVideoRenderer:

    def __init__(self, use_gpu=True, progress=None, should_stop=None):
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        self.encoders = ["h264_nvenc", "libx264"] if use_gpu else ["libx264"]
        self.progress = progress
        self.should_stop = should_stop
        self._done = 0.0
        self._total = 1.0

    # ------------------------------------------------------------------

    def render(self, source, pieces, output, words=None, subtitles=True,
               music=None, intro=None, outro=None, work_dir=None):
        """Crear el vídeo. Devuelve la ruta del archivo creado.

        work_dir: carpeta donde dejar las partes ya codificadas. Si se
        pausa (o se cierra la app), al volver a llamar con la misma
        carpeta y los mismos trozos se reutilizan las partes terminadas.
        Sin ella se usa una carpeta temporal que se borra al acabar.

        pieces: trozos del directo (long_video.Piece) en orden.
        words: palabras con tiempos del vídeo montado (remap_words).
        music: MusicOptions o None. Suena solo durante el directo, no
        encima de la intro ni del outro.
        intro, outro: rutas de vídeos propios, o None.
        """
        source = Path(source).resolve()
        output = Path(output).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"No existe la grabación: {source}")
        if not pieces:
            raise ValueError("No hay tramos que montar.")

        fps = 60 if (probe_fps(source) or 30) >= 50 else 30
        has_audio = probe_has_audio(source)

        extras = {}
        for name, path in (("intro", intro), ("outro", outro)):
            if path and Path(path).is_file():
                length = probe_duration(path)
                if length:
                    extras[name] = (Path(path).resolve(), length, probe_has_audio(path))
                else:
                    log.warning("No se pudo leer la duración de %s: %s", name, path)

        main_length = total_duration(pieces)
        intro_length = extras["intro"][1] if "intro" in extras else 0.0
        self._total = main_length + sum(e[1] for e in extras.values())
        self._done = 0.0

        WORK_DIR.mkdir(parents=True, exist_ok=True)
        output.parent.mkdir(parents=True, exist_ok=True)

        # Antes de codificar nada: que quepan las partes y el vídeo final.
        done = 0
        if work_dir is not None and Path(work_dir).is_dir():
            done = sum(
                f.stat().st_size for f in Path(work_dir).iterdir() if f.is_file()
            )
        check_space_for_render(
            source, probe_duration(source), self._total,
            work_dir or WORK_DIR, output, work_copies=2, done_bytes=done,
        )

        if work_dir is not None:
            Path(work_dir).mkdir(parents=True, exist_ok=True)
            context = contextlib.nullcontext(str(work_dir))
        else:
            context = tempfile.TemporaryDirectory(dir=WORK_DIR)

        with context as temp_name:
            temp = Path(temp_name)
            fonts = self._copy_font(temp) if subtitles and words else None
            parts = []

            if "intro" in extras:
                path, length, audio = extras["intro"]
                parts.append(self._render_part(
                    temp, len(parts), [(path, None, length, audio)], fps
                ))

            offsets = output_offsets(pieces)
            position = 0
            for group in batches(pieces):
                group_start = offsets[position]
                group_length = total_duration(group)
                position += len(group)

                subtitles_filter = None
                if subtitles and words:
                    chunks = batch_subtitles(
                        words, group_start, group_start + group_length
                    )
                    if chunks:
                        name = f"subs{len(parts)}.ass"
                        self._write_ass(temp / name, chunks, fonts)
                        subtitles_filter = (
                            f"ass={name}:fontsdir=fonts" if fonts else f"ass={name}"
                        )

                parts.append(self._render_part(
                    temp, len(parts),
                    [(source, p.start, p.duration, has_audio) for p in group],
                    fps, subtitles_filter,
                ))

            if "outro" in extras:
                path, length, audio = extras["outro"]
                parts.append(self._render_part(
                    temp, len(parts), [(path, None, length, audio)], fps
                ))

            final = self._join(temp, parts, music, main_length, intro_length)
            shutil.move(str(final), str(output))

        if self.progress:
            self.progress(1.0)
        log.info(
            "Vídeo de YouTube creado: %s (%d trozos, %.0f s)",
            output.name, len(pieces), self._total,
        )
        return output

    # ------------------------------------------------------------------

    @staticmethod
    def _copy_font(temp):
        font_path, font_name = _find_font()
        if not font_path:
            return None
        (temp / "fonts").mkdir(exist_ok=True)
        shutil.copy(font_path, temp / "fonts" / font_path.name)
        return font_name

    @staticmethod
    def _write_ass(path, chunks, font_name):
        ass = build_ass(
            chunks, SUBTITLE_Y, width=OUT_W, height=OUT_H, uppercase=False,
            karaoke=False, font_size=SUBTITLE_SIZE, outline=SUBTITLE_OUTLINE,
        )
        if font_name:
            ass = ass.replace("Arial Black", font_name, 1)
        path.write_text(ass, encoding="utf-8")

    def _video_args(self, encoder, fps):
        args = video_encoder_args(encoder, "final", x264_preset="faster")
        return args + ["-g", str(fps * 2), "-r", str(fps), "-pix_fmt", "yuv420p"]

    def _render_part(self, temp, number, inputs, fps, subtitles_filter=None):
        """inputs: [(ruta, inicio o None, duración, tiene_audio)]."""
        input_args = []
        for path, start, length, _audio in inputs:
            if start is not None:
                input_args += ["-ss", f"{start:.3f}"]
            input_args += ["-t", f"{length:.3f}", "-i", str(path)]

        graph = part_graph(
            [(length, audio) for _p, _s, length, audio in inputs],
            fps, subtitles_filter,
        )
        name = f"part{number:03}.mkv"
        length = sum(item[2] for item in inputs)
        last_error = ""

        # Parte ya hecha antes de pausar: se reutiliza tal cual.
        marker = temp / f"{name}.done"
        if marker.is_file() and (temp / name).is_file():
            encoder = marker.read_text(encoding="utf-8").strip()
            if encoder in self.encoders:
                self.encoders = [encoder]
                self._done += length
                if self.progress:
                    self.progress(min(0.99, self._done / self._total))
                log.info("Parte %s reutilizada", name)
                return name

        for encoder in list(self.encoders):
            command = [
                self.ffmpeg, "-y", "-hide_banner", "-nostdin",
                "-loglevel", "error", "-progress", "pipe:1", "-nostats",
                *input_args,
                "-filter_complex", graph,
                "-map", "[vout]", "-map", "[aout]",
                *self._video_args(encoder, fps),
                "-c:a", "pcm_s16le",
                name,
            ]
            ok, last_error = self._run(command, temp, length)
            if ok and (temp / name).is_file():
                # El resto de partes, con el mismo códec (para unirlas).
                self.encoders = [encoder]
                self._done += length
                marker.write_text(encoder, encoding="utf-8")
                return name
            log.warning("FFmpeg falló con %s: %s", encoder, last_error)

        raise RuntimeError(f"FFmpeg no pudo montar el vídeo: {last_error}")

    def _join(self, temp, parts, music, main_length, intro_length):
        (temp / "parts.txt").write_text(
            "".join(f"file '{part}'\n" for part in parts), encoding="utf-8"
        )
        music_args = []
        audio_args = ["-map", "0:a:0"]
        graph_args = []
        if music is not None:
            music_args = music_input_args(music)
            graph = music_audio_filter(
                main_length, music, has_audio=True, music_input=1,
                voice="[0:a:0]", delay=intro_length,
            )
            graph_args = ["-filter_complex", graph]
            audio_args = ["-map", "[aout]"]

        command = [
            self.ffmpeg, "-y", "-hide_banner", "-nostdin",
            "-loglevel", "error", "-progress", "pipe:1", "-nostats",
            "-f", "concat", "-safe", "0", "-i", "parts.txt",
            *music_args,
            *graph_args,
            "-map", "0:v:0", *audio_args,
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{self._total:.3f}",
            "-movflags", "+faststart",
            "youtube.mp4",
        ]
        # Unir es rápido (el vídeo se copia): no mueve la barra.
        ok, error = self._run(command, temp, self._total, weight=0.0)
        if not ok or not (temp / "youtube.mp4").is_file():
            raise RuntimeError(f"FFmpeg no pudo unir las partes: {error}")
        return temp / "youtube.mp4"

    def _run(self, command, cwd, length, weight=1.0):
        """Ejecutar FFmpeg informando del progreso. (ok, error)."""
        if self.should_stop and self.should_stop():
            raise InterruptedError("Cancelado.")

        # Errores y progreso por la misma tubería: si FFmpeg escribe
        # muchos errores (p. ej. una grabación dañada) mientras solo se lee
        # el progreso, la otra tubería se llena y FFmpeg se queda parado.
        process = subprocess.Popen(
            command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=_NO_WINDOW,
        )
        errors = []
        try:
            for line in process.stdout:
                if self.should_stop and self.should_stop():
                    process.terminate()
                    raise InterruptedError("Cancelado.")
                key, sep, value = line.strip().partition("=")
                if not sep or " " in key:
                    if line.strip():
                        errors.append(line.strip())
                        del errors[:-40]
                    continue
                if key == "out_time_us" and self.progress and weight:
                    try:
                        elapsed = min(length, int(value) / 1_000_000)
                    except ValueError:
                        continue
                    self.progress(
                        min(0.99, (self._done + elapsed * weight) / self._total)
                    )
            code = process.wait()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait()
            process.stdout.close()
        return code == 0, "\n".join(errors)[-600:]
