"""Estado guardado de los trabajos largos para poder continuarlos.

Si pausas un análisis o un vídeo de YouTube (o cierras la app a
mitad), lo ya hecho se guarda aquí: la respuesta de Gemini, el plan de
montaje y las partes del vídeo ya codificadas. Al continuar se sigue
desde ese punto en lugar de empezar de cero.

Cada trabajo tiene su carpeta en data/cache/jobs/<tipo>/<clave>/, donde
la clave sale de la ruta de la grabación.
"""

import hashlib
import json
import shutil
from pathlib import Path

from src.infrastructure.app_logging import get_logger
from src.infrastructure.paths import DATA_DIR


log = get_logger("jobs")

JOBS_DIR = DATA_DIR / "cache" / "jobs"


def _key(media_path):
    text = str(Path(media_path).resolve())
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]


def job_dir(kind, media_path, create=True):
    folder = JOBS_DIR / kind / _key(media_path)
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_state(kind, media_path):
    """El estado guardado ({} si no hay)."""
    path = job_dir(kind, media_path, create=False) / "state.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(kind, media_path, state):
    try:
        path = job_dir(kind, media_path) / "state.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    except OSError as error:
        log.warning("No se pudo guardar el avance de %s: %s", media_path, error)


def update_state(kind, media_path, **values):
    state = load_state(kind, media_path)
    state.update(values)
    save_state(kind, media_path, state)
    return state


def clear_job(kind, media_path):
    """Borrar el avance guardado (al terminar o al empezar de nuevo)."""
    shutil.rmtree(job_dir(kind, media_path, create=False), ignore_errors=True)
