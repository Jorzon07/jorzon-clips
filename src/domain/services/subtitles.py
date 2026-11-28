
"""Subtítulos ASS al estilo Shorts/TikTok a partir de Whisper.

Frases cortas (2-3 palabras), letra grande, blanca con borde negro y
en mayúsculas, sincronizadas con las marcas de tiempo de cada palabra.
Con el modo karaoke, la palabra que se está diciendo se pinta en
amarillo y un poco más grande.

Las frases se pueden corregir a mano antes de crear el Short
(phrase_chunks → retime_chunk → relative_chunks → build_ass).
"""

FONT_NAME = "Arial Black"
# Color de la palabra activa en el modo karaoke (&HBBGGRR&: amarillo).
KARAOKE_COLOUR = "&H00E5FF&"


def _ass_time(seconds):
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int(seconds % 3600 // 60)
    secs = seconds % 60
    return f"{hours}:{minutes:02}:{secs:05.2f}"


def _clean(text):
    # Evitar que llaves o barras se interpreten como comandos ASS.
    return (
        text.replace("\\", "")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\n", " ")
        .strip()
    )


def _word_groups(words, start, end, max_words=3, max_chars=18, max_gap=0.6):
    """Agrupar las palabras dentro de [start, end] en frases cortas.

    Devuelve [(inicio, fin, [palabras])] con tiempos relativos al clip.
    """
    selected = [
        word for word in words
        if word["end"] > start and word["start"] < end and _clean(word["word"])
    ]

    groups = []
    current = []

    def flush():
        if current:
            groups.append((
                max(0.0, current[0]["start"] - start),
                min(end, current[-1]["end"]) - start,
                list(current),
            ))

    for word in selected:
        text = " ".join(_clean(w["word"]) for w in current + [word])
        too_long = len(current) >= max_words or len(text) > max_chars
        gap = current and word["start"] - current[-1]["end"] > max_gap

        if current and (too_long or gap):
            flush()
            current = []

        current.append(word)

    flush()

    # Cada frase dura hasta que empieza la siguiente (sin parpadeos),
    # con un mínimo para que se pueda leer.
    result = []
    for index, (group_start, group_end, group) in enumerate(groups):
        if index + 1 < len(groups):
            next_start = groups[index + 1][0]
            if next_start - group_end < 0.4:
                group_end = next_start
        group_end = max(group_end, group_start + 0.35)
        result.append((round(group_start, 2), round(group_end, 2), group))

    return result


def word_chunks(words, start, end, **options):
    """Frases cortas [(inicio, fin, texto)] con tiempos relativos al clip."""
    return [
        (group_start, group_end, " ".join(_clean(w["word"]) for w in group))
        for group_start, group_end, group in _word_groups(words, start, end, **options)
    ]


def phrase_chunks(words, start, end, **options):
    """Frases con tiempos absolutos (del archivo) y sus palabras.

    Devuelve [{"start", "end", "text", "words": [{"start", "end", "text"}]}].
    Es el formato que se guarda cuando corriges los subtítulos.
    """
    result = []
    for group_start, group_end, group in _word_groups(words, start, end, **options):
        chunk_start = round(group_start + start, 2)
        chunk_end = round(group_end + start, 2)
        result.append({
            "start": chunk_start,
            "end": chunk_end,
            "text": " ".join(_clean(word["word"]) for word in group),
            "words": [
                {
                    "start": round(max(word["start"], chunk_start), 2),
                    "end": round(min(word["end"], chunk_end), 2),
                    "text": _clean(word["word"]),
                }
                for word in group
            ],
        })
    return result


def retime_chunk(chunk, new_text):
    """Cambiar el texto de una frase conservando sus tiempos.

    Si tiene el mismo número de palabras, cada una mantiene su tiempo;
    si no, se reparten a partes iguales. Devuelve None si queda vacía.
    """
    tokens = _clean(new_text).split()
    if not tokens:
        return None

    words = chunk.get("words") or []
    if len(tokens) == len(words):
        new_words = [
            {**word, "text": token} for word, token in zip(words, tokens)
        ]
    else:
        step = (chunk["end"] - chunk["start"]) / len(tokens)
        new_words = [
            {
                "start": round(chunk["start"] + i * step, 2),
                "end": round(chunk["start"] + (i + 1) * step, 2),
                "text": token,
            }
            for i, token in enumerate(tokens)
        ]

    return {**chunk, "text": " ".join(tokens), "words": new_words}


def relative_chunks(chunks, start, end):
    """Pasar frases absolutas a tiempos del Short, recortadas a [start, end]."""
    result = []
    for chunk in chunks:
        if chunk["end"] <= start or chunk["start"] >= end:
            continue
        words = [
            {
                "start": max(0.0, word["start"] - start),
                "end": min(end, word["end"]) - start,
                "text": word["text"],
            }
            for word in chunk.get("words") or []
            if word["end"] > start and word["start"] < end
        ]
        result.append({
            "start": max(0.0, chunk["start"] - start),
            "end": min(end, chunk["end"]) - start,
            "text": chunk["text"],
            "words": words,
        })
    return result


def _karaoke_events(chunk, uppercase):
    """Un evento por palabra: la frase entera con la palabra activa
    resaltada. Devuelve [(inicio, fin, texto ASS)]."""
    words = chunk["words"]
    events = []
    for index, word in enumerate(words):
        event_start = chunk["start"] if index == 0 else word["start"]
        event_end = (
            words[index + 1]["start"] if index + 1 < len(words) else chunk["end"]
        )
        if event_end - event_start < 0.01:
            continue
        parts = []
        for other_index, other in enumerate(words):
            text = _clean(other["text"])
            if uppercase:
                text = text.upper()
            if other_index == index:
                text = (
                    f"{{\\c{KARAOKE_COLOUR}\\fscx112\\fscy112}}{text}{{\\r}}"
                )
            parts.append(text)
        events.append((event_start, event_end, " ".join(parts), index == 0))
    return events


def build_ass(chunks, center_y, width=1080, height=1920, uppercase=True,
              karaoke=False, font_size=84, outline=7):
    """Crear el archivo ASS con las frases centradas en center_y.

    Los valores por defecto son los de los Shorts (1080x1920); el vídeo
    horizontal de YouTube usa letra más pequeña."""
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Short,{FONT_NAME},{int(font_size)},&H00FFFFFF,&H00FFFFFF,"
        "&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{int(outline)},3,5,60,60,0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )

    position = f"\\an5\\pos({width // 2},{int(center_y)})"
    lines = []
    for chunk in chunks:
        if isinstance(chunk, dict):
            start, end, text = chunk["start"], chunk["end"], chunk["text"]
        else:
            start, end, text = chunk
            chunk = None

        if karaoke and chunk and chunk.get("words"):
            for event_start, event_end, body, first in _karaoke_events(
                chunk, uppercase
            ):
                fade = "\\fad(60,0)" if first else ""
                lines.append(
                    f"Dialogue: 0,{_ass_time(event_start)},"
                    f"{_ass_time(event_end)},Short,,0,0,0,,"
                    f"{{{position}{fade}}}{body}"
                )
            continue

        text = _clean(text)
        if uppercase:
            text = text.upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Short,,0,0,0,,"
            f"{{{position}\\fad(60,0)}}{text}"
        )

    return header + "\n".join(lines) + "\n"
