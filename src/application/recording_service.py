
from pathlib import Path

from src.domain.models.recording import Recording
from src.infrastructure.database.recording_repository import (
    RecordingRepository
)
from src.infrastructure.media.metadata_service import MetadataService
from src.infrastructure.media.thumbnail_service import ThumbnailService


class RecordingService:

    def __init__(self):
        self.repository = RecordingRepository()
        self.metadata_service = MetadataService()
        self.thumbnail_service = ThumbnailService()

    def import_recording(self, file_path: str) -> Recording:
        path = Path(file_path).resolve()

        if not path.is_file():
            raise FileNotFoundError(
                f"No se encuentra el archivo: {path}"
            )

        normalized_path = str(path)

        existing = self.repository.get_by_path(normalized_path)

        if existing:
            raise ValueError("Esta grabación ya está importada.")

        metadata = self.metadata_service.extract(normalized_path)

        thumbnail = self.thumbnail_service.generate(
            normalized_path
        )

        recording = Recording(
            id=None,
            name=path.name,
            path=normalized_path,
            thumbnail_path=thumbnail,
            **metadata
        )

        return self.repository.create(recording)

    def get_all_recordings(self):
        return self.repository.get_all()
