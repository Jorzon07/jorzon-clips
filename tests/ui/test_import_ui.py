"""Importar grabaciones no congela la ventana: se hace en segundo plano."""

import json

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from tests.ui.test_app_with_fake_obs import _make_video, app, pump  # noqa: E402,F401


def test_importar_en_segundo_plano(app, tmp_path, monkeypatch):  # noqa: F811
    good = tmp_path / "directo.mp4"
    _make_video(good, seconds=2)
    broken = tmp_path / "roto.mp4"
    broken.write_bytes(b"no es un video")

    monkeypatch.setattr(
        QtWidgets.QFileDialog, "getOpenFileNames",
        staticmethod(lambda *a, **k: ([str(good), str(broken)], "")),
    )
    warnings = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning",
        staticmethod(lambda *a, **k: warnings.append(a[2])),
    )
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "information", staticmethod(lambda *a, **k: None)
    )

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({"obs_auto_connect": False}))

    import src.main as main
    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    try:
        window.import_recording()
        # Vuelve enseguida: el trabajo sigue en otro hilo.
        assert window.import_worker is not None
        assert pump(app, 30, until=lambda: window.import_worker is None)
        assert any(r.name == "directo.mp4" for r in window.recordings)
        assert len(warnings) == 1
        assert "Se importaron 1 grabaciones" in warnings[0]
        assert "roto.mp4" in warnings[0]
    finally:
        window.close()
        pump(app, 0.3)
