"""Native two-view RelayProof workspace."""

import hashlib
import json
import os
import re
import sys
import threading
from pathlib import Path

from PyQt5.QtCore import QEvent, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QMainWindow,
    QPlainTextEdit,
    QShortcut,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from . import ui_dialogs as dialogs
from .desktop import PROVIDERS, TEAM
from .catalogs import AccessDenied, cache_catalog, cached_catalog, catalog
from .exchange import EFFORTS, ENDPOINTS, route
from .handoff import FILENAME, read_handoff
from .planning import MODES, round_count
from .profile import home, restore_saved_keys, save_team, saved_team, write_private
from .project import ACCESS, EXCLUSIONS, FILE_EXCLUSIONS, index_project
from .report import public, stage
from .sessions import SessionEntry
from .ui_run import Audit, start_run
from .ui_chat import open_last, open_chat, Chat, accepted_messages
from .ui_theme import (
    DOT,
    box,
    button,
    frame,
    label,
    refresh_icons,
    shadow,
    style_as,
    stylesheet,
)
from .workflow import PROMPTS, Halt

STAGES = dict(zip(PROMPTS, ("规划", "复核", "执行", "检查")))
MIXED = {k: PROVIDERS[p] + ":" + m for k, (p, m) in TEAM.items()}
PRESETS = {
    "跨平台协作": MIXED,
    "三平台 · 阿里云复审": dict(MIXED, Review="aliyun:kimi-k3.1-pro"),
    "仅 OpenAI": dict(MIXED, Plan="openai:gpt-4.1", Refine="openai:gpt-4o"),
}


def dot(color):
    mark = label("")
    mark.setFixedSize(8, 8)
    mark.setStyleSheet(f"background:{color};border-radius:4px;")
    return mark


def elide(widget, text, width):
    widget.setToolTip(text)
    widget.setText(widget.fontMetrics().elidedText(text, Qt.ElideMiddle, width))


class Window(QMainWindow):
    catalog_result = pyqtSignal(str, int, list, str, bool)
    catalog_changed = pyqtSignal()
    indexed = pyqtSignal(int, int, str)
    audit_event = pyqtSignal(str, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RelayProof 1.0.0  ·  多模型协作")
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)
        self.dark = (home() / "dark").is_file()
        self.running = False
        self.root = None
        self.memory = ""
        self.handoff = None
        self.chat = self.last_chat = None
        self.recent_chats = []
        self.direct = None
        self.run_report = self.run_root = None
        self.efforts = {}
        try:
            level = (home() / "main-effort").read_text().strip()
            self.direct_effort = level if level in EFFORTS else "default"
        except OSError:
            self.direct_effort = "default"
        self.direct_rate = "0"
        try:
            self.single = (home() / "mode").read_text().strip() == "single"
        except OSError:
            self.single = False
        try:
            self.direct_model = (home() / "main-model").read_text("utf8").strip()
            provider, name = route(self.direct_model)
            if provider not in ENDPOINTS:
                raise ValueError
            if not name or not name.isprintable() or len(name) > 256 or public(name) != name:
                raise ValueError
        except (OSError, ValueError, Halt):
            self.direct_model = MIXED["Execute"]
        self.access = "ask"
        self.full_confirmed = set()
        self.excludes = []
        self.revision = 0
        self.mode = MODES[1]
        self.rounds = 2
        self.cap = self.tokens = "0"
        self.limit = 200
        self.rates = {}
        self.verify = ""
        self.keep = self.git = False
        self.stop = threading.Event()
        self.path = None
        self.catalogs = {}
        self.catalog_status = {}
        self.catalog_versions = {}
        self.catalog_result.connect(self.catalog_done)
        self.indexed.connect(self.show_count)
        self.config = []
        outer = QWidget()
        outer.setObjectName("frame")
        self.setCentralWidget(outer)
        layout = box(outer, True, 0, (0, 11, 11, 11))
        layout.addWidget(self.sidebar())
        self.canvas = frame("canvas")
        layout.addWidget(self.canvas, 1)
        content = box(self.canvas, spacing=0)
        top = box(horizontal=True, margin=(24, 0, 22, 0))
        self.breadcrumb = label("按名称选择任务", "mono")
        self.status = label("待运行", "badge")
        self.summary = button("", lambda: dialogs.orchestration(self))
        self.report_btn = button("打开报告", lambda: self.open_report(self.path), "outline", "report")
        self.report_btn.setDisabled(True)
        for obj in [self.breadcrumb, self.status]:
            top.addWidget(obj)
        top.addStretch()
        top.addWidget(self.summary)
        self.export_btn = button("交回官方", lambda: dialogs.export_handoff(self), "outline")
        self.export_btn.hide()
        top.addWidget(self.export_btn)
        top.addWidget(self.report_btn)
        self.config.append(self.summary)
        self.breadcrumb.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.breadcrumb.setMaximumWidth(213)
        head = QWidget()
        head.setLayout(top)
        head.setFixedHeight(56)
        content.addWidget(head)
        content.addWidget(frame("line"))
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)
        self.page = self.home_view()
        self.stack.addWidget(self.page)
        self.audit = Audit(self)
        self.stack.addWidget(self.audit)
        self.audit_event.connect(self.audit.process)
        self.footer = label("", "muted")
        self.footer.setFixedHeight(38)
        self.footer.setContentsMargins(24, 0, 24, 0)
        self.footer.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        content.addWidget(self.footer)
        self.apply_theme()
        unavailable = restore_saved_keys()
        self.key_status()
        self.set_models(self.default_models())
        self.restore(True)
        self.update_controls()
        if unavailable:
            sites = "、".join(dialogs.LABELS[p] for p in unavailable)
            self.message(f"{sites} 密钥库读取失败，可在「API 平台连接」中重试")
        else:
            self.message("就绪")
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.new_task)
        for key in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(
                QKeySequence(key),
                self,
                activated=self.send_shortcut,
            )
        self.pulse = QTimer(self, interval=650)
        self.pulse.timeout.connect(self.pulse_status)
        base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
        bundle = base / "RelayProof.rpk"
        if bundle.is_file() and not bundle.is_symlink() and not self.keys_ready():
            QTimer.singleShot(0, lambda: self.unlock(bundle))

    def unlock(self, path):
        dialogs.unlock(self, path)
        self.key_status()
        if not self.restore(True):
            self.set_models(self.default_models())

    def keys_ready(self):
        return all(os.getenv(ENDPOINTS[p][1]) for p in ("openai", "sta1n", "aliyun"))

    def default_models(self):
        return PRESETS["三平台 · 阿里云复审"] if self.keys_ready() else MIXED

    def sidebar(self):
        panel = QWidget()
        panel.setFixedWidth(236)
        layout = box(panel, spacing=4, margin=(14, 9, 14, 4))
        bar = box(horizontal=True, margin=(6, 0, 0, 8))
        logo = button("", None, "logo", "logo")
        logo.setIconSize(QSize(19, 19))
        logo.setFixedSize(28, 28)
        logo.setCursor(Qt.ArrowCursor)
        logo.setFocusPolicy(Qt.NoFocus)
        bar.addWidget(logo)
        bar.addWidget(label("RelayProof", "brand"), 1)
        self.theme_btn = button("", self.toggle_theme, "link", "moon")
        self.theme_btn.setToolTip("切换浅色 / 深色")
        bar.addWidget(self.theme_btn)
        layout.addLayout(bar)
        self.settings = QWidget()
        self.config.append(self.settings)
        groups = box(self.settings, spacing=3)
        layout.addWidget(self.settings)
        new = button(" 新建协作", self.new_task, "new", "plus")
        new.setFixedHeight(38)
        shortcut = box(new, True, margin=(0, 0, 10, 0))
        shortcut.addStretch()
        shortcut.addWidget(label("Ctrl N", "muted"))
        groups.addWidget(new)

        def section(title, text, callback):
            row = box(horizontal=True, margin=(9, 12, 4, 1))
            row.addWidget(label(title, "muted"), 1)
            row.addWidget(button(text, callback, "link"))
            groups.addLayout(row)

        self.teams_panel = QWidget()
        groups.addWidget(self.teams_panel)
        main_groups = groups
        groups = box(self.teams_panel, spacing=3)
        section("编排组合", "保存", self.save)
        self.presets = {}
        for title, provider in zip(PRESETS, ("sta1n", "aliyun", "openai")):
            option = button("", lambda t=title: self.set_models(PRESETS[t]), "side")
            option.setCheckable(True)
            row = box(option, True, 7, (10, 0, 8, 0))
            row.addWidget(dot(DOT[provider]))
            row.addWidget(label(title), 1)
            count = len({route(m)[0] for m in PRESETS[title].values()})
            row.addWidget(label(f"{count} 平台", "muted"))
            self.presets[title] = option
            groups.addWidget(option)
        groups.addWidget(button(" 恢复我的组合", self.restore, "side", "bookmark"))
        groups = main_groups
        section("按名称找任务", "手选目录", self.pick_root)
        for kind, name in (("antigravity", "反重力任务"), ("codex", "Codex 任务")):
            groups.addWidget(button(" " + name, lambda k=kind: dialogs.tasks(self, k), "side", "search"))
        self.folder_btn = button("", self.pick_root, "side", "folder")
        self.folder_btn.hide()
        groups.addWidget(self.folder_btn)
        self.scope_btn = button("查看读取范围与排除项", lambda: dialogs.exclusions(self), "link")
        self.scope_btn.hide()
        self.scope_btn.setProperty("scope", True)
        self.scope_btn.setFixedHeight(42)
        groups.addWidget(self.scope_btn)
        section("历史协作", "搜索", lambda: dialogs.tasks(self, "relayproof"))
        history = self.history_btn = button(" 上次协作", lambda: open_last(self), "side", "time")
        inner = box(history, True, margin=(0, 0, 10, 0))
        inner.addStretch()
        self.memory_state = label("未带入", "muted")
        inner.addWidget(self.memory_state)
        groups.addWidget(history)
        self.recent_buttons = []
        for i in range(5):
            item = button("", lambda n=i: open_chat(self, self.recent_chats[n]), "side")
            item.setCheckable(True)
            item.hide()
            self.recent_buttons.append(item)
            groups.addWidget(item)
        layout.addStretch()
        self.api = button("", lambda: dialogs.connections(self), "api")
        self.api.setFixedHeight(90)
        details = box(self.api, spacing=2, margin=(12, 9, 12, 9))
        header = box(horizontal=True)
        header.addWidget(label("API 平台连接", "strong"), 1)
        self.connected = label("", "ok")
        header.addWidget(self.connected)
        details.addLayout(header)
        self.sites = label("", "muted")
        self.catalog_count = label("", "muted")
        details.addWidget(self.sites)
        details.addWidget(self.catalog_count)
        self.config.append(self.api)
        layout.addWidget(self.api)
        return panel

    def home_view(self):
        page = QWidget()
        body = box(page, spacing=0, margin=(18, 0, 18, 0))
        body.addStretch()
        center = QWidget()
        center.setMaximumWidth(812)
        center.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        body.addWidget(center)
        body.setAlignment(center, Qt.AlignHCenter)
        self.center = center
        center.setMinimumWidth(680)
        body.addStretch()
        stack = box(center, spacing=0, margin=(16, 0, 16, 0))
        self.hero = title = label("", "hero")
        title.setAlignment(Qt.AlignCenter)
        stack.addWidget(title)
        stack.addSpacing(12)
        switch = frame("segment")
        modes = box(switch, True, 2, 3)
        self.mode_buttons = []
        for single, name in enumerate(("多模型协作", "单模型接着干")):
            btn = button(name, lambda flag=bool(single): self.set_single(flag), "segment")
            btn.setCheckable(True)
            modes.addWidget(btn)
            self.mode_buttons.append(btn)
        stack.addWidget(switch, 0, Qt.AlignCenter)
        stack.addSpacing(18)
        self.composer = frame("composer")
        form = box(self.composer, spacing=12, margin=(18, 18, 18, 16))
        self.chip = QWidget()
        chip = box(self.chip, True, 4)
        self.context_btn = button("", self.edit_context)
        chip.addWidget(self.context_btn)
        clear = button("×", self.clear_context, "outline")
        clear.setToolTip("移除接力上下文")
        chip.addWidget(clear)
        chip.addStretch()
        self.switch_hint = button("切到单模型接着干 →", lambda: self.set_single(True), "link")
        chip.addWidget(self.switch_hint)
        form.addWidget(self.chip)
        self.resume_file = button("发现 RELAY_HANDOFF.md   ·   预览并接力  →", self.import_handoff)
        form.addWidget(self.resume_file, 0, Qt.AlignLeft)
        self.task = QPlainTextEdit()
        self.task.setObjectName("task")
        self.task.setPlaceholderText("描述本次改动目标，例如「修复导出报告时的中文乱码，保留原文件名」…")
        self.task.setFixedHeight(86)
        self.task.textChanged.connect(lambda: self.task.setToolTip(self.task.toPlainText()))
        self.task.installEventFilter(self)
        form.addWidget(self.task)
        form.addWidget(frame("line"))
        row = box(horizontal=True, spacing=6)
        self.access_btn = button("", lambda: dialogs.permissions(self), "pill", "shield")
        self.verify_btn = button("", lambda: dialogs.verification(self))
        self.budget_btn = button("", lambda: dialogs.budget(self))
        self.effort_btn = button("", lambda: dialogs.choose_effort(self))
        for item in (
            self.access_btn,
            button("按名称选任务", lambda: dialogs.tasks(self), "pill", "search"),
            self.verify_btn,
            self.budget_btn,
            self.effort_btn,
        ):
            row.addWidget(item)
        row.addStretch()
        self.start_btn = button("开始协作   →", lambda: start_run(self), "primary")
        self.start_btn.setToolTip("Ctrl + Enter")
        row.addWidget(self.start_btn)
        form.addLayout(row)
        stack.addWidget(self.composer)
        stack.addSpacing(18)
        self.chain = QWidget()
        chain = box(self.chain, spacing=9)
        stack.addWidget(self.chain)
        bar = box(horizontal=True)
        bar.addWidget(label("当前接力链路", "strong"))
        bar.addWidget(label("·  点击阶段更换模型或追加成员", "muted"), 1)
        bar.addWidget(button("完整编排与轮数  →", lambda: dialogs.orchestration(self), "link"))
        chain.addLayout(bar)
        nodes = box(horizontal=True, spacing=10)
        self.nodes = {}
        for number, (role, name) in enumerate(STAGES.items(), 1):
            item = button("", lambda r=role: self.pick_model(r), "node")
            item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            item.setFixedHeight(104)
            card = box(item, spacing=3, margin=(14, 11, 12, 11))
            heading = box(horizontal=True, spacing=7)
            heading.addWidget(label(f"{number:02}", "muted"))
            heading.addWidget(label(name, "strong"), 1)
            extra = label("", "muted")
            heading.addWidget(extra)
            card.addLayout(heading)
            site = box(horizontal=True)
            mark = dot("#000000")
            provider = label("", "muted")
            site.addWidget(mark)
            site.addWidget(provider, 1)
            card.addLayout(site)
            model = label("", "mono")
            model.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            card.addWidget(model)
            self.nodes[role] = (item, extra, mark, provider, model)
            nodes.addWidget(item, 1)
        chain.addLayout(nodes)
        self.main_card = frame("card")
        line = box(self.main_card, True, 12, (16, 12, 18, 12))
        line.addWidget(label("主力模型", "strong"))
        self.main_dot = dot("#000000")
        line.addWidget(self.main_dot)
        self.main_pick = button("", self.pick_direct, "side")
        self.main_pick.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.main_pick.setFixedHeight(42)
        tags = box(self.main_pick, True, 12, (6, 0, 6, 0))
        self.main_site = label("", "strong")
        self.main_id = label("", "mono")
        self.main_id.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        tags.addWidget(self.main_site)
        tags.addWidget(self.main_id, 1)
        self.main_badge = label("", "badge")
        tags.addWidget(self.main_badge)
        tags.addWidget(label("更换 ▾", "muted"))
        line.addWidget(self.main_pick, 1)
        self.keep_chat = QCheckBox("保存到本机")
        self.keep_chat.toggled.connect(self.set_keep)
        line.addWidget(self.keep_chat)
        self.auto_verify = QCheckBox("改后自动验证")
        self.auto_verify.setChecked(True)
        line.addWidget(self.auto_verify)
        stack.addWidget(self.main_card)
        stack.addSpacing(22)
        suggestions = box(horizontal=True, spacing=9)
        suggestions.addStretch()
        self.offline = button("离线体验示例流程", lambda: start_run(self, True), "outline", "play")
        suggestions.addWidget(self.offline)
        for text, task in [
            ("示例 · 修复导出编码", "修复报告导出时的中文乱码，保留文件名，并验证修复。"),
            ("示例 · 补充边界校验", "为规划轮数增加边界校验并补充单元测试。"),
        ]:
            suggestions.addWidget(button(text, lambda t=task: self.task.setPlainText(t), "outline"))
        suggestions.addStretch()
        stack.addLayout(suggestions)
        self.config.append(page)
        return page

    def send_shortcut(self):
        if self.stack.currentIndex() == 0:
            self.start_btn.click()
        elif self.audit.dock.isVisible() and not self.running:
            self.audit.send.click()

    def set_keep(self, checked):
        self.keep = checked
        if self.chat:
            self.chat.keep = checked
        self.update_controls()

    def set_single(self, single):
        self.single = single
        self.update_controls()
        try:
            write_private(home() / "mode", b"single" if single else b"multi")
        except OSError:
            self.message("无法保存模式偏好")

    def import_handoff(self):
        if not self.root:
            return
        try:
            text = read_handoff(self.root)
            if not text:
                raise Halt("项目交接文件为空或已移除")
            entry = SessionEntry(0, "RelayProof", FILENAME, str(self.root), "", "handoff", str(self.root / FILENAME))
            accepted = dialogs.handoff_preview(self, entry, text)
            if accepted:
                open_chat(self, Chat(entry, self.root, accepted_messages(accepted), accepted, keep=self.keep))
        except (Halt, OSError, RuntimeError) as exc:
            self.message(str(exc))

    def set_direct_effort(self, key):
        self.direct_effort = key
        self.update_controls()
        try:
            write_private(home() / "main-effort", key.encode())
        except OSError:
            self.message("无法保存推理强度")

    def pick_direct(self):
        models = {"Execute": self.direct_model}
        if dialogs.model_picker(self, self, models, "Execute", single=True):
            if self.direct_model != models["Execute"]:
                self.direct_rate = "0"
            self.direct_model = models["Execute"]
            self.update_controls()
            try:
                write_private(home() / "main-model", self.direct_model.encode())
            except OSError:
                self.message("无法保存主力模型")

    def clear_context(self):
        self.handoff, self.memory = None, ""
        self.update_controls()

    def edit_context(self):
        if self.handoff:
            text = dialogs.handoff_preview(self, self.handoff, self.memory)
            if text:
                self.memory = text
                if self.chat:
                    self.chat.visible.extend(self.chat.turns)
                    self.chat.turns.clear()
                    self.chat.accepted = text
                self.update_controls()

    def memory_notice(self):
        if self.handoff and self.memory:
            return f"附带接力上下文 · 来自{self.handoff.source}（{len(self.memory):,} 字）\n"
        return f"附带上次协作摘要（{len(self.memory):,} 字）\n" if self.memory else ""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "recent_buttons"):
            self.refresh_chats()
        if hasattr(self, "center"):
            self.center.setFixedWidth(min(812, max(680, self.width() - 286)))

    def eventFilter(self, obj, event):
        if obj is getattr(self, "task", None) and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.composer.setProperty("focused", event.type() == QEvent.FocusIn)
            self.composer.style().unpolish(self.composer)
            self.composer.style().polish(self.composer)
            self.composer.update()
        return super().eventFilter(obj, event)

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()
        path = home() / "dark"
        if self.dark:
            path.touch()
        else:
            path.unlink(missing_ok=True)

    def apply_theme(self):
        self.setStyleSheet(stylesheet(self.dark))
        self.theme_btn.setProperty("glyph", "sun" if self.dark else "moon")
        refresh_icons(self, self.dark)
        shadow(self.canvas, self.dark)
        shadow(self.composer, self.dark, 32, 10, 22)

    def go_home(self):
        if not self.running:
            if self.chat:
                self.chat.draft = self.audit.input.toPlainText()
                self.last_chat, self.chat = self.chat, None
                self.memory, self.handoff = "", None
                self.task.clear()
            self.stack.setCurrentIndex(0)
            self.direct = None
            self.export_btn.hide()
            self.update_controls()
            self.settings.setEnabled(True)
            self.folder_btn.setEnabled(True)
            self.scope_btn.setEnabled(True)
            self.refresh_index()

    def new_task(self):
        if self.running:
            return
        self.go_home()
        self.task.clear()
        self.clear_context()
        self.task.setFocus()
        self.status.setText("待运行")
        style_as(self.status, "badge")
        self.message("就绪")

    def message(self, text):
        elide(self.footer, text, max(640, self.canvas.width() - 54))

    def pick_root(self):
        if self.direct:
            self.message("本轮目录已锁定，请先返回首页再选择其他项目")
            return
        name = QFileDialog.getExistingDirectory(self, "选择项目目录", str(self.root or Path.home()))
        if name:
            # A handoff from another machine may not have a matching local folder yet.
            pending = (self.handoff, self.memory) if self.handoff and self.root is None else None
            self.select_root(Path(name))
            if self.chat:
                self.chat.root = self.root
            if pending:
                self.handoff, self.memory = pending
                self.update_controls()

    def rules_path(self):
        digest = hashlib.sha256(os.fsencode(self.root)).hexdigest()
        return home() / f"exclude-{digest}.json"

    def select_root(self, root):
        self.root = root.resolve() if root else None
        self.access = "ask"
        self.handoff, self.memory = None, ""
        self.excludes = []
        if self.root and self.rules_path().exists():
            try:
                data = json.loads(self.rules_path().read_text("utf-8"))
                if not isinstance(data, list) or not all(isinstance(s, str) for s in data):
                    raise ValueError
                self.excludes = data
            except (OSError, ValueError):
                self.root = None
                self.message("排除规则无法读取，请检查项目设置")
        self.refresh_index()
        self.update_controls()

    def save_excludes(self, rules):
        write_private(self.rules_path(), json.dumps(rules).encode())
        self.excludes = rules
        self.refresh_index()

    def refresh_index(self):
        self.revision += 1
        if not self.root:
            self.folder_btn.hide()
            self.scope_btn.hide()
            self.breadcrumb.setText("按名称选择任务")
            self.scope_btn.setText("查看读取范围与排除项")
            return
        self.folder_btn.show()
        self.scope_btn.show()
        root, excludes, revision = self.root, self.excludes, self.revision
        elide(self.folder_btn, root.name or str(root), 158)
        self.folder_btn.setToolTip(str(root))
        elide(self.breadcrumb, root.name + "  /  项目文件", 210)
        self.scope_btn.setText("正在建立索引…")

        def inspect():
            try:
                count = len(index_project(root, excludes))
                self.indexed.emit(revision, count, "")
            except (Halt, OSError, ValueError) as exc:
                self.indexed.emit(revision, 0, str(exc))

        threading.Thread(target=inspect, daemon=True).start()

    def show_count(self, revision, count, error):
        if revision == self.revision:
            self.scope_btn.setText(
                "索引失败 · 查看排除项"
                if error
                else f"整个项目可读 · {count:,} 个文件\n已排除 {len(EXCLUSIONS) + len(FILE_EXCLUSIONS) + len(self.excludes)} 类"
            )
            self.scope_btn.setToolTip(error or "管理排除项")

    def key_status(self):
        ready = [dialogs.LABELS[p].replace(" API", "") for p, (_, key) in ENDPOINTS.items() if os.getenv(key)]
        self.connected.setText(f"{len(ready)} 已载入")
        style_as(self.connected, "ok" if ready else "badge")
        elide(self.sites, " · ".join(ready) or "管理平台与密钥", 176)
        total = sum(map(len, self.catalogs.values()))
        self.catalog_count.setText(f"模型目录  ·  {total} 个已缓存" if total else "模型目录  ·  按需加载")

    def reset_catalog(self, provider):
        """Invalidate pending replies along with cached models when credentials change."""
        self.catalog_versions[provider] = self.catalog_versions.get(provider, 0) + 1
        self.catalogs.pop(provider, None)
        cache_catalog(provider, [])
        self.catalog_status.pop(provider, None)
        self.key_status()
        if os.getenv(ENDPOINTS[provider][1]):
            self.load(provider)
        else:
            self.catalog_changed.emit()

    def load(self, provider):
        if self.catalog_status.get(provider) == "正在读取目录…":
            return
        version = self.catalog_versions.get(provider, 0)
        if provider not in self.catalogs:
            cached = cached_catalog(provider)
            if cached:
                self.catalogs[provider] = cached
                self.key_status()
        self.catalog_status[provider] = "正在读取目录…"
        self.catalog_changed.emit()

        def request():
            try:
                items = catalog(provider)
            except Exception as exc:
                self.catalog_result.emit(
                    provider, version, [], str(exc) if isinstance(exc, Halt) else "目录读取异常，请稍后刷新",
                    isinstance(exc, AccessDenied),
                )
            else:
                self.catalog_result.emit(provider, version, items, "", False)

        threading.Thread(target=request, daemon=True).start()

    def catalog_done(self, provider, version, items, error, denied=False):
        if version != self.catalog_versions.get(provider, 0):
            return
        self.catalog_status[provider] = error
        if denied:
            self.catalogs.pop(provider, None)
            cache_catalog(provider, [])
        elif items:
            self.catalogs[provider] = items
            cache_catalog(provider, items)
        self.key_status()
        self.catalog_changed.emit()

    def refresh_catalogs(self, models):
        for key in {route(v)[0] for v in models.values()}:
            self.load(key)

    def pick_model(self, role):
        models = self.models.copy()
        if dialogs.model_picker(self, self, models, role):
            self.set_models(models, self.efforts)

    def set_models(self, models, efforts=None):
        previous = getattr(self, "models", {})
        if not isinstance(efforts, dict):
            efforts = {}
        self.efforts = {
            key: val
            for key, val in efforts.items()
            if key in models and isinstance(val, str) and val in EFFORTS and val != "default"
        }
        self.rates = {k: self.rates.get(k, "0") if previous.get(k) == v else "0" for k, v in models.items()}
        self.models = models.copy()
        for text, option in self.presets.items():
            option.setChecked(self.models == PRESETS[text])
        for role, (item, extra, mark, site, model) in self.nodes.items():
            provider, name = route(self.models[role])
            mark.setStyleSheet(f"background:{DOT[provider]};border-radius:4px;")
            site.setText(dialogs.LABELS[provider])
            others = [m for k, m in models.items() if stage(k) == role and k != role]
            level = EFFORTS[self.efforts[role]] if role in self.efforts else ""
            extra.setText(" ".join(filter(None, (level, f"+{len(others)}" if others else ""))))
            style_as(extra, "badge" if level else "muted")
            short = re.sub(r"^(?:\[[^]]+\])+", "", name)
            elide(model, short.replace("gemini-4-carbon-high", "Gemini 4 Carbon High"), 150)
            item.setToolTip("\n".join([self.models[role], *others]))
        self.update_controls()

    @staticmethod
    def count(models, rounds):
        calls = len(models) + (rounds - 1) * sum(stage(k) == "Plan" for k in models)
        return f"{len(models)} 槽位  ·  {rounds} 轮  ·  最多 {calls} 次"

    def track_chat(self, chat):
        self.recent_chats = [chat] + [c for c in self.recent_chats if c is not chat][:4]
        self.refresh_chats()

    def refresh_chats(self):
        self.teams_panel.setVisible(not self.chat)
        available = 5 if self.chat else max(0, min(3, (self.height() - (685 if self.root else 603)) // 39))
        for i, item in enumerate(self.recent_buttons):
            if i >= min(len(self.recent_chats), available):
                item.hide()
                continue
            chat = self.recent_chats[i]
            title = " ".join(chat.entry.title.split())
            item.setText(item.fontMetrics().elidedText(title, Qt.ElideRight, 175).replace("&", "&&"))
            item.setToolTip(chat.entry.source + " · " + title)
            item.setChecked(self.chat is chat)
            item.show()

    def update_chat_controls(self):
        self.refresh_chats()
        if self.chat and not self.direct:
            self.chat.keep = self.keep
        for toggle in (self.keep_chat, self.audit.save_local):
            toggle.blockSignals(True)
            toggle.setChecked(self.keep)
            toggle.blockSignals(False)
        self.audit.context.setVisible(bool(self.chat and self.memory and not self.direct))
        self.audit.context.setText(f"发送上下文 · {len(self.memory):,} 字 ▾")
        self.audit.save_local.setVisible(bool(self.chat and not self.direct))
        self.audit.setup.setVisible(bool(self.chat and not self.direct))

    def update_controls(self):
        self.update_chat_controls()
        self.summary.setText(self.count(self.models, self.rounds) + "  ▾")
        self.summary.setVisible(not self.single)
        self.effort_btn.setVisible(self.single)
        level = EFFORTS[self.direct_effort]
        self.main_badge.setVisible(self.direct_effort != "default")
        self.main_badge.setText(level)
        for btn in (self.effort_btn, self.audit.effort_btn):
            btn.setText(f"推理 · {level} ▾")
        self.chain.setVisible(not self.single)
        self.main_card.setVisible(self.single)
        self.hero.setText("接下来想做什么？" if self.single else "你希望多模型团队完成什么？")
        self.setWindowTitle("RelayProof 1.0.0  ·  " + ("单模型接着干" if self.single else "多模型协作"))
        self.start_btn.setText("开始执行   →" if self.single else "开始协作   →")
        for index, btn in enumerate(self.mode_buttons):
            btn.setChecked(index == self.single)
        provider, model = route(self.direct_model)
        self.main_dot.setStyleSheet(f"background:{DOT[provider]};border-radius:4px;")
        self.main_site.setText(dialogs.LABELS[provider])
        elide(self.main_id, model, 250)
        self.main_pick.setToolTip(self.direct_model)
        self.audit.switch_model.setToolTip(self.direct_model)
        elide(self.audit.active_model, self.direct_model, 185)
        attached = bool(self.handoff and self.memory)
        self.chip.setVisible(attached)
        found = bool(not attached and self.root and (self.root / FILENAME).is_file())
        self.resume_file.setVisible(found)
        self.task.setFixedHeight(62 if attached or found else 86)
        self.switch_hint.setVisible(not self.single)
        if attached:
            title = self.handoff.title.replace("\n", " ")
            short = self.context_btn.fontMetrics().elidedText(title, Qt.ElideRight, 210)
            self.context_btn.setText(f"已接力 · {self.handoff.source}「{short}」· {len(self.memory):,} 字")
            self.context_btn.setToolTip(title + "\n点击编辑接力内容")
        self.memory_state.setText("已接力" if attached else ("对话中" if self.chat else "继续 →"))
        self.history_btn.setToolTip(self.last_chat.entry.title if self.last_chat else "打开上一次对话")
        self.access_btn.setText("权限 · " + ACCESS[self.access].split(" · ")[0] + " ▾")
        style_as(self.access_btn, "warn" if self.access == "full" else "pill")
        refresh_icons(self.access_btn, self.dark)
        check = "自定义命令" if self.verify else "内置语法检查"
        self.verify_btn.setText("验证" if self.single else "验证 · " + check)
        self.verify_btn.setToolTip(self.verify or check)
        self.budget_btn.setText(
            "预算不限" if self.cap == "0" and self.tokens == "0" and self.limit == 200 else "已设预算"
        )

    def save(self):
        try:
            save_team({"models": self.models, "mode": self.mode, "rounds": self.rounds, "efforts": self.efforts})
            self.message("已保存组合，下次启动时自动恢复")
        except OSError:
            self.message("无法保存组合")

    def restore(self, quiet=False):
        data = saved_team()
        try:
            if not isinstance(data, dict):
                raise ValueError
            models = data.get("models", data)
            mode = data.get("mode", MODES[1])
            rounds = round_count(mode, str(data.get("rounds", 2)))
            if not isinstance(models, dict) or not all(k in models for k in PROMPTS):
                raise ValueError
            for key, model in models.items():
                if not re.fullmatch(r"(Plan|Refine|Execute|Review)(_[0-9]+)?", key) or public(model) != model:
                    raise ValueError
                if route(model)[0] not in ENDPOINTS:
                    raise ValueError
            self.mode, self.rounds = mode, rounds
            self.set_models(models, data.get("efforts"))
            if not quiet:
                self.message("已恢复我的组合")
            return True
        except (Halt, ValueError, AttributeError, TypeError):
            if not quiet:
                self.message("暂无可恢复的组合，请先保存")
            return False

    def pulse_status(self):
        self.status.setText("●  协作中" if self.status.text().startswith("○") else "○  协作中")

    def open_report(self, path):
        if not path or not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.message("无法打开报告，请检查文件位置")

    def closeEvent(self, event):
        if self.running:
            self.audit.cancel()
            self.message("已请求停止，请等待当前步骤完成后关闭")
            event.ignore()
        else:
            event.accept()


def launch_qt(resume=False):
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setApplicationName("RelayProof")
    app.setDesktopFileName("relayproof")
    window = Window()
    window.show()
    if resume:
        open_last(window)
    return app.exec_()
