import json

import pytest

from src.domain.services.long_video import (
    Piece,
    chapters,
    chapters_text,
    limit_sections,
    merge_close,
    output_offsets,
    pad_sections,
    plan_pieces,
    remap_words,
    remove_dead_time,
    total_duration,
    youtube_description,
)
from src.domain.services.subtitles import build_ass
from src.infrastructure.ai.clip_judge import (
    ClipJudgeError,
    build_long_video_prompt,
    clean_tags,
    parse_long_video,
)
from src.infrastructure.media.background_music import MusicOptions, music_audio_filter
from src.infrastructure.media.long_video_renderer import parse_silences, part_graph


TRANSCRIPT = {"language": "es", "segments": [
    {"start": 10.0, "end": 12.0, "text": "hola chat",
     "words": [{"word": "hola", "start": 10.0, "end": 10.5},
               {"word": "chat", "start": 10.6, "end": 11.0}]},
    {"start": 100.0, "end": 102.0, "text": "¡no puede ser!",
     "words": [{"word": "¡no", "start": 100.0, "end": 100.3},
               {"word": "puede", "start": 100.4, "end": 100.8},
               {"word": "ser!", "start": 100.9, "end": 101.5}]},
]}


# --- Gemini ---------------------------------------------------------------

def test_prompt_has_target_and_transcript():
    prompt = build_long_video_prompt(TRANSCRIPT, 2 * 3600, target_minutes=12,
                                     context="Minecraft")
    assert "como máximo 12 minutos" in prompt and "entre 9 y 12" in prompt
    assert "NUNCA pasar de 12" in prompt
    assert "2:00:00" in prompt and "Minecraft" in prompt
    assert "[100.0-102.0] ¡no puede ser!" in prompt


def test_parse_long_video_sorts_merges_and_cleans():
    raw = {
        "title": "  El peor   directo  ",
        "description": "Pasó de todo.",
        "tags": ["#Minecraft", "minecraft", "  humor  ", ""],
        "thumbnail_text": "no puede ser",
        "game": " R.E.P.O. ",
        "thumbnail_scene": "A monster   chases robots",
        "summary": "  Pasó de todo. ",
        "thumbnail_prompt": "Miniatura con un monstruo",
        "mood": "Gracioso",
        "sections": [
            {"start": 300, "end": 400, "score": 70, "chapter": "La cueva"},
            {"start": 100, "end": 200, "score": 80, "chapter": ""},
            {"start": 190, "end": 250, "score": 90, "chapter": "Se cae"},
            {"start": 500, "end": 503, "score": 99, "chapter": "corto"},
            {"start": 900, "end": 99999, "score": 50, "chapter": "Final"},
            {"start": "x", "end": 10, "score": 1, "chapter": ""},
        ],
    }
    plan = parse_long_video(json.dumps(raw), duration=1000)
    assert plan["title"] == "El peor directo"
    assert plan["tags"] == ["minecraft", "humor"]
    assert plan["thumbnail_text"] == "NO PUEDE SER"
    assert plan["mood"] == "gracioso"
    assert plan["summary"] == "Pasó de todo."
    assert plan["thumbnail_prompt"] == "Miniatura con un monstruo"
    assert plan["game"] == "R.E.P.O." and plan["thumbnail_scene"] == "A monster chases robots"
    spans = [(s["start"], s["end"], s["chapter"]) for s in plan["sections"]]
    # 100-200 y 190-250 se unen; el primero siempre lleva capítulo; el
    # de 3 s se descarta y el último se recorta al final del directo.
    assert spans == [
        (100, 250, "Se cae"),
        (300, 400, "La cueva"),
        (900, 1000, "Final"),
    ]


def test_parse_long_video_without_sections_fails():
    with pytest.raises(ClipJudgeError):
        parse_long_video(json.dumps({"title": "x", "sections": []}), 100)
    with pytest.raises(ClipJudgeError):
        parse_long_video("no es json", 100)


def test_clean_tags_limit():
    assert len(clean_tags([f"t{i}" for i in range(30)])) == 12


# --- Tiempos muertos y montaje -------------------------------------------

def test_remove_dead_time_cuts_long_silences_with_margin():
    sections = [{"start": 0, "end": 60, "chapter": "A"}]
    pieces = remove_dead_time(sections, [(10, 20), (40, 41), (58, 70)])
    assert pieces == [
        Piece(0, 10.4, "A"),
        Piece(19.6, 40.4, ""),
        Piece(40.6, 58.4, ""),
    ]


def test_limit_sections_drops_worst_until_it_fits():
    sections = [
        {"start": 0, "end": 600, "score": 90, "chapter": "Inicio"},
        {"start": 1000, "end": 1900, "score": 40, "chapter": "Relleno"},
        {"start": 2000, "end": 2600, "score": 60, "chapter": ""},
        {"start": 3000, "end": 3600, "score": 80, "chapter": "Final"},
    ]
    kept = limit_sections(sections, 30 * 60)
    assert [s["start"] for s in kept] == [0, 2000, 3000]
    # El capítulo del tramo quitado pasa al siguiente.
    assert kept[1]["chapter"] == "Relleno"
    assert limit_sections(sections, 99999) == sections


def test_merge_close_joins_tiny_gaps():
    pieces = merge_close([Piece(0, 10, "A"), Piece(10.2, 20), Piece(25, 30, "B")])
    assert pieces == [Piece(0, 20, "A"), Piece(25, 30, "B")]


def test_pad_sections_never_overlap():
    padded = pad_sections(
        [{"start": 10, "end": 20}, {"start": 20.2, "end": 30}], duration=30
    )
    assert padded[0]["start"] == pytest.approx(9.7)
    assert padded[1]["start"] == padded[0]["end"]
    assert padded[1]["end"] == 30


def test_plan_pieces_and_offsets():
    sections = [{"start": 10, "end": 40, "chapter": "Uno"},
                {"start": 100, "end": 130, "chapter": "Dos"}]
    pieces = plan_pieces(sections, [(20, 30)], duration=200)
    assert [p.chapter for p in pieces] == ["Uno", "", "Dos"]
    assert output_offsets(pieces, offset=5)[0] == 5
    assert total_duration(pieces) == pytest.approx(
        sum(p.end - p.start for p in pieces)
    )


def test_chapters_follow_youtube_rules():
    pieces = [Piece(0, 60, "Empieza"), Piece(100, 105, "Muy corto"),
              Piece(200, 260, "Jefe"), Piece(300, 400, "Final")]
    items = chapters(pieces, intro=5)
    # La intro de 5 s y "Muy corto" (5 s) son demasiado cortos: el
    # capítulo siguiente ocupa su lugar.
    assert items == [(0.0, "Empieza"), (65.0, "Jefe"), (130.0, "Final")]
    items = chapters(pieces, intro=30)
    assert items[:2] == [(0.0, "Intro"), (30.0, "Empieza")]
    assert all(b[0] - a[0] >= 10 for a, b in zip(items, items[1:]))
    assert chapters_text([(0, "Intro"), (75, "Jefe"), (3725, "Final")]) == (
        "0:00 Intro\n1:15 Jefe\n1:02:05 Final"
    )


def test_chapters_need_three():
    assert chapters([Piece(0, 60, "A"), Piece(100, 200, "B")]) == []
    items = chapters([Piece(5, 60, "A"), Piece(100, 200, "B"), Piece(300, 400, "C")])
    assert items[0] == (0.0, "A")


def test_remap_words_to_video_time():
    pieces = [Piece(9.5, 12), Piece(99.5, 102)]
    words = remap_words(TRANSCRIPT, pieces)
    assert [w["word"] for w in words] == ["hola", "chat", "¡no", "puede", "ser!"]
    assert words[0]["start"] == pytest.approx(0.5)
    # El segundo trozo empieza a los 2.5 s del vídeo.
    assert words[2]["start"] == pytest.approx(3.0)


def test_youtube_description():
    text = youtube_description(
        "Pasó de todo.", [(0, "Intro"), (60, "Jefe"), (120, "Final")],
        ["minecraft", "humor gamer"],
    )
    assert text.startswith("Pasó de todo.\n\n0:00 Intro\n1:00 Jefe")
    assert text.endswith("#minecraft #humorgamer")


# --- FFmpeg ---------------------------------------------------------------

def test_parse_silences():
    stderr = (
        "[silencedetect @ 0x1] silence_start: 2.5\n"
        "[silencedetect @ 0x1] silence_end: 5.25 | silence_duration: 2.75\n"
        "[silencedetect @ 0x1] silence_start: 9\n"
    )
    assert parse_silences(stderr, offset=100, length=12) == [
        (102.5, 105.25), (109.0, 112.0)
    ]


def test_part_graph_joins_inputs():
    graph = part_graph([(10.0, True), (5.0, False)], 60, "ass=subs0.ass")
    assert "concat=n=2:v=1:a=1[cv][aout]" in graph
    assert "anullsrc" in graph and "[0:a:0]" in graph and "[1:a:0]" not in graph
    assert graph.endswith("[cv]ass=subs0.ass[vout]")
    assert "fps=60" in graph and "pad=1920:1080" in graph


def test_music_filter_with_delay_and_custom_voice():
    graph = music_audio_filter(
        60, MusicOptions("x.mp3"), voice="[main]", delay=4.5
    )
    assert "adelay=4500:all=1" in graph
    assert "[main]aresample" in graph and "[0:a:0]" not in graph
    # Por defecto, como siempre.
    assert "[0:a:0]" in music_audio_filter(10, MusicOptions("x.mp3"))
    assert "adelay" not in music_audio_filter(10, MusicOptions("x.mp3"))


def test_build_ass_sizes():
    ass = build_ass([(0, 1, "hola")], 940, width=1920, height=1080,
                    font_size=64, outline=4)
    assert "PlayResX: 1920" in ass and ",64,&H00FFFFFF" in ass
    assert ",1,4,3,5," in ass
    # Los Shorts siguen igual.
    assert ",84,&H00FFFFFF" in build_ass([(0, 1, "hola")], 900)


# --- Transcripción guardada ----------------------------------------------

def test_transcript_cache_reuses(tmp_path):
    from src.infrastructure.ai import transcript_cache

    video = tmp_path / "directo.mkv"
    video.write_bytes(b"x")
    calls = []

    class FakeTranscriber:
        def transcribe_long(self, path, duration, progress=None, should_stop=None,
                            **_kwargs):
            calls.append(path)
            return TRANSCRIPT

    first = transcript_cache.get_or_transcribe(
        FakeTranscriber(), video, 100, "small", "es"
    )
    second = transcript_cache.get_or_transcribe(
        FakeTranscriber(), video, 100, "small", "es"
    )
    assert first == second == TRANSCRIPT
    assert len(calls) == 1
    # Otro modelo de Whisper: otra transcripción.
    transcript_cache.get_or_transcribe(FakeTranscriber(), video, 100, "medium", "es")
    assert len(calls) == 2


def test_plan_long_video_asks_for_more_when_short(monkeypatch):
    from src.infrastructure.ai.clip_judge import GeminiClipJudge

    first = {"title": "T", "description": "", "tags": [], "thumbnail_text": "X",
             "game": "", "thumbnail_scene": "", "mood": "tenso",
             "sections": [{"start": 100, "end": 400, "score": 90, "chapter": "A"}]}
    extra = {"sections": [
        {"start": 350, "end": 500, "score": 70, "chapter": ""},
        {"start": 1000, "end": 2200, "score": 80, "chapter": "B"},
    ]}
    replies = [first, extra]
    prompts = []

    def fake_generate(self, body):
        prompts.append(body["contents"][0]["parts"][0]["text"])
        payload = replies.pop(0) if replies else {"sections": []}
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}

    monkeypatch.setattr(GeminiClipJudge, "_generate", fake_generate)
    plan = GeminiClipJudge("k").plan_long_video(TRANSCRIPT, 2 * 3600, target_minutes=30)
    spans = [(s["start"], s["end"]) for s in plan["sections"]]
    assert spans == [(100, 500), (1000, 2200)]
    assert "suman solo 5.0 minutos" in prompts[1] and "100-400 (A)" in prompts[1]


def test_parse_long_video_fixes_lowercase_title_description_and_chapters():
    raw = {
        "title": "cazando al cíclope en Assassin's Creed Odyssey",
        "description": "empezamos la aventura en Grecia. ¡no te lo pierdas!",
        "tags": ["Assassins Creed"],
        "thumbnail_text": "el cíclope",
        "sections": [
            {"start": 0, "end": 60, "score": 80, "chapter": "el encargo de Pénor"},
            {"start": 100, "end": 160, "score": 70, "chapter": "Modo foto"},
        ],
    }
    plan = parse_long_video(json.dumps(raw), duration=1000)
    assert plan["title"] == "Cazando al cíclope en Assassin's Creed Odyssey"
    assert plan["description"] == "Empezamos la aventura en Grecia. ¡No te lo pierdas!"
    assert [s["chapter"] for s in plan["sections"]] == ["El encargo de Pénor", "Modo foto"]
    assert plan["tags"] == ["assassins creed"]
    assert plan["thumbnail_text"] == "EL CÍCLOPE"


def test_sentence_case_only_touches_sentence_starts():
    from src.infrastructure.ai.clip_judge import sentence_case

    assert sentence_case("hola, ¡qué susto! ¿y ahora?") == "Hola, ¡qué susto! ¿Y ahora?"
    assert sentence_case("Ya está Bien") == "Ya está Bien"
    assert sentence_case("") == ""


def test_ffmpeg_con_muchos_errores_no_se_queda_colgado(tmp_path):
    """Si FFmpeg escribe muchos errores, no debe bloquearse la tubería."""
    import sys
    import threading

    from src.infrastructure.media.long_video_renderer import LongVideoRenderer

    script = (
        "import sys\n"
        "for i in range(20000):\n"
        "    sys.stderr.write('Error while decoding stream #0:0: dato roto\\n')\n"
        "sys.stdout.write('out_time_us=1000000\\nprogress=end\\n')\n"
        "sys.exit(1)\n"
    )
    renderer = LongVideoRenderer(use_gpu=False)
    result = []
    worker = threading.Thread(
        target=lambda: result.append(
            renderer._run([sys.executable, "-c", script], tmp_path, 1.0)
        ),
        daemon=True,
    )
    worker.start()
    worker.join(30)
    assert result, "FFmpeg se quedó colgado"
    ok, error = result[0]
    assert not ok
    assert "dato roto" in error
