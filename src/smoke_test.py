"""Comprobación rápida de la app empaquetada (JorzonClips.exe).

Con JORZON_CLIPS_SMOKE_TEST=1 la app se abre, comprueba que lleva dentro
lo que necesita (FFmpeg, Whisper con su detector de voz, la base de
datos) y se cierra sola. El resultado queda en el registro y en el
código de salida (0 = todo bien). Lo usa .github/workflows/instalador.yml.
"""

import os
import subprocess

from PySide6.QtCore import QTimer

from src.infrastructure.app_logging import get_logger

log = get_logger("smoke")


def run_checks():
    """Devuelve la lista de fallos (vacía si todo va bien)."""
    failures = []

    def check(name, function):
        try:
            detail = function()
        except Exception as error:
            log.exception("Comprobación fallida: %s", name)
            failures.append(f"{name}: {error}")
        else:
            log.info("Comprobación correcta: %s %s", name, detail or "")

    def ffmpeg():
        import imageio_ffmpeg

        result = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-version"],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr[-200:])
        return result.stdout.splitlines()[0]

    def whisper():
        import ctranslate2
        from faster_whisper.vad import get_vad_model

        get_vad_model()
        return f"ctranslate2 {ctranslate2.__version__}"

    def database():
        from src.infrastructure.database.connection import get_connection
        from src.infrastructure.database.migrations import SCHEMA_VERSION, schema_version

        with get_connection() as connection:
            version = schema_version(connection)
        if version != SCHEMA_VERSION:
            raise RuntimeError(f"esquema {version}, se esperaba {SCHEMA_VERSION}")
        return f"esquema {version}"

    def opencv():
        import cv2

        return cv2.__version__

    check("FFmpeg", ffmpeg)
    check("Whisper", whisper)
    check("Base de datos", database)
    check("OpenCV", opencv)
    return failures


def schedule_smoke_test(app, window, delay_ms=3000):
    def finish():
        failures = run_checks()
        window.close()
        if failures:
            log.error("Prueba del .exe con fallos: %s", "; ".join(failures))
        else:
            log.info("Prueba del .exe correcta")
        app.exit(1 if failures else 0)

    QTimer.singleShot(delay_ms, finish)
    # Que no se quede abierta si algo se cuelga.
    def hung():
        log.error("Prueba del .exe colgada")
        os._exit(2)

    QTimer.singleShot(120_000, hung)
