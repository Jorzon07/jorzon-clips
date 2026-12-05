
"""Puente entre OBS y la interfaz Qt.

Todas las peticiones a OBS se ejecutan en un único hilo de trabajo,
así la interfaz nunca se congela si OBS tarda en responder. Los
resultados vuelven a la interfaz mediante señales de Qt, que se
entregan en el hilo principal.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Signal

from src.domain.services.highlight_detector import (
    AudioHighlightDetector,
    DetectorConfig,
    multiplier_to_db,
)
from src.infrastructure.app_logging import get_logger
from src.infrastructure.obs.obs_gateway import ObsGateway


log = get_logger("obs_controller")


RECORD_STOPPED = "OBS_WEBSOCKET_OUTPUT_STOPPED"
RECORD_STARTED = "OBS_WEBSOCKET_OUTPUT_STARTED"

STATUS_INTERVAL_MS = 2000
RECONNECT_INTERVAL_MS = 10000
# Si OBS no envía el evento de repetición guardada, se pide
# la ruta del último archivo pasado este tiempo.
REPLAY_EVENT_GRACE_SECONDS = 8
# Espera tras el momento antes de guardar, para incluir la reacción.
AUTO_POST_ROLL_SECONDS = 3
# Un guardado automático y su evento se emparejan dentro de este margen.
AUTO_MATCH_SECONDS = 15
# No reintentar arrancar el Replay Buffer más a menudo que esto.
AUTO_REPLAY_RETRY_SECONDS = 60
# Si OBS deja de enviar niveles de audio durante este tiempo, se
# reconecta: significa que el canal de eventos se ha cortado.
METERS_WATCHDOG_SECONDS = 20
# Cada cuánto se escribe en el registro un resumen del audio.
STATS_LOG_SECONDS = 60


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
    # Clip guardado automáticamente: (ruta, datos del momento).
    auto_replay_saved = Signal(str, dict)
    # El detector oyó un momento (datos del momento).
    highlight_detected = Signal(dict)
    # Posición de la cámara: (x, y, w, h) en fracciones o None, y nombre.
    camera_detected = Signal(object, str)
    # Ajustes de OBS que afectan a los clips (ver ObsGateway.get_audio_setup).
    audio_setup = Signal(dict)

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

        # Clips automáticos.
        self._auto_enabled = False
        self._detector = None
        self._detector_lock = threading.Lock()
        self._mic_inputs = []
        self._pending_auto = None
        self._last_auto_replay_start = 0.0
        self._last_meter_at = 0.0
        self._connected_at = 0.0
        self._meters_seen = False
        self._last_stats_log = 0.0
        self._last_no_meters_retry = 0.0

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
                on_volume_meters=self._on_volume_meters,
            )
        except Exception as error:
            self._connecting = False
            message = self._describe_connection_error(error)
            if not silent:
                log.warning("No se pudo conectar a OBS: %s", error)

            if not silent:
                self.error.emit(message)

            self.connection_changed.emit(False, message)
            return

        self._gateway = gateway
        self._connecting = False
        self._connected_at = time.time()
        self._last_meter_at = time.time()
        self._meters_seen = False
        log.info("Conectado a OBS %s", version)

        self._mic_inputs = gateway.get_mic_inputs()

        try:
            setup = gateway.get_audio_setup()
        except Exception:
            log.exception("No se pudo leer la configuración de audio de OBS")
        else:
            log.info(
                "Replay Buffer: %s s · Discord: %s",
                setup["replay_seconds"], setup["discord"],
            )
            self.audio_setup.emit(setup)

        with self._detector_lock:
            if self._detector is not None:
                self._detector.mic_inputs = set(self._mic_inputs)
                self._detector.reset()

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
        except Exception as error:
            # OBS se cerró o se perdió la conexión.
            log.warning("Se perdió la conexión con OBS: %s", error)
            self._disconnect_job()
            self.connection_changed.emit(
                False, "Se perdió la conexión con OBS."
            )
            return

        stats = None
        with self._detector_lock:
            detector = self._detector
            status["audio"] = detector.snapshot() if detector else {}
            if detector and time.time() - self._last_stats_log >= STATS_LOG_SECONDS:
                stats = detector.pop_stats()
                relax = detector.relax_db()

        status["meters_ok"] = (
            self._meters_seen
            and time.time() - self._last_meter_at < METERS_WATCHDOG_SECONDS
        )

        if stats is not None:
            # Resumen por minuto: si no salen clips, aquí se ve por qué
            # (el audio no llega, o nunca supera el umbral).
            self._last_stats_log = time.time()
            if stats:
                log.info(
                    "Audio último minuto%s: %s",
                    f" (umbral rebajado {relax:.1f} dB)" if relax else "",
                    "; ".join(
                        f"{name} máx {peak} dB, habitual {base} dB, "
                        f"umbral {threshold} dB"
                        for name, (peak, base, threshold, _) in stats.items()
                    ),
                )
            elif self._auto_enabled:
                log.warning("Audio último minuto: OBS no envió niveles de audio")

        status["auto_enabled"] = self._auto_enabled

        # Vigilante: si los niveles de audio no llegan (o dejan de
        # llegar), el canal de eventos está caído aunque las peticiones
        # funcionen: reconectar. Sin niveles nunca vistos, reintentar
        # como mucho cada minuto.
        now = time.time()
        if (
            self._auto_enabled
            and now - self._connected_at > METERS_WATCHDOG_SECONDS
            and now - self._last_meter_at > METERS_WATCHDOG_SECONDS
            and (
                self._meters_seen
                or now - self._last_no_meters_retry > 60
            )
        ):
            self._last_no_meters_retry = now
            log.warning(
                "OBS no envía niveles de audio desde hace %.0f s "
                "(hilo de eventos vivo: %s). Reconectando.",
                now - self._last_meter_at, gateway.event_thread_alive()
            )
            self._disconnect_job()
            self.connection_changed.emit(
                False, "Reconectando con OBS (se cortaron los eventos)…"
            )
            if self._settings is not None:
                self._connect_job(self._settings, True)
            return

        if (
            self._auto_enabled
            and status["replay_available"]
            and not status["replay_active"]
            and time.time() - self._last_auto_replay_start
            > AUTO_REPLAY_RETRY_SECONDS
        ):
            # Los clips automáticos necesitan el Replay Buffer en marcha.
            self._last_auto_replay_start = time.time()
            try:
                gateway.start_replay_buffer()
            except Exception:
                pass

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

        self._wait_for_replay(requested_at)

    def _wait_for_replay(self, requested_at):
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
            self._route_replay(path)

    # ------------------------------------------------------------------
    # Clips automáticos
    # ------------------------------------------------------------------

    def configure_auto(self, settings):
        """Activar o ajustar la detección automática de momentos."""
        ignored = [
            name.strip()
            for name in settings.auto_clip_ignored_inputs.split(",")
            if name.strip()
        ]

        config = DetectorConfig(
            sensitivity=settings.auto_clip_sensitivity,
            cooldown_seconds=float(settings.auto_clip_cooldown_seconds),
        )

        with self._detector_lock:
            self._auto_enabled = bool(settings.auto_clip_enabled)
            self._detector = (
                AudioHighlightDetector(
                    config,
                    mic_inputs=self._mic_inputs,
                    ignored_inputs=ignored,
                )
                if self._auto_enabled
                else None
            )

    def _on_volume_meters(self, inputs):
        """Llega ~20 veces por segundo desde el hilo de eventos."""
        levels = {}

        for item in inputs:
            name = item.get("inputName")
            channels = item.get("inputLevelsMul") or []

            if not name:
                continue

            magnitude = max(
                (channel[0] for channel in channels if channel),
                default=0.0
            )
            levels[name] = multiplier_to_db(magnitude)

        if not levels:
            return

        self._last_meter_at = time.time()
        self._meters_seen = True

        with self._detector_lock:
            detector = self._detector
            if detector is None:
                return
            highlight = detector.feed(time.time(), levels)

        if highlight is None:
            return

        info = {
            "started_at": highlight.started_at,
            "ended_at": highlight.ended_at,
            "audio_score": highlight.score,
            "input_name": highlight.input_name,
            "is_mic": highlight.is_mic,
            "role": highlight.role,
            "peak_excess_db": highlight.peak_excess_db,
        }

        log.info(
            "Momento detectado: %s +%.1f dB (nivel %.1f dB, %.1f s)",
            highlight.input_name, highlight.peak_excess_db,
            highlight.peak_level_db,
            highlight.ended_at - highlight.started_at,
        )
        self.highlight_detected.emit(info)
        self._submit(self._auto_save_job, info)

    def _auto_save_job(self, info):
        # Dejar unos segundos para que el clip incluya la reacción.
        wait_until = info["ended_at"] + AUTO_POST_ROLL_SECONDS

        while time.time() < wait_until and not self._closing:
            time.sleep(0.1)

        gateway = self._gateway

        if gateway is None or self._closing:
            return

        try:
            status = gateway.get_status()

            if not status["replay_active"]:
                log.warning("Momento perdido: el Replay Buffer no está activo")
                self.error.emit(
                    "Se detectó un momento, pero el Replay Buffer de OBS "
                    "no está activo y no se pudo guardar."
                )
                return

            camera = None
            try:
                found = gateway.get_camera_rect()
                camera = list(found[0]) if found else None
            except Exception as error:
                log.info("No se pudo leer la posición de la cámara: %s", error)

            requested_at = time.time()
            self._pending_auto = dict(
                info, requested_at=requested_at, camera_rect=camera
            )
            gateway.save_replay_buffer()
            log.info("Replay Buffer guardado automáticamente")

        except Exception as error:
            self._pending_auto = None
            log.warning("No se pudo guardar el clip automático: %s", error)
            self.error.emit(f"OBS no pudo guardar el clip automático: {error}")
            return

        self._wait_for_replay(requested_at)

    def detect_camera(self):
        """Buscar la cámara en la escena actual de OBS."""
        if not self._require_connection():
            return

        def job():
            try:
                found = self._gateway.get_camera_rect()
            except Exception as error:
                self.error.emit(f"No se pudo leer la escena de OBS: {error}")
                return

            if found:
                rect, name = found
                log.info("Cámara detectada: %s %s", name, rect)
                self.camera_detected.emit(list(rect), name)
            else:
                self.camera_detected.emit(None, "")

        self._submit(job)

    def _route_replay(self, path):
        """Enviar el archivo guardado como clip manual o automático."""
        pending = self._pending_auto

        if (
            pending is not None
            and 0 <= time.time() - pending["requested_at"] <= AUTO_MATCH_SECONDS
        ):
            self._pending_auto = None
            self.auto_replay_saved.emit(path, pending)
            return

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
            self._route_replay(path)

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
