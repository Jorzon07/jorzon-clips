"""Dónde guarda la app sus datos.

Por defecto, en la carpeta data/ del proyecto. Las pruebas de interfaz
ponen JORZON_CLIPS_DATA para usar una carpeta temporal y no tocar tus
ajustes, tu base de datos ni tus clips.
"""

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("JORZON_CLIPS_DATA") or PROJECT_ROOT / "data")
