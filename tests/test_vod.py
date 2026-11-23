import json
from types import SimpleNamespace

from src.domain.services.vod_moments import cut_window, live_clip_offsets, sub_transcript
from src.infrastructure.ai.clip_judge import build_vod_prompt, parse_moments


TRANSCRIPT = {"language": "es", "segments": [
    {"start": 100.0, "end": 104.0, "text": "mira esto",
     "words": [{"word": "mira", "start": 100.0, "end": 100.5},
               {"word": "esto", "start": 103.0, "end": 104.0}]},
    {"start": 3700.0, "end": 3703.0, "text": "¡me caí!",
     "words": [{"word": "¡me", "start": 3700.0, "end": 3700.4},
               {"word": "caí!", "start": 3701.0, "end": 3703.0}]},
]}


def test_cut_window_clamps():
    assert cut_window(1.0, 20.0, 18.0) == (0.0, 18.0)
    assert cut_window(100.0, 130.0, 5000.0) == (97.0, 132.0)


def test_sub_transcript_shifts_times():
    part = sub_transcript(TRANSCRIPT, 3695.0, 3710.0)
    assert len(part["segments"]) == 1
    seg = part["segments"][0]
    assert seg["start"] == 5.0 and seg["words"][0]["start"] == 5.0
    assert seg["words"][-1]["end"] == 8.0


def test_prompt_lists_existing_clips_and_clock():
    prompt = build_vod_prompt(TRANSCRIPT, 3 * 3600 + 5, "Minecraft", existing=[3701.0])
    assert "3:00:05" in prompt and "1:01:41" in prompt
    assert "[3700.0-3703.0] ¡me caí!" in prompt


def test_parse_moments_removes_overlaps_and_short_ones():
    raw = {"moments": [
        {"score": 70, "category": "humor", "title": "A", "start": 100, "end": 130, "reason": ""},
        {"score": 90, "category": "fallo", "title": "B", "start": 120, "end": 150, "reason": ""},
        {"score": 80, "category": "humor", "title": "C", "start": 500, "end": 502, "reason": ""},
        {"score": 60, "category": "humor", "title": "D", "start": 900, "end": 940, "reason": ""},
    ]}
    moments = parse_moments(json.dumps(raw), duration=1000, max_moments=8)
    assert [m["title"] for m in moments] == ["B", "D"]


def test_live_clip_offsets():
    clip = SimpleNamespace(created_at="2026-11-22 20:00:00", trigger_end=50.0,
                           recording_path="r.mp4")
    started = 1795377600.0 - 3600   # una hora antes (UTC)
    offsets = live_clip_offsets([clip], {"r.mp4": 60.0}, started, 7200)
    assert offsets == [3590.0]
    assert live_clip_offsets([clip], {"r.mp4": 60.0}, 0, 7200) == []


def test_taste_context():
    from src.domain.services.taste import build_context, format_taste
    assert format_taste([]) == ""
    assert build_context("", []) == "sin información"
    context = build_context("Minecraft", [
        {"liked": True, "title": "Me caí", "text": "¡noo! " * 100, "ai_score": 80},
        {"liked": False, "title": "Charla", "text": "abrimos la cola", "ai_score": 75.0},
    ])
    assert context.startswith("Minecraft")
    assert "LE GUSTÓ: «Me caí»" in context and "NO LE GUSTÓ: «Charla»" in context
    assert "la IA le había puesto 75" in context
    assert len(context) < 800
