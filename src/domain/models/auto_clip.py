
from dataclasses import dataclass
from typing import Optional


STATUS_PENDING = "pendiente"
STATUS_ANALYZING = "analizando"
STATUS_KEPT = "bueno"
STATUS_DISCARDED = "descartado"
STATUS_ERROR = "error"


@dataclass
class AutoClip:
    """Clip que la app guardó sola al detectar un momento."""

    id: Optional[int]
    recording_path: str
    # Segundos dentro del archivo donde se oyó el momento.
    trigger_start: float
    trigger_end: float
    audio_score: float
    input_name: str
    is_mic: bool
    status: str = STATUS_PENDING
    score: Optional[float] = None
    transcript: str = ""
    reasons: str = ""
    suggested_start: Optional[float] = None
    suggested_end: Optional[float] = None
    error: str = ""
    created_at: Optional[str] = None
    # Posición de la cámara al guardar el clip: "x,y,w,h" (fracciones).
    camera_rect: str = ""
    # Palabras de Whisper con sus tiempos (JSON), para los subtítulos.
    words_json: str = ""
    # Short vertical exportado automáticamente.
    short_path: str = ""
    # Título propuesto por la IA para redes.
    title: str = ""
    # Texto para publicar, propuesto por la IA.
    description: str = ""
    hashtags: str = ""          # separados por espacios
    # "bueno" si le diste 👍.
    feedback: str = ""
    # Subtítulos corregidos a mano (JSON de phrase_chunks), o "".
    subtitles_json: str = ""
    # Ambiente para la música de fondo, según la IA ("epico"...), o "".
    mood: str = ""
    # Ideas de música para TikTok (JSON: [{"style", "search"}]), o "".
    music_json: str = ""
