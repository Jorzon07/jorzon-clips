
import sys

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QLabel,
)

from PySide6.QtCore import Qt


class JorzonClips(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Jorzon Clips")
        self.resize(1200, 750)

        self.setStyleSheet("""
            QMainWindow {
                background-color: #111318;
            }

            QLabel {
                color: #FFFFFF;
                font-family: Segoe UI;
            }
        """)

        self.setup_ui()

    def setup_ui(self):

        central = QWidget()
        layout = QVBoxLayout(central)

        title = QLabel("JORZON CLIPS")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("""
            font-size: 32px;
            font-weight: bold;
            color: #F28C28;
        """)

        subtitle = QLabel(
            "AI-powered Gaming Clip Editor"
        )
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        status = QLabel(
            "Bienvenido. Tu estudio de clips está listo."
        )
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addStretch()
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(30)
        layout.addWidget(status)
        layout.addStretch()

        self.setCentralWidget(central)


def main():

    app = QApplication(sys.argv)

    window = JorzonClips()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
