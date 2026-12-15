"""Local-only session picker. Reading a transcript requires an explicit selection."""

import threading
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from .sessions import display_entry, format_handoff, load_conversation
from .ui_theme import box, button, frame, label
from .workflow import Halt

SOURCES = {"antigravity": "反重力", "codex": "Codex", "relayproof": "RelayProof", "": "全部"}
CAPS = (2000, 4000, 8000)


def recent(messages, count):
    starts = [i for i, (role, _) in enumerate(messages) if role == "用户"]
    return messages[starts[-count] :] if len(starts) > count else messages


def bubbles(messages, muted=False):
    page = QWidget()
    stack = box(page, spacing=8, margin=(0, 0, 8, 0))
    stack.setAlignment(Qt.AlignTop)
    for role, text in messages:
        user = role == "用户"
        row = box(horizontal=True, margin=(36, 0, 0, 0) if user else (0, 0, 36, 0))
        card = frame("question" if user else "response")
        inner = box(card, spacing=3, margin=(12, 8, 12, 10))
        inner.addWidget(label(role, "muted" if muted else "strong"))
        body = label(text, "muted" if muted else "body", True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        inner.addWidget(body)
        row.addWidget(card)
        stack.addLayout(row)
    return page


def local_directory(folder):
    try:
        path = Path(folder)
        if path.is_absolute() and path.is_dir():
            return path
    except (OSError, ValueError, TypeError):
        pass
    return None


def read_selected(entry, output):
    try:
        output.put(load_conversation(entry))
    except Halt as exc:
        output.put(str(exc))


class SessionPicker(QWidget):
    def __init__(self, dialog, entries, source):
        super().__init__(dialog)
        self.dialog = dialog
        self.entries = list(entries)
        self.buttons = {}
        self.selection = None
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.receive)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.load)
        dialog.finished.connect(self.stop)

        panels = box(self, horizontal=True, spacing=18)
        left = box(spacing=9)
        panels.addLayout(left, 36)
        self.search = QLineEdit()
        self.search.setPlaceholderText("输入任务名称或曾用名")
        self.search.setClearButtonEnabled(True)
        left.addWidget(self.search)
        filters = box(horizontal=True, spacing=2)
        for key, name in SOURCES.items():
            btn = button(name, lambda k=key: self.filter(k), "segment")
            btn.setStyleSheet("QPushButton#segment {padding:0 7px;}")
            btn.setCheckable(True)
            self.buttons[key] = btn
            filters.addWidget(btn)
        left.addLayout(filters)
        self.results = QListWidget()
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setTextElideMode(Qt.ElideRight)
        self.results.setStyleSheet("QListWidget {padding:4px;}")
        left.addWidget(self.results, 1)
        self.branches = QCheckBox("显示反重力分支")
        self.branches.setToolTip("单独预览分支，不合并其他对话。")
        left.addWidget(self.branches)

        right = box(spacing=9)
        panels.addLayout(right, 64)
        self.project = label("", "strong")
        self.project.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right.addWidget(self.project)
        self.link = QComboBox()
        self.link.setObjectName("projectLink")
        self.link.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.link.addItem("按项目名关联  ▾    未选择时仅带入对话", None)
        self.link.setMaxVisibleItems(10)
        folders = {e.folder for e in entries if e.folder}
        for path in sorted(filter(None, map(local_directory, folders)), key=lambda p: p.name.casefold()):
            self.link.addItem(f"{path.name}  ·  {path.parent}", str(path))
        self.link.currentIndexChanged.connect(self.associate)
        right.addWidget(self.link)
        bar = box(horizontal=True)
        self.info = label("", "muted")
        bar.addWidget(self.info, 1)
        self.limit = QComboBox()
        self.limit.addItems([f"{n:,} 字  ▾" for n in CAPS])
        self.limit.setCurrentIndex(1)
        bar.addWidget(self.limit)
        self.edit = button("编辑上下文", self.toggle, "outline")
        bar.addWidget(self.edit)
        right.addLayout(bar)
        self.pages = QStackedWidget()
        self.hint = label("", "hint", True)
        self.hint.setAlignment(Qt.AlignCenter)
        self.view = QScrollArea()
        self.view.setWidgetResizable(True)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor = QPlainTextEdit()
        for page in (self.hint, self.view, self.editor):
            self.pages.addWidget(page)
        right.addWidget(self.pages, 1)
        self.status = label("", "muted", True)
        right.addWidget(self.status)
        self.directory = button("仅带入目录", lambda: self.choose(False), "outline")
        dialog.body.addWidget(self, 1)
        self.team = button("带入多模型协作", lambda: self.choose(True, team=True), "outline")
        self.team.setDisabled(True)
        dialog.actions("打开对话  →", lambda: self.choose(True), [self.directory, self.team])
        self.results.itemDoubleClicked.connect(self.open_selected)
        self.search.textChanged.connect(self.refresh)
        self.branches.toggled.connect(self.refresh)
        self.results.currentRowChanged.connect(self.select)
        self.limit.currentIndexChanged.connect(self.recut)
        self.editor.textChanged.connect(self.changed)
        self.filter(source)
        self.search.setFocus()

    def open_selected(self, item):
        if self.dialog.submit_btn.isEnabled():
            self.dialog.submit_btn.click()
        elif self.selection and self.selection.has_log is not False:
            self.open_after_load = True

    def filter(self, key):
        self.source = key
        for kind, btn in self.buttons.items():
            btn.setChecked(kind == key)
        self.branches.setVisible(key in ("", "antigravity"))
        self.refresh()

    def refresh(self):
        query = self.search.text().casefold().strip()
        self.results.blockSignals(True)
        self.results.clear()
        for kind, name in SOURCES.items():
            if not kind or (self.source and kind != self.source):
                continue
            heading = False
            for entry in self.entries:
                if entry.kind != kind or (entry.branch and not self.branches.isChecked()):
                    continue
                if query not in f"{entry.title} {entry.folder} {entry.aliases}".casefold():
                    continue
                if not self.source and not heading:
                    group = QListWidgetItem(name + " 任务", self.results)
                    group.setFlags(Qt.NoItemFlags)
                    heading = True
                item = QListWidgetItem(self.results)
                self.describe(item, entry)
        self.results.setCurrentRow(-1)
        self.results.blockSignals(False)
        self.select(-1)

    def describe(self, item, entry):
        try:
            date = datetime.fromtimestamp(entry.updated_at).strftime("%m-%d %H:%M") if entry.updated_at else "未知时间"
        except (OSError, ValueError, OverflowError):
            date = "未知时间"
        path = Path(entry.folder).name or entry.folder or "无项目目录"
        status = " · 无正文" if entry.has_log is False else ""
        item.setText(f"{entry.title}\n{entry.source}  ·  {date}{status}\n{path}")
        item.setToolTip(entry.title + "\n" + entry.folder)
        item.setData(Qt.UserRole, entry)

    def stop(self):
        self.poll.stop()
        self.delay.stop()
        self.output = None

    def select(self, row):
        self.stop()
        self.open_after_load = False
        self.team.setDisabled(True)
        self.dialog.error.hide()
        self.selection = entry = self.results.item(row).data(Qt.UserRole) if row >= 0 else None
        self.messages = []
        self.rounds = 0
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.blockSignals(False)
        self.edited = False
        self.pages.setCurrentWidget(self.hint)
        old = self.view.takeWidget()
        if old:
            old.deleteLater()
        self.edit.setText("编辑上下文")
        self.edit.setDisabled(True)
        self.limit.setDisabled(True)
        self.link.hide()
        self.link.blockSignals(True)
        self.link.setCurrentIndex(0)
        self.link.blockSignals(False)
        self.directory.setDisabled(True)
        self.dialog.submit_btn.setDisabled(True)
        self.info.setText("本地预览")
        self.status.setText("点选后仅在本机读取。运行前确认发送范围，不写回原对话。")
        self.project.setText("按名称选择任务")
        self.project.setToolTip("")
        if not entry:
            self.hint.setText("选择左侧任务，预览最近 12 轮对话" if self.results.count() else "没有匹配的任务")
            return
        self.root = local_directory(entry.folder)
        self.link.setVisible(not self.root and self.link.count() > 1)
        self.directory.setEnabled(bool(self.root))
        path = entry.folder if self.root else "未找到原项目目录"
        self.project.setText(self.project.fontMetrics().elidedText(path, Qt.ElideMiddle, 470))
        self.project.setToolTip(entry.folder)
        if entry.has_log is False:
            self.hint.setText("本机缺少对话正文。" + ("可仅带入目录。" if self.root else "无法接续这条对话。"))
            return
        self.hint.setText("正在读取本地对话…")
        self.delay.start(65)

    def associate(self):
        self.root = local_directory(self.link.currentData())
        self.directory.setEnabled(bool(self.root))
        self.update_count()
        self.project.setText(f"本次关联 · {self.root.name}" if self.root else "原目录不可用 · 可仅接力对话")
        self.project.setToolTip(str(self.root or ""))

    def load(self):
        self.output = Queue()
        threading.Thread(target=read_selected, args=(self.selection, self.output), daemon=True).start()
        self.poll.start(25)

    def receive(self):
        try:
            result = self.output.get_nowait()
        except Empty:
            return
        self.poll.stop()
        if isinstance(result, str):
            self.hint.setText(result)
            return
        self.messages = result
        self.rounds = sum(role == "用户" for role, _ in result)
        old = self.selection
        self.selection = display_entry(old, result)
        if old != self.selection:
            self.entries[self.entries.index(old)] = self.selection
        self.describe(self.results.currentItem(), self.selection)
        self.edit.setEnabled(True)
        self.limit.setEnabled(True)
        self.recut()
        visible = recent(result, 12)
        self.view.setWidget(bubbles(visible))
        self.pages.setCurrentWidget(self.view)
        QTimer.singleShot(0, self.show_latest)
        if self.open_after_load:
            self.dialog.submit_btn.click()

    def show_latest(self):
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def toggle(self):
        editing = self.pages.currentWidget() != self.editor
        self.pages.setCurrentWidget(self.editor if editing else self.view)
        self.edit.setText("返回对话" if editing else "编辑上下文")
        self.update_count()

    def recut(self):
        if self.messages and not self.edited:
            self.editor.blockSignals(True)
            self.editor.setPlainText(format_handoff(self.selection, self.messages, CAPS[self.limit.currentIndex()]))
            self.editor.blockSignals(False)
        self.update_count()

    def changed(self):
        self.edited = True
        self.update_count()

    def update_count(self):
        text = self.editor.toPlainText().strip()
        valid = bool(text and self.messages and len(text) <= CAPS[self.limit.currentIndex()])
        self.dialog.submit_btn.setEnabled(valid)
        self.team.setEnabled(bool(valid and self.root))
        self.info.setText(f"{self.rounds} 轮 · 带入 {len(text):,} 字")
        if not valid:
            self.status.setText("请填写上下文，或提高字数上限。已保留你的编辑。")
        elif self.pages.currentWidget() == self.editor:
            self.status.setText("仅带入上方文字。请检查敏感信息，运行前会确认发送范围。")
        else:
            self.status.setText("双击任务可打开对话。点击「编辑上下文」核对实际带入内容。")

    def choose(self, context, team=False):
        owner = self.dialog.owner
        if not self.selection or (not context and not self.root):
            return False
        if self.root and not self.root.is_dir():
            self.dialog.show_error("项目目录已失效，请重新选择任务")
            return False
        if context and not team:
            from .ui_chat import Chat, open_chat
            open_chat(owner, Chat(self.selection, self.root, list(self.messages),
                                  self.editor.toPlainText().strip(), keep=owner.keep))
            return
        owner.go_home()
        owner.select_root(self.root)
        owner.task.clear()
        if context:
            owner.handoff = self.selection
            owner.memory = self.editor.toPlainText().strip()
            owner.task.setPlainText(self.selection.title)
            owner.set_single(False)
            owner.update_controls()
            owner.message("已带入，请补充本轮要求" if owner.root else "原目录不可用，已带入对话，可用单模型问答")
        else:
            owner.message("已带入项目目录，请填写本轮要求")
            self.dialog.accept()
