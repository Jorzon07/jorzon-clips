
"""Juez de clips con Gemini (API de Google, capa gratuita).

Lee la transcripción con tiempos de un clip y decide si vale la pena
para TikTok / Shorts / Reels: puntuación, título y dónde cortar.
Usa solo la biblioteca estándar (urllib), sin dependencias nuevas.
"""

import json
import re
import time
import urllib.error
import urllib.request

from src.infrastructure.app_logging import get_logger
from src.domain.services.highlight_detector import describe_input


log = get_logger("ai_judge")

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-flash-latest"
# Si el modelo elegido está saturado o sin cuota, probar estos.
FALLBACK_MODELS = ["gemini-flash-lite-latest"]
# Errores con los que vale la pena probar otro modelo.
RETRY_OTHER_MODEL = (404, 429, 500, 503)

CATEGORIES = ["humor", "reaccion", "jugada", "fallo", "historia", "ninguno"]
# Ambiente de la música de fondo (nombres de las subcarpetas de música).
MOODS = ["epico", "gracioso", "tenso", "emotivo", "chill"]

# Ideas de música para ponerla al subir el clip a TikTok.
MUSIC_SCHEMA = {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "style": {"type": "STRING"},
                    "search": {"type": "STRING"},
                },
                "required": ["style", "search"],
            },
        }

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "score": {"type": "INTEGER"},
        "keep": {"type": "BOOLEAN"},
        "category": {"type": "STRING", "enum": CATEGORIES},
        "title": {"type": "STRING"},
        "start": {"type": "NUMBER"},
        "end": {"type": "NUMBER"},
        "reason": {"type": "STRING"},
        "description": {"type": "STRING"},
        "hashtags": {"type": "ARRAY", "items": {"type": "STRING"}},
        "mood": {"type": "STRING", "enum": MOODS},
        "music": MUSIC_SCHEMA,
    },
    "required": ["score", "keep", "category", "title", "start", "end",
                 "reason", "description", "hashtags", "mood", "music"],
}

PROMPT = """Eres editor de clips para TikTok, YouTube Shorts y Reels de un \
streamer hispanohablante pequeño. Te paso la transcripción (con segundos) \
de un fragmento de {duration:.0f} s de su directo. En el segundo \
{trigger_start:.1f}–{trigger_end:.1f} hubo un pico de volumen en \
"{input_name}" ({source}); puede ser un momento fuerte o solo ruido.

Sobre el canal: {context}

Decide si hay un clip que alguien que NO conoce al streamer vería entero \
y compartiría. Sé exigente: la mayoría de fragmentos de un directo NO \
valen. Puntúa alto solo si hay algo concreto:
- humor con remate claro, una reacción exagerada o genuina, una jugada \
o un fallo que se entienda, una historia corta con final;
- se entiende sin contexto previo;
- engancha en los primeros 2-3 segundos.
Puntúa bajo la charla normal, la logística ("¿abrimos la cola?", "voy a \
cenar"), frases cortadas o momentos que solo entiende quien estaba ahí.

Guía de puntuación: 0-30 charla sin interés, 30-60 algo curioso pero \
flojo, 60-80 subible, 80-100 muy bueno.

Si vale, elige start y end (segundos del fragmento, entre 8 y 45 s de \
duración): empieza justo antes del gancho o del contexto mínimo \
necesario y termina tras el remate, sin cortar frases. Si no vale, \
devuelve keep=false y el mejor tramo igualmente.

title: título corto en español para redes (máx. 60 caracteres), \
llamativo pero fiel a lo que pasa, sin hashtags.
reason: una frase en español explicando la nota.
description: 1-2 frases en español para la descripción del vídeo, con \
gancho y sin hashtags.
hashtags: 3 a 6 hashtags en minúsculas sin espacios (incluye el juego si \
se sabe; nada de #fyp genéricos repetidos).
mood: ambiente de la música de fondo que le pega al clip: "epico" \
(jugadas, victorias, momentos de subidón), "gracioso" (humor, fallos \
tontos), "tenso" (miedo, sustos, situaciones al límite), "emotivo" \
(historias o momentos sentidos) o "chill" (charla tranquila, momentos \
relajados).
music: 3 ideas distintas de música de fondo para cuando lo suba a \
TikTok, que peguen con el mood. Cada una con style (una frase corta: \
género o tipo de sonido y por qué encaja) y search (lo que escribiría en \
el buscador de sonidos de TikTok, 2 a 5 palabras; puede ser un género, \
un tipo de sonido o una canción muy conocida que suela usarse así).

Transcripción:
{lines}
"""


MOMENTS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "moments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "score": {"type": "INTEGER"},
                    "category": {"type": "STRING", "enum": CATEGORIES},
                    "title": {"type": "STRING"},
                    "start": {"type": "NUMBER"},
                    "end": {"type": "NUMBER"},
                    "reason": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "hashtags": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "mood": {"type": "STRING", "enum": MOODS},
                    "music": MUSIC_SCHEMA,
                },
                "required": ["score", "category", "title", "start", "end",
                             "reason", "description", "hashtags", "mood",
                             "music"],
            },
        },
    },
    "required": ["moments"],
}

VOD_PROMPT = """Eres editor de clips para TikTok, YouTube Shorts y Reels de un \
streamer hispanohablante pequeño. Te paso la transcripción completa (con \
segundos) de un directo de {duration}.

Sobre el canal: {context}
{existing}
Elige como máximo {max_moments} momentos que alguien que NO conoce al \
streamer vería enteros y compartiría. Sé exigente: es mejor devolver 2 \
buenos que {max_moments} flojos, y puedes devolver una lista vacía. Busca:
- humor con remate claro, reacciones exageradas o genuinas, jugadas o \
fallos que se entiendan, historias cortas con final;
- que se entienda sin contexto previo y enganche en los primeros 2-3 s.
Descarta la charla normal, la logística, los problemas técnicos y lo que \
solo entiende quien estaba ahí.

Para cada momento: start y end en segundos del directo (entre 15 y 60 s \
de duración), empezando justo antes del gancho o del contexto mínimo y \
terminando tras el remate, sin cortar frases. score 0-100 (60-80 subible, \
80-100 muy bueno). title: título corto en español para redes (máx. 60 \
caracteres), fiel a lo que pasa, sin hashtags. reason: una frase.
description: 1-2 frases en español para la descripción del vídeo, con \
gancho y sin hashtags.
hashtags: 3 a 6 hashtags en minúsculas sin espacios (incluye el juego si \
se sabe; nada de #fyp genéricos repetidos).
mood: ambiente de la música de fondo que le pega al clip: "epico" \
(jugadas, victorias, momentos de subidón), "gracioso" (humor, fallos \
tontos), "tenso" (miedo, sustos, situaciones al límite), "emotivo" \
(historias o momentos sentidos) o "chill" (charla tranquila, momentos \
relajados).
music: 3 ideas distintas de música de fondo para cuando lo suba a \
TikTok, que peguen con el mood. Cada una con style (una frase corta: \
género o tipo de sonido y por qué encaja) y search (lo que escribiría en \
el buscador de sonidos de TikTok, 2 a 5 palabras; puede ser un género, \
un tipo de sonido o una canción muy conocida que suela usarse así).

Transcripción:
{lines}
"""


def clean_music(raw, limit=3):
    """[{"style", "search"}, ...] sin vacíos ni repetidos."""
    ideas = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        style = str(item.get("style") or "").strip()[:140]
        search = str(item.get("search") or "").strip()[:60]
        if not (style or search):
            continue
        if search and any(i["search"].lower() == search.lower() for i in ideas):
            continue
        ideas.append({"style": style, "search": search})
    return ideas[:limit]


def clean_mood(raw):
    """Uno de MOODS, o "" si el modelo no dio uno válido."""
    mood = str(raw or "").strip().lower().replace("é", "e")
    return mood if mood in MOODS else ""


def clean_hashtags(raw, limit=6):
    """Normalizar a ["#minecraft", ...] sin duplicados."""
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    result = []
    for tag in raw or []:
        tag = "".join(ch for ch in str(tag).lower() if ch.isalnum() or ch == "_")
        tag = f"#{tag}" if tag else ""
        if tag and tag not in result:
            result.append(tag)
    return result[:limit]


def _clock(seconds):
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def build_vod_prompt(transcript, duration, context="", existing=(),
                     max_moments=8, max_chars=600000):
    lines = format_transcript(transcript, max_chars=max_chars)
    existing_text = ""
    if existing:
        existing_text = (
            "\nYa hay clips de estos instantes (no los repitas): "
            + ", ".join(f"{_clock(t)} ({t:.0f} s)" for t in existing) + "\n"
        )
    return VOD_PROMPT.format(
        duration=_clock(duration),
        context=context.strip() or "sin información",
        existing=existing_text,
        max_moments=max_moments,
        lines=lines or "(sin voz)",
    )


def parse_moments(text, duration, max_moments=8):
    """Validar la lista de momentos del modelo."""
    try:
        data = json.loads(text)
        raw = data["moments"] if isinstance(data, dict) else data
    except (ValueError, KeyError, TypeError) as error:
        raise ClipJudgeError(f"Respuesta de la IA no válida: {text[:200]}") from error

    moments = []
    for item in raw:
        try:
            start = max(0.0, float(item["start"]))
            end = min(float(duration), float(item["end"]))
            moment = {
                "score": max(0, min(100, int(round(float(item["score"]))))),
                "keep": True,
                "category": str(item.get("category") or "ninguno"),
                "title": str(item.get("title") or "").strip()[:80],
                "start": start,
                "end": end,
                "reason": str(item.get("reason") or "").strip(),
                "description": str(item.get("description") or "").strip(),
                "hashtags": clean_hashtags(item.get("hashtags")),
                "mood": clean_mood(item.get("mood")),
                "music": clean_music(item.get("music")),
            }
        except (KeyError, TypeError, ValueError):
            continue
        if end - start < 5:
            continue
        # Sin solapes: si dos se pisan, quedarse con el de más nota.
        clash = next(
            (m for m in moments if start < m["end"] and end > m["start"]), None
        )
        if clash:
            if clash["score"] >= moment["score"]:
                continue
            moments.remove(clash)
        moments.append(moment)

    moments.sort(key=lambda m: m["score"], reverse=True)
    return moments[:max_moments]


class ClipJudgeError(Exception):
    pass


# Inicio de frase: comienzo del texto o tras . ! ? (y espacios), saltando
# los signos de apertura y comillas que pueda haber delante de la letra.
_SENTENCE_START = re.compile(r'(^|[.!?…]\s+|\n\s*)([¡¿"«“(\s]*)(\w)')


def sentence_case(text):
    """Mayúscula al inicio de cada frase, sin tocar el resto.

    La IA a veces escribe títulos, descripciones y capítulos todo en
    minúsculas. Esto solo sube la primera letra de cada frase; los nombres
    propios dependen del prompt.
    """
    return _SENTENCE_START.sub(
        lambda m: m.group(1) + m.group(2) + m.group(3).upper(), text or ""
    )


def format_transcript(transcript, max_chars=12000):
    lines = []
    for segment in transcript.get("segments", []):
        text = (segment.get("text") or "").strip()
        if text:
            lines.append(
                f"[{segment['start']:.1f}-{segment['end']:.1f}] {text}"
            )
    joined = "\n".join(lines)
    return joined[-max_chars:] if len(joined) > max_chars else joined


def build_prompt(transcript, duration, trigger_start, trigger_end,
                 input_name, is_mic, context=""):
    lines = format_transcript(transcript) or "(sin voz: no se dijo nada)"
    return PROMPT.format(
        duration=float(duration),
        trigger_start=float(trigger_start),
        trigger_end=float(trigger_end),
        input_name=input_name or "audio",
        source=describe_input(input_name, is_mic),
        context=context.strip() or "sin información",
        lines=lines,
    )


def parse_verdict(text):
    """Convertir la respuesta JSON del modelo a un dict validado."""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ClipJudgeError(f"Respuesta de la IA no válida: {text[:200]}") from error

    try:
        verdict = {
            "score": max(0, min(100, int(round(float(data["score"]))))),
            "keep": bool(data["keep"]),
            "category": str(data.get("category") or "ninguno"),
            "title": str(data.get("title") or "").strip()[:80],
            "start": float(data["start"]),
            "end": float(data["end"]),
            "reason": str(data.get("reason") or "").strip(),
            "description": str(data.get("description") or "").strip(),
            "hashtags": clean_hashtags(data.get("hashtags")),
            "mood": clean_mood(data.get("mood")),
            "music": clean_music(data.get("music")),
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ClipJudgeError(f"Faltan datos en la respuesta de la IA: {text[:200]}") from error

    return verdict


LONG_VIDEO_PROMPT = """Eres editor de vídeos de YouTube de un streamer \
hispanohablante pequeño. Te paso la transcripción completa (con segundos) \
de un directo de {duration}. Hay que convertirlo en UN vídeo horizontal \
para YouTube de como máximo {target} minutos con lo más destacado del \
directo.

Sobre el canal: {context}

Elige los tramos que se quedan, en orden cronológico, para que el vídeo \
cuente lo que pasó en el directo y se vea entero sin aburrir:
- humor, reacciones, jugadas, fallos, historias y momentos de tensión, \
con el contexto mínimo para entenderlos;
- cada tramo empieza al principio de una frase y termina tras el remate, \
sin cortar frases; entre 20 s y 4 min por tramo;
- descarta la charla de relleno, la logística (\"¿me oís?\", saludos \
largos, esperas, cargas), los problemas técnicos y lo que solo entiende \
quien estaba ahí;
- la suma de los tramos debe quedar entre {min_target} y {target} \
minutos y NUNCA pasar de {target}; si el directo no da para tanto, \
mejor más corto que con relleno.

Para cada tramo: start y end en segundos del directo, score 0-100 y \
chapter: nombre corto del capítulo en español (máx. 40 caracteres) si \
con ese tramo empieza una parte nueva del vídeo, o "" si sigue la misma. \
Pon entre 3 y 10 capítulos en total y el primer tramo siempre con \
capítulo.

Del vídeo completo:
title: título para YouTube en español (máx. 70 caracteres), llamativo \
pero fiel a lo que pasa, sin hashtags.
description: 2-4 frases en español para la descripción, con gancho, sin \
hashtags ni capítulos.
Ortografía del título, la descripción y los capítulos: como en español \
normal, con mayúscula al empezar y después de cada punto, y en los \
nombres propios (personas, lugares, juegos y personajes); el resto en \
minúscula. Nada todo en minúsculas ni todo en mayúsculas, y sin poner \
cada palabra en mayúscula como en inglés. Ejemplo de título: "Cazando al \
cíclope en Assassin's Creed Odyssey"; de capítulo: "Conocemos a Barnabas \
y su barco".
tags: 5 a 12 etiquetas de YouTube en minúsculas (incluye el juego si se \
sabe).
thumbnail_text: 2 a 4 palabras en MAYÚSCULAS para la miniatura, que \
den ganas de hacer clic (no repitas el título).
game: nombre oficial del juego que se juega (tal como se escribe su \
logo, p. ej. "R.E.P.O." o "Minecraft"), o "" si no se sabe.
summary: resumen DETALLADO en español (200-350 palabras) de lo que pasó \
en el directo, para que otra IA pueda diseñar la miniatura sin verlo: \
juego y modo, con quién jugaba, la historia en orden, los momentos más \
fuertes (sustos, fallos, risas, jugadas) con detalles visuales \
(enemigos, lugares, objetos, colores), frases memorables entre comillas \
y el ambiente general.
thumbnail_prompt: prompt en español, listo para pegar en una IA de \
imágenes, para crear la miniatura de YouTube 16:9 de este vídeo: \
escena concreta del momento más llamativo, personajes y enemigos del \
juego con expresiones exageradas, el logo del juego grande, colores \
vivos y neón; indica que use la imagen de referencia adjunta para el \
estilo y para la mascota del canal. Sin explicaciones, solo el prompt.
thumbnail_scene: en inglés, 1-2 frases que describan una escena \
ilustrada y exagerada del momento más fuerte del vídeo para la portada: \
qué personajes, enemigos u objetos del juego aparecen y qué está \
pasando (sin texto en la imagen).
mood: ambiente de la música de fondo para el vídeo: "epico", \
"gracioso", "tenso", "emotivo" o "chill".

Transcripción:
{lines}
"""


LONG_VIDEO_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "description": {"type": "STRING"},
        "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
        "thumbnail_text": {"type": "STRING"},
        "game": {"type": "STRING"},
        "thumbnail_scene": {"type": "STRING"},
        "summary": {"type": "STRING"},
        "thumbnail_prompt": {"type": "STRING"},
        "mood": {"type": "STRING", "enum": MOODS},
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "start": {"type": "NUMBER"},
                    "end": {"type": "NUMBER"},
                    "score": {"type": "INTEGER"},
                    "chapter": {"type": "STRING"},
                },
                "required": ["start", "end", "score", "chapter"],
            },
        },
    },
    "required": ["title", "description", "tags", "thumbnail_text", "game",
                 "thumbnail_scene", "summary", "thumbnail_prompt", "mood",
                 "sections"],
}


def build_long_video_prompt(transcript, duration, target_minutes=40,
                            context="", max_chars=600000):
    target = max(1, int(target_minutes))
    return LONG_VIDEO_PROMPT.format(
        duration=_clock(duration),
        target=target,
        min_target=max(1, round(target * 0.75)),
        context=context.strip() or "sin información",
        lines=format_transcript(transcript, max_chars=max_chars) or "(sin voz)",
    )


def clean_tags(raw, limit=12):
    """Etiquetas de YouTube sin '#', repetidas ni vacías."""
    tags = []
    for item in raw or []:
        tag = " ".join(str(item).replace("#", " ").split()).lower()[:40]
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:limit]


def clean_sections(raw_sections, duration, min_section=8.0):
    """Tramos válidos, en orden y sin solapes (los que se pisan se unen)."""
    sections = []
    for item in raw_sections or []:
        try:
            start = max(0.0, float(item["start"]))
            end = min(float(duration), float(item["end"]))
            score = max(0, min(100, int(round(float(item.get("score", 0))))))
        except (KeyError, TypeError, ValueError):
            continue
        if end - start < min_section:
            continue
        sections.append({
            "start": start,
            "end": end,
            "score": score,
            "chapter": sentence_case(
                " ".join(str(item.get("chapter") or "").split())[:40]
            ),
        })

    sections.sort(key=lambda s: s["start"])
    merged = []
    for section in sections:
        if merged and section["start"] < merged[-1]["end"]:
            last = merged[-1]
            last["end"] = max(last["end"], section["end"])
            last["score"] = max(last["score"], section["score"])
            last["chapter"] = last["chapter"] or section["chapter"]
            continue
        merged.append(section)
    return merged


def parse_long_video(text, duration, min_section=8.0):
    """Validar el plan del vídeo largo: tramos en orden y sin solapes."""
    try:
        data = json.loads(text)
        raw_sections = data["sections"]
    except (ValueError, KeyError, TypeError) as error:
        raise ClipJudgeError(f"Respuesta de la IA no válida: {text[:200]}") from error

    merged = clean_sections(raw_sections, duration, min_section)

    if not merged:
        raise ClipJudgeError("La IA no eligió ningún tramo para el vídeo.")

    if not merged[0]["chapter"]:
        merged[0]["chapter"] = "Empieza el directo"

    return {
        "title": sentence_case(" ".join(str(data.get("title") or "").split())[:100]),
        "description": sentence_case(str(data.get("description") or "").strip()),
        "tags": clean_tags(data.get("tags")),
        "thumbnail_text": " ".join(
            str(data.get("thumbnail_text") or "").split()
        ).upper()[:40],
        "game": " ".join(str(data.get("game") or "").split())[:40],
        "thumbnail_scene": " ".join(
            str(data.get("thumbnail_scene") or "").split()
        )[:600],
        "summary": str(data.get("summary") or "").strip(),
        "thumbnail_prompt": str(data.get("thumbnail_prompt") or "").strip(),
        "mood": clean_mood(data.get("mood")),
        "sections": merged,
    }


EXTEND_PROMPT = """Eres editor de vídeos de YouTube. Estás montando un \
vídeo con lo más destacado de un directo de {duration}. Ya elegiste \
estos tramos (segundos del directo), que suman solo {current} minutos:
{chosen}

El vídeo debe durar entre {min_target} y {target} minutos. Añade tramos \
NUEVOS de la transcripción que sumen unos {missing} minutos más: los \
mejores momentos que quedan (humor, reacciones, jugadas, fallos, \
tensión, historias), cada uno de 20 s a 4 min, empezando y terminando \
en frases completas y SIN solaparse con los ya elegidos. Para cada uno: \
start, end, score 0-100 y chapter (nombre corto si empieza una parte \
nueva del vídeo, o "").

Transcripción:
{lines}
"""

EXTEND_SCHEMA = {
    "type": "OBJECT",
    "properties": {"sections": LONG_VIDEO_SCHEMA["properties"]["sections"]},
    "required": ["sections"],
}


def sections_minutes(sections):
    return sum(s["end"] - s["start"] for s in sections) / 60


def build_extend_prompt(transcript, duration, sections, target_minutes,
                        max_chars=600000):
    target = max(1, int(target_minutes))
    current = sections_minutes(sections)
    chosen = "\n".join(
        f"- {s['start']:.0f}-{s['end']:.0f} ({s['chapter'] or 'sigue'})"
        for s in sections
    )
    return EXTEND_PROMPT.format(
        duration=_clock(duration),
        current=round(current, 1),
        chosen=chosen,
        min_target=max(1, round(target * 0.75)),
        target=target,
        missing=max(1, round(target * 0.9 - current)),
        lines=format_transcript(transcript, max_chars=max_chars) or "(sin voz)",
    )


class GeminiClipJudge:

    def __init__(self, api_key, model=DEFAULT_MODEL, timeout=60, retries=3):
        if not api_key:
            raise ClipJudgeError("Falta la clave de Gemini.")
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self.timeout = timeout
        self.retries = retries

    # ------------------------------------------------------------------

    def judge(self, transcript, duration, trigger_start, trigger_end,
              input_name="", is_mic=False, context=""):
        prompt = build_prompt(
            transcript, duration, trigger_start, trigger_end,
            input_name, is_mic, context,
        )
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
                "responseSchema": RESPONSE_SCHEMA,
            },
        }
        response = self._generate(body)
        return parse_verdict(self._response_text(response))

    def pick_moments(self, transcript, duration, context="", existing=(),
                     max_moments=8):
        """Elegir los mejores momentos de un directo completo."""
        prompt = build_vod_prompt(
            transcript, duration, context, existing, max_moments
        )
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
                "responseSchema": MOMENTS_SCHEMA,
            },
        }
        response = self._generate(body)
        return parse_moments(self._response_text(response), duration, max_moments)

    def plan_long_video(self, transcript, duration, target_minutes=40,
                        context=""):
        """Elegir los tramos, capítulos, título y textos del vídeo largo."""
        prompt = build_long_video_prompt(
            transcript, duration, target_minutes, context
        )
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.4,
                "responseMimeType": "application/json",
                "responseSchema": LONG_VIDEO_SCHEMA,
            },
        }
        response = self._generate(body)
        plan = parse_long_video(self._response_text(response), duration)

        # Si se quedó corto y el directo da para más, pedir más tramos
        # (pasa sobre todo con los modelos «lite» de respaldo).
        enough = 0.75 * target_minutes
        possible = duration / 60 * 0.6
        for _ in range(2):
            current = sections_minutes(plan["sections"])
            if current >= enough or current >= possible:
                break
            log.info("Guion corto (%.1f min de %d): pidiendo más tramos",
                     current, target_minutes)
            try:
                extra = self._extend(transcript, duration, plan["sections"],
                                     target_minutes)
            except ClipJudgeError as error:
                log.warning("No se pudieron añadir tramos: %s", error)
                break
            merged = clean_sections(plan["sections"] + extra, duration)
            if sections_minutes(merged) <= current + 0.5:
                break
            plan["sections"] = merged
        return plan

    def _extend(self, transcript, duration, sections, target_minutes):
        prompt = build_extend_prompt(transcript, duration, sections, target_minutes)
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.4,
                "responseMimeType": "application/json",
                "responseSchema": EXTEND_SCHEMA,
            },
        }
        response = self._generate(body)
        try:
            raw = json.loads(self._response_text(response))["sections"]
        except (ValueError, KeyError, TypeError) as error:
            raise ClipJudgeError("Respuesta de la IA no válida") from error
        return clean_sections(raw, duration)

    def test(self):
        """Comprobar la clave con una petición mínima. Devuelve el modelo."""
        body = {
            "contents": [{"role": "user", "parts": [{"text": "Responde: ok"}]}],
            "generationConfig": {"maxOutputTokens": 20},
        }
        self._generate(body)
        return self.model

    # ------------------------------------------------------------------

    def _generate(self, body):
        try:
            return self._request(f"models/{self.model}:generateContent", body)
        except ClipJudgeError as error:
            if getattr(error, "status", None) not in RETRY_OTHER_MODEL:
                raise
            first_error = error

        # Modelo saturado, sin cuota o retirado: probar otros "flash".
        tried = {self.model}
        for model in [*FALLBACK_MODELS, *self._find_flash_models()]:
            if model in tried:
                continue
            tried.add(model)
            try:
                response = self._request(
                    f"models/{model}:generateContent", body, retries=0
                )
            except ClipJudgeError as error:
                if getattr(error, "status", None) in RETRY_OTHER_MODEL:
                    continue
                raise
            log.warning(
                "Modelo %s no disponible (%s), uso %s",
                self.model, first_error, model,
            )
            self.model = model
            return response

        raise first_error

    def _find_flash_models(self):
        try:
            data = self._request("models?pageSize=200", None, retries=0)
        except ClipJudgeError:
            return []
        names = [
            model["name"].split("/", 1)[-1]
            for model in data.get("models", [])
            if "generateContent" in model.get("supportedGenerationMethods", [])
        ]
        flash = [
            name for name in names
            if "flash" in name
            and "image" not in name and "tts" not in name
            and "live" not in name and "audio" not in name
        ]
        # Primero los estables y los "flash" completos; los más nuevos antes.
        return sorted(
            flash,
            key=lambda name: (
                "preview" in name or "exp" in name,
                "lite" in name,
                [-ord(ch) for ch in name],
            ),
        )

    def _request(self, path, body, retries=None):
        url = f"{API_ROOT}/{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        last_error = None
        retries = self.retries if retries is None else retries

        for attempt in range(retries + 1):
            request = urllib.request.Request(
                url,
                data=data,
                method="POST" if data is not None else "GET",
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self.api_key,
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = _error_message(error)
                last_error = ClipJudgeError(_friendly(error.code, detail))
                last_error.status = error.code
                # Límite de la capa gratuita o servidor ocupado: esperar.
                if error.code in (429, 500, 503) and attempt < retries:
                    time.sleep(min(60, 10 * (attempt + 1)))
                    continue
                raise last_error from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = ClipJudgeError(f"Sin conexión con Gemini: {error}")
                if attempt < retries:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise last_error from error

        raise last_error or ClipJudgeError("Error desconocido con Gemini.")

    @staticmethod
    def _response_text(response):
        try:
            parts = response["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            reason = (response.get("promptFeedback") or {}).get("blockReason")
            raise ClipJudgeError(
                f"Gemini no devolvió respuesta{f' ({reason})' if reason else ''}."
            )
        return "".join(part.get("text", "") for part in parts if not part.get("thought"))


def _error_message(error):
    try:
        payload = json.loads(error.read().decode("utf-8"))
        return payload.get("error", {}).get("message", "")
    except Exception:
        return ""


def _friendly(code, detail):
    if code in (400, 403) and "API key" in detail:
        return "La clave de Gemini no es válida."
    if code == 429:
        return "Límite gratuito de Gemini alcanzado; se reintentará más tarde."
    if code in (500, 503):
        return "Gemini está saturado ahora mismo; se reintentará con otro modelo."
    if code == 404:
        return f"Modelo de Gemini no encontrado. {detail}".strip()
    return f"Error de Gemini ({code}): {detail[:200]}"
