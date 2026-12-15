"""Shared Qt palette, controls and vector glyphs."""

from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

PALETTE = {
    "frame": ("#F4F4F6", "#090A0D"),
    "paper": ("#FFFFFF", "#111216"),
    "soft": ("#F7F7F9", "#17191F"),
    "hover": ("#EDEDF0", "#1F222A"),
    "active": ("#E6E6EB", "#272B35"),
    "line": ("#EBECEF", "#24262E"),
    "border": ("#DCDDE2", "#353842"),
    "ink": ("#0F1115", "#F4F5F7"),
    "body": ("#454954", "#B4B8C4"),
    "muted": ("#747986", "#959BAD"),
    "cta": ("#111318", "#F4F5F7"),
    "inverse": ("#FFFFFF", "#0B0C0F"),
    "ok": ("#0F7648", "#4ADE80"),
    "okbg": ("#EEFAF4", "#123126"),
    "warn": ("#9A5508", "#FBBF24"),
    "warnbg": ("#FEF8EB", "#342812"),
    "err": ("#BE123C", "#FB7185"),
    "errbg": ("#FFF1F3", "#381B26"),
}
DOT = dict(
    sta1n="#6366F1",
    openai="#10B981",
    aliyun="#F59E0B",
    deepseek="#2563EB",
)
PATHS = {
    "moon": "M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z",
    "sun": "M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
    "arrow": "M4 12h16m-7-7 7 7-7 7",
    "plus": "M5 12h14M12 5v14",
    "close": "M6 6l12 12M6 18 18 6",
    "folder": "M3 5h7l2 3h9v11H3z",
    "bookmark": "M6 4h12v17l-6-4-6 4z",
    "search": "M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 5 6",
    "shield": "M12 22S4 18 4 11V5l8-3 8 3v6c0 7-8 11-8 11Z",
    "check": "m5 12 4 4L19 6",
    "play": "M7 5v14l12-7z",
    "time": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2",
    "report": "M5 3h10l4 4v14H5ZM9 12h6m-6 4h6",
    "down": "m6 9 6 6 6-6",
    "file": "M5 3h10l4 4v14H5ZM14 3v5h5",
    "logo": "M5 12h14m-6-6 6 6-6 6M6 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
}


def icon(key, color):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[key]}" stroke="{color}" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    image = QPixmap(40, 40)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(image)


def box(parent=None, horizontal=False, spacing=8, margin=0):
    layout = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    layout.setContentsMargins(*((margin,) * 4 if isinstance(margin, int) else margin))
    layout.setSpacing(spacing)
    return layout


def frame(name):
    widget = QFrame()
    widget.setObjectName(name)
    return widget


def label(text, name="body", wrap=False):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text, callback=None, name="pill", glyph=None):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    if callback:
        widget.clicked.connect(lambda: callback())
    if glyph:
        widget.setProperty("glyph", glyph)
        widget.setIconSize(QSize(15, 15))
    return widget


def style_as(widget, name):
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def shadow(widget, dark, blur=24, offset=6, alpha=16):
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, offset)
    effect.setColor(QColor(0, 0, 0, alpha * 3 if dark else alpha))
    widget.setGraphicsEffect(effect)


def refresh_icons(parent, dark):
    colors = {"primary": "inverse", "logo": "inverse", "warn": "warn", "danger": "err"}
    buttons = [parent] if isinstance(parent, QPushButton) else parent.findChildren(QPushButton)
    for item in buttons:
        key = item.property("glyph")
        if key:
            color = colors.get(item.objectName(), "body")
            item.setIcon(icon(key, PALETTE[color][dark]))


def font_family(choices):
    available = set(QFontDatabase().families())
    return next((font for font in choices if font in available), "Sans Serif")


def stylesheet(dark):
    colors = {k: v[dark] for k, v in PALETTE.items()}
    colors["font"] = font_family(
        ["Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "WenQuanYi Micro Hei"]
    )
    colors["mono"] = font_family(["JetBrains Mono", "DejaVu Sans Mono", "Consolas"])
    return (
        """
    QWidget {font: 13px "%(font)s";color:%(body)s;background:transparent;selection-background-color:%(active)s;selection-color:%(ink)s;}
    QWidget#frame {background:%(frame)s;}
    QFrame#canvas,QFrame#modal,QFrame#composer {background:%(paper)s;border:1px solid %(line)s;border-radius:16px;}
    QFrame#modal,QFrame#composer {border-radius:20px;border-color:%(border)s;}
    QFrame#composer[focused="true"] {border-color:%(ink)s;}
    #line {background:%(line)s;max-height:1px;min-height:1px;}
    QLabel#hero {font-size:34px;font-weight:600;color:%(ink)s;}
    QLabel#title {font-size:21px;font-weight:600;color:%(ink)s;}
    QLabel#brand {font-size:16px;font-weight:600;color:%(ink)s;}
    QLabel#strong {font-size:13px;font-weight:600;color:%(ink)s;}
    QLabel#muted,QLabel#hint {color:%(muted)s;font-size:12px;}
    QLabel#hint {font-size:14px;}
    QLabel#mono,QPlainTextEdit#diff {font:12px "%(mono)s";}
    QLabel#copy {font-size:14px;}
    QPushButton {color:%(body)s;font-size:12px;background:%(soft)s;border-radius:15px;padding:0 12px;min-height:30px;border:none;}
    QPushButton:hover {background:%(hover)s;color:%(ink)s;}
    QPushButton:pressed {background:%(active)s;}
    QPushButton#primary,QPushButton#logo,QLabel#current {background:%(cta)s;color:%(inverse)s;border-radius:18px;min-height:36px;padding:0 19px;font-weight:600;font-size:13px;}
    QPushButton#primary:hover {background:%(body)s;}
    QPushButton#logo {border-radius:8px;min-height:28px;padding:0;}
    QPushButton#outline,QPushButton#new,QPushButton#api {background:%(paper)s;border:1px solid %(border)s;}
    QPushButton#new,QPushButton#api {border-radius:11px;text-align:left;padding:0 12px;font-size:13px;border-color:%(line)s;}
    QPushButton#side,QPushButton#link {background:transparent;border-radius:9px;text-align:left;padding:0 9px;font-size:13px;min-height:35px;}
    QPushButton#link {color:%(muted)s;font-size:12px;min-height:26px;padding:0 5px;text-align:center;}
    QPushButton#side:hover,QPushButton#link:hover,QPushButton#outline:hover,QPushButton#new:hover,QPushButton#api:hover {background:%(hover)s;color:%(ink)s;}
    QPushButton#side:checked {background:%(paper)s;color:%(ink)s;font-weight:600;}
    QPushButton#node,QFrame#card {border-radius:13px;background:%(soft)s;border:1px solid transparent;}
    QPushButton#node {min-height:102px;max-height:102px;padding:0;}
    QPushButton#api {min-height:88px;max-height:88px;padding:0;}
    QPushButton#link[scope="true"] {text-align:left;padding-left:28px;min-height:42px;}
    QPushButton#new {min-height:36px;}
    QPushButton#side[choice="true"],QPushButton#warn[choice="true"] {min-height:69px;padding:0;}
    QFrame#segment {background:%(soft)s;border-radius:18px;}
    QPushButton#segment {background:transparent;color:%(muted)s;padding:0 17px;}
    QPushButton#segment:hover {color:%(ink)s;background:%(hover)s;}
    QPushButton#segment:checked {background:%(cta)s;color:%(inverse)s;font-weight:600;}
    QPushButton#node:hover {background:%(paper)s;border-color:%(border)s;}
    QPushButton#node:pressed {background:%(active)s;}
    QPushButton:disabled,QPushButton#primary:disabled,QPushButton#outline:disabled,QPushButton#side:disabled,QPushButton#link:disabled {color:%(muted)s;background:%(soft)s;border-color:%(line)s;}
    QLabel#badge,QLabel#pending,QLabel#ok,QLabel#warn,QLabel#err,QLabel#current {padding:2px 10px;border-radius:12px;min-height:20px;font-size:12px;}
    QLabel#badge,QLabel#ok,QLabel#err,QLabel#current,QLabel#pending {max-height:21px;}
    QLabel#badge {background:%(soft)s;color:%(muted)s;}
    QLabel#pending {background:%(paper)s;color:%(muted)s;}
    QLabel#ok,QFrame#passed {background:%(okbg)s;color:%(ok)s;}
    QLabel#warn,QPushButton#warn,QFrame#change {background:%(warnbg)s;color:%(warn)s;}
    QLabel#err,QPushButton#danger,QFrame#failed {background:%(errbg)s;color:%(err)s;}
    QPushButton#danger {border:1px solid %(err)s;background:transparent;}
    QPushButton#danger:hover {background:%(errbg)s;}
    QFrame#passed,QFrame#change,QFrame#failed,QFrame#approval {border-radius:13px;}
    QFrame#approval {border:1px solid %(warn)s;background:%(paper)s;}
    QLineEdit,QComboBox,QSpinBox,QPlainTextEdit,QListWidget {background:%(soft)s;padding:7px 10px;border-radius:9px;border:1px solid %(line)s;}
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QPlainTextEdit:focus {background:%(paper)s;border-color:%(ink)s;}
    QCheckBox::indicator {width:13px;height:13px;border:1px solid %(muted)s;border-radius:4px;background:%(paper)s;}
    QCheckBox::indicator:checked {background:%(cta)s;border:2px solid %(border)s;width:11px;height:11px;}
    QFrame#question {background:%(active)s;border-radius:12px;}
    QFrame#response {background:%(soft)s;border:1px solid %(line)s;border-radius:12px;}
    QPlainTextEdit#followup {font-size:15px;background:transparent;padding:2px 6px;border:none;}
    QTextBrowser#answer {font-size:14px;background:transparent;border:none;padding:0;}
    QPlainTextEdit#task {font-size:15px;background:transparent;padding:0;border:none;}
    QComboBox::drop-down {border:none;width:22px;}
    QComboBox QAbstractItemView,QMenu {background:%(paper)s;color:%(ink)s;border:1px solid %(line)s;outline:none;}
    QListWidget::item,QMenu::item {padding:7px;border-radius:6px;}
    QListWidget::item:selected,QMenu::item:selected {background:%(active)s;color:%(ink)s;}
    QScrollArea,QScrollArea>QWidget>QWidget {border:none;background:transparent;}
    QScrollBar:vertical {width:7px;background:transparent;}
    QScrollBar::handle:vertical {background:%(border)s;min-height:20px;border-radius:3px;}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
    QToolTip {background:%(paper)s;color:%(ink)s;border:1px solid %(border)s;padding:5px;}
    """
        % colors
    )
