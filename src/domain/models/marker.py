
from dataclasses import dataclass
from typing import Optional


@dataclass
class Marker:
    """Momento marcado durante una grabación de OBS."""

    id: Optional[int]
    # Segundos desde el inicio de la grabación.
    offset_seconds: float
    # Hora (epoch) estimada en la que empezó la grabación.
    # Sirve para asignar el marcador al archivo correcto
    # cuando OBS termina de grabar.
    recording_started_at: float
    # Ruta del archivo; vacía hasta que la grabación termina.
    recording_path: Optional[str] = None
    label: str = ""
    created_at: Optional[str] = None
