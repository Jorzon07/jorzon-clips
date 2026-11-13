
import sys
from pathlib import Path
from src.application.recording_service import RecordingService
from PySide6.QtGui import QIcon

from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtWidgets import (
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
)

from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget

APP_NAME = "Jorzon Clips"

STYLE = """
* {
    font-family: "Segoe UI";
}

QMainWindow, QWidget#central {
    background-color: #111318;
    color: #F1F1F1;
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

QLabel#section_title {
    font-size: 16px;
    font-weight: bold;
}
"""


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

        self.setWindowTitle(APP_NAME)
        self.resize(1250, 780)
        self.setMinimumSize(950, 650)
        self.setStyleSheet(STYLE)

        self.setup_ui()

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
            ("Dashboard", 0),
            ("Grabaciones", 1),
            ("Clips destacados", 2),
            ("Editor", 3),
            ("Configuración", 4),
        ]

        self.nav_buttons = []

        for name, index in navigation:

            button = QPushButton(name)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, i=index: self.navigate(i)
            )

            side_layout.addWidget(button)
            self.nav_buttons.append(button)

        side_layout.addStretch()

        obs_status = QLabel("● OBS: No conectado")
        obs_status.setStyleSheet("color: #E9A34F; font-size: 12px;")

        side_layout.addWidget(obs_status)

        version = QLabel("JORZON CLIPS · v0.1.0")
        version.setObjectName("muted")
        side_layout.addWidget(version)

        # Main pages
        self.pages.addWidget(self.create_dashboard())
        self.pages.addWidget(self.create_recordings_page())
        self.pages.addWidget(
            self.create_placeholder("Clips destacados",
                                    "Aquí aparecerán los momentos detectados por IA.")
        )
        self.pages.addWidget(self.create_editor_page())
        self.pages.addWidget(
            self.create_placeholder("Configuración",
                                    "Aquí configuraremos OBS, IA y exportación.")
        )

        root.addWidget(sidebar)
        root.addWidget(self.pages, 1)

        self.setCentralWidget(central)

        self.navigate(0)

        self.refresh_recordings()

    def create_dashboard(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(20)

        header = QHBoxLayout()

        title_box = QVBoxLayout()

        title = QLabel("Dashboard")
        title.setObjectName("page_title")

        subtitle = QLabel(
            "Bienvenido a tu centro de producción de clips."
        )
        subtitle.setObjectName("muted")

        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        import_button = QPushButton("+ Importar grabación")
        import_button.setObjectName("primary")
        import_button.clicked.connect(self.import_recording)

        header.addLayout(title_box)
        header.addStretch()
        header.addWidget(import_button)

        layout.addLayout(header)

        # Statistics
        stats = QHBoxLayout()
        stats.setSpacing(15)

        self.recordings_stat = StatCard(
            "GRABACIONES", "0", "Vídeos importados"
        )

        self.clips_stat = StatCard(
            "CLIPS", "0", "Momentos detectados"
        )

        self.analysis_stat = StatCard(
            "ANÁLISIS IA", "0", "Análisis completados"
        )

        stats.addWidget(self.recordings_stat)
        stats.addWidget(self.clips_stat)
        stats.addWidget(self.analysis_stat)

        layout.addLayout(stats)

        # Main content
        content = QHBoxLayout()
        content.setSpacing(15)

        library_card = QFrame()
        library_card.setObjectName("card")

        library_layout = QVBoxLayout(library_card)

        section = QLabel("Grabaciones recientes")
        section.setObjectName("section_title")

        self.recent_list = QListWidget()
        self.recent_list.setAlternatingRowColors(False)
        self.recent_list.setIconSize(QSize(120, 68))
        self.recent_list.setSpacing(5)
        self.recent_list.itemDoubleClicked.connect(
            self.play_selected_recording
        )

        self.empty_label = QLabel(
            "Todavía no tienes grabaciones.\n"
            "Importa un vídeo de OBS para comenzar."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setObjectName("muted")

        library_layout.addWidget(section)
        library_layout.addWidget(self.empty_label)
        library_layout.addWidget(self.recent_list)

        self.empty_label.show()
        self.recent_list.hide()

        ai_card = QFrame()
        ai_card.setObjectName("card")
        ai_card.setFixedWidth(280)

        ai_layout = QVBoxLayout(ai_card)

        ai_title = QLabel("Motor de inteligencia artificial")
        ai_title.setObjectName("section_title")

        ai_description = QLabel(
            "El motor IA analizará tus directos para encontrar:\n\n"
            "• Reacciones y momentos emocionantes.\n"
            "• Gritos, risas y cambios de intensidad.\n"
            "• Frases interesantes.\n"
            "• Eventos destacados del gameplay."
        )
        ai_description.setWordWrap(True)
        ai_description.setObjectName("muted")

        ai_status = QLabel("● Motor IA pendiente de configuración")
        ai_status.setStyleSheet("color: #E9A34F;")

        ai_layout.addWidget(ai_title)
        ai_layout.addSpacing(10)
        ai_layout.addWidget(ai_description)
        ai_layout.addStretch()
        ai_layout.addWidget(ai_status)

        content.addWidget(library_card, 1)
        content.addWidget(ai_card)

        layout.addLayout(content, 1)

        return page

    def create_recordings_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)

        title = QLabel("Biblioteca de grabaciones")
        title.setObjectName("page_title")

        description = QLabel(
            "Administra las grabaciones importadas desde OBS."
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
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.library_list, 1)

        return page

    def create_editor_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        title = QLabel("Reproductor de grabaciones")
        title.setObjectName("page_title")

        description = QLabel(
            "Visualiza tus grabaciones antes de comenzar a editarlas."
        )
        description.setObjectName("muted")

        self.player_video = QVideoWidget()
        self.player_video.setMinimumSize(640, 360)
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

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(
            self.media_player.setPosition
        )

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("muted")

        controls.addWidget(self.play_button)
        controls.addWidget(self.position_slider, 1)
        controls.addWidget(self.time_label)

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

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(self.player_video, 1)
        layout.addLayout(controls)
        layout.addLayout(volume_layout)
        layout.addWidget(self.player_recording_label)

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

        self.media_player.stop()

        self.media_player.setSource(
            QUrl.fromLocalFile(recording.path)
        )

        self.player_recording_label.setText(
            f"Reproduciendo: {recording.name}"
        )

        self.media_player.play()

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

    def update_player_duration(self, duration):

        self.position_slider.setRange(0, duration)
        self.update_time_label()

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

        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    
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

        self.recent_list.clear()
        self.library_list.clear()

        for recording in self.recordings:

            recent_item = QListWidgetItem(
                f"▶  {recording.name}\n"
                f"{recording.resolution} · "
                f"{recording.duration_formatted}"
            )

            recent_item.setData(
                Qt.ItemDataRole.UserRole,
                recording.path
            )

            recent_item.setSizeHint(QSize(0, 100))

            if (
                recording.thumbnail_path
                and Path(recording.thumbnail_path).is_file()
            ):
                recent_item.setIcon(
                    QIcon(recording.thumbnail_path)
                )

            self.recent_list.addItem(recent_item)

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

            recent_item.setSizeHint(QSize(0, 100))

            if (
                recording.thumbnail_path
                and Path(recording.thumbnail_path).is_file()
            ):
                library_item.setIcon(
                    QIcon(recording.thumbnail_path)
                )

            self.library_list.addItem(library_item)

        has_recordings = bool(self.recordings)

        self.empty_label.setVisible(not has_recordings)
        self.recent_list.setVisible(has_recordings)

        self.update_statistics()

    def update_statistics(self):

        count = len(self.recordings)

        value_label = self.recordings_stat.findChild(
            QLabel, "card_value"
        )

        if value_label:
            value_label.setText(str(count))


def main():

    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)

    window = JorzonClips()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
