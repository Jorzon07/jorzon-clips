"""Las pruebas nunca tocan tus datos reales.

Antes de importar nada de la app, la carpeta de datos se cambia por
una temporal y se desactiva el Administrador de credenciales.
"""

import os
import tempfile

os.environ["JORZON_CLIPS_DATA"] = tempfile.mkdtemp(prefix="jorzon-tests-")
os.environ["JORZON_CLIPS_SECRETS"] = "off"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "ui: abre la app con un OBS falso (más lenta)"
    )


def pytest_sessionfinish(session, exitstatus):
    """Cerrar Qt ordenadamente antes de que Python se apague.

    Si al salir queda algún hilo de Qt en marcha o una ventana (con su
    reproductor) viva, Windows puede abortar el proceso después de que
    todas las pruebas pasen. Aquí se esperan los hilos y se borran las
    ventanas mientras la aplicación de Qt aún existe.
    """
    import sys

    if "PySide6.QtWidgets" not in sys.modules:
        return

    import gc

    from PySide6.QtCore import QCoreApplication, QEvent, QThread, QThreadPool
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return

    gc.collect()
    for thread in [o for o in gc.get_objects() if isinstance(o, QThread)]:
        try:
            running = thread.isRunning()
        except RuntimeError:
            continue  # ya destruido
        if running:
            print(f"\nHilo de Qt aún activo al terminar: {type(thread).__name__}")
            thread.requestInterruption()
            thread.quit()
            thread.wait(10_000)

    QThreadPool.globalInstance().waitForDone(10_000)

    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()
