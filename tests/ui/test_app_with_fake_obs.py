"""La app completa contra un OBS falso: conexión, consejos, un grito
que se convierte en clip con su Short, y borrado al descartar.

Whisper y Gemini se sustituyen por respuestas fijas. Para saltar estas
pruebas: pytest -m "not ui".
"""

import json
import os
import subprocess
import time

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from PySide6.QtCore import QEventLoop  # noqa: E402

from tests.ui.fake_obs import FakeObs  # noqa: E402


def _make_video(path, seconds=12):
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True)


class FakeTranscriber:
    device = "cpu"

    def __init__(self, *args):
        pass

    def transcribe(self, path):
        words = [
            {"word": " no", "start": 2.0, "end": 2.4},
            {"word": " puede", "start": 2.4, "end": 2.9},
            {"word": " ser", "start": 2.9, "end": 3.4},
        ]
        return {"language": "es", "segments": [
            {"start": 2.0, "end": 3.4, "text": "no puede ser", "words": words}
        ]}


VERDICT = {
    "score": 88, "keep": True, "category": "reaccion", "title": "No puede ser",
    "start": 0.5, "end": 11.0, "reason": "reacción clara",
    "description": "Casi", "hashtags": ["#gaming"], "mood": "gracioso",
    "music": [{"style": "Música de circo", "search": "circus music"}],
}


@pytest.fixture
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield application


def pump(app, seconds, until=None):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until() if until else True


def test_un_grito_en_obs_acaba_en_short(app, tmp_path, monkeypatch):
    QtWidgets.QMessageBox.question = staticmethod(
        lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes
    )
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(
            QtWidgets.QMessageBox, name,
            staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Ok),
        )

    replay = tmp_path / "Replay 1.mp4"
    _make_video(replay)
    obs = FakeObs(replay_path=replay, replay_seconds=60)
    obs.set_levels(**{"Mic/Aux": -28, "Audio del escritorio": -30})

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_port": obs.port,
        "gemini_api_key": "clave-de-prueba",
        "auto_clip_cooldown_seconds": 5,
        "short_layout": "desenfocado",
        "vod_analysis_enabled": False,
    }))

    import src.main as main
    from src.infrastructure.ai import clip_judge

    monkeypatch.setattr(main, "Transcriber", FakeTranscriber)
    monkeypatch.setattr(
        clip_judge.GeminiClipJudge, "judge", lambda self, *a, **k: dict(VERDICT)
    )

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    window.resize(1400, 900)
    window.show()

    try:
        # Conecta y lee la configuración de OBS.
        assert pump(app, 15, until=lambda: window.obs_controller.connected)
        assert pump(app, 5, until=lambda: getattr(window, "obs_audio_setup", None))
        assert window.obs_audio_setup["replay_seconds"] == 60
        window.update_setup_status()
        assert "60 s" in window.home_page.tips_label.text()

        # Calentamiento del detector y después un grito.
        pump(app, 12)
        obs.set_levels(**{"Mic/Aux": -8, "Audio del escritorio": -30})
        pump(app, 2)
        obs.set_levels(**{"Mic/Aux": -28, "Audio del escritorio": -30})

        def short_ready():
            clips = window.auto_clip_repository.get_all()
            return any(c.short_path and os.path.isfile(c.short_path) for c in clips)

        assert pump(app, 120, until=short_ready), "no salió el Short"
        clip = window.auto_clip_repository.get_all()[0]
        assert clip.status == "bueno"
        assert clip.title == "No puede ser"
        assert "#gaming" in clip.hashtags
        assert clip.mood == "gracioso"
        assert "circus music" in clip.music_json
        publish = open(os.path.splitext(clip.short_path)[0] + ".txt", encoding="utf-8").read()
        assert "#gaming" in publish and "(busca: circus music)" in publish
        assert window.home_page.recent_list.count() == 1

        # Descartar borra el vídeo, el Short y el registro.
        short_path = clip.short_path
        window.set_auto_clip_discarded(clip.id, True)
        pump(app, 1)
        assert not os.path.exists(short_path)
        assert window.auto_clip_repository.get(clip.id) is None
    finally:
        window.close()
        obs.close()
        pump(app, 0.5)
