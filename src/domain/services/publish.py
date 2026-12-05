"""Texto y nombre de archivo para publicar un Short."""

import json
import re
import unicodedata

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(title, limit=70):
    """Un título válido como nombre de archivo en Windows."""
    text = unicodedata.normalize("NFC", title or "").strip()
    text = _INVALID.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:limit].rstrip(" .")


def publish_text(title, description, hashtags):
    """Texto listo para pegar en TikTok / Shorts / Reels."""
    if isinstance(hashtags, str):
        hashtags = hashtags.split()
    parts = [p for p in (title, description, " ".join(hashtags or [])) if p]
    return "\n\n".join(parts)


def music_ideas(clip):
    """Ideas de música guardadas en un AutoClip (lista, quizá vacía)."""
    try:
        ideas = json.loads(clip.music_json) if clip.music_json else []
    except ValueError:
        return []
    return ideas if isinstance(ideas, list) else []


def music_text(ideas):
    """Ideas de música para TikTok en texto, o "" si no hay."""
    lines = []
    for number, idea in enumerate(ideas or [], 1):
        style = (idea.get("style") or "").strip()
        search = (idea.get("search") or "").strip()
        line = f"{number}. {style}" if style else f"{number}."
        if search:
            line += f" (busca: {search})"
        lines.append(line)
    return "Música para TikTok:\n" + "\n".join(lines) if lines else ""
