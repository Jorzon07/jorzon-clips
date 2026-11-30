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
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

from src.infrastructure.app_logging import get_logger


log = get_logger("ai_images")

API_URL = "https://api.openai.com/v1/images/edits"
GENERATIONS_URL = "https://api.openai.com/v1/images/generations"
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

ILLUSTRATION_PROMPT = """Create a YouTube gaming thumbnail ILLUSTRATION, \
16:9 landscape. It must be a brand-new digital illustration, not a \
screenshot or a photo.

{reference_rule}

Composition:
- The channel mascot big in the foreground on the left: {mascot}. \
Exaggerated, expressive face that fits the scene ({mood}).
- The game title logo "{game}" big at the top left, as a stylized 3D \
metallic/grunge logo with glow, perfectly spelled.
- Scene in the middle and background, inspired by the game: {scene}
- Characters from the game with funny, exaggerated reactions; dramatic \
lighting, neon rim lights, glow, deep shadows, vivid saturated \
purple/blue/orange/red palette, high contrast, lots of depth.
- Keep the logo and faces away from the top and bottom edges (the \
image will be cropped a little to 16:9).
- No other text, no watermarks, no borders, no stream UI.

Channel: {context}
"""

REFERENCE_RULE = """The attached image is the cover of this channel's \
first video: copy its ART STYLE exactly (vibrant cartoon illustration, \
neon glow, thick clean outlines, cinematic lighting) and draw the \
mascot exactly as it appears there (same character design and \
clothes). Do NOT copy its game, logo, monsters or other characters: \
the new thumbnail is about the game and scene described below."""

NO_REFERENCE_RULE = """Style: vibrant cartoon digital illustration like \
a top gaming YouTube thumbnail, glossy semi-3D shading, thick clean \
outlines, intense neon purple and blue glow with red and orange accent \
lights, dark atmospheric background, cinematic lighting, high contrast."""

DEFAULT_MASCOT = (
    "a cute tabby cat with a futuristic VR visor showing a galaxy, "
    "headphones, and a dark hoodie with a white crown logo"
)

MOOD_WORDS = {
    "epico": "epic, triumphant",
    "gracioso": "funny, chaotic",
    "tenso": "tense, scary, suspenseful",
    "emotivo": "emotional",
    "chill": "relaxed, cozy",
}


class ImageGeneratorError(Exception):
    pass


def build_illustration_prompt(game, scene, mood="", context="", mascot="",
                              has_reference=True):
    return ILLUSTRATION_PROMPT.format(
        reference_rule=REFERENCE_RULE if has_reference else NO_REFERENCE_RULE,
        mascot=(mascot or "").strip() or DEFAULT_MASCOT,
        mood=MOOD_WORDS.get(mood, mood or "excited"),
        game=" ".join(str(game or "").split()) or "the game",
        scene=(scene or "").strip()
        or "the most exciting moment of the stream, with enemies and chaos",
        context=context.strip() or "Spanish-speaking gaming streamer",
    )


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
    # Se recorta más por abajo: arriba suele ir el logo del juego.
    top = (image.height - height) // 3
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
        if not files:
            # Sin imágenes de referencia: crear de cero.
            fields.pop("input_fidelity")
            response = self._post_json(fields)
            return self._save(response, output)
        try:
            response = self._post(fields, files)
        except ImageGeneratorError as error:
            # Modelos que no aceptan input_fidelity: reintentar sin él.
            if "input_fidelity" not in str(error):
                raise
            fields.pop("input_fidelity")
            response = self._post(fields, files)

        return self._save(response, output)

    def _save(self, response, output):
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

    def _post_json(self, fields):
        return self._send(GENERATIONS_URL, json.dumps(fields).encode("utf-8"),
                          "application/json")

    def _post(self, fields, files):
        body, content_type = encode_multipart(fields, files)
        return self._send(API_URL, body, content_type)

    def _send(self, url, body, content_type):
        request = urllib.request.Request(
            url, data=body, method="POST",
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


# --- Opciones gratuitas -------------------------------------------------------

GEMINI_IMAGE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"
POLLINATIONS_URL = "https://image.pollinations.ai/prompt/"

def _http(request, timeout, service):
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return reply.read(), reply.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        try:
            detail = error.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = str(error)
        log.warning("%s %s: %s", service, error.code, detail)
        if error.code == 429:
            raise ImageGeneratorError(
                f"{service}: sin cuota gratuita ahora mismo (prueba más tarde)."
            ) from error
        raise ImageGeneratorError(
            f"{service} respondió con un error ({error.code}): {detail[:150]}"
        ) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ImageGeneratorError(f"No se pudo conectar con {service}: {error}") from error


def _save_image(data, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        fit_16_9(data).save(output, "JPEG", quality=92, optimize=True)
    except Exception as error:
        raise ImageGeneratorError("La respuesta no era una imagen.") from error
    return output


class GeminiImageGenerator:
    """Modelo de imágenes de Gemini, con la clave que ya usa la app.
    Recibe tu portada de referencia. Que sea gratis depende de la cuota
    de tu cuenta de Google AI Studio."""

    name = "Gemini"
    uses_images = True

    def __init__(self, api_key, model=DEFAULT_GEMINI_IMAGE_MODEL, timeout=240):
        if not (api_key or "").strip():
            raise ImageGeneratorError("Falta la clave de Gemini.")
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_GEMINI_IMAGE_MODEL).strip()
        self.timeout = timeout

    def generate(self, images, prompt, output):
        parts = [{"text": prompt}] + [
            {"inline_data": {
                "mime_type": "image/png",
                "data": base64.b64encode(_png_bytes(image)).decode("ascii"),
            }}
            for image in images
        ]
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": "16:9"},
            },
        }
        request = urllib.request.Request(
            GEMINI_IMAGE_URL.format(model=self.model),
            data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json",
                     "x-goog-api-key": self.api_key},
        )
        raw, _ = _http(request, self.timeout, "Gemini")
        try:
            response = json.loads(raw.decode("utf-8"))
            for part in response["candidates"][0]["content"]["parts"]:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    data = base64.b64decode(inline["data"])
                    break
            else:
                raise KeyError("sin imagen")
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ImageGeneratorError("Gemini no devolvió ninguna imagen.") from error
        log.info("Portada con Gemini (%s): %s", self.model, Path(output).name)
        return _save_image(data, output)


class PollinationsGenerator:
    """pollinations.ai: gratis y sin cuenta, pero solo recibe texto (no
    ve tu portada de referencia: la mascota sale de su descripción)."""

    name = "Pollinations"
    uses_images = False

    def __init__(self, model="flux", timeout=180, seed=None):
        self.model = model
        self.timeout = timeout
        self.seed = seed

    def url(self, prompt):
        text = " ".join(prompt.split())[:1800]
        params = urllib.parse.urlencode({
            "width": 1280, "height": 720, "model": self.model,
            "nologo": "true", "enhance": "false",
            "seed": self.seed if self.seed is not None else uuid.uuid4().int % 10**8,
        })
        return POLLINATIONS_URL + urllib.parse.quote(text, safe="") + "?" + params

    def generate(self, images, prompt, output):
        request = urllib.request.Request(
            self.url(prompt), headers={"User-Agent": "JorzonClips/1.0"}
        )
        data, content_type = _http(request, self.timeout, "Pollinations")
        if not content_type.startswith("image/"):
            raise ImageGeneratorError("Pollinations no devolvió una imagen.")
        log.info("Portada con Pollinations (%s): %s", self.model, Path(output).name)
        return _save_image(data, output)


class FallbackGenerator:
    """Probar varios servicios en orden hasta que uno funcione.

    prompt puede ser una función prompt(con_referencia) para dar a cada
    servicio el texto adecuado (con o sin imagen de referencia)."""

    def __init__(self, generators):
        self.generators = list(generators)
        self.used = ""

    def generate(self, images, prompt, output):
        errors = []
        for generator in self.generators:
            uses_images = getattr(generator, "uses_images", True)
            send = list(images) if uses_images else []
            text = prompt(bool(send)) if callable(prompt) else prompt
            try:
                result = generator.generate(send, text, output)
            except ImageGeneratorError as error:
                errors.append(f"{getattr(generator, 'name', '?')}: {error}")
                continue
            self.used = getattr(generator, "name", "")
            return result
        raise ImageGeneratorError(" / ".join(errors) or "No hay ningún servicio de imágenes.")


OpenAIThumbnailGenerator.name = "OpenAI"
OpenAIThumbnailGenerator.uses_images = True

PROVIDERS = ("auto", "openai", "gemini", "pollinations")


def build_image_generator(provider="auto", openai_key="", openai_model="",
                          openai_quality="medium", gemini_key="",
                          gemini_model=""):
    """El generador según Configuración. «auto»: OpenAI si hay clave,
    luego Gemini (con tu clave) y, si fallan, Pollinations (gratis)."""
    chain = []
    if provider in ("auto", "openai") and (openai_key or "").strip():
        chain.append(OpenAIThumbnailGenerator(openai_key, openai_model, openai_quality))
    if provider in ("auto", "gemini") and (gemini_key or "").strip():
        chain.append(GeminiImageGenerator(gemini_key, gemini_model))
    if provider in ("auto", "pollinations"):
        chain.append(PollinationsGenerator())
    if not chain:
        names = {"openai": "OpenAI", "gemini": "Gemini"}
        raise ImageGeneratorError(f"Falta la clave de {names.get(provider, provider)}.")
    return FallbackGenerator(chain)
