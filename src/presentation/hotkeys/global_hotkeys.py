
"""Atajos de teclado globales para Windows.

Usa RegisterHotKey de la API de Windows, así los atajos funcionan
aunque el foco esté en el juego o en OBS. En otros sistemas no
hace nada.
"""

import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal


WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
}

_SPECIAL_KEYS = {
    "space": 0x20,
    "insert": 0x2D,
    "ins": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "pause": 0x13,
}


def parse_hotkey(text):
    """Convertir "Ctrl+Alt+C" en (modificadores, código de tecla).

    Lanza ValueError si el texto no es válido. Se exige al menos un
    modificador para no bloquear teclas normales en los juegos,
    salvo para las teclas de función (F1-F24).
    """
    parts = [
        part.strip().lower()
        for part in str(text).split("+")
        if part.strip()
    ]

    if not parts:
        raise ValueError("El atajo está vacío.")

    modifiers = 0

    for part in parts[:-1]:
        if part not in _MODIFIERS:
            raise ValueError(f"Modificador desconocido: {part}")
        modifiers |= _MODIFIERS[part]

    key = parts[-1]

    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key in _SPECIAL_KEYS:
        vk = _SPECIAL_KEYS[key]
    else:
        raise ValueError(f"Tecla no compatible: {key}")

    if modifiers == 0 and not 0x70 <= vk <= 0x87:
        raise ValueError(
            "Usa al menos Ctrl, Alt o Shift (o una tecla F1-F24)."
        )

    return modifiers, vk


class _HotkeyFilter(QAbstractNativeEventFilter):

    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        if hasattr(event_type, "data"):
            event_type = event_type.data()

        if isinstance(event_type, str):
            event_type = event_type.encode()

        if bytes(event_type) != b"windows_generic_MSG":
            return False, 0

        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))

        if msg.message == WM_HOTKEY:
            self._callback(int(msg.wParam))
            return True, 0

        return False, 0


class GlobalHotkeys(QObject):

    activated = Signal(str)

    def __init__(self, app, parent=None):
        super().__init__(parent)

        self._app = app
        self._ids = {}
        self._next_id = 0xB000
        self._filter = None
        self.available = sys.platform == "win32"

        if self.available:
            self._filter = _HotkeyFilter(self._on_hotkey)
            app.installNativeEventFilter(self._filter)

    def register(self, name, text):
        """Registrar un atajo. Devuelve un mensaje de error o None."""
        if not self.available:
            return "Los atajos globales solo funcionan en Windows."

        try:
            modifiers, vk = parse_hotkey(text)
        except ValueError as error:
            return str(error)

        import ctypes

        hotkey_id = self._next_id
        self._next_id += 1

        ok = ctypes.windll.user32.RegisterHotKey(
            None, hotkey_id, modifiers | MOD_NOREPEAT, vk
        )

        if not ok:
            return (
                f"No se pudo registrar {text}: otro programa "
                "ya usa ese atajo."
            )

        self._ids[hotkey_id] = name
        return None

    def unregister_all(self):
        if not self.available:
            return

        import ctypes

        for hotkey_id in list(self._ids):
            ctypes.windll.user32.UnregisterHotKey(None, hotkey_id)

        self._ids.clear()

    def shutdown(self):
        self.unregister_all()

        if self._filter is not None:
            self._app.removeNativeEventFilter(self._filter)
            self._filter = None

    def _on_hotkey(self, hotkey_id):
        name = self._ids.get(hotkey_id)

        if name:
            self.activated.emit(name)
