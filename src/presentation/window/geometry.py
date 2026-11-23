"""Tamaño y posición de la ventana en la pantalla.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from PySide6.QtGui import (
    QGuiApplication,
)
from PySide6.QtCore import QRect, QSettings
from src.infrastructure.app_logging import get_logger

log = get_logger("app")


class WindowGeometryMixin:

    def place_on_screen(self):
        """Restaurar la última posición o centrar la ventana en la
        pantalla, siempre dentro del área visible (sin la barra de tareas)."""
        settings = QSettings("JorzonClips", "JorzonClips")
        geometry = settings.value("window/geometry")

        if geometry is not None and self.restoreGeometry(geometry):
            if self._title_bar_visible():
                return

        screen = (
            QGuiApplication.screenAt(self.geometry().center())
            or QGuiApplication.primaryScreen()
        )
        area = screen.availableGeometry()

        # Dejar margen para el marco y la barra de título de Windows.
        width = min(1250, area.width() - 40)
        height = min(780, area.height() - 80)

        self.setMinimumSize(
            min(self.minimumWidth(), width),
            min(self.minimumHeight(), height)
        )
        self.resize(width, height)

        self.move(
            area.x() + (area.width() - width) // 2,
            area.y() + max(40, (area.height() - height) // 2)
        )

    def _title_bar_visible(self):
        """Comprobar que la barra de título cae dentro de alguna pantalla."""
        frame = self.frameGeometry()
        geometry = self.geometry()
        title_height = max(30, geometry.top() - frame.top())
        title_bar = QRect(
            frame.left() + 40, frame.top(), max(1, frame.width() - 80),
            title_height
        )

        return any(
            screen.availableGeometry().contains(title_bar.center())
            and screen.availableGeometry().intersects(title_bar)
            for screen in QGuiApplication.screens()
        )

    def ensure_on_screen(self):
        """Tras mostrarse, meter la ventana en pantalla si quedó fuera."""
        if self.isMaximized() or self.isFullScreen():
            return

        screen = self.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        frame = self.frameGeometry()

        if area.contains(frame):
            return

        # Encoger si no cabe y desplazar dentro del área visible.
        extra_w = frame.width() - self.width()
        extra_h = frame.height() - self.height()

        if frame.width() > area.width() or frame.height() > area.height():
            self.setMinimumSize(
                min(self.minimumWidth(), area.width() - extra_w),
                min(self.minimumHeight(), area.height() - extra_h)
            )
            self.resize(
                min(self.width(), area.width() - extra_w),
                min(self.height(), area.height() - extra_h)
            )
            frame = self.frameGeometry()

        x = min(max(frame.left(), area.left()), area.right() - frame.width() + 1)
        y = min(max(frame.top(), area.top()), area.bottom() - frame.height() + 1)
        self.move(x, y)

    def save_window_geometry(self):
        QSettings("JorzonClips", "JorzonClips").setValue(
            "window/geometry", self.saveGeometry()
        )
