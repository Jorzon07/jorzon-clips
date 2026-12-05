import io
import json
import urllib.error

import pytest

from src.domain.services.clip_scoring import analyze_clip, apply_verdict
from src.infrastructure.ai import clip_judge
from src.infrastructure.ai.clip_judge import (
    ClipJudgeError,
    GeminiClipJudge,
    build_prompt,
    parse_verdict,
)


TRANSCRIPT = {
    "segments": [
        {"start": 10.0, "end": 14.0, "text": "a ver, salto aquí",
         "words": [{"start": 10.0, "end": 10.5, "word": "a"},
                   {"start": 13.0, "end": 14.0, "word": "aquí"}]},
        {"start": 30.0, "end": 33.0, "text": "¡NOOO me caí a la lava!",
         "words": [{"start": 30.0, "end": 31.0, "word": "noo"},
                   {"start": 32.5, "end": 33.0, "word": "lava"}]},
    ]
}


def _verdict(**changes):
    verdict = {"score": 85, "keep": True, "category": "fallo",
               "title": "Me caí a la lava", "start": 9.0, "end": 34.0,
               "reason": "Fallo claro y gracioso"}
    verdict.update(changes)
    return verdict


def test_prompt_includes_timestamps_and_context():
    prompt = build_prompt(TRANSCRIPT, 60, 30, 33, "Mic/Aux", True, "Minecraft")
    assert "[30.0-33.0] ¡NOOO me caí a la lava!" in prompt
    assert "Minecraft" in prompt
    assert "micrófono" in prompt


def test_parse_verdict_clamps_and_validates():
    verdict = parse_verdict(json.dumps(_verdict(score=140)))
    assert verdict["score"] == 100
    with pytest.raises(ClipJudgeError):
        parse_verdict("no es json")
    with pytest.raises(ClipJudgeError):
        parse_verdict(json.dumps({"score": 10}))


def test_apply_verdict_uses_ai_cut_and_threshold():
    base = analyze_clip(TRANSCRIPT, duration=60, trigger_start=30,
                        trigger_end=33, audio_score=90, is_mic=True)
    good = apply_verdict(base, _verdict(), TRANSCRIPT, 60, keep_score=70)
    assert good.keep and good.title == "Me caí a la lava"
    assert good.suggested_start == 10.0      # ajustado al inicio de frase
    assert 33.0 <= good.suggested_end <= 34.0

    weak = apply_verdict(base, _verdict(score=65), TRANSCRIPT, 60, keep_score=70)
    assert not weak.keep

    rejected = apply_verdict(base, _verdict(keep=False, score=90), TRANSCRIPT, 60)
    assert not rejected.keep


def test_apply_verdict_ignores_too_short_cut():
    base = analyze_clip(TRANSCRIPT, duration=60, trigger_start=30,
                        trigger_end=33, audio_score=90, is_mic=True)
    result = apply_verdict(base, _verdict(start=30, end=32), TRANSCRIPT, 60)
    assert (result.suggested_start, result.suggested_end) == (
        base.suggested_start, base.suggested_end)


def test_loud_desktop_chatter_is_not_kept_by_rules():
    chatter = {"segments": [{"start": 40, "end": 55,
                             "text": "abrimos la cola y voy a cenar ahora",
                             "words": [{"start": 40 + i, "end": 40.5 + i, "word": "x"}
                                       for i in range(10)]}]}
    result = analyze_clip(chatter, duration=60, trigger_start=50,
                          trigger_end=54, audio_score=100, is_mic=False)
    assert not result.keep


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _http_error(code, message):
    body = json.dumps({"error": {"message": message}}).encode()
    return urllib.error.HTTPError("url", code, message, {}, io.BytesIO(body))


def test_gemini_request_and_404_fallback(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.get_method(), request.full_url))
        assert request.get_header("X-goog-api-key") == "clave"
        if "viejo:generateContent" in request.full_url:
            raise _http_error(404, "model not found")
        if request.full_url.endswith("pageSize=200"):
            return _Response(json.dumps({"models": [
                {"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-9-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embedding-1", "supportedGenerationMethods": ["embedContent"]},
            ]}).encode())
        payload = json.loads(request.data)
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        return _Response(json.dumps({"candidates": [{"content": {"parts": [
            {"text": json.dumps(_verdict())}]}}]}).encode())

    monkeypatch.setattr(clip_judge.urllib.request, "urlopen", fake_urlopen)
    judge = GeminiClipJudge("clave", "viejo", retries=0)
    verdict = judge.judge(TRANSCRIPT, 60, 30, 33)
    assert verdict["title"] == "Me caí a la lava"
    assert judge.model == "gemini-flash-lite-latest"
    assert "key=" not in calls[0][1]


def test_gemini_bad_key_message(monkeypatch):
    def fake_urlopen(request, timeout):
        raise _http_error(400, "API key not valid. Please pass a valid API key.")

    monkeypatch.setattr(clip_judge.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ClipJudgeError, match="no es válida"):
        GeminiClipJudge("mala", retries=0).judge(TRANSCRIPT, 60, 30, 33)


def test_busy_model_falls_back_to_another(monkeypatch):
    used = []

    def fake_urlopen(request, timeout):
        url = request.full_url
        if url.endswith("pageSize=200"):
            return _Response(json.dumps({"models": []}).encode())
        model = url.split("models/")[1].split(":")[0]
        used.append(model)
        if model == "gemini-flash-latest":
            raise _http_error(503, "This model is currently experiencing high demand.")
        return _Response(json.dumps({"candidates": [{"content": {"parts": [
            {"text": json.dumps(_verdict())}]}}]}).encode())

    monkeypatch.setattr(clip_judge.urllib.request, "urlopen", fake_urlopen)
    judge = GeminiClipJudge("clave", retries=0)
    assert judge.judge(TRANSCRIPT, 60, 30, 33)["keep"]
    assert used == ["gemini-flash-latest", "gemini-flash-lite-latest"]
    assert judge.model == "gemini-flash-lite-latest"


def test_flash_models_order(monkeypatch):
    def fake_urlopen(request, timeout):
        return _Response(json.dumps({"models": [
            {"name": f"models/{n}", "supportedGenerationMethods": ["generateContent"]}
            for n in ["gemini-2.5-flash-lite", "gemini-3-flash-preview",
                      "gemini-2.5-flash", "gemini-3.5-flash", "gemini-2.5-flash-image"]
        ]}).encode())

    monkeypatch.setattr(clip_judge.urllib.request, "urlopen", fake_urlopen)
    names = GeminiClipJudge("clave", retries=0)._find_flash_models()
    assert names[:2] == ["gemini-3.5-flash", "gemini-2.5-flash"]
    assert "gemini-2.5-flash-image" not in names


def test_publish_helpers():
    from src.domain.services.publish import publish_text, safe_filename
    from src.infrastructure.ai.clip_judge import clean_hashtags
    assert safe_filename('¿Me caí? "a la" lava: 100%/real') == "¿Me caí a la lava 100%real"
    assert safe_filename("  ...  ") == ""
    assert clean_hashtags(["#Minecraft", "minecraft", "humor gamer", "#fail!"]) == ["#minecraft", "#humorgamer", "#fail"]
    assert clean_hashtags("#a, #b") == ["#a", "#b"]
    assert publish_text("T", "D", "#a #b") == "T\n\nD\n\n#a #b"
    verdict = parse_verdict(json.dumps(_verdict(description="Qué susto", hashtags=["#Minecraft"])))
    assert verdict["description"] == "Qué susto" and verdict["hashtags"] == ["#minecraft"]


def test_verdict_and_moments_carry_the_music_mood():
    import json

    from src.domain.services.clip_scoring import ClipAnalysis, apply_verdict
    from src.infrastructure.ai.clip_judge import (
        MOMENTS_SCHEMA, PROMPT, RESPONSE_SCHEMA, VOD_PROMPT, parse_moments,
        parse_verdict,
    )

    assert "mood" in RESPONSE_SCHEMA["required"]
    assert "mood" in MOMENTS_SCHEMA["properties"]["moments"]["items"]["required"]
    assert "epico" in PROMPT and "epico" in VOD_PROMPT

    base = {"score": 80, "keep": True, "category": "jugada", "title": "t",
            "start": 0, "end": 20, "reason": "r", "description": "d",
            "hashtags": []}
    assert parse_verdict(json.dumps({**base, "mood": "Épico"}))["mood"] == "epico"
    assert parse_verdict(json.dumps({**base, "mood": "rarito"}))["mood"] == ""
    assert parse_verdict(json.dumps(base))["mood"] == ""

    moments = parse_moments(json.dumps({"moments": [{**base, "mood": "tenso"}]}), 60)
    assert moments[0]["mood"] == "tenso"

    analysis = ClipAnalysis(score=10, keep=False, suggested_start=0,
                            suggested_end=20, transcript="")
    verdict = parse_verdict(json.dumps({**base, "mood": "gracioso"}))
    assert apply_verdict(analysis, verdict, {"segments": []}, 30).mood == "gracioso"


def test_verdict_carries_tiktok_music_ideas():
    import json

    from src.domain.services.clip_scoring import ClipAnalysis, apply_verdict
    from src.domain.services.publish import music_text
    from src.infrastructure.ai.clip_judge import (
        MOMENTS_SCHEMA, PROMPT, RESPONSE_SCHEMA, VOD_PROMPT, parse_moments,
        parse_verdict,
    )

    assert "music" in RESPONSE_SCHEMA["required"]
    assert "music" in MOMENTS_SCHEMA["properties"]["moments"]["items"]["required"]
    assert "TikTok" in PROMPT and "buscador de sonidos" in VOD_PROMPT

    ideas = [
        {"style": "Phonk agresivo para la jugada", "search": "phonk gaming"},
        {"style": "", "search": "PHONK GAMING"},          # repetida
        {"style": "", "search": ""},                      # vacía
        {"style": "Épica orquestal", "search": "epic orchestra"},
        {"style": "Trap lento", "search": "slowed trap"},
        {"style": "Sobra", "search": "cuarta"},
    ]
    base = {"score": 80, "keep": True, "category": "jugada", "title": "t",
            "start": 0, "end": 20, "reason": "r", "description": "d",
            "hashtags": [], "mood": "epico", "music": ideas}
    verdict = parse_verdict(json.dumps(base))
    assert [i["search"] for i in verdict["music"]] == [
        "phonk gaming", "epic orchestra", "slowed trap"]
    assert parse_verdict(json.dumps({**base, "music": "nada"}))["music"] == []

    moments = parse_moments(json.dumps({"moments": [base]}), 60)
    assert len(moments[0]["music"]) == 3

    analysis = ClipAnalysis(score=10, keep=False, suggested_start=0,
                            suggested_end=20, transcript="")
    assert apply_verdict(analysis, verdict, {"segments": []}, 30).music == verdict["music"]

    text = music_text(verdict["music"])
    assert text.startswith("Música para TikTok:")
    assert "1. Phonk agresivo para la jugada (busca: phonk gaming)" in text
    assert music_text([]) == ""
