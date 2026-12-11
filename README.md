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

Para desarrollar y pasar las pruebas instala también pytest:

```powershell
pip install -r requirements-dev.txt
```

## Arrancar

Desde la carpeta del proyecto:

```powershell
.venv\Scripts\activate
python -m src.main
```

## Instalador (sin Python)

GitHub construye `JorzonClips.exe` con PyInstaller y comprueba que arranca
(`.github/workflows/instalador.yml`). Se lanza solo al cambiar el
empaquetado o `requirements.txt`, al crear una etiqueta `v*` o a mano en
**Actions → Instalador → Run workflow**. Descarga `JorzonClips-windows.zip`
de «Artifacts», descomprímelo y abre `JorzonClips\JorzonClips.exe`.

- Los datos van en la carpeta `data` junto al `.exe`. Para seguir usando
  los de siempre, copia tu carpeta `data` allí o crea la variable de
  entorno `JORZON_CLIPS_DATA` con la ruta (p. ej. `D:\jorzon-clips\data`).
- El modelo de cara opcional va en `models\` junto al `.exe`.

Para construirlo en tu PC:

```powershell
pip install -r requirements.txt pyinstaller
pyinstaller JorzonClips.spec --noconfirm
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

## Vídeo para YouTube y miniaturas

Al terminar cada directo (al parar la grabación en OBS), la app monta sola un vídeo horizontal (1920x1080) de como máximo 40 minutos con lo más destacado, con su título, descripción, capítulos y un resumen detallado del directo con un prompt para crear la miniatura con la IA que prefieras:

1. Whisper transcribe la grabación (si ya se analizó el directo, se reutiliza la transcripción).
2. Gemini elige los mejores tramos en orden, entre el 75 % y el 100 % de la duración máxima (40 minutos por defecto; si se queda corto le pide más tramos y nunca la supera), y propone capítulos, título, descripción, etiquetas y el texto de la miniatura.
3. Se quitan los silencios largos de cada tramo y se añaden la intro, el outro y la música (los subtítulos vienen desactivados) de los Shorts (solo bajo el directo, bajando cuando hablas).
4. La portada: con clave de OpenAI, una ilustración nueva (no un fotograma) con el estilo y la mascota de tu portada de referencia, el logo del juego y una escena del mejor momento que describe Gemini. Sin clave, 3 miniaturas de plantilla con fotogramas del directo.

También puedes crearlo a mano: **Grabaciones → elige el directo → Crear vídeo para YouTube**. Al terminar, **Ver último vídeo de YouTube** muestra el título, la descripción con capítulos y las etiquetas para copiarlos, y las miniaturas; puedes cambiar el texto y pulsar **Rehacer miniaturas**. Todo se guarda en `data/clips/youtube` (el vídeo, un `.txt` con los textos y la carpeta «… - miniaturas»).

En **Configuración → Vídeo para YouTube** puedes desactivar la creación automática, cambiar la duración máxima y elegir intro y outro. Si también está activado «Borrar la grabación completa», no se borra hasta que el vídeo esté hecho.

**Resumen y prompt para la miniatura:** el `.txt` del vídeo y la ventana **Ver último vídeo de YouTube** traen un resumen detallado de lo que pasó y un prompt listo para pegar en otra IA de imágenes (botón **Copiar prompt + resumen**). Las miniaturas automáticas vienen desactivadas; actívalas en Configuración si las quieres.

**Portada con IA (opcional):** guarda tu portada de referencia como `data/referencia_miniatura.png` (o elígela en Configuración) y describe tu mascota. Al terminar el vídeo, la app dibuja una ilustración nueva y la guarda como `miniatura_ia_N.jpg`. En **Configuración → Vídeo para YouTube → Portada con** eliges el servicio: «Automático» prueba OpenAI (si pusiste clave, de pago), luego Gemini con tu clave (ve tu portada de referencia; depende de tu cuota gratuita) y por último Pollinations (gratis y sin cuenta, pero solo recibe texto). En la ventana del resultado puedes cambiar el juego o la escena y pulsar **✨ Generar portada con IA** para otra.

Las miniaturas usan la posición de la cámara de los Shorts. Si no la tienes configurada, y quieres que la app busque tu cara en el fotograma, descarga el modelo `face_detection_yunet_2023mar.onnx` de [opencv_zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) y ponlo en la carpeta `models/` (opcional).

## Estructura

```
src/
  main.py                      Arranque y ventana principal (lo común)
  presentation/window/         La ventana, repartida por áreas:
    home.py                      Inicio y lista «Antes del directo»
    live.py                      OBS en vivo, atajos y marcadores
    auto_clips.py                Clips automáticos, Gemini, directo completo y Shorts
    editor.py                    Editor manual (página, reproductor, recorte)
    editor_export.py             Exportar desde el editor
    editor_music.py              Música de fondo en el editor
    editor_timeline.py           Línea de tiempo y sus miniaturas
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

Necesitan `pip install -r requirements-dev.txt`.

```
python -m pytest tests              # todas (unos 30 s)
python -m pytest tests -m "not ui"  # solo las rápidas
python -m ruff check src tests       # errores en el código
```

En GitHub se pasan solas (Ruff y todas las pruebas, en Windows) con cada push: ver `.github/workflows/pruebas.yml`.

Las pruebas usan una carpeta de datos temporal y no tocan tus ajustes, tus clips ni tus claves.
