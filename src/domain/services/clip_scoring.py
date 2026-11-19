
"""Puntuación de clips automáticos y propuesta de recorte.

Combina lo fuerte que fue la reacción (audio) con lo que se dijo
(transcripción de Whisper). Python puro, sin dependencias.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List


# Expresiones típicas de reacción en directos en español.
REACTION_PHRASES = [
    "no puede ser", "que locura", "madre mia", "dios mio", "no me lo creo",
    "que paso", "que acaba de pasar", "por favor", "increible", "brutal",
    "vamos", "toma", "que bueno", "la madre", "no no no", "que fue eso",
    "me muero", "que miedo", "socorro", "ayuda", "corre", "que susto",
    "en serio", "imposible", "que rabia", "lo tengo", "lo logre",
    "gane", "gané", "victoria", "nooo", "siii", "wtf", "omg",
]

LAUGHTER = re.compile(r"\b(ja){2,}\b|\b(je){2,}\b|\b(ji){2,}\b|risas?\b|\bjaja\w*")
STRETCHED = re.compile(r"([aeiou])\1{2,}")   # "noooo", "siiii"


def _normalize(text):
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^\w\s!?¡¿()]", " ", text)


@dataclass
class ClipAnalysis:
    score: float
    keep: bool
    suggested_start: float
    suggested_end: float
    transcript: str
    reasons: List[str] = field(default_factory=list)


def _words(transcript):
    return [
        word
        for segment in transcript.get("segments", [])
        for word in segment.get("words", [])
    ]


def _text_between(transcript, start, end):
    return " ".join(
        segment["text"]
        for segment in transcript.get("segments", [])
        if segment["end"] >= start and segment["start"] <= end
    ).strip()


def text_score(text):
    """Puntuar un texto por expresiones de reacción. Devuelve (0-100, motivos)."""
    normalized = _normalize(text)
    reasons = []
    points = 0

    phrases = sorted({
        phrase for phrase in REACTION_PHRASES
        if _normalize(phrase).strip() and re.search(
            r"\b" + re.escape(_normalize(phrase).strip()) + r"\b", normalized
        )
    })

    if phrases:
        points += 25 * min(3, len(phrases))
        reasons.append("reacción: " + ", ".join(phrases[:3]))

    if LAUGHTER.search(normalized):
        points += 25
        reasons.append("risas")

    exclamations = text.count("!") + text.count("¡")
    if exclamations:
        points += min(20, 7 * exclamations)
        reasons.append("exclamaciones")

    if STRETCHED.search(normalized):
        points += 15
        reasons.append("palabras alargadas")

    return min(100, points), reasons


def _snap_start(transcript, start, search=4.0):
    """Empezar al principio de la frase más cercana antes del corte."""
    candidates = [
        segment["start"]
        for segment in transcript.get("segments", [])
        if start - search <= segment["start"] <= start + 1.0
    ]
    if not candidates:
        return start
    # Preferir empezar un poco antes que cortar una frase.
    return min(candidates, key=lambda value: (value > start, abs(value - start)))


def _snap_end(words, end, search=1.5, tail=0.3):
    """Terminar justo después de la palabra más cercana."""
    candidates = [word["end"] for word in words if abs(word["end"] - end) <= search]
    if not candidates:
        return end
    return max(candidates, key=lambda value: (-abs(value - end))) + tail


def analyze_clip(
    transcript,
    duration,
    trigger_start,
    trigger_end,
    audio_score,
    is_mic=True,
    seconds_before=20,
    seconds_after=4,
    keep_score=40,
):
    """Puntuar un clip y proponer dónde cortarlo.

    trigger_start / trigger_end: segundos dentro del archivo en los
    que el detector oyó el momento.
    """
    trigger_start = max(0.0, min(trigger_start, duration))
    trigger_end = max(trigger_start, min(trigger_end, duration))

    words = _words(transcript)

    # Lo que se dijo alrededor del momento.
    nearby = _text_between(transcript, trigger_start - 8, trigger_end + 4)
    speech_score, reasons = text_score(nearby)

    nearby_words = [
        word for word in words
        if trigger_start - 8 <= word["start"] <= trigger_end + 4
    ]
    if len(nearby_words) >= 6 and speech_score < 30:
        speech_score += 10
        reasons.append("hablas durante el momento")

    reasons.insert(0, f"audio {audio_score:.0f}/100")

    score = 0.55 * audio_score + 0.45 * speech_score

    # Un momento muy fuerte del juego sin palabras también vale.
    if not words and not is_mic and audio_score >= 70:
        score = max(score, keep_score)
        reasons.append("pico fuerte del juego")

    score = round(min(100.0, score), 1)

    start = max(0.0, trigger_start - seconds_before)
    end = min(duration, trigger_end + seconds_after)

    if words:
        start = max(0.0, _snap_start(transcript, start))
        end = min(duration, _snap_end(words, end))

    if end - start < 5:
        start = max(0.0, end - 5)

    full_text = " ".join(
        segment["text"] for segment in transcript.get("segments", [])
    ).strip()

    return ClipAnalysis(
        score=score,
        keep=score >= keep_score,
        suggested_start=round(start, 2),
        suggested_end=round(end, 2),
        transcript=full_text,
        reasons=reasons,
    )
