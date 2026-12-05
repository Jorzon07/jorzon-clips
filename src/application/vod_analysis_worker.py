
"""Analiza un directo completo al terminar de grabarlo.

1. Whisper transcribe la grabación por trozos.
2. Gemini lee toda la transcripción y elige los mejores momentos.
3. Cada momento se recorta en un archivo aparte (con su parte de la
   transcripción), listo para crear el Short.

Borrar la grabación completa lo hace la ventana principal cuando ha
registrado todos los clips.

Se puede pausar: la transcripción, la elección de Gemini y los recortes
hechos se guardan, y al continuar se sigue desde ahí.
"""

from pathlib import Path

from src.application.job_worker import PausableJobWorker
from src.domain.services.eta import stage_fraction
from src.domain.services.vod_moments import cut_window, sub_transcript
from src.infrastructure.ai.clip_judge import GeminiClipJudge
from src.infrastructure.ai.transcript_cache import get_or_transcribe
from src.infrastructure.app_logging import get_logger
from src.infrastructure.job_checkpoint import clear_job, load_state, update_state
from src.infrastructure.media.segment_cutter import cut_segment


log = get_logger("vod")

JOB_KIND = "vod"

# Peso aproximado de cada paso en la barra (Whisper es lo que más tarda).
STAGES = [("transcribe", 85), ("gemini", 5), ("cut", 10)]


class VodAnalysisWorker(PausableJobWorker):

    thread_name = "vod-analysis"

    def enqueue(self, job):
        """job: path, duration, started_at, existing, model, language,
        api_key, gemini_model, context, max_moments, output_dir, use_gpu."""
        super().enqueue(job)

    def _log_error(self, path):
        log.exception("Error analizando el directo %s", path)

    def _process(self, job):
        result = self._analyze(job)
        clear_job(JOB_KIND, job["path"])
        return result

    def _analyze(self, job):
        path = job["path"]
        name = Path(path).name
        duration = float(job["duration"])
        state = load_state(JOB_KIND, path)

        self._say(path, "Transcribiendo el directo (0 %)…", 0.0)
        transcriber = self._transcriber_provider(job["model"], job["language"])
        # Se guarda para el vídeo de YouTube (y para reintentar).
        transcript = get_or_transcribe(
            transcriber,
            path,
            duration,
            job["model"],
            job["language"],
            progress=lambda fraction: self._say(
                path, f"Transcribiendo el directo ({fraction * 100:.0f} %)…",
                stage_fraction(STAGES, "transcribe", fraction),
            ),
            should_stop=self.should_stop,
        )
        log.info(
            "Directo transcrito: %s (%d frases)", name,
            len(transcript.get("segments", [])),
        )

        if not job.get("api_key"):
            raise RuntimeError(
                "Falta la clave de Gemini: sin ella no se pueden elegir "
                "los momentos del directo completo."
            )
        if self.should_stop():
            raise InterruptedError("Pausado.")

        moments = state.get("moments")
        if moments is None:
            self._say(path, "Gemini está eligiendo los mejores momentos…",
                      stage_fraction(STAGES, "gemini"))
            judge = GeminiClipJudge(job["api_key"], job.get("gemini_model"), timeout=240)
            moments = judge.pick_moments(
                transcript,
                duration,
                context=job.get("context", ""),
                existing=job.get("existing", ()),
                max_moments=job.get("max_moments", 8),
            )
            log.info(
                "Gemini eligió %d momentos de %s (%s): %s", len(moments), name,
                judge.model,
                "; ".join(f"{m['score']} {m['title']}" for m in moments),
            )
            state = update_state(JOB_KIND, path, moments=moments, cut=[])
        else:
            log.info("Momentos de Gemini reutilizados: %s (%d)", name, len(moments))

        output_dir = Path(job["output_dir"])
        stem = Path(path).stem
        results = []
        cut_done = set(state.get("cut") or [])

        for index, moment in enumerate(moments, start=1):
            if self.should_stop():
                raise InterruptedError("Pausado.")

            cut_start, cut_end = cut_window(moment["start"], moment["end"], duration)
            minutes = int(moment["start"] // 60)
            output = output_dir / f"{stem} - {minutes // 60}h{minutes % 60:02}m.mp4"

            if index in cut_done and output.is_file():
                log.info("Recorte ya hecho: %s", output.name)
            else:
                self._say(
                    path, f"Recortando momento {index} de {len(moments)}…",
                    stage_fraction(STAGES, "cut", (index - 1) / len(moments)),
                )
                cut_segment(path, output, cut_start, cut_end - cut_start,
                            use_gpu=job.get("use_gpu", True))
                cut_done.add(index)
                update_state(JOB_KIND, path, cut=sorted(cut_done))

            results.append({
                **moment,
                "file": str(output),
                "duration": cut_end - cut_start,
                # Tiempos dentro del archivo recortado.
                "clip_start": moment["start"] - cut_start,
                "clip_end": moment["end"] - cut_start,
                "transcript": sub_transcript(transcript, cut_start, cut_end),
            })

        self._say(path, "Terminado.", 1.0)
        return {"moments": results, "segments": len(transcript.get("segments", []))}
