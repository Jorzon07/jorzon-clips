"""Esquema de la base de datos con número de versión."""

import sqlite3

from src.infrastructure.database.migrations import (
    SCHEMA_VERSION,
    migrate,
    schema_version,
)


def _connect(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def _columns(connection, table):
    return {r["name"] for r in connection.execute(f"PRAGMA table_info({table})")}


def test_base_nueva_queda_en_la_ultima_version(tmp_path):
    connection = _connect(tmp_path / "db.sqlite")
    assert migrate(connection) == SCHEMA_VERSION
    assert "music_json" in _columns(connection, "auto_clips")
    assert "delete_after" in _columns(connection, "youtube_videos")
    # Volver a llamar no hace nada.
    assert migrate(connection) == SCHEMA_VERSION
    connection.close()


def test_base_antigua_sin_version_conserva_los_datos(tmp_path):
    """Las bases de antes no tienen user_version y les faltan columnas."""
    connection = _connect(tmp_path / "db.sqlite")
    connection.execute("""
        CREATE TABLE auto_clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recording_path TEXT NOT NULL UNIQUE,
            trigger_start REAL NOT NULL, trigger_end REAL NOT NULL,
            audio_score REAL NOT NULL, status TEXT NOT NULL
        )
    """)
    connection.execute(
        "INSERT INTO auto_clips (recording_path, trigger_start, trigger_end,"
        " audio_score, status) VALUES ('a.mkv', 1, 2, 3, 'pending')"
    )
    connection.commit()
    assert schema_version(connection) == 0

    migrate(connection)

    assert schema_version(connection) == SCHEMA_VERSION
    assert {"title", "music_json"} <= _columns(connection, "auto_clips")
    row = connection.execute("SELECT recording_path, title FROM auto_clips").fetchone()
    assert (row["recording_path"], row["title"]) == ("a.mkv", "")
    connection.close()


def test_un_paso_que_falla_no_deja_nada_a_medias(tmp_path):
    connection = _connect(tmp_path / "db.sqlite")

    def create(c):
        c.execute("CREATE TABLE t (a TEXT)")

    def broken(c):
        c.execute("ALTER TABLE t ADD COLUMN b TEXT")
        raise RuntimeError("fallo")

    try:
        migrate(connection, [create, broken])
    except RuntimeError:
        pass
    assert schema_version(connection) == 1
    assert _columns(connection, "t") == {"a"}
    connection.close()


def test_base_de_una_version_mas_nueva_no_se_toca(tmp_path):
    connection = _connect(tmp_path / "db.sqlite")
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
    assert migrate(connection) == SCHEMA_VERSION + 5
    connection.close()
