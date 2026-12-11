# -*- mode: python ; coding: utf-8 -*-
# Empaquetar la app para Windows:
#     pip install -r requirements-dev.txt pyinstaller
#     pyinstaller JorzonClips.spec --noconfirm
# Resultado: dist/JorzonClips/JorzonClips.exe (carpeta completa, sin
# necesitar Python ni el .venv). Ver «Instalador» en el README.

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
)

datas = []
binaries = []

# FFmpeg que trae imageio-ffmpeg (la app no usa el del sistema).
datas += collect_data_files("imageio_ffmpeg")
# Detector de voz de Whisper (silero_vad_*.onnx).
datas += collect_data_files("faster_whisper")
# Motor de Whisper (DLL de CTranslate2, cuDNN incluido).
binaries += collect_dynamic_libs("ctranslate2")

a = Analysis(
    ["jorzon_clips.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "src.smoke_test",
        "faster_whisper",
        "ctranslate2",
        "onnxruntime",
    ],
    excludes=[
        # Grandes y la app no los usa.
        "torch", "torchvision", "tensorflow", "matplotlib", "tkinter",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick", "PySide6.QtPdf", "PySide6.Qt3DCore",
        "pytest",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JorzonClips",
    console=False,          # sin ventana negra de consola
    disable_windowed_traceback=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="JorzonClips",
    upx=False,
)
