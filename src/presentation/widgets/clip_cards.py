"""Tarjetas verticales de clips (estilo Short) para Inicio y Clips automáticos.

La información de cada tarjeta es un dict:
    title, subtitle   textos de abajo
    score             nota de la IA o None
    badge             (texto, color de fondo, color del texto) o None
    overlay           texto centrado (p. ej. «Analizando…») o ""
    thumbnail         ruta de la miniatura (16:9; se recorta al centro)
    actions           [(clave, símbolo, destacado), ...] botones de abajo
"""

from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QWidget

from src.presentation.window.style import PALETTE

INFO_ROLE = Qt.ItemDataRole.UserRole + 1

_pixmaps = {}


def _source_pixmap(path):
    if not path or not Path(path).is_file():
        return None
    key = (str(path), Path(path).stat().st_mtime)
    if key not in _pixmaps:
        pixmap = QPixmap(str(path))
        _pixmaps[key] = None if pixmap.isNull() else pixmap
    return _pixmaps[key]


def _draw_cover(painter, rect, path, filler):
    """Dibujar la miniatura recortada al centro para llenar rect."""
    pixmap = _source_pixmap(path)
    if pixmap is None:
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0, QColor(filler[0]))
        gradient.setColorAt(1, QColor(filler[1]))
        painter.fillRect(rect, gradient)
        return
    scaled = pixmap.scaled(
        QSize(int(rect.width()) + 1, int(rect.height()) + 1),
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    sx = (scaled.width() - rect.width()) / 2
    sy = (scaled.height() - rect.height()) / 2
    painter.drawPixmap(
        rect, scaled, QRectF(sx, sy, rect.width(), rect.height())
    )


def _pill(painter, x, y, text, background, color, size=9, right=False):
    font = QFont(painter.font())
    font.setPointSizeF(size)
    font.setBold(True)
    painter.setFont(font)
    metrics = painter.fontMetrics()
    width = metrics.horizontalAdvance(text) + 16
    height = metrics.height() + 6
    if right:
        x -= width
    box = QRectF(x, y, width, height)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(background))
    painter.drawRoundedRect(box, height / 2, height / 2)
    painter.setPen(QColor(color))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    return box


def action_rects(rect, actions, height=30, margin=10, gap=6):
    if not actions:
        return []
    width = (rect.width() - 2 * margin - gap * (len(actions) - 1)) / len(actions)
    top = rect.bottom() - margin - height
    return [
        QRectF(rect.left() + margin + i * (width + gap), top, width, height)
        for i in range(len(actions))
    ]


def paint_card(painter, rect, info, selected=False, hovered_action=None,
               large=False):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    radius = 26 if large else 18

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.setClipPath(path)

    _draw_cover(painter, rect, info.get("thumbnail"),
                (PALETTE["violet"], PALETTE["pink"]))

    if info.get("overlay"):
        painter.fillRect(rect, QColor(18, 13, 34, 170))

    # Degradado oscuro abajo para que se lea el texto.
    shade = QRectF(rect.left(), rect.bottom() - rect.height() * 0.55,
                   rect.width(), rect.height() * 0.55)
    gradient = QLinearGradient(shade.topLeft(), shade.bottomLeft())
    gradient.setColorAt(0, QColor(0, 0, 0, 0))
    gradient.setColorAt(1, QColor(0, 0, 0, 215))
    painter.fillRect(shade, gradient)

    pad = 16 if large else 10
    score = info.get("score")
    if score is not None:
        _pill(painter, rect.left() + pad, rect.top() + pad,
              f"IA {score:.0f}", QColor(0, 0, 0, 176), PALETTE["green"],
              size=10 if large else 8.5)
    badge = info.get("badge")
    if badge:
        _pill(painter, rect.right() - pad, rect.top() + pad,
              badge[0], badge[1], badge[2], size=8, right=True)

    if info.get("overlay"):
        painter.setPen(QColor("white"))
        font = QFont(painter.font())
        font.setPointSizeF(9.5)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter
                         | Qt.TextFlag.TextWordWrap, info["overlay"])

    actions = info.get("actions") or []
    buttons = action_rects(rect, actions, height=36 if large else 30,
                           margin=pad)
    text_bottom = (buttons[0].top() - 8) if buttons else rect.bottom() - pad

    # Subtítulo y título, de abajo arriba.
    font = QFont(painter.font())
    font.setBold(False)
    font.setPointSizeF(10 if large else 8.5)
    painter.setFont(font)
    small = painter.fontMetrics().height()
    painter.setPen(QColor("#DDDDDD"))
    sub_rect = QRectF(rect.left() + pad, text_bottom - small,
                      rect.width() - 2 * pad, small)
    painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft,
                     painter.fontMetrics().elidedText(
                         info.get("subtitle", ""), Qt.TextElideMode.ElideRight,
                         int(sub_rect.width())))

    font.setBold(True)
    font.setPointSizeF(13 if large else 10)
    painter.setFont(font)
    big = painter.fontMetrics().height()
    title_rect = QRectF(rect.left() + pad, sub_rect.top() - big * 2 - 2,
                        rect.width() - 2 * pad, big * 2)
    painter.setPen(QColor("white"))
    painter.drawText(
        title_rect,
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom
        | Qt.TextFlag.TextWordWrap,
        info.get("title", ""),
    )

    for (key, glyph, primary), box in zip(actions, buttons):
        painter.setPen(Qt.PenStyle.NoPen)
        if primary:
            fill = QLinearGradient(box.topLeft(), box.topRight())
            fill.setColorAt(0, QColor(PALETTE["pink"]))
            fill.setColorAt(1, QColor(PALETTE["violet"]))
            painter.setBrush(fill)
        else:
            alpha = 70 if key == hovered_action else 40
            painter.setBrush(QColor(255, 255, 255, alpha))
        painter.drawRoundedRect(box, 10, 10)
        painter.setPen(QColor("white"))
        font.setPointSizeF(11 if large else 10)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, glyph)

    painter.setClipping(False)
    border = QPen(QColor(PALETTE["pink"]) if selected
                  else QColor(255, 255, 255, 30), 2.5 if selected else 1.5)
    painter.setPen(border)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    inner = rect.adjusted(1, 1, -1, -1)
    painter.drawRoundedRect(inner, radius - 1, radius - 1)
    painter.restore()


class ClipCardDelegate(QStyledItemDelegate):
    """Dibuja cada elemento de un QListWidget como tarjeta vertical."""

    # (id del clip, clave del botón)
    action_clicked = Signal(int, str)

    def __init__(self, size, parent=None):
        super().__init__(parent)
        self._size = size
        self._hover = None   # (fila, clave)

    def sizeHint(self, option, index):
        return self._size

    def _card_rect(self, option):
        rect = QRectF(option.rect)
        return QRectF(rect.left() + 4, rect.top() + 4,
                      self._size.width() - 8, self._size.height() - 8)

    def paint(self, painter, option, index):
        info = index.data(INFO_ROLE) or {}
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = self._hover[1] if self._hover and self._hover[0] == index.row() else None
        paint_card(painter, self._card_rect(option), info, selected, hovered)

    def editorEvent(self, event, model, option, index):
        kind = event.type()
        if kind not in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseMove):
            return False
        info = index.data(INFO_ROLE) or {}
        actions = info.get("actions") or []
        rects = action_rects(self._card_rect(option), actions)
        position = event.position()
        hit = next(
            (key for (key, _, _), box in zip(actions, rects)
             if box.contains(position)),
            None,
        )
        if kind == QEvent.Type.MouseMove:
            self._hover = (index.row(), hit) if hit else None
            return False
        if hit and event.button() == Qt.MouseButton.LeftButton:
            clip_id = index.data(Qt.ItemDataRole.UserRole)
            self.action_clicked.emit(int(clip_id), hit)
            return True
        return False


class HeroCard(QWidget):
    """Tarjeta grande del Inicio, con forma de móvil."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._info = None
        self.setMinimumSize(250, 420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_info(self, info):
        self._info = info
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if info
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def sizeHint(self):
        return QSize(300, 540)

    def _phone_rect(self):
        # Proporción 9:16 dentro del espacio disponible.
        height = self.height() - 4
        width = min(self.width() - 4, height * 9 / 16)
        height = width * 16 / 9
        return QRectF((self.width() - width) / 2, 2, width, height)

    def paintEvent(self, event):
        painter = QPainter(self)
        rect = self._phone_rect()
        if self._info:
            paint_card(painter, rect, self._info, large=True)
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 50), 2, Qt.PenStyle.DashLine))
        painter.setBrush(QColor(255, 255, 255, 10))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 26, 26)
        painter.setPen(QColor(PALETTE["muted"]))
        painter.drawText(
            rect.adjusted(24, 0, -24, 0),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "Todo revisado.\n\nLos momentos de tu próximo directo "
            "aparecerán aquí.",
        )

    def mouseReleaseEvent(self, event):
        if self._info and self._phone_rect().contains(event.position()):
            self.clicked.emit()
