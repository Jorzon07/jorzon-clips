"""Textos y miniaturas del vídeo de YouTube, listos para copiar."""

import json
import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)

from src.infrastructure.ai.image_generator import build_illustration_prompt
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.thumbnail_maker import (
    ai_thumbnails,
    generate_illustration,
    recompose_thumbnails,
)

log = get_logger("app")

THUMB_PREVIEW = QSize(256, 144)


def _clock(seconds):
    seconds = int(round(seconds or 0))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


class YoutubeResultDialog(QDialog):

    # (ruta de la miniatura nueva, error)
    ai_finished = Signal(str, str)

    def __init__(self, result, parent=None, ai_factory=None, context="",
                 reference=None, mascot=""):
        """ai_factory: función que devuelve el generador de OpenAI (o
        lanza un error si falta la clave). context: sobre el canal.
        reference: portada de referencia (estilo y mascota) o None."""
        super().__init__(parent)
        self._ai_factory = ai_factory
        self._context = context
        self._reference = reference
        self._mascot = mascot
        self._ai_thread = None
        self.ai_finished.connect(self._on_ai_finished)
        self._result = dict(result)
        self._path = Path(result.get("file", ""))
        self.setWindowTitle("Vídeo para YouTube")
        self.resize(880, 900)

        layout = QVBoxLayout(self)

        info = QLabel(
            f"{self._path.name} · {_clock(result.get('duration'))} · "
            f"{len(result.get('chapters') or [])} capítulos"
        )
        info.setObjectName("muted")
        info.setWordWrap(True)

        self.title_input = QLineEdit(result.get("title", ""))
        self.description_input = QPlainTextEdit(result.get("description", ""))
        self.tags_input = QLineEdit(", ".join(result.get("tags") or []))
        self.thumbnail_input = QLineEdit(result.get("thumbnail_text", ""))
        self.thumbnail_input.setToolTip(
            "Texto que Gemini propone para la miniatura"
        )

        form = QFormLayout()
        form.addRow("Título", self._with_copy(self.title_input, self.title_input.text))
        form.addRow("Descripción", self.description_input)
        form.addRow("", self._copy_button(self.description_input.toPlainText))
        form.addRow("Etiquetas", self._with_copy(self.tags_input, self.tags_input.text))

        # Para hacer la miniatura con otra IA.
        self.summary_input = QPlainTextEdit(result.get("summary", ""))
        self.summary_input.setPlaceholderText(
            "Los vídeos nuevos traen aquí un resumen detallado del directo"
        )
        self.summary_input.setFixedHeight(130)
        self.prompt_input = QPlainTextEdit(result.get("thumbnail_prompt", ""))
        self.prompt_input.setFixedHeight(90)
        form.addRow("Resumen", self.summary_input)
        form.addRow("", self._copy_button(self.summary_input.toPlainText))
        form.addRow("Prompt miniatura", self.prompt_input)
        copy_all = self._copy_button(self._summary_and_prompt)
        copy_all.setText("Copiar prompt + resumen")
        form.addRow("", copy_all)
        # Portada con IA: ilustración nueva con el estilo de la referencia.
        self.game_input = QLineEdit(result.get("game", ""))
        self.game_input.setPlaceholderText("Juego (sale como logo)")
        self.scene_input = QPlainTextEdit(result.get("thumbnail_scene", ""))
        self.scene_input.setPlaceholderText(
            "Escena de la portada (en inglés funciona mejor)"
        )
        self.scene_input.setFixedHeight(64)
        self.ai_button = QPushButton("✨ Generar portada con IA")
        self.ai_button.setObjectName("primary")
        self.ai_button.setToolTip(
            "La IA dibuja una portada nueva con el estilo y la mascota de "
            "tu portada de referencia"
        )
        self.ai_button.clicked.connect(self.generate_with_ai)
        game_row = QHBoxLayout()
        game_row.addWidget(self.game_input, 1)
        game_row.addWidget(self.ai_button)
        form.addRow("Juego", game_row)
        form.addRow("Escena", self.scene_input)

        self.ai_buttons = []
        ai_row = QHBoxLayout()
        for _ in range(3):
            button = self._preview_button()
            ai_row.addWidget(button)
            self.ai_buttons.append(button)
        ai_row.addStretch()
        self.ai_status = QLabel("")
        self.ai_status.setObjectName("muted")
        self.ai_status.setWordWrap(True)
        form.addRow("Portadas IA", ai_row)
        form.addRow("", self.ai_status)
        self._show_ai_thumbnails()

        # Miniaturas de plantilla (respaldo sin IA).
        redo_button = QPushButton("Rehacer")
        redo_button.setObjectName("secondary")
        redo_button.setToolTip("Vuelve a crear las miniaturas de plantilla con este texto")
        redo_button.clicked.connect(self.redo_thumbnails)
        thumbnail_row = QHBoxLayout()
        thumbnail_row.addWidget(self.thumbnail_input, 1)
        thumbnail_row.addWidget(redo_button)
        self.thumbnail_buttons = []
        thumbnails = QHBoxLayout()
        for _ in range(3):
            button = self._preview_button()
            thumbnails.addWidget(button)
            self.thumbnail_buttons.append(button)
        thumbnails.addStretch()
        self._show_thumbnails(result.get("thumbnails") or [])
        has_template = any(Path(p).is_file() for p in result.get("thumbnails") or [])
        if has_template:
            form.addRow("Texto plantilla", thumbnail_row)
            form.addRow("Plantilla", thumbnails)
        else:
            self.thumbnail_input.hide()
            redo_button.hide()

        open_button = QPushButton("▶ Ver vídeo")
        open_button.setObjectName("primary")
        open_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))
        )
        folder_button = QPushButton("Abrir carpeta")
        folder_button.setObjectName("secondary")
        folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self._path.parent))
            )
        )
        close_button = QPushButton("Cerrar")
        close_button.setObjectName("secondary")
        close_button.clicked.connect(self.close)

        buttons = QHBoxLayout()
        buttons.addWidget(open_button)
        buttons.addWidget(folder_button)
        buttons.addStretch()
        buttons.addWidget(close_button)

        layout.addWidget(info)
        layout.addLayout(form, 1)
        layout.addLayout(buttons)

    def _preview_button(self):
        button = QToolButton()
        button.setIconSize(THUMB_PREVIEW)
        button.setToolTip("Abrir la miniatura")
        button.clicked.connect(
            lambda _=False, b=button: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(b.property("path")))
            )
        )
        button.hide()
        return button

    def _show_thumbnails(self, paths, buttons=None):
        paths = [p for p in paths if Path(p).is_file()]
        buttons = self.thumbnail_buttons if buttons is None else buttons
        for button, path in zip(buttons, paths + [None] * 3):
            if path is None:
                button.hide()
                continue
            pixmap = QPixmap(str(path)).scaled(
                THUMB_PREVIEW, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            button.setIcon(QIcon(pixmap))
            button.setProperty("path", str(path))
            button.show()

    def _show_ai_thumbnails(self):
        folder = self._result.get("thumbnail_folder")
        paths = ai_thumbnails(folder) if folder and Path(folder).is_dir() else []
        self._show_thumbnails(paths[:3], self.ai_buttons)
        if not paths and not self.ai_status.text():
            self.ai_status.setText(
                "Pulsa «Generar portada con IA» para dibujar una portada "
                "nueva con tu mascota. Cada pulsación crea otra."
            )

    def generate_with_ai(self):
        folder = self._result.get("thumbnail_folder") or str(
            self._path.with_name(f"{self._path.stem} - miniaturas")
        )
        self._result["thumbnail_folder"] = folder
        if self._ai_factory is None:
            return
        try:
            generator = self._ai_factory()
        except Exception as error:
            self.ai_status.setText(
                f"{error} Añádela en Configuración → Vídeo para YouTube."
            )
            return

        game = self.game_input.text()
        scene = self.scene_input.toPlainText()
        mood = self._result.get("mood", "")

        def prompt(with_reference):
            return build_illustration_prompt(
                game, scene, mood, self._context, self._mascot,
                has_reference=with_reference,
            )

        reference = self._reference
        self.ai_button.setEnabled(False)
        self.ai_status.setText("Dibujando la portada… (puede tardar un minuto)")

        def work():
            try:
                path = generate_illustration(folder, generator, prompt, reference)
            except Exception as error:
                log.exception("Miniatura con IA fallida")
                self.ai_finished.emit("", str(error) or type(error).__name__)
            else:
                self.ai_finished.emit(path, "")

        self._ai_thread = threading.Thread(target=work, daemon=True)
        self._ai_thread.start()

    def _on_ai_finished(self, path, error):
        self.ai_button.setEnabled(True)
        if error:
            self.ai_status.setText(f"No se pudo generar: {error}")
            return
        self.ai_status.setText(f"Lista: {Path(path).name}")
        self._show_ai_thumbnails()

    def redo_thumbnails(self):
        folder = self._result.get("thumbnail_folder")
        if not folder:
            return
        text = self.thumbnail_input.text().strip()
        paths = recompose_thumbnails(folder, text)
        self._result["thumbnail_text"] = text
        self._result["thumbnails"] = paths
        self._show_thumbnails(paths)
        # Recordar el texto nuevo para la próxima vez.
        meta = self._path.with_suffix(".json")
        if meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                data.update(thumbnail_text=text, thumbnails=paths)
                meta.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except (OSError, ValueError):
                pass

    def _summary_and_prompt(self):
        """El prompt con el resumen debajo, para pegarlo todo junto."""
        prompt = self.prompt_input.toPlainText().strip()
        summary = self.summary_input.toPlainText().strip()
        if summary:
            return f"{prompt}\n\nContexto del directo:\n{summary}".strip()
        return prompt

    def _copy_button(self, getter):
        button = QPushButton("Copiar")
        button.setObjectName("secondary")
        button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(getter())
        )
        return button

    def _with_copy(self, widget, getter):
        row = QHBoxLayout()
        row.addWidget(widget, 1)
        row.addWidget(self._copy_button(getter))
        return row
