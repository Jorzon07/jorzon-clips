"""Qué fotogramas mirar para la miniatura y cómo partir su texto.

Python puro, sin OpenCV ni Pillow.
"""


def reaction_times(transcript, sections, min_score=30, limit=12):
    """Instantes justo después de una reacción («¡no puede ser!», risas,
    exclamaciones) dentro de los tramos: ahí la cara suele decir más."""
    from src.domain.services.clip_scoring import text_score

    found = []
    for segment in transcript.get("segments", []) if transcript else []:
        inside = any(
            s["start"] <= segment["start"] < s["end"] for s in sections
        )
        if not inside:
            continue
        score, _ = text_score(segment.get("text", ""))
        if score >= min_score:
            moment = max(segment["start"], segment["end"] - 0.3)
            found.append((score, round(moment, 2)))
    found.sort(reverse=True)
    return [moment for _, moment in found[:limit]]


def candidate_times(sections, per_section=6, max_sections=4, margin=1.0):
    """Instantes del directo donde buscar el fotograma de la miniatura.

    Se miran los tramos con más nota (los mejores momentos), repartiendo
    per_section instantes dentro de cada uno, sin pegarse a los bordes.
    """
    best = sorted(sections, key=lambda s: s.get("score", 0), reverse=True)
    times = []
    for section in best[:max_sections]:
        start = float(section["start"]) + margin
        end = float(section["end"]) - margin
        if end <= start:
            times.append(round((float(section["start"]) + float(section["end"])) / 2, 2))
            continue
        step = (end - start) / per_section
        times += [round(start + step * (i + 0.5), 2) for i in range(per_section)]
    return times


def pick_distinct(scored, count=3, min_gap=20.0):
    """Los `count` mejores (tiempo, nota) separados al menos min_gap s,
    para que las propuestas no sean casi el mismo fotograma."""
    chosen = []
    for time, score in sorted(scored, key=lambda item: item[1], reverse=True):
        if all(abs(time - other) >= min_gap for other, _ in chosen):
            chosen.append((time, score))
        if len(chosen) == count:
            break
    # Si no hay bastantes momentos separados, completar con los mejores.
    if len(chosen) < count:
        for item in sorted(scored, key=lambda item: item[1], reverse=True):
            if item not in chosen:
                chosen.append(item)
            if len(chosen) == count:
                break
    return chosen


def split_text(text, lines=2):
    """Partir el texto de la miniatura en `lines` líneas lo más parecidas
    posible (la más larga, lo más corta posible)."""
    words = " ".join(str(text or "").split()).upper().split(" ")
    words = [word for word in words if word]
    if not words:
        return []
    lines = max(1, min(lines, len(words)))

    def splits(items, parts):
        if parts == 1:
            yield [" ".join(items)]
            return
        for cut in range(1, len(items) - parts + 2):
            for rest in splits(items[cut:], parts - 1):
                yield [" ".join(items[:cut])] + rest

    return min(splits(words, lines), key=lambda option: max(map(len, option)))


def background_box(frame_w, frame_h, camera, ratio=16 / 9, min_share=0.35):
    """Recorte 16:9 del fotograma que no toca la cámara, o None.

    camera: (x1, y1, x2, y2) en píxeles. Así la cámara pequeña del
    directo no sale dos veces en la miniatura. Si el mejor recorte es
    demasiado pequeño (cámara en el centro), devuelve None.
    """
    x1, y1, x2, y2 = camera
    strips = [
        (0, 0, x1, frame_h),            # a la izquierda de la cámara
        (x2, 0, frame_w, frame_h),      # a la derecha
        (0, 0, frame_w, y1),            # encima
        (0, y2, frame_w, frame_h),      # debajo
    ]
    best = None
    for left, top, right, bottom in strips:
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            continue
        box_w = min(width, height * ratio)
        box_h = box_w / ratio
        bx = left + (width - box_w) / 2
        by = top + (height - box_h) / 2
        box = (int(bx), int(by), int(bx + box_w), int(by + box_h))
        area = box_w * box_h
        if best is None or area > best[0]:
            best = (area, box)
    if best is None or best[0] < min_share * frame_w * frame_h:
        return None
    return best[1]
