"""Esquema de la base de datos con número de versión.

Cada cambio del esquema es un paso de MIGRATIONS. La base guarda en
PRAGMA user_version cuántos pasos tiene aplicados y al abrir la app se
aplican solo los que falten, en orden y cada uno en su transacción.

Para cambiar el esquema: añade un paso al final (nunca edites uno ya
publicado). Los dos primeros son idempotentes porque las bases creadas
antes de existir este módulo ya tienen las tablas (con user_version 0).
"""

import threading

from src.infrastructure.app_logging import get_logger
from src.infrastructure.database.connection import get_connection

log = get_logger("database")


def _create_tables(connection):
    # Una a una: executescript() confirmaría la transacción a medias.
    for statement in _TABLES.split(";"):
        if statement.strip():
            connection.execute(statement)


_TABLES = ("""
        CREATE TABLE IF NOT EXISTS recordings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            duration REAL NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            fps REAL NOT NULL,
            codec TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            thumbnail_path TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            source_recording_path TEXT NOT NULL,
            duration REAL NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            fps REAL NOT NULL,
            file_size INTEGER NOT NULL,
            thumbnail_path TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS markers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            offset_seconds REAL NOT NULL,
            recording_started_at REAL NOT NULL,
            recording_path TEXT,
            label TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS auto_clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recording_path TEXT NOT NULL UNIQUE,
            trigger_start REAL NOT NULL,
            trigger_end REAL NOT NULL,
            audio_score REAL NOT NULL,
            input_name TEXT NOT NULL DEFAULT '',
            is_mic INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL,
            score REAL,
            transcript TEXT NOT NULL DEFAULT '',
            reasons TEXT NOT NULL DEFAULT '',
            suggested_start REAL,
            suggested_end REAL,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS taste_examples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            liked INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL DEFAULT '',
            ai_score REAL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS vod_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recording_path TEXT NOT NULL UNIQUE,
            started_at REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            moments INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS youtube_videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recording_path TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL,
            delete_after INTEGER NOT NULL DEFAULT 0,
            file TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)


def _add_columns(connection, table, columns, definition):
    existing = {
        row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
    }
    for column in columns:
        if column not in existing:
            connection.execute(
                f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
            )


def _auto_clip_extras(connection):
    """Columnas que se fueron añadiendo a los clips automáticos."""
    _add_columns(
        connection, "auto_clips",
        ("camera_rect", "words_json", "short_path", "title", "feedback",
         "description", "hashtags", "subtitles_json", "mood", "music_json"),
        "TEXT NOT NULL DEFAULT ''",
    )


# Pasos en orden. El paso N deja la base en la versión N.
MIGRATIONS = [
    _create_tables,      # 1
    _auto_clip_extras,   # 2
]

SCHEMA_VERSION = len(MIGRATIONS)

_lock = threading.Lock()


def schema_version(connection):
    return connection.execute("PRAGMA user_version").fetchone()[0]


def migrate(connection, migrations=None):
    """Aplicar los pasos que falten. Devuelve la versión final."""
    migrations = MIGRATIONS if migrations is None else migrations
    version = schema_version(connection)
    if version > len(migrations):
        # Base creada por una versión más nueva (p. ej. al cambiar de
        # rama): no se toca, las columnas nuevas solo se ignoran.
        log.warning(
            "La base de datos tiene el esquema %d y esta versión de la app "
            "conoce %d; no se cambia.", version, len(migrations),
        )
        return version
    for number, step in enumerate(migrations[version:], start=version + 1):
        connection.execute("BEGIN IMMEDIATE")
        try:
            # Otro hilo pudo aplicarlo mientras se esperaba el bloqueo.
            if schema_version(connection) >= number:
                connection.rollback()
                continue
            step(connection)
            connection.execute(f"PRAGMA user_version = {number}")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    return schema_version(connection)


def ensure_schema():
    """Dejar la base al día. Barato si ya lo está (una consulta)."""
    with _lock, get_connection() as connection:
        if schema_version(connection) < SCHEMA_VERSION:
            migrate(connection)
