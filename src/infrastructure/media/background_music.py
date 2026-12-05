"""Música de fondo para los clips.

La canción entra en FFmpeg como segunda entrada (repetida sin fin con
-stream_loop) y se mezcla con la primera pista de audio del vídeo:

- se recorta al largo del clip y puede empezar en cualquier segundo,
- lleva su propio volumen y fundidos de entrada y salida,
- con "duck", baja sola cuando suena tu pista (sidechaincompress).

Lo usan la exportación del Editor y los Shorts automáticos.
"""

import random
import unicodedata
from dataclasses import dataclass
from pathlib import Path


AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac")

# Filtro para el diálogo de elegir canción.
AUDIO_FILE_FILTER = (
    "Audio (" + " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS) + ")"
)

# Por encima de este nivel (amplitud, ~ -34 dB) la música empieza a bajar.
DUCK_THRESHOLD = 0.02
DUCK_RATIO = 8
DUCK_ATTACK_MS = 20
DUCK_RELEASE_MS = 400


@dataclass(frozen=True)
class MusicOptions:
    path: str
    volume: float = 0.15        # 0..1 sobre el volumen original de la canción
    offset: float = 0.0         # segundo de la canción en el que empieza
    duck: bool = True
    fade_in: float = 1.0
    fade_out: float = 2.0


def is_audio_file(path):
    path = Path(path)
    return path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS


def _plain(text):
    """"Épico" -> "epico": para comparar nombres de carpeta."""
    text = unicodedata.normalize("NFKD", str(text).strip().lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _tracks_in(folder):
    try:
        return sorted(item for item in folder.iterdir() if is_audio_file(item))
    except OSError:
        return []


def pick_track(path, rng=random, mood=""):
    """Canción a usar: el archivo, o una al azar si es una carpeta.
    None si no hay ninguna.

    En una carpeta, si hay una subcarpeta con el nombre del ambiente del
    clip (mood: "epico", "gracioso"...), la canción sale de ahí; si no,
    de todas las canciones de la carpeta y sus subcarpetas."""
    if not path:
        return None
    path = Path(path)
    if not path.is_dir():
        return str(path) if is_audio_file(path) else None

    subfolders = sorted(item for item in path.iterdir() if item.is_dir())

    if mood:
        for folder in subfolders:
            if _plain(folder.name) == _plain(mood):
                tracks = _tracks_in(folder)
                if tracks:
                    return str(rng.choice(tracks))

    tracks = _tracks_in(path)
    for folder in subfolders:
        tracks += _tracks_in(folder)
    return str(rng.choice(tracks)) if tracks else None


def music_input_args(music):
    """Argumentos de la entrada de la canción. Deben ir justo después de
    la entrada del vídeo y antes de -t (si no, -t afectaría a la canción)."""
    return ["-stream_loop", "-1", "-i", str(Path(music.path).resolve())]


def _fades(duration, music):
    # En clips muy cortos los fundidos no pueden pisarse.
    fade_in = max(0.0, min(float(music.fade_in), duration / 3))
    fade_out = max(0.0, min(float(music.fade_out), duration / 3))
    return fade_in, fade_out


def music_audio_filter(duration, music, has_audio=True, music_input=1,
                       voice="[0:a:0]", delay=0.0):
    """Grafo de audio para filter_complex; termina en [aout].

    duration: duración del clip en segundos (lo que suena la música).
    has_audio: si el vídeo tiene pista de audio con la que mezclar.
    voice: etiqueta de la pista del vídeo con la que se mezcla.
    delay: segundos de silencio antes de que entre la música (para no
    ponerla encima de la intro del vídeo de YouTube).
    """
    duration = float(duration)
    volume = max(0.0, min(2.0, float(music.volume)))
    offset = max(0.0, float(music.offset))
    fade_in, fade_out = _fades(duration, music)

    chain = [
        "aresample=48000",
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
        f"atrim=start={offset:.3f}:duration={duration:.3f}",
        "asetpts=PTS-STARTPTS",
        f"volume={volume:.3f}",
    ]
    if fade_in > 0:
        chain.append(f"afade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        chain.append(
            f"afade=t=out:st={duration - fade_out:.3f}:d={fade_out:.3f}"
        )
    if delay > 0:
        delay_ms = int(round(float(delay) * 1000))
        chain.append(f"adelay={delay_ms}:all=1")

    if not has_audio:
        return f"[{music_input}:a]" + ",".join(chain) + "[aout]"

    graph = f"[{music_input}:a]" + ",".join(chain) + "[music];"
    voice = (
        f"{voice}aresample=48000,"
        "aformat=sample_fmts=fltp:channel_layouts=stereo"
    )

    if music.duck:
        graph += (
            f"{voice},asplit=2[voice][key];"
            "[music][key]sidechaincompress="
            f"threshold={DUCK_THRESHOLD}:ratio={DUCK_RATIO}:"
            f"attack={DUCK_ATTACK_MS}:release={DUCK_RELEASE_MS}[ducked];"
            "[voice][ducked]"
        )
    else:
        graph += f"{voice}[voice];[voice][music]"

    # normalize=0: sin esto amix baja tu voz a la mitad.
    return graph + "amix=inputs=2:duration=first:normalize=0[aout]"
