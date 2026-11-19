
"""Puente entre OBS y la interfaz Qt.

Todas las peticiones a OBS se ejecutan en un único hilo de trabajo,
así la interfaz nunca se congela si OBS tarda en responder. Los
resultados vuelven a la interfaz mediante señales de Qt, que se
entregan en el hilo principal.
"""

import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Signal

from src.infrastructure.obs.obs_gateway import ObsGateway


RECORD_STOPPED = "OBS_WEBSOCKET_OUTPUT_STOPPED"
RECORD_STARTED = "OBS_WEBSOCKET_OUTPUT_STARTED"

STATUS_INTERVAL_MS = 2000
RECONNECT_INTERVAL_MS = 10000
# Si OBS no envía el evento de repetición guardada, se pide
# la ruta del último archivo pasado este tiempo.
REPLAY_EVENT_GRACE_SECONDS = 8


class ObsController(QObject):

    # (conectado, mensaje para el usuario)
    connection_changed = Signal(bool, str)
    # dict con recording, record_ms, replay_active, replay_available
    status_changed = Signal(dict)
    # Ruta del archivo que acaba de guardar el Replay Buffer.
    replay_saved = Signal(str)
    # (ruta de la grabación, hora estimada de inicio)
    recording_finished = Signal(str, float)
    # (segundos desde el inicio, hora estimada de inicio)
    marker_captured = Signal(float, float)
    # Mensaje de error para mostrar en la interfaz.
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="obs"
        )
        self._gateway = None
        self._settings = None
        self._connecting = False
        self._closing = False
        # Tras desconectar a mano no se reintenta solo.
        self._manual_disconnect = False

        self.connected = False
        self.status = {}

        # Último instante en que llegó un evento de repetición.
        self._last_replay_event = 0.0
        # Estimación de la hora de inicio de la grabación actual.
        self._record_started_at = None

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(STATUS_INTERVAL_MS)
        self._status_timer.timeout.connect(self.refresh_status)

        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setInterval(RECONNECT_INTERVAL_MS)
        self._reconnect_timer.timeout.connect(
            lambda: self.connect_to_obs(self._settings, silent=True)
        )

        # Las señales emitidas desde otros hilos se entregan aquí,
        # en el hilo principal, de forma segura.
        self.connection_changed.connect(self.handle_connection_changed)
        self.status_changed.connect(self.handle_status_changed)

    # ------------------------------------------------------------------
    # Conexión
    # ------------------------------------------------------------------

    def connect_to_obs(self, settings, silent=False):
        if settings is None or self._connecting or self._closing:
            return

        self._settings = settings

        if not silent:
            self._manual_disconnect = False
        elif self._manual_disconnect:
            return

        if self.connected:
            self._submit(self._disconnect_job)

        self._connecting = True
        self._submit(self._connect_job, settings, silent)

    def disconnect_from_obs(self):
        self._manual_disconnect = True
        self._reconnect_timer.stop()
        self._status_timer.stop()
        self._submit(self._disconnect_job)
        self.connection_changed.emit(False, "Desconectado de OBS.")

    def set_auto_reconnect(self, enabled):
        if enabled and not self.connected:
            self._reconnect_timer.start()
        else:
            self._reconnect_timer.stop()

    def shutdown(self):
        """Cerrar la conexión al salir de la aplicación."""
        self._closing = True
        self._status_timer.stop()
        self._reconnect_timer.stop()

        gateway = self._gateway
        self._gateway = None

        if gateway is not None:
            self._executor.submit(gateway.disconnect)

        self._executor.shutdown(wait=True, cancel_futures=True)

    def _connect_job(self, settings, silent):
        gateway = ObsGateway(
            settings.obs_host,
            settings.obs_port,
            settings.obs_password
        )

        try:
            version = gateway.connect(
                on_replay_saved=self._on_replay_saved_event,
                on_record_state=self._on_record_state_event,
                on_exit=self._on_obs_exit,
            )
        except Exception as error:
            self._connecting = False
            message = self._describe_connection_error(error)

            if not silent:
                self.error.emit(message)

            self.connection_changed.emit(False, message)
            return

        self._gateway = gateway
        self._connecting = False

        self.connection_changed.emit(
            True,
            f"Conectado a OBS {version['obs']} "
            f"(WebSocket {version['websocket']})"
        )

        # Leer el estado inicial antes de que llegue el temporizador.
        self._status_job()

    def _disconnect_job(self):
        gateway = self._gateway
        self._gateway = None

        if gateway is not None:
            gateway.disconnect()

    @staticmethod
    def _describe_connection_error(error):
        text = str(error) or type(error).__name__

        if isinstance(error, (ConnectionRefusedError, TimeoutError)):
            return (
                "No se pudo conectar con OBS. Comprueba que OBS está "
                "abierto y que el servidor WebSocket está activado "
                "(Herramientas > Ajustes del servidor WebSocket)."
            )

        if "auth" in text.lower() or "4009" in text:
            return "OBS rechazó la contraseña del servidor WebSocket."

        return f"No se pudo conectar con OBS: {text}"

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------

    def refresh_status(self):
        if self.connected:
            self._submit(self._status_job)

    def _status_job(self):
        gateway = self._gateway

        if gateway is None:
            return

        try:
            status = gateway.get_status()
        except Exception:
            # OBS se cerró o se perdió la conexión.
            self._disconnect_job()
            self.connection_changed.emit(
                False, "Se perdió la conexión con OBS."
            )
            return

        if status["recording"] and status["record_ms"] > 0:
            # Mientras se graba, inicio = ahora - tiempo grabado.
            self._record_started_at = (
                time.time() - status["record_ms"] / 1000
            )

        self.status_changed.emit(status)

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------

    def save_clip_now(self):
        """Guardar los últimos segundos del Replay Buffer."""
        if not self._require_connection():
            return

        self._submit(self._save_replay_job)

    def _save_replay_job(self):
        gateway = self._gateway

        if gateway is None:
            return

        try:
            status = gateway.get_status()

            if not status["replay_available"]:
                self.error.emit(
                    "El Replay Buffer no está habilitado en OBS. "
                    "Actívalo en Ajustes > Salida > Búfer de repetición."
                )
                return

            if not status["replay_active"]:
                self.error.emit(
                    "El Replay Buffer está detenido. Pulsa "
                    "\"Iniciar búfer de repetición\" en OBS "
                    "(o desde Jorzon Clips) y vuelve a intentarlo."
                )
                return

            requested_at = time.time()
            gateway.save_replay_buffer()

        except Exception as error:
            self.error.emit(f"OBS no pudo guardar el clip: {error}")
            return

        # Normalmente llega el evento ReplayBufferSaved con la ruta.
        # Si no llega, se pregunta directamente a OBS.
        deadline = requested_at + REPLAY_EVENT_GRACE_SECONDS

        while time.time() < deadline and not self._closing:
            if self._last_replay_event >= requested_at:
                return
            time.sleep(0.25)

        if self._closing or self._gateway is None:
            return

        try:
            path = self._gateway.get_last_replay_path()
        except Exception:
            path = ""

        if path:
            self.replay_saved.emit(path)

    def start_replay_buffer(self):
        if not self._require_connection():
            return

        def job():
            try:
                self._gateway.start_replay_buffer()
            except Exception as error:
                self.error.emit(
                    "No se pudo iniciar el Replay Buffer. Comprueba "
                    "que está habilitado en Ajustes > Salida. "
                    f"({error})"
                )
                return

            self._status_job()

        self._submit(job)

    def add_marker(self):
        """Marcar el momento actual de la grabación en curso."""
        if not self._require_connection():
            return

        def job():
            try:
                status = self._gateway.get_status()
            except Exception as error:
                self.error.emit(f"No se pudo leer OBS: {error}")
                return

            if not status["recording"]:
                self.error.emit(
                    "OBS no está grabando. Los marcadores se "
                    "guardan sobre la grabación en curso."
                )
                return

            offset = status["record_ms"] / 1000
            started_at = time.time() - offset
            self._record_started_at = started_at

            self.marker_captured.emit(offset, started_at)

        self._submit(job)

    # ------------------------------------------------------------------
    # Eventos de OBS (llegan desde el hilo de eventos)
    # ------------------------------------------------------------------

    def _on_replay_saved_event(self, path):
        self._last_replay_event = time.time()

        if path:
            self.replay_saved.emit(path)

    def _on_record_state_event(self, state, path):
        if state == RECORD_STARTED:
            self._record_started_at = time.time()

        elif state == RECORD_STOPPED and path:
            started_at = self._record_started_at or 0.0
            self._record_started_at = None
            self.recording_finished.emit(path, started_at)

    def _on_obs_exit(self):
        self._submit(self._disconnect_job)
        self.connection_changed.emit(False, "OBS se ha cerrado.")

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def _require_connection(self):
        if self.connected:
            return True

        self.error.emit(
            "Jorzon Clips no está conectado a OBS. Conéctalo "
            "desde Configuración."
        )
        return False

    def _submit(self, function, *args):
        if self._closing:
            return None

        try:
            return self._executor.submit(function, *args)
        except RuntimeError:
            # El ejecutor ya se cerró.
            return None

    def _set_connected(self, connected, message):
        self.connected = connected
        if not connected:
            self.status = {}

    def handle_connection_changed(self, connected, message):
        """Llamado en el hilo principal al cambiar la conexión."""
        self._set_connected(connected, message)

        if connected:
            self._status_timer.start()
            self._reconnect_timer.stop()
        else:
            self._status_timer.stop()

            if (
                self._settings
                and self._settings.obs_auto_connect
                and not self._manual_disconnect
                and not self._closing
            ):
                self._reconnect_timer.start()

    def handle_status_changed(self, status):
        self.status = status
