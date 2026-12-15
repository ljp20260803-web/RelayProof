"""A local transcript for display, separate from the text approved for the API."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QSizePolicy, QWidget

from .report import public
from .sessions import SessionEntry, format_handoff, load_conversation, saved_entries
from .ui_sessions import local_directory
from .ui_theme import box, button, frame
from .ui_timeline import Answer
from .workflow import Halt


def accepted_messages(text):
    # Only use the approved, possibly edited version when saving a handoff.
    chunks = re.split(r"(?m)^【(用户|助手|最初目标|最近进展)】", text)
    if len(chunks) == 1:
        return [("助手", text)] if text else []
    result = []
    if chunks[0].strip() and not chunks[0].startswith("[来源："):
        result.append(("助手", chunks[0].strip()))
    for role, body in zip(chunks[1::2], chunks[2::2]):
        if body.strip():
            result.append(("用户" if role in ("最初目标", "用户") else "助手", body.strip()))
    return result


@dataclass
class Chat:
    entry: SessionEntry
    root: Path | None
    visible: list
    accepted: str
    turns: list = field(default_factory=list)
    draft: str = ""
    keep: bool = False
    report_path: Path | None = None

    def context(self):
        if not self.turns:
            return self.accepted
        # Do not restore an external title or project path removed in the editor.
        combined = self.archive()
        title = next((body for role, body in combined if role == "用户"), "本地对话")
        entry = SessionEntry(0, "RelayProof", title[:120], "", "", "relayproof", "")
        return format_handoff(entry, combined, 8000)

    def archive(self):
        return accepted_messages(self.accepted) + self.turns

    def record(self, report, start, task, ok, reason):
        self.turns.append(("用户", public(task)))
        for slot, step in list(report.steps.items())[start:]:
            if slot.startswith(("Execute", "Review")) and step["notes"]:
                self.turns.append(("助手", public(step["notes"][0])))
        if not ok and (self.turns[-1][0] == "用户" or reason not in self.turns[-1][1]):
            self.turns.append(("助手", "本轮停止 · " + public(reason)))


def open_last(owner):
    if owner.running:
        return
    if owner.chat:
        owner.audit.jump_latest()
        owner.audit.input.setFocus()
        return
    if owner.handoff and owner.memory:
        chat = Chat(owner.handoff, owner.root, accepted_messages(owner.memory), owner.memory, keep=owner.keep)
    elif owner.last_chat:
        chat = owner.last_chat
    else:
        entries = saved_entries()
        if not entries:
            from .ui_dialogs import tasks
            tasks(owner, "")
            return
        entry = entries[0]
        try:
            messages = load_conversation(entry)
        except Halt as exc:
            owner.message(str(exc))
            return
        chat = Chat(entry, local_directory(entry.folder), messages, format_handoff(entry, messages), keep=owner.keep)
    open_chat(owner, chat)


def open_chat(owner, chat):
    if owner.running:
        return
    if owner.chat is chat:
        owner.audit.jump_latest()
        owner.audit.input.setFocus()
        return
    owner.go_home()
    owner.select_root(chat.root if chat.root and chat.root.is_dir() else None)
    owner.chat = owner.last_chat = chat
    owner.single = True
    owner.track_chat(chat)
    owner.keep = chat.keep
    owner.handoff, owner.memory = chat.entry, chat.context()
    owner.task.clear()
    owner.path = owner.run_report = owner.run_root = None
    if chat.report_path:
        owner.path = chat.report_path
    elif chat.entry.kind == "relayproof" and Path(chat.entry.ref).name == "summary.json":
        candidate = Path(chat.entry.ref).with_name("report.html")
        if not candidate.is_symlink() and candidate.is_file():
            owner.path = candidate
    owner.report_btn.setEnabled(bool(owner.path and owner.path.is_file()))
    owner.update_controls()
    owner.audit.open_chat(chat)


def message_row(role, text):
    page = QWidget()
    page.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
    user = role == "用户"
    row = box(page, True, 0, (0, 5, 0, 5))
    if user:
        row.addStretch(1)
        bubble = frame("question")
        line = box(bubble, margin=(16, 10, 16, 11))
        body = Answer()
        body.setPlainText(text)
        width = max((body.fontMetrics().horizontalAdvance(s) for s in text.splitlines()), default=0)
        body.setFixedWidth(max(16, min(510, int(width * 1.16) + 6)))
        body.fit(body.document().size())
        line.addWidget(body)
        row.addWidget(bubble, 0, Qt.AlignTop)
    else:
        body = Answer()
        body.setMinimumWidth(1)
        body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        body.render(text)
        row.addWidget(body, 1)
    return page


class Transcript(QWidget):
    """Page back through local messages without expanding the model's input."""
    def __init__(self, audit, messages):
        super().__init__()
        self.audit = audit
        self.messages = messages
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.stack = box(self, spacing=12)
        self.stack.setAlignment(Qt.AlignTop)
        self.more = button("查看更早的消息", self.earlier, "link")
        self.stack.addWidget(self.more, 0, Qt.AlignCenter)
        self.start = len(messages)
        self.earlier(initial=True)

    def earlier(self, initial=False):
        bar = self.audit.scroll.verticalScrollBar()
        offset = bar.maximum() - bar.value()
        end = self.start
        count = size = 0
        while self.start > 0:
            role, text = self.messages[self.start - 1]
            if count >= 12 or end - self.start >= 60 or size >= 48000:
                break
            self.start -= 1
            size += len(text)
            count += role == "用户"
        for role, text in reversed(self.messages[self.start:end]):
            self.stack.insertWidget(1, message_row(role, text))
        self.more.setVisible(bool(self.start))
        self.more.setText(f"↑  查看更早的消息  ·  还有 {self.start} 条")
        if not initial:
            self.audit.follow = False
            QTimer.singleShot(40, lambda: bar.setValue(max(0, bar.maximum() - offset)))
