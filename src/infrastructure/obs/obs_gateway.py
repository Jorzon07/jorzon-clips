
"""Acceso a OBS mediante obs-websocket 5 (incluido en OBS 28 o superior).

Esta clase no sabe nada de Qt: abre las conexiones, envía peticiones
y reenvía los eventos de OBS a funciones normales de Python. Los
eventos llegan desde un hilo propio de obsws-python.
"""

import obsws_python as obs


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
            on_replay_buffer_saved,
            on_record_state_changed,
            on_replay_buffer_state_changed,
            on_exit_started,
            on_input_volume_meters,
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

    def start_replay_buffer(self):
        self._send("StartReplayBuffer")

    def save_replay_buffer(self):
        self._send("SaveReplayBuffer")

    def get_last_replay_path(self):
        return self._send("GetLastReplayBufferReplay").get(
            "savedReplayPath", ""
        )
