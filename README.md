# Jorzon Clips

Aplicación de escritorio para sacar clips de tus directos de OBS, editarlos y exportarlos listos para redes sociales (16:9 y 9:16).

## Requisitos

- Windows 10/11 con Python 3.12
- OBS Studio 28 o superior (incluye obs-websocket 5)
- GPU NVIDIA opcional (exportación con NVENC; si falla se usa la CPU)

## Instalación

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Arrancar

Desde la carpeta del proyecto:

```powershell
.venv\Scripts\activate
python -m src.main
```

## Configurar OBS (una sola vez)

1. **Servidor WebSocket:** en OBS, `Herramientas > Ajustes del servidor WebSocket`. Activa el servidor y anota el puerto (4455 por defecto) y la contraseña.
2. **Replay Buffer:** en `Ajustes > Salida > Búfer de repetición`, actívalo y elige cuántos segundos guarda (por ejemplo 60). Después pulsa "Iniciar búfer de repetición" en OBS (o el botón "Iniciar Replay Buffer" de Jorzon Clips).
3. **Jorzon Clips:** abre `Configuración`, escribe puerto y contraseña y pulsa `Conectar`. Con "Conectar automáticamente" activado, la app se reconecta sola cada vez que abras OBS.

## Uso durante el directo

| Acción | Cómo | Qué pasa |
| --- | --- | --- |
| Clip ahora | Botón "Clip ahora", atajo `Ctrl+Alt+C` o el atajo de OBS para guardar la repetición | OBS guarda los últimos segundos del Replay Buffer; la app lo importa y lo abre en el editor |
| Marcador | Botón "Añadir marcador" o atajo `Ctrl+Alt+M` (solo mientras OBS graba) | Se guarda el momento exacto de la grabación en curso |
| Fin de la grabación | Detener la grabación en OBS | La app importa la grabación y le asigna sus marcadores |

En el editor, los marcadores aparecen en amarillo en la línea de tiempo. Elige uno en "Marcadores" y pulsa "Seleccionar fragmento" para marcar automáticamente los segundos de antes y después (ajustables en Configuración).

Los atajos son globales: funcionan aunque estés dentro del juego. Si otro programa ya usa la combinación, cámbiala en Configuración.

Los ajustes se guardan en `data/settings.json` (incluye la contraseña de OBS, por eso está fuera de git).

## Estructura

```
src/
  main.py                      Ventana principal
  domain/models/               Grabación, clip, marcador, perfiles de exportación
  application/                 Servicios y puente con OBS (obs_controller.py)
  infrastructure/
    obs/obs_gateway.py         Conexión obs-websocket
    media/                     FFmpeg: exportar, miniaturas, duración
    database/                  SQLite (data/jorzon_clips.db)
    config/settings_store.py   Ajustes de la app
  presentation/
    pages/settings_page.py     Página de Configuración
    hotkeys/global_hotkeys.py  Atajos globales de Windows
    widgets/timeline_widget.py Línea de tiempo
data/                          Base de datos, clips, miniaturas y caché (no se versiona)
```

## Siguientes pasos

1. Subtítulos automáticos con faster-whisper.
2. Vertical inteligente: webcam arriba y juego abajo usando las posiciones de las fuentes de OBS.
3. Detección automática de momentos (audio, chat, transcripción).
4. Publicación en YouTube Shorts y TikTok.
