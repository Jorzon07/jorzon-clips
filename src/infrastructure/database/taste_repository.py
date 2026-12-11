"""Lo que le gusta al streamer: cada 👍 / 👎 que da a un clip."""

from src.infrastructure.database.connection import get_connection
from src.infrastructure.database.migrations import ensure_schema


class TasteRepository:

    def __init__(self):
        ensure_schema()

    def add(self, liked, title, text, ai_score=None):
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO taste_examples (liked, title, text, ai_score) "
                "VALUES (?, ?, ?, ?)",
                (int(bool(liked)), title or "", text or "", ai_score),
            )

    def recent(self, limit=40):
        with get_connection() as connection:
            rows = connection.execute(
                "SELECT liked, title, text, ai_score FROM taste_examples "
                "ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {"liked": bool(r["liked"]), "title": r["title"],
             "text": r["text"], "ai_score": r["ai_score"]}
            for r in rows
        ]

    def counts(self):
        with get_connection() as connection:
            row = connection.execute(
                "SELECT SUM(liked = 1) AS liked, SUM(liked = 0) AS disliked "
                "FROM taste_examples"
            ).fetchone()
        return int(row["liked"] or 0), int(row["disliked"] or 0)

    def clear(self):
        with get_connection() as connection:
            connection.execute("DELETE FROM taste_examples")
