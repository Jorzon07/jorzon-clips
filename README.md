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

## Clips automáticos (sin pulsar nada)

Con OBS conectado, la app escucha el volumen de tus fuentes de audio (micrófono y audio del juego) y aprende tu volumen habitual. Cuando hay un momento fuerte (un grito, risas, una explosión), espera unos segundos y guarda el Replay Buffer ella sola. No necesita chat ni espectadores.

Después, cada clip se transcribe con Whisper en tu PC y se puntúa de 0 a 100 según la fuerza del audio y lo que dijiste ("no puede ser", risas, exclamaciones…). Los que no llegan a la puntuación mínima se marcan como descartados (el archivo no se borra). Los buenos aparecen en **Clips automáticos** con un recorte propuesto que empieza al principio de la frase; ábrelo en el editor, ajústalo y exporta.

Para que funcione:

1. Activa el Replay Buffer en OBS con **60 segundos o más**. Si está detenido, la app lo inicia sola.
2. En Configuración > Clips automáticos elige la sensibilidad. Empieza con "Media" y, si salen demasiados clips, pasa a "Baja".
3. Si tienes alertas o música que suenan fuerte, escribe el nombre de esas fuentes en "Fuentes de audio a ignorar".
4. La primera vez que se analice un clip se descargará el modelo de Whisper (small ≈ 460 MB). Con GPU NVIDIA va mucho más rápido; si no, usa la CPU.

En la página Clips automáticos verás en directo el nivel de cada fuente y el umbral a partir del cual se guarda un clip, útil para ajustar la sensibilidad.

## Uso manual durante el directo

| Acción | Cómo | Qué pasa |
| --- | --- | --- |
| Clip ahora | Botón "Clip ahora", atajo `Ctrl+Alt+C` o el atajo de OBS para guardar la repetición | OBS guarda los últimos segundos del Replay Buffer; la app lo importa y lo abre en el editor |
| Marcador | Botón "Añadir marcador" o atajo `Ctrl+Alt+M` (solo mientras OBS graba) | Se guarda el momento exacto de la grabación en curso |
| Fin de la grabación | Detener la grabación en OBS | La app importa la grabación y le asigna sus marcadores |

En el editor, los marcadores aparecen en amarillo en la línea de tiempo. Elige uno en "Marcadores" y pulsa "Seleccionar fragmento" para marcar automáticamente los segundos de antes y después (ajustables en Configuración).

Los atajos son globales: funcionan aunque estés dentro del juego. Si otro programa ya usa la combinación, cámbiala en Configuración.

Los ajustes se guardan en `data/settings.json`. La clave de Gemini y la contraseña de OBS van aparte, en el Administrador de credenciales de Windows (aparecen como «JorzonClips/...»).

## Estructura

```
src/
  main.py                      Arranque y ventana principal (lo común)
  presentation/window/         La ventana, repartida por áreas:
    home.py                      Inicio y lista «Antes del directo»
    live.py                      OBS en vivo, atajos y marcadores
    auto_clips.py                Clips automáticos, Gemini, directo completo y Shorts
    editor.py                    Editor manual y línea de tiempo
    library.py                   Grabaciones y «Mis clips»
    geometry.py                  Tamaño y posición de la ventana
    style.py, constants.py       Tema «Galería de Shorts» y constantes
  presentation/pages/          Inicio, Clips automáticos, Configuración
  presentation/dialogs/        Revisar subtítulos y vista previa del Short
  presentation/widgets/        Tarjetas de clips, medidores de audio, línea de tiempo
  domain/models/               Grabación, clip, clip automático, marcador
  domain/services/             Detector por audio, puntuación, subtítulos, gustos…
  application/                 Trabajadores en segundo plano y puente con OBS
  infrastructure/
    obs/obs_gateway.py         Conexión obs-websocket
    ai/                        Whisper (transcriber.py) y Gemini (clip_judge.py)
    media/                     FFmpeg: recortes, Shorts, miniaturas
    database/                  SQLite (data/jorzon_clips.db)
    config/                    Ajustes y almacén seguro de claves
    paths.py                   Carpeta de datos
data/                          Base de datos, clips, miniaturas y caché (no se versiona)
tests/                         Pruebas; tests/ui abre la app con un OBS falso
```

## Pruebas

```
python -m pytest tests              # todas (unos 30 s)
python -m pytest tests -m "not ui"  # solo las rápidas
```

Las pruebas usan una carpeta de datos temporal y no tocan tus ajustes, tus clips ni tus claves.
