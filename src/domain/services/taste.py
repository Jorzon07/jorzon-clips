"""Ejemplos de lo que le gusta (y no) al streamer, para Gemini."""


def excerpt(text, limit=220):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def format_taste(examples, max_each=6):
    """examples: dicts con liked (bool), title, text, ai_score.

    Devuelve un bloque de texto para el prompt, o "" si no hay ejemplos.
    Se usan los más recientes de cada tipo para que quepa y se vaya
    adaptando si cambian los gustos.
    """
    liked = [e for e in examples if e["liked"]][:max_each]
    disliked = [e for e in examples if not e["liked"]][:max_each]
    if not liked and not disliked:
        return ""

    lines = [
        "Gustos del streamer, aprendidos de sus decisiones (puntúa "
        "parecido a lo que le gustó y bajo lo que se parezca a lo que no):"
    ]
    for example in liked + disliked:
        verdict = "LE GUSTÓ" if example["liked"] else "NO LE GUSTÓ"
        score = example.get("ai_score")
        note = f" (la IA le había puesto {score:.0f})" if score is not None else ""
        lines.append(
            f"- {verdict}: «{example['title'] or 'sin título'}» — "
            f"\"{excerpt(example['text'])}\"{note}"
        )
    return "\n".join(lines)


def build_context(channel_context, examples):
    taste = format_taste(examples)
    parts = [channel_context.strip() or "sin información"]
    if taste:
        parts.append(taste)
    return "\n\n".join(parts)
