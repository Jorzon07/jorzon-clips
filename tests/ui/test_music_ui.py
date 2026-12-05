"""Música de fondo en la app: la tarjeta del Editor exporta con la
canción y recuerda la elección, y Configuración valida la ruta."""

import json
import re
import subprocess

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from tests.ui.test_app_with_fake_obs import _make_video, app, pump  # noqa: E402,F401


def _audio_streams(path):
    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return len(re.findall(r"Stream #\S+.*: Audio:", result.stderr))


def test_editor_exporta_con_musica_y_la_recuerda(app, tmp_path, monkeypatch):  # noqa: F811
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(
            QtWidgets.QMessageBox, name,
            staticmethod(lambda *a: QtWidgets.QMessageBox.StandardButton.Ok),
        )

    video = tmp_path / "grabacion.mp4"
    _make_video(video, seconds=6)
    song = tmp_path / "cancion.mp3"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "sine=frequency=880:duration=2", str(song),
    ], check=True)
    output = tmp_path / "clip.mp4"

    from src.infrastructure.config.settings_store import SETTINGS_PATH, SettingsStore
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_auto_connect": False,
        "vod_analysis_enabled": False,
        "music_volume": 30,
    }))

    import src.main as main
    from src.domain.models.recording import Recording

    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    window.show()

    try:
        # Sin canción: los controles están apagados.
        assert window.editor_music_options() is None
        assert not window.music_volume_slider.isEnabled()
        assert window.music_volume_slider.value() == 30

        window.set_editor_music(str(song))
        assert window.music_volume_slider.isEnabled()
        assert "cancion.mp3" in window.music_name_label.text()
        window.music_duck_checkbox.setChecked(False)

        window.load_recording(Recording(
            id=None, name="grabacion", path=str(video), duration=6,
            width=1280, height=720, fps=30, codec="h264", file_size=1,
        ))
        assert pump(app, 10, until=lambda: window.media_player.duration() > 0)
        window.media_player.pause()
        window.trim_start.setValue(1.0)
        window.trim_end.setValue(4.0)
        window.export_format_combo.setCurrentIndex(
            window.export_format_combo.findData("horizontal")
        )
        window.gpu_export_checkbox.setChecked(False)

        monkeypatch.setattr(
            QtWidgets.QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: (str(output), "")),
        )
        window.export_clip()
        assert window.export_worker.music.path == str(song)
        assert window.export_worker.music.duck is False
        assert window.export_worker.music.volume == pytest.approx(0.3)
        assert pump(app, 60, until=lambda: not window.export_worker.isRunning())
        pump(app, 0.5)

        assert output.is_file()
        assert _audio_streams(output) == 1

        saved = SettingsStore().load()
        assert saved.editor_music_path == str(song)
        assert saved.music_duck is False

        # Quitar la canción deja la exportación sin música.
        window.set_editor_music("")
        assert window.editor_music_options() is None
    finally:
        window.close()
        pump(app, 0.5)


def test_configuracion_valida_la_musica_de_los_shorts(app, tmp_path):  # noqa: F811
    from src.infrastructure.config.settings_store import AppSettings
    from src.presentation.pages.settings_page import SettingsPage

    page = SettingsPage(AppSettings())
    page.load(AppSettings())

    page.short_music_input.setText(str(tmp_path / "no_existe.mp3"))
    assert "Música de fondo" in page._validate(page.current_settings())

    (tmp_path / "tema.ogg").write_bytes(b"x")
    page.short_music_input.setText(str(tmp_path))
    page.music_volume_input.setValue(40)
    settings = page.current_settings()
    assert page._validate(settings) is None
    assert settings.short_music_path == str(tmp_path)
    assert settings.music_volume == 40
