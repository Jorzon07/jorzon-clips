
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from src.domain.services.vertical_layout import OUT_H, OUT_W, stacked_layout


class CameraPreview(QWidget):
    """Vista previa: el fotograma 16:9 con la cámara marcada y cómo
    quedaría el vertical 9:16 (cámara arriba, juego abajo)."""

    FRAME_W = 320
    FRAME_H = 180
    VERTICAL_H = 240

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None
        self._rect = None
        self.setFixedHeight(self.VERTICAL_H + 10)
        self.setMinimumWidth(self.FRAME_W + 30 + int(self.VERTICAL_H * 9 / 16))

    def set_image(self, path):
        pixmap = QPixmap(path) if path else QPixmap()
        self._pixmap = None if pixmap.isNull() else pixmap
        self.update()

    def set_rect(self, rect):
        self._rect = rect
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        frame = QRectF(0, (self.VERTICAL_H - self.FRAME_H) / 2, self.FRAME_W, self.FRAME_H)
        vertical_w = self.VERTICAL_H * OUT_W / OUT_H
        vertical = QRectF(self.FRAME_W + 30, 0, vertical_w, self.VERTICAL_H)

        painter.fillRect(frame, QColor("#000000"))
        painter.fillRect(vertical, QColor("#000000"))

        if self._pixmap is None:
            painter.setPen(QColor("#B7AEDB"))
            painter.drawText(
                frame, Qt.AlignmentFlag.AlignCenter,
                "Sin imagen: importa una grabación"
            )
            painter.end()
            return

        source = QRectF(self._pixmap.rect())
        painter.drawPixmap(frame, self._pixmap, source)

        if not self._rect:
            painter.setPen(QColor("#B7AEDB"))
            painter.drawText(
                vertical, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "Sin cámara:\nfondo\ndesenfocado"
            )
            painter.end()
            return

        x, y, w, h = self._rect

        # Marcar la cámara sobre el fotograma.
        painter.setPen(QPen(QColor("#FF4FA3"), 2))
        painter.drawRect(QRectF(
            frame.x() + x * frame.width(), frame.y() + y * frame.height(),
            w * frame.width(), h * frame.height(),
        ))

        # Componer el vertical con la misma geometría que FFmpeg.
        img_w, img_h = self._pixmap.width(), self._pixmap.height()
        layout = stacked_layout(img_w, img_h, self._rect)
        scale = vertical.height() / OUT_H

        cam_target = QRectF(vertical.x(), vertical.y(), vertical.width(), layout.camera_h * scale)
        game_target = QRectF(
            vertical.x(), vertical.y() + layout.camera_h * scale,
            vertical.width(), layout.game_h * scale,
        )

        cam = layout.camera
        game = layout.game
        painter.drawPixmap(cam_target, self._pixmap, QRectF(cam.x, cam.y, cam.w, cam.h))
        painter.drawPixmap(game_target, self._pixmap, QRectF(game.x, game.y, game.w, game.h))

        # Línea donde irán los subtítulos.
        painter.setPen(QPen(QColor("#FFE14F"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(
            int(vertical.left()), int(game_target.top()),
            int(vertical.right()), int(game_target.top()),
        )

        painter.end()
