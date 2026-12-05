"""Constantes compartidas por la ventana principal."""

from src.infrastructure.paths import DATA_DIR

APP_NAME = "Jorzon Clips"

SHORTS_DIR = DATA_DIR / "clips" / "shorts"
VOD_CLIPS_DIR = DATA_DIR / "clips" / "directo"
YOUTUBE_DIR = DATA_DIR / "clips" / "youtube"

# Índices de las páginas del menú lateral.
PAGE_HOME, PAGE_RECORDINGS, PAGE_CLIPS, PAGE_EDITOR, PAGE_SETTINGS, PAGE_AUTO = range(6)
