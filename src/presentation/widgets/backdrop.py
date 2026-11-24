"""Fondo de la ventana: morado oscuro con dos brillos suaves."""

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QWidget

from src.presentation.window.style import PALETTE


def _glow(painter, center, radius, color):
    gradient = QRadialGradient(center, radius)
    inner = QColor(color)
    inner.setAlpha(150)
    outer = QColor(color)
    outer.setAlpha(0)
    gradient.setColorAt(0.0, inner)
    gradient.setColorAt(1.0, outer)
    painter.fillRect(painter.window(), gradient)


class Backdrop(QWidget):

    def paintEvent(self, event):
        painter = QPainter(self)
        width, height = self.width(), self.height()
        painter.fillRect(self.rect(), QColor(PALETTE["bg"]))
        _glow(
            painter, QPointF(width * 0.82, -height * 0.12),
            max(width, height) * 0.55, PALETTE["bg_glow_1"],
        )
        _glow(
            painter, QPointF(0, height * 1.1),
            max(width, height) * 0.45, PALETTE["bg_glow_2"],
        )
