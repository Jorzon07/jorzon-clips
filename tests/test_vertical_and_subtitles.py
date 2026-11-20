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
