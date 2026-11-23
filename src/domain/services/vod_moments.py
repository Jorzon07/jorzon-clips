"""Utilidades para convertir momentos de un directo completo en clips.

Python puro, sin Qt ni FFmpeg.
"""

from datetime import datetime, timezone


def cut_window(start, end, duration, pad_before=3.0, pad_after=2.0):
    """Tramo a recortar del directo: el momento con un poco de margen."""
    cut_start = max(0.0, float(start) - pad_before)
    cut_end = min(float(duration), float(end) + pad_after)
    return cut_start, cut_end


def sub_transcript(transcript, start, end):
    """La parte de la transcripción entre start y end, con los tiempos
    contados desde start (como si el fragmento fuera su propio vídeo)."""
    segments = []
    for segment in transcript.get("segments", []):
        if segment["end"] <= start or segment["start"] >= end:
            continue
        words = [
            {
                "word": word["word"],
                "start": round(max(0.0, word["start"] - start), 3),
                "end": round(min(end, word["end"]) - start, 3),
            }
            for word in segment.get("words", [])
            if start <= word["start"] < end
        ]
        if not words and segment.get("words"):
            continue
        segments.append({
            "start": round(max(0.0, segment["start"] - start), 3),
            "end": round(min(end, segment["end"]) - start, 3),
            "text": " ".join(w["word"] for w in words) if words else segment["text"],
            "words": words,
        })
    return {"language": transcript.get("language"), "segments": segments}


def _utc_epoch(sqlite_timestamp):
    """'YYYY-MM-DD HH:MM:SS' en UTC (CURRENT_TIMESTAMP de SQLite)."""
    try:
        moment = datetime.strptime(sqlite_timestamp, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None
    return moment.replace(tzinfo=timezone.utc).timestamp()


def live_clip_offsets(clips, durations, started_at, recording_duration):
    """Segundos del directo donde ya se guardaron clips en vivo.

    clips: clips automáticos (con created_at, trigger_end, recording_path).
    durations: {ruta del replay: duración}. El replay se guarda unos
    segundos después del momento, que queda en trigger_end dentro de él.
    """
    if not started_at:
        return []
    offsets = []
    for clip in clips:
        saved = _utc_epoch(clip.created_at)
        length = durations.get(clip.recording_path)
        if saved is None or not length:
            continue
        offset = saved - started_at - (length - clip.trigger_end)
        if 0 <= offset <= recording_duration:
            offsets.append(round(offset, 1))
    return sorted(offsets)
