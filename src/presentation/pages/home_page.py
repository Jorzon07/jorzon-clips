
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class _Stat(QFrame):

    def __init__(self, title, description):
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        title_label = QLabel(title)
        title_label.setObjectName("muted")
        self.value = QLabel("0")
        self.value.setObjectName("card_value")
        description_label = QLabel(description)
        description_label.setObjectName("muted")

        layout.addWidget(title_label)
        layout.addWidget(self.value)
        layout.addWidget(description_label)


class HomePage(QWidget):
    """Inicio: qué tal va la app y qué falta por configurar."""

    # Claves: "obs", "replay", "gemini", "camera", "auto".
    setup_requested = Signal(str)
    clip_open_requested = Signal(int)
    show_clips_requested = Signal()
    import_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(18)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Inicio")
        title.setObjectName("page_title")
        subtitle = QLabel(
            "Haz tu directo con OBS: la app guarda los momentos fuertes, "
            "Gemini elige los buenos y los Shorts salen solos."
        )
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        import_button = QPushButton("+ Importar grabación")
        import_button.setObjectName("secondary")
        import_button.setToolTip("Abrir un vídeo propio en el editor")
        import_button.clicked.connect(self.import_requested)

        header.addLayout(title_box, 1)
        header.addWidget(import_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        stats = QHBoxLayout()
        stats.setSpacing(15)
        self.good_stat = _Stat("CLIPS BUENOS", "Aprobados para redes")
        self.shorts_stat = _Stat("SHORTS LISTOS", "Vídeos 9:16 exportados")
        self.queue_stat = _Stat("EN COLA", "Clips por analizar")
        for stat in (self.good_stat, self.shorts_stat, self.queue_stat):
            stats.addWidget(stat)
        layout.addLayout(stats)

        content = QHBoxLayout()
        content.setSpacing(15)

        # Últimos clips buenos.
        recent_card = QFrame()
        recent_card.setObjectName("card")
        recent_layout = QVBoxLayout(recent_card)

        recent_header = QHBoxLayout()
        recent_title = QLabel("Últimos clips buenos")
        recent_title.setObjectName("section_title")
        see_all = QPushButton("Ver todos")
        see_all.setObjectName("link")
        see_all.clicked.connect(self.show_clips_requested)
        recent_header.addWidget(recent_title)
        recent_header.addStretch()
        recent_header.addWidget(see_all)

        self.recent_list = QListWidget()
        self.recent_list.setIconSize(QSize(120, 68))
        self.recent_list.setSpacing(4)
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
        self.recent_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)

        recent_layout.addLayout(recent_header)
        recent_layout.addWidget(self.recent_empty, 1)
        recent_layout.addWidget(self.recent_list, 1)

        # Lista de comprobación antes del directo.
        status_card = QFrame()
        status_card.setObjectName("card")
        status_card.setFixedWidth(330)
        status_layout = QVBoxLayout(status_card)

        status_title = QLabel("Antes del directo")
        status_title.setObjectName("section_title")
        status_layout.addWidget(status_title)
        status_layout.addSpacing(6)

        self._status_grid = QGridLayout()
        self._status_grid.setVerticalSpacing(10)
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
        status_layout.addSpacing(8)
        status_layout.addWidget(self.tips_label)
        status_layout.addStretch()

        self.ready_label = QLabel("")
        self.ready_label.setWordWrap(True)
        status_layout.addWidget(self.ready_label)

        content.addWidget(recent_card, 1)
        content.addWidget(status_card)
        layout.addLayout(content, 1)

    # ------------------------------------------------------------------

    def set_stats(self, good, shorts, queue):
        self.good_stat.value.setText(str(good))
        self.shorts_stat.value.setText(str(shorts))
        self.queue_stat.value.setText(str(queue))

    def set_status(self, key, ok, detail=""):
        icon, detail_label, button = self._status_rows[key]
        icon.setText("✓" if ok else "○")
        icon.setStyleSheet(
            f"color: {'#7BD88F' if ok else '#E9A34F'}; font-weight: bold;"
        )
        detail_label.setText(detail)
        button.setVisible(not ok)

        missing = [
            k for k, (i, _, _) in self._status_rows.items() if i.text() != "✓"
        ]
        if not missing:
            self.ready_label.setStyleSheet("color: #7BD88F;")
            self.ready_label.setText("● Todo listo: ya puedes empezar el directo.")
        else:
            self.ready_label.setStyleSheet("color: #E9A34F;")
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

    def set_recent_clips(self, clips, thumbnails=None, limit=8):
        thumbnails = thumbnails or {}
        self.recent_list.clear()

        for clip in clips[:limit]:
            title = clip.title or Path(clip.recording_path).stem
            score = f"★ {clip.score:.0f}" if clip.score is not None else "★ –"
            short = (
                " · 🎬 Short listo"
                if clip.short_path and Path(clip.short_path).is_file()
                else ""
            )
            item = QListWidgetItem(f"{title}\n{score}{short}")
            item.setData(Qt.ItemDataRole.UserRole, clip.id)
            item.setSizeHint(QSize(0, 84))
            thumbnail = thumbnails.get(clip.recording_path)
            if thumbnail and Path(thumbnail).is_file():
                item.setIcon(QIcon(thumbnail))
            self.recent_list.addItem(item)

        has_clips = self.recent_list.count() > 0
        self.recent_empty.setVisible(not has_clips)
        self.recent_list.setVisible(has_clips)
