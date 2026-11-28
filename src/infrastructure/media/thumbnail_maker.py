"""Miniaturas 1280x720 para el vídeo de YouTube, con plantilla.

1. Se sacan fotogramas de los mejores tramos del directo y se puntúan
   con OpenCV: nitidez, color y si se te ve la cara.
2. Con los mejores (separados en el tiempo) se componen las miniaturas
   con Pillow: el juego de fondo con más color, tu cámara en grande con
   borde blanco y el texto de Gemini en letras gruesas con borde negro.

Los fotogramas elegidos se guardan junto a las miniaturas para poder
rehacerlas con otro texto aunque la grabación ya no exista.
"""

import json
import math
import subprocess
import tempfile
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from src.domain.services.thumbnail_plan import (
    background_box,
    candidate_times,
    pick_distinct,
    reaction_times,
    split_text,
)
from src.infrastructure.app_logging import get_logger
from src.infrastructure.paths import DATA_DIR, PROJECT_ROOT


log = get_logger("thumbnails")

THUMB_W, THUMB_H = 1280, 720
WORK_DIR = DATA_DIR / "cache" / "youtube"
META_FILE = "miniaturas.json"

FONT_CANDIDATES = [
    Path("C:/Windows/Fonts/impact.ttf"),
    Path("C:/Windows/Fonts/ariblk.ttf"),
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
# Estilos de las propuestas: (lado de la cara, color de la 1.ª línea,
# color de la 2.ª línea).
STYLES = [
    ("right", (255, 221, 0), (255, 255, 255)),
    ("left", (255, 255, 255), (255, 221, 0)),
    ("right", (255, 255, 255), (80, 230, 255)),
]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Detector de caras opcional (OpenCV 5 ya no trae los de Haar): si
# existe este modelo YuNet se usa; si no, se usa Haar (OpenCV 4) o se
# puntúa sin caras. Con la posición de la cámara no hace falta.
YUNET_MODEL = PROJECT_ROOT / "models" / "face_detection_yunet_2023mar.onnx"
# Bonificación de los fotogramas justo después de una reacción.
REACTION_BONUS = 0.15
_DETECTOR = None


def _detect_faces(image):
    """Cajas (x, y, w, h) de las caras, o [] si no hay detector."""
    global _DETECTOR
    if _DETECTOR is None:
        _DETECTOR = False
        try:
            if YUNET_MODEL.is_file() and hasattr(cv2, "FaceDetectorYN"):
                _DETECTOR = ("yunet", cv2.FaceDetectorYN.create(
                    str(YUNET_MODEL), "", (320, 320), 0.8
                ))
            elif hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
                _DETECTOR = ("haar", cv2.CascadeClassifier(
                    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                ))
        except cv2.error as error:
            log.warning("Sin detector de caras: %s", error)
    if not _DETECTOR:
        return []

    kind, detector = _DETECTOR
    try:
        if kind == "yunet":
            detector.setInputSize((image.shape[1], image.shape[0]))
            _, faces = detector.detect(image)
            return [] if faces is None else [tuple(int(v) for v in f[:4]) for f in faces]
        gray = cv2.equalizeHist(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        return list(detector.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(28, 28)
        ))
    except cv2.error as error:
        log.warning("Fallo detectando caras: %s", error)
        return []


def _read_image(path):
    """cv2.imread no abre rutas con tildes en Windows: leer los bytes."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def _font(size):
    for path in FONT_CANDIDATES:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def _rect_pixels(rect, width, height):
    x, y, w, h = rect
    return (int(x * width), int(y * height),
            int((x + w) * width), int((y + h) * height))


# --- Fotogramas -------------------------------------------------------------

def extract_frame(source, time, output):
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-nostdin",
        "-loglevel", "error", "-ss", f"{float(time):.3f}", "-i", str(source),
        "-frames:v", "1", "-vf", "scale='min(1920,iw)':-2", str(output),
    ]
    result = subprocess.run(
        command, capture_output=True, timeout=60, creationflags=_NO_WINDOW
    )
    return result.returncode == 0 and Path(output).is_file()


def find_face(image, region=None):
    """Caja (x1, y1, x2, y2) de la cara más grande, o None.

    region: (x1, y1, x2, y2) donde buscar (la cámara), en píxeles."""
    ox, oy = 0, 0
    if region:
        x1, y1, x2, y2 = region
        image = image[y1:y2, x1:x2]
        ox, oy = x1, y1
    if image is None or image.size == 0:
        return None
    scale = min(1.0, 640 / max(image.shape[1], 1))
    small = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
    faces = _detect_faces(small)
    if len(faces) == 0:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return (int(x / scale) + ox, int(y / scale) + oy,
            int((x + w) / scale) + ox, int((y + h) / scale) + oy)


def score_frame(image, camera_rect=None):
    """Nota 0..1 del fotograma y la caja de la cara (o None)."""
    height, width = image.shape[:2]
    scale = min(1.0, 640 / max(width, 1))
    small = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    sharp = cv2.Laplacian(gray, cv2.CV_64F).var()
    sharp_n = min(1.0, math.log10(1 + sharp) / 3)

    b, g, r = [channel.astype(np.float64) for channel in cv2.split(small)]
    rg, yb = r - g, 0.5 * (r + g) - b
    colorful = math.hypot(rg.std(), yb.std()) + 0.3 * math.hypot(rg.mean(), yb.mean())
    color_n = min(1.0, colorful / 100)

    brightness = gray.mean()
    penalty = 0.0 if 45 < brightness < 215 else 0.4

    region = _rect_pixels(camera_rect, width, height) if camera_rect else None
    face = find_face(image, region)
    face_n = 1.0 if face else 0.0

    score = 0.4 * sharp_n + 0.3 * color_n + 0.3 * face_n - penalty
    return max(0.0, min(1.0, score)), face


# --- Composición -------------------------------------------------------------

def _cover(image, width, height):
    ratio = max(width / image.width, height / image.height)
    resized = image.resize(
        (max(width, round(image.width * ratio)), max(height, round(image.height * ratio))),
        Image.LANCZOS,
    )
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _person_box(frame_size, camera_rect, face):
    """Qué recortar para poner tu cara en grande."""
    width, height = frame_size
    if camera_rect:
        return _rect_pixels(camera_rect, width, height)
    if face:
        x1, y1, x2, y2 = face
        w, h = x2 - x1, y2 - y1
        cx = (x1 + x2) / 2
        box_w = w * 2.4
        return (
            max(0, int(cx - box_w / 2)), max(0, int(y1 - h * 0.7)),
            min(width, int(cx + box_w / 2)), min(height, int(y2 + h * 1.6)),
        )
    return None


def _fit_font(draw, lines, max_width, max_height):
    size = 230
    while size > 40:
        font = _font(size)
        stroke = max(4, size // 11)
        widths = [
            draw.textbbox((0, 0), line, font=font, stroke_width=stroke)[2]
            for line in lines
        ]
        line_height = int(size * 1.02)
        if max(widths) <= max_width and line_height * len(lines) <= max_height:
            return font, stroke, line_height
        size -= 8
    return _font(size), max(4, size // 11), int(size * 1.02)


def compose_thumbnail(frame_path, text, output, camera_rect=None, face=None,
                      style=0):
    """Crear una miniatura a partir de un fotograma. Devuelve la ruta."""
    side, first_colour, second_colour = STYLES[style % len(STYLES)]
    frame = Image.open(frame_path).convert("RGB")
    person = _person_box(frame.size, camera_rect, face)

    background = frame.copy()
    if camera_rect:
        # La cámara pequeña del directo no debe verse dos veces: se usa
        # la parte del juego que no la toca o, si no se puede, se difumina.
        camera = _rect_pixels(camera_rect, *frame.size)
        box = background_box(frame.width, frame.height, camera)
        if box:
            background = background.crop(box)
        else:
            region = background.crop(camera).filter(ImageFilter.GaussianBlur(30))
            background.paste(region, camera[:2])
    background = _cover(background, THUMB_W, THUMB_H)
    background = ImageEnhance.Color(background).enhance(1.35)
    background = ImageEnhance.Contrast(background).enhance(1.12)
    canvas = background.convert("RGBA")

    # Degradado oscuro bajo el texto para que se lea siempre.
    shade = Image.new("L", (THUMB_W, THUMB_H), 0)
    shade_draw = ImageDraw.Draw(shade)
    for x in range(THUMB_W):
        distance = x if side == "right" else THUMB_W - 1 - x
        alpha = int(170 * max(0.0, 1 - distance / (THUMB_W * 0.65)))
        shade_draw.line([(x, 0), (x, THUMB_H)], fill=alpha)
    canvas = Image.composite(
        Image.new("RGBA", canvas.size, (0, 0, 0, 255)), canvas, shade
    )

    text_left, text_right = 40, THUMB_W - 40
    if person:
        crop = frame.crop(person)
        target_h = int(THUMB_H * 0.80)
        ratio = target_h / crop.height
        crop_w = min(int(crop.width * ratio), int(THUMB_W * 0.46))
        crop = _cover(crop, crop_w, target_h)
        crop = ImageEnhance.Color(crop).enhance(1.15)

        border = 8
        framed = Image.new("RGBA", (crop_w + border * 2, target_h + border * 2), "white")
        framed.paste(crop, (border, border))
        x = THUMB_W - framed.width - 30 if side == "right" else 30
        y = THUMB_H - framed.height - 25

        shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rectangle(
            [x + 10, y + 12, x + framed.width + 10, y + framed.height + 12],
            fill=(0, 0, 0, 150),
        )
        canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(10)))
        canvas.paste(framed, (x, y))
        if side == "right":
            text_right = x - 30
        else:
            text_left = x + framed.width + 30

    draw = ImageDraw.Draw(canvas)
    best = None
    for count in (1, 2, 3):
        option = split_text(text, count)
        if not option or (best and option == best[0]):
            continue
        fitted = _fit_font(
            draw, option, text_right - text_left, int(THUMB_H * 0.78)
        )
        if best is None or fitted[0].size > best[1][0].size:
            best = (option, fitted)
    if best:
        lines, (font, stroke, line_height) = best
        y = 40
        for index, line in enumerate(lines):
            colour = first_colour if index == 0 else second_colour
            draw.text(
                (text_left, y), line, font=font, fill=colour,
                stroke_width=stroke, stroke_fill=(0, 0, 0),
            )
            y += line_height

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output, "JPEG", quality=90, optimize=True)
    return output


# --- Todo junto ---------------------------------------------------------------

def make_thumbnails(source, sections, text, folder, camera_rect=None, count=3,
                    transcript=None, should_stop=None):
    """Elegir fotogramas y crear `count` miniaturas en folder.

    Devuelve las rutas de las miniaturas (puede ser una lista vacía).
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    scored = []
    faces = {}
    with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_name:
        temp = Path(temp_name)
        reactions = set(reaction_times(transcript, sections))
        for time in sorted(reactions | set(candidate_times(sections))):
            if should_stop and should_stop():
                raise InterruptedError("Cancelado.")
            frame_path = temp / f"{time:.2f}.png"
            if not extract_frame(source, time, frame_path):
                continue
            image = _read_image(frame_path)
            if image is None:
                continue
            score, face = score_frame(image, camera_rect)
            if time in reactions:
                score += REACTION_BONUS
            scored.append((time, score))
            faces[time] = face

        frames = []
        for number, (time, score) in enumerate(pick_distinct(scored, count), start=1):
            target = folder / f"fondo_{number}.png"
            (temp / f"{time:.2f}.png").replace(target)
            frames.append({
                "file": target.name, "time": time, "score": round(score, 3),
                "face": list(faces[time]) if faces[time] else None,
            })

    meta = {"camera_rect": list(camera_rect) if camera_rect else None,
            "frames": frames}
    (folder / META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log.info("Fotogramas para miniaturas: %s",
             ", ".join(f"{f['time']:.0f}s ({f['score']})" for f in frames))
    return recompose_thumbnails(folder, text)


def recompose_thumbnails(folder, text):
    """Rehacer las miniaturas de folder con otro texto."""
    folder = Path(folder)
    try:
        meta = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    camera_rect = tuple(meta["camera_rect"]) if meta.get("camera_rect") else None
    outputs = []
    for index, frame in enumerate(meta.get("frames", [])):
        source = folder / frame["file"]
        if not source.is_file():
            continue
        outputs.append(compose_thumbnail(
            source, text, folder / f"miniatura_{index + 1}.jpg",
            camera_rect=camera_rect,
            face=tuple(frame["face"]) if frame.get("face") else None,
            style=index,
        ))
    return [str(path) for path in outputs]


# --- Con IA generativa ----------------------------------------------------

def ai_thumbnails(folder):
    """Miniaturas ya generadas con IA en folder, de la más nueva a la más vieja."""
    files = sorted(Path(folder).glob("miniatura_ia_*.jpg"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return [str(path) for path in files]


def ai_source_images(folder, index=0):
    """Imágenes reales para la IA: el fotograma y tu cámara recortada.

    index elige el fotograma (se van alternando entre generaciones)."""
    folder = Path(folder)
    meta = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
    frames = [f for f in meta.get("frames", []) if (folder / f["file"]).is_file()]
    if not frames:
        raise FileNotFoundError("No quedan fotogramas para la miniatura.")
    frame_info = frames[index % len(frames)]
    frame = Image.open(folder / frame_info["file"]).convert("RGB")

    images = [frame]
    camera_rect = tuple(meta["camera_rect"]) if meta.get("camera_rect") else None
    face = tuple(frame_info["face"]) if frame_info.get("face") else None
    person = _person_box(frame.size, camera_rect, face)
    if person:
        images.append(frame.crop(person))
    return images


def generate_ai_thumbnail(folder, generator, prompt):
    """Crear una miniatura más con la IA. Devuelve su ruta."""
    folder = Path(folder)
    existing = list(folder.glob("miniatura_ia_*.jpg"))
    numbers = [
        int(p.stem.rsplit("_", 1)[-1]) for p in existing
        if p.stem.rsplit("_", 1)[-1].isdigit()
    ]
    number = max(numbers, default=0) + 1
    images = ai_source_images(folder, index=number - 1)
    return str(generator.generate(images, prompt, folder / f"miniatura_ia_{number}.jpg"))
