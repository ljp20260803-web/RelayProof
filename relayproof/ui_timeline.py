"""Timeline components for locally confirmed context and public model output."""

import math
import re

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextOption
from PyQt5.QtWidgets import QLabel, QSizePolicy, QTextBrowser

from .ui_sessions import bubbles, recent
from .ui_theme import box, button, frame, label


class Answer(QTextBrowser):
    """Render Markdown without opening links, images, HTML or nested scroll areas."""

    def __init__(self):
        super().__init__()
        self.setObjectName("answer")
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(self.fit)
        self.source = None

    def loadResource(self, kind, url):
        return None

    def wheelEvent(self, event):
        event.ignore()

    def fit(self, size):
        self.setFixedHeight(max(22, math.ceil(size.height()) + 2))

    def render(self, source):
        if self.source == source:
            return
        self.source = source
        self.document().setMarkdown(source, QTextDocument.MarkdownNoHTML)
        self.style_code()
        self.fit(self.document().size())

    def style_code(self):
        # Some Linux Qt themes map the Markdown fixed font to the regular UI font.
        doc = self.document()
        block = doc.begin()
        spans = []
        while block.isValid():
            fenced = block.blockFormat().hasProperty(QTextFormat.BlockCodeFence)
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                if fenced or fragment.charFormat().hasProperty(QTextFormat.FontFamily):
                    spans.append((fragment.position(), fragment.length()))
                it += 1
            block = block.next()
        code = QTextCharFormat()
        code.setFontFamily("DejaVu Sans Mono")
        code.setBackground(QColor(120, 132, 160, 45))
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        for start, length in spans:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.KeepAnchor)
            cursor.mergeCharFormat(code)
        cursor.endEditBlock()


class TaskTitle(QLabel):
    def __init__(self, task):
        super().__init__()
        self.setObjectName("title")
        self.setTextFormat(Qt.PlainText)
        self.setToolTip(task)
        self.full = " ".join(task.split())
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(self.full)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(1, event.size().width() - 5)
        fm = self.fontMetrics()
        first = fm.elidedText(self.full, Qt.ElideRight, width)
        if first == self.full:
            self.setText(first)
            return
        first = first.removesuffix("…")
        self.setText(first + "\n" + fm.elidedText(self.full[len(first) :], Qt.ElideRight, width))


def add_context(layout, memory, source):
    """Use the accepted text only, including any deletions made in the editor."""
    card = frame("response")
    inner = box(card, margin=12)
    row = box(horizontal=True)
    row.addWidget(label("接力前情 · 来自 " + (source or "RelayProof"), "strong"), 1)
    inner.addLayout(row)
    parts = re.split(r"(?m)^【(用户|助手|最初目标|最近进展)】", memory)
    messages = []
    for role, body in zip(parts[1::2], parts[2::2]):
        if body.strip():
            messages.append(("用户" if role == "最初目标" else role, body.strip()))
    if not messages:
        messages = [("已确认内容", memory)]
    preview = bubbles(recent(messages, 2), muted=True)
    full = label(memory, "muted", True)
    full.setTextInteractionFlags(Qt.TextSelectableByMouse)
    full.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    full.hide()
    inner.addWidget(preview)
    inner.addWidget(full)

    def toggle():
        expand = full.isHidden()
        preview.setVisible(not expand)
        full.setVisible(expand)
        control.setText("收起前情" if expand else "展开全部")

    control = button("展开全部", toggle, "link")
    row.addWidget(control)
    layout.addWidget(card)
    layout.addWidget(label("—— 以下为 RelayProof 接力新进展 ——", "muted"), 0, Qt.AlignCenter)
