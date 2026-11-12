
import sys
from pathlib import Path

from PySide6.QtCore import Qt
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
)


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

        self.recordings = []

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
        self.pages.addWidget(
            self.create_placeholder("Editor",
                                    "Aquí construiremos el editor de vídeo.")
        )
        self.pages.addWidget(
            self.create_placeholder("Configuración",
                                    "Aquí configuraremos OBS, IA y exportación.")
        )

        root.addWidget(sidebar)
        root.addWidget(self.pages, 1)

        self.setCentralWidget(central)

        self.navigate(0)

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

        button = QPushButton("+ Importar grabación")
        button.setObjectName("primary")
        button.clicked.connect(self.import_recording)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(15)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.library_list, 1)

        return page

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

        for file_path in files:

            path = Path(file_path)

            if any(item["path"] == str(path) for item in self.recordings):
                continue

            recording = {
                "name": path.name,
                "path": str(path),
            }

            self.recordings.append(recording)

            self.recent_list.addItem(
                QListWidgetItem(f"▶  {path.name}")
            )

            self.library_list.addItem(
                QListWidgetItem(f"▶  {path.name}\n{path}")
            )

        self.empty_label.hide()
        self.recent_list.show()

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
