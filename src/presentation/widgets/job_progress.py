"""Barra de progreso de un trabajo largo, con tiempo estimado y pausa.

Se usa para el análisis del directo completo, la cola de clips y el
vídeo de YouTube. Muestra:

    Vídeo para YouTube · Montando el vídeo (40 %)…        [Pausar]
    [██████████░░░░░░░░░░░░░]  52 %
    quedan ~25 min (hacia las 14:35)
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from src.domain.services.eta import EtaEstimator, format_eta


IDLE = "idle"
RUNNING = "running"
PAUSING = "pausing"
PAUSED = "paused"


class JobProgress(QFrame):

    pause_requested = Signal()
    resume_requested = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("glass")
        self._title = title
        self._state = IDLE
        self._fraction = 0.0
        self.estimator = EtaEstimator()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(4)

        top = QHBoxLayout()
        self.title_label = QLabel(f"<b>{title}</b>")
        self.detail_label = QLabel("")
        self.detail_label.setObjectName("muted")
        self.detail_label.setWordWrap(True)
        self.button = QPushButton("Pausar")
        self.button.setObjectName("secondary")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._on_button)
        top.addWidget(self.title_label)
        top.addWidget(self.detail_label, 1)
        top.addWidget(self.button)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFormat("%p %")

        self.eta_label = QLabel("")
        self.eta_label.setObjectName("muted")

        layout.addLayout(top)
        layout.addWidget(self.bar)
        layout.addWidget(self.eta_label)
        self.hide()

    # ------------------------------------------------------------------

    def state(self):
        return self._state

    def remaining(self):
        """Segundos que faltan (None si no se sabe o no está trabajando)."""
        if self._state != RUNNING:
            return None
        return self._remaining

    _remaining = None
    _auto = True

    def start(self, detail=""):
        """Empieza (o continúa) un trabajo."""
        self.estimator.reset()
        self._remaining = None
        self._set_state(RUNNING)
        if detail:
            self.detail_label.setText(detail)
        self.eta_label.setText(format_eta(None))

    def set_progress(self, fraction, detail="", remaining="auto"):
        """fraction 0-1. remaining: segundos, None (no se sabe) o
        "auto" para calcularlo con el ritmo de la barra."""
        if self._state in (IDLE, PAUSED):
            self._set_state(RUNNING)
        self._fraction = max(0.0, min(1.0, float(fraction)))
        self.bar.setValue(int(self._fraction * 1000))
        if detail:
            self.detail_label.setText(detail)
        self._auto = remaining == "auto"
        if self._auto:
            self.estimator.update(self._fraction)
            remaining = self.estimator.remaining()
        self._remaining = remaining
        if self._state == RUNNING:
            self.eta_label.setText(format_eta(remaining))

    def tick(self):
        """Recalcular el tiempo que falta aunque no haya avance nuevo."""
        if self._state == RUNNING and self._auto:
            self._remaining = self.estimator.remaining()
            self.eta_label.setText(format_eta(self._remaining))

    def set_pausing(self):
        self._set_state(PAUSING)
        self.eta_label.setText("Pausando… (termina el paso en curso)")

    def set_paused(self, detail=""):
        self._set_state(PAUSED)
        self.estimator.reset()
        self._remaining = None
        if detail:
            self.detail_label.setText(detail)
        self.eta_label.setText(
            "En pausa. Lo hecho está guardado: puedes cerrar la app y "
            "continuar después."
        )

    def finish(self):
        self._set_state(IDLE)
        self._remaining = None
        self.estimator.reset()

    # ------------------------------------------------------------------

    def _set_state(self, state):
        self._state = state
        self.setVisible(state != IDLE)
        self.button.setEnabled(state in (RUNNING, PAUSED))
        if state == PAUSED:
            self.button.setText("Continuar")
            self.title_label.setText(f"<b>⏸ {self._title}</b>")
        else:
            self.button.setText("Pausar" if state != PAUSING else "Pausando…")
            self.title_label.setText(f"<b>{self._title}</b>")

    def _on_button(self):
        if self._state == RUNNING:
            self.pause_requested.emit()
        elif self._state == PAUSED:
            self.resume_requested.emit()
