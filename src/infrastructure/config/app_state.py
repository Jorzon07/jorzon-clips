"""Pequeños estados de la app que deben sobrevivir a cerrarla.

Por ejemplo, si pausaste la cola de clips: al abrir la app sigue en
pausa hasta que pulses «Continuar».
"""

import json

from src.infrastructure.app_logging import get_logger
from src.infrastructure.paths import DATA_DIR


log = get_logger("app")

STATE_PATH = DATA_DIR / "app_state.json"


def _load():
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get_value(key, default=None):
    return _load().get(key, default)


def set_value(key, value):
    data = _load()
    data[key] = value
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        log.warning("No se pudo guardar el estado de la app: %s", error)
