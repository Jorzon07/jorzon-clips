
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class Clip:
    id: Optional[int]
    name: str
    path: str
    source_recording_path: str
    duration: float
    width: int
    height: int
    fps: float
    file_size: int
    thumbnail_path: Optional[str] = None
    created_at: Optional[str] = None

    @property
    def resolution(self):
        return f"{self.width}x{self.height}"

    @property
    def duration_formatted(self):
        total = int(self.duration)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)

        if hours:
            return f"{hours:02}:{minutes:02}:{seconds:02}"

        return f"{minutes:02}:{seconds:02}"

    @property
    def file_exists(self):
        return Path(self.path).is_file()
