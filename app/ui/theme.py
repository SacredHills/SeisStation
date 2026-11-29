"""Dark scientific instrument theme."""
from __future__ import annotations

BG, PANEL, FIELD, BORDER = "#11141b", "#181d27", "#0e1218", "#2a3140"
TEXT, DIM = "#e5e9f0", "#9aa4b8"
OK, WARN, BAD = "#34d399", "#fbbf24", "#f87171"


def stylesheet(accent: str, secondary: str, font_size: int) -> str:
    return f"""
* {{ font-size: {font_size}pt; }}
QWidget {{ background: {BG}; color: {TEXT}; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; }}
#header, #sidebar, QGroupBox, #panel {{ background: {PANEL}; }}
#header {{ border-bottom: 1px solid {BORDER}; }}
#header QLabel {{ background: transparent; }}
#title {{ font-size: {font_size + 5}pt; font-weight: 700; letter-spacing: 3px; }}
#dim {{ color: {DIM}; }}
#latest {{ font-size: {font_size + 11}pt; font-weight: 700; color: #fde047; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #6b7690; border-radius: 3px; background: {FIELD}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: #cfe0ff; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 6px; margin-top: 14px; padding: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {secondary}; }}
QGroupBox QLabel, QGroupBox QCheckBox {{ background: transparent; }}
QPushButton, QToolButton {{ background: #222a39; border: 1px solid {BORDER}; border-radius: 5px; padding: 5px 12px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {accent}; }}
QPushButton:checked, QToolButton:checked {{ background: {accent}; border-color: {accent}; color: white; }}
QPushButton:disabled {{ color: #5b6478; }}
QPushButton#primary {{ background: {accent}; border-color: {accent}; color: white; }}
QLineEdit, QComboBox, QPlainTextEdit, QTextBrowser {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 4px; padding: 3px 6px;
    selection-background-color: {accent}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {FIELD}; selection-background-color: {accent}; }}
QListWidget {{ background: {PANEL}; border: none; outline: 0; }}
QListWidget::item {{ padding: 10px 14px; }}
QListWidget::item:selected {{ background: {accent}; color: white; }}
QTableWidget {{ background: {FIELD}; gridline-color: {BORDER}; border: 1px solid {BORDER};
    selection-background-color: {accent}; alternate-background-color: #141923; }}
QHeaderView::section {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding: 5px; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; }}
QTabBar::tab {{ background: {PANEL}; padding: 6px 14px; border: 1px solid {BORDER}; border-bottom: none; }}
QTabBar::tab:selected {{ background: {accent}; color: white; }}
QSplitter::handle {{ background: {BORDER}; }}
QScrollBar:vertical {{ background: {BG}; width: 12px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
#banner {{ background: #7c4a03; color: #fff4d6; font-weight: 700; padding: 5px; }}
#alertbanner {{ background: #7f1d1d; color: #ffe4e4; font-weight: 700; }}
#alertbanner QLabel {{ background: transparent; }}
"""


def palette(accent: str):
    """Fusion colours for the widgets the style sheet leaves native (spin boxes, check marks)."""
    from PySide6.QtGui import QColor, QPalette
    result = QPalette()
    roles = QPalette.ColorRole
    for role, color in ((roles.Window, BG), (roles.WindowText, TEXT), (roles.Base, FIELD),
                        (roles.AlternateBase, PANEL), (roles.Text, TEXT), (roles.Button, "#2b3446"),
                        (roles.ButtonText, TEXT), (roles.Highlight, accent), (roles.HighlightedText, "#ffffff"),
                        (roles.ToolTipBase, PANEL), (roles.ToolTipText, TEXT), (roles.PlaceholderText, DIM),
                        (roles.Link, "#7fb0ff"), (roles.Light, "#4a5670"), (roles.Mid, BORDER),
                        (roles.Dark, "#0a0c11")):
        result.setColor(role, QColor(color))
    result.setColor(QPalette.ColorGroup.Disabled, roles.Text, QColor("#5b6478"))
    result.setColor(QPalette.ColorGroup.Disabled, roles.ButtonText, QColor("#5b6478"))
    return result
