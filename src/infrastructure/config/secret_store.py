"""Guardar claves (Gemini, contraseña de OBS) en el Administrador de
credenciales de Windows en vez de en settings.json.

Usa la API de Windows directamente (advapi32), sin dependencias. En
otros sistemas no hay almacén y las claves siguen en settings.json.
"""

import ctypes
import os
import sys

from src.infrastructure.app_logging import get_logger


log = get_logger("config")

TARGET_PREFIX = "JorzonClips/"


class WindowsCredentialStore:
    """Credenciales genéricas: aparecen en Panel de control >
    Administrador de credenciales > Credenciales de Windows como
    «JorzonClips/...»."""

    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2
    ERROR_NOT_FOUND = 1168

    def __init__(self):
        from ctypes import wintypes

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        self._CREDENTIAL = CREDENTIAL
        api = ctypes.WinDLL("advapi32", use_last_error=True)

        self._write = api.CredWriteW
        self._write.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        self._write.restype = wintypes.BOOL

        self._read = api.CredReadW
        self._read.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            ctypes.POINTER(ctypes.POINTER(CREDENTIAL)),
        ]
        self._read.restype = wintypes.BOOL

        self._delete = api.CredDeleteW
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL

        self._free = api.CredFree
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = None

    def get(self, name):
        pointer = ctypes.POINTER(self._CREDENTIAL)()
        if not self._read(TARGET_PREFIX + name, self.CRED_TYPE_GENERIC, 0,
                          ctypes.byref(pointer)):
            error = ctypes.get_last_error()
            if error == self.ERROR_NOT_FOUND:
                return None
            raise OSError(error, "CredReadW falló")
        try:
            credential = pointer.contents
            data = ctypes.string_at(
                credential.CredentialBlob, credential.CredentialBlobSize
            )
            return data.decode("utf-16-le")
        finally:
            self._free(pointer)

    def set(self, name, value):
        if not value:
            self.delete(name)
            return
        blob = value.encode("utf-16-le")
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        credential = self._CREDENTIAL()
        credential.Type = self.CRED_TYPE_GENERIC
        credential.TargetName = TARGET_PREFIX + name
        credential.CredentialBlobSize = len(blob)
        credential.CredentialBlob = ctypes.cast(
            buffer, ctypes.POINTER(ctypes.c_ubyte)
        )
        credential.Persist = self.CRED_PERSIST_LOCAL_MACHINE
        credential.UserName = "JorzonClips"
        if not self._write(ctypes.byref(credential), 0):
            raise OSError(ctypes.get_last_error(), "CredWriteW falló")

    def delete(self, name):
        if not self._delete(TARGET_PREFIX + name, self.CRED_TYPE_GENERIC, 0):
            error = ctypes.get_last_error()
            if error != self.ERROR_NOT_FOUND:
                raise OSError(error, "CredDeleteW falló")


def default_secret_store():
    """El almacén de Windows, o None si no se puede usar.

    Las pruebas ponen JORZON_CLIPS_SECRETS=off para no tocar tus claves.
    """
    if os.environ.get("JORZON_CLIPS_SECRETS") == "off":
        return None
    if sys.platform != "win32":
        return None
    try:
        return WindowsCredentialStore()
    except Exception as error:
        log.warning("Sin Administrador de credenciales: %s", error)
        return None
