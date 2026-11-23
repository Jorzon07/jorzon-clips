"""Texto y nombre de archivo para publicar un Short."""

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
