"""Tiempo estimado para terminar un trabajo largo.

EtaEstimator mira cuánto ha avanzado la barra en los últimos minutos y
calcula cuánto falta a ese ritmo. Los saltos bruscos (por ejemplo,
cuando la transcripción ya estaba guardada y la barra pasa del 0 al
40 % de golpe) no cuentan: el ritmo se vuelve a medir desde ahí.

QueueEta hace lo mismo para una cola de clips: media de lo que ha
tardado cada uno por los que faltan.
"""

import time
from datetime import datetime, timedelta


class EtaEstimator:

    def __init__(self, window=300.0, min_span=20.0, jump=0.05):
        # window: segundos de historia para medir el ritmo.
        # min_span: hasta tener este tiempo de muestras no se estima.
        # jump: subida que, en menos de 2 s, se considera un salto.
        self.window = window
        self.min_span = min_span
        self.jump = jump
        self._samples = []

    def reset(self):
        self._samples = []

    def update(self, fraction, now=None):
        now = time.monotonic() if now is None else now
        fraction = max(0.0, min(1.0, float(fraction)))
        if self._samples:
            last_time, last_fraction = self._samples[-1]
            if fraction < last_fraction:
                # Ha vuelto atrás (otro trabajo): empezar de cero.
                self._samples = []
            elif fraction - last_fraction >= self.jump and now - last_time < 2.0:
                # Salto: medir el ritmo a partir de aquí.
                self._samples = []
        self._samples.append((now, fraction))
        limit = now - self.window
        while len(self._samples) > 2 and self._samples[1][0] <= limit:
            self._samples.pop(0)

    def remaining(self, now=None):
        """Segundos que faltan, o None si todavía no se puede saber."""
        if len(self._samples) < 2:
            return None
        now = time.monotonic() if now is None else now
        first_time, first_fraction = self._samples[0]
        _last_time, last_fraction = self._samples[-1]
        if last_fraction >= 1.0:
            return 0.0
        span = now - first_time
        done = last_fraction - first_fraction
        if span < self.min_span or done <= 0:
            return None
        rate = done / span
        return (1.0 - last_fraction) / rate


class QueueEta:
    """Cola de trabajos parecidos (los clips): cuánto falta para vaciarla."""

    def __init__(self, keep=20):
        self.keep = keep
        self._durations = []
        self._started = None
        self.done = 0

    def start_item(self, now=None):
        self._started = time.monotonic() if now is None else now

    def finish_item(self, now=None):
        now = time.monotonic() if now is None else now
        if self._started is not None:
            self._durations.append(now - self._started)
            self._durations = self._durations[-self.keep:]
        self._started = None
        self.done += 1

    def cancel_item(self):
        self._started = None

    def reset(self):
        self._started = None
        self.done = 0

    def average(self):
        if not self._durations:
            return None
        return sum(self._durations) / len(self._durations)

    def remaining(self, pending, now=None):
        """Segundos para terminar `pending` trabajos (incluido el actual)."""
        average = self.average()
        if average is None or pending <= 0:
            return None if pending > 0 else 0.0
        now = time.monotonic() if now is None else now
        current = 0.0
        if self._started is not None:
            current = min(now - self._started, average)
        return max(0.0, pending * average - current)


def format_duration(seconds):
    """'menos de 1 min', '~12 min', '~1 h 05 min'."""
    if seconds is None:
        return ""
    minutes = int(round(seconds / 60))
    if minutes < 1:
        return "menos de 1 min"
    if minutes < 60:
        return f"~{minutes} min"
    return f"~{minutes // 60} h {minutes % 60:02} min"


def format_eta(seconds, now=None):
    """Texto para la barra: 'quedan ~25 min (hacia las 14:35)'."""
    if seconds is None:
        return "calculando el tiempo que falta…"
    if seconds < 60:
        return "queda menos de 1 min"
    now = now or datetime.now()
    end = now + timedelta(seconds=seconds)
    return f"quedan {format_duration(seconds)} (hacia las {end:%H:%M})"


def stage_fraction(stages, stage, fraction=0.0):
    """Avance total a partir de la etapa actual y su avance.

    stages: [(nombre, peso)] en orden. Los pesos se normalizan.
    """
    total = sum(weight for _name, weight in stages) or 1.0
    done = 0.0
    for name, weight in stages:
        if name == stage:
            return min(1.0, (done + weight * max(0.0, min(1.0, fraction))) / total)
        done += weight
    return min(1.0, done / total)
