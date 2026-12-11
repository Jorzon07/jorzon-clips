"""Comprobar que queda sitio en el disco antes de crear un vídeo.

El tamaño final no se conoce de antemano (se codifica con calidad
constante), así que se estima con el bitrate de la grabación original:
volver a codificarla con buena calidad ocupa algo parecido.
"""

import shutil
from pathlib import Path


GB = 1024 ** 3
# Sitio que se deja libre siempre, para no llenar el disco del todo
# (OBS puede estar grabando en él).
SAFETY_MARGIN = 2 * GB


class NotEnoughSpaceError(OSError):
    """No queda espacio suficiente para crear el vídeo."""


def bytes_per_second(source, duration):
    """Bitrate medio de la grabación, en bytes por segundo (0 si no se
    puede saber)."""
    try:
        size = Path(source).stat().st_size
    except OSError:
        return 0.0
    if not duration or duration <= 0:
        return 0.0
    return size / float(duration)


def estimate_bytes(source, source_duration, output_seconds, copies=1):
    """Bytes que ocupará un vídeo de output_seconds sacado de source.

    copies: cuántas veces existe a la vez en disco (p. ej. 2 si se
    codifican partes y luego se unen en otro archivo)."""
    rate = bytes_per_second(source, source_duration)
    return int(rate * max(0.0, float(output_seconds)) * copies)


def _existing_folder(path):
    path = Path(path).resolve()
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def _gb(value):
    return f"{value / GB:.1f} GB"


def ensure_free_space(path, needed, margin=SAFETY_MARGIN):
    """Lanzar NotEnoughSpaceError si en el disco de path no caben
    needed bytes más el margen."""
    folder = _existing_folder(path)
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        # Si no se puede consultar, no impedir el trabajo.
        return
    if free >= needed + margin:
        return
    drive = folder.anchor or str(folder)
    raise NotEnoughSpaceError(
        f"No hay espacio suficiente en {drive}: quedan {_gb(free)} y hacen "
        f"falta unos {_gb(needed + margin)} (incluye {_gb(margin)} de "
        "margen). Libera espacio y vuelve a intentarlo."
    )


def _same_disk(a, b):
    try:
        return _existing_folder(a).stat().st_dev == _existing_folder(b).stat().st_dev
    except OSError:
        return True


def check_space_for_render(source, source_duration, output_seconds,
                           work_dir, output, work_copies=2, done_bytes=0):
    """Comprobar el sitio antes de codificar un vídeo de output_seconds.

    En work_dir conviven las partes codificadas y el archivo unido
    (work_copies). Si output está en otro disco, allí hace falta otra
    copia. done_bytes: lo que ya está hecho de antes (p. ej. partes de
    un trabajo pausado), que no hay que volver a contar."""
    one = estimate_bytes(source, source_duration, output_seconds)
    in_work = max(0, one * work_copies - int(done_bytes))
    if _same_disk(work_dir, Path(output).parent):
        ensure_free_space(work_dir, in_work)
    else:
        ensure_free_space(work_dir, in_work)
        ensure_free_space(Path(output).parent, one)
