"""Tema oscuro de toda la aplicación."""

STYLE = """
* {
    font-family: "Segoe UI";
}

QMainWindow, QWidget#central, QDialog {
    background-color: #111318;
    color: #F1F1F1;
}

QTableWidget {
    background-color: #1B1F28;
    alternate-background-color: #1F2430;
    color: #E6E8EC;
    border: 1px solid #2A2F3A;
    border-radius: 8px;
    gridline-color: #2A2F3A;
    selection-background-color: #49321F;
    selection-color: #FFB15D;
}

QHeaderView::section {
    background-color: #191C23;
    color: #9298A5;
    border: none;
    border-bottom: 1px solid #2A2F3A;
    padding: 6px;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #2A2F3A;
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #F28C28;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #F28C28;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QFrame#sidebar {
    background-color: #191C23;
    border-right: 1px solid #292D36;
}

QLabel {
    color: #F1F1F1;
}

QLabel#brand {
    color: #F28C28;
    font-size: 23px;
    font-weight: 800;
}

QLabel#tip {
    background-color: #1E2A3A;
    border: 1px solid #2F4460;
    border-radius: 8px;
    padding: 8px 10px;
    color: #C9D6E8;
}
QLabel#muted {
    color: #9298A5;
    font-size: 12px;
}

QLabel#page_title {
    font-size: 27px;
    font-weight: bold;
}

QLabel#card_value {
    font-size: 27px;
    font-weight: bold;
    color: #F28C28;
}

QFrame#card {
    background-color: #1B1F28;
    border: 1px solid #2A2F3A;
    border-radius: 12px;
}

QPushButton#nav {
    background-color: transparent;
    color: #B9BEC9;
    border: none;
    text-align: left;
    padding: 12px;
    border-radius: 7px;
    font-size: 13px;
}

QPushButton#nav:hover {
    background-color: #292D36;
    color: white;
}

QPushButton#nav:checked {
    background-color: #3B2B1E;
    color: #F28C28;
    font-weight: bold;
}

QPushButton#primary {
    background-color: #F28C28;
    color: #171717;
    border: none;
    border-radius: 7px;
    padding: 11px 17px;
    font-weight: bold;
}

QPushButton#primary:hover {
    background-color: #FFAA4D;
}

QPushButton#secondary {
    background-color: #292D36;
    color: white;
    border: 1px solid #383E49;
    border-radius: 7px;
    padding: 10px 15px;
}

QPushButton#secondary:hover {
    background-color: #383E49;
}

QListWidget {
    background-color: #1B1F28;
    border: 1px solid #2A2F3A;
    border-radius: 10px;
    padding: 8px;
}

QListWidget::item {
    padding: 12px;
    border-bottom: 1px solid #303540;
}

QListWidget::item:selected {
    background-color: #49321F;
    color: #FFB15D;
    border-radius: 5px;
}

QCheckBox {
    color: #F1F1F1;
}

QStatusBar {
    background-color: #191C23;
    color: #F1F1F1;
    border-top: 1px solid #292D36;
}

QLabel#section_title {
    font-size: 16px;
    font-weight: bold;
}

QStackedWidget, QStackedWidget > QWidget, QScrollArea,
QScrollArea > QWidget > QWidget {
    background-color: #111318;
}

QListWidget {
    color: #E6E8EC;
    outline: none;
}

QListWidget::item:hover {
    background-color: #232833;
}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #20242D;
    color: #F1F1F1;
    border: 1px solid #383E49;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #F28C28;
    selection-color: #171717;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #F28C28;
}

QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: #6B7180;
}

QComboBox QAbstractItemView {
    background-color: #20242D;
    color: #F1F1F1;
    selection-background-color: #49321F;
    selection-color: #FFB15D;
    border: 1px solid #383E49;
}

QPushButton:disabled, QPushButton#secondary:disabled,
QPushButton#primary:disabled {
    background-color: #1F232B;
    color: #5D6370;
    border: 1px solid #2A2F3A;
}

QPushButton#link {
    background: transparent;
    color: #F28C28;
    border: none;
    padding: 2px 4px;
}

QPushButton#link:hover {
    color: #FFAA4D;
    text-decoration: underline;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #4A505C;
    border-radius: 4px;
    background-color: #20242D;
}

QCheckBox::indicator:checked {
    background-color: #F28C28;
    border: 1px solid #F28C28;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #2A2F3A;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #F28C28;
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
}

QSlider::sub-page:horizontal {
    background: #F28C28;
    border-radius: 2px;
}

QScrollBar:vertical {
    background: #111318;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #2E333E;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar:horizontal {
    background: #111318;
    height: 10px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #2E333E;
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
    background-color: #20242D;
    color: #F1F1F1;
    border: 1px solid #383E49;
}
"""
