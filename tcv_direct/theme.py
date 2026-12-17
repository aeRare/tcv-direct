"""Medianoche palette for the Qt desktop client only."""

from PySide6 import QtGui

COLORS = {
    "Window": "#161d2c",
    "WindowText": "#f0f4ff",
    "Base": "#202b3d",
    "AlternateBase": "#26334a",
    "Text": "#f0f4ff",
    "Button": "#253148",
    "ButtonText": "#f0f4ff",
    "Highlight": "#b3c8ff",
    "HighlightedText": "#14223b",
    "PlaceholderText": "#b4bfd4",
    "ToolTipBase": "#202b3d",
    "ToolTipText": "#f0f4ff",
    "Link": "#b3c8ff",
}

STYLE = """
QGroupBox { border: 1px solid #44516a; border-radius: 8px; margin-top: 10px; padding: 8px 8px 5px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
QLabel#subtitle, QLabel#scanSummary { color: #b4bfd4; }
QLabel#errorMessage, QPlainTextEdit#errorMessage { color: #ffb4b8; font-weight: bold; }
QPushButton { padding: 4px 9px; border: 1px solid #566783; border-radius: 6px; }
QPushButton:hover { background: #34435b; }
QPushButton:focus { border: 2px solid #b3c8ff; padding: 3px 8px; }
QPushButton#primary { background: #b3c8ff; color: #14223b; font-weight: bold; }
QPushButton#primary:hover { background: #ccd9ff; }
QPushButton#primary:focus { border-color: #ffffff; }
QPushButton:disabled, QPushButton#primary:disabled { background: #26334a; color: #a4afc3; border-color: #44516a; }
QStatusBar { background: #202b3d; color: #afe6c4; }
"""


def apply_medianoche(app):
    app.setStyle("Fusion")
    font = app.font()
    if font.pointSizeF() > 9:
        font.setPointSizeF(max(9, font.pointSizeF() - 2))
        app.setFont(font)
    palette = QtGui.QPalette()
    for role, color in COLORS.items():
        palette.setColor(getattr(QtGui.QPalette.ColorRole, role), QtGui.QColor(color))
    for role in ("WindowText", "Text", "ButtonText"):
        palette.setColor(
            QtGui.QPalette.ColorGroup.Disabled,
            getattr(QtGui.QPalette.ColorRole, role),
            QtGui.QColor("#a4afc3"),
        )
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
