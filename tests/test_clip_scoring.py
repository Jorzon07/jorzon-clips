from src.domain.services.clip_scoring import analyze_clip, text_score


def transcript_from(phrases):
    """phrases: lista de (inicio, fin, texto). Reparte las palabras."""
    segments = []
    for start, end, text in phrases:
        tokens = text.split()
        step = (end - start) / max(1, len(tokens))
        words = [
            {"word": tok, "start": start + i * step, "end": start + (i + 1) * step}
            for i, tok in enumerate(tokens)
        ]
        segments.append({"start": start, "end": end, "text": text, "words": words})
    return {"language": "es", "segments": segments}


def test_texto_de_reaccion_puntua_alto():
    score, reasons = text_score("¡No puede ser! jajaja qué locura")
    assert score >= 70
    assert "risas" in reasons


def test_texto_normal_puntua_bajo():
    score, _ = text_score("bueno ahora vamos a mirar el inventario y luego seguimos")
    assert score <= 30


def test_momento_bueno_se_conserva_y_se_recorta():
    transcript = transcript_from([
        (10.0, 14.0, "estamos buscando la salida"),
        (22.5, 25.0, "¡no puede ser! ¡qué locura!"),
        (26.0, 28.0, "jajaja madre mía"),
    ])
    result = analyze_clip(
        transcript, duration=40.0, trigger_start=23.0, trigger_end=25.0,
        audio_score=80, seconds_before=12, seconds_after=4,
    )
    assert result.keep
    assert result.score >= 60
    # Empieza al principio de una frase y no corta a mitad de palabra.
    assert result.suggested_start == 10.0
    assert 28.0 <= result.suggested_end <= 30.0


def test_pico_sin_palabras_del_micro_se_descarta():
    result = analyze_clip(
        {"segments": []}, duration=30.0, trigger_start=20, trigger_end=21,
        audio_score=45, is_mic=True,
    )
    assert not result.keep


def test_explosion_fuerte_del_juego_se_conserva():
    result = analyze_clip(
        {"segments": []}, duration=30.0, trigger_start=20, trigger_end=22,
        audio_score=85, is_mic=False,
    )
    assert result.keep


def test_limites_del_archivo():
    result = analyze_clip(
        {"segments": []}, duration=10.0, trigger_start=2, trigger_end=9,
        audio_score=90, is_mic=False, seconds_before=20, seconds_after=10,
    )
    assert result.suggested_start == 0.0
    assert result.suggested_end == 10.0
