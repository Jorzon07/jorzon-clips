"""Medidores de audio en vivo con la línea del umbral."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from src.presentation.window.style import PALETTE

MIN_DB = -60.0


def _fraction(db):
    return max(0.0, min(1.0, (db - MIN_DB) / -MIN_DB))


class AudioMeters(QWidget):
    """Una barra por fuente: nivel actual y umbral para guardar clip."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sources = []
        self.setMinimumHeight(42)

    def set_levels(self, audio, limit=3):
        """audio: {nombre: {"level": dB, "threshold": dB, "is_mic": bool}}"""
        # Primero tu micro, luego Discord y el juego. Las fuentes que
        # llevan todo el rato en silencio (p. ej. el audio del
        # escritorio silenciado) no ocupan hueco.
        priority = {"mic": 0, "friend": 1, "game": 2}
        items = list((audio or {}).items())
        sounding = [item for item in items if item[1].get("active", True)]
        ordered = sorted(
            sounding or items,
            key=lambda item: (
                0 if item[1].get("is_mic") else
                priority.get(item[1].get("role"), 3)
            ),
        )[:limit]
        self._sources = [
            (name, info.get("level", MIN_DB), info.get("threshold"))
            for name, info in ordered
        ]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if not self._sources:
            painter.setPen(QColor(PALETTE["muted"]))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignVCenter,
                "Sin audio de OBS todavía",
            )
            return

        gap = 18
        count = len(self._sources)
        width = (self.width() - gap * (count - 1)) / count
        font = painter.font()
        font.setPointSizeF(9)
        painter.setFont(font)

        for index, (name, level, threshold) in enumerate(self._sources):
            x = index * (width + gap)
            label = QRectF(x, 0, width, 18)
            painter.setPen(QColor(PALETTE["muted"]))
            short_name = painter.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideRight, int(max(10, width - 52))
            )
            painter.drawText(label, Qt.AlignmentFlag.AlignLeft, short_name)
            painter.drawText(
                label, Qt.AlignmentFlag.AlignRight, f"{level:.0f} dB"
            )

            bar = QRectF(x, 26, width, 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 22))
            painter.drawRoundedRect(bar, 3, 3)

            filled = QRectF(bar)
            filled.setWidth(width * _fraction(level))
            gradient = QLinearGradient(bar.topLeft(), bar.topRight())
            gradient.setColorAt(0, QColor(PALETTE["green"]))
            gradient.setColorAt(1, QColor(PALETTE["yellow"]))
            painter.setBrush(gradient)
            painter.drawRoundedRect(filled, 3, 3)

            if threshold is not None:
                tx = x + width * _fraction(threshold)
                painter.setPen(QPen(QColor(PALETTE["pink"]), 2))
                painter.drawLine(int(tx), 22, int(tx), 36)
