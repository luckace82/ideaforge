"""Colours and the application style sheet."""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from ..core.config import asset

BG = "#16181b"
SIDE = "#121416"
SURFACE = "#1e2124"
RAISED = "#282c30"
BORDER = "#33383d"
TEXT = "#eceae5"
MUTED = "#a3a7ad"
ACCENT = "#f0a63c"
ACCENT_HOVER = "#f7b859"
ON_ACCENT = "#1b1408"
GOOD = "#7cc49a"
BAD = "#f08a7b"

QSS = f"""
* {{ font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog, QStackedWidget, QScrollArea, #page {{ background: {BG}; border: none; }}
#sidebar {{ background: {SIDE}; border-right: 1px solid {BORDER}; }}
#brand {{ font-size: 18px; font-weight: 700; padding: 4px 10px 14px 10px; }}
#sidebar QPushButton {{ text-align: left; padding: 9px 12px; border: none; border-radius: 6px;
    background: transparent; color: {MUTED}; }}
#sidebar QPushButton:hover {{ background: {SURFACE}; color: {TEXT}; }}
#sidebar QPushButton:checked {{ background: {RAISED}; color: {TEXT}; font-weight: 600; }}
#sidebar QPushButton:focus {{ border: 1px solid {ACCENT}; }}

QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 24px; font-weight: 700; }}
QLabel[role="section"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="name"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="small"] {{ color: {MUTED}; font-size: 13px; }}
QLabel[role="good"] {{ color: {GOOD}; }}
QLabel[role="bad"] {{ color: {BAD}; }}
QLabel[role="score"] {{ font-size: 15px; font-weight: 700; color: {ACCENT}; }}
QLabel[role="bigscore"] {{ font-size: 34px; font-weight: 700; color: {ACCENT}; }}

#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
#banner {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 8px; }}
#banner[kind="error"] {{ border-color: {BAD}; }}
#banner[kind="success"] {{ border-color: {GOOD}; }}
#jobbar {{ background: {SIDE}; border-top: 1px solid {BORDER}; }}

QPushButton {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {MUTED}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #6d7176; background: {SURFACE}; border-color: {BORDER}; }}
QPushButton[kind="primary"] {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[kind="primary"]:focus {{ border: 1px solid {TEXT}; }}
QPushButton[kind="primary"]:disabled {{ background: {RAISED}; border-color: {BORDER}; color: #8a8e93; }}
QPushButton[kind="link"] {{ background: transparent; border: none; border-bottom: 1px solid transparent;
    border-radius: 0; color: {ACCENT}; padding: 4px 0; }}
QPushButton[kind="link"]:hover {{ color: {ACCENT_HOVER}; }}
QPushButton[kind="link"]:focus {{ border-color: {ACCENT}; }}
QPushButton[kind="title"] {{ background: transparent; border: none; border-bottom: 1px solid transparent;
    border-radius: 0; padding: 2px 0;
    font-size: 15px; font-weight: 600; text-align: left; }}
QPushButton[kind="title"]:hover {{ color: {ACCENT}; }}
QPushButton[kind="title"]:focus {{ border-color: {ACCENT}; }}
QPushButton[kind="danger"] {{ color: {BAD}; }}
QPushButton[kind="chip"] {{ border-radius: 15px; padding: 5px 13px; background: {SURFACE}; color: {MUTED}; }}
QPushButton[kind="chip"]:checked {{ background: #3a2f1b; border-color: {ACCENT}; color: {TEXT}; }}

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 9px;
    selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus
    {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {BORDER}; selection-background-color: {RAISED};
    selection-color: {TEXT}; outline: none; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url(@down.svg); width: 12px; height: 12px; }}
QAbstractSpinBox {{ padding-right: 24px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
    background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin-top: 3px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 3px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {BORDER}; }}
QAbstractSpinBox::up-arrow {{ image: url(@up.svg); width: 11px; height: 11px; }}
QAbstractSpinBox::down-arrow {{ image: url(@down.svg); width: 11px; height: 11px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #6d7278; border-radius: 4px; background: {SURFACE}; }}
QCheckBox::indicator:hover {{ border-color: {TEXT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(@check.svg); }}
QCheckBox:focus {{ color: {ACCENT}; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 14px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:hover, QTabBar::tab:focus {{ color: {TEXT}; }}

QProgressBar {{ background: {RAISED}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: #4a5057; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, SURFACE),
        (QPalette.ColorRole.AlternateBase, RAISED), (QPalette.ColorRole.Button, RAISED),
        (QPalette.ColorRole.WindowText, TEXT), (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.PlaceholderText, "#82868c"),
        (QPalette.ColorRole.Highlight, ACCENT), (QPalette.ColorRole.HighlightedText, ON_ACCENT),
        (QPalette.ColorRole.Link, ACCENT)):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(QSS.replace("url(@", f"url({asset('ui').as_posix()}/"))
