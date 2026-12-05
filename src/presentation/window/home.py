"""Inicio: estadísticas, lista «Antes del directo» y consejos.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from pathlib import Path
from PySide6.QtCore import QTimer
from src.domain.models.auto_clip import (
    STATUS_ANALYZING,
    STATUS_KEPT,
    STATUS_PENDING,
)
from src.presentation.pages.home_page import HomePage
from src.domain.services.vertical_layout import parse_rect
from src.infrastructure.app_logging import get_logger
from src.presentation.window.constants import (
    PAGE_AUTO,
    PAGE_SETTINGS,
)

log = get_logger("app")


class HomeMixin:

    def create_dashboard(self):
        self.home_page = HomePage()
        self.home_page.import_requested.connect(self.import_recording)
        self.home_page.clip_open_requested.connect(self.open_auto_clip)
        self.home_page.show_clips_requested.connect(
            lambda: self.navigate(PAGE_AUTO)
        )
        self.home_page.setup_requested.connect(self.open_setup_section)
        self.home_page.discard_requested.connect(
            lambda clip_id, discard: self.set_auto_clip_discarded(
                clip_id, discard
            )
        )
        self.home_page.like_requested.connect(
            lambda clip_id: self.like_auto_clip(clip_id)
        )
        self.home_page.short_preview_requested.connect(
            self.open_short_preview
        )
        return self.home_page

    def open_short_preview(self, clip_id):
        clip = self.auto_clip_repository.get(clip_id)
        if clip is None or not clip.short_path or not Path(clip.short_path).is_file():
            self.open_auto_clip(clip_id)
            return
        from src.domain.services.publish import music_ideas, music_text, publish_text
        from src.presentation.dialogs.short_preview import ShortPreviewDialog

        ShortPreviewDialog(
            clip.short_path,
            title=clip.title,
            text=publish_text(clip.title, clip.description, clip.hashtags),
            music=music_text(music_ideas(clip)),
            parent=self,
        ).exec()

    def update_statistics(self):
        """Actualizar los números y la lista de la página de Inicio."""
        if not hasattr(self, "home_page"):
            return

        clips = getattr(self, "auto_clips", [])
        good = [clip for clip in clips if clip.status == STATUS_KEPT]
        shorts = sum(
            1 for clip in good
            if clip.short_path and Path(clip.short_path).is_file()
        )
        queue = sum(
            1 for clip in clips
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING)
        )
        review = sorted(
            (clip for clip in good if clip.feedback != "bueno"),
            key=lambda clip: clip.score or 0, reverse=True,
        )
        self.home_page.set_stats(len(review), len(good), shorts, queue)

        thumbnails = {rec.path: rec.thumbnail_path for rec in self.recordings}
        self.home_page.set_clips(review, good, thumbnails)
        self.update_review_badge(len(review))

    def update_setup_status(self, status=None):
        """Lista de comprobación de Inicio."""
        if status is not None:
            self.last_obs_status = status
        status = getattr(self, "last_obs_status", {}) or {}
        settings = self.settings
        connected = self.obs_controller.connected

        self.home_page.set_status(
            "obs", connected,
            "" if connected else "Abre OBS y activa el servidor WebSocket.",
        )
        replay = connected and bool(status.get("replay_active"))
        self.home_page.set_status(
            "replay", replay,
            "" if replay else "OBS > Ajustes > Salida > Búfer de repetición.",
        )
        self.home_page.set_status(
            "auto", settings.auto_clip_enabled,
            f"Sensibilidad {settings.auto_clip_sensitivity}"
            if settings.auto_clip_enabled else "Desactivada.",
        )
        audio = connected and bool(status.get("meters_ok"))
        self.home_page.set_status(
            "audio", audio,
            "" if audio else
            "Aún no llegan niveles de audio de OBS; la app reintenta sola.",
        )
        gemini = settings.ai_judge_enabled and bool(settings.gemini_api_key)
        self.home_page.set_status(
            "gemini", gemini,
            f"Nota mínima {settings.ai_keep_score}/100" if gemini
            else "Sin clave: se usan reglas simples.",
        )
        camera = (
            settings.short_layout != "camara"
            or bool(parse_rect(settings.camera_rect))
        )
        self.home_page.set_status(
            "camera", camera,
            "" if camera else "Pulsa \"Detectar en OBS\" en Configuración.",
        )
        self.home_page.set_tips(self._setup_tips())

    def on_obs_audio_setup(self, setup):
        self.obs_audio_setup = setup
        self.update_setup_status()

    def _setup_tips(self):
        """Consejos que mejoran los clips pero no son obligatorios."""
        settings = self.settings
        setup = getattr(self, "obs_audio_setup", None) or {}
        tips = []

        seconds = setup.get("replay_seconds")
        if seconds and seconds < 90:
            tips.append(
                f"Tu Replay Buffer guarda {seconds} s. Súbelo a 90–120 s "
                "(OBS > Ajustes > Salida) para que el clip incluya lo que "
                "pasó antes de la reacción."
            )

        if self.obs_controller.connected and setup.get("discord") == "no":
            tips.append(
                "Si juegas con amigos por Discord, añade en OBS una "
                "fuente «Captura de audio de aplicación» con Discord y "
                "llámala «Discord». Así la app pide más a sus risas que "
                "a las tuyas y salen menos clips donde tú no reaccionas."
            )

        gemini = settings.ai_judge_enabled and bool(settings.gemini_api_key)
        if (
            gemini and settings.auto_clip_enabled
            and settings.auto_clip_sensitivity != "alta"
        ):
            tips.append(
                "Con Gemini activo puedes poner la sensibilidad en Alta: "
                "salen más candidatos y Gemini se queda con los buenos."
            )

        return tips

    def open_setup_section(self, key):
        self.navigate(PAGE_SETTINGS)
        QTimer.singleShot(0, lambda: self.settings_page.scroll_to(key))
