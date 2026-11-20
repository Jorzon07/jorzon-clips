
"""Juez de clips con Gemini (API de Google, capa gratuita).

Lee la transcripción con tiempos de un clip y decide si vale la pena
para TikTok / Shorts / Reels: puntuación, título y dónde cortar.
Usa solo la biblioteca estándar (urllib), sin dependencias nuevas.
"""

import json
import time
import urllib.error
import urllib.request

from src.infrastructure.app_logging import get_logger


log = get_logger("ai_judge")

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-flash-latest"

CATEGORIES = ["humor", "reaccion", "jugada", "fallo", "historia", "ninguno"]

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "score": {"type": "INTEGER"},
        "keep": {"type": "BOOLEAN"},
        "category": {"type": "STRING", "enum": CATEGORIES},
        "title": {"type": "STRING"},
        "start": {"type": "NUMBER"},
        "end": {"type": "NUMBER"},
        "reason": {"type": "STRING"},
    },
    "required": ["score", "keep", "category", "title", "start", "end", "reason"],
}

PROMPT = """Eres editor de clips para TikTok, YouTube Shorts y Reels de un \
streamer hispanohablante pequeño. Te paso la transcripción (con segundos) \
de un fragmento de {duration:.0f} s de su directo. En el segundo \
{trigger_start:.1f}–{trigger_end:.1f} hubo un pico de volumen en \
"{input_name}" ({source}); puede ser un momento fuerte o solo ruido.

Sobre el canal: {context}

Decide si hay un clip que alguien que NO conoce al streamer vería entero \
y compartiría. Sé exigente: la mayoría de fragmentos de un directo NO \
valen. Puntúa alto solo si hay algo concreto:
- humor con remate claro, una reacción exagerada o genuina, una jugada \
o un fallo que se entienda, una historia corta con final;
- se entiende sin contexto previo;
- engancha en los primeros 2-3 segundos.
Puntúa bajo la charla normal, la logística ("¿abrimos la cola?", "voy a \
cenar"), frases cortadas o momentos que solo entiende quien estaba ahí.

Guía de puntuación: 0-30 charla sin interés, 30-60 algo curioso pero \
flojo, 60-80 subible, 80-100 muy bueno.

Si vale, elige start y end (segundos del fragmento, entre 8 y 45 s de \
duración): empieza justo antes del gancho o del contexto mínimo \
necesario y termina tras el remate, sin cortar frases. Si no vale, \
devuelve keep=false y el mejor tramo igualmente.

title: título corto en español para redes (máx. 60 caracteres), \
llamativo pero fiel a lo que pasa, sin hashtags.
reason: una frase en español explicando la nota.

Transcripción:
{lines}
"""


class ClipJudgeError(Exception):
    pass


def format_transcript(transcript, max_chars=12000):
    lines = []
    for segment in transcript.get("segments", []):
        text = (segment.get("text") or "").strip()
        if text:
            lines.append(
                f"[{segment['start']:.1f}-{segment['end']:.1f}] {text}"
            )
    joined = "\n".join(lines)
    return joined[-max_chars:] if len(joined) > max_chars else joined


def build_prompt(transcript, duration, trigger_start, trigger_end,
                 input_name, is_mic, context=""):
    lines = format_transcript(transcript) or "(sin voz: no se dijo nada)"
    return PROMPT.format(
        duration=float(duration),
        trigger_start=float(trigger_start),
        trigger_end=float(trigger_end),
        input_name=input_name or "audio",
        source="micrófono del streamer" if is_mic else
               "audio del escritorio: juego, música o amigos en Discord",
        context=context.strip() or "sin información",
        lines=lines,
    )


def parse_verdict(text):
    """Convertir la respuesta JSON del modelo a un dict validado."""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ClipJudgeError(f"Respuesta de la IA no válida: {text[:200]}") from error

    try:
        verdict = {
            "score": max(0, min(100, int(round(float(data["score"]))))),
            "keep": bool(data["keep"]),
            "category": str(data.get("category") or "ninguno"),
            "title": str(data.get("title") or "").strip()[:80],
            "start": float(data["start"]),
            "end": float(data["end"]),
            "reason": str(data.get("reason") or "").strip(),
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ClipJudgeError(f"Faltan datos en la respuesta de la IA: {text[:200]}") from error

    return verdict


class GeminiClipJudge:

    def __init__(self, api_key, model=DEFAULT_MODEL, timeout=60, retries=3):
        if not api_key:
            raise ClipJudgeError("Falta la clave de Gemini.")
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self.timeout = timeout
        self.retries = retries

    # ------------------------------------------------------------------

    def judge(self, transcript, duration, trigger_start, trigger_end,
              input_name="", is_mic=False, context=""):
        prompt = build_prompt(
            transcript, duration, trigger_start, trigger_end,
            input_name, is_mic, context,
        )
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
                "responseSchema": RESPONSE_SCHEMA,
            },
        }
        response = self._generate(body)
        return parse_verdict(self._response_text(response))

    def test(self):
        """Comprobar la clave con una petición mínima. Devuelve el modelo."""
        body = {
            "contents": [{"role": "user", "parts": [{"text": "Responde: ok"}]}],
            "generationConfig": {"maxOutputTokens": 20},
        }
        self._generate(body)
        return self.model

    # ------------------------------------------------------------------

    def _generate(self, body):
        try:
            return self._request(f"models/{self.model}:generateContent", body)
        except ClipJudgeError as error:
            if getattr(error, "status", None) != 404:
                raise
            # El modelo ya no existe: buscar otro "flash" disponible.
            fallback = self._find_flash_model()
            if not fallback or fallback == self.model:
                raise
            log.warning("Modelo %s no disponible, uso %s", self.model, fallback)
            self.model = fallback
            return self._request(f"models/{self.model}:generateContent", body)

    def _find_flash_model(self):
        try:
            data = self._request("models?pageSize=200", None)
        except ClipJudgeError:
            return None
        names = [
            model["name"].split("/", 1)[-1]
            for model in data.get("models", [])
            if "generateContent" in model.get("supportedGenerationMethods", [])
        ]
        flash = [
            name for name in names
            if "flash" in name and "lite" not in name
            and "image" not in name and "tts" not in name
            and "live" not in name and "audio" not in name
        ]
        stable = [name for name in flash if "preview" not in name and "exp" not in name]
        candidates = stable or flash
        return sorted(candidates)[-1] if candidates else None

    def _request(self, path, body):
        url = f"{API_ROOT}/{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        last_error = None

        for attempt in range(self.retries + 1):
            request = urllib.request.Request(
                url,
                data=data,
                method="POST" if data is not None else "GET",
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self.api_key,
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = _error_message(error)
                last_error = ClipJudgeError(_friendly(error.code, detail))
                last_error.status = error.code
                # Límite de la capa gratuita o servidor ocupado: esperar.
                if error.code in (429, 500, 503) and attempt < self.retries:
                    time.sleep(min(60, 10 * (attempt + 1)))
                    continue
                raise last_error from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = ClipJudgeError(f"Sin conexión con Gemini: {error}")
                if attempt < self.retries:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise last_error from error

        raise last_error or ClipJudgeError("Error desconocido con Gemini.")

    @staticmethod
    def _response_text(response):
        try:
            parts = response["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            reason = (response.get("promptFeedback") or {}).get("blockReason")
            raise ClipJudgeError(
                f"Gemini no devolvió respuesta{f' ({reason})' if reason else ''}."
            )
        return "".join(part.get("text", "") for part in parts if not part.get("thought"))


def _error_message(error):
    try:
        payload = json.loads(error.read().decode("utf-8"))
        return payload.get("error", {}).get("message", "")
    except Exception:
        return ""


def _friendly(code, detail):
    if code in (400, 403) and "API key" in detail:
        return "La clave de Gemini no es válida."
    if code == 429:
        return "Límite gratuito de Gemini alcanzado; se reintentará más tarde."
    if code == 404:
        return f"Modelo de Gemini no encontrado. {detail}".strip()
    return f"Error de Gemini ({code}): {detail[:200]}"
