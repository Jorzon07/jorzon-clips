"""Pausar el vídeo de YouTube a mitad, cerrar la app y continuar.

Lo ya hecho (plan de Gemini y partes del vídeo) no se repite al
continuar, y la barra muestra el avance y el tiempo que falta.
"""

import json
import threading

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from tests.ui.test_app_with_fake_obs import app, pump  # noqa: E402,F401
from tests.ui.test_youtube_ui import PLAN, TRANSCRIPT, _make_stream  # noqa: E402


def test_pausar_y_continuar_video_de_youtube(app, tmp_path, monkeypatch):  # noqa: F811
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(
            QtWidgets.QMessageBox, name,
            staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Ok),
        )
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question",
        staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Yes),
    )

    stream = tmp_path / "directo_pausa.mp4"
    _make_stream(stream)
    intro = tmp_path / "intro.mp4"
    _make_stream(intro, seconds=2)

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_auto_connect": False,
        "vod_analysis_enabled": False,
        "gemini_api_key": "clave-falsa",
        "youtube_intro_path": str(intro),
        "short_music_path": "",
        "youtube_target_minutes": 5,
        "youtube_make_thumbnails": False,
    }))

    import src.application.long_video_worker as worker_module
    import src.main as main
    from src.infrastructure.ai.clip_judge import parse_long_video
    from src.infrastructure.job_checkpoint import job_dir
    from src.infrastructure.media.long_video_renderer import LongVideoRenderer
    from src.presentation.widgets.job_progress import PAUSED

    plans = []

    def fake_plan(self, transcript, duration, target_minutes=15, context=""):
        plans.append(1)
        return parse_long_video(json.dumps(PLAN), duration)

    monkeypatch.setattr(worker_module.GeminiClipJudge, "plan_long_video", fake_plan)
    monkeypatch.setattr(
        worker_module, "get_or_transcribe", lambda *a, **k: TRANSCRIPT
    )
    original_init = LongVideoRenderer.__init__

    def cpu_only(self, use_gpu=True, **kwargs):
        original_init(self, use_gpu=False, **kwargs)

    monkeypatch.setattr(LongVideoRenderer, "__init__", cpu_only)

    # Tras la primera parte (la intro), esperar a que la prueba pulse
    # «Pausar» para que la pausa llegue a mitad del montaje.
    encoded = []
    first_part = threading.Event()
    go_on = threading.Event()
    original_run = LongVideoRenderer._run

    def watched_run(self, command, cwd, length, weight=1.0):
        result = original_run(self, command, cwd, length, weight)
        name = command[-1]
        encoded.append(name)
        if name == "part000.mkv" and not first_part.is_set():
            first_part.set()
            go_on.wait(30)
        return result

    monkeypatch.setattr(LongVideoRenderer, "_run", watched_run)

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    window.show()
    try:
        recording = window.import_obs_file(str(stream))
        window.refresh_recordings()
        window.start_long_video(recording.path)
        assert not window.youtube_progress.isHidden()

        assert pump(app, 60, until=first_part.is_set)
        pump(app, 0.3)
        # La barra avanza y tiene el detalle del paso.
        assert window.youtube_progress.bar.value() > 0
        assert "Montando el vídeo" in window.youtube_progress.detail_label.text()

        window.pause_youtube_video()
        assert window.youtube_progress.state() in ("pausing", PAUSED)
        go_on.set()
        assert pump(app, 30, until=lambda: window.youtube_progress.state() == PAUSED)
        assert window.youtube_repository.get(recording.path)["status"] == "pausado"
        assert window.youtube_in_progress(recording.path)
        assert "En pausa" in window.work_eta_label.text()
        assert (job_dir("youtube", recording.path, create=False)
                / "parts" / "part000.mkv.done").is_file()
    finally:
        go_on.set()
        window.close()

    # Al volver a abrir la app sigue en pausa, sin empezar sola.
    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    window.show()
    try:
        pump(app, 0.5)
        assert window.youtube_worker.is_paused()
        assert window.youtube_progress.state() == PAUSED
        assert window.youtube_progress.button.text() == "Continuar"
        assert len(plans) == 1

        window.youtube_progress.button.click()
        assert pump(app, 120, until=lambda: window.youtube_done(recording.path))
        pump(app, 0.3)

        # Gemini no se volvió a llamar y la intro no se codificó otra vez.
        assert len(plans) == 1
        assert encoded.count("part000.mkv") == 1
        assert encoded.count("part001.mkv") == 1
        assert window.youtube_progress.isHidden()
        assert not job_dir("youtube", recording.path, create=False).exists()
        assert "Vídeo para YouTube listo" in window.youtube_status_label.text()

        # No dejar el vídeo: otras pruebas esperan el mismo nombre.
        from pathlib import Path
        video = Path(window.youtube_repository.get(recording.path)["file"])
        for suffix in (".mp4", ".txt", ".json"):
            video.with_suffix(suffix).unlink(missing_ok=True)
    finally:
        window.close()


def test_pausar_cola_de_clips_sigue_en_pausa_al_reabrir(app, tmp_path, monkeypatch):  # noqa: F811
    from tests.ui.test_app_with_fake_obs import FakeTranscriber, _make_video

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_auto_connect": False,
        "ai_judge_enabled": False,
        "short_auto_export": False,
        "delete_discarded": False,
    }))

    import src.main as main
    from src.domain.models.auto_clip import AutoClip, STATUS_PENDING
    from src.presentation.widgets.job_progress import PAUSED

    monkeypatch.setattr(main, "Transcriber", FakeTranscriber)

    video = tmp_path / "clip_pausa.mp4"
    _make_video(video, seconds=4)

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    try:
        recording = window.import_obs_file(str(video))
        clip = window.auto_clip_repository.create(AutoClip(
            id=None, recording_path=recording.path, trigger_start=1.0,
            trigger_end=2.0, audio_score=10.0, input_name="Mic",
            is_mic=True, camera_rect="",
        ))
        window.refresh_auto_clips()
        window.pause_clip_analysis()
        # Un clip nuevo durante la pausa (por ejemplo, del directo).
        window.enqueue_analysis(clip)
        pump(app, 1.0)
        # En pausa: el clip espera.
        assert window.auto_clip_repository.get(clip.id).status == STATUS_PENDING
        assert window.auto_clips_page.clips_progress.state() == PAUSED
        assert "en pausa" in window.auto_clips_page.queue_label.text()
    finally:
        window.close()

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    try:
        pump(app, 1.0)
        assert window.analysis_worker.is_paused()
        assert window.auto_clip_repository.get(clip.id).status == STATUS_PENDING
        assert window.auto_clips_page.clips_progress.state() == PAUSED

        window.auto_clips_page.clips_progress.button.click()
        assert pump(app, 30, until=lambda: window.auto_clip_repository.get(
            clip.id).status not in (STATUS_PENDING, "analizando"))
        pump(app, 0.3)
        assert window.auto_clips_page.clips_progress.isHidden()
        assert not window.analysis_worker.is_paused()
    finally:
        window.close()
