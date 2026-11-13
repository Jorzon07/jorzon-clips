
from src.infrastructure.database.connection import get_connection
from src.domain.models.recording import Recording


class RecordingRepository:

    def __init__(self):
        self.initialize_database()

    def initialize_database(self):
        with get_connection() as connection:
            connection.execute("""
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
                )
            """)

    def create(self, recording: Recording) -> Recording:
        with get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO recordings (
                    name, path, duration, width, height,
                    fps, codec, file_size, thumbnail_path
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                recording.name,
                recording.path,
                recording.duration,
                recording.width,
                recording.height,
                recording.fps,
                recording.codec,
                recording.file_size,
                recording.thumbnail_path
            ))

            recording.id = cursor.lastrowid

        return recording

    def get_by_path(self, path: str):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM recordings WHERE path = ?",
                (path,)
            ).fetchone()

        return self._to_model(row) if row else None

    def get_all(self):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT * FROM recordings
                ORDER BY created_at DESC, id DESC
            """).fetchall()

        return [self._to_model(row) for row in rows]

    def delete(self, recording_id: int):
        with get_connection() as connection:
            connection.execute(
                "DELETE FROM recordings WHERE id = ?",
                (recording_id,)
            )

    @staticmethod
    def _to_model(row):
        return Recording(
            id=row["id"],
            name=row["name"],
            path=row["path"],
            duration=row["duration"],
            width=row["width"],
            height=row["height"],
            fps=row["fps"],
            codec=row["codec"],
            file_size=row["file_size"],
            thumbnail_path=row["thumbnail_path"],
            created_at=row["created_at"]
        )
