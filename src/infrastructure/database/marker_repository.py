
from src.domain.models.marker import Marker
from src.infrastructure.database.connection import get_connection


class MarkerRepository:

    def __init__(self):
        self.initialize_database()

    def initialize_database(self):
        with get_connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS markers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    offset_seconds REAL NOT NULL,
                    recording_started_at REAL NOT NULL,
                    recording_path TEXT,
                    label TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def create(self, marker: Marker) -> Marker:
        with get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO markers (
                    offset_seconds, recording_started_at,
                    recording_path, label
                )
                VALUES (?, ?, ?, ?)
            """, (
                marker.offset_seconds,
                marker.recording_started_at,
                marker.recording_path,
                marker.label
            ))

            marker.id = cursor.lastrowid

        return marker

    def assign_pending(self, recording_path, started_at, tolerance=20.0):
        """Asignar a una grabación los marcadores que aún no tienen
        archivo y cuya hora de inicio coincide con la suya."""
        with get_connection() as connection:
            cursor = connection.execute("""
                UPDATE markers
                SET recording_path = ?
                WHERE recording_path IS NULL
                  AND ABS(recording_started_at - ?) <= ?
            """, (recording_path, started_at, tolerance))

            return cursor.rowcount

    def get_by_recording(self, recording_path):
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT * FROM markers
                WHERE recording_path = ?
                ORDER BY offset_seconds
            """, (recording_path,)).fetchall()

        return [self._to_model(row) for row in rows]

    @staticmethod
    def _to_model(row):
        return Marker(
            id=row["id"],
            offset_seconds=row["offset_seconds"],
            recording_started_at=row["recording_started_at"],
            recording_path=row["recording_path"],
            label=row["label"],
            created_at=row["created_at"]
        )
