from src.domain.services.subtitles import build_ass, word_chunks
from src.domain.services.vertical_layout import (
    OUT_H, OUT_W, format_rect, parse_rect, stacked_layout,
)
from src.infrastructure.obs.obs_gateway import ObsGateway


def test_layout_suma_1920_y_dimensiones_pares():
    layout = stacked_layout(1920, 1080, (0.02, 0.05, 0.25, 0.3))
    assert layout.camera_h + layout.game_h == OUT_H
    for crop in (layout.camera, layout.game):
        assert crop.w % 2 == 0 and crop.h % 2 == 0 and crop.x % 2 == 0 and crop.y % 2 == 0
        assert crop.x + crop.w <= 1920 and crop.y + crop.h <= 1080
    # El recorte de la cámara tiene la proporción de su franja.
    assert abs(layout.camera.w / layout.camera.h - OUT_W / layout.camera_h) < 0.02


def test_camara_en_la_esquina_inferior_derecha():
    layout = stacked_layout(1920, 1080, (0.75, 0.70, 0.25, 0.30))
    assert layout.camera.x + layout.camera.w <= 1920
    assert layout.camera.y + layout.camera.h <= 1080


def test_parse_rect():
    assert parse_rect("0.1,0.2,0.3,0.4") == (0.1, 0.2, 0.3, 0.4)
    assert parse_rect("") is None
    assert parse_rect("0.9,0,0.5,0.5") is None
    assert parse_rect(format_rect((0.1, 0.2, 0.3, 0.4))) == (0.1, 0.2, 0.3, 0.4)


def test_frases_cortas_y_relativas_al_clip():
    words = [
        {"word": w, "start": 10 + i * 0.3, "end": 10 + i * 0.3 + 0.25}
        for i, w in enumerate("no puede ser que locura total amigo".split())
    ]
    chunks = word_chunks(words, start=9.0, end=20.0)
    assert chunks[0][0] == 1.0
    assert all(len(text.split()) <= 3 for _, _, text in chunks)
    assert all(end > start for start, end, _ in chunks)


def test_ass_escapa_llaves_y_usa_mayusculas():
    ass = build_ass([(0.0, 1.0, "hola {mundo}")], center_y=700)
    assert "HOLA (MUNDO)" in ass
    assert "\\pos(540,700)" in ass


def test_rectangulo_de_obs_con_alineacion_y_escena_anidada():
    gateway = ObsGateway("localhost", 4455, "")
    # Alineación centro (0): la posición es el centro de la fuente.
    rect = gateway._item_rect({
        "positionX": 300, "positionY": 200, "width": 400, "height": 200,
        "alignment": 0, "boundsType": "OBS_BOUNDS_NONE",
    })
    assert rect == (100, 100, 400, 200)
    # Una escena anidada escalada a la mitad y desplazada.
    mapped = gateway._map_child((100, 100, 400, 200), {
        "positionX": 960, "positionY": 0, "scaleX": 0.5, "scaleY": 0.5,
        "width": 960, "height": 540, "alignment": 5,
        "boundsType": "OBS_BOUNDS_NONE",
    })
    assert mapped == (1010, 50, 200, 100)


# --- Subtítulos editables y karaoke -------------------------------------

from src.domain.services.subtitles import (  # noqa: E402
    build_ass as _build_ass,
    phrase_chunks,
    relative_chunks,
    retime_chunk,
)

WORDS = [
    {"word": " no", "start": 10.0, "end": 10.3},
    {"word": " puede", "start": 10.3, "end": 10.7},
    {"word": " ser", "start": 10.7, "end": 11.0},
    {"word": " la", "start": 12.5, "end": 12.7},
    {"word": " lava", "start": 12.7, "end": 13.2},
]


def test_frases_con_tiempos_del_archivo():
    chunks = phrase_chunks(WORDS, 9.0, 20.0)
    assert [c["text"] for c in chunks] == ["no puede ser", "la lava"]
    assert chunks[0]["start"] == 10.0
    assert [w["text"] for w in chunks[1]["words"]] == ["la", "lava"]


def test_corregir_frase_conserva_tiempos():
    chunk = phrase_chunks(WORDS, 9.0, 20.0)[0]
    same = retime_chunk(chunk, "no puede ver")
    assert [w["start"] for w in same["words"]] == [w["start"] for w in chunk["words"]]
    assert same["words"][2]["text"] == "ver"

    longer = retime_chunk(chunk, "qué no puede ser")
    assert len(longer["words"]) == 4
    assert longer["words"][0]["start"] == chunk["start"]
    assert longer["words"][-1]["end"] == chunk["end"]

    assert retime_chunk(chunk, "   ") is None


def test_tiempos_relativos_al_short():
    chunks = relative_chunks(phrase_chunks(WORDS, 9.0, 20.0), 12.0, 20.0)
    assert len(chunks) == 1
    assert chunks[0]["start"] == 0.5
    assert chunks[0]["words"][0]["start"] == 0.5


def test_karaoke_resalta_cada_palabra():
    chunks = relative_chunks(phrase_chunks(WORDS, 9.0, 20.0), 9.0, 20.0)
    ass = _build_ass(chunks, 960, karaoke=True)
    events = [line for line in ass.splitlines() if line.startswith("Dialogue")]
    assert len(events) == 5
    assert "\\c&H00E5FF&" in events[1] and "PUEDE" in events[1]
    # Sin karaoke, una línea por frase.
    plain = _build_ass(chunks, 960, karaoke=False)
    assert sum(line.startswith("Dialogue") for line in plain.splitlines()) == 2


def test_webcam_en_espejo_no_se_desplaza():
    # Volteo horizontal en OBS: escala negativa y la posición queda en
    # el borde derecho (caso real: la cámara salía corrida a la derecha).
    rect = ObsGateway._item_rect({
        "positionX": 404.0, "positionY": 25.0, "alignment": 5,
        "scaleX": -0.2, "scaleY": 0.2, "width": -380.0, "height": 214.0,
        "boundsType": "OBS_BOUNDS_NONE",
    })
    assert rect == (24.0, 25.0, 380.0, 214.0)
