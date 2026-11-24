
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget


class TimelineWidget(QWidget):
    position_changed = Signal(int)
    trim_changed = Signal(int, int)
    viewport_changed = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.duration = 0
        self.position = 0
        self.trim_start = 0
        self.trim_end = 0

        self.zoom = 1.0
        self.view_start = 0
        self.follow_playhead = False

        self.dragging = None
        self.thumbnails = []

        # Marcadores creados durante el directo (milisegundos).
        self.markers = []

        self.thumbnail_start = 0
        self.thumbnail_end = 0

        self.setFixedHeight(85)
        self.setMinimumWidth(200)
        self.setMouseTracking(True)

    def visible_duration(self):
        if self.duration <= 0:
            return 0
        return max(1, int(self.duration / self.zoom))

    def max_view_start(self):
        return max(
            0, self.duration - self.visible_duration()
        )

    def set_duration(self, duration):
        duration = max(0, int(duration))

        if duration == self.duration:
            return

        self.duration = duration
        self.position = 0
        self.trim_start = 0
        self.trim_end = duration

        self.zoom = 1.0
        self.view_start = 0
        self.thumbnails = []
        self.dragging = None

        self.viewport_changed.emit(
            self.view_start, self.max_view_start()
        )
        self.thumbnail_start = 0
        self.thumbnail_end = 0
        self.update()

    def set_zoom(self, zoom):
        zoom = max(1.0, min(20.0, float(zoom)))

        if self.duration <= 0:
            self.zoom = zoom
            return

        # Mantener el centro de la vista al ampliar.
        old_visible = self.visible_duration()
        center = self.view_start + old_visible / 2

        self.zoom = zoom

        new_start = int(
            center - self.visible_duration() / 2
        )

        self.set_view_start(new_start)

    def set_view_start(self, start_ms):
        new_start = max(
            0, min(int(start_ms), self.max_view_start())
        )

        if new_start != self.view_start:
            self.view_start = new_start
            self.update()

        self.viewport_changed.emit(
            self.view_start, self.max_view_start()
        )

    def set_follow_playhead(self, enabled):
        self.follow_playhead = bool(enabled)

    def set_position(self, position):
        self.position = max(
            0, min(int(position), self.duration)
        )

        if (
            self.follow_playhead
            and self.duration > 0
            and self.dragging is None
        ):
            view_end = (
                self.view_start + self.visible_duration()
            )

            if (
                self.position < self.view_start
                or self.position > view_end
            ):
                self.set_view_start(
                    self.position
                    - self.visible_duration() // 4
                )

        self.update()

    def set_trim(self, start, end):
        start = max(
            0, min(int(start), self.duration)
        )
        end = max(
            start, min(int(end), self.duration)
        )

        self.trim_start = start
        self.trim_end = end
        self.update()

    def set_thumbnails(
        self, paths, start_ms=0, end_ms=None
    ):
        self.thumbnails = []

        self.thumbnail_start = int(start_ms)
        self.thumbnail_end = (
            int(end_ms)
            if end_ms is not None
            else self.duration
        )

        for path in paths:
            pixmap = QPixmap(path)

            if not pixmap.isNull():
                self.thumbnails.append(pixmap)

        self.update()

    def set_markers(self, markers_ms):
        self.markers = sorted(
            int(marker) for marker in markers_ms
        )
        self.update()

    def clear_thumbnails(self):
        self.thumbnails = []
        self.thumbnail_start = 0
        self.thumbnail_end = 0
        self.update()

    def _time_to_x(self, time_ms):
        visible = self.visible_duration()

        if visible <= 0:
            return 12.0

        width = max(1, self.width() - 24)

        return (
            12
            + (time_ms - self.view_start)
            / visible * width
        )

    def _x_to_time(self, x):
        if self.duration <= 0:
            return 0

        ratio = (x - 12) / max(
            1, self.width() - 24
        )
        ratio = max(0.0, min(1.0, ratio))

        time_ms = (
            self.view_start
            + ratio * self.visible_duration()
        )

        return max(
            0, min(int(time_ms), self.duration)
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        left = 12.0
        top = 25.0
        width = max(1.0, self.width() - 24.0)
        height = 35.0

        track = QRectF(left, top, width, height)

                # Regla temporal adaptativa
        visible_ms = self.visible_duration()

        if visible_ms > 0:
            desired_step = visible_ms / 8

            steps = [
                100, 200, 500,
                1000, 2000, 5000,
                10000, 15000, 30000,
                60000, 120000, 300000,
                600000, 1800000, 3600000
            ]

            step = next(
                (value for value in steps if value >= desired_step),
                steps[-1]
            )

            first_tick = (
                (self.view_start + step - 1) // step
            ) * step

            painter.setPen(QColor("#B7AEDB"))

            for time_ms in range(
                first_tick,
                self.view_start + visible_ms + 1,
                step
            ):
                x = self._time_to_x(time_ms)

                if not left <= x <= left + width:
                    continue

                seconds = time_ms // 1000
                hours = seconds // 3600
                minutes = (seconds % 3600) // 60
                secs = seconds % 60

                if hours:
                    label = f"{hours:02}:{minutes:02}:{secs:02}"
                else:
                    label = f"{minutes:02}:{secs:02}"

                painter.drawText(
                    int(x + 2), 15, label
                )

                painter.drawLine(
                    int(x), 19,
                    int(x), 23
                )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 22))
        painter.drawRoundedRect(track, 4, 4)

        # Todo el contenido de la pista queda recortado
        # al área visible, incluso con zoom.
        painter.save()
        painter.setClipRect(track)

        if (
            self.thumbnails
            and self.thumbnail_end > self.thumbnail_start
        ):
            count = len(self.thumbnails)

            segment_ms = (
                self.thumbnail_end - self.thumbnail_start
            ) / count

            for index, pixmap in enumerate(self.thumbnails):
                segment_start = (
                    self.thumbnail_start + index * segment_ms
                )

                segment_end = (
                    self.thumbnail_start
                    + (index + 1) * segment_ms
                )

                x1 = self._time_to_x(segment_start)
                x2 = self._time_to_x(segment_end)

                if x2 <= left or x1 >= left + width:
                    continue

                target = QRectF(
                    x1, top,
                    max(1, x2 - x1),
                    height
                )

                source = QRectF(
                    0, 0,
                    pixmap.width(),
                    pixmap.height()
                )

                painter.drawPixmap(
                    target, pixmap, source
                )

        start_x = self._time_to_x(self.trim_start)
        end_x = self._time_to_x(self.trim_end)

        # Oscurecer zonas fuera de la selección.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 155))

        painter.drawRect(
            QRectF(
                left, top,
                max(0, start_x - left), height
            )
        )
        painter.drawRect(
            QRectF(
                end_x, top,
                max(0, left + width - end_x), height
            )
        )

        # Selección rosa.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#FF4FA3"), 3))
        painter.drawRect(
            QRectF(
                start_x, top,
                max(0, end_x - start_x), height
            )
        )

        painter.restore()

        # Marcadores: dibujarlos solo cuando
        # están dentro de la ventana visible.
        painter.setPen(QPen(QColor("#FFFFFF"), 3))

        if left <= start_x <= left + width:
            painter.drawLine(
                int(start_x), 15,
                int(start_x), 70
            )

        if left <= end_x <= left + width:
            painter.drawLine(
                int(end_x), 15,
                int(end_x), 70
            )

        # Marcadores del directo en amarillo.
        if self.markers:
            painter.setPen(QPen(QColor("#FFE14F"), 2))
            painter.setBrush(QColor("#FFE14F"))

            for marker in self.markers:
                marker_x = self._time_to_x(marker)

                if not left <= marker_x <= left + width:
                    continue

                painter.drawLine(
                    int(marker_x), int(top),
                    int(marker_x), int(top + height)
                )
                painter.drawPolygon(QPolygonF([
                    QPointF(marker_x - 5, top + height + 2),
                    QPointF(marker_x + 5, top + height + 2),
                    QPointF(marker_x, top + height - 4),
                ]))

        # Cabezal de reproducción blanco.
        position_x = self._time_to_x(self.position)

        if left <= position_x <= left + width:
            painter.setPen(
                QPen(QColor("#FFFFFF"), 2)
            )
            painter.drawLine(
                int(position_x), 10,
                int(position_x), 75
            )

        painter.end()

    def mousePressEvent(self, event):
        if (
            self.duration <= 0
            or event.button()
            != Qt.MouseButton.LeftButton
        ):
            return

        x = event.position().x()
        start_x = self._time_to_x(self.trim_start)
        end_x = self._time_to_x(self.trim_end)

        # Solo permitir agarrar marcadores visibles.
        start_visible = (
            12 <= start_x <= self.width() - 12
        )
        end_visible = (
            12 <= end_x <= self.width() - 12
        )

        if start_visible and abs(x - start_x) < 10:
            self.dragging = "start"

        elif end_visible and abs(x - end_x) < 10:
            self.dragging = "end"

        else:
            self.dragging = "position"

        self._update_drag(x)

    def mouseMoveEvent(self, event):
        if self.dragging:
            self._update_drag(
                event.position().x()
            )

    def mouseReleaseEvent(self, event):
        self.dragging = None

    def _update_drag(self, x):
        time_ms = self._x_to_time(x)

        if self.dragging == "start":
            self.trim_start = min(
                time_ms, self.trim_end
            )
            self.trim_changed.emit(
                self.trim_start, self.trim_end
            )

        elif self.dragging == "end":
            self.trim_end = max(
                time_ms, self.trim_start
            )
            self.trim_changed.emit(
                self.trim_start, self.trim_end
            )

        elif self.dragging == "position":
            self.position = time_ms
            self.position_changed.emit(time_ms)

        self.update()
