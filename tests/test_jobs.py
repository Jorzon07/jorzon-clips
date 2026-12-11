"""Tiempo estimado, pausa y continuación de los trabajos largos."""

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from src.domain.services.eta import (
    EtaEstimator,
    QueueEta,
    format_duration,
    format_eta,
    stage_fraction,
)


# --- Tiempo estimado ---------------------------------------------------------

def test_eta_uses_recent_rate():
    eta = EtaEstimator(min_span=10)
    eta.update(0.0, now=0)
    assert eta.remaining(now=5) is None  # aún no hay datos suficientes
    eta.update(0.1, now=60)
    # 10 % por minuto: falta el 90 % → 9 minutos.
    assert eta.remaining(now=60) == pytest.approx(540)


def test_eta_ignores_jumps():
    eta = EtaEstimator(min_span=10)
    eta.update(0.0, now=0)
    # La transcripción ya estaba hecha: salta al 40 % de golpe.
    eta.update(0.4, now=1)
    eta.update(0.5, now=61)
    # Se mide desde el 40 %: 10 % por minuto → 5 minutos.
    assert eta.remaining(now=61) == pytest.approx(300)


def test_eta_grows_while_stuck():
    eta = EtaEstimator(min_span=10)
    eta.update(0.0, now=0)
    eta.update(0.5, now=100)
    assert eta.remaining(now=100) == pytest.approx(100)
    assert eta.remaining(now=200) > 100


def test_queue_eta_average():
    queue = QueueEta()
    assert queue.remaining(3) is None
    queue.start_item(now=0)
    queue.finish_item(now=30)
    queue.start_item(now=30)
    queue.finish_item(now=60)
    queue.start_item(now=60)
    # 3 clips por hacer a 30 s cada uno, el actual lleva 10 s.
    assert queue.remaining(3, now=70) == pytest.approx(80)
    assert queue.done == 2


def test_eta_texts():
    assert format_duration(30) == "menos de 1 min"
    assert format_duration(12 * 60) == "~12 min"
    assert format_duration(65 * 60) == "~1 h 05 min"
    assert format_eta(None).startswith("calculando")
    now = datetime(2026, 12, 5, 14, 0)
    assert format_eta(25 * 60, now=now) == "quedan ~25 min (hacia las 14:25)"


def test_stage_fraction():
    stages = [("a", 50), ("b", 25), ("c", 25)]
    assert stage_fraction(stages, "a", 0.5) == pytest.approx(0.25)
    assert stage_fraction(stages, "b") == pytest.approx(0.5)
    assert stage_fraction(stages, "c", 1.0) == pytest.approx(1.0)


# --- Whisper por trozos se puede continuar --------------------------------------

class _FakeWhisper:
    def __init__(self):
        self.calls = 0

    def transcribe(self, audio, **kwargs):
        self.calls += 1
        word = SimpleNamespace(word=" hola", start=1.0, end=1.5)
        segment = SimpleNamespace(start=1.0, end=1.5, text=" hola", words=[word])
        return iter([segment]), SimpleNamespace(language="es")


def test_transcribe_long_resumes_from_checkpoint(monkeypatch):
    from src.infrastructure.ai import transcriber as module

    monkeypatch.setattr(module, "load_audio", lambda *a, **k: np.ones(10, np.float32))
    whisper = _FakeWhisper()
    transcriber = module.Transcriber("small", "es")
    transcriber._model = whisper
    transcriber._device = "cpu"

    saved = []
    stop_after_first = lambda: len(saved) >= 1  # noqa: E731
    with pytest.raises(InterruptedError):
        transcriber.transcribe_long(
            "directo.mkv", 1800, should_stop=stop_after_first,
            checkpoint=lambda state: saved.append(dict(state)),
        )
    assert saved[-1]["offset"] == 600
    assert whisper.calls == 1

    result = transcriber.transcribe_long(
        "directo.mkv", 1800, resume=saved[-1],
        checkpoint=lambda state: saved.append(dict(state)),
    )
    # Solo se transcriben los dos trozos que faltaban.
    assert whisper.calls == 3
    # Cada trozo empieza 10 s antes (solape) para no cortar frases.
    assert [s["start"] for s in result["segments"]] == [1.0, 591.0, 1191.0]


def test_get_or_transcribe_keeps_partial(tmp_path):
    from src.infrastructure.ai import transcript_cache

    video = tmp_path / "directo.mkv"
    video.write_bytes(b"x")
    resumes = []

    class Paused:
        def transcribe_long(self, path, duration, progress=None,
                            should_stop=None, resume=None, checkpoint=None):
            resumes.append(resume)
            if resume is None:
                checkpoint({"offset": 600, "segments": [{"start": 1}],
                            "language": "es"})
                raise InterruptedError("Pausado.")
            return {"language": "es",
                    "segments": resume["segments"] + [{"start": 601}]}

    with pytest.raises(InterruptedError):
        transcript_cache.get_or_transcribe(Paused(), video, 1200, "small", "es")
    result = transcript_cache.get_or_transcribe(Paused(), video, 1200, "small", "es")
    assert resumes[1]["offset"] == 600
    assert len(result["segments"]) == 2
    assert transcript_cache.load_partial(video, "small", "es") is None


# --- Directo completo: pausar y continuar ----------------------------------------

def test_vod_analysis_pause_and_resume(tmp_path, monkeypatch):
    import src.application.vod_analysis_worker as module
    from src.infrastructure.job_checkpoint import load_state

    video = tmp_path / "directo.mkv"
    video.write_bytes(b"x")
    transcript = {"language": "es", "segments": [
        {"start": t, "end": t + 1, "text": "hola", "words": []}
        for t in (100, 400, 700)
    ]}
    monkeypatch.setattr(module, "get_or_transcribe", lambda *a, **k: transcript)

    picks = []

    def fake_pick(self, transcript, duration, **kwargs):
        picks.append(1)
        return [
            {"start": t, "end": t + 20, "score": 80, "title": f"M{t}"}
            for t in (100, 400, 700)
        ]

    monkeypatch.setattr(module.GeminiClipJudge, "pick_moments", fake_pick)

    worker = module.VodAnalysisWorker(lambda *a: None)
    cuts = []

    def fake_cut(source, output, start, duration, use_gpu=True):
        cuts.append(start)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"clip")
        if len(cuts) == 2:
            worker.pause()  # pulsas «Pausar» durante el segundo recorte

    monkeypatch.setattr(module, "cut_segment", fake_cut)
    progress = []
    worker.progress.connect(lambda path, text, fraction: progress.append(fraction))

    job = {"path": str(video), "duration": 900, "model": "small",
           "language": "es", "api_key": "x", "output_dir": str(tmp_path / "out")}

    with pytest.raises(InterruptedError):
        worker._process(job)
    assert load_state("vod", str(video))["cut"] == [1, 2]
    assert progress == sorted(progress)

    worker.resume()
    result = worker._process(job)
    assert len(picks) == 1          # Gemini no se repite
    assert len(cuts) == 3           # solo falta el tercer recorte
    assert len(result["moments"]) == 3
    assert load_state("vod", str(video)) == {}
    assert progress[-1] == 1.0


def test_worker_drops_queue_when_paused():
    from src.application.job_worker import PausableJobWorker

    worker = PausableJobWorker(lambda *a: None)
    worker.enqueue({"path": "a"})
    worker.enqueue({"path": "b"})
    assert worker.pause() == ["a", "b"]
    assert worker.is_paused() and worker.should_stop()
    worker.resume()
    assert not worker.should_stop()


def test_render_part_reuses_finished_parts(tmp_path, monkeypatch):
    from src.infrastructure.media.long_video_renderer import LongVideoRenderer

    renderer = LongVideoRenderer(use_gpu=True)
    renderer._total = 20.0
    (tmp_path / "part000.mkv").write_bytes(b"x")
    (tmp_path / "part000.mkv.done").write_text("libx264", encoding="utf-8")

    def no_ffmpeg(*a, **k):
        raise AssertionError("no debería codificar otra vez")

    monkeypatch.setattr(renderer, "_run", no_ffmpeg)
    name = renderer._render_part(
        tmp_path, 0, [(tmp_path / "x.mp4", 0.0, 10.0, True)], 30
    )
    assert name == "part000.mkv"
    assert renderer.encoders == ["libx264"]
    assert renderer._done == 10.0


def test_transcribe_long_no_corta_frases_entre_trozos(monkeypatch):
    """Una frase que cruza el límite de 10 minutos se transcribe entera
    en el trozo siguiente y no se repite."""
    from src.infrastructure.ai import transcriber as module

    calls = []

    def fake_audio(path, start=None, duration=None):
        calls.append((start, duration))
        return np.ones(10, np.float32)

    def segment(start, end, text):
        word = SimpleNamespace(word=" " + text, start=start, end=end)
        return SimpleNamespace(start=start, end=end, text=text, words=[word])

    class Whisper:
        def transcribe(self, audio, **kwargs):
            if len(calls) == 1:
                # Primer trozo (0-600): la última frase queda cortada.
                found = [segment(10, 20, "hola"), segment(585, 592, "frase larga"),
                         segment(595, 600, "no pue")]
            else:
                # Segundo trozo (590-1000): el final de la frase anterior (ya
                # transcrita) y la cortada, entera (595-603).
                found = [segment(0, 2, "larga"), segment(5, 13, "no puede ser"),
                         segment(100, 110, "fin")]
            return iter(found), SimpleNamespace(language="es")

    monkeypatch.setattr(module, "load_audio", fake_audio)
    transcriber = module.Transcriber("small", "es")
    transcriber._model = Whisper()
    transcriber._device = "cpu"

    result = transcriber.transcribe_long("directo.mkv", 1000)

    assert calls == [(0.0, 600), (590.0, 410.0)]
    texts = [(s["start"], s["text"]) for s in result["segments"]]
    assert texts == [(10, "hola"), (585, "frase larga"), (595.0, "no puede ser"),
                     (690.0, "fin")]
