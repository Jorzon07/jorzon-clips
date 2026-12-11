"""Al terminar el directo la app pregunta si se crea el vídeo para
YouTube. Si no, pide confirmar el borrado de la grabación."""

import json

import pytest

pytestmark = pytest.mark.ui

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from tests.ui.test_app_with_fake_obs import _make_video, app, pump  # noqa: E402,F401

Yes = QtWidgets.QMessageBox.StandardButton.Yes
No = QtWidgets.QMessageBox.StandardButton.No


def _window(monkeypatch, answers, vod=False):
    """answers: respuestas a question/warning, en orden."""
    asked = []

    def reply(kind):
        def _reply(*args, **kwargs):
            asked.append(kind)
            return answers.pop(0)
        return staticmethod(_reply)

    monkeypatch.setattr(QtWidgets.QMessageBox, "question", reply("question"))
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", reply("warning"))
    for name in ("information", "critical"):
        monkeypatch.setattr(
            QtWidgets.QMessageBox, name,
            staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Ok),
        )

    from src.infrastructure.config.settings_store import SETTINGS_PATH
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps({
        "obs_auto_connect": False,
        "vod_analysis_enabled": vod,
        "youtube_auto": True,
        "gemini_api_key": "clave-falsa",
    }))

    import src.main as main
    window = main.JorzonClips()
    window.save_window_geometry = lambda: None
    started = []
    window.start_long_video = lambda path, **k: started.append(path) or True
    vods = []
    window.start_vod_analysis = lambda path, *a, **k: vods.append(path)
    return window, asked, started, vods


@pytest.mark.parametrize("answers, exists, youtube", [
    ([Yes], True, True),            # sí: se crea el vídeo
    ([No, Yes], False, False),      # no + confirmar: se borra
    ([No, No], True, False),        # no + cancelar: se guarda
])
def test_pregunta_al_terminar_el_directo(app, tmp_path, monkeypatch,  # noqa: F811
                                         answers, exists, youtube):
    stream = tmp_path / "directo.mp4"
    _make_video(stream, seconds=2)
    window, asked, started, _ = _window(monkeypatch, list(answers))
    try:
        window.on_obs_recording_finished(str(stream), 0)
        pump(app, 0.3)
        assert asked == ["question", "warning"][:len(answers)]
        assert stream.exists() == exists
        assert bool(started) == youtube
    finally:
        window.close()
        pump(app, 0.3)


def test_con_shorts_borra_despues_del_analisis(app, tmp_path, monkeypatch):  # noqa: F811
    stream = tmp_path / "directo.mp4"
    _make_video(stream, seconds=2)
    window, asked, started, vods = _window(monkeypatch, [No, Yes], vod=True)
    try:
        window.on_obs_recording_finished(str(stream), 0)
        pump(app, 0.3)
        # Se pregunta enseguida, pero no se borra hasta tener los Shorts.
        assert asked == ["question", "warning"]
        assert vods and stream.exists()

        window.on_vod_finished(window._normalize_path(stream), {"moments": []})
        pump(app, 0.3)
        assert asked == ["question", "warning"]   # no vuelve a preguntar
        assert not started
        assert not stream.exists()
    finally:
        window.close()
        pump(app, 0.3)


def test_el_analisis_empieza_sin_esperar_la_respuesta(app, tmp_path,  # noqa: F811
                                                       monkeypatch):
    """Los Shorts se analizan mientras la pregunta sigue abierta. Si el
    análisis acaba antes de responder, se borra al responder."""
    stream = tmp_path / "directo.mp4"
    _make_video(stream, seconds=2)
    window, asked, started, vods = _window(monkeypatch, [], vod=True)
    key = window._normalize_path(stream)
    replies = []

    def answer(*args, **kwargs):
        # Mientras se muestra la pregunta: el análisis ya empezó y termina.
        asked.append("question")
        replies.append(bool(vods))
        window.on_vod_finished(key, {"moments": []})
        # No se pregunta otra vez ni se borra todavía.
        assert asked == ["question"] and stream.exists()
        return No

    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(answer))
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning",
        staticmethod(lambda *a, **k: asked.append("warning") or Yes),
    )
    try:
        window.on_obs_recording_finished(str(stream), 0)
        # El análisis empieza antes de preguntar.
        assert vods and not asked
        pump(app, 0.3)
        assert replies == [True]
        assert asked == ["question", "warning"]
        assert not started
        assert not stream.exists()
        assert not window.youtube_asking and not window.youtube_vod_results
    finally:
        window.close()
        pump(app, 0.3)
