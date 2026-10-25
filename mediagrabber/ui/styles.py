"""Estilo visual da aplicação."""

STYLESHEET = """
QMainWindow, QWidget { font-size: 10pt; }
QGroupBox {
    font-weight: 600; border: 1px solid palette(mid); border-radius: 6px;
    margin-top: 10px; padding: 8px 6px 6px 6px;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QPushButton {
    padding: 5px 12px; border-radius: 4px; border: 1px solid palette(mid); background-color: palette(button);
}
QPushButton:hover { background-color: palette(light); }
QPushButton:pressed, QPushButton:checked { background-color: palette(midlight); }
QPushButton:disabled { color: palette(placeholder-text); }
QSpinBox, QDoubleSpinBox { max-width: 140px; }
QPushButton#primary {
    background-color: #1565c0; color: white; font-weight: 600; border: 1px solid #0d47a1;
}
QPushButton#primary:hover { background-color: #1976d2; }
QPushButton#primary:disabled { background-color: #90a4ae; border-color: #78909c; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox { padding: 4px; }
QTableView { gridline-color: palette(midlight); selection-background-color: #bbdefb; selection-color: black; }
QLabel#hint { color: palette(placeholder-text); }
QLabel#info { padding: 4px; }
QLabel#error { color: #c62828; }
"""
