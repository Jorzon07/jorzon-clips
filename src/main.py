
import sys
import threading
from src.application.recording_service import RecordingService

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
)

from src.infrastructure.media.clip_service import ClipService
from src.application.clip_library_service import ClipLibraryService
from src.application.obs_controller import ObsController
from src.application.clip_analysis_worker import ClipAnalysisWorker
from src.application.cleanup_service import CleanupService
from src.application.vod_analysis_worker import VodAnalysisWorker
from src.application.long_video_worker import LongVideoWorker
from src.infrastructure.database.youtube_repository import YoutubeRepository
from src.infrastructure.database.taste_repository import TasteRepository
from src.infrastructure.database.vod_repository import (
    VodRepository,
)
from src.infrastructure.ai.transcriber import Transcriber
from src.infrastructure.database.auto_clip_repository import (
    AutoClipRepository
)
from src.presentation.pages.auto_clips_page import AutoClipsPage
from src.infrastructure.app_logging import get_logger, setup_logging
from src.infrastructure.config.settings_store import SettingsStore
from src.infrastructure.database.marker_repository import MarkerRepository
from src.presentation.hotkeys.global_hotkeys import GlobalHotkeys
from src.presentation.pages.settings_page import SettingsPage
from src.presentation.window.auto_clips import AutoClipsMixin
from src.presentation.window.editor import EditorMixin
from src.presentation.window.geometry import WindowGeometryMixin
from src.presentation.window.home import HomeMixin
from src.presentation.window.library import LibraryMixin
from src.presentation.window.live import LiveObsMixin
from src.presentation.window.style import STYLE
from src.presentation.window.youtube import YoutubeMixin
from src.presentation.window.jobs import JobsMixin
from src.presentation.widgets.backdrop import Backdrop
from src.presentation.window.constants import (
    APP_NAME,
    PAGE_AUTO,
    PAGE_CLIPS,
    PAGE_EDITOR,
    PAGE_HOME,
    PAGE_RECORDINGS,
    PAGE_SETTINGS,
)

log = get_logger("app")


class JorzonClips(
    HomeMixin,
    LibraryMixin,
    EditorMixin,
    LiveObsMixin,
    AutoClipsMixin,
    YoutubeMixin,
    JobsMixin,
    WindowGeometryMixin,
    QMainWindow,
):
    """Ventana principal. Cada área vive en src/presentation/window/."""

    def __init__(self):
        super().__init__()

        self.recording_service = RecordingService()
        self.recordings = self.recording_service.get_all_recordings()

        self.clip_service = ClipService()
        self.clip_library_service = ClipLibraryService()

        self.current_recording = None
        self.export_worker = None
        self.import_worker = None
        self.pending_clip_source = None

        self.clips = self.clip_library_service.get_all_clips()

        # Configuración, marcadores y conexión con OBS.
        self.settings_store = SettingsStore()
        self.settings = self.settings_store.load()
        self.marker_repository = MarkerRepository()
        self.current_markers = []
        self.obs_controller = ObsController(self)
        self.hotkeys = GlobalHotkeys(QApplication.instance(), self)

        # Clips automáticos y su análisis con Whisper.
        self.auto_clip_repository = AutoClipRepository()
        self.cleanup_service = CleanupService()
        self.auto_clips = []
        # Un solo modelo de Whisper para los clips y el directo completo.
        self._transcribers = {}
        self._transcribers_lock = threading.Lock()
        self.analysis_worker = ClipAnalysisWorker(self.get_transcriber, self)
        self.vod_worker = VodAnalysisWorker(self.get_transcriber, self)
        self.vod_repository = VodRepository()
        # Vídeo largo para YouTube (usa el mismo Whisper).
        self.youtube_worker = LongVideoWorker(self.get_transcriber, self)
        self.youtube_repository = YoutubeRepository()
        # Respuesta a «¿crear el vídeo de YouTube?» de cada directo
        # cuyo análisis de Shorts aún no ha terminado.
        self.youtube_decisions = {}
        # Directos cuya pregunta sigue abierta, y el resultado del análisis
        # de Shorts si terminó antes de que respondieras.
        self.youtube_asking = set()
        self.youtube_vod_results = {}
        self.taste_repository = TasteRepository()
        self.analysis_device = ""
        # Recorte a aplicar cuando el vídeo termine de cargar.
        self.pending_trim = None

        self.setWindowTitle(APP_NAME)
        # El tamaño y la posición se ajustan a la pantalla en
        # place_on_screen(), antes de mostrar la ventana.
        self.resize(1250, 780)
        self.setMinimumSize(800, 560)
        self.setStyleSheet(STYLE)

        self.timeline_thumbnail_workers = set()
        self.timeline_thumbnail_request = None

        self.timeline_thumbnail_timer = QTimer(self)
        self.timeline_thumbnail_timer.setSingleShot(True)
        self.timeline_thumbnail_timer.setInterval(350)

        self.timeline_thumbnail_timer.timeout.connect(
            self.request_timeline_thumbnails
        )

        self.timeline_thumbnail_generation = 0

        self.active_video_fps = 30.0

        self.setup_ui()
        self.setup_jobs()
        # Lo que pausaste sigue en pausa (antes de retomar nada).
        self.restore_paused_jobs()
        self.setup_obs()
        self.setup_youtube()
        self.update_work_eta()

    def setup_ui(self):

        central = Backdrop()
        central.setObjectName("central")

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Barra lateral de iconos.
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(78)

        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 20, 0, 18)
        side_layout.setSpacing(10)
        center = Qt.AlignmentFlag.AlignHCenter

        logo = QLabel("J")
        logo.setObjectName("logo")
        logo.setFixedSize(42, 42)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setToolTip(f"{APP_NAME} · v0.1.0")
        side_layout.addWidget(logo, 0, center)
        side_layout.addSpacing(18)

        self.pages = QStackedWidget()

        navigation = [
            ("⌂", "Inicio", PAGE_HOME),
            ("✦", "Clips automáticos", PAGE_AUTO),
            ("▶", "Mis clips y Shorts", PAGE_CLIPS),
            ("◉", "Grabaciones", PAGE_RECORDINGS),
            ("✂", "Editor", PAGE_EDITOR),
            ("⚙", "Configuración", PAGE_SETTINGS),
        ]

        self.nav_buttons = []

        for icon, name, index in navigation:

            button = QPushButton(icon)
            button.setObjectName("nav")
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("page_index", index)
            button.clicked.connect(
                lambda checked=False, i=index: self.navigate(i)
            )

            side_layout.addWidget(button, 0, center)
            self.nav_buttons.append(button)

            if index == PAGE_AUTO:
                # Número de clips por revisar, encima del icono.
                self.review_badge = QLabel("", button)
                self.review_badge.setObjectName("badge")
                self.review_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.review_badge.setFixedSize(16, 16)
                self.review_badge.move(28, 2)
                self.review_badge.hide()

        side_layout.addStretch()

        # Controles en vivo de OBS
        self.replay_button = QPushButton("⏺")
        self.replay_button.setObjectName("round")
        self.replay_button.setToolTip("Iniciar Replay Buffer en OBS")
        self.replay_button.clicked.connect(
            self.obs_controller.start_replay_buffer
        )
        self.replay_button.hide()

        self.marker_button = QPushButton("⚑")
        self.marker_button.setObjectName("round")
        self.marker_button.setToolTip(
            "Añadir marcador: marca este momento de la grabación en curso"
        )
        self.marker_button.clicked.connect(self.obs_add_marker)

        self.clip_now_button = QPushButton("CLIP")
        self.clip_now_button.setObjectName("clip_now")
        self.clip_now_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clip_now_button.setToolTip(
            "Clip ahora: guarda los últimos segundos del Replay Buffer de OBS"
        )
        self.clip_now_button.clicked.connect(self.obs_save_clip_now)

        self.obs_status_label = QLabel("● OBS")
        self.obs_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.obs_status_label.setStyleSheet(
            "color: #FFB347; font-size: 11px; font-weight: bold;"
        )
        self.obs_status_label.setToolTip("OBS no conectado")

        # El detalle (grabando, Replay Buffer…) va en el tooltip.
        self.obs_detail_label = QLabel("")
        self.obs_detail_label.hide()

        side_layout.addWidget(self.replay_button, 0, center)
        side_layout.addWidget(self.marker_button, 0, center)
        side_layout.addSpacing(4)
        side_layout.addWidget(self.clip_now_button, 0, center)
        side_layout.addWidget(self.obs_status_label, 0, center)

        # Main pages
        self.pages.addWidget(self.create_dashboard())
        self.pages.addWidget(self.create_recordings_page())
        self.pages.addWidget(self.create_clips_page())
        self.pages.addWidget(self.create_editor_page())
        self.settings_page = SettingsPage(self.settings)
        self.pages.addWidget(self.settings_page)

        self.auto_clips_page = AutoClipsPage()
        self.pages.addWidget(self.auto_clips_page)

        root.addWidget(sidebar)
        root.addWidget(self.pages, 1)

        self.setCentralWidget(central)

        self.navigate(PAGE_HOME)

        self.refresh_recordings()

        self.refresh_clips()


    


    


 


    def update_review_badge(self, count):
        if not hasattr(self, "review_badge"):
            return
        self.review_badge.setText(str(count) if count < 100 else "99")
        self.review_badge.setVisible(count > 0)

    def navigate(self, index):

        self.pages.setCurrentIndex(index)

        for button in self.nav_buttons:
            button.setChecked(button.property("page_index") == index)

    
   


    


    


    def closeEvent(self, event):
        # Detener una exportación en curso para no dejar FFmpeg
        # funcionando ni destruir el hilo mientras trabaja.
        if self.export_worker and self.export_worker.isRunning():
            answer = QMessageBox.question(
                self,
                "Exportación en curso",
                "Se está exportando un clip. ¿Cancelar la "
                "exportación y salir?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
            )

            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

            # Evitar avisos de "cancelada" mientras se cierra.
            self.export_worker.blockSignals(True)
            self.export_worker.cancel()
            self.export_worker.wait()

        # Terminar la grabación que se está importando y no seguir.
        if self.import_worker is not None:
            self.import_worker.blockSignals(True)
            self.import_worker.requestInterruption()
            self.import_worker.wait()

        self.save_window_geometry()
        self.hotkeys.shutdown()
        self.obs_controller.shutdown()
        self.analysis_worker.stop()
        self.vod_worker.stop()
        self.youtube_worker.stop()

        self.timeline_thumbnail_timer.stop()

        # Evitar destruir QThreads todavía activos.
        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        for worker in list(self.timeline_thumbnail_workers):
            if worker.isRunning():
                worker.wait()

        super().closeEvent(event)

    


    def get_transcriber(self, model, language):
        with self._transcribers_lock:
            key = (model, language)
            if key not in self._transcribers:
                self._transcribers[key] = Transcriber(model, language)
            return self._transcribers[key]


def _quiet_missing_console():
    """La app empaquetada no tiene consola: sys.stdout y sys.stderr son
    None y librerías como tqdm (al descargar el modelo de Whisper)
    fallarían al escribir en ellos."""
    import os

    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def main():

    _quiet_missing_console()
    setup_logging()
    log.info("Jorzon Clips iniciado")

    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)

    window = JorzonClips()
    window.place_on_screen()
    window.show()

    # El marco de Windows solo se conoce tras mostrar la ventana.
    QTimer.singleShot(0, window.ensure_on_screen)

    import os

    if os.environ.get("JORZON_CLIPS_SMOKE_TEST"):
        # Comprobación del .exe en GitHub: abrir, revisar y salir.
        from src.smoke_test import schedule_smoke_test

        schedule_smoke_test(app, window)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
