
import sys
import threading
from pathlib import Path
from src.application.recording_service import RecordingService
from PySide6.QtGui import (
    QGuiApplication,
    QIcon,
    QShortcut,
    QKeySequence,
)

from PySide6.QtCore import Qt, QRect, QSettings, QSize, QUrl, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QSlider,
    QDoubleSpinBox,
    QProgressBar,
    QComboBox,
    QCheckBox,
    QScrollArea,
    QSizePolicy,
    QScrollBar,
)

from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from src.infrastructure.media.clip_service import ClipService
from src.application.clip_export_worker import ClipExportWorker
from src.application.clip_library_service import ClipLibraryService
from src.presentation.widgets.timeline_widget import TimelineWidget
from src.application.timeline_thumbnail_worker import (
    TimelineThumbnailWorker
)
from src.application.obs_controller import ObsController
from src.application.clip_analysis_worker import ClipAnalysisWorker
from src.application.cleanup_service import CleanupService
from src.application.vod_analysis_worker import VodAnalysisWorker
from src.domain.services.vod_moments import live_clip_offsets
from src.domain.services.taste import build_context
from src.domain.services.subtitles import phrase_chunks
from src.presentation.dialogs.subtitle_editor import SubtitleEditorDialog
from src.infrastructure.database.taste_repository import TasteRepository
from src.infrastructure.database.vod_repository import (
    VOD_DONE,
    VOD_ERROR,
    VOD_RUNNING,
    VodRepository,
)
from src.domain.models.auto_clip import (
    AutoClip,
    STATUS_ANALYZING,
    STATUS_DISCARDED,
    STATUS_ERROR,
    STATUS_KEPT,
    STATUS_PENDING,
)
from src.infrastructure.ai.transcriber import Transcriber
from src.infrastructure.database.auto_clip_repository import (
    AutoClipRepository
)
from src.presentation.pages.auto_clips_page import AutoClipsPage
from src.presentation.pages.home_page import HomePage
from src.domain.services.vertical_layout import format_rect, parse_rect
from src.infrastructure.app_logging import get_logger, setup_logging
import json
from src.domain.models.marker import Marker
from src.infrastructure.config.settings_store import SettingsStore
from src.infrastructure.database.marker_repository import MarkerRepository
from src.presentation.hotkeys.global_hotkeys import GlobalHotkeys
from src.presentation.pages.settings_page import SettingsPage

APP_NAME = "Jorzon Clips"

log = get_logger("app")

SHORTS_DIR = Path(__file__).resolve().parents[1] / "data" / "clips" / "shorts"
VOD_CLIPS_DIR = Path(__file__).resolve().parents[1] / "data" / "clips" / "directo"

STYLE = """
* {
    font-family: "Segoe UI";
}

QMainWindow, QWidget#central, QDialog {
    background-color: #111318;
    color: #F1F1F1;
}

QTableWidget {
    background-color: #1B1F28;
    alternate-background-color: #1F2430;
    color: #E6E8EC;
    border: 1px solid #2A2F3A;
    border-radius: 8px;
    gridline-color: #2A2F3A;
    selection-background-color: #49321F;
    selection-color: #FFB15D;
}

QHeaderView::section {
    background-color: #191C23;
    color: #9298A5;
    border: none;
    border-bottom: 1px solid #2A2F3A;
    padding: 6px;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #2A2F3A;
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #F28C28;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #F28C28;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QFrame#sidebar {
    background-color: #191C23;
    border-right: 1px solid #292D36;
}

QLabel {
    color: #F1F1F1;
}

QLabel#brand {
    color: #F28C28;
    font-size: 23px;
    font-weight: 800;
}

QLabel#tip {
    background-color: #1E2A3A;
    border: 1px solid #2F4460;
    border-radius: 8px;
    padding: 8px 10px;
    color: #C9D6E8;
}
QLabel#muted {
    color: #9298A5;
    font-size: 12px;
}

QLabel#page_title {
    font-size: 27px;
    font-weight: bold;
}

QLabel#card_value {
    font-size: 27px;
    font-weight: bold;
    color: #F28C28;
}

QFrame#card {
    background-color: #1B1F28;
    border: 1px solid #2A2F3A;
    border-radius: 12px;
}

QPushButton#nav {
    background-color: transparent;
    color: #B9BEC9;
    border: none;
    text-align: left;
    padding: 12px;
    border-radius: 7px;
    font-size: 13px;
}

QPushButton#nav:hover {
    background-color: #292D36;
    color: white;
}

QPushButton#nav:checked {
    background-color: #3B2B1E;
    color: #F28C28;
    font-weight: bold;
}

QPushButton#primary {
    background-color: #F28C28;
    color: #171717;
    border: none;
    border-radius: 7px;
    padding: 11px 17px;
    font-weight: bold;
}

QPushButton#primary:hover {
    background-color: #FFAA4D;
}

QPushButton#secondary {
    background-color: #292D36;
    color: white;
    border: 1px solid #383E49;
    border-radius: 7px;
    padding: 10px 15px;
}

QPushButton#secondary:hover {
    background-color: #383E49;
}

QListWidget {
    background-color: #1B1F28;
    border: 1px solid #2A2F3A;
    border-radius: 10px;
    padding: 8px;
}

QListWidget::item {
    padding: 12px;
    border-bottom: 1px solid #303540;
}

QListWidget::item:selected {
    background-color: #49321F;
    color: #FFB15D;
    border-radius: 5px;
}

QCheckBox {
    color: #F1F1F1;
}

QStatusBar {
    background-color: #191C23;
    color: #F1F1F1;
    border-top: 1px solid #292D36;
}

QLabel#section_title {
    font-size: 16px;
    font-weight: bold;
}

QStackedWidget, QStackedWidget > QWidget, QScrollArea,
QScrollArea > QWidget > QWidget {
    background-color: #111318;
}

QListWidget {
    color: #E6E8EC;
    outline: none;
}

QListWidget::item:hover {
    background-color: #232833;
}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #20242D;
    color: #F1F1F1;
    border: 1px solid #383E49;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #F28C28;
    selection-color: #171717;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #F28C28;
}

QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: #6B7180;
}

QComboBox QAbstractItemView {
    background-color: #20242D;
    color: #F1F1F1;
    selection-background-color: #49321F;
    selection-color: #FFB15D;
    border: 1px solid #383E49;
}

QPushButton:disabled, QPushButton#secondary:disabled,
QPushButton#primary:disabled {
    background-color: #1F232B;
    color: #5D6370;
    border: 1px solid #2A2F3A;
}

QPushButton#link {
    background: transparent;
    color: #F28C28;
    border: none;
    padding: 2px 4px;
}

QPushButton#link:hover {
    color: #FFAA4D;
    text-decoration: underline;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #4A505C;
    border-radius: 4px;
    background-color: #20242D;
}

QCheckBox::indicator:checked {
    background-color: #F28C28;
    border: 1px solid #F28C28;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #2A2F3A;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #F28C28;
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
}

QSlider::sub-page:horizontal {
    background: #F28C28;
    border-radius: 2px;
}

QScrollBar:vertical {
    background: #111318;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #2E333E;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar:horizontal {
    background: #111318;
    height: 10px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #2E333E;
    border-radius: 5px;
    min-width: 30px;
}

QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {
    background: none;
    border: none;
    width: 0;
    height: 0;
}

QToolTip {
    background-color: #20242D;
    color: #F1F1F1;
    border: 1px solid #383E49;
}
"""


# Índices de las páginas dentro de self.pages.
PAGE_HOME, PAGE_RECORDINGS, PAGE_CLIPS, PAGE_EDITOR, PAGE_SETTINGS, PAGE_AUTO = range(6)


class StatCard(QFrame):

    def __init__(self, title, value, description):
        super().__init__()

        self.setObjectName("card")

        layout = QVBoxLayout(self)

        title_label = QLabel(title)
        title_label.setObjectName("muted")

        value_label = QLabel(value)
        value_label.setObjectName("card_value")

        description_label = QLabel(description)
        description_label.setObjectName("muted")

        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(description_label)
        layout.addStretch()


class JorzonClips(QMainWindow):

    def __init__(self):
        super().__init__()

        self.recording_service = RecordingService()
        self.recordings = self.recording_service.get_all_recordings()

        self.clip_service = ClipService()
        self.clip_library_service = ClipLibraryService()

        self.current_recording = None
        self.export_worker = None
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
        self.setup_obs()

    def setup_ui(self):

        central = QWidget()
        central.setObjectName("central")

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)

        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 25, 16, 20)

        brand = QLabel("JORZON CLIPS")
        brand.setObjectName("brand")

        subtitle = QLabel("AI GAMING STUDIO")
        subtitle.setObjectName("muted")

        side_layout.addWidget(brand)
        side_layout.addWidget(subtitle)
        side_layout.addSpacing(35)

        self.pages = QStackedWidget()

        navigation = [
            ("Inicio", PAGE_HOME),
            ("Clips automáticos", PAGE_AUTO),
            ("Mis clips y Shorts", PAGE_CLIPS),
            ("Grabaciones", PAGE_RECORDINGS),
            ("Editor", PAGE_EDITOR),
            ("Configuración", PAGE_SETTINGS),
        ]

        self.nav_buttons = []

        for name, index in navigation:

            button = QPushButton(name)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setProperty("page_index", index)
            button.clicked.connect(
                lambda checked=False, i=index: self.navigate(i)
            )

            side_layout.addWidget(button)
            self.nav_buttons.append(button)

        side_layout.addStretch()

        # Controles en vivo de OBS
        self.clip_now_button = QPushButton("● Clip ahora")
        self.clip_now_button.setObjectName("primary")
        self.clip_now_button.setToolTip(
            "Guarda los últimos segundos del Replay Buffer de OBS"
        )
        self.clip_now_button.clicked.connect(self.obs_save_clip_now)

        self.marker_button = QPushButton("Añadir marcador")
        self.marker_button.setObjectName("secondary")
        self.marker_button.setToolTip(
            "Marca este momento de la grabación en curso"
        )
        self.marker_button.clicked.connect(self.obs_add_marker)

        self.replay_button = QPushButton("Iniciar Replay Buffer")
        self.replay_button.setObjectName("secondary")
        self.replay_button.clicked.connect(
            self.obs_controller.start_replay_buffer
        )
        self.replay_button.hide()

        self.obs_status_label = QLabel("● OBS: No conectado")
        self.obs_status_label.setStyleSheet(
            "color: #E9A34F; font-size: 12px;"
        )
        self.obs_status_label.setWordWrap(True)

        self.obs_detail_label = QLabel("")
        self.obs_detail_label.setObjectName("muted")
        self.obs_detail_label.setWordWrap(True)

        side_layout.addWidget(self.clip_now_button)
        side_layout.addWidget(self.marker_button)
        side_layout.addWidget(self.replay_button)
        side_layout.addSpacing(8)
        side_layout.addWidget(self.obs_status_label)
        side_layout.addWidget(self.obs_detail_label)

        version = QLabel("JORZON CLIPS · v0.1.0")
        version.setObjectName("muted")
        side_layout.addWidget(version)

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

    def create_dashboard(self):
        self.home_page = HomePage()
        self.home_page.import_requested.connect(self.import_recording)
        self.home_page.clip_open_requested.connect(self.open_auto_clip)
        self.home_page.show_clips_requested.connect(
            lambda: self.navigate(PAGE_AUTO)
        )
        self.home_page.setup_requested.connect(self.open_setup_section)
        return self.home_page

    def create_recordings_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)

        title = QLabel("Grabaciones")
        title.setObjectName("page_title")

        description = QLabel(
            "Los vídeos que guarda OBS (directos completos y replays). Doble clic para abrir uno en el editor."
        )
        description.setObjectName("muted")

        self.library_list = QListWidget()
        self.library_list.setIconSize(QSize(120, 68))
        self.library_list.setSpacing(5)
        self.library_list.itemDoubleClicked.connect(
            self.play_selected_recording
        )

        button = QPushButton("+ Importar grabación")
        button.setObjectName("primary")
        button.clicked.connect(self.import_recording)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(15)
        analyze_button = QPushButton("Analizar directo completo")
        analyze_button.setObjectName("secondary")
        analyze_button.setToolTip(
            "Whisper transcribe la grabación entera y Gemini elige los "
            "mejores momentos"
        )
        analyze_button.clicked.connect(self.analyze_selected_recording)

        buttons = QHBoxLayout()
        buttons.addWidget(button)
        buttons.addWidget(analyze_button)
        buttons.addStretch()

        layout.addLayout(buttons)
        layout.addWidget(self.library_list, 1)

        return page

    def create_clips_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        title = QLabel("Mis clips y Shorts")
        title.setObjectName("page_title")

        description = QLabel(
            "Todo lo que has exportado: los Shorts 9:16 que salen solos y los clips que recortas en el editor."
        )
        description.setObjectName("muted")

        actions = QHBoxLayout()

        self.play_clip_button = QPushButton("▶ Reproducir")
        self.play_clip_button.setObjectName("secondary")
        self.play_clip_button.clicked.connect(
            self.play_selected_clip
        )

        self.delete_clip_button = QPushButton("Eliminar clip")
        self.delete_clip_button.setObjectName("secondary")
        self.delete_clip_button.clicked.connect(
            self.delete_selected_clip
        )

        actions.addWidget(self.play_clip_button)
        actions.addWidget(self.delete_clip_button)
        actions.addStretch()

        self.clips_list = QListWidget()
        self.clips_list.setIconSize(QSize(120, 68))
        self.clips_list.setSpacing(5)

        self.clips_list.itemDoubleClicked.connect(
            self.play_selected_clip
        )

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(actions)
        layout.addWidget(self.clips_list, 1)

        return page

    def create_editor_page(self):

        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(25, 15, 25, 15)
        layout.setSpacing(10)

        scroll.setWidget(content)
        page_layout.addWidget(scroll)

        title = QLabel("Editor")
        title.setObjectName("page_title")

        description = QLabel(
            "Ajusta el inicio y el final, elige el formato y exporta."
        )
        description.setObjectName("muted")

        self.player_video = QVideoWidget()
        self.player_video.setMinimumSize(480, 240)
        self.player_video.setStyleSheet(
            "background-color: #000000; border-radius: 8px;"
        )

        # Configuración del reproductor
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.7)

        self.media_player = QMediaPlayer(self)
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.setVideoOutput(self.player_video)

        # Controles de reproducción
        controls = QHBoxLayout()

        self.play_button = QPushButton("▶ Reproducir")
        self.play_button.setObjectName("primary")
        self.play_button.clicked.connect(self.toggle_playback)

        self.previous_frame_button = QPushButton("◀|")
        self.previous_frame_button.setObjectName("secondary")
        self.previous_frame_button.setToolTip(
            "Retroceder un fotograma"
        )
        self.previous_frame_button.clicked.connect(
            self.previous_frame
        )

        self.next_frame_button = QPushButton("|▶")
        self.next_frame_button.setObjectName("secondary")
        self.next_frame_button.setToolTip(
            "Avanzar un fotograma"
        )
        self.next_frame_button.clicked.connect(
            self.next_frame
        )

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(
            self.media_player.setPosition
        )

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("muted")

        controls.addWidget(self.previous_frame_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.next_frame_button)
        controls.addWidget(self.position_slider, 1)
        controls.addWidget(self.time_label)

        self.shortcut_previous_frame = QShortcut(
            QKeySequence("Alt+Left"), page
        )
        self.shortcut_previous_frame.activated.connect(
            self.previous_frame
        )

        self.shortcut_next_frame = QShortcut(
            QKeySequence("Alt+Right"), page
        )
        self.shortcut_next_frame.activated.connect(
            self.next_frame
        )

        # Control de volumen
        volume_layout = QHBoxLayout()

        volume_label = QLabel("Volumen")
        volume_label.setObjectName("muted")

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(70)
        self.volume_slider.setMaximumWidth(150)
        self.volume_slider.valueChanged.connect(
            lambda value: self.audio_output.setVolume(value / 100)
        )

        volume_layout.addStretch()
        volume_layout.addWidget(volume_label)
        volume_layout.addWidget(self.volume_slider)

        # Información de la grabación
        self.player_recording_label = QLabel(
            "Ninguna grabación seleccionada"
        )
        self.player_recording_label.setObjectName("muted")


        # Panel de selección del fragmento
        trim_title = QLabel("Seleccionar fragmento")
        trim_title.setObjectName("section_title")

        trim_layout = QHBoxLayout()

        self.trim_start = QDoubleSpinBox()
        self.trim_start.setRange(0, 86400)
        self.trim_start.setDecimals(2)
        self.trim_start.setSuffix(" s")
        self.trim_start.setPrefix("Inicio: ")

        self.trim_end = QDoubleSpinBox()
        self.trim_end.setRange(0, 86400)
        self.trim_end.setDecimals(2)
        self.trim_end.setSuffix(" s")
        self.trim_end.setPrefix("Final: ")

                # Línea de tiempo visual
        self.timeline = TimelineWidget()

        # Eventos de la línea de tiempo
        self.timeline.position_changed.connect(
            self.on_timeline_position_changed
        )

        self.timeline.trim_changed.connect(
            self.on_timeline_trim_changed
        )

        # Controles de zoom
        timeline_tools = QHBoxLayout()

        zoom_label = QLabel("Zoom")
        zoom_label.setObjectName("muted")

        self.timeline_zoom = QSlider(
            Qt.Orientation.Horizontal
        )
        self.timeline_zoom.setRange(1, 20)
        self.timeline_zoom.setValue(1)
        self.timeline_zoom.setMaximumWidth(220)

        self.timeline_zoom_value = QLabel("1×")
        self.timeline_zoom_value.setObjectName("muted")

        self.timeline_follow = QCheckBox(
            "Seguir reproducción"
        )
        self.timeline_follow.setChecked(False)

        timeline_tools.addWidget(zoom_label)
        timeline_tools.addWidget(self.timeline_zoom)
        timeline_tools.addWidget(
            self.timeline_zoom_value
        )
        timeline_tools.addStretch()
        timeline_tools.addWidget(
            self.timeline_follow
        )

        # Desplazamiento horizontal de la línea
        self.timeline_scroll = QScrollBar(
            Qt.Orientation.Horizontal
        )
        self.timeline_scroll.setRange(0, 0)

        self.timeline_zoom.valueChanged.connect(
            self.on_timeline_zoom_changed
        )

        self.timeline_scroll.valueChanged.connect(
            self.timeline.set_view_start
        )

        self.timeline_follow.toggled.connect(
            self.timeline.set_follow_playhead
        )

        self.timeline.viewport_changed.connect(
            self.update_timeline_scrollbar
        )

        self.timeline.viewport_changed.connect(
            lambda *_: self.schedule_timeline_thumbnails()
        )

        # Sincronización de los controles numéricos
        self.trim_start.valueChanged.connect(
            self.sync_timeline_from_inputs
        )

        self.trim_end.valueChanged.connect(
            self.sync_timeline_from_inputs
        )

        mark_start_button = QPushButton("Marcar inicio")
        mark_start_button.setObjectName("secondary")
        mark_start_button.clicked.connect(
            self.mark_trim_start
        )

        mark_end_button = QPushButton("Marcar final")
        mark_end_button.setObjectName("secondary")
        mark_end_button.clicked.connect(
            self.mark_trim_end
        )

        export_button = QPushButton("Exportar clip")
        export_button.setObjectName("primary")
        export_button.clicked.connect(
            self.export_clip
        )

        trim_layout.addWidget(self.trim_start)
        trim_layout.addWidget(mark_start_button)
        trim_layout.addWidget(self.trim_end)
        trim_layout.addWidget(mark_end_button)
        trim_layout.addWidget(export_button)

        # Configuración del formato de exportación
        export_options = QHBoxLayout()

        format_label = QLabel("Formato:")
        format_label.setObjectName("muted")

        self.export_format_combo = QComboBox()
        self.export_format_combo.addItem(
            "Horizontal 16:9 (1920×1080)", "horizontal"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Recorte", "vertical_crop"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Fondo desenfocado",
            "vertical_blur"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Cámara arriba", "vertical_camera"
        )

        self.gpu_export_checkbox = QCheckBox(
            "Usar NVIDIA GPU (NVENC)"
        )
        self.gpu_export_checkbox.setChecked(True)

        export_options.addWidget(format_label)
        export_options.addWidget(self.export_format_combo, 1)
        export_options.addWidget(self.gpu_export_checkbox)

        # Marcadores creados durante el directo
        markers_layout = QHBoxLayout()

        markers_label = QLabel("Marcadores:")
        markers_label.setObjectName("muted")

        self.markers_combo = QComboBox()
        self.markers_combo.setEnabled(False)
        self.markers_combo.addItem("Sin marcadores")

        self.use_marker_button = QPushButton("Seleccionar fragmento")
        self.use_marker_button.setObjectName("secondary")
        self.use_marker_button.setEnabled(False)
        self.use_marker_button.setToolTip(
            "Selecciona el fragmento alrededor del marcador "
            "(ajustable en Configuración)"
        )
        self.use_marker_button.clicked.connect(
            self.select_marker_fragment
        )

        markers_layout.addWidget(markers_label)
        markers_layout.addWidget(self.markers_combo, 1)
        markers_layout.addWidget(self.use_marker_button)

        # Encabezado
        layout.addWidget(title)
        layout.addWidget(description)

        # Reproductor
        layout.addWidget(self.player_video, 1)

        # Controles de reproducción
        layout.addLayout(controls)
        layout.addLayout(volume_layout)
        layout.addWidget(self.player_recording_label)

        # Línea de tiempo
        layout.addWidget(self.timeline)

        layout.addLayout(timeline_tools)
        layout.addWidget(self.timeline_scroll)

        # Herramientas de recorte
        layout.addWidget(trim_title)
        layout.addLayout(markers_layout)
        layout.addLayout(trim_layout)

        # Configuración de exportación
        layout.addLayout(export_options)

        # Estado de exportación
        export_status_layout = QHBoxLayout()

        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.setFormat("Exportación: %p%")
        self.export_progress.setVisible(False)

        self.cancel_export_button = QPushButton(
            "Cancelar exportación"
        )
        self.cancel_export_button.setObjectName("secondary")
        self.cancel_export_button.setEnabled(False)
        self.cancel_export_button.setVisible(False)
        self.cancel_export_button.clicked.connect(
            self.cancel_clip_export
        )

        export_status_layout.addWidget(
            self.export_progress, 1
        )
        export_status_layout.addWidget(
            self.cancel_export_button
        )

        layout.addLayout(export_status_layout)

        # Eventos del reproductor
        self.media_player.positionChanged.connect(
            self.update_player_position
        )
        self.media_player.durationChanged.connect(
            self.update_player_duration
        )
        self.media_player.playbackStateChanged.connect(
            self.update_play_button
        )
        self.media_player.errorOccurred.connect(
            self.handle_player_error
        )

        return page
    
    def play_selected_recording(self, item):

        recording_path = item.data(Qt.ItemDataRole.UserRole)

        if not recording_path:
            return

        recording = next(
            (
                rec for rec in self.recordings
                if rec.path == recording_path
            ),
            None
        )

        if recording is None:
            return

        self.pages.setCurrentIndex(3)
        self.load_recording(recording)

    def load_recording(self, recording):

        self.current_recording = recording

        self.active_video_fps = (
            float(recording.fps)
            if recording.fps and recording.fps > 0
            else 30.0
        )

        self.media_player.stop()

        self.invalidate_timeline_thumbnails()

        self.media_player.setSource(
            QUrl.fromLocalFile(recording.path)
        )

        self.trim_start.setValue(0)
        self.trim_end.setValue(0)

        self.player_recording_label.setText(
            f"Reproduciendo: {recording.name}"
        )

        self.load_markers(recording.path)

        self.media_player.play()

    def mark_trim_start(self):

        position = self.media_player.position() / 1000

        self.trim_start.setValue(position)

        self.sync_timeline_from_inputs()

    def mark_trim_end(self):

        position = self.media_player.position() / 1000

        self.trim_end.setValue(position)

        self.sync_timeline_from_inputs()

    def export_clip(self):

        if self.current_recording is None:
            QMessageBox.warning(
                self,
                "Sin grabación",
                "Primero selecciona una grabación."
            )
            return

        if self.export_worker and self.export_worker.isRunning():
            return

        start_time = self.trim_start.value()
        end_time = self.trim_end.value()
        duration = self.media_player.duration() / 1000

        if end_time <= start_time:
            QMessageBox.warning(
                self,
                "Fragmento inválido",
                "El tiempo final debe ser mayor que el inicial."
            )
            return

        if duration <= 0 or end_time > duration:
            QMessageBox.warning(
                self,
                "Tiempo inválido",
                "El fragmento supera la duración de la grabación."
            )
            return

        recording_name = Path(
            self.current_recording.path
        ).stem

        default_name = f"{recording_name}_clip.mp4"

        output_path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar clip",
            str(self.clip_service.clips_directory / default_name),
            "Vídeo MP4 (*.mp4)"
        )

        if not output_path:
            return

        if not output_path.lower().endswith(".mp4"):
            output_path += ".mp4"

        self.export_progress.setValue(0)
        self.export_progress.setVisible(True)

        self.cancel_export_button.setEnabled(True)

        self.cancel_export_button.setVisible(True)

        # El reproductor permanece disponible durante la exportación.
        self.play_button.setEnabled(True)
        self.position_slider.setEnabled(True)

        self.pending_clip_source = self.current_recording.path

        profile_key = self.export_format_combo.currentData()
        use_gpu = self.gpu_export_checkbox.isChecked()

        camera_rect = parse_rect(self.settings.camera_rect)

        if profile_key == "vertical_camera" and camera_rect is None:
            QMessageBox.warning(
                self,
                "Falta la cámara",
                "Configura la posición de tu cámara en Configuración > "
                "Formato vertical (o pulsa \"Detectar en OBS\")."
            )
            self.export_progress.setVisible(False)
            self.cancel_export_button.setEnabled(False)
            self.cancel_export_button.setVisible(False)
            self.pending_clip_source = None
            return

        self.export_format_combo.setEnabled(False)
        self.gpu_export_checkbox.setEnabled(False)

        self.export_worker = ClipExportWorker(
            clip_service=self.clip_service,
            input_path=self.current_recording.path,
            output_path=output_path,
            start_time=start_time,
            end_time=end_time,
            profile_key=profile_key,
            use_gpu=use_gpu,
            camera_rect=camera_rect,
            input_size=(
                self.current_recording.width,
                self.current_recording.height
            )
        )

        self.export_worker.progress.connect(
            self.export_progress.setValue
        )

        self.export_worker.completed.connect(
            self.on_clip_export_completed
        )

        self.export_worker.failed.connect(
            self.on_clip_export_failed
        )

        self.export_worker.canceled.connect(
            self.on_clip_export_canceled
        )

        self.export_worker.finished.connect(
            self.on_clip_export_thread_finished
        )

        self.export_worker.start()

    def cancel_clip_export(self):

        if self.export_worker and self.export_worker.isRunning():

            self.cancel_export_button.setEnabled(False)

            self.cancel_export_button.setVisible(False)
            self.cancel_export_button.setText(
                "Cancelando..."
            )

            self.export_worker.cancel()


    def on_clip_export_completed(self, output_path):

        try:
            clip = self.clip_library_service.register_clip(
                path=output_path,
                source_recording_path=self.pending_clip_source
            )

            self.refresh_clips()

            QMessageBox.information(
                self,
                "Clip exportado",
                f"El clip se generó y guardó correctamente.\n\n"
                f"Nombre: {clip.name}\n"
                f"Duración: {clip.duration_formatted}\n"
                f"Resolución: {clip.resolution}\n\n"
                "Puedes encontrarlo en Clips destacados."
            )

        except Exception as error:

            QMessageBox.warning(
                self,
                "Clip exportado parcialmente",
                "El vídeo se generó correctamente, pero no "
                "se pudo registrar en la biblioteca.\n\n"
                f"Archivo: {output_path}\n\n"
                f"Error: {error}"
            )

        finally:
            self.pending_clip_source = None

    def on_clip_export_failed(self, error):

        QMessageBox.critical(
            self,
            "Error al exportar",
            error
        )

    def on_clip_export_canceled(self):

        QMessageBox.information(
            self,
            "Exportación cancelada",
            "La exportación se canceló correctamente."
        )

    def on_clip_export_thread_finished(self):

        self.play_button.setEnabled(True)
        self.position_slider.setEnabled(True)

        self.cancel_export_button.setEnabled(False)

        self.cancel_export_button.setVisible(False)
        self.cancel_export_button.setText(
            "Cancelar exportación"
        )

        self.export_progress.setVisible(False)
        self.export_format_combo.setEnabled(True)
        self.gpu_export_checkbox.setEnabled(True)

    def toggle_playback(self):

        if self.media_player.source().isEmpty():
            QMessageBox.information(
                self,
                "Reproductor",
                "Primero selecciona una grabación."
            )
            return

        if (
            self.media_player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.media_player.pause()
        else:
            if (
                self.media_player.duration() > 0
                and self.media_player.position()
                >= self.media_player.duration()
            ):
                self.media_player.setPosition(0)

            self.media_player.play()

    def update_player_position(self, position):

        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)

        self.update_time_label()

        self.timeline.set_position(position)


    def update_player_duration(self, duration):

        self.position_slider.setRange(0, duration)

        duration_seconds = duration / 1000

        # Actualizar la duración de la línea de tiempo
        self.timeline.set_duration(duration)

        if duration > 0 and self.timeline_zoom.value() != 1:
            self.timeline_zoom.setValue(1)

        # Actualizar los controles numéricos
        self.trim_start.blockSignals(True)
        self.trim_end.blockSignals(True)

        try:
            self.trim_start.setMaximum(duration_seconds)
            self.trim_end.setMaximum(duration_seconds)

            self.trim_start.setValue(0)
            self.trim_end.setValue(duration_seconds)

            # Recorte propuesto por el análisis automático.
            if self.pending_trim and duration_seconds > 0:
                start, end = self.pending_trim
                self.trim_start.setValue(max(0.0, min(start, duration_seconds)))
                self.trim_end.setValue(max(0.0, min(end, duration_seconds)))

        finally:
            self.trim_start.blockSignals(False)
            self.trim_end.blockSignals(False)

        if self.pending_trim and duration_seconds > 0:
            self.pending_trim = None
            self.sync_timeline_from_inputs()
            self.media_player.setPosition(
                int(self.trim_start.value() * 1000)
            )

        self.update_time_label()

        if duration > 0:
            self.schedule_timeline_thumbnails()
    

    def schedule_timeline_thumbnails(self):
        """Programar una actualización al terminar el movimiento."""
        if self.timeline.duration <= 0:
            return

        self.timeline_thumbnail_timer.start(350)

    def invalidate_timeline_thumbnails(self):
        """Invalidar resultados de solicitudes anteriores."""
        self.timeline_thumbnail_timer.stop()
        self.timeline_thumbnail_generation += 1
        self.timeline_thumbnail_request = None

        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        self.timeline.clear_thumbnails()

    def request_timeline_thumbnails(self):
        """Generar miniaturas para la ventana temporal visible."""
        source = self.media_player.source()

        if source.isEmpty():
            return

        video_path = source.toLocalFile()

        if not video_path:
            return

        duration_ms = self.timeline.duration

        if duration_ms <= 0:
            return

        start_ms = self.timeline.view_start
        end_ms = min(
            duration_ms,
            start_ms + self.timeline.visible_duration()
        )

        if end_ms <= start_ms:
            return

        count = 12

        request = (
            video_path,
            duration_ms,
            start_ms,
            end_ms,
            count
        )

        if request == self.timeline_thumbnail_request:
            return

        self.timeline_thumbnail_generation += 1
        generation = self.timeline_thumbnail_generation

        self.timeline_thumbnail_request = request

        # Las miniaturas antiguas dejan de representar
        # el intervalo actual.
        self.timeline.clear_thumbnails()

        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        worker = TimelineThumbnailWorker(
            video_path=video_path,
            duration_ms=duration_ms,
            start_ms=start_ms,
            end_ms=end_ms,
            count=count,
            request_key=(generation, request)
        )

        self.timeline_thumbnail_workers.add(worker)

        worker.completed.connect(
            self.on_timeline_thumbnails_ready
        )

        worker.failed.connect(
            self.on_timeline_thumbnails_failed
        )

        worker.finished.connect(
            lambda w=worker:
                self.on_timeline_worker_finished(w)
        )

        worker.start()

    def on_timeline_thumbnails_ready(self, key, paths):
        generation, request = key

        if generation != self.timeline_thumbnail_generation:
            return

        if request != self.timeline_thumbnail_request:
            return

        _, _, start_ms, end_ms, _ = request

        self.timeline.set_thumbnails(
            paths,
            start_ms=start_ms,
            end_ms=end_ms
        )

    def on_timeline_thumbnails_failed(self, key, error):
        generation, request = key

        if generation != self.timeline_thumbnail_generation:
            return

        if request != self.timeline_thumbnail_request:
            return

        print(
            "[Jorzon Clips] Error al generar "
            f"miniaturas adaptativas: {error}"
        )

        # Permitir reintentar.
        self.timeline_thumbnail_request = None
 
    def on_timeline_worker_finished(self, worker):
        """Liberar el trabajador cuando finalice."""
        self.timeline_thumbnail_workers.discard(worker)
        worker.deleteLater()

    def update_time_label(self):

        current = self.media_player.position() // 1000
        total = self.media_player.duration() // 1000

        current_time = (
            f"{current // 60:02}:{current % 60:02}"
        )

        total_time = (
            f"{total // 60:02}:{total % 60:02}"
        )

        self.time_label.setText(
            f"{current_time} / {total_time}"
        )

    def update_play_button(self, state):

        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_button.setText("⏸ Pausar")
        else:
            self.play_button.setText("▶ Reproducir")

    def handle_player_error(self, error, error_string):

        if error != QMediaPlayer.Error.NoError:
            QMessageBox.warning(
                self,
                "Error de reproducción",
                f"No se pudo reproducir el vídeo:\n{error_string}"
            )

    def create_placeholder(self, title_text, description_text):

        page = QWidget()
        layout = QVBoxLayout(page)

        layout.setContentsMargins(30, 30, 30, 30)

        title = QLabel(title_text)
        title.setObjectName("page_title")

        description = QLabel(description_text)
        description.setObjectName("muted")

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addStretch()

        return page

    def navigate(self, index):

        self.pages.setCurrentIndex(index)

        for button in self.nav_buttons:
            button.setChecked(button.property("page_index") == index)

    
    def import_recording(self):

        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar grabaciones",
            str(Path.home()),
            "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm)"
        )

        if not files:
            return

        imported = 0
        errors = []

        for file_path in files:
            try:
                recording = self.recording_service.import_recording(
                    file_path
                )

                self.recordings.insert(0, recording)
                imported += 1

            except Exception as error:
                errors.append(
                    f"{Path(file_path).name}: {error}"
                )

        self.refresh_recordings()

        if errors:
            QMessageBox.warning(
                self,
                "Importación finalizada",
                f"Se importaron {imported} grabaciones.\n\n"
                + "\n".join(errors)
            )

        elif imported:
            QMessageBox.information(
                self,
                "Importación completada",
                f"Se importaron {imported} grabaciones correctamente."
            )
   
    def refresh_recordings(self):

        self.library_list.clear()

        for recording in self.recordings:

            library_item = QListWidgetItem(
                f"▶  {recording.name}\n"
                f"{recording.resolution} · "
                f"{recording.fps:.2f} FPS · "
                f"{recording.duration_formatted}\n"
                f"{recording.path}"
            )

            library_item.setData(
                Qt.ItemDataRole.UserRole,
                recording.path
            )

            library_item.setSizeHint(QSize(0, 100))

            if (
                recording.thumbnail_path
                and Path(recording.thumbnail_path).is_file()
            ):
                library_item.setIcon(
                    QIcon(recording.thumbnail_path)
                )

            self.library_list.addItem(library_item)

        self.update_statistics()

    def update_statistics(self):
        """Actualizar los números y la lista de la página de Inicio."""
        if not hasattr(self, "home_page"):
            return

        clips = getattr(self, "auto_clips", [])
        good = [clip for clip in clips if clip.status == STATUS_KEPT]
        shorts = sum(
            1 for clip in good
            if clip.short_path and Path(clip.short_path).is_file()
        )
        queue = sum(
            1 for clip in clips
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING)
        )
        self.home_page.set_stats(len(good), shorts, queue)

        thumbnails = {rec.path: rec.thumbnail_path for rec in self.recordings}
        self.home_page.set_recent_clips(good, thumbnails)

    def update_setup_status(self, status=None):
        """Lista de comprobación de Inicio."""
        if status is not None:
            self.last_obs_status = status
        status = getattr(self, "last_obs_status", {}) or {}
        settings = self.settings
        connected = self.obs_controller.connected

        self.home_page.set_status(
            "obs", connected,
            "" if connected else "Abre OBS y activa el servidor WebSocket.",
        )
        replay = connected and bool(status.get("replay_active"))
        self.home_page.set_status(
            "replay", replay,
            "" if replay else "OBS > Ajustes > Salida > Búfer de repetición.",
        )
        self.home_page.set_status(
            "auto", settings.auto_clip_enabled,
            f"Sensibilidad {settings.auto_clip_sensitivity}"
            if settings.auto_clip_enabled else "Desactivada.",
        )
        audio = connected and bool(status.get("meters_ok"))
        self.home_page.set_status(
            "audio", audio,
            "" if audio else
            "Aún no llegan niveles de audio de OBS; la app reintenta sola.",
        )
        gemini = settings.ai_judge_enabled and bool(settings.gemini_api_key)
        self.home_page.set_status(
            "gemini", gemini,
            f"Nota mínima {settings.ai_keep_score}/100" if gemini
            else "Sin clave: se usan reglas simples.",
        )
        camera = (
            settings.short_layout != "camara"
            or bool(parse_rect(settings.camera_rect))
        )
        self.home_page.set_status(
            "camera", camera,
            "" if camera else "Pulsa \"Detectar en OBS\" en Configuración.",
        )
        self.home_page.set_tips(self._setup_tips())

    def on_obs_audio_setup(self, setup):
        self.obs_audio_setup = setup
        self.update_setup_status()

    def _setup_tips(self):
        """Consejos que mejoran los clips pero no son obligatorios."""
        settings = self.settings
        setup = getattr(self, "obs_audio_setup", None) or {}
        tips = []

        seconds = setup.get("replay_seconds")
        if seconds and seconds < 90:
            tips.append(
                f"Tu Replay Buffer guarda {seconds} s. Súbelo a 90–120 s "
                "(OBS > Ajustes > Salida) para que el clip incluya lo que "
                "pasó antes de la reacción."
            )

        if self.obs_controller.connected and setup.get("discord") == "no":
            tips.append(
                "Si juegas con amigos por Discord, añade en OBS una "
                "fuente «Captura de audio de aplicación» con Discord y "
                "llámala «Discord». Así la app pide más a sus risas que "
                "a las tuyas y salen menos clips donde tú no reaccionas."
            )

        gemini = settings.ai_judge_enabled and bool(settings.gemini_api_key)
        if (
            gemini and settings.auto_clip_enabled
            and settings.auto_clip_sensitivity != "alta"
        ):
            tips.append(
                "Con Gemini activo puedes poner la sensibilidad en Alta: "
                "salen más candidatos y Gemini se queda con los buenos."
            )

        return tips

    def open_setup_section(self, key):
        self.navigate(PAGE_SETTINGS)
        QTimer.singleShot(0, lambda: self.settings_page.scroll_to(key))

    def refresh_clips(self):

        self.clips = self.clip_library_service.get_all_clips()
        self.clips_list.clear()

        for clip in self.clips:

            item = QListWidgetItem(
                f"▶  {clip.name}\n"
                f"{clip.resolution} · "
                f"{clip.duration_formatted} · "
                f"{clip.file_size / (1024 * 1024):.1f} MB"
            )

            item.setData(
                Qt.ItemDataRole.UserRole,
                clip.id
            )

            item.setSizeHint(QSize(0, 100))

            if (
                clip.thumbnail_path
                and Path(clip.thumbnail_path).is_file()
            ):
                item.setIcon(QIcon(clip.thumbnail_path))

            self.clips_list.addItem(item)

    def play_selected_clip(self, item=None):

        if item is None:
            selected = self.clips_list.selectedItems()

            if not selected:
                QMessageBox.information(
                    self,
                    "Biblioteca de clips",
                    "Selecciona un clip primero."
                )
                return

            item = selected[0]

        clip_id = item.data(Qt.ItemDataRole.UserRole)

        clip = next(
            (clip for clip in self.clips if clip.id == clip_id),
            None
        )

        if clip is None or not clip.file_exists:
            QMessageBox.warning(
                self,
                "Clip no disponible",
                "No se encontró el archivo del clip."
            )
            return

        self.active_video_fps = (
            float(clip.fps)
            if clip.fps and clip.fps > 0
            else 30.0
        )

        self.media_player.stop()
        self.current_recording = None
        self.load_markers(None)

        self.media_player.setSource(
            QUrl.fromLocalFile(clip.path)
        )

        self.player_recording_label.setText(
            f"Reproduciendo clip: {clip.name}"
        )

        self.pages.setCurrentIndex(3)
        self.media_player.play()

        self.invalidate_timeline_thumbnails()

    def delete_selected_clip(self):

        selected = self.clips_list.selectedItems()

        if not selected:
            QMessageBox.information(
                self,
                "Biblioteca de clips",
                "Selecciona el clip que deseas eliminar."
            )
            return

        clip_id = selected[0].data(Qt.ItemDataRole.UserRole)

        clip = next(
            (clip for clip in self.clips if clip.id == clip_id),
            None
        )

        if clip is None:
            return

        answer = QMessageBox.question(
            self,
            "Eliminar clip",
            f"¿Deseas eliminar '{clip.name}'?\n\n"
            "Se eliminará el archivo de vídeo y su miniatura. "
            "La grabación original permanecerá intacta.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            # stop() no siempre suelta el archivo en Windows;
            # vaciar la fuente lo libera antes de borrarlo.
            self.media_player.stop()
            self.media_player.setSource(QUrl())
            self.invalidate_timeline_thumbnails()

            self.clip_library_service.delete_clip(clip)
            self.refresh_clips()

            QMessageBox.information(
                self,
                "Clip eliminado",
                "El clip se eliminó correctamente."
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Error",
                str(error)
            )
    
    def on_timeline_position_changed(self, position_ms):
        """Mover el reproductor desde la línea de tiempo."""
        self.media_player.setPosition(position_ms)

    def on_timeline_trim_changed(self, start_ms, end_ms):
        """Actualizar los controles de recorte desde la línea de tiempo."""
        self.trim_start.blockSignals(True)
        self.trim_end.blockSignals(True)

        try:
            self.trim_start.setValue(start_ms / 1000)
            self.trim_end.setValue(end_ms / 1000)
        finally:
            self.trim_start.blockSignals(False)
            self.trim_end.blockSignals(False)

    def sync_timeline_from_inputs(self):
        """Actualizar la línea de tiempo desde los controles numéricos."""
        self.timeline.set_trim(
            int(self.trim_start.value() * 1000),
            int(self.trim_end.value() * 1000)
        )
    
    # ------------------------------------------------------------------
    # Posición de la ventana
    # ------------------------------------------------------------------

    def place_on_screen(self):
        """Restaurar la última posición o centrar la ventana en la
        pantalla, siempre dentro del área visible (sin la barra de tareas)."""
        settings = QSettings("JorzonClips", "JorzonClips")
        geometry = settings.value("window/geometry")

        if geometry is not None and self.restoreGeometry(geometry):
            if self._title_bar_visible():
                return

        screen = (
            QGuiApplication.screenAt(self.geometry().center())
            or QGuiApplication.primaryScreen()
        )
        area = screen.availableGeometry()

        # Dejar margen para el marco y la barra de título de Windows.
        width = min(1250, area.width() - 40)
        height = min(780, area.height() - 80)

        self.setMinimumSize(
            min(self.minimumWidth(), width),
            min(self.minimumHeight(), height)
        )
        self.resize(width, height)

        self.move(
            area.x() + (area.width() - width) // 2,
            area.y() + max(40, (area.height() - height) // 2)
        )

    def _title_bar_visible(self):
        """Comprobar que la barra de título cae dentro de alguna pantalla."""
        frame = self.frameGeometry()
        geometry = self.geometry()
        title_height = max(30, geometry.top() - frame.top())
        title_bar = QRect(
            frame.left() + 40, frame.top(), max(1, frame.width() - 80),
            title_height
        )

        return any(
            screen.availableGeometry().contains(title_bar.center())
            and screen.availableGeometry().intersects(title_bar)
            for screen in QGuiApplication.screens()
        )

    def ensure_on_screen(self):
        """Tras mostrarse, meter la ventana en pantalla si quedó fuera."""
        if self.isMaximized() or self.isFullScreen():
            return

        screen = self.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        frame = self.frameGeometry()

        if area.contains(frame):
            return

        # Encoger si no cabe y desplazar dentro del área visible.
        extra_w = frame.width() - self.width()
        extra_h = frame.height() - self.height()

        if frame.width() > area.width() or frame.height() > area.height():
            self.setMinimumSize(
                min(self.minimumWidth(), area.width() - extra_w),
                min(self.minimumHeight(), area.height() - extra_h)
            )
            self.resize(
                min(self.width(), area.width() - extra_w),
                min(self.height(), area.height() - extra_h)
            )
            frame = self.frameGeometry()

        x = min(max(frame.left(), area.left()), area.right() - frame.width() + 1)
        y = min(max(frame.top(), area.top()), area.bottom() - frame.height() + 1)
        self.move(x, y)

    def save_window_geometry(self):
        QSettings("JorzonClips", "JorzonClips").setValue(
            "window/geometry", self.saveGeometry()
        )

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

        self.save_window_geometry()
        self.hotkeys.shutdown()
        self.obs_controller.shutdown()
        self.analysis_worker.stop()
        self.vod_worker.stop()

        self.timeline_thumbnail_timer.stop()

        # Evitar destruir QThreads todavía activos.
        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        for worker in list(self.timeline_thumbnail_workers):
            if worker.isRunning():
                worker.wait()

        super().closeEvent(event)

    
    def on_timeline_zoom_changed(self, zoom):
        """Modificar el nivel de zoom."""
        self.timeline.set_zoom(zoom)

        self.timeline_zoom_value.setText(
            f"{zoom}×"
        )

        self.update_timeline_scrollbar(
            self.timeline.view_start,
            self.timeline.max_view_start()
        )

    def update_timeline_scrollbar(
        self, view_start, max_start
    ):
        """Sincronizar la barra de desplazamiento."""
        self.timeline_scroll.blockSignals(True)

        try:
            self.timeline_scroll.setRange(
                0, max_start
            )
            self.timeline_scroll.setValue(
                view_start
            )

            self.timeline_scroll.setPageStep(
                max(
                    1,
                    self.timeline.visible_duration()
                )
            )

            self.timeline_scroll.setEnabled(
                max_start > 0
            )

        finally:
            self.timeline_scroll.blockSignals(False)

    def step_video_frame(self, direction):
        """Avanzar o retroceder aproximadamente un fotograma."""
        if self.media_player.source().isEmpty():
            return

        duration = self.media_player.duration()

        if duration <= 0:
            return

        fps = self.active_video_fps

        if fps <= 0:
            fps = 30.0

        frame_duration_ms = 1000.0 / fps

        # Detener la reproducción para editar.
        self.media_player.pause()

        current = self.media_player.position()

        # Evitar errores acumulados por redondeo.
        current_frame = round(
            current / frame_duration_ms
        )

        target_frame = current_frame + direction

        target_ms = round(
            target_frame * frame_duration_ms
        )

        target_ms = max(
            0, min(target_ms, duration)
        )

        self.media_player.setPosition(target_ms)

    def previous_frame(self):
        self.step_video_frame(-1)

    def next_frame(self):
        self.step_video_frame(1)

    # ------------------------------------------------------------------
    # OBS en vivo
    # ------------------------------------------------------------------

    def setup_obs(self):
        controller = self.obs_controller

        controller.connection_changed.connect(
            self.on_obs_connection_changed
        )
        controller.status_changed.connect(self.on_obs_status_changed)
        controller.replay_saved.connect(self.on_obs_replay_saved)
        controller.recording_finished.connect(
            self.on_obs_recording_finished
        )
        controller.marker_captured.connect(self.on_obs_marker_captured)
        controller.error.connect(self.on_obs_error)
        controller.highlight_detected.connect(self.on_highlight_detected)
        controller.auto_replay_saved.connect(self.on_auto_replay_saved)
        controller.camera_detected.connect(self.on_camera_detected)
        controller.audio_setup.connect(self.on_obs_audio_setup)
        self.settings_page.detect_camera_requested.connect(
            controller.detect_camera
        )
        self.update_camera_preview_image()

        worker = self.analysis_worker
        worker.started_clip.connect(self.on_analysis_started)
        worker.finished_clip.connect(self.on_analysis_finished)
        worker.failed_clip.connect(self.on_analysis_failed)
        worker.start()

        self.vod_worker.progress.connect(self.on_vod_progress)
        self.vod_worker.finished.connect(self.on_vod_finished)
        self.vod_worker.failed.connect(self.on_vod_failed)
        self.vod_worker.start()
        # Retomar los directos que quedaron sin analizar.
        for path, started_at in self.vod_repository.get_unfinished():
            self.start_vod_analysis(path, started_at, quiet=True)

        self.auto_clips_page.open_requested.connect(self.open_auto_clip)
        self.auto_clips_page.discard_requested.connect(
            self.set_auto_clip_discarded
        )
        self.auto_clips_page.short_requested.connect(self.create_short)
        self.auto_clips_page.like_requested.connect(self.like_auto_clip)

        controller.configure_auto(self.settings)
        self.refresh_auto_clips()

        # Retomar los análisis que quedaron a medias y reintentar
        # una vez los que fallaron (por ejemplo, por un error ya corregido).
        for clip in self.auto_clip_repository.get_unfinished():
            self.enqueue_analysis(clip)

        for clip in self.auto_clips:
            if clip.status == STATUS_ERROR and Path(clip.recording_path).is_file():
                clip.status = STATUS_PENDING
                clip.error = ""
                self.auto_clip_repository.update(clip)
                self.enqueue_analysis(clip)

        self.refresh_auto_clips()

        self.auto_clips_page.set_delete_mode(self.settings.delete_discarded)
        self.purge_discarded_clips()

        self.settings_page.saved.connect(self.on_settings_saved)
        self.settings_page.clear_cache_requested.connect(self.clear_cache)
        self.settings_page.forget_taste_requested.connect(self.forget_taste)
        self.settings_page.set_taste_counts(*self.taste_repository.counts())
        self.settings_page.set_cache_size(self.cleanup_service.cache_size())
        self.settings_page.reevaluate_requested.connect(self.reevaluate_auto_clips)
        self.settings_page.connect_requested.connect(
            lambda settings: controller.connect_to_obs(settings)
        )
        self.settings_page.disconnect_requested.connect(
            controller.disconnect_from_obs
        )

        self.hotkeys.activated.connect(self.on_global_hotkey)

        # Rutas ya gestionadas, para no importar dos veces
        # el mismo archivo si OBS avisa por dos vías.
        self.handled_obs_paths = set()

        self.update_obs_controls(False)
        self.apply_hotkeys()

        self.update_setup_status()

        if self.settings.obs_auto_connect:
            controller.connect_to_obs(self.settings, silent=True)

    def on_settings_saved(self, settings):
        reconnect_needed = (
            settings.obs_host != self.settings.obs_host
            or settings.obs_port != self.settings.obs_port
            or settings.obs_password != self.settings.obs_password
        )

        try:
            self.settings_store.save(settings)
        except OSError as error:
            self.settings_page.show_feedback(
                f"No se pudieron guardar los ajustes: {error}",
                error=True
            )
            return

        self.settings = settings
        self.obs_controller.configure_auto(settings)
        self.auto_clips_page.set_delete_mode(settings.delete_discarded)
        self.purge_discarded_clips()
        self.update_setup_status()
        hotkey_problem = self.apply_hotkeys()

        if hotkey_problem:
            self.settings_page.show_feedback(hotkey_problem, error=True)
        else:
            self.settings_page.show_feedback("Cambios guardados.")

        if reconnect_needed and self.obs_controller.connected:
            self.obs_controller.connect_to_obs(settings)

    def apply_hotkeys(self):
        """Registrar los atajos globales. Devuelve un error o None."""
        self.hotkeys.unregister_all()

        if not self.settings.hotkeys_enabled or not self.hotkeys.available:
            return None

        problems = []

        for name, text in (
            ("clip", self.settings.hotkey_clip),
            ("marker", self.settings.hotkey_marker),
        ):
            problem = self.hotkeys.register(name, text)

            if problem:
                problems.append(problem)

        return " ".join(problems) or None

    def on_global_hotkey(self, name):
        if name == "clip":
            self.obs_save_clip_now()
        elif name == "marker":
            self.obs_add_marker()

    def obs_save_clip_now(self):
        self.show_obs_message("Guardando clip en OBS…")
        self.obs_controller.save_clip_now()

    def obs_add_marker(self):
        self.obs_controller.add_marker()

    def update_obs_controls(self, connected):
        self.clip_now_button.setEnabled(connected)
        self.marker_button.setEnabled(connected)

        if not connected:
            self.replay_button.hide()
            self.obs_detail_label.setText("")

    def on_obs_connection_changed(self, connected, message):
        self.update_obs_controls(connected)
        if not connected:
            self.last_obs_status = {}
        self.update_setup_status()
        self.settings_page.set_connection_state(connected, message)

        if connected:
            self.obs_status_label.setText("● OBS: Conectado")
            self.obs_status_label.setStyleSheet(
                "color: #7BD88F; font-size: 12px;"
            )
            self.show_obs_message(message)
        else:
            self.auto_clips_page.set_live_status(
                "● Detección automática: sin conexión con OBS", False
            )
            self.obs_status_label.setText("● OBS: No conectado")
            self.obs_status_label.setStyleSheet(
                "color: #E9A34F; font-size: 12px;"
            )

    def on_obs_status_changed(self, status):
        details = []

        if status.get("recording"):
            seconds = status.get("record_ms", 0) // 1000
            hours, remainder = divmod(seconds, 3600)
            minutes, secs = divmod(remainder, 60)
            state = "en pausa" if status.get("record_paused") else "grabando"
            details.append(
                f"● {state} {hours:02}:{minutes:02}:{secs:02}"
            )
        else:
            details.append("Sin grabar")

        if not status.get("replay_available"):
            details.append("Replay Buffer desactivado en OBS")
        elif status.get("replay_active"):
            details.append("Replay Buffer activo")
        else:
            details.append("Replay Buffer detenido")

        if status.get("auto_enabled"):
            details.append("Clips automáticos activos")

        self.obs_detail_label.setText("\n".join(details))
        self.update_setup_status(status)
        self.update_live_detection(status)

        self.replay_button.setVisible(
            bool(status.get("replay_available"))
            and not status.get("replay_active")
        )
        self.marker_button.setEnabled(bool(status.get("recording")))

    def on_obs_replay_saved(self, path):
        key = self._normalize_path(path)

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        if not self.settings.auto_import_replays:
            self.show_obs_message(f"Clip guardado por OBS: {path}")
            return

        recording = self.import_obs_file(path)

        if recording is None:
            return

        self.show_obs_message(f"Clip importado: {recording.name}")

        exporting = bool(
            self.export_worker and self.export_worker.isRunning()
        )

        # No interrumpir una exportación en curso.
        if self.settings.auto_open_replays and not exporting:
            self.navigate(PAGE_EDITOR)
            self.load_recording(recording)

    def on_obs_recording_finished(self, path, started_at):
        key = self._normalize_path(path)

        assigned = 0

        if started_at:
            assigned = self.marker_repository.assign_pending(
                key, started_at
            )

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        if self.settings.vod_analysis_enabled:
            # El análisis del directo completo importa la grabación solo.
            self.start_vod_analysis(path, started_at)
            return

        if not self.settings.auto_import_recordings:
            if assigned:
                self.show_obs_message(
                    f"Grabación terminada con {assigned} marcador(es)."
                )
            return

        recording = self.import_obs_file(path)

        if recording is not None:
            extra = f" con {assigned} marcador(es)" if assigned else ""
            self.show_obs_message(
                f"Grabación importada{extra}: {recording.name}"
            )

    def on_obs_marker_captured(self, offset_seconds, started_at):
        self.marker_repository.create(
            Marker(
                id=None,
                offset_seconds=offset_seconds,
                recording_started_at=started_at,
            )
        )

        total = int(offset_seconds)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)

        self.show_obs_message(
            f"Marcador añadido en {hours:02}:{minutes:02}:{seconds:02}"
        )

    def on_obs_error(self, message):
        self.show_obs_message(message, timeout=10000)

        # Solo mostrar una ventana si la app está delante; durante
        # el juego no conviene robar el foco.
        if self.isActiveWindow():
            QMessageBox.warning(self, "OBS", message)

    def show_obs_message(self, message, timeout=6000):
        self.statusBar().showMessage(message, timeout)

    @staticmethod
    def _normalize_path(path):
        return str(Path(path).resolve())

    def import_obs_file(self, path):
        """Importar un archivo que acaba de guardar OBS."""
        normalized = self._normalize_path(path)

        existing = next(
            (rec for rec in self.recordings if rec.path == normalized),
            None
        )

        if existing:
            return existing

        try:
            recording = self.recording_service.import_recording(path)
        except Exception as error:
            self.on_obs_error(
                f"No se pudo importar {Path(path).name}: {error}"
            )
            return None

        self.recordings.insert(0, recording)
        self.refresh_recordings()

        return recording

    # ------------------------------------------------------------------
    # Marcadores en el editor
    # ------------------------------------------------------------------

    def load_markers(self, recording_path):
        self.current_markers = (
            self.marker_repository.get_by_recording(recording_path)
            if recording_path
            else []
        )

        self.timeline.set_markers(
            marker.offset_seconds * 1000
            for marker in self.current_markers
        )

        self.markers_combo.clear()

        if not self.current_markers:
            self.markers_combo.addItem("Sin marcadores")
            self.markers_combo.setEnabled(False)
            self.use_marker_button.setEnabled(False)
            return

        for index, marker in enumerate(self.current_markers, start=1):
            total = int(marker.offset_seconds)
            hours, remainder = divmod(total, 3600)
            minutes, seconds = divmod(remainder, 60)
            label = marker.label or f"Marcador {index}"

            self.markers_combo.addItem(
                f"{label} · {hours:02}:{minutes:02}:{seconds:02}",
                marker.offset_seconds
            )

        self.markers_combo.setEnabled(True)
        self.use_marker_button.setEnabled(True)

    def select_marker_fragment(self):
        offset = self.markers_combo.currentData()

        if offset is None:
            return

        duration = self.media_player.duration() / 1000

        if duration <= 0:
            return

        start = max(0.0, offset - self.settings.marker_seconds_before)
        end = min(duration, offset + self.settings.marker_seconds_after)

        if end <= start:
            return

        # Fijar primero el final para que el inicio
        # nunca quede por delante de él.
        self.trim_end.setValue(end)
        self.trim_start.setValue(start)
        self.sync_timeline_from_inputs()

        self.media_player.setPosition(int(start * 1000))

    # ------------------------------------------------------------------
    # Clips automáticos
    # ------------------------------------------------------------------

    def update_live_detection(self, status):
        page = self.auto_clips_page

        if not status.get("auto_enabled"):
            page.set_live_status(
                "● Detección automática desactivada (actívala en "
                "Configuración)", False
            )
            return

        if not status.get("replay_available"):
            page.set_live_status(
                "● Activa el Replay Buffer en OBS (Ajustes > Salida > "
                "Búfer de repetición) para guardar clips automáticos.",
                False
            )
            return

        audio = status.get("audio") or {}

        # Mostrar primero los micrófonos y después el resto.
        parts = []
        for name, info in sorted(
            audio.items(), key=lambda item: not item[1]["is_mic"]
        )[:3]:
            parts.append(
                f"{name}: {info['level']:.0f} dB "
                f"(umbral {info['threshold']:.0f} dB)"
            )

        replay = (
            "Replay Buffer activo" if status.get("replay_active")
            else "Replay Buffer detenido"
        )
        if not status.get("meters_ok"):
            page.set_live_status(
                "● No llega el audio de OBS: sin él no se detectan momentos. "
                "La app se reconecta sola; si sigue así, reinicia OBS. "
                f"{replay}",
                False,
            )
            return

        levels = " · ".join(parts)

        page.set_live_status(
            f"● Escuchando: {levels} · {replay}",
            bool(status.get("replay_active"))
        )

    def on_highlight_detected(self, info):
        self.show_obs_message(
            f"Momento detectado en {info['input_name']} "
            f"(+{info['peak_excess_db']:.0f} dB). Guardando clip…"
        )

    def on_auto_replay_saved(self, path, info):
        key = self._normalize_path(path)

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        recording = self.import_obs_file(path)

        if recording is None:
            return

        # Situar el momento dentro del archivo: el archivo termina
        # cuando se pidió guardarlo.
        seconds_before_save = info["requested_at"] - info["started_at"]
        trigger_start = max(0.0, recording.duration - seconds_before_save)
        trigger_end = max(
            trigger_start,
            recording.duration - (info["requested_at"] - info["ended_at"])
        )

        clip = self.auto_clip_repository.create(
            AutoClip(
                id=None,
                recording_path=recording.path,
                trigger_start=round(trigger_start, 2),
                trigger_end=round(trigger_end, 2),
                audio_score=round(info["audio_score"], 1),
                input_name=info["input_name"],
                is_mic=bool(info["is_mic"]),
                camera_rect=self.camera_rect_for_new_clip(info),
            )
        )

        self.show_obs_message(
            f"Clip automático guardado: {recording.name}. Analizando…"
        )

        self.refresh_auto_clips()
        self.enqueue_analysis(clip)

    def enqueue_analysis(self, clip, force_export=False, reuse_transcript=False,
                         verdict=None, preset=None, chunks=None):
        recording = next(
            (rec for rec in self.recordings if rec.path == clip.recording_path),
            None
        )

        if recording is None or not Path(clip.recording_path).is_file():
            clip.status = STATUS_ERROR
            clip.error = "No se encontró el archivo del clip."
            self.auto_clip_repository.update(clip)
            self.refresh_auto_clips()
            return

        settings = self.settings

        job = {
            "clip_id": clip.id,
            "path": clip.recording_path,
            "duration": recording.duration,
            "trigger_start": clip.trigger_start,
            "trigger_end": clip.trigger_end,
            "audio_score": clip.audio_score,
            "is_mic": clip.is_mic,
            "seconds_before": settings.auto_clip_seconds_before,
            "seconds_after": settings.auto_clip_seconds_after,
            "keep_score": settings.auto_clip_keep_score,
            "model": settings.whisper_model,
            "language": settings.whisper_language,
            "input_name": clip.input_name,
        }

        if preset is not None:
            job["preset"] = preset
        elif verdict is not None:
            job["verdict"] = verdict
            job["verdict_keep_score"] = settings.ai_keep_score
        elif settings.ai_judge_enabled and settings.gemini_api_key.strip():
            job["judge"] = {
                "api_key": settings.gemini_api_key.strip(),
                "model": settings.gemini_model.strip(),
                "keep_score": settings.ai_keep_score,
                "context": self.ai_context(),
            }

        if reuse_transcript and clip.words_json:
            try:
                job["transcript"] = json.loads(clip.words_json)
            except ValueError:
                pass

        if settings.short_auto_export or force_export:
            camera_rect = parse_rect(clip.camera_rect) or parse_rect(
                settings.camera_rect
            )
            job["export"] = {
                "output": str(
                    SHORTS_DIR / f"{Path(clip.recording_path).stem}_short.mp4"
                ),
                "layout": settings.short_layout,
                "camera_rect": camera_rect,
                "subtitles": settings.short_subtitles,
                "karaoke": settings.short_karaoke,
                "chunks": chunks,
                "use_gpu": True,
                "input_size": (recording.width, recording.height),
                "force": force_export,
                "previous": clip.short_path,
            }

        self.analysis_worker.enqueue(job)

        self.update_analysis_queue_label()

    def on_analysis_started(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        clip.status = STATUS_ANALYZING
        self.auto_clip_repository.update(clip)
        self.refresh_auto_clips()

    def on_analysis_finished(self, clip_id, result):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        # Si pediste el Short a mano, el clip cuenta como bueno.
        keep = result["keep"] or (result.get("forced") and result.get("short_path"))
        clip.status = STATUS_KEPT if keep else STATUS_DISCARDED
        clip.score = result["score"]
        clip.transcript = result["transcript"]
        clip.reasons = ", ".join(result["reasons"])
        clip.suggested_start = result["suggested_start"]
        clip.suggested_end = result["suggested_end"]
        clip.title = result.get("title") or ""
        clip.description = result.get("description") or ""
        clip.hashtags = " ".join(result.get("hashtags") or [])
        clip.error = ""
        clip.words_json = json.dumps(
            result.get("transcript_data") or {}, ensure_ascii=False
        )

        if result.get("short_path"):
            old_short = clip.short_path
            if old_short and Path(old_short) != Path(result["short_path"]):
                # Al rehacerlo con otro título: no dejar el anterior.
                self._release_player_if_using([old_short])
                self.cleanup_service.delete_short(old_short)
            clip.short_path = result["short_path"]
            try:
                self.clip_library_service.register_clip(
                    path=result["short_path"],
                    source_recording_path=clip.recording_path,
                )
                self.refresh_clips()
            except Exception as error:
                log.warning("No se pudo registrar el Short: %s", error)

        self.auto_clip_repository.update(clip)

        if result.get("export_error"):
            self.show_obs_message(
                f"No se pudo crear el Short: {result['export_error'][:200]}",
                12000
            )

        self.analysis_device = result.get("device") or self.analysis_device

        if not keep and self.settings.delete_discarded:
            self.delete_auto_clip_files(clip)
            self.show_obs_message(
                f"Clip descartado y borrado ({result['score']:.0f}/100): "
                f"{clip.title or Path(clip.recording_path).name}", 8000
            )
            return

        verdict = "bueno" if result["keep"] else "descartado"
        if result.get("judge_error"):
            self.show_obs_message(
                f"Clip analizado sin IA ({result['judge_error'][:120]}): "
                f"{verdict} ({result['score']:.0f}/100)", 10000
            )
        else:
            self.show_obs_message(
                f"Clip analizado: {verdict} ({result['score']:.0f}/100)"
            )

        self.refresh_auto_clips()

    def on_analysis_failed(self, clip_id, error):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        clip.status = STATUS_ERROR
        clip.error = error
        self.auto_clip_repository.update(clip)

        self.show_obs_message(
            f"No se pudo analizar un clip con Whisper: {error}", 10000
        )
        self.refresh_auto_clips()

    def update_analysis_queue_label(self):
        analyzing = sum(
            1 for clip in self.auto_clips
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING)
        )

        if analyzing:
            text = f"Analizando con Whisper: {analyzing} clip(s) en cola."
        else:
            text = "Todos los clips están analizados."

        if self.analysis_device:
            device = "GPU" if self.analysis_device == "cuda" else "CPU"
            text += f" Whisper usa la {device}."

        self.auto_clips_page.set_queue_status(text)

    def refresh_auto_clips(self):
        self.auto_clips = self.auto_clip_repository.get_all()

        thumbnails = {
            rec.path: rec.thumbnail_path for rec in self.recordings
        }

        self.auto_clips_page.set_clips(self.auto_clips, thumbnails)
        self.update_analysis_queue_label()

        self.update_statistics()

    def open_auto_clip(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)

        recording = next(
            (rec for rec in self.recordings
             if clip and rec.path == clip.recording_path),
            None
        )

        if recording is None or not recording.file_exists:
            QMessageBox.warning(
                self, "Clip no disponible",
                "No se encontró el archivo de este clip."
            )
            return

        self.navigate(PAGE_EDITOR)

        already_loaded = (
            self.current_recording is not None
            and self.current_recording.path == recording.path
            and self.media_player.duration() > 0
        )

        if clip.suggested_start is None:
            if not already_loaded:
                self.load_recording(recording)
            return

        if already_loaded:
            self.trim_end.setValue(clip.suggested_end)
            self.trim_start.setValue(clip.suggested_start)
            self.sync_timeline_from_inputs()
            self.media_player.setPosition(int(clip.suggested_start * 1000))
            return

        self.pending_trim = (clip.suggested_start, clip.suggested_end)
        self.load_recording(recording)

    def set_auto_clip_discarded(self, clip_id, discard):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        if discard and clip.status == STATUS_KEPT and clip.feedback != "bueno":
            # Era bueno para la IA y tú no lo quieres: aprenderlo. (Si
            # le diste 👍, lo borras porque ya lo usaste.)
            self.taste_repository.add(
                False, clip.title, self._clip_excerpt(clip), clip.score
            )
            self.settings_page.set_taste_counts(*self.taste_repository.counts())

        if discard and self.settings.delete_discarded:
            answer = QMessageBox.question(
                self,
                "Borrar clip",
                "Se borrará el vídeo de este clip, su Short y su miniatura. "
                "No se puede deshacer.\n\n¿Borrarlo?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.delete_auto_clip_files(clip)
            return

        if discard:
            clip.status = STATUS_DISCARDED
        elif clip.score is not None:
            clip.status = STATUS_KEPT
        else:
            # Recuperar un clip con error: volver a analizarlo.
            clip.status = STATUS_PENDING
            clip.error = ""
            self.auto_clip_repository.update(clip)
            self.enqueue_analysis(clip)
            self.refresh_auto_clips()
            return

        self.auto_clip_repository.update(clip)
        self.refresh_auto_clips()

    # ------------------------------------------------------------------
    # Directo completo
    # ------------------------------------------------------------------

    def ai_context(self):
        """Contexto del canal + ejemplos de tus gustos para Gemini."""
        return build_context(
            self.settings.ai_channel_context, self.taste_repository.recent()
        )

    @staticmethod
    def _clip_excerpt(clip):
        """Lo que se dice dentro del recorte (no todo el replay)."""
        try:
            data = json.loads(clip.words_json or "{}")
        except ValueError:
            data = {}
        start = clip.suggested_start or 0.0
        end = clip.suggested_end if clip.suggested_end is not None else 1e9
        text = " ".join(
            segment["text"] for segment in data.get("segments", [])
            if segment["end"] >= start and segment["start"] <= end
        ).strip()
        return text or clip.transcript

    def like_auto_clip(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)
        if clip is None or clip.feedback == "bueno":
            return
        clip.feedback = "bueno"
        self.auto_clip_repository.update(clip)
        self.taste_repository.add(
            True, clip.title, self._clip_excerpt(clip), clip.score
        )
        self.settings_page.set_taste_counts(*self.taste_repository.counts())
        self.show_obs_message("Anotado: la IA buscará más clips como este.")
        self.refresh_auto_clips()

    def forget_taste(self):
        self.taste_repository.clear()
        self.settings_page.set_taste_counts(0, 0)
        self.settings_page.show_feedback("Gustos olvidados.")

    def get_transcriber(self, model, language):
        with self._transcribers_lock:
            key = (model, language)
            if key not in self._transcribers:
                self._transcribers[key] = Transcriber(model, language)
            return self._transcribers[key]

    def start_vod_analysis(self, path, started_at=0.0, quiet=False):
        """Analizar una grabación completa con Whisper + Gemini."""
        settings = self.settings
        recording = self.import_obs_file(path)

        if recording is None or not Path(recording.path).is_file():
            self.vod_repository.set_status(
                self._normalize_path(path), VOD_ERROR,
                error="No se encontró la grabación.",
            )
            return

        if not settings.gemini_api_key.strip():
            self.vod_repository.add(recording.path, started_at)
            self.vod_repository.set_status(
                recording.path, VOD_ERROR, error="Falta la clave de Gemini."
            )
            self.show_obs_message(
                "Para analizar el directo completo hace falta la clave de "
                "Gemini (Configuración).", 10000
            )
            return

        self.vod_repository.add(recording.path, started_at)
        self.vod_repository.set_status(recording.path, VOD_RUNNING)

        durations = {rec.path: rec.duration for rec in self.recordings}
        existing = live_clip_offsets(
            [c for c in self.auto_clips if c.status != STATUS_DISCARDED],
            durations, started_at, recording.duration,
        )

        self.vod_worker.enqueue({
            "path": recording.path,
            "duration": recording.duration,
            "started_at": started_at,
            "existing": existing,
            "model": settings.whisper_model,
            "language": settings.whisper_language,
            "api_key": settings.gemini_api_key.strip(),
            "gemini_model": settings.gemini_model.strip(),
            "context": self.ai_context(),
            "max_moments": settings.vod_max_moments,
            "output_dir": str(VOD_CLIPS_DIR),
            "use_gpu": True,
        })

        text = f"Directo en cola para analizar: {recording.name}"
        self.auto_clips_page.set_vod_status(text)
        if not quiet:
            self.show_obs_message(text, 8000)

    def on_vod_progress(self, path, text):
        self.auto_clips_page.set_vod_status(f"{Path(path).name}: {text}")

    def on_vod_finished(self, path, result):
        moments = result.get("moments", [])
        created = 0

        for moment in moments:
            recording = self.import_obs_file(moment["file"])
            if recording is None:
                continue

            clip = self.auto_clip_repository.create(
                AutoClip(
                    id=None,
                    recording_path=recording.path,
                    trigger_start=round(moment["clip_start"], 2),
                    trigger_end=round(moment["clip_end"], 2),
                    audio_score=0.0,
                    input_name="Directo completo",
                    is_mic=False,
                    camera_rect=self.settings.camera_rect
                    if self.settings.camera_auto_detect else "",
                )
            )
            clip.title = moment["title"]
            clip.words_json = json.dumps(moment["transcript"], ensure_ascii=False)
            self.auto_clip_repository.update(clip)

            verdict = {
                key: moment.get(key)
                for key in ("score", "keep", "category", "title", "reason",
                            "description", "hashtags")
            }
            verdict["start"] = moment["clip_start"]
            verdict["end"] = moment["clip_end"]
            self.enqueue_analysis(clip, reuse_transcript=True, verdict=verdict)
            created += 1

        self.vod_repository.set_status(path, VOD_DONE, moments=created)
        log.info("Directo analizado: %s, %d clips", Path(path).name, created)

        deleted = ""
        if self.settings.vod_delete_after and created == len(moments):
            self._release_player_if_using([path])
            freed = self.cleanup_service.delete_recording(path)
            self.recordings = self.recording_service.get_all_recordings()
            self.refresh_recordings()
            deleted = f" Grabación completa borrada ({freed / 1e9:.1f} GB)."

        text = (
            f"Directo analizado: {created} momento(s) elegidos por Gemini."
            + deleted
        )
        self.auto_clips_page.set_vod_status(text)
        self.show_obs_message(text, 12000)
        self.refresh_auto_clips()

    def on_vod_failed(self, path, error):
        self.vod_repository.set_status(path, VOD_ERROR, error=error)
        text = (
            f"No se pudo analizar el directo {Path(path).name}: {error[:200]}. "
            "La grabación no se ha borrado; puedes reintentarlo desde "
            "Grabaciones."
        )
        self.auto_clips_page.set_vod_status(text)
        self.show_obs_message(text, 15000)

    def analyze_selected_recording(self):
        item = self.library_list.currentItem()
        if item is None:
            QMessageBox.information(
                self, "Analizar directo",
                "Selecciona la grabación que quieres analizar."
            )
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if self.settings.vod_delete_after:
            answer = QMessageBox.question(
                self, "Analizar directo",
                "Gemini elegirá los mejores momentos y se crearán sus "
                "clips. Después, la grabación completa se borrará "
                "(puedes cambiarlo en Configuración).\n\n¿Continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.start_vod_analysis(path, self.vod_repository.get_started_at(path))
        self.navigate(PAGE_AUTO)

    # ------------------------------------------------------------------
    # Limpieza
    # ------------------------------------------------------------------

    def _release_player_if_using(self, paths):
        """Windows no deja borrar un vídeo abierto en el reproductor."""
        current = self.media_player.source().toLocalFile()
        if current and any(
            path and Path(current) == Path(path) for path in paths
        ):
            self.media_player.stop()
            self.media_player.setSource(QUrl())
            self.invalidate_timeline_thumbnails()
            self.current_recording = None

    def delete_auto_clip_files(self, clip):
        self._release_player_if_using([clip.recording_path, clip.short_path])
        try:
            self.cleanup_service.delete_auto_clip(clip)
        except Exception as error:
            log.exception("No se pudo borrar el clip %s", clip.id)
            self.show_obs_message(f"No se pudo borrar el clip: {error}", 10000)

        self.recordings = self.recording_service.get_all_recordings()
        self.refresh_recordings()
        self.refresh_clips()
        self.refresh_auto_clips()
        self.update_statistics()

    def purge_discarded_clips(self):
        """Borrar los descartados que quedaron de antes."""
        if not self.settings.delete_discarded:
            return
        for clip in self.auto_clip_repository.get_all():
            if clip.status == STATUS_DISCARDED:
                self.delete_auto_clip_files(clip)

    def clear_cache(self):
        self.invalidate_timeline_thumbnails()
        freed = self.cleanup_service.clear_cache()
        self.settings_page.set_cache_size(self.cleanup_service.cache_size())
        self.settings_page.show_feedback(
            f"Caché vaciada: {freed / 1e6:.1f} MB liberados."
        )

    # ------------------------------------------------------------------
    # Shorts verticales y cámara
    # ------------------------------------------------------------------

    def camera_rect_for_new_clip(self, info):
        """Posición de la cámara para un clip recién guardado."""
        rect = info.get("camera_rect") if self.settings.camera_auto_detect else None

        if rect:
            text = format_rect(rect)

            # Recordar la última posición detectada.
            if text != self.settings.camera_rect:
                self.update_camera_setting(rect)

            return text

        return self.settings.camera_rect

    def update_camera_setting(self, rect, message=None):
        from dataclasses import replace

        self.settings = replace(self.settings, camera_rect=format_rect(rect))

        try:
            self.settings_store.save(self.settings)
        except OSError as error:
            log.warning("No se pudo guardar la posición de la cámara: %s", error)

        self.settings_page.load(self.settings)
        self.settings_page.set_camera_rect(rect, message)
        self.update_setup_status()

    def on_camera_detected(self, rect, name):
        if rect:
            self.update_camera_setting(
                rect, f"Cámara detectada en OBS: {name}"
            )
            self.update_camera_preview_image()
            self.show_obs_message(f"Cámara detectada: {name}")
        else:
            self.settings_page.camera_status_label.setText(
                "No encontré ninguna cámara en la escena actual de OBS. "
                "Pon activa la escena del directo y vuelve a probar, o "
                "ajusta la posición a mano."
            )

    def update_camera_preview_image(self):
        """Usar la miniatura de la grabación más reciente como ejemplo."""
        for recording in self.recordings:
            if recording.thumbnail_path and Path(recording.thumbnail_path).is_file():
                self.settings_page.set_preview_image(recording.thumbnail_path)
                return

    def reevaluate_auto_clips(self):
        """Volver a juzgar todos los clips automáticos (con IA si hay clave)."""
        count = 0
        for clip in self.auto_clip_repository.get_all():
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING):
                continue
            if not Path(clip.recording_path).is_file():
                continue
            clip.status = STATUS_PENDING
            clip.error = ""
            self.auto_clip_repository.update(clip)
            self.enqueue_analysis(clip, reuse_transcript=bool(clip.words_json))
            count += 1

        self.refresh_auto_clips()

        judge = (
            "con Gemini"
            if self.settings.ai_judge_enabled and self.settings.gemini_api_key
            else "con las reglas (sin clave de Gemini)"
        )
        self.settings_page.show_feedback(
            f"Reevaluando {count} clips {judge}. Mira la página "
            "Clips automáticos."
        )

    def create_short(self, clip_id):
        """Crear (o rehacer) el Short de un clip automático."""
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        if (
            self.settings.short_layout == "camara"
            and not parse_rect(clip.camera_rect)
            and not parse_rect(self.settings.camera_rect)
        ):
            QMessageBox.information(
                self,
                "Falta la cámara",
                "Configura la posición de tu cámara en Configuración > "
                "Formato vertical. Mientras tanto se usará el fondo "
                "desenfocado."
            )

        chunks = None
        if self.settings.short_subtitles:
            chunks = self._review_subtitles(clip)
            if chunks is False:
                return

        preset = None
        if clip.score is not None and clip.suggested_start is not None:
            # Ya juzgado: conservar nota, recorte y textos.
            preset = {
                "score": clip.score,
                "keep": clip.status == STATUS_KEPT,
                "suggested_start": clip.suggested_start,
                "suggested_end": clip.suggested_end,
                "reasons": [clip.reasons] if clip.reasons else [],
                "title": clip.title,
                "description": clip.description,
                "hashtags": clip.hashtags.split(),
            }

        clip.status = STATUS_PENDING
        self.auto_clip_repository.update(clip)

        self.enqueue_analysis(
            clip, force_export=True, reuse_transcript=bool(clip.words_json),
            preset=preset, chunks=chunks,
        )
        self.refresh_auto_clips()
        self.show_obs_message("Creando el Short…")

    def _review_subtitles(self, clip):
        """Enseñar los subtítulos para corregirlos antes del Short.

        Devuelve las frases (o None si no hay qué revisar) y False si
        cancelas.
        """
        if not clip.words_json or clip.suggested_start is None:
            return None
        try:
            transcript = json.loads(clip.words_json)
        except ValueError:
            return None

        words = [
            word
            for segment in transcript.get("segments", [])
            for word in segment.get("words", [])
        ]
        start, end = clip.suggested_start, clip.suggested_end
        original = phrase_chunks(words, start, end)

        chunks = original
        if clip.subtitles_json:
            try:
                saved = json.loads(clip.subtitles_json)
            except ValueError:
                saved = []
            if saved:
                # Lo corregido manda; fuera de ese tramo, lo de Whisper.
                first, last = saved[0]["start"], saved[-1]["end"]
                chunks = sorted(
                    saved + [
                        chunk for chunk in original
                        if chunk["end"] <= first or chunk["start"] >= last
                    ],
                    key=lambda chunk: chunk["start"],
                )

        if not chunks:
            return None

        dialog = SubtitleEditorDialog(
            chunks, start, original=original, title=clip.title, parent=self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        edited = dialog.chunks()
        clip.subtitles_json = json.dumps(edited, ensure_ascii=False)
        self.auto_clip_repository.update(clip)
        return edited

def main():

    setup_logging()
    log.info("Jorzon Clips iniciado")

    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)

    window = JorzonClips()
    window.place_on_screen()
    window.show()

    # El marco de Windows solo se conoce tras mostrar la ventana.
    QTimer.singleShot(0, window.ensure_on_screen)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
