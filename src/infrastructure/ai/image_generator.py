"""Miniaturas generadas con la API de imágenes de OpenAI (estilo ChatGPT).

No se inventa la imagen de cero: se envían fotogramas reales del directo
(el juego y tu cámara) y el modelo los convierte en una miniatura de
YouTube con el texto de Gemini. Solo se llama cuando pulsas el botón.
Usa solo la biblioteca estándar (urllib), sin dependencias nuevas.
"""

import base64
import io
import json
import uuid
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from src.infrastructure.app_logging import get_logger


log = get_logger("ai_images")

API_URL = "https://api.openai.com/v1/images/edits"
DEFAULT_MODEL = "gpt-image-1"
# Lo más parecido a 16:9 que acepta la API; luego se recorta a 1280x720.
SIZE = "1536x1024"
QUALITIES = ("low", "medium", "high")

PROMPT = """Create a high-impact YouTube gaming thumbnail, 16:9 landscape.

Use the attached images as the real source material:
- the first image is a frame of the livestream (gameplay);
- the other images show the streamer's webcam.

Rules:
- The streamer must be clearly the same real person: keep the face, \
features, hair, skin tone and clothes faithful. Make the facial \
expression a bit more energetic, matching the moment, but never \
change who they are.
- Put the streamer big in the foreground on one side, cut out from \
their room, with a subtle bright outline/rim light.
- Use the gameplay as the background, recognizable but more dramatic: \
vivid saturated colors, high contrast, depth, a bit of glow.
- Add this text exactly, in Spanish, in huge bold uppercase letters \
with a thick black outline, easy to read on a phone: "{text}"
- No other text, no logos, no watermarks, no borders, no UI from the \
stream (chat, alerts, overlays).

What happens in the video: {title}
Mood: {mood}
Channel: {context}
"""

MOOD_WORDS = {
    "epico": "epic, triumphant",
    "gracioso": "funny, chaotic",
    "tenso": "tense, scary, suspenseful",
    "emotivo": "emotional",
    "chill": "relaxed, cozy",
}


class ImageGeneratorError(Exception):
    pass


def build_prompt(text, title="", mood="", context=""):
    return PROMPT.format(
        text=" ".join(str(text or "").split()).upper(),
        title=title.strip() or "a gaming livestream highlight",
        mood=MOOD_WORDS.get(mood, mood or "exciting"),
        context=context.strip() or "Spanish-speaking gaming streamer",
    )


def encode_multipart(fields, files):
    """Cuerpo multipart/form-data. files: [(campo, nombre, bytes)]."""
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    for name, value in fields.items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.write(str(value).encode("utf-8"))
        body.write(b"\r\n")
    for name, filename, data in files:
        body.write(f"--{boundary}\r\n".encode())
        body.write(
            f'Content-Disposition: form-data; name="{name}"; '
            f'filename="{filename}"\r\n'.encode()
        )
        body.write(b"Content-Type: image/png\r\n\r\n")
        body.write(data)
        body.write(b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    return body.getvalue(), f"multipart/form-data; boundary={boundary}"


def _png_bytes(image, max_side=1536):
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def fit_16_9(data, width=1280, height=720):
    """Recortar y escalar la imagen de la API a 1280x720."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    ratio = max(width / image.width, height / image.height)
    image = image.resize(
        (max(width, round(image.width * ratio)), max(height, round(image.height * ratio))),
        Image.LANCZOS,
    )
    left = (image.width - width) // 2
    top = (image.height - height) // 2
    return image.crop((left, top, left + width, top + height))


def _friendly(code, detail):
    if code == 401:
        return "La clave de OpenAI no es válida."
    if code == 403:
        return ("Tu cuenta de OpenAI no tiene acceso a este modelo de "
                "imágenes (a veces hay que verificar la organización).")
    if code == 429:
        return "OpenAI: sin saldo o demasiadas peticiones. Revisa tu cuenta."
    if code == 400 and "safety" in detail.lower():
        return "OpenAI rechazó la imagen por sus normas de contenido."
    return f"OpenAI respondió con un error ({code}): {detail[:200]}"


class OpenAIThumbnailGenerator:

    def __init__(self, api_key, model=DEFAULT_MODEL, quality="medium",
                 timeout=240):
        if not (api_key or "").strip():
            raise ImageGeneratorError("Falta la clave de OpenAI.")
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self.quality = quality if quality in QUALITIES else "medium"
        self.timeout = timeout

    def generate(self, images, prompt, output):
        """images: imágenes de Pillow (fotograma primero). Guarda un JPG
        1280x720 en output y lo devuelve."""
        files = [
            ("image[]", f"imagen_{index}.png", _png_bytes(image))
            for index, image in enumerate(images, start=1)
        ]
        fields = {
            "model": self.model,
            "prompt": prompt,
            "size": SIZE,
            "quality": self.quality,
            "n": 1,
            # Mantener fieles las caras de las fotos.
            "input_fidelity": "high",
        }
        try:
            response = self._post(fields, files)
        except ImageGeneratorError as error:
            # Modelos que no aceptan input_fidelity: reintentar sin él.
            if "input_fidelity" not in str(error):
                raise
            fields.pop("input_fidelity")
            response = self._post(fields, files)

        try:
            data = base64.b64decode(response["data"][0]["b64_json"])
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ImageGeneratorError("OpenAI no devolvió ninguna imagen.") from error

        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        fit_16_9(data).save(output, "JPEG", quality=92, optimize=True)
        usage = response.get("usage") or {}
        log.info("Miniatura con IA (%s, %s): %s, tokens %s", self.model,
                 self.quality, output.name, usage.get("total_tokens", "?"))
        return output

    def _post(self, fields, files):
        body, content_type = encode_multipart(fields, files)
        request = urllib.request.Request(
            API_URL, data=body, method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": content_type,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as reply:
                return json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode("utf-8"))["error"]["message"]
            except Exception:
                detail = str(error)
            log.warning("OpenAI %s: %s", error.code, detail)
            if error.code == 400 and "input_fidelity" in detail:
                raise ImageGeneratorError(f"input_fidelity: {detail}") from error
            raise ImageGeneratorError(_friendly(error.code, detail)) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ImageGeneratorError(
                f"No se pudo conectar con OpenAI: {error}"
            ) from error
