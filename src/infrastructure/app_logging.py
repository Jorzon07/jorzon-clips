
"""Registro de diagnóstico en data/logs/jorzon_clips.log.

Sirve para entender qué pasó durante un directo (momentos detectados,
clips guardados, cortes de conexión, errores) sin tener que mirar la
consola. El archivo rota solo y nunca pasa de unos pocos MB.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "data" / "logs"
LOG_PATH = LOG_DIR / "jorzon_clips.log"


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger("jorzon")

    if root.handlers:
        return root

    root.setLevel(logging.INFO)

    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)

    # Registrar también los errores no controlados de cualquier hilo.
    previous_hook = sys.excepthook

    def log_uncaught(exc_type, exc, tb):
        root.error("Error no controlado", exc_info=(exc_type, exc, tb))
        previous_hook(exc_type, exc, tb)

    sys.excepthook = log_uncaught

    import threading

    def log_thread_exception(args):
        root.error(
            "Error no controlado en el hilo %s",
            getattr(args.thread, "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = log_thread_exception

    return root


def get_logger(name):
    return logging.getLogger(f"jorzon.{name}")
