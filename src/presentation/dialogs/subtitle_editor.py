"""Revisar y corregir los subtítulos antes de crear el Short."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from src.domain.services.subtitles import retime_chunk


def _clock(seconds):
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


class SubtitleEditorDialog(QDialog):
    """Tabla con cada frase: se puede cambiar el texto o quitarla.

    chunks: frases con tiempos del archivo (formato de phrase_chunks).
    clip_start: inicio del Short, para mostrar los tiempos desde 0.
    original: frases de Whisper sin tocar (botón "Restaurar").
    """

    def __init__(self, chunks, clip_start, original=None, title="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Revisar subtítulos")
        self.resize(560, 560)
        self._clip_start = float(clip_start)
        self._original = list(original or chunks)

        layout = QVBoxLayout(self)

        heading = QLabel(title or "Subtítulos del Short")
        heading.setObjectName("section_title")
        hint = QLabel(
            "Corrige lo que Whisper entendió mal (doble clic en el texto). "
            "Deja una frase vacía o pulsa «Quitar frase» para que no salga."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Momento", "Texto"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )

        remove_button = QPushButton("Quitar frase")
        remove_button.setObjectName("secondary")
        remove_button.clicked.connect(self._remove_selected)
        restore_button = QPushButton("Restaurar original")
        restore_button.setObjectName("secondary")
        restore_button.clicked.connect(lambda: self._load(self._original))
        cancel_button = QPushButton("Cancelar")
        cancel_button.setObjectName("secondary")
        cancel_button.clicked.connect(self.reject)
        self.accept_button = QPushButton("Crear Short")
        self.accept_button.setObjectName("primary")
        self.accept_button.setDefault(True)
        self.accept_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addWidget(remove_button)
        buttons.addWidget(restore_button)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.accept_button)

        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

        self._load(chunks)

    def _load(self, chunks):
        self._chunks = list(chunks)
        self.table.setRowCount(0)
        for chunk in self._chunks:
            row = self.table.rowCount()
            self.table.insertRow(row)
            time_item = QTableWidgetItem(
                _clock(chunk["start"] - self._clip_start)
            )
            time_item.setFlags(time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, time_item)
            self.table.setItem(row, 1, QTableWidgetItem(chunk["text"]))

    def _remove_selected(self):
        rows = sorted(
            {index.row() for index in self.table.selectedIndexes()}, reverse=True
        )
        for row in rows:
            self.table.removeRow(row)
            del self._chunks[row]

    def chunks(self):
        """Frases corregidas (las vacías se quitan)."""
        result = []
        for row, chunk in enumerate(self._chunks):
            item = self.table.item(row, 1)
            edited = retime_chunk(chunk, item.text() if item else "")
            if edited is not None:
                result.append(edited)
        return result
