"""Análisis pendientes de directos completos (sobreviven a cerrar la app)."""

from src.infrastructure.database.connection import get_connection


VOD_PENDING = "pendiente"
VOD_RUNNING = "analizando"
VOD_DONE = "hecho"
VOD_ERROR = "error"
# Pausado por ti: no se retoma solo, solo al pulsar «Continuar».
VOD_PAUSED = "pausado"


class VodRepository:

    def __init__(self):
        with get_connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS vod_analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recording_path TEXT NOT NULL UNIQUE,
                    started_at REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    moments INTEGER NOT NULL DEFAULT 0,
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def add(self, recording_path, started_at=0.0):
        with get_connection() as connection:
            connection.execute("""
                INSERT INTO vod_analyses (recording_path, started_at, status)
                VALUES (?, ?, ?)
                ON CONFLICT(recording_path) DO UPDATE
                SET status = excluded.status, error = ''
            """, (recording_path, float(started_at or 0), VOD_PENDING))

    def set_status(self, recording_path, status, moments=0, error=""):
        with get_connection() as connection:
            connection.execute("""
                UPDATE vod_analyses SET status = ?, moments = ?, error = ?
                WHERE recording_path = ?
            """, (status, moments, error, recording_path))

    def get_unfinished(self):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT recording_path, started_at FROM vod_analyses
                WHERE status IN (?, ?) ORDER BY id
            """, (VOD_PENDING, VOD_RUNNING)).fetchall()
        return [(row["recording_path"], row["started_at"]) for row in rows]

    def get_started_at(self, recording_path):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT started_at FROM vod_analyses WHERE recording_path = ?",
                (recording_path,),
            ).fetchone()
        return row["started_at"] if row else 0.0

    def get_paused(self):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT recording_path, started_at FROM vod_analyses
                WHERE status = ? ORDER BY id
            """, (VOD_PAUSED,)).fetchall()
        return [(row["recording_path"], row["started_at"]) for row in rows]

    def pause_unfinished(self):
        """Marcar como pausados los que estaban en cola o en marcha."""
        with get_connection() as connection:
            connection.execute("""
                UPDATE vod_analyses SET status = ?
                WHERE status IN (?, ?)
            """, (VOD_PAUSED, VOD_PENDING, VOD_RUNNING))

    def get_status(self, recording_path):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT status FROM vod_analyses WHERE recording_path = ?",
                (recording_path,),
            ).fetchone()
        return row["status"] if row else None
