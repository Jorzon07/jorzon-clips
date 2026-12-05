
from src.domain.models.auto_clip import (
    AutoClip,
    STATUS_ANALYZING,
    STATUS_PENDING,
)
from src.infrastructure.database.connection import get_connection


class AutoClipRepository:

    def __init__(self):
        self.initialize_database()

    def initialize_database(self):
        with get_connection() as connection:
            connection.execute("""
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
                )
            """)

            # Columnas añadidas después: crearlas en bases antiguas.
            existing = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(auto_clips)")
            }
            for column in ("camera_rect", "words_json", "short_path", "title", "feedback", "description", "hashtags", "subtitles_json", "mood", "music_json"):
                if column not in existing:
                    connection.execute(
                        f"ALTER TABLE auto_clips ADD COLUMN {column} "
                        "TEXT NOT NULL DEFAULT ''"
                    )

    def create(self, clip: AutoClip) -> AutoClip:
        with get_connection() as connection:
            cursor = connection.execute("""
                INSERT OR IGNORE INTO auto_clips (
                    recording_path, trigger_start, trigger_end,
                    audio_score, input_name, is_mic, status, camera_rect
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clip.recording_path,
                clip.trigger_start,
                clip.trigger_end,
                clip.audio_score,
                clip.input_name,
                int(clip.is_mic),
                clip.status,
                clip.camera_rect,
            ))

            if cursor.rowcount == 0:
                return self.get_by_path(clip.recording_path)

            clip.id = cursor.lastrowid

        return clip

    def update(self, clip: AutoClip):
        with get_connection() as connection:
            connection.execute("""
                UPDATE auto_clips
                SET status = ?, score = ?, transcript = ?, reasons = ?,
                    suggested_start = ?, suggested_end = ?, error = ?,
                    camera_rect = ?, words_json = ?, short_path = ?,
                    title = ?, feedback = ?, description = ?, hashtags = ?,
                    subtitles_json = ?, mood = ?, music_json = ?
                WHERE id = ?
            """, (
                clip.status,
                clip.score,
                clip.transcript,
                clip.reasons,
                clip.suggested_start,
                clip.suggested_end,
                clip.error,
                clip.camera_rect,
                clip.words_json,
                clip.short_path,
                clip.title,
                clip.feedback,
                clip.description,
                clip.hashtags,
                clip.subtitles_json,
                clip.mood,
                clip.music_json,
                clip.id,
            ))

    def delete(self, clip_id):
        with get_connection() as connection:
            connection.execute("DELETE FROM auto_clips WHERE id = ?", (clip_id,))

    def get(self, clip_id):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM auto_clips WHERE id = ?", (clip_id,)
            ).fetchone()

        return self._to_model(row) if row else None

    def get_by_path(self, path):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM auto_clips WHERE recording_path = ?", (path,)
            ).fetchone()

        return self._to_model(row) if row else None

    def get_all(self):
        with get_connection() as connection:
            rows = connection.execute(
                "SELECT * FROM auto_clips ORDER BY id DESC"
            ).fetchall()

        return [self._to_model(row) for row in rows]

    def get_unfinished(self):
        """Clips que quedaron sin analizar (por ejemplo, al cerrar la app)."""
        with get_connection() as connection:
            rows = connection.execute("""
                SELECT * FROM auto_clips
                WHERE status IN (?, ?)
                ORDER BY id
            """, (STATUS_PENDING, STATUS_ANALYZING)).fetchall()

        return [self._to_model(row) for row in rows]

    @staticmethod
    def _to_model(row):
        return AutoClip(
            id=row["id"],
            recording_path=row["recording_path"],
            trigger_start=row["trigger_start"],
            trigger_end=row["trigger_end"],
            audio_score=row["audio_score"],
            input_name=row["input_name"],
            is_mic=bool(row["is_mic"]),
            status=row["status"],
            score=row["score"],
            transcript=row["transcript"],
            reasons=row["reasons"],
            suggested_start=row["suggested_start"],
            suggested_end=row["suggested_end"],
            error=row["error"],
            created_at=row["created_at"],
            camera_rect=row["camera_rect"],
            words_json=row["words_json"],
            short_path=row["short_path"],
            title=row["title"],
            feedback=row["feedback"],
            description=row["description"],
            hashtags=row["hashtags"],
            subtitles_json=row["subtitles_json"],
            mood=row["mood"],
            music_json=row["music_json"],
        )
