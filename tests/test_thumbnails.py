from PIL import Image

from src.domain.services.thumbnail_plan import (
    background_box,
    candidate_times,
    pick_distinct,
    reaction_times,
    split_text,
)


def test_split_text_balances_lines():
    assert split_text("no puede ser", 1) == ["NO PUEDE SER"]
    assert split_text("no puede ser", 2) == ["NO PUEDE", "SER"]
    assert split_text("no puede ser", 3) == ["NO", "PUEDE", "SER"]
    assert split_text("casi me muero en la cueva", 2) == [
        "CASI ME MUERO", "EN LA CUEVA"
    ]
    assert split_text("", 2) == []
    assert split_text("solo", 3) == ["SOLO"]


def test_candidate_times_use_best_sections():
    sections = [
        {"start": 0, "end": 100, "score": 50},
        {"start": 200, "end": 260, "score": 90},
    ]
    times = candidate_times(sections, per_section=3, max_sections=1)
    assert len(times) == 3 and all(201 <= t <= 259 for t in times)


def test_reaction_times_inside_sections():
    transcript = {"segments": [
        {"start": 10, "end": 12, "text": "¡No puede ser!"},
        {"start": 50, "end": 52, "text": "bueno vamos a ver"},
        {"start": 500, "end": 502, "text": "¡¡JAJAJA no!!"},
    ]}
    sections = [{"start": 0, "end": 100}]
    assert reaction_times(transcript, sections) == [11.7]
    assert reaction_times(None, sections) == []


def test_pick_distinct_spreads_choices():
    scored = [(10, 0.9), (12, 0.95), (50, 0.5), (90, 0.7), (95, 0.8)]
    assert [t for t, _ in pick_distinct(scored, 3, min_gap=20)] == [12, 95, 50]
    assert len(pick_distinct([(1, 0.1), (2, 0.2)], 3)) == 2


def test_background_box_avoids_camera():
    # Cámara arriba a la derecha: el fondo sale de la parte izquierda.
    box = background_box(1920, 1080, (1324, 20, 1900, 340))
    x1, y1, x2, y2 = box
    assert x2 <= 1324 and (x2 - x1) / (y2 - y1) > 1.7
    # Cámara en el centro y enorme: no hay recorte bueno.
    assert background_box(1920, 1080, (300, 200, 1600, 900)) is None


def test_compose_thumbnail(tmp_path):
    from src.infrastructure.media.thumbnail_maker import compose_thumbnail

    frame = tmp_path / "fondo.png"
    Image.new("RGB", (1920, 1080), (40, 160, 90)).save(frame)
    rect = (0.69, 0.02, 0.3, 0.3)
    for style in range(3):
        output = compose_thumbnail(
            frame, "no puede ser", tmp_path / f"m{style}.jpg",
            camera_rect=rect, style=style,
        )
        image = Image.open(output)
        assert image.size == (1280, 720)
    assert (tmp_path / "m0.jpg").stat().st_size < 2_000_000
