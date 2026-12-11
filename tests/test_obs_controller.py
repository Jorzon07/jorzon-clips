"""ObsController con una pasarela de OBS falsa (sin red ni hilos).

Los trabajos se ejecutan en el momento en lugar de en el hilo de OBS,
y las señales se recogen en listas.
"""

import time
from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
QtCore = pytest.importorskip("PySide6.QtCore")

from src.application import obs_controller as module  # noqa: E402
from src.application.obs_controller import (  # noqa: E402
    RECORD_STARTED,
    RECORD_STOPPED,
    ObsController,
)


class FakeGateway:
    def __init__(self, host="localhost", port=4455, password=""):
        self.status = {
            "replay_available": True, "replay_active": True,
            "recording": False, "record_ms": 0,
        }
        self.calls = []
        self.fail_status = False
        self.last_replay = ""
        self.callbacks = {}

    def connect(self, **callbacks):
        self.callbacks = callbacks
        return {"obs": "31.0", "websocket": "5.5"}

    def disconnect(self):
        self.calls.append("disconnect")

    def get_mic_inputs(self):
        return ["Mic/Aux"]

    def get_audio_setup(self):
        return {"replay_seconds": 60, "discord": True}

    def get_status(self):
        if self.fail_status:
            raise ConnectionError("OBS cerrado")
        return dict(self.status)

    def save_replay_buffer(self):
        self.calls.append("save")

    def start_replay_buffer(self):
        self.calls.append("start_replay")

    def get_last_replay_path(self):
        return self.last_replay

    def get_camera_rect(self):
        return ((0, 0, 320, 180), "Cámara")

    def event_thread_alive(self):
        return True


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def controller(app, monkeypatch):
    obs = ObsController()
    # Ejecutar los trabajos ya, sin el hilo de OBS.
    obs._submit = lambda function, *args: function(*args)
    obs.events = {}
    for name in ("connection_changed", "status_changed", "replay_saved",
                 "recording_finished", "marker_captured", "error",
                 "auto_replay_saved", "audio_setup", "camera_detected"):
        bucket = obs.events.setdefault(name, [])
        getattr(obs, name).connect(lambda *args, b=bucket: b.append(args))
    yield obs
    obs.shutdown()
    # Borrar el objeto de Qt (y sus temporizadores) ahora y no al salir
    # de Python: en Windows, destruirlos con la app ya cerrada la rompe.
    obs.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def _settings(**overrides):
    values = dict(obs_host="localhost", obs_port=4455, obs_password="x",
                  obs_auto_connect=True)
    values.update(overrides)
    return SimpleNamespace(**values)


def _connect(controller, monkeypatch, gateway=None):
    gateway = gateway or FakeGateway()
    monkeypatch.setattr(module, "ObsGateway", lambda *a: gateway)
    # Como connect_to_obs, pero sin el hilo de OBS.
    controller._settings = _settings()
    controller._connect_job(controller._settings, False)
    return gateway


# --- Conexión ---------------------------------------------------------------

@pytest.mark.parametrize("error, text", [
    (ConnectionRefusedError(), "servidor WebSocket está activado"),
    (TimeoutError(), "servidor WebSocket está activado"),
    (RuntimeError("authentication failed 4009"), "rechazó la contraseña"),
    (RuntimeError("otra cosa"), "No se pudo conectar con OBS: otra cosa"),
])
def test_mensajes_de_error_de_conexion(error, text):
    assert text in ObsController._describe_connection_error(error)


@pytest.mark.parametrize("silent", [False, True])
def test_fallo_al_conectar(controller, monkeypatch, silent):
    class Refused(FakeGateway):
        def connect(self, **callbacks):
            raise ConnectionRefusedError()

    monkeypatch.setattr(module, "ObsGateway", Refused)
    controller._settings = _settings()
    controller._connect_job(controller._settings, silent)

    assert controller.events["connection_changed"][-1][0] is False
    assert not controller.connected
    # Al reintentar en silencio no se molesta con ventanas de error.
    assert bool(controller.events["error"]) is not silent
    # Con «Conectar automáticamente» se vuelve a intentar solo.
    assert controller._reconnect_timer.isActive()


def test_conectar_lee_audio_y_estado(controller, monkeypatch):
    _connect(controller, monkeypatch)

    assert controller.connected
    connected, message = controller.events["connection_changed"][-1]
    assert connected and "OBS 31.0" in message
    assert controller.events["audio_setup"] == [({"replay_seconds": 60, "discord": True},)]
    assert controller.events["status_changed"]
    assert controller._mic_inputs == ["Mic/Aux"]
    assert controller._status_timer.isActive()
    assert not controller._reconnect_timer.isActive()


def test_desconectar_a_mano_no_reintenta(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    controller.disconnect_from_obs()

    assert "disconnect" in gateway.calls
    assert not controller.connected
    assert not controller._reconnect_timer.isActive()
    # Un reintento automático tampoco vuelve a conectar.
    controller.connect_to_obs(_settings(), silent=True)
    assert not controller.connected


def test_se_pierde_la_conexion(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.fail_status = True

    controller._status_job()

    assert "disconnect" in gateway.calls
    assert controller.events["connection_changed"][-1] == (
        False, "Se perdió la conexión con OBS."
    )
    assert controller._reconnect_timer.isActive()


def test_obs_se_cierra(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.callbacks["on_exit"]()
    assert controller.events["connection_changed"][-1] == (False, "OBS se ha cerrado.")
    assert "disconnect" in gateway.calls


# --- Estado ----------------------------------------------------------------

def test_clips_automaticos_encienden_el_replay_buffer(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.status["replay_active"] = False
    controller._auto_enabled = True
    controller._last_meter_at = time.time()
    controller._last_auto_replay_start = 0.0

    controller._status_job()
    assert "start_replay" in gateway.calls

    # No se insiste en cada consulta: como mucho una vez por minuto.
    gateway.calls.clear()
    controller._status_job()
    assert "start_replay" not in gateway.calls


def test_sin_niveles_de_audio_reconecta(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    controller._auto_enabled = True
    controller._meters_seen = True
    long_ago = time.time() - module.METERS_WATCHDOG_SECONDS - 5
    controller._connected_at = long_ago
    controller._last_meter_at = long_ago

    controller._status_job()

    assert "disconnect" in gateway.calls
    messages = [m for _, m in controller.events["connection_changed"]]
    assert any("se cortaron los eventos" in m for m in messages)
    # Y se vuelve a conectar enseguida.
    assert controller.events["connection_changed"][-1][0] is True


def test_estado_calcula_el_inicio_de_la_grabacion(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.status.update(recording=True, record_ms=60_000)
    controller._status_job()
    assert abs(controller._record_started_at - (time.time() - 60)) < 2


# --- Clip ahora ------------------------------------------------------------

def test_clip_ahora_sin_conexion(controller):
    controller.save_clip_now()
    assert "no está conectado a OBS" in controller.events["error"][-1][0]


@pytest.mark.parametrize("status, text", [
    ({"replay_available": False}, "no está habilitado"),
    ({"replay_active": False}, "está detenido"),
])
def test_clip_ahora_con_replay_buffer_apagado(controller, monkeypatch, status, text):
    gateway = _connect(controller, monkeypatch)
    gateway.status.update(status)
    controller.save_clip_now()
    assert text in controller.events["error"][-1][0]
    assert "save" not in gateway.calls


def test_clip_ahora_llega_por_el_evento(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)

    def save():
        gateway.calls.append("save")
        gateway.callbacks["on_replay_saved"]("C:/clips/replay.mkv")

    gateway.save_replay_buffer = save
    controller.save_clip_now()
    assert controller.events["replay_saved"] == [("C:/clips/replay.mkv",)]


def test_clip_ahora_sin_evento_pregunta_a_obs(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.last_replay = "C:/clips/replay2.mkv"
    monkeypatch.setattr(module, "REPLAY_EVENT_GRACE_SECONDS", 0.3)
    controller.save_clip_now()
    assert controller.events["replay_saved"] == [("C:/clips/replay2.mkv",)]


def test_clip_automatico_va_por_su_senal(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    monkeypatch.setattr(module, "AUTO_POST_ROLL_SECONDS", 0)

    def save():
        gateway.calls.append("save")
        gateway.callbacks["on_replay_saved"]("C:/clips/auto.mkv")

    gateway.save_replay_buffer = save
    controller._auto_save_job({"ended_at": time.time(), "input": "Mic/Aux"})

    (path, info), = controller.events["auto_replay_saved"]
    assert path == "C:/clips/auto.mkv"
    assert info["camera_rect"] == [0, 0, 320, 180]
    assert not controller.events["replay_saved"]


def test_clip_automatico_con_replay_buffer_apagado(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    monkeypatch.setattr(module, "AUTO_POST_ROLL_SECONDS", 0)
    gateway.status["replay_active"] = False
    controller._auto_save_job({"ended_at": time.time()})
    assert "Replay Buffer de OBS no está activo" in controller.events["error"][-1][0]
    assert "save" not in gateway.calls


# --- Grabación y marcadores ------------------------------------------------

def test_fin_de_la_grabacion(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    gateway.callbacks["on_record_state"](RECORD_STARTED, "")
    before = controller._record_started_at
    gateway.callbacks["on_record_state"](RECORD_STOPPED, "C:/directo.mkv")

    assert controller.events["recording_finished"] == [("C:/directo.mkv", before)]
    assert controller._record_started_at is None


def test_marcador_solo_mientras_se_graba(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)
    controller.add_marker()
    assert "no está grabando" in controller.events["error"][-1][0]

    gateway.status.update(recording=True, record_ms=90_500)
    controller.add_marker()
    (offset, started_at), = controller.events["marker_captured"]
    assert offset == 90.5
    assert abs(started_at - (time.time() - 90.5)) < 2


def test_detectar_camara(controller, monkeypatch):
    _connect(controller, monkeypatch)
    controller.detect_camera()
    assert controller.events["camera_detected"] == [([0, 0, 320, 180], "Cámara")]


def test_iniciar_replay_buffer_falla(controller, monkeypatch):
    gateway = _connect(controller, monkeypatch)

    def broken():
        raise RuntimeError("no habilitado")

    gateway.start_replay_buffer = broken
    controller.start_replay_buffer()
    assert "No se pudo iniciar el Replay Buffer" in controller.events["error"][-1][0]
