
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SETTINGS_PATH = PROJECT_ROOT / "data" / "settings.json"


@dataclass
class AppSettings:
    # Conexión con OBS (Herramientas > Ajustes del servidor WebSocket).
    obs_host: str = "localhost"
    obs_port: int = 4455
    obs_password: str = ""
    obs_auto_connect: bool = True

    # Qué hacer con lo que guarda OBS.
    auto_import_replays: bool = True
    auto_open_replays: bool = True
    auto_import_recordings: bool = True

    # Marcadores: fragmento propuesto alrededor de cada marcador.
    marker_seconds_before: int = 30
    marker_seconds_after: int = 10

    # Atajos globales (funcionan aunque estés dentro del juego).
    hotkeys_enabled: bool = True
    hotkey_clip: str = "Ctrl+Alt+C"
    hotkey_marker: str = "Ctrl+Alt+M"


class SettingsStore:

    def __init__(self, path=SETTINGS_PATH):
        self.path = Path(path)

    def load(self) -> AppSettings:
        if not self.path.is_file():
            return AppSettings()

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AppSettings()

        defaults = AppSettings()
        values = {}

        # Ignorar claves desconocidas y tipos incorrectos
        # para que un archivo antiguo no rompa el arranque.
        for field in fields(AppSettings):
            value = raw.get(field.name, getattr(defaults, field.name))
            expected = type(getattr(defaults, field.name))

            if not isinstance(value, expected):
                try:
                    value = expected(value)
                except (TypeError, ValueError):
                    value = getattr(defaults, field.name)

            values[field.name] = value

        return AppSettings(**values)

    def save(self, settings: AppSettings):
        self.path.parent.mkdir(parents=True, exist_ok=True)

        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(asdict(settings), indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        temporary.replace(self.path)
