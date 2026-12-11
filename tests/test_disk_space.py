"""Comprobación del espacio en disco antes de crear vídeos."""

from collections import namedtuple

import pytest

from src.infrastructure.media import disk_space
from src.infrastructure.media.disk_space import (
    GB,
    NotEnoughSpaceError,
    check_space_for_render,
    ensure_free_space,
    estimate_bytes,
)

Usage = namedtuple("Usage", "total used free")


def _free(monkeypatch, free):
    monkeypatch.setattr(
        disk_space.shutil, "disk_usage", lambda path: Usage(0, 0, free)
    )


def test_estima_con_el_bitrate_de_la_grabacion(tmp_path):
    source = tmp_path / "directo.mkv"
    source.write_bytes(b"x" * 1000)          # 1000 bytes en 100 s
    assert estimate_bytes(source, 100, 50) == 500
    assert estimate_bytes(source, 100, 50, copies=2) == 1000
    # Sin duración o sin archivo no se puede estimar.
    assert estimate_bytes(source, None, 50) == 0
    assert estimate_bytes(tmp_path / "no.mkv", 100, 50) == 0


def test_hay_sitio(tmp_path, monkeypatch):
    _free(monkeypatch, 10 * GB)
    ensure_free_space(tmp_path, 5 * GB)


def test_no_hay_sitio_explica_cuanto_falta(tmp_path, monkeypatch):
    _free(monkeypatch, 3 * GB)
    with pytest.raises(NotEnoughSpaceError) as error:
        ensure_free_space(tmp_path / "carpeta" / "nueva", 2 * GB)
    assert "3.0 GB" in str(error.value)
    assert "4.0 GB" in str(error.value)   # 2 GB + 2 GB de margen


def test_si_no_se_puede_consultar_no_bloquea(tmp_path, monkeypatch):
    def broken(path):
        raise OSError("sin permiso")
    monkeypatch.setattr(disk_space.shutil, "disk_usage", broken)
    ensure_free_space(tmp_path, 100 * GB)


def test_render_descuenta_lo_ya_hecho(tmp_path, monkeypatch):
    source = tmp_path / "directo.mkv"
    source.write_bytes(b"x")
    monkeypatch.setattr(disk_space, "estimate_bytes", lambda *a, **k: 3 * GB)
    _free(monkeypatch, 7 * GB)
    output = tmp_path / "out" / "video.mp4"
    # Partes + vídeo unido: 6 GB + 2 GB de margen > 7 GB.
    with pytest.raises(NotEnoughSpaceError):
        check_space_for_render(source, 1, 1, tmp_path, output)
    # Con 2 GB de partes hechas antes de pausar, sí cabe.
    check_space_for_render(source, 1, 1, tmp_path, output, done_bytes=2 * GB)


def test_render_del_long_video_falla_antes_de_codificar(tmp_path, monkeypatch):
    from src.domain.services.long_video import Piece
    from src.infrastructure.media import long_video_renderer as lvr

    source = tmp_path / "directo.mkv"
    source.write_bytes(b"x" * 1000)
    monkeypatch.setattr(lvr, "probe_fps", lambda p: 30)
    monkeypatch.setattr(lvr, "probe_has_audio", lambda p: True)
    monkeypatch.setattr(lvr, "probe_duration", lambda p: 10)
    _free(monkeypatch, 1 * GB)
    ran = []
    renderer = lvr.LongVideoRenderer(use_gpu=False)
    monkeypatch.setattr(renderer, "_run", lambda *a, **k: ran.append(a))
    with pytest.raises(NotEnoughSpaceError):
        renderer.render(source, [Piece(0, 5)], tmp_path / "yt.mp4")
    assert not ran
