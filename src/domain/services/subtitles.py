
"""Subtítulos ASS al estilo Shorts/TikTok a partir de Whisper.

Frases cortas (2-3 palabras), letra grande, blanca con borde negro y
en mayúsculas, sincronizadas con las marcas de tiempo de cada palabra.
"""

FONT_NAME = "Arial Black"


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


def word_chunks(words, start, end, max_words=3, max_chars=18, max_gap=0.6):
    """Agrupar las palabras dentro de [start, end] en frases cortas.

    Devuelve [(inicio, fin, texto)] con tiempos relativos al clip.
    """
    selected = [
        word for word in words
        if word["end"] > start and word["start"] < end and _clean(word["word"])
    ]

    chunks = []
    current = []

    def flush():
        if current:
            chunks.append((
                max(0.0, current[0]["start"] - start),
                min(end, current[-1]["end"]) - start,
                " ".join(_clean(word["word"]) for word in current),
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
    for index, (chunk_start, chunk_end, text) in enumerate(chunks):
        if index + 1 < len(chunks):
            next_start = chunks[index + 1][0]
            if next_start - chunk_end < 0.4:
                chunk_end = next_start
        chunk_end = max(chunk_end, chunk_start + 0.35)
        result.append((round(chunk_start, 2), round(chunk_end, 2), text))

    return result


def build_ass(chunks, center_y, width=1080, height=1920, uppercase=True):
    """Crear el archivo ASS con las frases centradas en center_y."""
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
        f"Style: Short,{FONT_NAME},84,&H00FFFFFF,&H00FFFFFF,&H00000000,"
        "&H80000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )

    lines = []
    for start, end, text in chunks:
        text = _clean(text)
        if uppercase:
            text = text.upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Short,,0,0,0,,"
            f"{{\\an5\\pos({width // 2},{int(center_y)})"
            f"\\fad(60,0)}}{text}"
        )

    return header + "\n".join(lines) + "\n"
