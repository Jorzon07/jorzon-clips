import base64
import io
import json
import urllib.error

import pytest
from PIL import Image

from src.infrastructure.ai import image_generator
from src.infrastructure.ai.image_generator import (
    ImageGeneratorError,
    OpenAIThumbnailGenerator,
    build_prompt,
    encode_multipart,
    fit_16_9,
)


def _png(size, colour=(200, 30, 30)):
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, "PNG")
    return buffer.getvalue()


class FakeReply:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_prompt_has_text_title_and_mood():
    prompt = build_prompt("no puede ser", "Se cae en la lava", "gracioso", "Minecraft")
    assert '"NO PUEDE SER"' in prompt
    assert "Se cae en la lava" in prompt and "funny" in prompt and "Minecraft" in prompt
    assert "same real person" in prompt


def test_multipart_has_fields_and_files():
    body, content_type = encode_multipart(
        {"model": "gpt-image-1", "n": 1}, [("image[]", "a.png", b"PNGDATA")]
    )
    boundary = content_type.split("boundary=")[1]
    assert body.count(boundary.encode()) == 4
    assert b'name="model"\r\n\r\ngpt-image-1' in body
    assert b'name="image[]"; filename="a.png"' in body and b"PNGDATA" in body


def test_fit_16_9():
    image = fit_16_9(_png((1536, 1024)))
    assert image.size == (1280, 720)


def test_generate_sends_images_and_saves_jpg(tmp_path, monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=None):
        sent.append(request)
        return FakeReply({"data": [{"b64_json": base64.b64encode(
            _png((1536, 1024))).decode()}], "usage": {"total_tokens": 10}})

    monkeypatch.setattr(image_generator.urllib.request, "urlopen", fake_urlopen)
    generator = OpenAIThumbnailGenerator("sk-test", quality="high")
    output = generator.generate(
        [Image.new("RGB", (1920, 1080)), Image.new("RGB", (600, 400))],
        "prompt", tmp_path / "ia.jpg",
    )
    assert Image.open(output).size == (1280, 720)
    request = sent[0]
    assert request.full_url == image_generator.API_URL
    assert request.get_header("Authorization") == "Bearer sk-test"
    assert request.data.count(b'name="image[]"') == 2
    assert b'name="quality"\r\n\r\nhigh' in request.data
    assert b'name="input_fidelity"' in request.data


def test_generate_retries_without_input_fidelity(tmp_path, monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request.data)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                request.full_url, 400, "bad", {},
                io.BytesIO(json.dumps({"error": {
                    "message": "Unknown parameter: 'input_fidelity'."}}).encode()),
            )
        return FakeReply({"data": [{"b64_json": base64.b64encode(
            _png((1536, 1024))).decode()}]})

    monkeypatch.setattr(image_generator.urllib.request, "urlopen", fake_urlopen)
    OpenAIThumbnailGenerator("sk", model="otro").generate(
        [Image.new("RGB", (100, 100))], "p", tmp_path / "x.jpg"
    )
    assert len(calls) == 2 and b"input_fidelity" not in calls[1]


def test_friendly_errors(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "no", {},
            io.BytesIO(b'{"error": {"message": "Incorrect API key"}}'),
        )

    monkeypatch.setattr(image_generator.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ImageGeneratorError, match="clave de OpenAI no es válida"):
        OpenAIThumbnailGenerator("sk").generate(
            [Image.new("RGB", (10, 10))], "p", "x.jpg"
        )
    with pytest.raises(ImageGeneratorError, match="Falta la clave"):
        OpenAIThumbnailGenerator("  ")


def test_illustration_prompt():
    from src.infrastructure.ai.image_generator import build_illustration_prompt

    prompt = build_illustration_prompt(
        "R.E.P.O.", "A monster chases robots", "tenso", "Canal de terror"
    )
    assert '"R.E.P.O."' in prompt and "A monster chases robots" in prompt
    assert "tense" in prompt and "tabby cat" in prompt
    assert "ART STYLE" in prompt
    plain = build_illustration_prompt("", "", has_reference=False, mascot="a fox")
    assert "a fox" in plain and "the game" in plain and "attached" not in plain


def test_generate_without_images_uses_generations(tmp_path, monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=None):
        sent.append(request)
        return FakeReply({"data": [{"b64_json": base64.b64encode(
            _png((1536, 1024))).decode()}]})

    monkeypatch.setattr(image_generator.urllib.request, "urlopen", fake_urlopen)
    OpenAIThumbnailGenerator("sk").generate([], "dibuja", tmp_path / "a.jpg")
    assert sent[0].full_url == image_generator.GENERATIONS_URL
    body = json.loads(sent[0].data)
    assert body["prompt"] == "dibuja" and "input_fidelity" not in body


def test_generate_illustration_numbers_files(tmp_path):
    from src.infrastructure.media.thumbnail_maker import (
        ai_thumbnails,
        generate_illustration,
        reference_image,
    )

    reference = tmp_path / "ref.png"
    Image.new("RGB", (1672, 941), "purple").save(reference)
    received = []

    class FakeGenerator:
        def generate(self, images, prompt, output):
            received.append([image.size for image in images])
            Image.new("RGB", (1280, 720)).save(output)
            return output

    folder = tmp_path / "miniaturas"
    first = generate_illustration(folder, FakeGenerator(), "p", reference)
    second = generate_illustration(folder, FakeGenerator(), "p", None)
    assert first.endswith("miniatura_ia_1.jpg") and second.endswith("miniatura_ia_2.jpg")
    assert received == [[(1672, 941)], []]
    assert len(ai_thumbnails(folder)) == 2
    assert reference_image(str(reference)) == reference
    assert reference_image(str(tmp_path / "no.png")) is None


def test_gemini_image_generator(tmp_path, monkeypatch):
    from src.infrastructure.ai.image_generator import GeminiImageGenerator

    sent = []

    class Reply(FakeReply):
        headers = {"Content-Type": "application/json"}

    def fake_urlopen(request, timeout=None):
        sent.append(request)
        return Reply({"candidates": [{"content": {"parts": [
            {"text": "aquí va"},
            {"inlineData": {"mimeType": "image/png",
                            "data": base64.b64encode(_png((1344, 768))).decode()}},
        ]}}]})

    monkeypatch.setattr(image_generator.urllib.request, "urlopen", fake_urlopen)
    output = GeminiImageGenerator("clave").generate(
        [Image.new("RGB", (1672, 941))], "dibuja", tmp_path / "g.jpg"
    )
    assert Image.open(output).size == (1280, 720)
    body = json.loads(sent[0].data)
    assert "gemini-2.5-flash-image" in sent[0].full_url
    assert sent[0].get_header("X-goog-api-key") == "clave"
    assert body["generationConfig"]["imageConfig"]["aspectRatio"] == "16:9"
    assert body["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"


def test_pollinations_generator(tmp_path, monkeypatch):
    from src.infrastructure.ai.image_generator import PollinationsGenerator

    class Reply:
        headers = {"Content-Type": "image/jpeg"}

        def read(self):
            return _png((1280, 720))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    urls = []
    monkeypatch.setattr(
        image_generator.urllib.request, "urlopen",
        lambda request, timeout=None: urls.append(request.full_url) or Reply(),
    )
    output = PollinationsGenerator(seed=7).generate([], "un gato   con visor", tmp_path / "p.jpg")
    assert Image.open(output).size == (1280, 720)
    assert urls[0].startswith("https://image.pollinations.ai/prompt/un%20gato%20con%20visor?")
    assert "seed=7" in urls[0] and "width=1280" in urls[0]


def test_fallback_uses_next_service_and_right_prompt(tmp_path):
    from src.infrastructure.ai.image_generator import FallbackGenerator

    calls = []

    class Broken:
        name = "Roto"
        uses_images = True

        def generate(self, images, prompt, output):
            calls.append(("roto", len(images), prompt))
            raise ImageGeneratorError("sin saldo")

    class TextOnly:
        name = "Texto"
        uses_images = False

        def generate(self, images, prompt, output):
            calls.append(("texto", len(images), prompt))
            return output

    generator = FallbackGenerator([Broken(), TextOnly()])
    generator.generate([Image.new("RGB", (10, 10))],
                       lambda ref: "con ref" if ref else "sin ref", tmp_path / "x.jpg")
    assert calls == [("roto", 1, "con ref"), ("texto", 0, "sin ref")]
    assert generator.used == "Texto"

    with pytest.raises(ImageGeneratorError, match="Roto: sin saldo"):
        FallbackGenerator([Broken()]).generate([], "p", tmp_path / "y.jpg")


def test_build_image_generator_chain():
    from src.infrastructure.ai.image_generator import build_image_generator

    chain = build_image_generator("auto", "sk", "", "low", "gkey", "")
    assert [g.name for g in chain.generators] == ["OpenAI", "Gemini", "Pollinations"]
    chain = build_image_generator("auto", "", "", "low", "", "")
    assert [g.name for g in chain.generators] == ["Pollinations"]
    assert [g.name for g in build_image_generator("gemini", "sk", gemini_key="g").generators] == ["Gemini"]
    with pytest.raises(ImageGeneratorError, match="Falta la clave de OpenAI"):
        build_image_generator("openai")
