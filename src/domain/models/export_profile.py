
from dataclasses import dataclass
from typing import Literal

ExportMode = Literal[
    "horizontal", "vertical_crop", "vertical_blur", "vertical_camera"
]


@dataclass(frozen=True)
class ExportProfile:
    name: str
    mode: ExportMode
    width: int
    height: int


EXPORT_PROFILES = {
    "horizontal": ExportProfile(
        name="Horizontal 16:9",
        mode="horizontal",
        width=1920,
        height=1080
    ),
    "vertical_crop": ExportProfile(
        name="Vertical 9:16 - Recorte",
        mode="vertical_crop",
        width=1080,
        height=1920
    ),
    "vertical_camera": ExportProfile(
        name="Vertical 9:16 - Cámara arriba",
        mode="vertical_camera",
        width=1080,
        height=1920
    ),
    "vertical_blur": ExportProfile(
        name="Vertical 9:16 - Fondo desenfocado",
        mode="vertical_blur",
        width=1080,
        height=1920
    )
}
