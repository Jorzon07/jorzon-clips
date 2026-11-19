
from src.infrastructure.database.connection import get_connection
from src.domain.models.clip import Clip


class ClipRepository:

    def __init__(self):
        self.initialize_database()

    def initialize_database(self):

        with get_connection() as connection:
            connection.execute("""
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
                )
            """)

    def create(self, clip):

        with get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO clips (
                    name, path, source_recording_path,
                    duration, width, height, fps,
                    file_size, thumbnail_path
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clip.name,
                clip.path,
                clip.source_recording_path,
                clip.duration,
                clip.width,
                clip.height,
                clip.fps,
                clip.file_size,
                clip.thumbnail_path
            ))

            return cursor.lastrowid

    def get_by_path(self, path):

        with get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM clips WHERE path = ?",
                (path,)
            ).fetchone()

        return self._to_model(row) if row else None

    def get_all(self):

        with get_connection() as connection:
            rows = connection.execute("""
                SELECT * FROM clips
                ORDER BY id DESC
            """).fetchall()

        return [self._to_model(row) for row in rows]

    def delete(self, clip_id):

        with get_connection() as connection:
            connection.execute(
                "DELETE FROM clips WHERE id = ?",
                (clip_id,)
            )

    @staticmethod
    def _to_model(row):

        return Clip(
            id=row["id"],
            name=row["name"],
            path=row["path"],
            source_recording_path=row["source_recording_path"],
            duration=row["duration"],
            width=row["width"],
            height=row["height"],
            fps=row["fps"],
            file_size=row["file_size"],
            thumbnail_path=row["thumbnail_path"],
            created_at=row["created_at"]
        )
