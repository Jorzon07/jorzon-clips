
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from src.infrastructure.paths import DATA_DIR


DATABASE_PATH = DATA_DIR / "jorzon_clips.db"

# Segundos que se espera si otro hilo está escribiendo en la base.
BUSY_TIMEOUT = 10


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Abrir la base, guardar los cambios al salir y cerrarla siempre.

    `with sqlite3.connect(...)` solo confirma o deshace la transacción:
    no cierra la conexión. Aquí se cierra al terminar el bloque.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH, timeout=BUSY_TIMEOUT)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        # WAL: se puede leer mientras otro hilo escribe, sin
        # «database is locked». Queda guardado en el archivo de la base.
        connection.execute("PRAGMA journal_mode = WAL")

        with connection:
            yield connection
    finally:
        connection.close()
