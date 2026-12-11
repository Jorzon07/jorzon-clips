"""Música de fondo: el filtro de FFmpeg y exportaciones reales con
vídeos y canciones sintéticos (generados con FFmpeg, sin archivos)."""

import random
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg
import pytest

from src.infrastructure.media.background_music import (
    MusicOptions,
    music_audio_filter,
    music_input_args,
    pick_track,
)
from src.infrastructure.media.clip_service import ClipService
from src.infrastructure.media.media_probe import probe_has_audio
from src.infrastructure.media.shorts_renderer import render_short


FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _run(*args):
    subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args],
        check=True, capture_output=True,
    )


def _info(path):
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return result.stderr


def _duration(path):
    hours, minutes, seconds = re.search(
        r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)", _info(path)
    ).groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _audio_streams(path):
    return len(re.findall(r"Stream #\S+.*: Audio:", _info(path)))


def _mean_volume(path, start, length):
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-ss", str(start), "-t", str(length),
         "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return float(re.search(r"mean_volume:\s*(-?[\d.]+|-inf)", result.stderr).group(1))


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("music")

    # Grabación de 6 s: 3 s de silencio y 3 s "hablando" (tono fuerte).
    video = folder / "grabacion.mp4"
    _run(
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
        "-f", "lavfi", "-i",
        "aevalsrc='if(gt(t,3),0.8*sin(2*PI*220*t),0)':s=48000:d=6",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(video),
    )

    silent_video = folder / "sin_audio.mp4"
    _run(
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=4",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(silent_video),
    )

    # Canción de 1,5 s: más corta que el clip, para que tenga que repetirse.
    song = folder / "cancion.mp3"
    _run("-f", "lavfi", "-i", "sine=frequency=880:duration=1.5", str(song))

    return {"video": video, "silent": silent_video, "song": song, "dir": folder}


def test_filter_mixes_and_ducks():
    graph = music_audio_filter(10, MusicOptions("x.mp3", volume=0.2, offset=5))
    assert "atrim=start=5.000:duration=10.000" in graph
    assert "volume=0.200" in graph
    assert "afade=t=out:st=8.000:d=2.000" in graph
    assert "sidechaincompress" in graph
    assert "[0:a:0]" in graph
    assert graph.endswith("normalize=0[aout]")


def test_filter_without_duck_or_audio():
    plain = music_audio_filter(10, MusicOptions("x.mp3", duck=False))
    assert "sidechaincompress" not in plain and "amix" in plain

    only_music = music_audio_filter(10, MusicOptions("x.mp3"), has_audio=False)
    assert "[0:a" not in only_music and "amix" not in only_music
    assert only_music.endswith("[aout]")


def test_short_clip_fades_do_not_overlap():
    graph = music_audio_filter(1.5, MusicOptions("x.mp3", fade_in=1, fade_out=2))
    assert "afade=t=in:st=0:d=0.500" in graph
    assert "afade=t=out:st=1.000:d=0.500" in graph


def test_music_input_loops():
    assert music_input_args(MusicOptions("x.mp3"))[:2] == ["-stream_loop", "-1"]


def test_pick_track_file_folder_and_missing(tmp_path):
    assert pick_track("") is None
    assert pick_track(tmp_path / "no.mp3") is None
    assert pick_track(tmp_path) is None

    (tmp_path / "notas.txt").write_text("x")
    for name in ("a.mp3", "b.wav"):
        (tmp_path / name).write_bytes(b"x")
    assert pick_track(tmp_path / "a.mp3").endswith("a.mp3")
    picked = {pick_track(tmp_path, random.Random(seed)) for seed in range(20)}
    assert {p.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for p in picked} == {"a.mp3", "b.wav"}


def test_probe_has_audio(media):
    assert probe_has_audio(media["video"]) is True
    assert probe_has_audio(media["silent"]) is False


@pytest.mark.parametrize("profile", ["horizontal", "vertical_blur"])
def test_export_with_music(media, profile):
    output = media["dir"] / f"clip_{profile}.mp4"
    ClipService().export_clip(
        input_path=media["video"], output_path=output,
        start_time=1.0, end_time=5.0, profile_key=profile, use_gpu=False,
        music=MusicOptions(str(media["song"]), volume=0.5, duck=False),
    )
    assert _audio_streams(output) == 1
    assert _duration(output) == pytest.approx(4.0, abs=0.15)
    # En el tramo en silencio de la grabación se oye la música (repetida).
    assert _mean_volume(output, 0.5, 1.5) > -40


def test_ducking_lowers_music_while_talking(media, tmp_path):
    song = tmp_path / "larga.wav"
    _run("-f", "lavfi", "-i", "sine=frequency=880:duration=10", str(song))

    def music_only_level(duck):
        output = tmp_path / f"duck_{duck}.mp4"
        ClipService().export_clip(
            input_path=media["video"], output_path=output,
            start_time=0.0, end_time=6.0, use_gpu=False,
            music=MusicOptions(str(song), volume=0.5, duck=duck),
        )
        # Quitar la "voz" (220 Hz) y medir solo la música (880 Hz).
        result = subprocess.run(
            [FFMPEG, "-hide_banner", "-ss", "4", "-t", "1.5", "-i", str(output),
             "-vn", "-af", "highpass=f=600,highpass=f=600,highpass=f=600,volumedetect",
             "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return float(re.search(r"mean_volume:\s*(-?[\d.]+)", result.stderr).group(1))

    assert music_only_level(True) < music_only_level(False) - 6


def test_export_with_music_without_audio_track(media):
    output = media["dir"] / "clip_sin_audio.mp4"
    ClipService().export_clip(
        input_path=media["silent"], output_path=output,
        start_time=0.0, end_time=3.0, use_gpu=False,
        music=MusicOptions(str(media["song"])),
    )
    assert _audio_streams(output) == 1


def test_export_without_music_keeps_original_audio(media):
    output = media["dir"] / "clip_sin_musica.mp4"
    ClipService().export_clip(
        input_path=media["video"], output_path=output,
        start_time=0.0, end_time=2.0, use_gpu=False,
    )
    assert _audio_streams(output) == 1


def test_export_fails_clearly_if_song_is_missing(media):
    with pytest.raises(FileNotFoundError, match="canción"):
        ClipService().export_clip(
            input_path=media["video"], output_path=media["dir"] / "x.mp4",
            start_time=0.0, end_time=2.0, use_gpu=False,
            music=MusicOptions(str(media["dir"] / "no_existe.mp3")),
        )


def test_render_short_with_music(media):
    output = media["dir"] / "short.mp4"
    render_short(
        source=media["video"], output=output, start=0.5, end=4.5,
        input_size=(640, 360), layout="desenfocado", subtitles=False,
        use_gpu=False, music=MusicOptions(str(media["song"]), offset=0.7),
    )
    assert _audio_streams(output) == 1
    assert _duration(output) == pytest.approx(4.0, abs=0.15)


def test_auto_short_music_options(media):
    from src.application.clip_analysis_worker import _music_options

    assert _music_options(None) is None
    assert _music_options({"path": str(media["dir"] / "no.mp3")}) is None

    options = _music_options({"path": str(media["dir"]), "volume": 25, "duck": False})
    assert options.path.endswith("cancion.mp3")
    assert options.volume == pytest.approx(0.25)
    assert options.duck is False


def test_pick_track_uses_mood_subfolder(tmp_path):
    for folder, name in (("Épico", "himno.mp3"), ("gracioso", "risas.mp3"),
                         ("chill", "lofi.ogg")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(b"x")

    for seed in range(10):
        rng = random.Random(seed)
        assert pick_track(tmp_path, rng, mood="epico").endswith("himno.mp3")
        assert pick_track(tmp_path, rng, mood="gracioso").endswith("risas.mp3")

    # Sin subcarpeta para ese ambiente (o sin ambiente): cualquiera.
    picked = {
        Path(pick_track(tmp_path, random.Random(seed), mood=mood)).name
        for seed in range(30) for mood in ("tenso", "")
    }
    assert picked == {"himno.mp3", "risas.mp3", "lofi.ogg"}


def test_mood_reaches_the_short_music(tmp_path):
    from src.application.clip_analysis_worker import _music_options

    (tmp_path / "tenso").mkdir()
    (tmp_path / "tenso" / "suspense.mp3").write_bytes(b"x")
    (tmp_path / "otra.mp3").write_bytes(b"x")
    options = _music_options({"path": str(tmp_path)}, mood="tenso")
    assert options.path.endswith("suspense.mp3")
