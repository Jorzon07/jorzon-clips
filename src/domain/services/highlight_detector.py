
"""Detección de momentos destacados a partir del volumen de OBS.

OBS envía varias veces por segundo el nivel de cada fuente de audio.
El detector aprende cuál es el volumen habitual de cada fuente y avisa
cuando alguna sube claramente por encima durante un rato: gritos,
risas, explosiones del juego… No necesita chat ni espectadores.

Este módulo es Python puro (sin Qt ni OBS) para poder probarlo solo.
"""

import logging
import math
import statistics
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Optional


# (dB por encima del volumen habitual, nivel mínimo absoluto en dBFS)
# El nivel mínimo es bajo a propósito: depende de la ganancia de cada
# micro (con un micro bajo, un grito puede quedarse en -25 dBFS). Lo que
# manda es cuánto sube respecto a lo habitual en esa fuente.
SENSITIVITY_PRESETS = {
    "baja": (12.0, -24.0),
    "media": (8.0, -32.0),
    "alta": (6.0, -38.0),
}

SILENCE_DB = -60.0

log = logging.getLogger("jorzon.detector")

# Papel de cada fuente de audio de OBS según su nombre.
ROLE_MIC = "mic"          # tu micrófono
ROLE_FRIEND = "friend"    # voces de amigos (Discord)
ROLE_GAME = "game"        # audio del juego en su propia fuente
ROLE_OTHER = "other"      # audio del escritorio u otras mezclas
ROLE_IGNORED = "ignored"  # chat leído en voz alta, alertas…

# Fuentes que nunca disparan un clip: el chat leído por TTS o las
# alertas suenan fuerte pero no son una reacción.
DEFAULT_IGNORED_WORDS = ("multichat", "alerta", "alert", "tts")
GAME_WORDS = ("juego", "game")
FRIEND_WORDS = ("discord",)


def input_role(name, mic_inputs=()):
    """Papel de una fuente de audio de OBS a partir de su nombre."""
    lowered = (name or "").lower()
    if name in mic_inputs or "mic" in lowered or "micro" in lowered:
        return ROLE_MIC
    if any(word in lowered for word in DEFAULT_IGNORED_WORDS):
        return ROLE_IGNORED
    if any(word in lowered for word in FRIEND_WORDS):
        return ROLE_FRIEND
    # "Captura de juego" también tiene audio propio: cuenta como juego.
    if any(word in lowered for word in GAME_WORDS):
        return ROLE_GAME
    return ROLE_OTHER


def describe_input(name, is_mic=False):
    """Texto corto para Gemini sobre de dónde vino el pico de volumen."""
    role = ROLE_MIC if is_mic else input_role(name)
    return {
        ROLE_MIC: "micrófono del streamer",
        ROLE_FRIEND: "voces de los amigos en Discord",
        ROLE_GAME: "audio del juego (sin voces)",
        ROLE_IGNORED: "chat o alertas del directo",
    }.get(role, "audio del escritorio: juego, música o amigos en Discord")


def multiplier_to_db(value):
    """Convertir un nivel lineal de OBS (0..1) a dBFS."""
    if value is None or value <= 0:
        return SILENCE_DB
    return max(SILENCE_DB, 20.0 * math.log10(value))


@dataclass
class DetectorConfig:
    sensitivity: str = "media"
    # Suavizado del nivel instantáneo.
    window_seconds: float = 0.5
    # Memoria para calcular el volumen habitual.
    baseline_seconds: float = 90.0
    # Tiempo mínimo de historial antes de poder disparar.
    warmup_seconds: float = 10.0
    # El pico debe mantenerse al menos este tiempo.
    min_duration_seconds: float = 0.6
    # Se considera terminado tras este tiempo por debajo del umbral.
    release_seconds: float = 1.5
    # Un momento nunca dura más que esto.
    max_duration_seconds: float = 15.0
    # Tiempo mínimo entre dos momentos.
    cooldown_seconds: float = 25.0
    # Las fuentes que no son micrófono necesitan este extra.
    non_mic_extra_db: float = 3.0
    # Las voces de Discord (tus amigos) necesitan un poco más: si no,
    # cualquier risa de un amigo guardaría un clip en el que tú no
    # sales reaccionando.
    friend_extra_db: float = 3.0
    # Un pico del juego (disparo, explosión) solo cuenta si tu micro
    # también reacciona: subir al menos esto sobre lo habitual…
    game_mic_reaction_db: float = 5.0
    # …entre unos segundos antes del pico y el final del momento.
    game_reaction_lead_seconds: float = 3.0
    # Salvo que el pico del juego sea enorme.
    game_alone_db: float = 20.0
    # Si pasa este tiempo sin ningún momento, el umbral baja poco a
    # poco (Gemini descarta después los flojos)…
    drought_seconds: float = 300.0
    # …1 dB por cada minuto extra, hasta este máximo.
    relax_db_per_minute: float = 1.0
    max_relax_db: float = 4.0
    # Nunca exigir menos que esto por encima de lo habitual.
    min_above_db: float = 3.0

    @property
    def thresholds(self):
        return SENSITIVITY_PRESETS.get(
            self.sensitivity, SENSITIVITY_PRESETS["media"]
        )


@dataclass
class Highlight:
    started_at: float
    ended_at: float
    input_name: str
    # Cuántos dB por encima de lo habitual llegó a estar.
    peak_excess_db: float
    peak_level_db: float
    is_mic: bool
    role: str = ROLE_OTHER

    @property
    def score(self):
        """Puntuación de audio de 0 a 100."""
        return max(0.0, min(100.0, self.peak_excess_db * 5.0))


@dataclass
class _InputState:
    is_mic: bool
    is_friend: bool = False
    role: str = ROLE_OTHER
    samples: deque = field(default_factory=deque)       # (t, dB)
    history: deque = field(default_factory=deque)       # (t, nivel suavizado)
    first_seen: Optional[float] = None
    last_history_at: float = -1e9
    level: float = SILENCE_DB
    baseline: Optional[float] = None


class AudioHighlightDetector:

    def __init__(self, config=None, mic_inputs=(), ignored_inputs=()):
        self.config = config or DetectorConfig()
        self.mic_inputs = set(mic_inputs)
        self.ignored_inputs = {name.lower() for name in ignored_inputs}

        self._inputs: Dict[str, _InputState] = {}
        # Momentos recientes en que el micro subió (para el juego).
        self._mic_reactions = deque()

        self._active = None            # datos del momento en curso
        self._last_emitted_at = None
        self._started_at = None
        self._now = 0.0
        # Estadísticas por fuente para el registro (se vacían al leerlas).
        self._stats = {}

    # ------------------------------------------------------------------

    def is_mic(self, name):
        return input_role(name, self.mic_inputs) == ROLE_MIC

    def role(self, name):
        if name.lower() in self.ignored_inputs:
            return ROLE_IGNORED
        return input_role(name, self.mic_inputs)

    @staticmethod
    def is_friend(name):
        """Fuente con las voces de una llamada (Discord)."""
        return "discord" in name.lower()

    def feed(self, now, levels_db):
        """Añadir una lectura de niveles {fuente: dBFS}.

        Devuelve un Highlight cuando termina un momento destacado.
        """
        best = None   # (exceso sobre el umbral, nombre, estado, exceso)
        self._now = now
        if self._started_at is None:
            self._started_at = now

        for name, level_db in levels_db.items():
            state = self._inputs.get(name)

            if state is None:
                role = self.role(name)
                if role == ROLE_IGNORED:
                    continue
                state = _InputState(
                    is_mic=role == ROLE_MIC,
                    is_friend=role == ROLE_FRIEND,
                    role=role,
                )
                state.first_seen = now
                self._inputs[name] = state

            self._update_input(state, now, level_db)

            if state.is_mic:
                self._note_mic_reaction(state, now)

            stats = self._stats.setdefault(name, {"max": SILENCE_DB, "n": 0})
            stats["max"] = max(stats["max"], state.level)
            stats["n"] += 1

            candidate = self._evaluate(state, now)

            if candidate is not None and (
                best is None or candidate[0] > best[0]
            ):
                best = (candidate[0], name, state, candidate[1])

        return self._update_trigger(now, best)

    def _update_input(self, state, now, level_db):
        config = self.config

        state.samples.append((now, float(level_db)))

        while state.samples and state.samples[0][0] < now - config.window_seconds:
            state.samples.popleft()

        # Nivel suavizado: media en potencia de la ventana corta.
        powers = [10 ** (db / 10) for _, db in state.samples]
        state.level = 10 * math.log10(sum(powers) / len(powers))

        # Guardar el nivel suavizado cada medio segundo como historial.
        if now - state.last_history_at >= 0.5:
            state.history.append((now, state.level))
            state.last_history_at = now

            while state.history and state.history[0][0] < now - config.baseline_seconds:
                state.history.popleft()

            # El volumen habitual se calcula solo con los momentos en
            # que la fuente suena (no con el silencio).
            active = [lvl for _, lvl in state.history if lvl > -50.0]

            if len(active) >= 6:
                state.baseline = statistics.median(active)
            else:
                state.baseline = None

    def _note_mic_reaction(self, state, now):
        baseline = state.baseline if state.baseline is not None else -45.0
        if state.level - baseline >= self.config.game_mic_reaction_db:
            self._mic_reactions.append(now)
        while self._mic_reactions and self._mic_reactions[0] < now - 60.0:
            self._mic_reactions.popleft()

    def _mic_reacted(self, start, end):
        return any(start <= t <= end for t in self._mic_reactions)

    def _evaluate(self, state, now):
        """Devolver (margen, exceso) si la fuente supera los umbrales."""
        config = self.config

        if now - state.first_seen < config.warmup_seconds:
            return None

        above_db, absolute_db = self._thresholds(state, now)

        # Sin volumen habitual (fuente casi siempre en silencio):
        # se usa un valor de referencia prudente.
        baseline = state.baseline if state.baseline is not None else -45.0
        if state.baseline is None:
            # Fuente casi siempre callada: sin referencia fiable, pedir
            # un nivel claramente alto.
            absolute_db = max(absolute_db, -22.0)

        # El nivel suavizado alarga los golpes cortos; exigir también
        # que la lectura actual esté alta evita contar un clic o una tos.
        current = state.samples[-1][1]
        level = min(state.level, current)
        excess = level - baseline

        if excess >= above_db and level >= absolute_db:
            return excess - above_db, excess

        return None

    def relax_db(self, now=None):
        """Cuánto se ha bajado el umbral por llevar rato sin momentos."""
        config = self.config
        now = self._now if now is None else now
        since = self._last_emitted_at if self._last_emitted_at is not None else self._started_at
        if since is None:
            return 0.0
        extra = now - since - config.drought_seconds
        if extra <= 0:
            return 0.0
        return min(config.max_relax_db, config.relax_db_per_minute * extra / 60.0)

    def _thresholds(self, state, now):
        """(dB por encima de lo habitual, nivel mínimo) para una fuente."""
        config = self.config
        above_db, absolute_db = config.thresholds
        if not state.is_mic:
            above_db += config.non_mic_extra_db
        if state.is_friend:
            above_db += config.friend_extra_db
        relax = self.relax_db(now)
        above_db = max(config.min_above_db, above_db - relax)
        return above_db, absolute_db - relax

    def _update_trigger(self, now, best):
        config = self.config
        active = self._active

        if active is None:
            if best is None:
                return None

            if (
                self._last_emitted_at is not None
                and now - self._last_emitted_at < config.cooldown_seconds
            ):
                return None

            _, name, state, excess = best
            self._active = {
                "started_at": now,
                "last_above": now,
                "name": name,
                "is_mic": state.is_mic,
                "role": state.role,
                "peak_excess": excess,
                "peak_level": state.level,
            }
            return None

        if best is not None:
            _, name, state, excess = best
            active["last_above"] = now

            if excess > active["peak_excess"]:
                active["peak_excess"] = excess
                active["peak_level"] = state.level
                active["name"] = name
                active["is_mic"] = state.is_mic
                active["role"] = state.role

        sustained = active["last_above"] - active["started_at"]
        released = now - active["last_above"] >= config.release_seconds
        too_long = now - active["started_at"] >= config.max_duration_seconds

        if not (released or too_long):
            return None

        self._active = None

        if sustained < config.min_duration_seconds:
            # Un golpe corto (un clic, una tos): no cuenta.
            return None

        if (
            active["role"] == ROLE_GAME
            and active["peak_excess"] < config.game_alone_db
            and not self._mic_reacted(
                active["started_at"] - config.game_reaction_lead_seconds, now
            )
        ):
            # Ruido del juego sin reacción tuya: casi nunca es un clip.
            log.info(
                "Pico de %s +%.1f dB descartado: el micro no reaccionó",
                active["name"], active["peak_excess"],
            )
            return None

        self._last_emitted_at = now

        return Highlight(
            started_at=active["started_at"],
            ended_at=active["last_above"],
            input_name=active["name"],
            peak_excess_db=round(active["peak_excess"], 1),
            peak_level_db=round(active["peak_level"], 1),
            is_mic=active["is_mic"],
            role=active["role"],
        )

    # ------------------------------------------------------------------

    def snapshot(self):
        """Estado actual de cada fuente, para mostrarlo en pantalla."""
        result = {}

        for name, state in self._inputs.items():
            above_db, absolute_db = self._thresholds(state, self._now)
            baseline = state.baseline if state.baseline is not None else -45.0
            result[name] = {
                "level": round(state.level, 1),
                "baseline": round(baseline, 1),
                "threshold": round(max(baseline + above_db, absolute_db), 1),
                "is_mic": state.is_mic,
                "role": state.role,
                "active": state.baseline is not None,
            }

        return result

    def pop_stats(self):
        """Resumen desde la última llamada: {fuente: (máximo, habitual,
        umbral, lecturas)}. Sirve para ver en el registro por qué no
        salta nada."""
        snapshot = self.snapshot()
        result = {}
        for name, stats in self._stats.items():
            info = snapshot.get(name, {})
            result[name] = (
                round(stats["max"], 1), info.get("baseline"),
                info.get("threshold"), stats["n"],
            )
        self._stats = {}
        return result

    def reset(self):
        self._inputs.clear()
        self._mic_reactions.clear()
        self._active = None
        self._stats = {}
