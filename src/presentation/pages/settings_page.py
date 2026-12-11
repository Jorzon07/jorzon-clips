
import threading
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.domain.services.vertical_layout import format_rect, parse_rect
from src.infrastructure.media.background_music import (
    AUDIO_FILE_FILTER,
    pick_track,
)
from src.presentation.hotkeys.global_hotkeys import parse_hotkey
from src.presentation.widgets.camera_preview import CameraPreview


class SettingsPage(QWidget):
    """Página de Configuración: conexión con OBS, clips y atajos."""

    # Se emite con los ajustes nuevos al pulsar Guardar.
    saved = Signal(object)
    connect_requested = Signal(object)
    disconnect_requested = Signal()
    detect_camera_requested = Signal()
    reevaluate_requested = Signal()
    clear_cache_requested = Signal()
    forget_taste_requested = Signal()
    # Resultado de "Probar clave" (desde un hilo): (correcto, mensaje).
    _ai_test_done = Signal(bool, str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)

        self._settings = settings

        # La página es larga: todo va dentro de un área con scroll.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        self._scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("settings_content")
        content.setStyleSheet(
            "QWidget#settings_content { background: transparent; }"
        )
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.setWidget(content)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        title = QLabel("Configuración")
        title.setObjectName("page_title")

        description = QLabel(
            "Conecta Jorzon Clips con OBS para guardar clips y "
            "marcadores mientras haces directo."
        )
        description.setObjectName("muted")

        layout.addWidget(title)
        layout.addWidget(description)

        # --- Conexión con OBS -------------------------------------------
        obs_card, obs_form = self._card(
            "Conexión con OBS",
            "En OBS: Herramientas > Ajustes del servidor WebSocket. "
            "Activa el servidor y copia aquí el puerto y la contraseña."
        )

        self.host_input = QLineEdit()
        self.port_input = QSpinBox()
        self.port_input.setRange(1, 65535)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.auto_connect_check = QCheckBox(
            "Conectar automáticamente al abrir la app"
        )

        obs_form.addRow("Servidor", self.host_input)
        obs_form.addRow("Puerto", self.port_input)
        obs_form.addRow("Contraseña", self.password_input)
        obs_form.addRow("", self.auto_connect_check)

        buttons = QHBoxLayout()

        self.connect_button = QPushButton("Conectar")
        self.connect_button.setObjectName("primary")
        self.connect_button.clicked.connect(self._on_connect_clicked)

        self.disconnect_button = QPushButton("Desconectar")
        self.disconnect_button.setObjectName("secondary")
        self.disconnect_button.clicked.connect(self.disconnect_requested)

        self.connection_label = QLabel("● Sin conectar")
        self.connection_label.setObjectName("muted")
        self.connection_label.setWordWrap(True)

        buttons.addWidget(self.connect_button)
        buttons.addWidget(self.disconnect_button)
        buttons.addWidget(self.connection_label, 1)

        obs_form.addRow(buttons)

        # --- Clips y marcadores -----------------------------------------
        clips_card, clips_form = self._card(
            "Clips y marcadores",
            "\"Clip ahora\" guarda el Replay Buffer de OBS (actívalo en "
            "Ajustes > Salida > Búfer de repetición). Los marcadores "
            "señalan momentos de la grabación en curso."
        )

        self.auto_import_replays_check = QCheckBox(
            "Importar automáticamente cada clip del Replay Buffer"
        )
        self.auto_open_replays_check = QCheckBox(
            "Abrir el clip en el editor al guardarlo"
        )
        self.auto_import_recordings_check = QCheckBox(
            "Importar automáticamente la grabación al terminar de grabar"
        )

        self.marker_before_input = QSpinBox()
        self.marker_before_input.setRange(0, 600)
        self.marker_before_input.setSuffix(" s antes")

        self.marker_after_input = QSpinBox()
        self.marker_after_input.setRange(0, 600)
        self.marker_after_input.setSuffix(" s después")

        clips_form.addRow("", self.auto_import_replays_check)
        clips_form.addRow("", self.auto_open_replays_check)
        clips_form.addRow("", self.auto_import_recordings_check)
        clips_form.addRow(
            "Fragmento alrededor del marcador", self.marker_before_input
        )
        clips_form.addRow("", self.marker_after_input)

        # --- Clips automáticos ------------------------------------------
        auto_card, auto_form = self._card(
            "Clips automáticos",
            "La app escucha el volumen de tus fuentes de audio en OBS y "
            "guarda el Replay Buffer cuando hay un momento fuerte. Luego "
            "Whisper lo transcribe y Gemini (o reglas simples) elige. La primera vez "
            "se descarga el modelo de Whisper (small ≈ 460 MB). Pon el "
            "Replay Buffer de OBS en 60 segundos o más."
        )

        self.auto_clip_check = QCheckBox(
            "Detectar momentos y guardar clips automáticamente"
        )

        self.sensitivity_combo = QComboBox()
        for label, value in (
            ("Baja: solo gritos muy claros", "baja"),
            ("Media (recomendada sin Gemini)", "media"),
            ("Alta: más candidatos (recomendada con Gemini)", "alta"),
        ):
            self.sensitivity_combo.addItem(label, value)

        self.cooldown_input = QSpinBox()
        self.cooldown_input.setRange(5, 600)
        self.cooldown_input.setSuffix(" s entre clips")

        self.auto_before_input = QSpinBox()
        self.auto_before_input.setRange(3, 120)
        self.auto_before_input.setSuffix(" s antes del momento")

        self.auto_after_input = QSpinBox()
        self.auto_after_input.setRange(0, 60)
        self.auto_after_input.setSuffix(" s después")

        self.keep_score_input = QSpinBox()
        self.keep_score_input.setRange(0, 100)
        self.keep_score_input.setSuffix(" / 100")

        self.whisper_model_combo = QComboBox()
        for label, value in (
            ("tiny: muy rápido, menos preciso", "tiny"),
            ("base: rápido", "base"),
            ("small: equilibrado (recomendado)", "small"),
            ("medium: preciso, necesita GPU", "medium"),
        ):
            self.whisper_model_combo.addItem(label, value)

        self.ignored_inputs_input = QLineEdit()
        self.ignored_inputs_input.setPlaceholderText(
            "Ej.: Música de fondo (Multichat y Alertas ya se ignoran solas)"
        )

        auto_form.addRow("", self.auto_clip_check)
        auto_form.addRow("Sensibilidad", self.sensitivity_combo)
        auto_form.addRow("Pausa mínima", self.cooldown_input)
        auto_form.addRow("Recorte", self.auto_before_input)
        auto_form.addRow("", self.auto_after_input)
        auto_form.addRow("Nota mínima (sin IA)", self.keep_score_input)
        auto_form.addRow("Modelo de Whisper", self.whisper_model_combo)
        auto_form.addRow("Fuentes de audio a ignorar", self.ignored_inputs_input)

        # --- Juez de IA (Gemini) --------------------------------------
        ai_card, ai_form = self._card(
            "Juez de IA (Gemini)",
            "Gemini lee lo que se dijo en cada clip y decide si vale para "
            "redes: si tiene gracia o gancho y se entiende sin contexto. "
            "También propone un título y dónde cortar. Crea una clave "
            "gratis en aistudio.google.com/apikey. Se envía a Google solo "
            "el texto transcrito, no el vídeo. Sin clave se usan reglas "
            "simples."
        )

        self.ai_enabled_check = QCheckBox("Usar Gemini para elegir los clips")

        self.gemini_key_input = QLineEdit()
        self.gemini_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_input.setPlaceholderText("Pega aquí tu clave de Gemini")

        self.gemini_model_input = QLineEdit()
        self.gemini_model_input.setPlaceholderText("gemini-flash-latest")

        self.ai_keep_score_input = QSpinBox()
        self.ai_keep_score_input.setRange(0, 100)
        self.ai_keep_score_input.setSuffix(" / 100")
        self.ai_keep_score_input.setToolTip(
            "60: más clips, algunos flojos. 70: equilibrado. "
            "80: solo los muy buenos."
        )

        self.ai_context_input = QLineEdit()
        self.ai_context_input.setPlaceholderText(
            "Ej.: Juego Minecraft con amigos en Discord, humor y caos"
        )

        self.ai_test_button = QPushButton("Probar clave")
        self.ai_test_button.setObjectName("secondary")
        self.ai_test_button.clicked.connect(self._test_ai_key)

        self.ai_reevaluate_button = QPushButton("Reevaluar los clips guardados")
        self.ai_reevaluate_button.setObjectName("secondary")
        self.ai_reevaluate_button.setToolTip(
            "Guarda los ajustes y vuelve a juzgar todos los clips "
            "automáticos con la transcripción que ya tienen."
        )
        self.ai_reevaluate_button.clicked.connect(self._on_reevaluate_clicked)

        self.ai_status_label = QLabel("")
        self.ai_status_label.setObjectName("muted")
        self.ai_status_label.setWordWrap(True)
        self._ai_test_done.connect(self._on_ai_test_done)

        self.taste_label = QLabel("")
        self.taste_label.setObjectName("muted")
        self.taste_label.setWordWrap(True)
        self.forget_taste_button = QPushButton("Olvidar mis gustos")
        self.forget_taste_button.setObjectName("secondary")
        self.forget_taste_button.clicked.connect(self.forget_taste_requested)
        taste_row = QHBoxLayout()
        taste_row.addWidget(self.taste_label, 1)
        taste_row.addWidget(self.forget_taste_button)

        ai_buttons = QHBoxLayout()
        ai_buttons.addWidget(self.ai_test_button)
        ai_buttons.addWidget(self.ai_reevaluate_button)
        ai_buttons.addStretch()

        ai_form.addRow("", self.ai_enabled_check)
        ai_form.addRow("Clave de API", self.gemini_key_input)
        ai_form.addRow("Modelo", self.gemini_model_input)
        ai_form.addRow("Nota mínima de la IA", self.ai_keep_score_input)
        ai_form.addRow("Sobre tu canal", self.ai_context_input)
        ai_form.addRow("", ai_buttons)
        ai_form.addRow("Tus gustos", taste_row)
        ai_form.addRow("", self.ai_status_label)

        # --- Directo completo ------------------------------------------
        vod_card, vod_form = self._card(
            "Directo completo",
            "Al parar la grabación en OBS, Whisper transcribe el directo "
            "entero y Gemini elige los mejores momentos con todo el "
            "contexto: encuentra lo que no subió el volumen. Hay que "
            "grabar en OBS (además del Replay Buffer). Con 3 horas tarda "
            "un rato; puedes seguir usando el PC."
        )

        self.vod_enabled_check = QCheckBox(
            "Analizar el directo completo al terminar de grabar"
        )
        self.vod_delete_check = QCheckBox(
            "Borrar la grabación completa cuando sus clips estén creados"
        )
        self.vod_max_input = QSpinBox()
        self.vod_max_input.setRange(1, 20)
        self.vod_max_input.setSuffix(" momentos como máximo")

        vod_form.addRow("", self.vod_enabled_check)
        vod_form.addRow("", self.vod_delete_check)
        vod_form.addRow("Por directo", self.vod_max_input)

        # --- Vídeo para YouTube ----------------------------------------
        youtube_card, youtube_form = self._card(
            "Vídeo para YouTube",
            "Con la transcripción del directo, Gemini elige los mejores "
            "tramos en orden y la app monta un vídeo horizontal (1920x1080) "
            "sin tiempos muertos, con capítulos, título, descripción y "
            "etiquetas listos para copiar, y un resumen del directo con un "
            "prompt para hacer la miniatura con otra IA. También puedes crearlo a mano "
            "desde Grabaciones. La grabación no se borra hasta que el "
            "vídeo esté hecho."
        )

        self.youtube_auto_check = QCheckBox(
            "Al terminar el directo, preguntar si crear el vídeo para "
            "YouTube (si dices que no, la grabación se borra)"
        )
        self.youtube_minutes_input = QSpinBox()
        self.youtube_minutes_input.setRange(3, 60)
        self.youtube_minutes_input.setSuffix(" minutos como máximo")
        self.youtube_subtitles_check = QCheckBox("Subtítulos")
        self.youtube_music_check = QCheckBox(
            "Música de fondo (la misma canción o carpeta que los Shorts)"
        )
        self.youtube_intro_input = QLineEdit()
        self.youtube_intro_input.setPlaceholderText("Sin intro")
        self.youtube_intro_input.setClearButtonEnabled(True)
        self.youtube_outro_input = QLineEdit()
        self.youtube_outro_input.setPlaceholderText("Sin outro")
        self.youtube_outro_input.setClearButtonEnabled(True)

        def video_row(line_edit, title):
            button = QPushButton("Elegir…")
            button.setObjectName("secondary")
            button.clicked.connect(
                lambda: self._choose_video_file(line_edit, title)
            )
            row = QHBoxLayout()
            row.addWidget(line_edit, 1)
            row.addWidget(button)
            return row

        youtube_form.addRow("", self.youtube_auto_check)
        youtube_form.addRow("Duración máxima", self.youtube_minutes_input)
        youtube_form.addRow("", self.youtube_subtitles_check)
        youtube_form.addRow("", self.youtube_music_check)
        youtube_form.addRow(
            "Intro", video_row(self.youtube_intro_input, "Vídeo de intro")
        )
        youtube_form.addRow(
            "Outro", video_row(self.youtube_outro_input, "Vídeo de outro")
        )

        self.openai_key_input = QLineEdit()
        self.openai_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.openai_key_input.setPlaceholderText(
            "Opcional: clave de OpenAI para miniaturas con IA"
        )
        self.openai_model_input = QLineEdit()
        self.openai_model_input.setPlaceholderText("gpt-image-1")
        self.openai_quality_combo = QComboBox()
        for label, value in (
            ("Baja (más barata)", "low"),
            ("Media", "medium"),
            ("Alta (más cara)", "high"),
        ):
            self.openai_quality_combo.addItem(label, value)
        openai_hint = QLabel(
            "La portada es una ilustración nueva (no un fotograma del "
            "directo) con el estilo y la mascota de tu portada de "
            "referencia, el logo del juego y una escena del mejor momento "
            "que describe Gemini. Pollinations es gratis pero no ve tu "
            "portada (la mascota sale de su descripción); Gemini sí la ve "
            "y usa tu clave; OpenAI se paga por imagen. Si todos fallan, "
            "se crean miniaturas de plantilla.\n\n"
            "Privacidad: Pollinations es un servicio público y la "
            "descripción de la escena (sacada de lo que dijiste en el "
            "directo) viaja dentro de la dirección web, así que puede "
            "quedar en sus registros. «Automático» lo usa si fallan los "
            "otros; elige Gemini u OpenAI si no quieres enviarla ahí."
        )
        openai_hint.setObjectName("muted")
        openai_hint.setWordWrap(True)
        self.youtube_make_thumbnails_check = QCheckBox(
            "Crear también miniaturas al hacer el vídeo (si no, solo el "
            "resumen y el prompt para hacerla tú)"
        )
        self.youtube_ai_thumbnail_check = QCheckBox(
            "Con IA (si no, de plantilla con fotogramas)"
        )
        self.youtube_reference_input = QLineEdit()
        self.youtube_reference_input.setPlaceholderText(
            "data/referencia_miniatura.png"
        )
        self.youtube_reference_input.setClearButtonEnabled(True)
        reference_button = QPushButton("Elegir…")
        reference_button.setObjectName("secondary")
        reference_button.clicked.connect(self._choose_reference_image)
        reference_row = QHBoxLayout()
        reference_row.addWidget(self.youtube_reference_input, 1)
        reference_row.addWidget(reference_button)
        self.youtube_mascot_input = QLineEdit()
        self.youtube_mascot_input.setPlaceholderText(
            "Gato atigrado con visor VR de galaxia, auriculares y sudadera "
            "con corona (en inglés funciona mejor)"
        )
        self.thumbnail_provider_combo = QComboBox()
        for label, value in (
            ("Automático (OpenAI → Gemini → Pollinations gratis)", "auto"),
            ("Pollinations (gratis, sin cuenta)", "pollinations"),
            ("Gemini (tu clave de Gemini)", "gemini"),
            ("OpenAI (de pago)", "openai"),
        ):
            self.thumbnail_provider_combo.addItem(label, value)
        youtube_form.addRow("Portada con", self.thumbnail_provider_combo)
        youtube_form.addRow("", self.youtube_make_thumbnails_check)
        youtube_form.addRow("", self.youtube_ai_thumbnail_check)
        youtube_form.addRow("Clave de OpenAI", self.openai_key_input)
        youtube_form.addRow("Portada de referencia", reference_row)
        youtube_form.addRow("Tu mascota", self.youtube_mascot_input)
        youtube_form.addRow("Modelo de imagen", self.openai_model_input)
        youtube_form.addRow("Calidad", self.openai_quality_combo)
        youtube_form.addRow("", openai_hint)

        # --- Limpieza --------------------------------------------------
        cleanup_card, cleanup_form = self._card(
            "Limpieza",
            "Para no llenar el disco: los clips que la IA (o tú) descarta "
            "se borran del todo: el vídeo del Replay Buffer, su Short y "
            "la miniatura. Los clips con error no se borran."
        )

        self.delete_discarded_check = QCheckBox(
            "Borrar automáticamente los clips descartados"
        )

        self.clear_cache_button = QPushButton("Vaciar caché")
        self.clear_cache_button.setObjectName("secondary")
        self.clear_cache_button.clicked.connect(self.clear_cache_requested)

        self.cache_label = QLabel("")
        self.cache_label.setObjectName("muted")

        cache_row = QHBoxLayout()
        cache_row.addWidget(self.clear_cache_button)
        cache_row.addWidget(self.cache_label)
        cache_row.addStretch()

        cleanup_form.addRow("", self.delete_discarded_check)
        cleanup_form.addRow("Archivos temporales", cache_row)

        # --- Formato vertical (Shorts) -----------------------------------
        short_card, short_form = self._card(
            "Formato vertical (Shorts, TikTok, Reels)",
            "Los clips buenos se exportan solos en 1080x1920 con la cámara "
            "arriba, el juego abajo y subtítulos grandes. La posición de "
            "la cámara se lee de tu escena de OBS; si no la encuentra, "
            "ajústala a mano (en % del vídeo)."
        )

        self.short_auto_check = QCheckBox(
            "Crear el Short automáticamente para cada clip bueno"
        )
        self.short_subtitles_check = QCheckBox("Añadir subtítulos")

        self.short_layout_combo = QComboBox()
        self.short_layout_combo.addItem("Cámara arriba y juego abajo", "camara")
        self.short_layout_combo.addItem(
            "Vídeo completo con fondo desenfocado", "desenfocado"
        )

        self.camera_auto_check = QCheckBox(
            "Leer la posición de la cámara desde OBS en cada clip"
        )

        self.camera_inputs = []
        camera_row = QHBoxLayout()
        for label in ("X", "Y", "Ancho", "Alto"):
            spin = QSpinBox()
            spin.setRange(0, 100)
            spin.setSuffix(" %")
            spin.setPrefix(f"{label} ")
            spin.valueChanged.connect(self._update_camera_preview)
            camera_row.addWidget(spin)
            self.camera_inputs.append(spin)

        self.detect_camera_button = QPushButton("Detectar en OBS")
        self.detect_camera_button.setObjectName("secondary")
        self.detect_camera_button.clicked.connect(self.detect_camera_requested)
        camera_row.addWidget(self.detect_camera_button)

        self.camera_status_label = QLabel("")
        self.camera_status_label.setObjectName("muted")
        self.camera_status_label.setWordWrap(True)

        self.camera_preview = CameraPreview()

        short_form.addRow("", self.short_auto_check)
        short_form.addRow("", self.short_subtitles_check)
        self.short_karaoke_check = QCheckBox(
            "Resaltar la palabra que se dice (estilo karaoke)"
        )
        self.short_subtitles_check.toggled.connect(
            self.short_karaoke_check.setEnabled
        )
        short_form.addRow("", self.short_karaoke_check)
        short_form.addRow("Diseño", self.short_layout_combo)
        short_form.addRow("", self.camera_auto_check)
        short_form.addRow("Cámara", camera_row)
        short_form.addRow("", self.camera_status_label)
        short_form.addRow("Vista previa", self.camera_preview)

        # Música de fondo de los Shorts automáticos.
        self.short_music_input = QLineEdit()
        self.short_music_input.setPlaceholderText(
            "Sin música (elige una canción o una carpeta)"
        )
        self.short_music_input.setClearButtonEnabled(True)
        self.short_music_input.setToolTip(
            "Con una carpeta, cada Short usa una canción al azar. Si dentro "
            "hay subcarpetas epico, gracioso, tenso, emotivo y chill, la IA "
            "elige el ambiente de cada clip y la canción sale de esa "
            "subcarpeta."
        )
        music_file_button = QPushButton("Canción…")
        music_file_button.setObjectName("secondary")
        music_file_button.clicked.connect(self._choose_short_music_file)
        music_folder_button = QPushButton("Carpeta…")
        music_folder_button.setObjectName("secondary")
        music_folder_button.clicked.connect(self._choose_short_music_folder)
        music_row = QHBoxLayout()
        music_row.addWidget(self.short_music_input, 1)
        music_row.addWidget(music_file_button)
        music_row.addWidget(music_folder_button)

        self.music_volume_input = QSpinBox()
        self.music_volume_input.setRange(0, 100)
        self.music_volume_input.setSuffix(" %")
        self.music_duck_check = QCheckBox(
            "Bajar la música cuando hablo (también en el Editor)"
        )
        short_form.addRow("Música de fondo", music_row)
        music_hint = QLabel(
            "Con una carpeta, cada Short usa una canción al azar. Si dentro "
            "creas las subcarpetas epico, gracioso, tenso, emotivo y chill, "
            "la IA elige el ambiente de cada clip y la canción sale de ahí."
        )
        music_hint.setObjectName("muted")
        music_hint.setWordWrap(True)
        short_form.addRow("", music_hint)
        short_form.addRow("Volumen de la música", self.music_volume_input)
        short_form.addRow("", self.music_duck_check)

        # --- Atajos globales --------------------------------------------
        hotkeys_card, hotkeys_form = self._card(
            "Atajos de teclado globales",
            "Funcionan aunque estés dentro del juego. Formato: "
            "Ctrl+Alt+C, Shift+F9, F10… También puedes usar el atajo "
            "propio de OBS para guardar la repetición: la app lo detecta."
        )

        self.hotkeys_check = QCheckBox("Activar atajos globales")
        self.hotkey_clip_input = QLineEdit()
        self.hotkey_marker_input = QLineEdit()

        hotkeys_form.addRow("", self.hotkeys_check)
        hotkeys_form.addRow("Clip ahora", self.hotkey_clip_input)
        hotkeys_form.addRow("Añadir marcador", self.hotkey_marker_input)

        # --- Guardar -----------------------------------------------------
        save_row = QHBoxLayout()

        self.save_button = QPushButton("Guardar cambios")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self._on_save_clicked)

        self.feedback_label = QLabel("")
        self.feedback_label.setObjectName("muted")
        self.feedback_label.setWordWrap(True)

        save_row.addWidget(self.save_button)
        save_row.addWidget(self.feedback_label, 1)

        self._sections = {
            "obs": obs_card, "audio": obs_card, "replay": clips_card,
            "auto": auto_card,
            "gemini": ai_card, "camera": short_card,
        }

        # Primero lo que hace la app sola; luego lo manual.
        layout.addWidget(obs_card)
        layout.addWidget(auto_card)
        layout.addWidget(ai_card)
        layout.addWidget(vod_card)
        layout.addWidget(youtube_card)
        layout.addWidget(short_card)
        layout.addWidget(cleanup_card)
        layout.addWidget(clips_card)
        layout.addWidget(hotkeys_card)
        layout.addLayout(save_row)
        layout.addStretch()

        self.load(settings)
        self.set_connection_state(False, "Sin conectar")

    @staticmethod
    def _card(title_text, help_text):
        card = QFrame()
        card.setObjectName("card")

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 15, 18, 15)

        title = QLabel(title_text)
        title.setObjectName("section_title")

        help_label = QLabel(help_text)
        help_label.setObjectName("muted")
        help_label.setWordWrap(True)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        card_layout.addWidget(title)
        card_layout.addWidget(help_label)
        card_layout.addLayout(form)

        return card, form

    def load(self, settings):
        self._settings = settings

        self.host_input.setText(settings.obs_host)
        self.port_input.setValue(settings.obs_port)
        self.password_input.setText(settings.obs_password)
        self.auto_connect_check.setChecked(settings.obs_auto_connect)

        self.auto_import_replays_check.setChecked(
            settings.auto_import_replays
        )
        self.auto_open_replays_check.setChecked(settings.auto_open_replays)
        self.auto_import_recordings_check.setChecked(
            settings.auto_import_recordings
        )
        self.marker_before_input.setValue(settings.marker_seconds_before)
        self.marker_after_input.setValue(settings.marker_seconds_after)

        self.auto_clip_check.setChecked(settings.auto_clip_enabled)
        self._select_data(self.sensitivity_combo, settings.auto_clip_sensitivity)
        self.cooldown_input.setValue(settings.auto_clip_cooldown_seconds)
        self.auto_before_input.setValue(settings.auto_clip_seconds_before)
        self.auto_after_input.setValue(settings.auto_clip_seconds_after)
        self.keep_score_input.setValue(settings.auto_clip_keep_score)
        self._select_data(self.whisper_model_combo, settings.whisper_model)
        self.ignored_inputs_input.setText(settings.auto_clip_ignored_inputs)

        self.ai_enabled_check.setChecked(settings.ai_judge_enabled)
        self.delete_discarded_check.setChecked(settings.delete_discarded)
        self.vod_enabled_check.setChecked(settings.vod_analysis_enabled)
        self.vod_delete_check.setChecked(settings.vod_delete_after)
        self.vod_max_input.setValue(settings.vod_max_moments)
        self.youtube_auto_check.setChecked(settings.youtube_auto)
        self.youtube_minutes_input.setValue(settings.youtube_target_minutes)
        self.youtube_subtitles_check.setChecked(settings.youtube_subtitles)
        self.youtube_music_check.setChecked(settings.youtube_music)
        self.youtube_intro_input.setText(settings.youtube_intro_path)
        self.youtube_outro_input.setText(settings.youtube_outro_path)
        self.openai_key_input.setText(settings.openai_api_key)
        self.youtube_ai_thumbnail_check.setChecked(settings.youtube_ai_thumbnail)
        self.youtube_make_thumbnails_check.setChecked(settings.youtube_make_thumbnails)
        self._select_data(self.thumbnail_provider_combo, settings.thumbnail_provider)
        self.youtube_reference_input.setText(settings.youtube_thumbnail_reference)
        self.youtube_mascot_input.setText(settings.youtube_mascot)
        self.openai_model_input.setText(settings.openai_image_model)
        self._select_data(self.openai_quality_combo, settings.openai_image_quality)
        self.gemini_key_input.setText(settings.gemini_api_key)
        self.gemini_model_input.setText(settings.gemini_model)
        self.ai_keep_score_input.setValue(settings.ai_keep_score)
        self.ai_context_input.setText(settings.ai_channel_context)

        self.short_auto_check.setChecked(settings.short_auto_export)
        self.short_subtitles_check.setChecked(settings.short_subtitles)
        self.short_karaoke_check.setChecked(settings.short_karaoke)
        self.short_karaoke_check.setEnabled(settings.short_subtitles)
        self._select_data(self.short_layout_combo, settings.short_layout)
        self.camera_auto_check.setChecked(settings.camera_auto_detect)
        self.set_camera_rect(parse_rect(settings.camera_rect))
        self.short_music_input.setText(settings.short_music_path)
        self.music_volume_input.setValue(settings.music_volume)
        self.music_duck_check.setChecked(settings.music_duck)

        self.hotkeys_check.setChecked(settings.hotkeys_enabled)
        self.hotkey_clip_input.setText(settings.hotkey_clip)
        self.hotkey_marker_input.setText(settings.hotkey_marker)

    def _camera_rect_values(self):
        x, y, w, h = (spin.value() / 100 for spin in self.camera_inputs)
        return parse_rect(f"{x},{y},{w},{h}")

    def _camera_rect_text(self):
        rect = self._camera_rect_values()
        return format_rect(rect) if rect else ""

    def set_camera_rect(self, rect, message=None):
        for spin, value in zip(self.camera_inputs, rect or (0, 0, 0, 0)):
            spin.blockSignals(True)
            spin.setValue(int(round(value * 100)))
            spin.blockSignals(False)

        if message is not None:
            self.camera_status_label.setText(message)
        elif rect is None:
            self.camera_status_label.setText(
                "Cámara sin configurar: pulsa \"Detectar en OBS\" con tu "
                "escena del directo activa."
            )
        else:
            self.camera_status_label.setText("")

        self._update_camera_preview()

    def set_preview_image(self, path):
        self.camera_preview.set_image(path)

    def _update_camera_preview(self):
        self.camera_preview.set_rect(self._camera_rect_values())

    @staticmethod
    def _select_data(combo, value):
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def current_settings(self):
        return replace(
            self._settings,
            obs_host=self.host_input.text().strip() or "localhost",
            obs_port=self.port_input.value(),
            obs_password=self.password_input.text(),
            obs_auto_connect=self.auto_connect_check.isChecked(),
            auto_import_replays=self.auto_import_replays_check.isChecked(),
            auto_open_replays=self.auto_open_replays_check.isChecked(),
            auto_import_recordings=(
                self.auto_import_recordings_check.isChecked()
            ),
            marker_seconds_before=self.marker_before_input.value(),
            marker_seconds_after=self.marker_after_input.value(),
            auto_clip_enabled=self.auto_clip_check.isChecked(),
            auto_clip_sensitivity=self.sensitivity_combo.currentData(),
            auto_clip_cooldown_seconds=self.cooldown_input.value(),
            auto_clip_seconds_before=self.auto_before_input.value(),
            auto_clip_seconds_after=self.auto_after_input.value(),
            auto_clip_keep_score=self.keep_score_input.value(),
            whisper_model=self.whisper_model_combo.currentData(),
            auto_clip_ignored_inputs=self.ignored_inputs_input.text().strip(),
            ai_judge_enabled=self.ai_enabled_check.isChecked(),
            delete_discarded=self.delete_discarded_check.isChecked(),
            vod_analysis_enabled=self.vod_enabled_check.isChecked(),
            vod_delete_after=self.vod_delete_check.isChecked(),
            vod_max_moments=self.vod_max_input.value(),
            youtube_auto=self.youtube_auto_check.isChecked(),
            youtube_target_minutes=self.youtube_minutes_input.value(),
            youtube_subtitles=self.youtube_subtitles_check.isChecked(),
            youtube_music=self.youtube_music_check.isChecked(),
            youtube_intro_path=self.youtube_intro_input.text().strip(),
            youtube_outro_path=self.youtube_outro_input.text().strip(),
            openai_api_key=self.openai_key_input.text().strip(),
            youtube_ai_thumbnail=self.youtube_ai_thumbnail_check.isChecked(),
            youtube_make_thumbnails=self.youtube_make_thumbnails_check.isChecked(),
            thumbnail_provider=self.thumbnail_provider_combo.currentData(),
            youtube_thumbnail_reference=self.youtube_reference_input.text().strip(),
            youtube_mascot=self.youtube_mascot_input.text().strip(),
            openai_image_model=(
                self.openai_model_input.text().strip() or "gpt-image-1"
            ),
            openai_image_quality=self.openai_quality_combo.currentData(),
            gemini_api_key=self.gemini_key_input.text().strip(),
            gemini_model=(
                self.gemini_model_input.text().strip() or "gemini-flash-latest"
            ),
            ai_keep_score=self.ai_keep_score_input.value(),
            ai_channel_context=self.ai_context_input.text().strip(),
            short_auto_export=self.short_auto_check.isChecked(),
            short_subtitles=self.short_subtitles_check.isChecked(),
            short_karaoke=self.short_karaoke_check.isChecked(),
            short_layout=self.short_layout_combo.currentData(),
            camera_auto_detect=self.camera_auto_check.isChecked(),
            camera_rect=self._camera_rect_text(),
            short_music_path=self.short_music_input.text().strip(),
            music_volume=self.music_volume_input.value(),
            music_duck=self.music_duck_check.isChecked(),
            hotkeys_enabled=self.hotkeys_check.isChecked(),
            hotkey_clip=self.hotkey_clip_input.text().strip(),
            hotkey_marker=self.hotkey_marker_input.text().strip(),
        )

    def _validate(self, settings):
        if settings.hotkeys_enabled:
            for label, text in (
                ("Clip ahora", settings.hotkey_clip),
                ("Añadir marcador", settings.hotkey_marker),
            ):
                try:
                    parse_hotkey(text)
                except ValueError as error:
                    return f"Atajo \"{label}\": {error}"

            if (
                settings.hotkey_clip.lower().replace(" ", "")
                == settings.hotkey_marker.lower().replace(" ", "")
            ):
                return "Los dos atajos no pueden ser iguales."

        if settings.short_music_path and pick_track(settings.short_music_path) is None:
            return (
                "Música de fondo: no es una canción ni una carpeta con "
                "canciones (mp3, wav, m4a, ogg, flac…)."
            )

        for label, path in (
            ("Intro", settings.youtube_intro_path),
            ("Outro", settings.youtube_outro_path),
        ):
            if path and not Path(path).is_file():
                return f"{label} del vídeo de YouTube: no existe el archivo."

        reference = settings.youtube_thumbnail_reference
        if reference and not Path(reference).is_file():
            return "Portada de referencia: no existe el archivo."

        return None

    def _choose_reference_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Portada de referencia", self.youtube_reference_input.text(),
            "Imagen (*.png *.jpg *.jpeg *.webp)",
        )
        if path:
            self.youtube_reference_input.setText(path)

    def _choose_video_file(self, line_edit, title):
        path, _ = QFileDialog.getOpenFileName(
            self, title, line_edit.text(),
            "Vídeo (*.mp4 *.mov *.mkv *.webm *.avi)",
        )
        if path:
            line_edit.setText(path)

    def _choose_short_music_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Música de fondo para los Shorts",
            self.short_music_input.text(), AUDIO_FILE_FILTER,
        )
        if path:
            self.short_music_input.setText(path)

    def _choose_short_music_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "Carpeta de música para los Shorts",
            self.short_music_input.text(),
        )
        if path:
            self.short_music_input.setText(path)

    def _on_save_clicked(self):
        settings = self.current_settings()
        problem = self._validate(settings)

        if problem:
            self.show_feedback(problem, error=True)
            return False

        self._settings = settings
        self.saved.emit(settings)
        return True

    def set_taste_counts(self, liked, disliked):
        if liked or disliked:
            self.taste_label.setText(
                f"La IA tiene en cuenta {liked} clip(s) que te gustaron y "
                f"{disliked} que borraste. Usa 👍 en Clips automáticos."
            )
        else:
            self.taste_label.setText(
                "Aún no hay ejemplos. Da 👍 a los clips que te gusten y borra "
                "los buenos que no te convenzan: la IA aprenderá tu criterio."
            )
        self.forget_taste_button.setEnabled(bool(liked or disliked))

    def scroll_to(self, key):
        card = self._sections.get(key)
        if card is not None:
            self._scroll.verticalScrollBar().setValue(card.y() - 10)

    def set_cache_size(self, size_bytes):
        self.cache_label.setText(
            f"La caché ocupa {size_bytes / 1e6:.1f} MB "
            "(miniaturas de la línea de tiempo y temporales)."
        )

    def _on_reevaluate_clicked(self):
        if self._on_save_clicked():
            self.reevaluate_requested.emit()

    def _test_ai_key(self):
        key = self.gemini_key_input.text().strip()
        if not key:
            self.ai_status_label.setText("Escribe primero la clave.")
            return

        model = self.gemini_model_input.text().strip() or "gemini-flash-latest"
        self.ai_test_button.setEnabled(False)
        self.ai_status_label.setText("Probando la clave…")

        def run():
            # Importar aquí para no cargar nada de red al abrir la página.
            from src.infrastructure.ai.clip_judge import GeminiClipJudge

            try:
                used = GeminiClipJudge(key, model, timeout=20, retries=0).test()
                if used == model:
                    text = f"Clave correcta. Modelo: {used}"
                else:
                    text = (
                        f"Clave correcta. {model} no está disponible ahora; "
                        f"mientras tanto se usará {used}."
                    )
                self._ai_test_done.emit(True, text)
            except Exception as error:
                self._ai_test_done.emit(False, str(error))

        threading.Thread(target=run, name="gemini-test", daemon=True).start()

    def _on_ai_test_done(self, ok, message):
        self.ai_test_button.setEnabled(True)
        color = "#4BF2A6" if ok else "#FFB347"
        self.ai_status_label.setStyleSheet(f"color: {color};")
        self.ai_status_label.setText(message)

    def _on_connect_clicked(self):
        # Conectar siempre con lo que está escrito en pantalla.
        if self._on_save_clicked():
            self.connect_requested.emit(self._settings)

    def show_feedback(self, text, error=False):
        color = "#FF6B6B" if error else "#4BF2A6"
        self.feedback_label.setStyleSheet(f"color: {color};")
        self.feedback_label.setText(text)

    def set_connection_state(self, connected, message):
        color = "#4BF2A6" if connected else "#FFB347"
        self.connection_label.setStyleSheet(f"color: {color};")
        self.connection_label.setText(f"● {message}")

        self.disconnect_button.setEnabled(connected)
        self.connect_button.setText(
            "Reconectar" if connected else "Conectar"
        )
