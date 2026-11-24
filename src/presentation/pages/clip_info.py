"""Qué se muestra en la tarjeta de cada clip automático."""

from datetime import datetime, timezone
from pathlib import Path

from src.domain.models.auto_clip import (
    STATUS_ANALYZING,
    STATUS_DISCARDED,
    STATUS_ERROR,
    STATUS_KEPT,
    STATUS_PENDING,
)
from src.presentation.window.style import PALETTE


def has_short(clip):
    return bool(clip.short_path) and Path(clip.short_path).is_file()


def needs_review(clip):
    """Bueno para la IA y todavía sin tu 👍."""
    return clip.status == STATUS_KEPT and clip.feedback != "bueno"


def _duration(clip):
    if clip.suggested_start is not None and clip.suggested_end is not None:
        seconds = max(0, clip.suggested_end - clip.suggested_start)
    else:
        seconds = max(0, (clip.trigger_end or 0) - (clip.trigger_start or 0))
    minutes, seconds = divmod(int(round(seconds)), 60)
    return f"{minutes}:{seconds:02}"


def _ago(created_at):
    if not created_at:
        return ""
    try:
        moment = datetime.fromisoformat(str(created_at).replace("Z", ""))
    except ValueError:
        return ""
    # SQLite guarda CURRENT_TIMESTAMP en UTC.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    minutes = int((now - moment).total_seconds() // 60)
    if minutes < 1:
        return "ahora"
    if minutes < 60:
        return f"hace {minutes} min"
    hours = minutes // 60
    if hours < 24:
        return f"hace {hours} h"
    days = hours // 24
    return "ayer" if days == 1 else f"hace {days} días"


def clip_title(clip):
    return clip.title or Path(clip.recording_path).stem


def card_info(clip, thumbnails, delete_mode=False, with_actions=True):
    parts = [_duration(clip), _ago(clip.created_at)]
    if has_short(clip):
        parts.insert(0, "Short listo")
    info = {
        "title": clip_title(clip),
        "subtitle": " · ".join(p for p in parts if p),
        "score": clip.score,
        "badge": None,
        "overlay": "",
        "thumbnail": thumbnails.get(clip.recording_path),
        "actions": [],
    }

    if clip.status == STATUS_PENDING:
        info["badge"] = ("EN COLA", PALETTE["yellow"], "#3A2F00")
        info["overlay"] = "Esperando a Whisper…"
    elif clip.status == STATUS_ANALYZING:
        info["badge"] = ("ANALIZANDO", PALETTE["yellow"], "#3A2F00")
        info["overlay"] = "Whisper transcribiendo…"
    elif clip.status == STATUS_ERROR:
        info["badge"] = ("ERROR", PALETTE["red"], "white")
    elif clip.status == STATUS_DISCARDED:
        info["badge"] = ("DESCARTADO", "#3B3355", PALETTE["muted"])
    elif needs_review(clip):
        info["badge"] = ("NUEVO", PALETTE["pink"], "white")
    else:
        info["badge"] = ("♥ TE GUSTA", PALETTE["green"], "#0B2A1C")

    if with_actions and clip.status not in (STATUS_PENDING, STATUS_ANALYZING):
        if clip.status in (STATUS_DISCARDED, STATUS_ERROR):
            info["actions"] = [("restore", "↺ Recuperar", False),
                               ("edit", "✂", False)]
        else:
            info["actions"] = [
                ("discard", "🗑" if delete_mode else "✕", False),
                ("edit", "✂", False),
            ]
            if needs_review(clip):
                info["actions"].append(("like", "♥", True))
            elif has_short(clip):
                info["actions"].append(("short", "▶", True))
    return info
