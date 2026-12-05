"""Vídeos largos de YouTube creados (o pendientes) por directo."""

from src.infrastructure.database.connection import get_connection


YT_PENDING = "pendiente"
YT_RUNNING = "creando"
YT_DONE = "hecho"
YT_ERROR = "error"
# Pausado por ti: no se retoma solo, solo al pulsar «Continuar».
YT_PAUSED = "pausado"


class YoutubeRepository:

    def __init__(self):
        with get_connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS youtube_videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recording_path TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    delete_after INTEGER NOT NULL DEFAULT 0,
                    file TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def add(self, recording_path, delete_after=False):
        with get_connection() as connection:
            connection.execute("""
                INSERT INTO youtube_videos (recording_path, status, delete_after)
                VALUES (?, ?, ?)
                ON CONFLICT(recording_path) DO UPDATE
                SET status = excluded.status, error = '',
                    delete_after = excluded.delete_after
            """, (recording_path, YT_PENDING, int(bool(delete_after))))

    def set_status(self, recording_path, status, file="", title="", error=""):
        with get_connection() as connection:
            connection.execute("""
                UPDATE youtube_videos SET status = ?, file = ?, title = ?, error = ?
                WHERE recording_path = ?
            """, (status, file, title, error, recording_path))

    def set_delete_after(self, recording_path, delete_after):
        with get_connection() as connection:
            connection.execute(
                "UPDATE youtube_videos SET delete_after = ? WHERE recording_path = ?",
                (int(bool(delete_after)), recording_path),
            )

    def get(self, recording_path):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM youtube_videos WHERE recording_path = ?",
                (recording_path,),
            ).fetchone()
        return dict(row) if row else None

    def get_unfinished(self):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT recording_path, delete_after FROM youtube_videos
                WHERE status IN (?, ?) ORDER BY id
            """, (YT_PENDING, YT_RUNNING)).fetchall()
        return [(row["recording_path"], bool(row["delete_after"])) for row in rows]

    def latest_done(self):
        with get_connection() as connection:
            row = connection.execute("""
                SELECT * FROM youtube_videos WHERE status = ?
                ORDER BY id DESC LIMIT 1
            """, (YT_DONE,)).fetchone()
        return dict(row) if row else None

    def get_paused(self):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT recording_path, delete_after FROM youtube_videos
                WHERE status = ? ORDER BY id
            """, (YT_PAUSED,)).fetchall()
        return [(row["recording_path"], bool(row["delete_after"])) for row in rows]

    def pause_unfinished(self):
        """Marcar como pausados los que estaban en cola o en marcha."""
        with get_connection() as connection:
            connection.execute("""
                UPDATE youtube_videos SET status = ?
                WHERE status IN (?, ?)
            """, (YT_PAUSED, YT_PENDING, YT_RUNNING))

    def get_status(self, recording_path):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT status FROM youtube_videos WHERE recording_path = ?",
                (recording_path,),
            ).fetchone()
        return row["status"] if row else None
