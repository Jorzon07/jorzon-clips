from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.presentation.widgets.job_progress import JobProgress
from src.domain.services.publish import music_ideas, music_text, publish_text
from src.domain.models.auto_clip import (
    STATUS_ANALYZING,
    STATUS_DISCARDED,
    STATUS_ERROR,
    STATUS_KEPT,
    STATUS_PENDING,
)
from src.presentation.pages.clip_info import card_info, clip_title, has_short, needs_review
from src.presentation.widgets.audio_meters import AudioMeters
from src.presentation.widgets.clip_cards import INFO_ROLE, ClipCardDelegate


# (texto de la pestaña, qué clips entran)
FILTERS = [
    ("Por revisar", needs_review),
    ("Buenos", lambda clip: clip.status == STATUS_KEPT),
    ("Con Short", lambda clip: clip.status == STATUS_KEPT and has_short(clip)),
    ("Analizando", lambda clip: clip.status in (STATUS_PENDING, STATUS_ANALYZING)),
    ("Descartados", lambda clip: clip.status in (STATUS_DISCARDED, STATUS_ERROR)),
    ("Todos", lambda clip: True),
]

CARD_SIZE = QSize(196, 330)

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
        self._filter = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 26, 30, 20)
        layout.setSpacing(14)

        # Encabezado: título y estado de la detección.
        header = QHBoxLayout()
        title = QLabel("Clips automáticos")
        title.setObjectName("page_title")
        title.setToolTip(
            "La app escucha tu micro y el audio del juego durante el "
            "directo y guarda los momentos fuertes. Whisper los transcribe "
            "y Gemini decide cuáles valen para redes."
        )
        self.live_label = QLabel("● Sin conexión con OBS")
        self.live_label.setObjectName("pill")
        self.live_label.setMaximumWidth(560)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.live_label)

        # Audio en vivo.
        audio_card = QFrame()
        audio_card.setObjectName("glass")
        audio_layout = QHBoxLayout(audio_card)
        audio_layout.setContentsMargins(18, 12, 18, 12)
        audio_layout.setSpacing(20)
        audio_title = QVBoxLayout()
        audio_title.setSpacing(2)
        audio_heading = QLabel("<b>Audio en vivo</b>")
        self.queue_label = QLabel("")
        self.queue_label.setObjectName("muted")
        self.queue_label.setWordWrap(True)
        self.queue_label.setMaximumWidth(210)
        audio_title.addWidget(audio_heading)
        audio_title.addWidget(self.queue_label)
        self.meters = AudioMeters()
        legend = QLabel("La línea rosa es el\numbral para guardar\nun clip")
        legend.setObjectName("muted")
        audio_layout.addLayout(audio_title)
        audio_layout.addWidget(self.meters, 1)
        audio_layout.addWidget(legend)

        self.vod_label = QLabel("")
        self.vod_label.setObjectName("tip")
        self.vod_label.setWordWrap(True)
        self.vod_label.hide()

        # Barras de progreso con el tiempo que falta y botón de pausa.
        self.vod_progress = JobProgress("Directo completo")
        self.clips_progress = JobProgress("Clips en cola")

        # Pestañas de filtro.
        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self._tab_group = QButtonGroup(self)
        self._tabs = []
        for index, (label, _) in enumerate(FILTERS):
            button = QPushButton(label)
            button.setObjectName("tab")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._tab_group.addButton(button, index)
            self._tabs.append(button)
            tabs.addWidget(button)
        self._tabs[0].setChecked(True)
        self._tab_group.idClicked.connect(self._set_filter)
        tabs.addStretch()

        # Barra del clip seleccionado.
        self.selection_bar = QFrame()
        self.selection_bar.setObjectName("glass")
        bar = QHBoxLayout(self.selection_bar)
        bar.setContentsMargins(14, 8, 10, 8)
        bar.setSpacing(8)
        self.selection_label = QLabel("Elige un clip")
        self.selection_label.setObjectName("muted")
        self.selection_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        self.open_button = QPushButton("✂ Editor")
        self.open_button.setObjectName("primary")
        self.open_button.setToolTip("Abrir en el editor para ajustar el recorte")
        self.open_button.clicked.connect(self._open_selected)

        self.short_button = QPushButton("Crear Short")
        self.short_button.setObjectName("secondary")
        self.short_button.setToolTip(
            "Exportar este clip en vertical 9:16 con subtítulos"
        )
        self.short_button.clicked.connect(self._request_short)

        self.play_short_button = QPushButton("▶ Ver Short")
        self.play_short_button.setObjectName("secondary")
        self.play_short_button.clicked.connect(self._open_short)

        self.like_button = QPushButton("♥ Me gusta")
        self.like_button.setObjectName("secondary")
        self.like_button.setToolTip(
            "Enseña a la IA qué clips te gustan. Si borras uno bueno, "
            "aprende que no te gustó."
        )
        self.like_button.clicked.connect(self._request_like)

        self.copy_button = QPushButton("Copiar")
        self.copy_button.setObjectName("secondary")
        self.copy_button.setToolTip(
            "Copia el título, la descripción y los hashtags para pegarlos "
            "al publicar"
        )
        self.copy_button.clicked.connect(self._copy_text)

        self.discard_button = QPushButton("Descartar")
        self.discard_button.setObjectName("secondary")
        self.discard_button.clicked.connect(self._toggle_discard)

        bar.addWidget(self.selection_label, 1)
        for button in (
            self.discard_button, self.copy_button, self.play_short_button,
            self.short_button, self.like_button, self.open_button,
        ):
            bar.addWidget(button)

        # Cuadrícula de tarjetas verticales.
        self.list = QListWidget()
        self.list.setObjectName("cards")
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(6)
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self._delegate = ClipCardDelegate(CARD_SIZE, self.list)
        self._delegate.action_clicked.connect(self._on_card_action)
        self.list.setItemDelegate(self._delegate)
        self.list.itemDoubleClicked.connect(lambda _: self._open_selected())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())

        self.empty_label = QLabel(
            "Todavía no hay clips aquí. Haz un directo con OBS conectado "
            "y el Replay Buffer activo: los momentos aparecerán solos."
        )
        self.empty_label.setObjectName("muted")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addLayout(header)
        layout.addWidget(audio_card)
        layout.addWidget(self.vod_label)
        layout.addWidget(self.vod_progress)
        layout.addWidget(self.clips_progress)
        layout.addLayout(tabs)
        layout.addWidget(self.selection_bar)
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
        self._render()

    def set_live_status(self, text, active):
        color = "#4BF2A6" if active else "#FFB347"
        self.live_label.setStyleSheet(f"QLabel#pill {{ color: {color}; }}")
        self.live_label.setText(text)

    def set_audio_levels(self, audio):
        self.meters.set_levels(audio)

    def set_vod_status(self, text):
        self.vod_label.setText(f"🎞 {text}" if text else "")
        self.vod_label.setVisible(bool(text))

    def set_queue_status(self, text):
        self.queue_label.setText(text)

    def selected_id(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def select_clip(self, clip_id):
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == clip_id:
                self.list.setCurrentItem(item)
                return True
        return False

    # ------------------------------------------------------------------

    def _set_filter(self, index):
        self._filter = index
        self._render()

    def _render(self):
        selected = self.selected_id()
        accepts = FILTERS[self._filter][1]

        for index, (label, test) in enumerate(FILTERS):
            count = sum(1 for clip in self._clips if test(clip))
            self._tabs[index].setText(f"{label}  {count}" if count else label)

        visible = [clip for clip in self._clips if accepts(clip)]
        if self._filter in (0, 1, 2):
            visible.sort(key=lambda clip: clip.score or 0, reverse=True)

        self.list.clear()
        for clip in visible:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, clip.id)
            item.setData(
                INFO_ROLE,
                card_info(clip, self._thumbnails, self._delete_mode),
            )
            item.setSizeHint(CARD_SIZE)
            item.setToolTip(self._tooltip(clip))
            self.list.addItem(item)
            if clip.id == selected:
                self.list.setCurrentItem(item)

        self.empty_label.setVisible(not visible)
        self.list.setVisible(bool(visible))
        self._update_buttons()

    @staticmethod
    def _tooltip(clip):
        lines = [clip_title(clip)]
        if clip.hashtags:
            lines.append(clip.hashtags)
        if clip.reasons:
            lines.append(clip.reasons[:200])
        music = music_text(music_ideas(clip))
        if music:
            lines.append(music)
        if clip.error:
            lines.append(f"Error: {clip.error[:160]}")
        if clip.transcript:
            text = clip.transcript
            lines.append(f"“{text[:140]}{'…' if len(text) > 140 else ''}”")
        return "\n".join(lines)

    def _on_card_action(self, clip_id, action):
        self.select_clip(clip_id)
        if action == "edit":
            self.open_requested.emit(clip_id)
        elif action == "like":
            self.like_requested.emit(clip_id)
        elif action == "short":
            self._open_short()
        elif action == "discard":
            self.discard_requested.emit(clip_id, True)
        elif action == "restore":
            self.discard_requested.emit(clip_id, False)

    def _selected_clip(self):
        clip_id = self.selected_id()
        return next((clip for clip in self._clips if clip.id == clip_id), None)

    def _update_buttons(self):
        clip = self._selected_clip()
        self.selection_label.setText(
            f"Seleccionado: <b style='color:white'>{clip_title(clip)}</b>"
            if clip else "Elige un clip para ver más opciones"
        )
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
        self.like_button.setText("♥ Te gusta" if liked else "♥ Me gusta")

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
        QTimer.singleShot(1500, lambda: self.copy_button.setText("Copiar"))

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
                music=music_text(music_ideas(clip)),
                parent=self,
            )
            dialog.exec()

    def _toggle_discard(self):
        clip = self._selected_clip()
        if clip is None:
            return
        discard = clip.status not in (STATUS_DISCARDED, STATUS_ERROR)
        self.discard_requested.emit(clip.id, discard)
