"""Textos y miniaturas del vídeo de YouTube, listos para copiar."""

import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)

from src.infrastructure.media.thumbnail_maker import recompose_thumbnails

THUMB_PREVIEW = QSize(256, 144)


def _clock(seconds):
    seconds = int(round(seconds or 0))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


class YoutubeResultDialog(QDialog):

    def __init__(self, result, parent=None):
        super().__init__(parent)
        self._result = dict(result)
        self._path = Path(result.get("file", ""))
        self.setWindowTitle("Vídeo para YouTube")
        self.resize(860, 760)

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
        redo_button = QPushButton("Rehacer miniaturas")
        redo_button.setObjectName("secondary")
        redo_button.setToolTip("Vuelve a crear las miniaturas con este texto")
        redo_button.clicked.connect(self.redo_thumbnails)
        thumbnail_row = QHBoxLayout()
        thumbnail_row.addWidget(self.thumbnail_input, 1)
        thumbnail_row.addWidget(redo_button)
        form.addRow("Texto miniatura", thumbnail_row)

        self.thumbnail_buttons = []
        thumbnails = QHBoxLayout()
        for _ in range(3):
            button = QToolButton()
            button.setIconSize(THUMB_PREVIEW)
            button.setToolTip("Abrir la miniatura")
            button.clicked.connect(
                lambda _=False, b=button: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(b.property("path")))
                )
            )
            button.hide()
            thumbnails.addWidget(button)
            self.thumbnail_buttons.append(button)
        thumbnails.addStretch()
        form.addRow("Miniaturas", thumbnails)
        self._show_thumbnails(result.get("thumbnails") or [])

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

    def _show_thumbnails(self, paths):
        paths = [p for p in paths if Path(p).is_file()]
        for button, path in zip(self.thumbnail_buttons, paths + [None] * 3):
            if path is None:
                button.hide()
                continue
            pixmap = QPixmap(str(path)).scaled(
                THUMB_PREVIEW, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            button.setIcon(QIcon(pixmap))
            button.setProperty("path", str(path))
            button.show()

    def redo_thumbnails(self):
        folder = self._result.get("thumbnail_folder")
        if not folder:
            return
        text = self.thumbnail_input.text().strip()
        paths = recompose_thumbnails(folder, text)
        self._result["thumbnail_text"] = text
        self._result["thumbnails"] = paths
        self._show_thumbnails(paths)
        # Recordar el texto nuevo para la próxima vez.
        meta = self._path.with_suffix(".json")
        if meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                data.update(thumbnail_text=text, thumbnails=paths)
                meta.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except (OSError, ValueError):
                pass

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
