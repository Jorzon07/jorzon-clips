
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from src.infrastructure.app_logging import get_logger
from src.infrastructure.config.secret_store import default_secret_store
from src.infrastructure.paths import DATA_DIR


log = get_logger("config")

# Se guardan en el Administrador de credenciales de Windows, no en el
# JSON (que es texto plano y podría acabar copiado o subido).
SECRET_FIELDS = ("gemini_api_key", "obs_password", "openai_api_key")

_DEFAULT = object()


SETTINGS_PATH = DATA_DIR / "settings.json"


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

    # Clips automáticos: detección por audio + filtro con Whisper.
    auto_clip_enabled: bool = True
    auto_clip_sensitivity: str = "media"      # baja, media o alta
    auto_clip_cooldown_seconds: int = 25
    auto_clip_seconds_before: int = 20
    auto_clip_seconds_after: int = 4
    auto_clip_keep_score: int = 40
    auto_clip_ignored_inputs: str = ""        # nombres separados por comas
    whisper_model: str = "small"              # tiny, base, small, medium
    whisper_language: str = "es"

    # Juez de IA (Gemini): decide qué clips valen para redes.
    ai_judge_enabled: bool = True
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"
    ai_keep_score: int = 70
    ai_channel_context: str = ""

    # Directo completo: al terminar de grabar, Whisper + Gemini eligen
    # los mejores momentos de toda la grabación.
    vod_analysis_enabled: bool = True
    vod_delete_after: bool = True
    vod_max_moments: int = 8

    # Vídeo largo para YouTube (16:9) con lo mejor del directo.
    youtube_auto: bool = True                 # preguntar al terminar de grabar
    youtube_target_minutes: int = 40          # duración máxima

    youtube_subtitles: bool = False
    youtube_music: bool = True                # usa la música de los Shorts
    youtube_intro_path: str = ""
    youtube_outro_path: str = ""
    # Miniaturas con IA (API de imágenes de OpenAI, de pago por imagen).
    openai_api_key: str = ""
    openai_image_model: str = "gpt-image-1"
    openai_image_quality: str = "medium"      # low, medium o high
    # Crear la portada con IA al hacer el vídeo (si hay clave): una
    # ilustración con el estilo y la mascota de la imagen de referencia.
    youtube_ai_thumbnail: bool = False
    # Miniaturas: si está apagado no se crea ninguna (las haces tú con el
    # resumen y el prompt que escribe Gemini).
    youtube_make_thumbnails: bool = False
    # auto: OpenAI (si hay clave) → Gemini → Pollinations (gratis).
    thumbnail_provider: str = "auto"
    gemini_image_model: str = "gemini-2.5-flash-image"
    youtube_thumbnail_reference: str = ""     # "" = data/referencia_miniatura.png
    youtube_mascot: str = ""                  # descripción de tu mascota

    # Limpieza: borrar vídeo, Short y miniatura de los clips descartados.
    delete_discarded: bool = True

    # Shorts verticales 1080x1920.
    short_auto_export: bool = True
    short_layout: str = "camara"              # camara o desenfocado
    short_subtitles: bool = True
    # Pintar en amarillo la palabra que se está diciendo.
    short_karaoke: bool = True
    camera_auto_detect: bool = True
    camera_rect: str = ""                     # "x,y,w,h" en fracciones

    # Música de fondo. El volumen (0-100 %) y el ducking valen para el
    # Editor y para los Shorts automáticos.
    music_volume: int = 15
    music_duck: bool = True
    editor_music_path: str = ""               # última canción del Editor
    short_music_path: str = ""                # canción o carpeta ("" = sin música)

    # Atajos globales (funcionan aunque estés dentro del juego).
    hotkeys_enabled: bool = True
    hotkey_clip: str = "Ctrl+Alt+C"
    hotkey_marker: str = "Ctrl+Alt+M"


class SettingsStore:

    def __init__(self, path=SETTINGS_PATH, secrets=_DEFAULT):
        self.path = Path(path)
        self.secrets = default_secret_store() if secrets is _DEFAULT else secrets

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

        # Claves: las del almacén seguro; si alguna sigue en el JSON
        # (versión anterior), se mueve al almacén.
        legacy = False
        for name in SECRET_FIELDS:
            if values.get(name):
                legacy = legacy or self.secrets is not None
                continue
            stored = self._read_secret(name)
            if stored:
                values[name] = stored

        settings = AppSettings(**values)
        if legacy:
            self.save(settings)
        return settings

    def _read_secret(self, name):
        if self.secrets is None:
            return None
        try:
            return self.secrets.get(name)
        except Exception as error:
            log.warning("No se pudo leer %s del almacén seguro: %s", name, error)
            return None

    def _store_secret(self, name, value):
        """True si la clave quedó guardada (y comprobada) en el almacén."""
        if self.secrets is None:
            return False
        try:
            self.secrets.set(name, value)
            return (self.secrets.get(name) or "") == value
        except Exception as error:
            log.warning("No se pudo guardar %s en el almacén seguro: %s", name, error)
            return False

    def save(self, settings: AppSettings):
        self.path.parent.mkdir(parents=True, exist_ok=True)

        data = asdict(settings)
        for name in SECRET_FIELDS:
            # Si el almacén falla, se queda en el JSON para no perderla.
            if self._store_secret(name, data.get(name) or ""):
                data[name] = ""

        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        temporary.replace(self.path)
