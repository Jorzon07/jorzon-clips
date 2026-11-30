"""Vídeo largo para YouTube a partir de un directo completo.

Python puro, sin Qt ni FFmpeg:

1. Los tramos que eligió Gemini (sections) se limpian de tiempos muertos
   (silencios largos) y quedan como trozos (pieces) del directo.
2. Los trozos se colocan uno detrás de otro: de ahí salen los capítulos
   y los tiempos de los subtítulos dentro del vídeo final.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Piece:
    """Un trozo del directo que entra en el vídeo."""
    start: float
    end: float
    chapter: str = ""

    @property
    def duration(self):
        return self.end - self.start


def _clock(seconds):
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def pad_sections(sections, duration, before=0.3, after=0.6):
    """Un poco de margen para no comerse la primera o la última sílaba."""
    padded = []
    for section in sections:
        start = max(0.0, float(section["start"]) - before)
        end = min(float(duration), float(section["end"]) + after)
        if padded and start < padded[-1]["end"]:
            start = padded[-1]["end"]
        if end - start > 0.5:
            padded.append({**section, "start": start, "end": end})
    return padded


def remove_dead_time(sections, silences, keep=0.4, min_piece=1.5):
    """Quitar de cada tramo los silencios largos.

    silences: [(inicio, fin)] en segundos del directo (silencedetect).
    De cada silencio se dejan `keep` segundos a cada lado para que el
    corte no sea brusco. Los trozos de menos de min_piece se descartan.
    """
    silences = sorted((float(a), float(b)) for a, b in silences if b > a)
    pieces = []

    for section in sections:
        chapter = section.get("chapter", "")
        cursor = float(section["start"])
        end = float(section["end"])
        parts = []

        for silence_start, silence_end in silences:
            cut_start = silence_start + keep
            cut_end = silence_end - keep
            if cut_end - cut_start <= 0:
                continue
            if cut_end <= cursor or cut_start >= end:
                continue
            if cut_start > cursor:
                parts.append((cursor, cut_start))
            cursor = max(cursor, cut_end)

        if end > cursor:
            parts.append((cursor, end))

        first = True
        for part_start, part_end in parts:
            if part_end - part_start < min_piece:
                continue
            pieces.append(Piece(
                round(part_start, 3), round(part_end, 3),
                chapter if first else "",
            ))
            first = False

    return pieces


def merge_close(pieces, gap=0.6):
    """Unir trozos casi seguidos: un corte de medio segundo solo molesta."""
    merged = []
    for piece in pieces:
        if merged and 0 <= piece.start - merged[-1].end <= gap:
            last = merged[-1]
            merged[-1] = Piece(last.start, piece.end, last.chapter or piece.chapter)
            continue
        merged.append(piece)
    return merged


def limit_sections(sections, max_seconds):
    """Quitar los tramos con menos nota hasta que quepan en max_seconds.

    Por si Gemini se pasa de la duración máxima. Mantiene el orden
    cronológico; si se quita un tramo con capítulo, el capítulo pasa al
    siguiente tramo que quede (si no tenía uno propio)."""
    kept = list(sections)
    total = sum(s["end"] - s["start"] for s in kept)
    while kept and total > max_seconds:
        worst = min(kept, key=lambda s: (s.get("score", 0), -(s["end"] - s["start"])))
        index = kept.index(worst)
        kept.pop(index)
        total -= worst["end"] - worst["start"]
        if worst.get("chapter") and index < len(kept) and not kept[index].get("chapter"):
            kept[index] = {**kept[index], "chapter": worst["chapter"]}
    return kept


def plan_pieces(sections, silences, duration):
    """De los tramos de Gemini a los trozos que se renderizan."""
    padded = pad_sections(sections, duration)
    return merge_close(remove_dead_time(padded, silences))


def total_duration(pieces):
    return sum(piece.duration for piece in pieces)


def output_offsets(pieces, offset=0.0):
    """Segundo del vídeo final en el que empieza cada trozo."""
    offsets = []
    position = float(offset)
    for piece in pieces:
        offsets.append(position)
        position += piece.duration
    return offsets


def chapters(pieces, intro=0.0, min_gap=10.0, intro_title="Intro"):
    """Capítulos de YouTube: [(segundo, título)].

    YouTube solo los muestra si el primero está en 0:00, hay al menos
    tres y cada uno dura 10 s o más. Si no se cumplen, devuelve [].
    """
    result = []
    if intro > 0:
        result.append((0.0, intro_title))

    for piece, start in zip(pieces, output_offsets(pieces, intro)):
        if not piece.chapter:
            continue
        if not result:
            start = 0.0
        if result and start - result[-1][0] < min_gap:
            # El capítulo anterior quedaría demasiado corto: este ocupa
            # su lugar (p. ej. una intro de 3 s pasa a ser el primer
            # capítulo del directo).
            result[-1] = (result[-1][0], piece.chapter)
            continue
        result.append((start, piece.chapter))

    if result and result[0][0] != 0.0:
        result[0] = (0.0, result[0][1])
    return result if len(result) >= 3 else []


def chapters_text(items):
    return "\n".join(f"{_clock(start)} {title}" for start, title in items)


def remap_words(transcript, pieces):
    """Palabras de la transcripción con los tiempos del vídeo montado
    (sin intro). Solo las que caen dentro de algún trozo."""
    words = [
        word
        for segment in transcript.get("segments", [])
        for word in segment.get("words", [])
    ]
    words.sort(key=lambda w: w["start"])

    result = []
    for piece, offset in zip(pieces, output_offsets(pieces)):
        for word in words:
            if word["start"] < piece.start or word["start"] >= piece.end:
                continue
            start = word["start"] - piece.start + offset
            end = min(word["end"], piece.end) - piece.start + offset
            result.append({
                "word": word["word"],
                "start": round(start, 3),
                "end": round(max(end, start + 0.05), 3),
            })
    return result


def batches(pieces, size=12):
    """Agrupar los trozos para renderizarlos por partes."""
    return [pieces[i:i + size] for i in range(0, len(pieces), size)]


def youtube_description(description, chapter_items, tags=(), credits=""):
    """Texto listo para pegar en la descripción de YouTube."""
    parts = [description.strip()] if description and description.strip() else []
    if chapter_items:
        parts.append(chapters_text(chapter_items))
    if credits:
        parts.append(credits.strip())
    hashtags = " ".join(
        "#" + tag.replace(" ", "") for tag in list(tags)[:3] if tag
    )
    if hashtags:
        parts.append(hashtags)
    return "\n\n".join(parts)
