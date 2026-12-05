"""Crea el vídeo largo para YouTube a partir de un directo completo.

1. Whisper transcribe la grabación (o se reutiliza la transcripción del
   análisis del directo).
2. Gemini elige los tramos en orden, los capítulos, el título, la
   descripción, las etiquetas y el texto de la miniatura.
3. Se quitan los silencios largos de cada tramo.
4. FFmpeg monta el vídeo 1920x1080 con intro, outro, subtítulos y
   música de fondo.
5. La portada: una ilustración con IA (OpenAI) en el estilo de tu
   portada de referencia o, sin clave, tres miniaturas de plantilla
   (carpeta «<título> - miniaturas»).
6. Junto al vídeo se guarda un .txt con el título, la descripción (con
   los capítulos) y las etiquetas, listo para copiar en YouTube.

Se puede pausar: la transcripción, el plan de Gemini, los trozos y las
partes del vídeo ya codificadas se guardan (job_checkpoint), y al
continuar se sigue desde ahí.
"""

import json
from pathlib import Path

from src.application.job_worker import PausableJobWorker
from src.domain.services.eta import stage_fraction
from src.domain.services.long_video import (
    Piece,
    chapters,
    limit_sections,
    plan_pieces,
    remap_words,
    total_duration,
    youtube_description,
)
from src.domain.services.publish import safe_filename
from src.domain.services.vertical_layout import parse_rect
from src.infrastructure.ai.clip_judge import GeminiClipJudge
from src.infrastructure.ai.transcript_cache import get_or_transcribe
from src.infrastructure.app_logging import get_logger
from src.infrastructure.job_checkpoint import (
    clear_job,
    job_dir,
    load_state,
    update_state,
)
from src.infrastructure.media.background_music import MusicOptions, pick_track
from src.infrastructure.media.long_video_renderer import (
    LongVideoRenderer,
    detect_silences,
)
from src.infrastructure.media.media_probe import probe_duration
from src.infrastructure.ai.image_generator import (
    build_illustration_prompt,
    build_image_generator,
)
from src.infrastructure.media.thumbnail_maker import (
    generate_illustration,
    make_thumbnails,
    reference_image,
)


log = get_logger("youtube")

JOB_KIND = "youtube"

# Peso aproximado de cada paso en la barra. Si la transcripción ya estaba
# hecha (por el análisis del directo), ese tramo se salta de golpe.
STAGES = [
    ("transcribe", 40), ("plan", 4), ("silences", 4),
    ("render", 48), ("thumbnails", 4),
]


def publish_file_text(title, description, tags, summary="",
                      thumbnail_prompt=""):
    """Contenido del .txt que acompaña al vídeo."""
    text = (
        f"TÍTULO\n{title}\n\n"
        f"DESCRIPCIÓN\n{description}\n\n"
        f"ETIQUETAS\n{', '.join(tags)}\n"
    )
    if summary:
        text += f"\nRESUMEN DEL DIRECTO (para crear la miniatura)\n{summary}\n"
    if thumbnail_prompt:
        text += f"\nPROMPT PARA LA MINIATURA\n{thumbnail_prompt}\n"
    return text


class LongVideoWorker(PausableJobWorker):

    thread_name = "youtube-video"

    def enqueue(self, job):
        """job: path, duration, model, language, api_key, gemini_model,
        context, target_minutes, output_dir, subtitles, music_path,
        music_volume, music_duck, intro, outro, use_gpu, camera_rect,
        openai_api_key, openai_model, openai_quality, ai_thumbnail,
        image_provider, gemini_image_model, thumbnail_reference, mascot.
        target_minutes es la duración máxima."""
        super().enqueue(job)

    def _log_error(self, path):
        log.exception("Error creando el vídeo de YouTube de %s", path)

    def _process(self, job):
        result = self._create(job)
        clear_job(JOB_KIND, job["path"])
        return result

    def _step(self, path, text, stage, fraction=0.0):
        self._say(path, text, stage_fraction(STAGES, stage, fraction))

    def _create(self, job):
        path = job["path"]
        duration = float(job.get("duration") or 0) or probe_duration(path) or 0.0
        if duration <= 0:
            raise RuntimeError("No se pudo leer la duración de la grabación.")
        if not job.get("api_key"):
            raise RuntimeError(
                "Falta la clave de Gemini: sin ella no se pueden elegir "
                "los tramos del vídeo."
            )

        state = load_state(JOB_KIND, path)
        if state:
            log.info("Continuando el vídeo de YouTube de %s", Path(path).name)

        # 1. Transcripción (se guarda por trozos: al continuar no se repite).
        self._step(path, "Transcribiendo el directo (0 %)…", "transcribe")
        transcriber = self._transcriber_provider(job["model"], job["language"])
        transcript = get_or_transcribe(
            transcriber, path, duration, job["model"], job["language"],
            progress=lambda f: self._step(
                path, f"Transcribiendo el directo ({f * 100:.0f} %)…",
                "transcribe", f,
            ),
            should_stop=self.should_stop,
        )
        if self.should_stop():
            raise InterruptedError("Pausado.")

        # 2. Plan de Gemini.
        plan = state.get("plan")
        if plan is None:
            self._step(path, "Gemini está montando el guion del vídeo…", "plan")
            judge = GeminiClipJudge(job["api_key"], job.get("gemini_model"), timeout=300)
            plan = judge.plan_long_video(
                transcript, duration,
                target_minutes=job.get("target_minutes", 40),
                context=job.get("context", ""),
            )
            log.info(
                "Plan de YouTube (%s): «%s», %d tramos", judge.model,
                plan["title"], len(plan["sections"]),
            )

            # Nunca más largo que la duración máxima.
            max_seconds = job.get("target_minutes", 40) * 60
            sections = limit_sections(plan["sections"], max_seconds)
            if len(sections) < len(plan["sections"]):
                log.info("Quitados %d tramos para no pasar de %d min",
                         len(plan["sections"]) - len(sections), max_seconds // 60)
            plan["sections"] = sections
            state = update_state(JOB_KIND, path, plan=plan)
        if self.should_stop():
            raise InterruptedError("Pausado.")

        # 3. Tiempos muertos.
        if state.get("pieces") is None:
            self._step(path, "Buscando tiempos muertos…", "silences")
            silences = detect_silences(
                path, plan["sections"], should_stop=self.should_stop
            )
            pieces = plan_pieces(plan["sections"], silences, duration)
            if not pieces:
                raise RuntimeError("No quedó ningún tramo después de quitar los silencios.")
            log.info(
                "%d trozos, %.0f s (sin %d silencios)",
                len(pieces), total_duration(pieces), len(silences),
            )
            state = update_state(
                JOB_KIND, path,
                pieces=[[p.start, p.end, p.chapter] for p in pieces],
            )
        else:
            pieces = [Piece(start, end, chapter)
                      for start, end, chapter in state["pieces"]]

        # 4. Montaje.
        music = None
        if "track" in state:
            track = state["track"] or None
        else:
            track = pick_track(job.get("music_path"), mood=plan["mood"])
            state = update_state(JOB_KIND, path, track=track or "")
        if track:
            music = MusicOptions(
                path=track,
                volume=job.get("music_volume", 15) / 100,
                duck=job.get("music_duck", True),
            )

        intro = job.get("intro") or None
        outro = job.get("outro") or None
        renderer = LongVideoRenderer(
            use_gpu=job.get("use_gpu", True),
            progress=lambda f: self._step(
                path, f"Montando el vídeo ({f * 100:.0f} %)…", "render", f,
            ),
            should_stop=self.should_stop,
        )

        if state.get("output"):
            output = Path(state["output"])
        else:
            output_dir = Path(job["output_dir"])
            name = safe_filename(plan["title"]) or Path(path).stem
            output = output_dir / f"{name}.mp4"
            number = 2
            while output.exists():
                output = output_dir / f"{name} ({number}).mp4"
                number += 1
            state = update_state(JOB_KIND, path, output=str(output))

        if state.get("rendered") and output.is_file():
            log.info("Vídeo ya montado: %s", output.name)
        else:
            words = (
                remap_words(transcript, pieces)
                if job.get("subtitles", True) else None
            )
            self._step(path, "Montando el vídeo (0 %)…", "render")
            renderer.render(
                path, pieces, output, words=words,
                subtitles=job.get("subtitles", True), music=music,
                intro=intro, outro=outro,
                # Las partes hechas se guardan para poder continuar.
                work_dir=job_dir(JOB_KIND, path) / "parts",
            )
            state = update_state(JOB_KIND, path, rendered=True)
        if self.should_stop():
            raise InterruptedError("Pausado.")

        # 5. Portada. Con clave de OpenAI: una ilustración nueva con el
        # estilo y la mascota de tu portada de referencia. Sin clave (o si
        # falla): las de plantilla con fotogramas del directo.
        thumbnail_folder = output.with_name(f"{output.stem} - miniaturas")
        ai_thumbnail = ""
        ai_error = ""
        ai_service = ""
        make_thumbnails_too = job.get("make_thumbnails", False)
        if make_thumbnails_too and job.get("ai_thumbnail"):
            self._step(path, "Creando la portada con IA…", "thumbnails")
            reference = reference_image(job.get("thumbnail_reference", ""))
            try:
                generator = build_image_generator(
                    job.get("image_provider", "auto"),
                    job.get("openai_api_key", ""), job.get("openai_model"),
                    job.get("openai_quality", "medium"),
                    job.get("api_key", ""), job.get("gemini_image_model"),
                )
                ai_thumbnail = generate_illustration(
                    thumbnail_folder, generator,
                    lambda with_reference: build_illustration_prompt(
                        plan["game"] or job.get("game", ""),
                        plan["thumbnail_scene"], plan["mood"],
                        job.get("context", ""), job.get("mascot", ""),
                        has_reference=with_reference,
                    ),
                    reference,
                )
                ai_service = getattr(generator, "used", "")
            except Exception as error:
                log.exception("No se pudo crear la portada con IA")
                ai_error = str(error) or type(error).__name__

        thumbnails = []
        if make_thumbnails_too and not ai_thumbnail:
            self._step(path, "Creando las miniaturas…", "thumbnails", 0.5)
            try:
                thumbnails = make_thumbnails(
                    path, plan["sections"], plan["thumbnail_text"],
                    thumbnail_folder,
                    camera_rect=parse_rect(job.get("camera_rect", "")),
                    transcript=transcript,
                    should_stop=self.should_stop,
                )
            except InterruptedError:
                raise
            except Exception:
                log.exception("No se pudieron crear las miniaturas")

        # 6. Textos para publicar.
        intro_length = (probe_duration(intro) or 0.0) if intro else 0.0
        chapter_items = chapters(pieces, intro=intro_length)
        description = youtube_description(
            plan["description"], chapter_items, plan["tags"]
        )
        text_file = output.with_suffix(".txt")
        text_file.write_text(
            publish_file_text(
                plan["title"], description, plan["tags"],
                plan["summary"], plan["thumbnail_prompt"],
            ),
            encoding="utf-8",
        )

        result = {
            "file": str(output),
            "text_file": str(text_file),
            "title": plan["title"],
            "description": description,
            "tags": plan["tags"],
            "thumbnail_text": plan["thumbnail_text"],
            "mood": plan["mood"],
            "chapters": chapter_items,
            "duration": total_duration(pieces) + intro_length
            + ((probe_duration(outro) or 0.0) if outro else 0.0),
            "pieces": [[p.start, p.end, p.chapter] for p in pieces],
            "music": track or "",
            "thumbnails": thumbnails,
            "game": plan["game"],
            "summary": plan["summary"],
            "thumbnail_prompt": plan["thumbnail_prompt"],
            "thumbnail_scene": plan["thumbnail_scene"],
            "ai_thumbnail": ai_thumbnail,
            "ai_thumbnail_error": ai_error,
            "ai_service": ai_service,
            "thumbnail_folder": str(thumbnail_folder),
        }
        output.with_suffix(".json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return result
