"""Vídeo para YouTube desde Grabaciones: Gemini (falso) elige los
tramos, la app monta el vídeo 16:9 con intro y deja los textos listos.
Whisper y Gemini se sustituyen por respuestas fijas."""

import json
import re
import subprocess

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from tests.ui.test_app_with_fake_obs import app, pump  # noqa: E402,F401


def _make_stream(path, seconds=60):
    """Vídeo con voz (pitido) y un silencio largo entre los 12 y 22 s."""
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=30:duration={seconds}",
        "-f", "lavfi",
        "-i", f"sine=f=440:sample_rate=48000:d={seconds},"
              "volume='if(between(t,12,22),0,1)':eval=frame",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ], check=True)


def _info(path):
    return subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stderr


TRANSCRIPT = {"language": "es", "segments": [
    {"start": 2.0, "end": 3.0, "text": "empieza el directo",
     "words": [{"word": "empieza", "start": 2.0, "end": 2.5},
               {"word": "el", "start": 2.5, "end": 2.7},
               {"word": "directo", "start": 2.7, "end": 3.0}]},
    {"start": 30.0, "end": 31.0, "text": "no puede ser",
     "words": [{"word": "no", "start": 30.0, "end": 30.3},
               {"word": "puede", "start": 30.3, "end": 30.6},
               {"word": "ser", "start": 30.6, "end": 31.0}]},
]}

PLAN = {
    "title": "Mi directo: no puede ser",
    "description": "Lo mejor del directo.",
    "tags": ["gaming", "humor"],
    "thumbnail_text": "NO PUEDE SER",
    "game": "R.E.P.O.",
    "thumbnail_scene": "A huge monster chases three tiny robots",
    "summary": "Jorge y sus amigos entran a la mansión y un monstruo los persigue.",
    "thumbnail_prompt": "Miniatura de YouTube 16:9: un monstruo gigante persigue a tres robots.",
    "mood": "gracioso",
    "sections": [
        {"start": 1.0, "end": 25.0, "score": 80, "chapter": "Empieza"},
        {"start": 28.0, "end": 38.0, "score": 90, "chapter": "No puede ser"},
        {"start": 45.0, "end": 58.0, "score": 70, "chapter": "Final"},
    ],
}


def test_crear_video_de_youtube_desde_grabaciones(app, tmp_path, monkeypatch):  # noqa: F811
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(
            QtWidgets.QMessageBox, name,
            staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Ok),
        )
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question",
        staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Yes),
    )

    stream = tmp_path / "directo.mp4"
    _make_stream(stream)
    intro = tmp_path / "intro.mp4"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=red:size=1920x1080:rate=30:duration=2",
        "-c:v", "libx264", "-preset", "ultrafast", str(intro),
    ], check=True)
    song = tmp_path / "cancion.mp3"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "sine=frequency=880:duration=3", str(song),
    ], check=True)

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_auto_connect": False,
        "vod_analysis_enabled": False,
        "gemini_api_key": "clave-falsa",
        "youtube_intro_path": str(intro),
        "short_music_path": str(song),
        "youtube_target_minutes": 5,
        "openai_api_key": "sk-falsa",
        "youtube_make_thumbnails": True,
        "youtube_ai_thumbnail": True,
    }))

    import src.application.long_video_worker as worker_module
    import src.main as main
    from src.infrastructure.ai.clip_judge import parse_long_video

    asked = {}

    def fake_plan(self, transcript, duration, target_minutes=15, context=""):
        asked["target"] = target_minutes
        return parse_long_video(json.dumps(PLAN), duration)

    monkeypatch.setattr(worker_module.GeminiClipJudge, "plan_long_video", fake_plan)
    monkeypatch.setattr(
        worker_module, "get_or_transcribe", lambda *a, **k: TRANSCRIPT
    )
    # Sin GPU en las pruebas.
    original = worker_module.LongVideoRenderer.__init__

    def cpu_only(self, use_gpu=True, **kwargs):
        original(self, use_gpu=False, **kwargs)

    monkeypatch.setattr(worker_module.LongVideoRenderer, "__init__", cpu_only)

    # OpenAI falso: la miniatura con IA se crea sola al hacer el vídeo.
    from PIL import Image
    ai_calls = []

    class FakeGenerator:
        name = "Falso"
        uses_images = True

        def __init__(self, key, model=None, quality="medium"):
            ai_calls.append((key, model, quality))

        def generate(self, images, prompt, output):
            ai_calls.append(([image.size for image in images], prompt))
            Image.new("RGB", (1280, 720), "orange").save(output)
            return output

    # Tu portada de referencia (estilo y mascota).
    from src.infrastructure.media.thumbnail_maker import DEFAULT_REFERENCE
    DEFAULT_REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1672, 941), "purple").save(DEFAULT_REFERENCE)

    from src.infrastructure.ai.image_generator import FallbackGenerator

    def fake_build(provider, openai_key, openai_model, quality, *rest):
        return FallbackGenerator([FakeGenerator(openai_key, openai_model, quality)])

    monkeypatch.setattr(worker_module, "build_image_generator", fake_build)

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    window.show()

    try:
        recording = window.import_obs_file(str(stream))
        assert recording is not None
        window.refresh_recordings()
        window.library_list.setCurrentRow(0)

        window.create_youtube_for_selected_recording()
        assert window.youtube_in_progress(recording.path)
        assert pump(app, 120, until=lambda: window.youtube_done(recording.path))
        pump(app, 0.3)

        row = window.youtube_repository.get(recording.path)
        video = row["file"]
        assert video.endswith("Mi directo no puede ser.mp4"), video
        assert asked["target"] == 5

        info = _info(video)
        assert "1920x1080" in info
        assert len(re.findall(r"Stream #\S+.*: Audio:", info)) == 1
        hours, minutes, seconds = re.search(
            r"Duration: (\d+):(\d+):([\d.]+)", info
        ).groups()
        length = float(seconds) + int(minutes) * 60
        # 2 s de intro + (24 + 10 + 13 s de tramos) - casi 10 s de silencio.
        assert 38 < length < 47, length

        result = json.loads(
            open(video[:-4] + ".json", encoding="utf-8").read()
        )
        assert result["thumbnail_text"] == "NO PUEDE SER"
        assert result["music"] == str(song)
        assert [title for _, title in result["chapters"]] == [
            "Empieza", "No puede ser", "Final"
        ]
        text = open(video[:-4] + ".txt", encoding="utf-8").read()
        assert "0:00 Empieza" in text and "#gaming #humor" in text
        assert "RESUMEN DEL DIRECTO" in text and "un monstruo los persigue" in text
        assert "PROMPT PARA LA MINIATURA" in text and "tres robots" in text

        # La grabación no se borra al crearlo a mano.
        assert stream.is_file()
        assert not window.youtube_result_button.isHidden()

        # La portada es una ilustración con IA a partir de la referencia
        # (no un fotograma): no se crean las de plantilla.
        assert result["ai_thumbnail"].endswith("miniatura_ia_1.jpg")
        assert result["thumbnails"] == []
        assert ai_calls[0] == ("sk-falsa", "gpt-image-1", "medium")
        sizes, prompt = ai_calls[1]
        assert sizes == [(1672, 941)]
        assert '"R.E.P.O."' in prompt and "huge monster" in prompt
        assert "ILLUSTRATION" in prompt and "ART STYLE" in prompt
        assert "Portada con IA incluida (Falso)" in window.youtube_status_label.text()
        assert result["game"] == "R.E.P.O."

        from src.presentation.dialogs.youtube_result import YoutubeResultDialog
        dialog = YoutubeResultDialog(result, window)
        assert dialog.title_input.text() == "Mi directo: no puede ser"
        assert "0:00 Empieza" in dialog.description_input.toPlainText()
        assert not dialog.ai_buttons[0].isHidden()
        assert all(b.isHidden() for b in dialog.thumbnail_buttons)
        assert "mansión" in dialog.summary_input.toPlainText()
        both = dialog._summary_and_prompt()
        assert both.startswith("Miniatura de YouTube") and "Contexto del directo:" in both
        dialog.close()

        # Sin clave avisa; con un generador falso dibuja otra portada.
        from dataclasses import replace
        window.settings = replace(
            window.settings, openai_api_key="", thumbnail_provider="openai"
        )
        dialog = YoutubeResultDialog(
            result, window, ai_factory=window.make_image_generator
        )
        dialog.generate_with_ai()
        assert "Falta la clave de OpenAI" in dialog.ai_status.text()

        prompts = []

        class OtherGenerator:
            def generate(self, images, prompt, output):
                prompts.append((len(images), prompt))
                Image.new("RGB", (1280, 720), "purple").save(output)
                return output

        dialog = YoutubeResultDialog(
            result, window, ai_factory=OtherGenerator, context="REPO",
            reference=DEFAULT_REFERENCE, mascot="a cat with a VR visor",
        )
        dialog.game_input.setText("Minecraft")
        dialog.generate_with_ai()
        assert not dialog.ai_button.isEnabled()
        assert pump(app, 10, until=dialog.ai_button.isEnabled)
        assert "Lista: miniatura_ia_2.jpg" in dialog.ai_status.text()
        count, prompt = prompts[0]
        assert count == 1 and '"Minecraft"' in prompt
        assert "a cat with a VR visor" in prompt
        dialog.close()
    finally:
        window.close()
        pump(app, 0.5)


def test_configuracion_del_video_de_youtube(app, tmp_path):  # noqa: F811
    from src.infrastructure.config.settings_store import AppSettings
    from src.presentation.pages.settings_page import SettingsPage

    page = SettingsPage(AppSettings())
    page.load(AppSettings())
    # Por defecto: automático al terminar el directo, máximo 40 minutos.
    assert page.youtube_auto_check.isChecked()
    assert page.youtube_minutes_input.value() == 40
    # Las miniaturas las hace Jorge: solo resumen y prompt.
    assert not page.youtube_make_thumbnails_check.isChecked()
    assert not page.youtube_ai_thumbnail_check.isChecked()
    # Sin subtítulos en el vídeo largo.
    assert not page.youtube_subtitles_check.isChecked()

    page.youtube_intro_input.setText(str(tmp_path / "no_existe.mp4"))
    assert "Intro" in page._validate(page.current_settings())

    (tmp_path / "intro.mp4").write_bytes(b"x")
    page.youtube_intro_input.setText(str(tmp_path / "intro.mp4"))
    page.youtube_auto_check.setChecked(True)
    page.youtube_minutes_input.setValue(20)
    page.youtube_reference_input.setText(str(tmp_path / "no.png"))
    assert "referencia" in page._validate(page.current_settings())
    page.youtube_reference_input.setText("")
    page.openai_key_input.setText(" sk-prueba ")
    page.openai_quality_combo.setCurrentIndex(
        page.openai_quality_combo.findData("high")
    )
    settings = page.current_settings()
    assert settings.openai_api_key == "sk-prueba"
    assert settings.openai_image_quality == "high"
    assert settings.openai_image_model == "gpt-image-1"
    assert page._validate(settings) is None
    assert settings.youtube_auto and settings.youtube_target_minutes == 20
    assert not settings.youtube_subtitles
    assert settings.youtube_thumbnail_reference == ""
    assert settings.youtube_intro_path == str(tmp_path / "intro.mp4")
