"""Textos del vídeo de YouTube listos para copiar."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


def _clock(seconds):
    seconds = int(round(seconds or 0))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


class YoutubeResultDialog(QDialog):

    def __init__(self, result, parent=None):
        super().__init__(parent)
        self._path = Path(result.get("file", ""))
        self.setWindowTitle("Vídeo para YouTube")
        self.resize(680, 620)

        layout = QVBoxLayout(self)

        info = QLabel(
            f"{self._path.name} · {_clock(result.get('duration'))} · "
            f"{len(result.get('chapters') or [])} capítulos"
        )
        info.setObjectName("muted")
        info.setWordWrap(True)

        self.title_input = QLineEdit(result.get("title", ""))
        self.description_input = QPlainTextEdit(result.get("description", ""))
        self.tags_input = QLineEdit(", ".join(result.get("tags") or []))
        self.thumbnail_input = QLineEdit(result.get("thumbnail_text", ""))
        self.thumbnail_input.setToolTip(
            "Texto que Gemini propone para la miniatura"
        )

        form = QFormLayout()
        form.addRow("Título", self._with_copy(self.title_input, self.title_input.text))
        form.addRow("Descripción", self.description_input)
        form.addRow("", self._copy_button(self.description_input.toPlainText))
        form.addRow("Etiquetas", self._with_copy(self.tags_input, self.tags_input.text))
        form.addRow("Miniatura", self.thumbnail_input)

        open_button = QPushButton("▶ Ver vídeo")
        open_button.setObjectName("primary")
        open_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))
        )
        folder_button = QPushButton("Abrir carpeta")
        folder_button.setObjectName("secondary")
        folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self._path.parent))
            )
        )
        close_button = QPushButton("Cerrar")
        close_button.setObjectName("secondary")
        close_button.clicked.connect(self.close)

        buttons = QHBoxLayout()
        buttons.addWidget(open_button)
        buttons.addWidget(folder_button)
        buttons.addStretch()
        buttons.addWidget(close_button)

        layout.addWidget(info)
        layout.addLayout(form, 1)
        layout.addLayout(buttons)

    def _copy_button(self, getter):
        button = QPushButton("Copiar")
        button.setObjectName("secondary")
        button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(getter())
        )
        return button

    def _with_copy(self, widget, getter):
        row = QHBoxLayout()
        row.addWidget(widget, 1)
        row.addWidget(self._copy_button(getter))
        return row
