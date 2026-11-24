
"""Acceso a OBS mediante obs-websocket 5 (incluido en OBS 28 o superior).

Esta clase no sabe nada de Qt: abre las conexiones, envía peticiones
y reenvía los eventos de OBS a funciones normales de Python. Los
eventos llegan desde un hilo propio de obsws-python.
"""

import obsws_python as obs

from src.infrastructure.app_logging import get_logger


log = get_logger("obs")

# Tipos de fuente que suelen ser una cámara.
CAMERA_INPUT_KINDS = {
    "dshow_input",          # Windows: Dispositivo de captura de vídeo
    "av_capture_input",     # macOS
    "macos-avcapture",
    "v4l2_input",           # Linux
}
CAMERA_NAME_HINTS = ("cam", "cámara", "camara", "webcam", "facecam")

ALIGN_LEFT = 1
ALIGN_RIGHT = 2
ALIGN_TOP = 4
ALIGN_BOTTOM = 8


def _safe(callback):
    """Evitar que un error en un evento mate el hilo de eventos.

    obsws-python escucha los eventos en un único hilo: si una función
    lanza una excepción, el hilo termina y no llegan más eventos.
    """
    def wrapper(data):
        try:
            callback(data)
        except Exception:
            log.exception("Error procesando el evento %s", callback.__name__)

    wrapper.__name__ = callback.__name__
    return wrapper


def _aligned_origin(position, size, alignment, low_flag, high_flag):
    if alignment & low_flag:
        return position
    if alignment & high_flag:
        return position - size
    return position - size / 2


class ObsGateway:

    def __init__(self, host, port, password, timeout=3):
        self.host = host
        self.port = int(port)
        self.password = password or ""
        self.timeout = timeout

        self._requests = None
        self._events = None

    # ------------------------------------------------------------------
    # Conexión
    # ------------------------------------------------------------------

    def connect(
        self,
        on_replay_saved,
        on_record_state,
        on_exit,
        on_replay_state=None,
        on_volume_meters=None
    ):
        """Abrir la conexión de peticiones y la de eventos.

        Lanza una excepción si OBS no está abierto, el servidor
        WebSocket está desactivado o la contraseña es incorrecta.
        """
        self._requests = obs.ReqClient(
            host=self.host,
            port=self.port,
            password=self.password,
            timeout=self.timeout
        )

        try:
            self._events = obs.EventClient(
                host=self.host,
                port=self.port,
                password=self.password,
                subs=(
                    obs.Subs.GENERAL
                    | obs.Subs.OUTPUTS
                    # Niveles de audio de cada fuente (~20 veces/s)
                    # para detectar momentos automáticamente.
                    | obs.Subs.INPUTVOLUMEMETERS
                )
            )
        except Exception:
            self._close_requests()
            raise

        # obsws-python enlaza cada evento con la función cuyo
        # nombre es on_<evento_en_snake_case>.
        def on_replay_buffer_saved(data):
            on_replay_saved(getattr(data, "saved_replay_path", "") or "")

        def on_record_state_changed(data):
            on_record_state(
                getattr(data, "output_state", "") or "",
                getattr(data, "output_path", "") or ""
            )

        def on_replay_buffer_state_changed(data):
            if on_replay_state:
                on_replay_state(bool(getattr(data, "output_active", False)))

        def on_exit_started(data):
            on_exit()

        def on_input_volume_meters(data):
            if on_volume_meters:
                on_volume_meters(getattr(data, "inputs", None) or [])

        self._events.callback.register([
            _safe(on_replay_buffer_saved),
            _safe(on_record_state_changed),
            _safe(on_replay_buffer_state_changed),
            _safe(on_exit_started),
            _safe(on_input_volume_meters),
        ])

        return self.get_version()

    def disconnect(self):
        if self._events is not None:
            try:
                self._events.disconnect()
            except Exception:
                pass
            self._events = None

        self._close_requests()

    def _close_requests(self):
        if self._requests is not None:
            try:
                self._requests.disconnect()
            except Exception:
                pass
            self._requests = None

    @property
    def connected(self):
        return self._requests is not None

    # ------------------------------------------------------------------
    # Peticiones
    # ------------------------------------------------------------------

    def _send(self, request, data=None):
        if self._requests is None:
            raise ConnectionError("No hay conexión con OBS.")

        return self._requests.send(request, data, raw=True) or {}

    def get_version(self):
        data = self._send("GetVersion")
        return {
            "obs": data.get("obsVersion", "?"),
            "websocket": data.get("obsWebSocketVersion", "?"),
        }

    def get_status(self):
        record = self._send("GetRecordStatus")

        try:
            replay_active = bool(
                self._send("GetReplayBufferStatus").get("outputActive")
            )
            replay_available = True
        except Exception:
            # OBS responde con error si el Replay Buffer no está
            # habilitado en Ajustes > Salida.
            replay_active = False
            replay_available = False

        return {
            "recording": bool(record.get("outputActive")),
            "record_paused": bool(record.get("outputPaused")),
            "record_ms": int(record.get("outputDuration") or 0),
            "replay_active": replay_active,
            "replay_available": replay_available,
        }

    def get_mic_inputs(self):
        """Nombres de los micrófonos configurados en Ajustes > Audio."""
        try:
            data = self._send("GetSpecialInputs")
        except Exception:
            return []

        return [
            value for key, value in data.items()
            if key.startswith("mic") and value
        ]

    def get_audio_setup(self):
        """Datos de OBS que influyen en la calidad de los clips.

        replay_seconds: duración del Replay Buffer (None si no se sabe).
        discord: "separado" si las voces de Discord tienen su propia
        fuente, "no" si no se encuentra ninguna.
        """
        replay_seconds = None
        try:
            data = self._send(
                "GetOutputSettings", {"outputName": "Replay Buffer"}
            )
            settings = data.get("outputSettings") or {}
            value = settings.get("max_time_sec")
            if value:
                replay_seconds = int(value)
        except Exception:
            pass

        discord = "no"
        try:
            inputs = self._send("GetInputList").get("inputs") or []
        except Exception:
            inputs = []

        for item in inputs:
            name = item.get("inputName") or ""
            if "discord" in name.lower():
                discord = "separado"
                break
            if item.get("inputKind") == "wasapi_process_output_capture":
                try:
                    settings = self._send(
                        "GetInputSettings", {"inputName": name}
                    ).get("inputSettings") or {}
                except Exception:
                    continue
                if "discord" in str(settings.get("window", "")).lower():
                    discord = "separado"
                    break

        return {"replay_seconds": replay_seconds, "discord": discord}

    def event_thread_alive(self):
        events = self._events
        worker = getattr(events, "worker", None) if events else None
        return bool(worker and worker.is_alive())

    # ------------------------------------------------------------------
    # Posición de la cámara
    # ------------------------------------------------------------------

    def get_camera_rect(self):
        """Buscar la cámara en la escena actual.

        Devuelve (x, y, ancho, alto) como fracciones del lienzo (0..1)
        y el nombre de la fuente, o None si no se encuentra.
        """
        video = self._send("GetVideoSettings")
        canvas_w = float(video.get("baseWidth") or 1920)
        canvas_h = float(video.get("baseHeight") or 1080)

        scene = self._send("GetCurrentProgramScene")
        scene_name = (
            scene.get("currentProgramSceneName")
            or scene.get("sceneName")
        )

        found = self._find_camera(scene_name, is_group=False, depth=0)

        if not found:
            return None

        (x, y, w, h), name = found

        # Recortar a lo que se ve dentro del lienzo.
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(canvas_w, x + w), min(canvas_h, y + h)

        if x1 - x0 < 8 or y1 - y0 < 8:
            return None

        return (
            (
                x0 / canvas_w,
                y0 / canvas_h,
                (x1 - x0) / canvas_w,
                (y1 - y0) / canvas_h,
            ),
            name,
        )

    def _scene_items(self, name, is_group):
        request = "GetGroupSceneItemList" if is_group else "GetSceneItemList"
        return self._send(request, {"sceneName": name}).get("sceneItems", [])

    def _find_camera(self, scene_name, is_group, depth):
        """Devolver ((x, y, w, h), nombre) en coordenadas de esta escena."""
        if not scene_name or depth > 3:
            return None

        items = self._scene_items(scene_name, is_group)

        # Las fuentes de arriba en OBS tienen el índice más alto.
        items = sorted(
            items, key=lambda item: item.get("sceneItemIndex", 0), reverse=True
        )

        for item in items:
            if not item.get("sceneItemEnabled", True):
                continue

            name = item.get("sourceName") or ""
            kind = item.get("inputKind") or ""
            transform = item.get("sceneItemTransform") or {}

            is_camera = kind in CAMERA_INPUT_KINDS or (
                kind and any(hint in name.lower() for hint in CAMERA_NAME_HINTS)
            )

            if is_camera:
                return self._item_rect(transform), name

            nested_group = bool(item.get("isGroup"))
            nested_scene = item.get("sourceType") == "OBS_SOURCE_TYPE_SCENE"

            if nested_group or nested_scene:
                inner = self._find_camera(name, nested_group, depth + 1)

                if inner:
                    rect, camera_name = inner
                    return self._map_child(rect, transform), camera_name

        return None

    @staticmethod
    def _item_rect(transform):
        """Rectángulo que ocupa una fuente en su escena (sin rotación)."""
        alignment = int(transform.get("alignment", 5))
        bounds_type = transform.get("boundsType", "OBS_BOUNDS_NONE")

        if bounds_type and bounds_type != "OBS_BOUNDS_NONE":
            w = float(transform.get("boundsWidth") or 0)
            h = float(transform.get("boundsHeight") or 0)
        else:
            w = float(transform.get("width") or 0)
            h = float(transform.get("height") or 0)

        # Una fuente volteada (por ejemplo, la webcam en espejo) tiene
        # escala negativa: OBS la dibuja hacia el otro lado del punto
        # de anclaje, así que el rectángulo se desplaza su propio tamaño.
        scale_x = float(transform.get("scaleX") or 1)
        scale_y = float(transform.get("scaleY") or 1)
        flip_x = scale_x < 0 or w < 0
        flip_y = scale_y < 0 or h < 0
        w, h = abs(w), abs(h)

        x = _aligned_origin(
            float(transform.get("positionX") or 0), w, alignment,
            ALIGN_LEFT, ALIGN_RIGHT
        )
        y = _aligned_origin(
            float(transform.get("positionY") or 0), h, alignment,
            ALIGN_TOP, ALIGN_BOTTOM
        )
        if flip_x:
            x -= w
        if flip_y:
            y -= h

        return x, y, w, h

    def _map_child(self, rect, parent_transform):
        """Pasar un rectángulo de una escena anidada a la escena padre."""
        x, y, w, h = rect

        crop_left = float(parent_transform.get("cropLeft") or 0)
        crop_top = float(parent_transform.get("cropTop") or 0)
        scale_x = abs(float(parent_transform.get("scaleX") or 1))
        scale_y = abs(float(parent_transform.get("scaleY") or 1))

        px, py, _, _ = self._item_rect(parent_transform)

        return (
            px + (x - crop_left) * scale_x,
            py + (y - crop_top) * scale_y,
            w * scale_x,
            h * scale_y,
        )

    def start_replay_buffer(self):
        self._send("StartReplayBuffer")

    def save_replay_buffer(self):
        self._send("SaveReplayBuffer")

    def get_last_replay_path(self):
        return self._send("GetLastReplayBufferReplay").get(
            "savedReplayPath", ""
        )
