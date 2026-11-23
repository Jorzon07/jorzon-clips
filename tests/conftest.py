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
