"""Inicio: el mejor clip en vertical para decidir rápido, y lo que falta
por configurar antes del directo."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.presentation.pages.clip_info import card_info, has_short
from src.presentation.widgets.clip_cards import (
    INFO_ROLE,
    ClipCardDelegate,
    HeroCard,
)
from src.presentation.window.style import PALETTE

STRIP_CARD = QSize(140, 248)


class _Stat(QFrame):

    def __init__(self, description):
        super().__init__()
        self.setObjectName("glass")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(0)

        self.value = QLabel("0")
        self.value.setObjectName("card_value")
        description_label = QLabel(description)
        description_label.setObjectName("muted")

        layout.addWidget(self.value)
        layout.addWidget(description_label)


def _caps(text):
    label = QLabel(text.upper())
    label.setObjectName("caps")
    return label


class HomePage(QWidget):
    """Inicio: revisar clips como en el móvil y comprobar la configuración."""

    # Claves: "obs", "replay", "gemini", "camera", "auto".
    setup_requested = Signal(str)
    clip_open_requested = Signal(int)
    show_clips_requested = Signal()
    import_requested = Signal()
    discard_requested = Signal(int, bool)
    like_requested = Signal(int)
    short_preview_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._clips = []
        self._thumbnails = {}
        self._current = None
        self._reviewing = False
        self._delete_mode = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 26, 30, 20)
        layout.setSpacing(18)

        header = QHBoxLayout()
        self.title = QLabel("Revisa tus momentos")
        self.title.setObjectName("page_title")
        self.obs_pill = QLabel("● OBS no conectado")
        self.obs_pill.setObjectName("pill")
        import_button = QPushButton("+ Importar")
        import_button.setObjectName("secondary")
        import_button.setToolTip("Abrir un vídeo propio en el editor")
        import_button.clicked.connect(self.import_requested)
        header.addWidget(self.title)
        header.addStretch()
        header.addWidget(self.obs_pill)
        header.addWidget(import_button)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(28)

        # Tarjeta grande con forma de móvil.
        self.hero = HeroCard()
        self.hero.setMinimumWidth(200)
        self.hero.setMaximumWidth(310)
        self.hero.clicked.connect(self._hero_clicked)
        body.addWidget(self.hero, 2)

        # Columna derecha (con scroll si la ventana es pequeña).
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column_widget = QWidget()
        column_widget.setObjectName("transparent")
        column = QVBoxLayout(column_widget)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(16)
        scroll.setWidget(column_widget)
        body.addWidget(scroll, 5)
        layout.addLayout(body, 1)

        stats = QGridLayout()
        stats.setSpacing(12)
        self.review_stat = _Stat("Por revisar")
        self.good_stat = _Stat("Clips buenos")
        self.shorts_stat = _Stat("Shorts listos")
        self.queue_stat = _Stat("Analizando")
        self._stats = (self.review_stat, self.good_stat,
                       self.shorts_stat, self.queue_stat)
        self._stats_grid = stats
        self._stats_columns = 0
        column.addLayout(stats)
        self._layout_stats(4)

        # Decidir: descartar, ajustar o me gusta.
        self.decision = QWidget()
        self.decision.setObjectName("transparent")
        decision = QHBoxLayout(self.decision)
        decision.setContentsMargins(0, 0, 0, 0)
        decision.setSpacing(12)
        self.discard_button = QPushButton("✕  Descartar")
        self.discard_button.setObjectName("choice")
        self.discard_button.clicked.connect(self._discard_current)
        self.edit_button = QPushButton("✂  Ajustar")
        self.edit_button.setObjectName("choice")
        self.edit_button.setToolTip("Abrir en el editor")
        self.edit_button.clicked.connect(self._edit_current)
        self.like_button = QPushButton("♥  Me gusta")
        self.like_button.setObjectName("big")
        self.like_button.setToolTip(
            "Te lo quedas y la IA aprende qué clips te gustan"
        )
        self.like_button.clicked.connect(self._like_current)
        for button in (self.discard_button, self.edit_button, self.like_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        decision.addWidget(self.discard_button, 1)
        decision.addWidget(self.edit_button, 1)
        decision.addWidget(self.like_button, 2)
        for button in (self.discard_button, self.edit_button, self.like_button):
            button.setMinimumWidth(0)
        column.addWidget(self.decision)

        # Lo que propone la IA.
        self.ai_card = QFrame()
        self.ai_card.setObjectName("glass")
        ai = QVBoxLayout(self.ai_card)
        ai.setContentsMargins(18, 14, 18, 14)
        ai.setSpacing(8)
        ai.addWidget(_caps("Lo que propone la IA"))
        self.ai_text = QLabel("")
        self.ai_text.setWordWrap(True)
        self.ai_text.setStyleSheet("font-size: 14px;")
        ai.addWidget(self.ai_text)
        self.tags_row = QHBoxLayout()
        self.tags_row.setSpacing(6)
        ai.addLayout(self.tags_row)
        column.addWidget(self.ai_card)

        # Siguientes clips.
        strip_header = QHBoxLayout()
        self.strip_title = _caps("Siguientes")
        see_all = QPushButton("Ver todos →")
        see_all.setObjectName("link")
        see_all.clicked.connect(self.show_clips_requested)
        strip_header.addWidget(self.strip_title)
        strip_header.addStretch()
        strip_header.addWidget(see_all)
        column.addLayout(strip_header)

        self.recent_list = QListWidget()
        self.recent_list.setObjectName("strip")
        self.recent_list.setViewMode(QListView.ViewMode.IconMode)
        self.recent_list.setFlow(QListView.Flow.LeftToRight)
        self.recent_list.setWrapping(False)
        self.recent_list.setMovement(QListView.Movement.Static)
        self.recent_list.setUniformItemSizes(True)
        self.recent_list.setHorizontalScrollMode(
            QListView.ScrollMode.ScrollPerPixel
        )
        self.recent_list.setFixedHeight(STRIP_CARD.height() + 16)
        self.recent_list.setItemDelegate(
            ClipCardDelegate(STRIP_CARD, self.recent_list)
        )
        self.recent_list.currentItemChanged.connect(self._strip_selected)
        self.recent_list.itemDoubleClicked.connect(
            lambda item: self.clip_open_requested.emit(
                item.data(Qt.ItemDataRole.UserRole)
            )
        )
        self.recent_empty = QLabel(
            "Aún no hay clips buenos. Aparecerán aquí durante tu próximo "
            "directo."
        )
        self.recent_empty.setObjectName("muted")
        self.recent_empty.setWordWrap(True)
        column.addWidget(self.recent_list)
        column.addWidget(self.recent_empty)

        # Lista de comprobación antes del directo.
        status_card = QFrame()
        status_card.setObjectName("glass")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(18, 14, 18, 14)
        status_layout.addWidget(_caps("Antes del directo"))
        status_layout.addSpacing(4)

        self._status_grid = QGridLayout()
        self._status_grid.setVerticalSpacing(8)
        self._status_grid.setHorizontalSpacing(10)
        self._status_grid.setColumnStretch(1, 1)
        self._status_rows = {}

        for row, (key, label) in enumerate((
            ("obs", "Conexión con OBS"),
            ("replay", "Replay Buffer activo"),
            ("auto", "Detección automática"),
            ("audio", "Audio llegando desde OBS"),
            ("gemini", "Juez de IA (Gemini)"),
            ("camera", "Posición de tu cámara"),
        )):
            icon = QLabel("○")
            icon.setFixedWidth(20)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = QLabel(label)
            text.setWordWrap(True)
            detail = QLabel("")
            detail.setObjectName("muted")
            detail.setWordWrap(True)
            button = QPushButton("Configurar")
            button.setObjectName("link")
            button.clicked.connect(
                lambda checked=False, k=key: self.setup_requested.emit(k)
            )

            box = QVBoxLayout()
            box.setSpacing(0)
            box.addWidget(text)
            box.addWidget(detail)

            self._status_grid.addWidget(icon, row, 0, Qt.AlignmentFlag.AlignTop)
            self._status_grid.addLayout(box, row, 1)
            self._status_grid.addWidget(button, row, 2, Qt.AlignmentFlag.AlignTop)
            self._status_rows[key] = (icon, detail, button)

        status_layout.addLayout(self._status_grid)

        # Consejos para sacar mejores clips (no cuentan como pasos
        # pendientes: la app funciona igual sin ellos).
        self.tips_label = QLabel("")
        self.tips_label.setObjectName("tip")
        self.tips_label.setWordWrap(True)
        self.tips_label.setTextFormat(Qt.TextFormat.RichText)
        self.tips_label.setVisible(False)
        status_layout.addSpacing(6)
        status_layout.addWidget(self.tips_label)

        self.ready_label = QLabel("")
        self.ready_label.setWordWrap(True)
        status_layout.addWidget(self.ready_label)
        column.addWidget(status_card)
        column.addStretch()

        self._show_current()

    # ------------------------------------------------------------------

    def _layout_stats(self, columns):
        if columns == self._stats_columns:
            return
        self._stats_columns = columns
        for index, stat in enumerate(self._stats):
            self._stats_grid.removeWidget(stat)
            self._stats_grid.addWidget(stat, index // columns, index % columns)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Con la ventana estrecha, los números van en 2 filas.
        self._layout_stats(4 if self.width() >= 1100 else 2)

    def set_stats(self, review, good, shorts, queue):
        self.review_stat.value.setText(str(review))
        self.review_stat.value.setStyleSheet(
            f"color: {PALETTE['pink']};" if review else ""
        )
        self.good_stat.value.setText(str(good))
        self.shorts_stat.value.setText(str(shorts))
        self.queue_stat.value.setText(str(queue))

    def set_obs_status(self, text, ok):
        color = PALETTE["green"] if ok else "#FFB347"
        self.obs_pill.setText(text)
        self.obs_pill.setStyleSheet(f"QLabel#pill {{ color: {color}; }}")

    def set_delete_mode(self, enabled):
        self._delete_mode = bool(enabled)
        self.discard_button.setText("🗑  Borrar" if enabled else "✕  Descartar")

    def set_status(self, key, ok, detail=""):
        icon, detail_label, button = self._status_rows[key]
        icon.setText("✓" if ok else "○")
        icon.setStyleSheet(
            f"color: {PALETTE['green'] if ok else '#FFB347'}; font-weight: bold;"
        )
        detail_label.setText(detail)
        button.setVisible(not ok)

        missing = [
            k for k, (i, _, _) in self._status_rows.items() if i.text() != "✓"
        ]
        if not missing:
            self.ready_label.setStyleSheet(f"color: {PALETTE['green']};")
            self.ready_label.setText("● Todo listo: ya puedes empezar el directo.")
        else:
            self.ready_label.setStyleSheet("color: #FFB347;")
            self.ready_label.setText(
                f"● Falta {len(missing)} "
                f"{'paso' if len(missing) == 1 else 'pasos'} por revisar."
            )

    def set_tips(self, tips):
        """Consejos opcionales para mejores clips."""
        if not tips:
            self.tips_label.setVisible(False)
            return
        items = "".join(f"<li style='margin-bottom:4px'>{tip}</li>" for tip in tips)
        self.tips_label.setText(
            "<b>💡 Para mejores clips</b>"
            f"<ul style='margin-left:-20px'>{items}</ul>"
        )
        self.tips_label.setVisible(True)

    def set_clips(self, review, good, thumbnails=None, limit=12):
        """review: clips por revisar (mejor nota primero).
        good: clips buenos, para cuando ya no queda nada por revisar."""
        self._thumbnails = thumbnails or {}
        self._reviewing = bool(review)
        self._clips = list(review if review else good)[:limit]
        self.strip_title.setText(
            "SIGUIENTES" if self._reviewing else "ÚLTIMOS CLIPS BUENOS"
        )

        keep = self._current.id if self._current else None
        self.recent_list.blockSignals(True)
        self.recent_list.clear()
        current_row = 0
        for row, clip in enumerate(self._clips):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, clip.id)
            item.setData(
                INFO_ROLE,
                card_info(clip, self._thumbnails, with_actions=False),
            )
            item.setSizeHint(STRIP_CARD)
            self.recent_list.addItem(item)
            if clip.id == keep:
                current_row = row
        if self._clips:
            self.recent_list.setCurrentRow(current_row)
        self.recent_list.blockSignals(False)

        has_clips = bool(self._clips)
        self.recent_list.setVisible(has_clips)
        self.recent_empty.setVisible(not has_clips)
        self._current = self._clips[current_row] if has_clips else None
        self._show_current()

    # Compatibilidad con el nombre anterior.
    def set_recent_clips(self, clips, thumbnails=None, limit=12):
        self.set_clips([], clips, thumbnails, limit)

    # ------------------------------------------------------------------

    def _strip_selected(self, item, _previous=None):
        if item is None:
            return
        clip_id = item.data(Qt.ItemDataRole.UserRole)
        self._current = next(
            (clip for clip in self._clips if clip.id == clip_id), None
        )
        self._show_current()

    def _show_current(self):
        clip = self._current
        reviewing = clip is not None and self._reviewing

        if clip is None:
            self.hero.set_info(None)
            self.decision.setVisible(False)
            self.ai_card.setVisible(False)
            return

        info = card_info(clip, self._thumbnails, with_actions=False)
        if has_short(clip):
            info["subtitle"] = "Pulsa para ver el Short · " + info["subtitle"]
        self.hero.set_info(info)

        self.decision.setVisible(True)
        self.like_button.setVisible(reviewing)
        self.discard_button.setVisible(True)

        text = clip.reasons or clip.description
        if not text and clip.transcript:
            text = f"“{clip.transcript[:220]}”"
        self.ai_text.setText(text or "Sin comentarios de la IA para este clip.")

        while self.tags_row.count():
            widget = self.tags_row.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        for tag in (clip.hashtags or "").split()[:6]:
            label = QLabel(tag)
            label.setObjectName("tag")
            self.tags_row.addWidget(label)
        self.tags_row.addStretch()
        self.ai_card.setVisible(True)

    def _hero_clicked(self):
        clip = self._current
        if clip is None:
            return
        if has_short(clip):
            self.short_preview_requested.emit(clip.id)
        else:
            self.clip_open_requested.emit(clip.id)

    def _discard_current(self):
        if self._current is not None:
            self.discard_requested.emit(self._current.id, True)

    def _edit_current(self):
        if self._current is not None:
            self.clip_open_requested.emit(self._current.id)

    def _like_current(self):
        if self._current is not None:
            self.like_requested.emit(self._current.id)
