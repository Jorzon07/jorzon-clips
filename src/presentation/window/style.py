"""Tema «Galería de Shorts»: fondo morado oscuro, cristal y rosa-violeta.

Los colores están en PALETTE para que los widgets pintados a mano
(tarjetas, medidores, línea de tiempo) usen los mismos.
"""

PALETTE = {
    "bg": "#120D22",
    "bg_glow_1": "#5B2DD6",     # resplandor morado (arriba a la derecha)
    "bg_glow_2": "#C2266F",     # resplandor rosa (abajo a la izquierda)
    "dialog": "#1A1430",
    "surface": "rgba(255, 255, 255, 16)",
    "surface_hover": "rgba(255, 255, 255, 28)",
    "border": "rgba(255, 255, 255, 26)",
    "border_strong": "rgba(255, 255, 255, 51)",
    "text": "#F2EEFF",
    "muted": "#B7AEDB",
    "faint": "#7D739F",
    "pink": "#FF4FA3",
    "violet": "#7B5CFF",
    "green": "#4BF2A6",
    "yellow": "#FFE14F",
    "red": "#FF6B6B",
}

GRADIENT = (
    "qlineargradient(x1:0, y1:0, x2:1, y2:0, "
    "stop:0 #FF4FA3, stop:1 #7B5CFF)"
)
GRADIENT_HOVER = (
    "qlineargradient(x1:0, y1:0, x2:1, y2:0, "
    "stop:0 #FF6AB3, stop:1 #8E74FF)"
)

STYLE = """
* {
    font-family: "Segoe UI";
}

QMainWindow, QDialog, QMessageBox {
    background-color: %(dialog)s;
    color: %(text)s;
}

QWidget#central {
    background-color: %(bg)s;
    color: %(text)s;
}

/* Las páginas son transparentes para que se vea el fondo con brillo. */
QStackedWidget, QStackedWidget > QWidget, QScrollArea,
QScrollArea > QWidget > QWidget, QWidget#settings_content,
QWidget#transparent {
    background: transparent;
}

QLabel {
    color: %(text)s;
    background: transparent;
}

QLabel#muted {
    color: %(muted)s;
    font-size: 12px;
}

QLabel#page_title {
    font-size: 26px;
    font-weight: 800;
}

QLabel#section_title {
    font-size: 16px;
    font-weight: bold;
}

QLabel#caps {
    color: %(muted)s;
    font-size: 11px;
    font-weight: bold;
}

QLabel#card_value {
    font-size: 24px;
    font-weight: bold;
    color: %(text)s;
}

QLabel#pill {
    background-color: %(surface)s;
    border: 1px solid %(border)s;
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 13px;
}

QLabel#tip {
    background-color: rgba(123, 92, 255, 40);
    border: 1px solid rgba(123, 92, 255, 90);
    border-radius: 12px;
    padding: 8px 10px;
    color: #DCD3FF;
}

QLabel#tag {
    background-color: rgba(123, 92, 255, 51);
    color: #CFC2FF;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
}

QFrame#card, QFrame#glass {
    background-color: %(surface)s;
    border: 1px solid %(border)s;
    border-radius: 16px;
}

QFrame#card QLabel, QFrame#glass QLabel {
    border: none;
}

/* Barra lateral de iconos */
QFrame#sidebar {
    background-color: rgba(255, 255, 255, 8);
    border-right: 1px solid rgba(255, 255, 255, 18);
}

QLabel#logo {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #FF4FA3, stop:1 #7B5CFF);
    border-radius: 14px;
    color: white;
    font-size: 18px;
    font-weight: 900;
}

QPushButton#nav {
    background: transparent;
    color: %(muted)s;
    border: none;
    border-radius: 14px;
    font-size: 20px;
    min-width: 46px; max-width: 46px;
    min-height: 46px; max-height: 46px;
    padding: 0;
}

QPushButton#nav:hover {
    background-color: rgba(255, 255, 255, 18);
    color: white;
}

QPushButton#nav:checked {
    background-color: rgba(255, 255, 255, 30);
    color: white;
}

QLabel#badge {
    background-color: %(pink)s;
    color: white;
    border-radius: 8px;
    font-size: 10px;
    font-weight: bold;
}

QPushButton#clip_now {
    background-color: %(pink)s;
    color: white;
    border: 4px solid rgba(255, 79, 163, 70);
    border-radius: 27px;
    min-width: 54px; max-width: 54px;
    min-height: 54px; max-height: 54px;
    font-size: 11px;
    font-weight: 900;
    padding: 0;
}

QPushButton#clip_now:hover {
    background-color: #FF6AB3;
}

QPushButton#clip_now:disabled {
    background-color: rgba(255, 79, 163, 60);
    color: rgba(255, 255, 255, 120);
    border: 4px solid rgba(255, 79, 163, 20);
}

QPushButton#round {
    background-color: rgba(255, 255, 255, 18);
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 19px;
    min-width: 38px; max-width: 38px;
    min-height: 38px; max-height: 38px;
    font-size: 15px;
    padding: 0;
}

QPushButton#round:hover {
    background-color: rgba(255, 255, 255, 36);
}

QPushButton#round:disabled {
    color: rgba(255, 255, 255, 60);
    background-color: rgba(255, 255, 255, 8);
}

/* Botones */
QPushButton#primary {
    background: %(gradient)s;
    color: white;
    border: none;
    border-radius: 14px;
    padding: 11px 18px;
    font-weight: bold;
}

QPushButton#primary:hover {
    background: %(gradient_hover)s;
}

QPushButton#big {
    background: %(gradient)s;
    color: white;
    border: none;
    border-radius: 16px;
    padding: 15px 18px;
    font-size: 15px;
    font-weight: bold;
}

QPushButton#big:hover {
    background: %(gradient_hover)s;
}

QPushButton#secondary, QPushButton#choice {
    background-color: %(surface)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 14px;
    padding: 10px 16px;
}

QPushButton#secondary:hover, QPushButton#choice:hover {
    background-color: %(surface_hover)s;
}

QPushButton#choice {
    font-size: 15px;
    font-weight: bold;
    padding: 14px 16px;
}

QPushButton#tab {
    background-color: rgba(255, 255, 255, 8);
    color: %(muted)s;
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 14px;
    padding: 6px 16px;
    font-size: 13px;
}

QPushButton#tab:hover {
    color: white;
}

QPushButton#tab:checked {
    background-color: rgba(255, 255, 255, 31);
    border: 1px solid rgba(255, 255, 255, 51);
    color: white;
    font-weight: bold;
}

QToolButton#format {
    background-color: transparent;
    color: #D9D2F5;
    border: 2px solid %(border)s;
    border-radius: 12px;
    padding: 8px 4px;
    font-size: 12px;
    min-height: 54px;
}

QToolButton#format:hover {
    background-color: rgba(255, 255, 255, 12);
}

QToolButton#format:checked {
    border: 2px solid %(pink)s;
    background-color: rgba(255, 79, 163, 26);
    color: white;
    font-weight: bold;
}

QPushButton#link {
    background: transparent;
    color: %(pink)s;
    border: none;
    padding: 2px 4px;
}

QPushButton#link:hover {
    color: #FF7DBD;
    text-decoration: underline;
}

QPushButton:disabled, QPushButton#secondary:disabled,
QPushButton#primary:disabled, QPushButton#big:disabled,
QPushButton#choice:disabled {
    background: rgba(255, 255, 255, 8);
    color: rgba(242, 238, 255, 80);
    border: 1px solid rgba(255, 255, 255, 14);
}

/* Listas y tablas */
QListWidget {
    background-color: %(surface)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 16px;
    padding: 8px;
    outline: none;
}

QListWidget::item {
    padding: 12px;
    border-bottom: 1px solid rgba(255, 255, 255, 14);
}

QListWidget::item:hover {
    background-color: rgba(255, 255, 255, 14);
}

QListWidget::item:selected {
    background-color: rgba(255, 79, 163, 40);
    color: white;
    border-radius: 8px;
}

QListWidget#cards, QListWidget#strip {
    background: transparent;
    border: none;
    padding: 0;
}

QListWidget#cards::item, QListWidget#strip::item {
    border: none;
    padding: 0;
    background: transparent;
}

QTableWidget {
    background-color: %(surface)s;
    alternate-background-color: rgba(255, 255, 255, 10);
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
    gridline-color: rgba(255, 255, 255, 18);
    selection-background-color: rgba(255, 79, 163, 60);
    selection-color: white;
}

QHeaderView::section {
    background-color: rgba(255, 255, 255, 10);
    color: %(muted)s;
    border: none;
    border-bottom: 1px solid %(border)s;
    padding: 6px;
}

/* Campos */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background-color: rgba(255, 255, 255, 14);
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 10px;
    padding: 6px 10px;
    selection-background-color: %(pink)s;
    selection-color: white;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {
    border: 1px solid %(pink)s;
}

QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled,
QDoubleSpinBox:disabled {
    color: %(faint)s;
}

QComboBox QAbstractItemView {
    background-color: %(dialog)s;
    color: %(text)s;
    selection-background-color: rgba(255, 79, 163, 60);
    selection-color: white;
    border: 1px solid %(border)s;
}

QCheckBox {
    color: %(text)s;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid rgba(255, 255, 255, 70);
    border-radius: 5px;
    background-color: rgba(255, 255, 255, 14);
}

QCheckBox::indicator:checked {
    background-color: %(pink)s;
    border: 1px solid %(pink)s;
}

/* Interruptor (checkbox con forma de pastilla) */
QCheckBox#toggle::indicator {
    width: 36px;
    height: 20px;
    border-radius: 10px;
    border: none;
    background-color: rgba(255, 255, 255, 40);
}

QCheckBox#toggle::indicator:checked {
    background-color: %(pink)s;
}

QSlider::groove:horizontal {
    height: 5px;
    background: rgba(255, 255, 255, 50);
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: %(gradient)s;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: white;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QProgressBar {
    background-color: rgba(255, 255, 255, 18);
    border: none;
    border-radius: 7px;
    color: white;
    text-align: center;
    min-height: 14px;
}

QProgressBar::chunk {
    background: %(gradient)s;
    border-radius: 7px;
}

QStatusBar {
    background-color: rgba(0, 0, 0, 60);
    color: %(text)s;
    border-top: 1px solid rgba(255, 255, 255, 18);
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 40);
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: rgba(255, 255, 255, 40);
    border-radius: 5px;
    min-width: 30px;
}

QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {
    background: none;
    border: none;
    width: 0;
    height: 0;
}

QToolTip {
    background-color: %(dialog)s;
    color: %(text)s;
    border: 1px solid %(border_strong)s;
    padding: 4px;
}
""" % dict(PALETTE, gradient=GRADIENT, gradient_hover=GRADIENT_HOVER)
