"""Base de los trabajos largos que se pueden pausar.

Un hilo de fondo va sacando trabajos de una cola. Cada trabajo informa
de su avance con progress(ruta, texto, fracción 0-1) para la barra y el
tiempo estimado.

pause() detiene el trabajo actual en el siguiente punto seguro (entre
trozos de Whisper, entre partes del vídeo…) y vacía la cola. El avance
ya hecho queda guardado en disco (job_checkpoint y transcript_cache),
así que al volver a encolarlo continúa desde ahí, también después de
cerrar y abrir la app.
"""

import queue
import threading

from PySide6.QtCore import QObject, Signal


class QueuedWorker(QObject):
    """Cola de trabajos con un hilo de fondo, pausa y parada.

    La comparten el análisis de clips, el del directo completo y el
    vídeo de YouTube. job_key es el campo del trabajo que lo identifica
    (lo que devuelven current() y pause()). Las subclases implementan
    _run() (el bucle del hilo)."""

    thread_name = "job"
    job_key = "path"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._jobs = queue.Queue()
        self._stopping = threading.Event()
        self._pausing = threading.Event()
        self._current = None
        # Hilo de fondo (daemon): si cierras la app a mitad de un
        # trabajo no hay que esperar a que termine; se retoma al abrirla.
        self._thread = threading.Thread(
            target=self._run, name=self.thread_name, daemon=True
        )

    def start(self):
        self._thread.start()

    def stop(self):
        self._stopping.set()
        self._jobs.put(None)

    def enqueue(self, job):
        self._jobs.put(job)

    def pending(self):
        return self._jobs.qsize()

    def busy(self):
        return self._current is not None or not self._jobs.empty()

    def current(self):
        return self._current

    def isInterruptionRequested(self):
        return self._stopping.is_set()

    # --- Pausa -----------------------------------------------------------

    def pause(self):
        """Pausar: el trabajo actual se detiene pronto y la cola se vacía.

        Devuelve los identificadores (job_key) que esperaban en la cola.
        """
        self._pausing.set()
        dropped = []
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                break
            if job is None:
                # Se está cerrando la app: dejar la señal de parada.
                self._jobs.put(None)
                break
            dropped.append(job[self.job_key])
        return dropped

    def resume(self):
        self._pausing.clear()

    def is_paused(self):
        return self._pausing.is_set()

    def should_stop(self):
        return self._stopping.is_set() or self._pausing.is_set()

    def _run(self):
        raise NotImplementedError


class PausableJobWorker(QueuedWorker):

    # (ruta, texto para mostrar, avance 0-1)
    progress = Signal(str, str, float)
    # (ruta, resultado)
    finished = Signal(str, dict)
    failed = Signal(str, str)
    # (ruta) el trabajo se detuvo por una pausa; se puede continuar.
    paused = Signal(str)

    def __init__(self, transcriber_provider, parent=None):
        super().__init__(parent)
        self._transcriber_provider = transcriber_provider

    # ---------------------------------------------------------------------

    def _say(self, path, text, fraction):
        self.progress.emit(path, text, float(fraction))

    def _process(self, job):
        raise NotImplementedError

    def _run(self):
        while not self._stopping.is_set():
            job = self._jobs.get()
            if job is None:
                break

            path = job["path"]
            if self._pausing.is_set():
                self.paused.emit(path)
                continue

            self._current = path
            try:
                result = self._process(job)
            except Exception as error:
                if self._stopping.is_set():
                    break
                if isinstance(error, InterruptedError) or self._pausing.is_set():
                    self.paused.emit(path)
                    continue
                self._log_error(path)
                self.failed.emit(path, str(error) or type(error).__name__)
            else:
                if not self._stopping.is_set():
                    self.finished.emit(path, result)
            finally:
                self._current = None

    def _log_error(self, path):
        pass
