"""Dónde guarda la app sus datos.

Por defecto, en la carpeta data/ del proyecto (o, en la app empaquetada
con PyInstaller, junto a JorzonClips.exe). JORZON_CLIPS_DATA cambia la
carpeta: las pruebas la usan para no tocar tus ajustes, tu base de datos
ni tus clips, y sirve para que el .exe use los datos de siempre.
"""

import os
import sys
from pathlib import Path


# Empaquetada: la carpeta del .exe. Si no, la raíz del proyecto.
FROZEN = getattr(sys, "frozen", False)
PROJECT_ROOT = (
    Path(sys.executable).resolve().parent
    if FROZEN
    else Path(__file__).resolve().parents[2]
)
DATA_DIR = Path(os.environ.get("JORZON_CLIPS_DATA") or PROJECT_ROOT / "data")
