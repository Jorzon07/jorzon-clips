
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.domain.services.publish import publish_text
from src.domain.models.auto_clip import (
    STATUS_ANALYZING,
    STATUS_DISCARDED,
    STATUS_ERROR,
    STATUS_KEPT,
    STATUS_PENDING,
)


FILTERS = [
    ("Buenos", {STATUS_KEPT}),
    ("Pendientes de analizar", {STATUS_PENDING, STATUS_ANALYZING}),
    ("Descartados", {STATUS_DISCARDED, STATUS_ERROR}),
    ("Todos", None),
]

STATUS_TEXT = {
    STATUS_PENDING: "En cola",
    STATUS_ANALYZING: "Analizando…",
    STATUS_KEPT: "Bueno",
    STATUS_DISCARDED: "Descartado",
    STATUS_ERROR: "Error",
}


def _format_seconds(value):
    total = int(value or 0)
    minutes, seconds = divmod(total, 60)
    return f"{minutes:02}:{seconds:02}"


class AutoClipsPage(QWidget):
    """Clips que la app guardó sola durante el directo."""

    open_requested = Signal(int)
    discard_requested = Signal(int, bool)   # (id, descartar)
    short_requested = Signal(int)
    like_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._clips = []
        self._thumbnails = {}
        # Con la limpieza activada, "Descartar" borra el clip.
        self._delete_mode = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(12)

        title = QLabel("Clips automáticos")
        title.setObjectName("page_title")

        description = QLabel(
            "La app escucha tu micro y el audio del juego durante el "
            "directo y guarda los momentos fuertes. Whisper los transcribe "
            "y Gemini decide cuáles valen para redes. Abre uno para "
            "ajustar el recorte y exportarlo."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)

        self.live_label = QLabel("● Detección automática: sin conexión con OBS")
        self.live_label.setStyleSheet("color: #E9A34F;")
        self.live_label.setWordWrap(True)

        self.vod_label = QLabel("")
        self.vod_label.setStyleSheet("color: #8AB4F8;")
        self.vod_label.setWordWrap(True)
        self.vod_label.hide()

        self.queue_label = QLabel("")
        self.queue_label.setObjectName("muted")
        self.queue_label.setWordWrap(True)

        actions = QHBoxLayout()

        self.filter_combo = QComboBox()
        for label, _ in FILTERS:
            self.filter_combo.addItem(label)
        self.filter_combo.currentIndexChanged.connect(self._render)

        self.open_button = QPushButton("Abrir en el editor")
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(self._open_selected)

        self.short_button = QPushButton("Crear Short")
        self.short_button.setObjectName("secondary")
        self.short_button.setToolTip(
            "Exportar este clip en vertical 9:16 con subtítulos"
        )
        self.short_button.clicked.connect(self._request_short)

        self.play_short_button = QPushButton("Ver Short")
        self.play_short_button.setObjectName("secondary")
        self.play_short_button.clicked.connect(self._open_short)

        self.like_button = QPushButton("👍 Me gusta")
        self.like_button.setObjectName("secondary")
        self.like_button.setToolTip(
            "Enseña a la IA qué clips te gustan. Si borras uno bueno, "
            "aprende que no te gustó."
        )
        self.like_button.clicked.connect(self._request_like)

        self.copy_button = QPushButton("Copiar texto")
        self.copy_button.setObjectName("secondary")
        self.copy_button.setToolTip(
            "Copia el título, la descripción y los hashtags para pegarlos "
            "al publicar"
        )
        self.copy_button.clicked.connect(self._copy_text)

        self.discard_button = QPushButton("Descartar")
        self.discard_button.setObjectName("secondary")
        self.discard_button.clicked.connect(self._toggle_discard)

        actions.addWidget(QLabel("Mostrar:"))
        actions.addWidget(self.filter_combo)
        actions.addStretch()
        actions.addWidget(self.open_button)
        actions.addWidget(self.short_button)
        actions.addWidget(self.play_short_button)
        actions.addWidget(self.copy_button)
        actions.addWidget(self.like_button)
        actions.addWidget(self.discard_button)

        self.list = QListWidget()
        self.list.setIconSize(QSize(120, 68))
        self.list.setSpacing(5)
        self.list.itemDoubleClicked.connect(lambda _: self._open_selected())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())

        self.empty_label = QLabel(
            "Todavía no hay clips aquí. Haz un directo con OBS conectado "
            "y el Replay Buffer activo: los momentos aparecerán solos."
        )
        self.empty_label.setObjectName("muted")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(self.live_label)
        layout.addWidget(self.vod_label)
        layout.addWidget(self.queue_label)
        layout.addLayout(actions)
        layout.addWidget(self.empty_label, 1)
        layout.addWidget(self.list, 1)

        self._update_buttons()

    # ------------------------------------------------------------------

    def set_clips(self, clips, thumbnails=None):
        self._clips = list(clips)
        self._thumbnails = thumbnails or {}
        self._render()

    def set_delete_mode(self, enabled):
        self._delete_mode = bool(enabled)
        self._update_buttons()

    def set_live_status(self, text, active):
        color = "#7BD88F" if active else "#E9A34F"
        self.live_label.setStyleSheet(f"color: {color};")
        self.live_label.setText(text)

    def set_vod_status(self, text):
        self.vod_label.setText(f"🎞 {text}" if text else "")
        self.vod_label.setVisible(bool(text))

    def set_queue_status(self, text):
        self.queue_label.setText(text)

    def selected_id(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    # ------------------------------------------------------------------

    def _render(self):
        selected = self.selected_id()
        statuses = FILTERS[self.filter_combo.currentIndex()][1]

        self.list.clear()

        visible = [
            clip for clip in self._clips
            if statuses is None or clip.status in statuses
        ]

        if self.filter_combo.currentIndex() == 0:
            visible.sort(key=lambda clip: clip.score or 0, reverse=True)

        for clip in visible:
            name = Path(clip.recording_path).name
            score = f"★ {clip.score:.0f}" if clip.score is not None else "★ –"
            status = STATUS_TEXT.get(clip.status, clip.status)

            short = " · 🎬 Short listo" if clip.short_path and Path(clip.short_path).is_file() else ""
            liked = " · 👍" if clip.feedback == "bueno" else ""
            lines = [f"{score} · {status}{short}{liked} · {name}"]
            if clip.title:
                lines.insert(0, clip.title)
            if clip.hashtags:
                lines.insert(1, clip.hashtags)

            if clip.suggested_start is not None:
                lines.append(
                    f"Recorte propuesto {_format_seconds(clip.suggested_start)}"
                    f" – {_format_seconds(clip.suggested_end)}"
                    + (f" · {clip.reasons[:160]}" if clip.reasons else "")
                )
            elif clip.error:
                lines.append(f"Error: {clip.error[:120]}")

            if clip.transcript:
                text = clip.transcript
                if len(text) > 110:
                    text = text[:107] + "…"
                lines.append(f"“{text}”")

            item = QListWidgetItem("\n".join(lines))
            item.setData(Qt.ItemDataRole.UserRole, clip.id)
            item.setSizeHint(QSize(0, 90 + 18 * bool(clip.title) + 18 * bool(clip.hashtags)))

            thumbnail = self._thumbnails.get(clip.recording_path)
            if thumbnail and Path(thumbnail).is_file():
                item.setIcon(QIcon(thumbnail))

            self.list.addItem(item)

            if clip.id == selected:
                self.list.setCurrentItem(item)

        self.empty_label.setVisible(not visible)
        self.list.setVisible(bool(visible))
        self._update_buttons()

    def _selected_clip(self):
        clip_id = self.selected_id()
        return next((clip for clip in self._clips if clip.id == clip_id), None)

    def _update_buttons(self):
        clip = self._selected_clip()
        self.open_button.setEnabled(clip is not None)
        self.short_button.setEnabled(clip is not None)
        self.play_short_button.setEnabled(
            clip is not None
            and bool(clip.short_path)
            and Path(clip.short_path).is_file()
        )
        if clip is not None and clip.short_path:
            self.short_button.setText("Rehacer Short")
        else:
            self.short_button.setText("Crear Short")
        self.discard_button.setEnabled(clip is not None)
        self.copy_button.setEnabled(clip is not None and bool(clip.title))
        liked = clip is not None and clip.feedback == "bueno"
        self.like_button.setEnabled(
            clip is not None and not liked and clip.status == STATUS_KEPT
        )
        self.like_button.setText("👍 Te gusta" if liked else "👍 Me gusta")

        if clip is not None and clip.status in (STATUS_DISCARDED, STATUS_ERROR):
            self.discard_button.setText("Recuperar")
        elif self._delete_mode:
            self.discard_button.setText("Borrar")
        else:
            self.discard_button.setText("Descartar")

    def _open_selected(self):
        clip_id = self.selected_id()
        if clip_id is not None:
            self.open_requested.emit(clip_id)

    def _request_short(self):
        clip_id = self.selected_id()
        if clip_id is not None:
            self.short_requested.emit(clip_id)

    def _copy_text(self):
        clip = self._selected_clip()
        if clip is None:
            return
        QGuiApplication.clipboard().setText(
            publish_text(clip.title, clip.description, clip.hashtags)
        )
        self.copy_button.setText("¡Copiado!")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, lambda: self.copy_button.setText("Copiar texto"))

    def _request_like(self):
        clip_id = self.selected_id()
        if clip_id is not None:
            self.like_requested.emit(clip_id)

    def _open_short(self):
        clip = self._selected_clip()
        if clip and clip.short_path and Path(clip.short_path).is_file():
            from src.presentation.dialogs.short_preview import ShortPreviewDialog

            dialog = ShortPreviewDialog(
                clip.short_path,
                title=clip.title,
                text=publish_text(clip.title, clip.description, clip.hashtags),
                parent=self,
            )
            dialog.exec()

    def _toggle_discard(self):
        clip = self._selected_clip()
        if clip is None:
            return
        discard = clip.status not in (STATUS_DISCARDED, STATUS_ERROR)
        self.discard_requested.emit(clip.id, discard)
