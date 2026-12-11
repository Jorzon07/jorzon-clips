"""Clips automáticos: análisis, juez de IA, directo completo, gustos, limpieza y Shorts.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QDialog,
    QMessageBox,
)
from src.domain.services.vod_moments import live_clip_offsets
from src.domain.services.taste import build_context
from src.domain.services.subtitles import phrase_chunks
from src.presentation.dialogs.subtitle_editor import SubtitleEditorDialog
from src.infrastructure.database.vod_repository import (
    VOD_DONE,
    VOD_ERROR,
    VOD_PAUSED,
    VOD_RUNNING,
)
from src.domain.models.auto_clip import (
    AutoClip,
    STATUS_ANALYZING,
    STATUS_DISCARDED,
    STATUS_ERROR,
    STATUS_KEPT,
    STATUS_PENDING,
)
from src.domain.services.vertical_layout import format_rect, parse_rect
from src.infrastructure.app_logging import get_logger
import json
from src.domain.services.publish import music_ideas
from src.presentation.window.youtube import (
    YT_ANSWER_DELETE,
    YT_ANSWER_KEEP,
    YT_ANSWER_YES,
)
from src.presentation.window.constants import (
    PAGE_AUTO,
    PAGE_EDITOR,
    SHORTS_DIR,
    VOD_CLIPS_DIR,
)

log = get_logger("app")


class AutoClipsMixin:

    def update_live_detection(self, status):
        page = self.auto_clips_page

        if not status.get("auto_enabled"):
            page.set_live_status(
                "● Detección automática desactivada", False
            )
            return

        if not status.get("replay_available"):
            page.set_live_status(
                "● Activa el Replay Buffer en OBS (Ajustes > Salida)",
                False
            )
            return

        audio = status.get("audio") or {}
        page.set_audio_levels(audio if status.get("meters_ok") else {})

        replay = (
            "Replay Buffer activo" if status.get("replay_active")
            else "Replay Buffer detenido"
        )
        if not status.get("meters_ok"):
            page.set_live_status(
                "● No llega el audio de OBS. La app se reconecta sola; "
                "si sigue así, reinicia OBS.",
                False,
            )
            return

        page.set_live_status(
            f"● Escuchando tu directo · {replay}",
            bool(status.get("replay_active"))
        )

    def on_highlight_detected(self, info):
        self.show_obs_message(
            f"Momento detectado en {info['input_name']} "
            f"(+{info['peak_excess_db']:.0f} dB). Guardando clip…"
        )

    def on_auto_replay_saved(self, path, info):
        key = self._normalize_path(path)

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        recording = self.import_obs_file(path)

        if recording is None:
            return

        # Situar el momento dentro del archivo: el archivo termina
        # cuando se pidió guardarlo.
        seconds_before_save = info["requested_at"] - info["started_at"]
        trigger_start = max(0.0, recording.duration - seconds_before_save)
        trigger_end = max(
            trigger_start,
            recording.duration - (info["requested_at"] - info["ended_at"])
        )

        clip = self.auto_clip_repository.create(
            AutoClip(
                id=None,
                recording_path=recording.path,
                trigger_start=round(trigger_start, 2),
                trigger_end=round(trigger_end, 2),
                audio_score=round(info["audio_score"], 1),
                input_name=info["input_name"],
                is_mic=bool(info["is_mic"]),
                camera_rect=self.camera_rect_for_new_clip(info),
            )
        )

        self.show_obs_message(
            f"Clip automático guardado: {recording.name}. Analizando…"
        )

        self.refresh_auto_clips()
        self.enqueue_analysis(clip)

    def enqueue_analysis(self, clip, force_export=False, reuse_transcript=False,
                         verdict=None, preset=None, chunks=None):
        recording = next(
            (rec for rec in self.recordings if rec.path == clip.recording_path),
            None
        )

        if recording is None or not Path(clip.recording_path).is_file():
            clip.status = STATUS_ERROR
            clip.error = "No se encontró el archivo del clip."
            self.auto_clip_repository.update(clip)
            self.refresh_auto_clips()
            return

        settings = self.settings
        # Para continuar igual si pausas la cola.
        self._analysis_args[clip.id] = {
            "force_export": force_export, "reuse_transcript": reuse_transcript,
            "verdict": verdict, "preset": preset, "chunks": chunks,
        }

        job = {
            "clip_id": clip.id,
            "path": clip.recording_path,
            "duration": recording.duration,
            "trigger_start": clip.trigger_start,
            "trigger_end": clip.trigger_end,
            "audio_score": clip.audio_score,
            "is_mic": clip.is_mic,
            "seconds_before": settings.auto_clip_seconds_before,
            "seconds_after": settings.auto_clip_seconds_after,
            "keep_score": settings.auto_clip_keep_score,
            "model": settings.whisper_model,
            "language": settings.whisper_language,
            "input_name": clip.input_name,
        }

        if preset is not None:
            job["preset"] = preset
        elif verdict is not None:
            job["verdict"] = verdict
            job["verdict_keep_score"] = settings.ai_keep_score
        elif settings.ai_judge_enabled and settings.gemini_api_key.strip():
            job["judge"] = {
                "api_key": settings.gemini_api_key.strip(),
                "model": settings.gemini_model.strip(),
                "keep_score": settings.ai_keep_score,
                "context": self.ai_context(),
            }

        if reuse_transcript and clip.words_json:
            try:
                job["transcript"] = json.loads(clip.words_json)
            except ValueError:
                pass

        if settings.short_auto_export or force_export:
            camera_rect = parse_rect(clip.camera_rect) or parse_rect(
                settings.camera_rect
            )
            job["export"] = {
                "output": str(
                    SHORTS_DIR / f"{Path(clip.recording_path).stem}_short.mp4"
                ),
                "layout": settings.short_layout,
                "camera_rect": camera_rect,
                "subtitles": settings.short_subtitles,
                "karaoke": settings.short_karaoke,
                "music": (
                    {
                        "path": settings.short_music_path,
                        "volume": settings.music_volume,
                        "duck": settings.music_duck,
                    }
                    if settings.short_music_path.strip() else None
                ),
                "chunks": chunks,
                "use_gpu": True,
                "input_size": (recording.width, recording.height),
                "force": force_export,
                "previous": clip.short_path,
            }

        self.analysis_worker.enqueue(job)

        self.update_analysis_queue_label()

    def on_analysis_started(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        clip.status = STATUS_ANALYZING
        self.auto_clip_repository.update(clip)
        self.clip_queue_eta.start_item()
        self.refresh_auto_clips()

    def on_analysis_finished(self, clip_id, result):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        self.clip_queue_eta.finish_item()
        self._analysis_args.pop(clip_id, None)
        # Si pediste el Short a mano, el clip cuenta como bueno.
        keep = result["keep"] or (result.get("forced") and result.get("short_path"))
        clip.status = STATUS_KEPT if keep else STATUS_DISCARDED
        clip.score = result["score"]
        clip.transcript = result["transcript"]
        clip.reasons = ", ".join(result["reasons"])
        clip.suggested_start = result["suggested_start"]
        clip.suggested_end = result["suggested_end"]
        clip.title = result.get("title") or ""
        clip.description = result.get("description") or ""
        clip.hashtags = " ".join(result.get("hashtags") or [])
        clip.mood = result.get("mood") or ""
        clip.music_json = (
            json.dumps(result["music"], ensure_ascii=False)
            if result.get("music") else ""
        )
        clip.error = ""
        clip.words_json = json.dumps(
            result.get("transcript_data") or {}, ensure_ascii=False
        )

        if result.get("short_path"):
            old_short = clip.short_path
            if old_short and Path(old_short) != Path(result["short_path"]):
                # Al rehacerlo con otro título: no dejar el anterior.
                self._release_player_if_using([old_short])
                self.cleanup_service.delete_short(old_short)
            clip.short_path = result["short_path"]
            try:
                self.clip_library_service.register_clip(
                    path=result["short_path"],
                    source_recording_path=clip.recording_path,
                )
                self.refresh_clips()
            except Exception as error:
                log.warning("No se pudo registrar el Short: %s", error)

        self.auto_clip_repository.update(clip)

        if result.get("export_error"):
            self.show_obs_message(
                f"No se pudo crear el Short: {result['export_error'][:200]}",
                12000
            )

        self.analysis_device = result.get("device") or self.analysis_device

        if not keep and self.settings.delete_discarded:
            self.delete_auto_clip_files(clip)
            self.show_obs_message(
                f"Clip descartado y borrado ({result['score']:.0f}/100): "
                f"{clip.title or Path(clip.recording_path).name}", 8000
            )
            return

        verdict = "bueno" if result["keep"] else "descartado"
        if result.get("judge_error"):
            self.show_obs_message(
                f"Clip analizado sin IA ({result['judge_error'][:120]}): "
                f"{verdict} ({result['score']:.0f}/100)", 10000
            )
        else:
            self.show_obs_message(
                f"Clip analizado: {verdict} ({result['score']:.0f}/100)"
            )

        self.refresh_auto_clips()

    def on_analysis_failed(self, clip_id, error):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        clip.status = STATUS_ERROR
        clip.error = error
        self.auto_clip_repository.update(clip)
        self.clip_queue_eta.finish_item()

        self.show_obs_message(
            f"No se pudo analizar un clip con Whisper: {error}", 10000
        )
        self.refresh_auto_clips()

    def update_analysis_queue_label(self):
        analyzing = sum(
            1 for clip in self.auto_clips
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING)
        )

        if analyzing and self.analysis_worker.is_paused():
            text = f"Cola de clips en pausa: {analyzing} clip(s) esperando."
        elif analyzing:
            text = f"Analizando con Whisper: {analyzing} clip(s) en cola."
        else:
            text = "Todos los clips están analizados."

        if self.analysis_device:
            device = "GPU" if self.analysis_device == "cuda" else "CPU"
            text += f" Whisper usa la {device}."

        self.auto_clips_page.set_queue_status(text)
        self.update_clip_queue_progress()

    def refresh_auto_clips(self):
        self.auto_clips = self.auto_clip_repository.get_all()

        thumbnails = {
            rec.path: rec.thumbnail_path for rec in self.recordings
        }

        self.auto_clips_page.set_clips(self.auto_clips, thumbnails)
        self.update_analysis_queue_label()

        self.update_statistics()

    def open_auto_clip(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)

        recording = next(
            (rec for rec in self.recordings
             if clip and rec.path == clip.recording_path),
            None
        )

        if recording is None or not recording.file_exists:
            QMessageBox.warning(
                self, "Clip no disponible",
                "No se encontró el archivo de este clip."
            )
            return

        self.navigate(PAGE_EDITOR)

        already_loaded = (
            self.current_recording is not None
            and self.current_recording.path == recording.path
            and self.media_player.duration() > 0
        )

        if clip.suggested_start is None:
            if not already_loaded:
                self.load_recording(recording)
            return

        if already_loaded:
            self.trim_end.setValue(clip.suggested_end)
            self.trim_start.setValue(clip.suggested_start)
            self.sync_timeline_from_inputs()
            self.media_player.setPosition(int(clip.suggested_start * 1000))
            return

        self.pending_trim = (clip.suggested_start, clip.suggested_end)
        self.load_recording(recording)

    def set_auto_clip_discarded(self, clip_id, discard):
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        if discard and clip.status == STATUS_KEPT and clip.feedback != "bueno":
            # Era bueno para la IA y tú no lo quieres: aprenderlo. (Si
            # le diste 👍, lo borras porque ya lo usaste.)
            self.taste_repository.add(
                False, clip.title, self._clip_excerpt(clip), clip.score
            )
            self.settings_page.set_taste_counts(*self.taste_repository.counts())

        if discard and self.settings.delete_discarded:
            answer = QMessageBox.question(
                self,
                "Borrar clip",
                "Se borrará el vídeo de este clip, su Short y su miniatura. "
                "No se puede deshacer.\n\n¿Borrarlo?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.delete_auto_clip_files(clip)
            return

        if discard:
            clip.status = STATUS_DISCARDED
        elif clip.score is not None:
            clip.status = STATUS_KEPT
        else:
            # Recuperar un clip con error: volver a analizarlo.
            clip.status = STATUS_PENDING
            clip.error = ""
            self.auto_clip_repository.update(clip)
            self.enqueue_analysis(clip)
            self.refresh_auto_clips()
            return

        self.auto_clip_repository.update(clip)
        self.refresh_auto_clips()

    def ai_context(self):
        """Contexto del canal + ejemplos de tus gustos para Gemini."""
        return build_context(
            self.settings.ai_channel_context, self.taste_repository.recent()
        )

    @staticmethod
    def _clip_excerpt(clip):
        """Lo que se dice dentro del recorte (no todo el replay)."""
        try:
            data = json.loads(clip.words_json or "{}")
        except ValueError:
            data = {}
        start = clip.suggested_start or 0.0
        end = clip.suggested_end if clip.suggested_end is not None else 1e9
        text = " ".join(
            segment["text"] for segment in data.get("segments", [])
            if segment["end"] >= start and segment["start"] <= end
        ).strip()
        return text or clip.transcript

    def like_auto_clip(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)
        if clip is None or clip.feedback == "bueno":
            return
        clip.feedback = "bueno"
        self.auto_clip_repository.update(clip)
        self.taste_repository.add(
            True, clip.title, self._clip_excerpt(clip), clip.score
        )
        self.settings_page.set_taste_counts(*self.taste_repository.counts())
        self.show_obs_message("Anotado: la IA buscará más clips como este.")
        self.refresh_auto_clips()

    def forget_taste(self):
        self.taste_repository.clear()
        self.settings_page.set_taste_counts(0, 0)
        self.settings_page.show_feedback("Gustos olvidados.")

    def start_vod_analysis(self, path, started_at=0.0, quiet=False):
        """Analizar una grabación completa con Whisper + Gemini."""
        settings = self.settings
        recording = self.import_obs_file(path)

        if recording is None or not Path(recording.path).is_file():
            self.vod_repository.set_status(
                self._normalize_path(path), VOD_ERROR,
                error="No se encontró la grabación.",
            )
            return

        if not settings.gemini_api_key.strip():
            self.vod_repository.add(recording.path, started_at)
            self.vod_repository.set_status(
                recording.path, VOD_ERROR, error="Falta la clave de Gemini."
            )
            self.show_obs_message(
                "Para analizar el directo completo hace falta la clave de "
                "Gemini (Configuración).", 10000
            )
            return

        self.vod_repository.add(recording.path, started_at)
        self.vod_repository.set_status(recording.path, VOD_RUNNING)

        durations = {rec.path: rec.duration for rec in self.recordings}
        existing = live_clip_offsets(
            [c for c in self.auto_clips if c.status != STATUS_DISCARDED],
            durations, started_at, recording.duration,
        )

        self.vod_worker.enqueue({
            "path": recording.path,
            "duration": recording.duration,
            "started_at": started_at,
            "existing": existing,
            "model": settings.whisper_model,
            "language": settings.whisper_language,
            "api_key": settings.gemini_api_key.strip(),
            "gemini_model": settings.gemini_model.strip(),
            "context": self.ai_context(),
            "max_moments": settings.vod_max_moments,
            "output_dir": str(VOD_CLIPS_DIR),
            "use_gpu": True,
        })

        text = f"Directo en cola para analizar: {recording.name}"
        if self.vod_worker.is_paused():
            text += " (en pausa: pulsa «Continuar»)"
        elif self.auto_clips_page.vod_progress.state() != "running":
            self.auto_clips_page.vod_progress.start(f"{recording.name}: en cola")
        self.auto_clips_page.set_vod_status(text)
        if not quiet:
            self.show_obs_message(text, 8000)

    def on_vod_progress(self, path, text, fraction=0.0):
        page = self.auto_clips_page
        # El detalle va en la barra de progreso.
        page.set_vod_status("")
        if page.vod_progress.state() == "pausing":
            return
        page.vod_progress.set_progress(fraction, f"{Path(path).name}: {text}")

    def _vod_job_ended(self):
        """Tras terminar (o fallar) un análisis: ocultar la barra o
        mostrar los que quedan en pausa."""
        if self.vod_repository.get_paused():
            self._show_vod_paused()
        else:
            if self.vod_worker.is_paused() and not self.vod_worker.current():
                self.vod_worker.resume()
            self.auto_clips_page.vod_progress.finish()
        self.update_work_eta()

    def on_vod_finished(self, path, result):
        moments = result.get("moments", [])
        created = 0

        for moment in moments:
            recording = self.import_obs_file(moment["file"])
            if recording is None:
                continue

            clip = self.auto_clip_repository.create(
                AutoClip(
                    id=None,
                    recording_path=recording.path,
                    trigger_start=round(moment["clip_start"], 2),
                    trigger_end=round(moment["clip_end"], 2),
                    audio_score=0.0,
                    input_name="Directo completo",
                    is_mic=False,
                    camera_rect=self.settings.camera_rect
                    if self.settings.camera_auto_detect else "",
                )
            )
            clip.title = moment["title"]
            clip.words_json = json.dumps(moment["transcript"], ensure_ascii=False)
            self.auto_clip_repository.update(clip)

            verdict = {
                key: moment.get(key)
                for key in ("score", "keep", "category", "title", "reason",
                            "description", "hashtags", "mood", "music")
            }
            verdict["start"] = moment["clip_start"]
            verdict["end"] = moment["clip_end"]
            self.enqueue_analysis(clip, reuse_transcript=True, verdict=verdict)
            created += 1

        self.vod_repository.set_status(path, VOD_DONE, moments=created)
        self._vod_job_ended()
        log.info("Directo analizado: %s, %d clips", Path(path).name, created)

        complete = created == len(moments)
        key = self._normalize_path(path)
        if key in self.youtube_asking:
            # Aún no has respondido si quieres el vídeo de YouTube: se
            # decide qué hacer con la grabación cuando respondas.
            self.youtube_vod_results[key] = ("finished", created, complete)
            text = (
                f"Directo analizado: {created} momento(s) elegidos por "
                "Gemini. Falta responder si quieres el vídeo de YouTube."
            )
            self.auto_clips_page.set_vod_status(text)
            self.show_obs_message(text, 12000)
            self.refresh_auto_clips()
            return
        self.finish_vod_with_decision(path, created, complete)

    def finish_vod_with_decision(self, path, created, complete):
        """Tras analizar el directo: crear el vídeo de YouTube, borrar o
        guardar la grabación según lo que se respondió."""
        deleted = ""
        delete = self.settings.vod_delete_after and complete
        youtube = ""
        decision = self._youtube_decision(path)
        if decision == YT_ANSWER_YES:
            # El vídeo de YouTube reutiliza la transcripción; la grabación
            # se borra cuando esté hecho.
            if self.start_long_video(path, quiet=True, delete_after=delete):
                youtube = " Creando el vídeo para YouTube…"
            delete = False
        elif self.youtube_in_progress(path):
            if delete:
                self.youtube_repository.set_delete_after(path, True)
            delete = False
        elif decision == YT_ANSWER_DELETE:
            # Se pidió no crear el vídeo y borrar la grabación. Solo si
            # todos los Shorts se han sacado bien.
            delete = complete
            if not complete:
                youtube = (
                    " La grabación no se ha borrado porque algún momento "
                    "no se pudo recortar."
                )
        elif decision == YT_ANSWER_KEEP:
            delete = False

        if delete:
            self._release_player_if_using([path])
            freed = self.cleanup_service.delete_recording(path)
            self.recordings = self.recording_service.get_all_recordings()
            self.refresh_recordings()
            deleted = f" Grabación completa borrada ({freed / 1e9:.1f} GB)."

        text = (
            f"Directo analizado: {created} momento(s) elegidos por Gemini."
            + deleted + youtube
        )
        self.auto_clips_page.set_vod_status(text)
        self.show_obs_message(text, 12000)
        self.refresh_auto_clips()

    def on_vod_failed(self, path, error):
        self.vod_repository.set_status(path, VOD_ERROR, error=error)
        self._vod_job_ended()
        key = self._normalize_path(path)
        if key in self.youtube_asking:
            self.youtube_vod_results[key] = ("failed", 0, False)
        else:
            self.finish_failed_vod_with_decision(path)
        text = (
            f"No se pudo analizar el directo {Path(path).name}: {error[:200]}. "
            "La grabación no se ha borrado; puedes reintentarlo desde "
            "Grabaciones."
        )
        self.auto_clips_page.set_vod_status(text)
        self.show_obs_message(text, 15000)

    def finish_failed_vod_with_decision(self, path):
        # El vídeo de YouTube no depende de los Shorts: intentarlo igual
        # si se pidió. Si se pidió borrar, no se borra: así se puede
        # reintentar el análisis.
        if self._youtube_decision(path) == YT_ANSWER_YES:
            self.start_long_video(path, quiet=True)

    def _youtube_decision(self, path):
        """Qué se respondió al terminar el directo sobre el vídeo de
        YouTube. Si no consta (p. ej. la app se cerró a medias), se
        pregunta ahora. None si no hay nada que decidir."""
        decision = self.youtube_decisions.pop(self._normalize_path(path), None)
        if decision is None and self.settings.youtube_auto \
                and not self.youtube_done(path) \
                and not self.youtube_in_progress(path):
            decision = self.ask_youtube_for_stream(path)
        if decision == YT_ANSWER_YES and (
                self.youtube_done(path) or self.youtube_in_progress(path)):
            return None
        return decision

    def analyze_selected_recording(self):
        item = self.library_list.currentItem()
        if item is None:
            QMessageBox.information(
                self, "Analizar directo",
                "Selecciona la grabación que quieres analizar."
            )
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if self.vod_repository.get_status(path) == VOD_PAUSED:
            QMessageBox.information(
                self, "Analizar directo",
                "El análisis de esta grabación está en pausa: pulsa "
                "«Continuar» en Clips automáticos."
            )
            self.navigate(PAGE_AUTO)
            return
        if self.settings.vod_delete_after:
            answer = QMessageBox.question(
                self, "Analizar directo",
                "Gemini elegirá los mejores momentos y se crearán sus "
                "clips. Después, la grabación completa se borrará "
                "(puedes cambiarlo en Configuración).\n\n¿Continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.start_vod_analysis(path, self.vod_repository.get_started_at(path))
        self.navigate(PAGE_AUTO)

    def _release_player_if_using(self, paths):
        """Windows no deja borrar un vídeo abierto en el reproductor."""
        current = self.media_player.source().toLocalFile()
        if current and any(
            path and Path(current) == Path(path) for path in paths
        ):
            self.media_player.stop()
            self.media_player.setSource(QUrl())
            self.invalidate_timeline_thumbnails()
            self.current_recording = None

    def delete_auto_clip_files(self, clip):
        self._release_player_if_using([clip.recording_path, clip.short_path])
        try:
            self.cleanup_service.delete_auto_clip(clip)
        except Exception as error:
            log.exception("No se pudo borrar el clip %s", clip.id)
            self.show_obs_message(f"No se pudo borrar el clip: {error}", 10000)

        self.recordings = self.recording_service.get_all_recordings()
        self.refresh_recordings()
        self.refresh_clips()
        self.refresh_auto_clips()
        self.update_statistics()

    def purge_discarded_clips(self):
        """Borrar los descartados que quedaron de antes."""
        if not self.settings.delete_discarded:
            return
        for clip in self.auto_clip_repository.get_all():
            if clip.status == STATUS_DISCARDED:
                self.delete_auto_clip_files(clip)

    def clear_cache(self):
        self.invalidate_timeline_thumbnails()
        freed = self.cleanup_service.clear_cache()
        self.settings_page.set_cache_size(self.cleanup_service.cache_size())
        self.settings_page.show_feedback(
            f"Caché vaciada: {freed / 1e6:.1f} MB liberados."
        )

    def camera_rect_for_new_clip(self, info):
        """Posición de la cámara para un clip recién guardado."""
        rect = info.get("camera_rect") if self.settings.camera_auto_detect else None

        if rect:
            text = format_rect(rect)

            # Recordar la última posición detectada.
            if text != self.settings.camera_rect:
                self.update_camera_setting(rect)

            return text

        return self.settings.camera_rect

    def update_camera_setting(self, rect, message=None):
        from dataclasses import replace

        self.settings = replace(self.settings, camera_rect=format_rect(rect))

        try:
            self.settings_store.save(self.settings)
        except OSError as error:
            log.warning("No se pudo guardar la posición de la cámara: %s", error)

        self.settings_page.load(self.settings)
        self.settings_page.set_camera_rect(rect, message)
        self.update_setup_status()

    def on_camera_detected(self, rect, name):
        if rect:
            self.update_camera_setting(
                rect, f"Cámara detectada en OBS: {name}"
            )
            self.update_camera_preview_image()
            self.show_obs_message(f"Cámara detectada: {name}")
        else:
            self.settings_page.camera_status_label.setText(
                "No encontré ninguna cámara en la escena actual de OBS. "
                "Pon activa la escena del directo y vuelve a probar, o "
                "ajusta la posición a mano."
            )

    def update_camera_preview_image(self):
        """Usar la miniatura de la grabación más reciente como ejemplo."""
        for recording in self.recordings:
            if recording.thumbnail_path and Path(recording.thumbnail_path).is_file():
                self.settings_page.set_preview_image(recording.thumbnail_path)
                return

    def reevaluate_auto_clips(self):
        """Volver a juzgar todos los clips automáticos (con IA si hay clave)."""
        count = 0
        for clip in self.auto_clip_repository.get_all():
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING):
                continue
            if not Path(clip.recording_path).is_file():
                continue
            clip.status = STATUS_PENDING
            clip.error = ""
            self.auto_clip_repository.update(clip)
            self.enqueue_analysis(clip, reuse_transcript=bool(clip.words_json))
            count += 1

        self.refresh_auto_clips()

        judge = (
            "con Gemini"
            if self.settings.ai_judge_enabled and self.settings.gemini_api_key
            else "con las reglas (sin clave de Gemini)"
        )
        self.settings_page.show_feedback(
            f"Reevaluando {count} clips {judge}. Mira la página "
            "Clips automáticos."
        )

    def create_short(self, clip_id):
        """Crear (o rehacer) el Short de un clip automático."""
        clip = self.auto_clip_repository.get(clip_id)

        if clip is None:
            return

        if (
            self.settings.short_layout == "camara"
            and not parse_rect(clip.camera_rect)
            and not parse_rect(self.settings.camera_rect)
        ):
            QMessageBox.information(
                self,
                "Falta la cámara",
                "Configura la posición de tu cámara en Configuración > "
                "Formato vertical. Mientras tanto se usará el fondo "
                "desenfocado."
            )

        chunks = None
        if self.settings.short_subtitles:
            chunks = self._review_subtitles(clip)
            if chunks is False:
                return

        preset = None
        if clip.score is not None and clip.suggested_start is not None:
            # Ya juzgado: conservar nota, recorte y textos.
            preset = {
                "score": clip.score,
                "keep": clip.status == STATUS_KEPT,
                "suggested_start": clip.suggested_start,
                "suggested_end": clip.suggested_end,
                "reasons": [clip.reasons] if clip.reasons else [],
                "title": clip.title,
                "description": clip.description,
                "hashtags": clip.hashtags.split(),
                "mood": clip.mood,
                "music": music_ideas(clip),
            }

        clip.status = STATUS_PENDING
        self.auto_clip_repository.update(clip)

        self.enqueue_analysis(
            clip, force_export=True, reuse_transcript=bool(clip.words_json),
            preset=preset, chunks=chunks,
        )
        self.refresh_auto_clips()
        self.show_obs_message("Creando el Short…")

    def _review_subtitles(self, clip):
        """Enseñar los subtítulos para corregirlos antes del Short.

        Devuelve las frases (o None si no hay qué revisar) y False si
        cancelas.
        """
        if not clip.words_json or clip.suggested_start is None:
            return None
        try:
            transcript = json.loads(clip.words_json)
        except ValueError:
            return None

        words = [
            word
            for segment in transcript.get("segments", [])
            for word in segment.get("words", [])
        ]
        start, end = clip.suggested_start, clip.suggested_end
        original = phrase_chunks(words, start, end)

        chunks = original
        if clip.subtitles_json:
            try:
                saved = json.loads(clip.subtitles_json)
            except ValueError:
                saved = []
            if saved:
                # Lo corregido manda; fuera de ese tramo, lo de Whisper.
                first, last = saved[0]["start"], saved[-1]["end"]
                chunks = sorted(
                    saved + [
                        chunk for chunk in original
                        if chunk["end"] <= first or chunk["start"] >= last
                    ],
                    key=lambda chunk: chunk["start"],
                )

        if not chunks:
            return None

        dialog = SubtitleEditorDialog(
            chunks, start, original=original, title=clip.title, parent=self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        edited = dialog.chunks()
        clip.subtitles_json = json.dumps(edited, ensure_ascii=False)
        self.auto_clip_repository.update(clip)
        return edited
