"""Dibujitos de cada formato de exportación para el Editor."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap

from src.presentation.window.style import PALETTE


def format_icon(kind, scale=2):
    """kind: "horizontal", "crop", "blur" o "camera"."""
    width, height = 52, 36
    pixmap = QPixmap(width * scale, height * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    light = QColor(255, 255, 255, 110)

    if kind == "horizontal":
        painter.setBrush(light)
        painter.drawRoundedRect(QRectF(4, 6, 44, 25), 4, 4)
    else:
        rect = QRectF(16, 1, 20, 34)
        if kind == "blur":
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, QColor(255, 255, 255, 40))
            gradient.setColorAt(0.5, QColor(255, 255, 255, 120))
            gradient.setColorAt(1, QColor(255, 255, 255, 40))
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setBrush(QColor(255, 255, 255, 170))
            painter.drawRect(QRectF(16, 12, 20, 11))
        elif kind == "camera":
            painter.setBrush(light)
            painter.drawRoundedRect(rect, 4, 4)
            camera = QColor(PALETTE["pink"])
            painter.setBrush(camera)
            painter.drawRoundedRect(QRectF(16, 1, 20, 13), 4, 4)
        else:
            painter.setBrush(light)
            painter.drawRoundedRect(rect, 4, 4)

    painter.end()
    return QIcon(pixmap)
