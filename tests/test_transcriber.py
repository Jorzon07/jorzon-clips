"""Transcriber: extraer el audio con FFmpeg y pasar a la CPU si la GPU falla."""

import subprocess

import numpy as np
import pytest

imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

from src.infrastructure.ai import transcriber as module  # noqa: E402
from src.infrastructure.ai.transcriber import (  # noqa: E402
    SAMPLE_RATE,
    Transcriber,
    load_audio,
)


def _ffmpeg(*args):
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *args],
        check=True,
    )


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    path = tmp_path_factory.mktemp("audio") / "tono.mkv"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "3", "-c:a", "aac", str(path))
    return path


def test_extrae_audio_mono_a_16_khz(tone):
    audio = load_audio(tone)
    assert audio.dtype == np.float32
    assert abs(audio.size - 3 * SAMPLE_RATE) < SAMPLE_RATE * 0.1
    assert np.abs(audio).max() > 0.1


def test_extrae_un_trozo(tone):
    audio = load_audio(tone, start=1.0, duration=1.0)
    assert abs(audio.size - SAMPLE_RATE) < SAMPLE_RATE * 0.1


def test_trozo_despues_del_final_esta_vacio(tone):
    # Al final de un directo puede pedirse un trozo sin audio: no es error.
    assert load_audio(tone, start=10.0, duration=1.0).size == 0


def test_video_sin_audio_da_un_error_claro(tmp_path):
    silent = tmp_path / "mudo.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-t", "1",
            "-c:v", "libx264", "-preset", "ultrafast", str(silent))
    with pytest.raises(RuntimeError, match="No se pudo extraer el audio"):
        load_audio(silent)


class _Model:
    def __init__(self, device, fail=False):
        self.device = device
        self.fail = fail

    def transcribe(self, audio, **kwargs):
        if self.fail:
            raise RuntimeError("cublas64_12.dll no encontrado")
        from types import SimpleNamespace
        word = SimpleNamespace(word=" hola", start=0.1, end=0.4)
        segment = SimpleNamespace(start=0.1, end=0.4, text=" hola", words=[word])
        return iter([segment]), SimpleNamespace(language="es")


def _fake_loader(monkeypatch, cuda_load_fails=False, cuda_run_fails=False):
    loaded = []

    def load(self, device):
        loaded.append(device)
        if device == "cuda" and cuda_load_fails:
            raise RuntimeError("CUDA no disponible")
        self._model = _Model(device, fail=device == "cuda" and cuda_run_fails)
        self._device = device

    monkeypatch.setattr(Transcriber, "_load", load)
    monkeypatch.setattr(module, "load_audio", lambda *a, **k: np.ones(10, np.float32))
    return loaded


def test_usa_la_gpu_si_puede(monkeypatch):
    loaded = _fake_loader(monkeypatch)
    transcriber = Transcriber("small", "es")
    result = transcriber.transcribe("clip.mkv")
    assert loaded == ["cuda"] and transcriber.device == "cuda"
    assert result["segments"][0]["text"] == "hola"
    assert result["segments"][0]["words"] == [{"word": "hola", "start": 0.1, "end": 0.4}]


def test_sin_gpu_carga_en_la_cpu(monkeypatch):
    loaded = _fake_loader(monkeypatch, cuda_load_fails=True)
    transcriber = Transcriber("small", "es")
    transcriber.transcribe("clip.mkv")
    assert loaded == ["cuda", "cpu"] and transcriber.device == "cpu"


def test_si_la_gpu_falla_al_transcribir_repite_en_la_cpu(monkeypatch):
    # Las librerías de CUDA pueden faltar y solo fallar al transcribir.
    loaded = _fake_loader(monkeypatch, cuda_run_fails=True)
    transcriber = Transcriber("small", "es")
    result = transcriber.transcribe("clip.mkv")
    assert loaded == ["cuda", "cpu"] and transcriber.device == "cpu"
    assert result["language"] == "es"


def test_largo_tambien_pasa_a_la_cpu(monkeypatch):
    loaded = _fake_loader(monkeypatch, cuda_run_fails=True)
    transcriber = Transcriber("small", "es")
    result = transcriber.transcribe_long("directo.mkv", 30)
    assert loaded == ["cuda", "cpu"]
    assert [s["text"] for s in result["segments"]] == ["hola"]


def test_en_la_cpu_un_error_no_se_esconde(monkeypatch):
    _fake_loader(monkeypatch, cuda_load_fails=True)
    transcriber = Transcriber("small", "es")
    transcriber._ensure_model()
    transcriber._model.fail = True
    with pytest.raises(RuntimeError, match="cublas"):
        transcriber.transcribe("clip.mkv")


def test_idioma_vacio_detecta_solo():
    assert Transcriber("small", "").language is None
