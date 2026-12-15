"""Threaded orchestration and incremental audit timeline for the Qt workspace."""

import json
import os
import shlex
import tempfile
import threading
import time
from pathlib import Path
from queue import Queue

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QCheckBox, QPlainTextEdit, QSizePolicy, QWidget

from . import ui_dialogs as dialogs
from . import context_usage
from .desktop import validate
from .direct import DirectSession
from .exchange import EFFORTS, ENDPOINTS, Exchange, route
from .folder import example, syntax_check
from .handoff import set_origin
from .planning import Planning
from .profile import history_dir, remember
from .project import ACCESS, Project
from .report import ROLES, Report, public, role_name, stage
from .ui_theme import box, button, frame, label, style_as
from .ui_timeline import Answer, TaskTitle, add_context
from .ui_chat import Chat, Transcript, accepted_messages, message_row
from .sessions import SessionEntry, format_handoff
from .workflow import Halt, run

STEPS = ("规划", "复核", "执行", "实测", "检查")


def parse_verify(command):
    if command.startswith("["):
        verify = json.loads(command)
        if not isinstance(verify, list) or not verify:
            raise Halt("请输入有效的验证命令数组")
        return verify
    if command:
        verify = shlex.split(command, posix=os.name != "nt")
        return [arg.strip('"') for arg in verify] if os.name == "nt" else verify
    return None


def prepare(owner, task):
    if not task:
        raise Halt("请填写本次任务")
    if not owner.root:
        raise Halt("请先从左侧按名称选择反重力或 Codex 任务，关联项目后即可协作")
    planning = Planning(owner.models, owner.rounds)
    command = owner.verify
    verify = parse_verify(command) or ["syntax"]
    rates = [owner.rates[k] for k in planning.origins.values()]
    budget = validate(planning.models, verify, rates, owner.cap, owner.tokens)
    if budget.cap and any(not rate for rate in budget.rates.values()):
        raise Halt("请为每个 API 模型设置正数估价")
    project = Project(owner.root, owner.excludes, owner.limit * 1024, owner.access)
    if not command:

        def verify():
            files = [name for name in project.changed if (project.root / name).is_file()]
            if not files:
                raise Halt("只有删除操作，请使用自定义验证命令进行检查")
            return syntax_check(project.root, files, project.limit)

        verify.label = "内置语法检查 · 仅验证改动文件，不执行功能测试"
    providers = "、".join(dict.fromkeys(dialogs.LABELS[route(m)[0]] for m in owner.models.values()))
    team = "\n".join(
        f"{role_name(k)}   ·   {v}   ·   推理 {EFFORTS[owner.efforts.get(k, 'default')]}"
        for k, v in owner.models.items()
    )
    calls = len(planning.models)
    if project.on_demand:
        calls += 2 * sum(stage(k) != "Review" for k in planning.models)
    desc = (
        f"{task[:200]}\n{owner.root}\n\n权限   {ACCESS[owner.access]}\n"
        f"可读 {len(project.scope):,} 个文件，预计读取 ≤ {min(project.total, project.limit):,} 字节\n"
        f"接收平台   {providers}\n规划最多 {owner.rounds} 轮，含追加读取最多 {calls} 次调用\n"
        f"{team}\n\n基础调用估价 {sum(budget.rates.values())} · 预算 {budget.cap or '不限'} · Token {budget.limit or '不限'}\n"
        "零估价仍可能收费。任务、文件、路径与交接内容将发送给所选平台。复审接收改动前后版本。\n"
        + owner.memory_notice()
        + ("本机权限运行命令   " + command if command else "内置语法检查 · 仅支持 Python、JSON、TOML")
    )
    if not dialogs.confirm(
        owner, "确认本次协作", desc, "确认运行", "完全访问 · 直接写入项目，跳过审批" if owner.access == "full" else ""
    ):
        return None
    return project, planning, budget, verify


def start_run(owner, sample=False):
    if owner.running:
        return
    if owner.single and not sample:
        return start_direct(owner)
    owner.direct = None
    task = "修复 colors.json 中的红色值" if sample else owner.task.toPlainText().strip()
    keep = not sample and owner.keep
    root, rounds, memory, portable = owner.root, owner.rounds, owner.memory, not owner.git
    try:
        if not sample:
            settings = prepare(owner, task)
            if not settings:
                return
            project, planning, budget, verify = settings
        folder = Path(tempfile.mkdtemp(prefix="relayproof-", dir=history_dir() if keep else None)).resolve()
        if not sample and folder.is_relative_to(root):
            folder.rmdir()
            raise Halt("请将报告目录放到项目之外")
    except (OSError, ValueError, Halt) as exc:
        owner.message(str(exc))
        return
    owner.path = folder / "report.html"
    owner.run_root = None if sample else root
    owner.run_report = None
    entry = owner.handoff
    efforts = owner.efforts.copy()
    owner.running = True
    owner.stop.clear()
    if not sample:
        owner.clear_context()
    owner.audit.begin(task, sample, memory="" if sample else memory, source=entry.source if entry else "")
    emit = owner.audit_event.emit
    stop, path = owner.stop, owner.path

    def approve(files, diff, reasons):
        reply = Queue(maxsize=1)
        emit("approval", (project.diffs, reasons, reply))
        return reply.get() and not stop.is_set()

    def update(report):
        slot = report.current
        if not slot:
            return
        step = report.steps[slot]
        if sample:
            diff = '- {"red": "#00ff00"}\n+ {"red": "#ff0000"}'
        else:
            diff = project.diff
        emit(
            "step",
            (
                slot,
                report.models[slot],
                dict(step, notes=step["notes"].copy(), requests=tuple(step.get("requests", ()))),
                report.planning_result,
                diff,
                report.cost,
            ),
        )
        if sample and not step["notes"] and not step["parents"] and report.status == "Running":
            time.sleep(0.16)
        if sample and stop.is_set() and report.status == "Running":
            raise Halt("已停止离线体验")

    def work():
        try:
            report = Report(path, task, sample, zh=True)
            report.on_update = update
            report.on_delta = lambda slot, value: emit("partial", (slot, value))
            if sample:
                example(report, rounds=rounds)
            else:
                project.approve = approve
                set_origin(report, entry, memory)
                report.configure(planning.models, True)
                report.mode = "项目协作 · " + ACCESS[project.access]
                ask = Exchange(
                    project.original,
                    report,
                    budget,
                    stop,
                    folder=portable,
                    memory=memory,
                    compact=True,
                    planning=planning,
                    efforts=efforts,
                    project=project,
                )
                run(root, task, planning.models, verify, report, ask)
                emit("report", report)
                if keep:
                    remember(report, root)
            emit("done", (report.status == "PASS", report.message))
        except Exception as exc:
            emit("done", (False, str(exc) if isinstance(exc, Halt) else f"运行异常 · {type(exc).__name__}"))

    threading.Thread(target=work, daemon=True).start()


def _review_models(owner, session):
    """Prefer configured review slots, then other available non-editing models."""
    models, rates, efforts = {}, [], {}
    seen = session.editors.copy()
    for role in ("Review", "Refine", "Plan", "Execute"):
        for key, model in owner.models.items():
            provider, name = route(model)
            if stage(key) != role or name.casefold() in seen:
                continue
            if provider not in ENDPOINTS or not os.getenv(ENDPOINTS[provider][1]):
                continue
            seen.add(name.casefold())
            slot = f"Review_{session.reviews + len(models) + 1}"
            models[slot] = model
            efforts[slot] = owner.efforts.get(key, "default")
            rates.append(owner.rates[key])
        if len(models) >= 2:
            break
    while len(models) < 2:
        slot = f"Review_{session.reviews + len(models) + 1}"
        selected = {slot: owner.models["Review"]}
        if not dialogs.model_picker(owner, owner, selected, slot, single=True, efforts=efforts):
            return None
        model = selected[slot]
        name = route(model)[1].casefold()
        if name in seen:
            raise Halt("复审需使用不同的模型，且不能使用参与本次写入的模型。")
        seen.add(name)
        models[slot] = model
        rates.append(owner.rates["Review"])
    return models, rates, efforts


def start_direct(owner, *, follow=False, review=False):
    """Freeze the session scope and ask again before disclosing it to a different model."""
    if owner.running:
        return
    audit = owner.audit
    session = owner.direct if follow or review else None
    first = session is None
    task = (audit.input if follow else owner.task).toPlainText().strip()
    model = owner.direct_model
    effort = owner.direct_effort
    try:
        if not review and not task:
            raise Halt("请填写本次要求")
        if first:
            project = Project(owner.root, owner.excludes, owner.limit * 1024, owner.access) if owner.root else None
            verify = parse_verify(owner.verify) if project and owner.auto_verify.isChecked() else None
        else:
            project, verify = session.project, session.verify
        if review:
            reviewers = _review_models(owner, session)
            if not reviewers:
                return
            models, rates, efforts = reviewers
        else:
            models = {f"Execute_{1 if first else session.turns + 1}": model}
            rates = [owner.direct_rate]
        budget = validate(models, verify if verify is not None else ["syntax"], rates, owner.cap, owner.tokens)
        if budget.cap and any(not rate for rate in budget.rates.values()):
            raise Halt("请先在预算设置里填写所选模型的每次估价")
        price = (
            f"\n本轮估价 {sum(budget.rates.values())} · 上限 {budget.cap or '不限'} · Token {budget.limit or '不限'}"
        )
        if review:
            details = (
                "复审模型\n"
                + "\n".join(models.values())
                + f"\n\n将发送本次任务和近期要求、{len(session.changes)} 个文件的累计差异及验证记录。"
                "\n各模型独立检查，不会再次执行或写入。" + price
            )
            if not dialogs.confirm(owner, "确认多模型复审", details, "开始复审"):
                return
        elif first or session.model != model:
            notice = owner.memory_notice() if first else session.notice
            scope = "未选择项目 · 仅问答，不读取或修改项目文件"
            if project:
                check = owner.verify or "内置语法检查（Python、JSON、TOML）"
                if not (owner.auto_verify.isChecked() if first else session.auto_verify):
                    check = "已关闭"
                scope = (
                    f"{project.root}\n权限   {ACCESS[project.access]}\n"
                    f"可读 {len(project.scope)} 个文件 · 读取预算 {project.limit:,} 字节\n"
                    f"改后验证   {check}\n验证命令以本机权限运行。"
                )
            desc = (
                f"{task[:200]}\n\n接收模型   {model}   ·   推理 {EFFORTS[effort]}\n{notice}{scope}\n"
                "将发送当前要求、接力内容、近期对话和可读项目内容。每轮最多追加读取 3 次。"
                + price
                + ("\n本轮对话和报告会保存到本机。" if owner.keep else "\n未开启本机历史，关闭程序后无法从历史找回。")
                + "\n每轮单独计算预算，零估价仍可能收费。"
            )
            warning = "完全访问 · 直接写入项目，跳过审批" if project and project.access == "full" else ""
            if not dialogs.confirm(owner, "确认单模型执行" if first else "确认切换接收模型", desc, "确认运行", warning):
                return
        if first:
            folder = Path(tempfile.mkdtemp(prefix="relayproof-", dir=history_dir() if owner.keep else None)).resolve()
            if project and folder.is_relative_to(project.root):
                folder.rmdir()
                raise Halt("请将报告目录放到项目之外")
            owner.path = folder / "report.html"
            report = Report(owner.path, task, zh=True)
            session = DirectSession(
                project,
                report,
                model,
                memory=owner.memory,
                verify=verify,
                git=owner.git,
                auto_verify=owner.auto_verify.isChecked(),
                cancel=owner.stop,
            )
            owner.run_root, owner.run_report = owner.root, report
            source = owner.handoff.source if owner.handoff else ""
            set_origin(report, owner.handoff, owner.memory)
            session.notice = owner.memory_notice()
            session.keep = owner.keep
            if not owner.chat:
                entry = owner.handoff or SessionEntry(int(time.time()), "RelayProof", public(task)[:160],
                                                      str(owner.root or ""), "", "relayproof", str(owner.path))
                owner.chat = Chat(entry, owner.root, accepted_messages(owner.memory), owner.memory, keep=owner.keep)
            owner.chat.report_path = owner.path
            owner.last_chat = owner.chat
            owner.track_chat(owner.chat)
            owner.direct = session
            owner.clear_context()
    except (Halt, OSError, ValueError) as exc:
        owner.message(str(exc))
        return
    owner.running = True
    owner.stop.clear()
    before = len(session.report.steps)
    question = "多模型独立复审" if review else task
    if first:
        audit.begin(task, False, direct=True, memory=session.memory, source=source)
    else:
        audit.resume("多模型独立复审" if review else task, review)
        if follow:
            audit.input.clear()
    emit = owner.audit_event.emit

    def approve(files, diff, reasons):
        reply = Queue(maxsize=1)
        emit("approval", (project.diffs, reasons, reply))
        return reply.get() and not owner.stop.is_set()

    def update(report):
        slot = report.current
        if not slot:
            return
        step = report.steps[slot]
        emit(
            "step",
            (
                slot,
                report.models[slot],
                dict(step, notes=step["notes"].copy(), requests=tuple(step.get("requests", ()))),
                "",
                project.diff if project else "",
                report.cost,
            ),
        )

    def work():
        report = session.report
        report.on_update = update
        report.on_delta = lambda slot, value: emit("partial", (slot, value))
        if project:
            project.approve = approve
        try:
            if review:
                session.review(list(models.values()), budget=budget, efforts=efforts)
            else:
                session.turn(task, model=model, budget=budget, effort=effort)
            ok, message = True, report.message
        except Exception as exc:
            ok = False
            message = str(exc) if isinstance(exc, Halt) else f"运行异常 · {type(exc).__name__}"
        try:
            owner.chat.record(report, before, question, ok, message)
            if session.keep:
                remember(report, project.root if project else "", owner.chat.archive())
        except OSError:
            message += " · 历史摘要保存失败"
        emit("done", (ok, message))

    threading.Thread(target=work, daemon=True).start()


class Audit(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        layout = box(self, spacing=10, margin=(18, 12, 18, 0))
        self.chat_bar = QWidget()
        chat_line = box(self.chat_bar, True, 6)
        self.chat_title = label("", "strong")
        self.chat_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        chat_line.addWidget(self.chat_title, 1)
        self.context = button("", owner.edit_context, "link")
        self.save_local = QCheckBox("保存到本机")
        self.save_local.toggled.connect(owner.set_keep)
        self.setup = button("权限与验证", self.configure, "outline")
        self.latest = button("回到最新 ↓", self.jump_latest, "link")
        self.chat_back = button("返回首页", owner.go_home, "outline")
        for widget in (self.context, self.save_local, self.setup, self.latest, self.chat_back):
            chat_line.addWidget(widget)
        self.chat_bar.hide()
        layout.addWidget(self.chat_bar)
        progress = self.progress_bar = frame("card")
        row = box(progress, True, 7, 10)
        self.steps, self.arrows = [], []
        self.direct = False
        self.labels = STEPS
        for i, text in enumerate(STEPS):
            if i:
                self.arrows.append(label("→", "muted"))
                row.addWidget(self.arrows[-1])
            pill = label(text, "pending")
            pill.setAlignment(Qt.AlignCenter)
            self.steps.append(pill)
            row.addWidget(pill)
        row.addStretch()
        self.live_status = label("", "muted")
        self.live_status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.live_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.live_status, 3)
        self.proof = label("未验证", "badge")
        row.addWidget(self.proof)
        self.back = button("返回首页", owner.go_home, "outline")
        row.addWidget(self.back)
        layout.addWidget(progress)
        page = QWidget()
        center = box(page, True, margin=(6, 10, 6, 6))
        column = QWidget()
        column.setMaximumWidth(760)
        column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        center.addWidget(column)
        self.timeline = box(column, spacing=12)
        self.timeline.setAlignment(Qt.AlignTop)
        self.scroll = dialogs.scroll_area(page)
        layout.addWidget(self.scroll, 1)
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(self.follow_end)
        bar.valueChanged.connect(self.user_scroll)
        self.action = button("停止后续调用", self.action_clicked, "danger")
        layout.addWidget(self.action, 0, Qt.AlignCenter)
        self.pending = None
        self.dock = frame("composer")
        dock = box(self.dock, spacing=6, margin=(12, 9, 12, 9))
        self.input = QPlainTextEdit()
        self.input.setObjectName("followup")
        self.input.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.input.document().setDocumentMargin(4)
        self.scroll_delay = QTimer(self)
        self.scroll_delay.setSingleShot(True)
        self.scroll_delay.timeout.connect(self.scroll_latest)
        self.clock = QTimer(self)
        self.clock.setInterval(200)
        self.clock.timeout.connect(self.tick)
        self.live = None
        self.input.setPlaceholderText("继续追问或下达下一步要求…")
        self.input.setFixedHeight(48)
        dock.addWidget(self.input)
        controls = box(horizontal=True, spacing=6)
        self.switch_model = button("切换模型 ▾", owner.pick_direct)
        self.active_model = label("", "mono")
        self.review = button("交给多模型复审", lambda: start_direct(owner, review=True), "outline")
        self.send = button("发送  →", lambda: start_direct(owner, follow=True), "primary")
        self.send.setToolTip("Ctrl + Enter")
        controls.addWidget(self.switch_model)
        controls.addWidget(self.active_model)
        self.active_model.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.active_model.setMaximumWidth(180)
        controls.setStretch(1, 1)
        self.effort_btn = button("", lambda: dialogs.choose_effort(owner))
        controls.addWidget(self.effort_btn)
        controls.addWidget(button("预算", lambda: dialogs.budget(owner)))
        controls.addWidget(self.review)
        controls.addWidget(self.send)
        dock.addLayout(controls)
        layout.addWidget(self.dock)
        self.dock.hide()

    def configure(self):
        menu = dialogs.Sheet(self.owner, "对话设置")
        menu.body.addWidget(button("项目权限", lambda: dialogs.permissions(self.owner)))
        menu.body.addWidget(button("验证与保存", lambda: dialogs.verification(self.owner)))
        menu.body.addWidget(button("选择项目目录", self.owner.pick_root))
        menu.actions("完成")
        menu.exec_()

    def jump_latest(self):
        self.initial_context = False
        self.follow = True
        self.scroll_latest()
        self.scroll_delay.start(60)

    def show_history(self, chat):
        messages = chat.visible + chat.turns
        self.transcript = Transcript(self, messages)
        self.timeline.addWidget(self.transcript)
        title = " ".join(chat.entry.title.split())
        self.chat_title.setText(self.chat_title.fontMetrics().elidedText(title, Qt.ElideRight, 300))
        self.chat_title.setToolTip(title)
        self.chat_bar.show()
        self.progress_bar.hide()
        self.chat_back.setDisabled(self.owner.running)
        self.latest.setVisible(bool(messages))
        self.jump_latest()

    def open_chat(self, chat):
        owner = self.owner
        self.stop_clock()
        self.direct = True
        self.action.hide()
        self.review.hide()
        self.dock.show()
        self.input.setPlainText(chat.draft)
        self.input.moveCursor(self.input.textCursor().End)
        self.input.setPlaceholderText("输入下一条消息…")
        owner.stack.setCurrentWidget(self)
        while self.timeline.count():
            self.timeline.takeAt(0).widget().deleteLater()
        self.show_history(chat)
        owner.status.setText(chat.entry.source + " · 对话")
        style_as(owner.status, "badge")
        owner.message("历史消息仅供回看，点击「发送上下文」可核对带入内容。")
        self.input.setFocus()

    def scroll_latest(self):
        bar = self.scroll.verticalScrollBar()
        self.follow_end(0, bar.maximum())

    def follow_end(self, minimum, maximum):
        if getattr(self, "follow", True) and not getattr(self, "initial_context", False):
            self.scroll.verticalScrollBar().setValue(maximum)

    def user_scroll(self, value):
        self.follow = self.scroll.verticalScrollBar().maximum() - value < 40
        if value:
            self.initial_context = False

    def tick(self):
        if self.live:
            slot, pieces, start, status = self.live
            elapsed = time.monotonic() - start
            self.live_status.setText(f"{status} · {elapsed:.1f}s")
            self.parts[slot][1].setText("  ·  ".join([*pieces, status, f"{elapsed:.1f}s"]))

    def stop_clock(self):
        self.clock.stop()
        self.live_status.clear()
        self.live = None

    def resume(self, task, review):
        owner = self.owner
        owner.export_btn.hide()
        owner.report_btn.setDisabled(True)
        owner.api.setDisabled(True)
        owner.status.setText("●  协作中")
        style_as(owner.status, "badge")
        owner.pulse.start()
        self.back.setDisabled(True)
        self.chat_back.setDisabled(True)
        owner.settings.setDisabled(True)
        self.dock.hide()
        self.action.show()
        self.action.setEnabled(True)
        self.action.setText("停止后续调用")
        self.exit_code = None
        self.proof.show()
        self.proof.setText("待复审" if review else "未验证")
        style_as(self.proof, "badge")
        self.steps[1].setToolTip("")
        self.labels = ("提交", "复审", "完成") if review else ("执行", "实测", "完成")
        self.progress(0)
        self.follow = True
        self.sequence += 1
        self.timeline.addWidget(message_row("用户", public(task)))
        owner.message("正在独立复审" if review else "正在执行下一轮")

    def begin(self, task, sample, direct=False, memory="", source=""):
        self.stop_clock()
        self.scroll_delay.stop()
        self.proof.show()
        self.direct = direct
        self.chat_bar.setVisible(direct)
        self.progress_bar.setVisible(not direct)
        self.steps[1].setToolTip("")
        self.sequence = 1
        self.labels = ("执行", "实测", "完成") if direct else STEPS
        for i, pill in enumerate(self.steps):
            pill.setVisible(i < len(self.labels))
        for i, arrow in enumerate(self.arrows):
            arrow.setVisible(i < len(self.labels) - 1)
        self.action.show()
        self.dock.hide()
        self.input.clear()
        owner = self.owner
        for widget in owner.config:
            widget.setDisabled(True)
        owner.export_btn.hide()
        owner.report_btn.setDisabled(True)
        self.back.setDisabled(True)
        owner.stack.setCurrentWidget(self)
        owner.status.setText("●  协作中")
        style_as(owner.status, "badge")
        owner.pulse.start()
        owner.message("本次配置已锁定")
        if sample:
            owner.breadcrumb.setText("离线示例  /  colors.json")
        while self.timeline.count():
            self.timeline.takeAt(0).widget().deleteLater()
        self.parts = {}
        self.usage = {}
        self.current = -1
        self.records = {}
        self.exit_code = None
        self.pending = None
        self.approval = None
        self.proof.setText("未验证")
        style_as(self.proof, "badge")
        self.action.setEnabled(True)
        self.action.setText("停止后续调用")
        style_as(self.action, "danger")
        self.meta = label("OFFLINE DEMO" if sample else "LIVE RELAY", "muted")
        if direct:
            self.meta.setText("单模型接着干")
        self.mode = self.meta.text()
        if direct and owner.chat:
            self.show_history(owner.chat)
            self.timeline.addWidget(self.meta)
            self.meta.hide()
            self.timeline.addWidget(message_row("用户", public(task)))
        else:
            self.timeline.addWidget(self.meta)
            if memory:
                add_context(self.timeline, memory, source)
            self.timeline.addWidget(TaskTitle(public(task)))
        self.read_btn = button(
            "离线示例 · colors.json · 未发送" if sample else "正在准备发送上下文…", self.toggle_read, "side"
        )
        self.read_btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.timeline.addWidget(self.read_btn)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        if sample:
            self.details.setPlainText("本机演示 · colors.json · 未调用外部模型")
        self.details.setMaximumHeight(145)
        self.details.hide()
        self.timeline.addWidget(self.details)
        self.progress(0)
        self.scroll.verticalScrollBar().setValue(0)
        self.follow = direct or not memory
        self.initial_context = bool(memory and not direct)
        if direct:
            self.jump_latest()

    def toggle_read(self):
        self.details.setVisible(self.details.isHidden())

    def progress(self, index, failed=False):
        self.current = index
        for i, pill in enumerate(self.steps[: len(self.labels)]):
            if "跳过" in self.labels[i]:
                style_as(pill, "badge")
                pill.setText(self.labels[i])
                continue
            name = "ok" if i < index else "pending"
            if i == index:
                name = "err" if failed else "current"
            style_as(pill, name)
            pill.setText(("✓  " if i < index else "") + self.labels[i])

    def card(self, key, title, body, style="card", markdown=False):
        if markdown and self.direct and style == "card":
            style = "chatAnswer"
        if key not in self.parts:
            container = frame(style)
            layout = box(container, spacing=6, margin=0 if style == "chatAnswer" else (16, 12, 16, 14))
            head = label(title, "muted" if style == "chatAnswer" else "strong", True)
            text = Answer() if markdown else label(body, "copy", True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            for item in (head, text):
                item.setMinimumWidth(1)
                item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                layout.addWidget(item)
            self.timeline.addWidget(container)
            self.parts[key] = container, head, text
        container, head, text = self.parts[key]
        style_as(container, style)
        head.setText(title)
        if isinstance(text, Answer):
            text.render(body)
        else:
            text.setText(body)
        if style == "change":
            style_as(text, "mono")

    def render_step(self, slot, model, step, planning, diff, cost):
        self.stop_clock()
        notes = step["notes"]
        if self.direct and stage(slot) == "Verify":
            if not notes:
                return
            if "已跳过" in notes[0]:
                self.proof.setText(notes[0])
                self.proof.hide()
                self.labels = ("执行", "实测 · 跳过", "完成")
                self.steps[1].setToolTip(notes[0])
                self.progress(1)
                return
        index = ROLES.index(stage(slot))
        if self.direct:
            index = 0 if stage(slot) == "Execute" else 1
        if index != self.current:
            self.progress(index)
        requests = step.get("requests")
        if requests and self.records.get(slot) != requests:
            self.records[slot] = requests
            records = [(role_name(key), r) for key, group in self.records.items() for r in group]
            summary = context_usage.summary(requests[-1])
            self.read_btn.setToolTip(summary + "\n展开全部请求明细")
            self.read_btn.setText(self.read_btn.fontMetrics().elidedText(summary, Qt.ElideRight, 660) + "   ▾")
            self.details.setPlainText(context_usage.details(records))
        if stage(slot) == "Verify":
            for line in notes:
                if line.startswith("Verification exit "):
                    self.exit_code = int(line.split()[-1])
            name = "card"
            if self.exit_code is not None:
                name = "passed" if not self.exit_code else "failed"
                self.proof.setText(f"退出码 {self.exit_code}")
                style_as(self.proof, "ok" if not self.exit_code else "err")
            result = (
                "\n".join(notes)
                .replace("Built-in example check", "内置示例检查")
                .replace("Verification exit ", "验证退出码 ")
            )
            self.card(slot, "本地实测  ·  本机", result or "正在运行验证…", name)
            return
        pieces = [role_name(slot), "离线示例" if model == "scripted" else model]
        if step.get("effort", "default") != "default":
            pieces.append("推理 " + EFFORTS[step["effort"]])
        if step["returned"] and step["returned"] != model:
            pieces.append("返回 " + step["returned"])
        if step["parents"]:
            pieces.append("接收 " + " / ".join(role_name(p) for p in step["parents"]))
        if step["tokens"]:
            sent, received = step["tokens"]
            pieces.append(f"↑ {sent:,}  ↓ {received:,}")
            self.usage[slot] = sent + received
        self.meta.setText(
            self.mode
            + f"    ·    Token {sum(self.usage.values()) if self.usage else '—'}"
            + ("    ·    估价 " + cost if cost else "")
        )
        waiting = not notes and not step.get("stopped")
        status = "正在准备请求"
        if requests:
            status = "正在等待回复" if len(requests) == 1 else f"已追加读取 {len(requests) - 1} 次，正在等待回复"
            if requests[-1]["complete"]:
                status = "正在处理回复"
        self.card(
            slot,
            "  ·  ".join([*pieces, f"{step['elapsed']:.1f}s"]),
            notes[0] if notes else status + "…",
            "failed" if step.get("stopped") else "card",
            markdown=True,
        )
        if waiting and not self.owner.stop.is_set():
            self.live = (slot, pieces, step["start"], status)
            self.tick()
            self.clock.start()
        if planning and "planning" not in self.parts:
            self.card("planning", "规划结论", planning)
        if stage(slot) == "Execute" and len(notes) > 1:
            description = "\n".join(notes[1:]).replace("Changed: ", "改动文件  ·  ")
            self.card(
                "changes" + slot,
                "文件改动   ·   已写入",
                description if self.direct else public(diff) + "\n" + description,
                "change",
            )

    def ask(self, diffs, reasons, reply):
        if self.owner.stop.is_set():
            reply.put(False)
            return
        if self.live:
            self.live = (*self.live[:3], "等待写入批准")
            self.tick()
        self.pending = reply
        self.approval = frame("approval")
        form = box(self.approval, spacing=10, margin=16)
        form.addWidget(label("等待写入批准  ·  " + ("、".join(reasons) or "请求批准"), "strong", True))
        self.diffs = list(diffs.items())
        self.diff_index = 0
        self.file_label = label("", "mono", True)
        form.addWidget(self.file_label)
        view = QPlainTextEdit()
        self.preview = view
        self.display_diff()
        view.setObjectName("diff")
        view.setReadOnly(True)
        view.setMinimumHeight(160)
        form.addWidget(view)
        multiple = len(diffs) > 1
        if multiple:
            form.addWidget(label("全部文件批准后统一写入。拒绝任一文件将取消本次所有改动。", "muted", True))
        row = box(horizontal=True)
        row.addWidget(button("拒绝", lambda: self.answer(False), "danger"))
        row.addStretch()
        if multiple:
            row.addWidget(button("本次全部批准", lambda: self.answer(True)))
        row.addWidget(button("批准此文件" if multiple else "批准写入", self.approve_one, "primary"))
        form.addLayout(row)
        self.timeline.addWidget(self.approval)
        self.follow = True
        QTimer.singleShot(80, self.show_approval)

    def display_diff(self):
        name, diff = self.diffs[self.diff_index]
        self.file_label.setText(f"{name} · {self.diff_index + 1} / {len(self.diffs)}")
        self.preview.setPlainText(diff)

    def approve_one(self):
        self.diff_index += 1
        if self.diff_index < len(self.diffs):
            self.display_diff()
        else:
            self.answer(True)

    def show_approval(self):
        if self.pending:
            self.scroll.ensureWidgetVisible(self.approval, 12, 12)

    def answer(self, allowed):
        if self.pending:
            self.pending.put(allowed)
            self.pending = None
            self.approval.hide()
            self.approval.deleteLater()
            self.card(f"decision{self.sequence}", "审批记录", "已批准本次改动" if allowed else "已拒绝，未写入文件")

    def process(self, kind, data):
        if self.initial_context and (kind in {"partial", "approval", "done"} or (kind == "step" and data[2]["notes"])):
            self.initial_context = False
            self.follow = True
        follow = (not self.initial_context and self.follow) or kind == "approval"
        if kind == "report":
            self.owner.run_report = data
        elif kind == "step":
            self.render_step(*data)
        elif kind == "partial":
            slot, body = data
            if self.live and self.live[0] == slot:
                self.live = (*self.live[:3], "正在接收回复")
                self.tick()
                self.parts[slot][2].render(body)
        elif kind == "approval":
            self.ask(*data)
        elif kind == "done":
            self.finish(*data)
        if follow:
            self.scroll_delay.start(35)

    def finish(self, ok, reason):
        self.stop_clock()
        owner = self.owner
        owner.pulse.stop()
        owner.running = False
        for widget in owner.config:
            widget.setEnabled(True)
        self.back.setEnabled(True)
        owner.report_btn.setEnabled(owner.path.is_file())
        owner.export_btn.setVisible(owner.run_report is not None)
        if self.direct:
            owner.settings.setEnabled(True)
            owner.folder_btn.setDisabled(True)
            owner.scope_btn.setDisabled(True)
            self.chat_back.setEnabled(True)
            self.latest.show()
            self.progress(3 if ok else self.current, not ok)
            owner.status.setText(("复审通过" if self.labels[1] == "复审" else "本轮完成") if ok else "本轮停止")
            style_as(owner.status, "ok" if ok else "err")
            owner.message(reason)
            if not ok:
                self.card(f"error{self.sequence}", "本轮停止", reason, "failed")
            if self.labels[1] == "复审":
                self.proof.setText("复审通过" if ok else "复审未通过")
            if not ok and self.labels[1] != "复审" and owner.direct.retry_task:
                self.input.setPlainText(owner.direct.retry_task)
                self.input.selectAll()
            self.action.hide()
            self.review.setVisible(bool(owner.direct.changes))
            self.dock.show()
            self.input.setPlaceholderText("继续追问或下达下一步要求…")
            self.input.horizontalScrollBar().setValue(0)
            self.input.setFocus()
            return
        if owner.run_report and owner.run_root:
            report = owner.run_report
            entry = SessionEntry(int(time.time()), "RelayProof", report.task[:160], str(owner.run_root),
                                 "", "relayproof", str(owner.path))
            messages = [("用户", report.task)]
            for slot, step in report.steps.items():
                if not slot.startswith("Verify") and step["notes"]:
                    messages.append(("助手", f"**{role_name(slot)}**\n\n" + public(step["notes"][0])))
            owner.last_chat = Chat(entry, owner.run_root, messages, format_handoff(entry, messages),
                                   keep=owner.keep, report_path=owner.path)
            owner.track_chat(owner.last_chat)
        self.progress(5 if ok else self.current, not ok)
        stopped = owner.stop.is_set() or "拒绝写入" in reason
        owner.status.setText("复审通过" if ok else ("已中止" if stopped else "运行异常"))
        style_as(owner.status, "ok" if ok else "err")
        owner.message("改动已通过本地验证和独立检查" if ok else reason)
        if not ok:
            self.card("error", owner.status.text(), reason, "failed")
        self.action.setEnabled(True)
        self.action.setText("发起下一次协作  →")
        style_as(self.action, "primary")

    def cancel(self):
        self.stop_clock()
        self.owner.stop.set()
        self.answer(False)
        self.action.setDisabled(True)
        self.action.setText("正在停止…")
        self.owner.message("本次配置已锁定 · 当前步骤完成后停止")

    def action_clicked(self):
        if self.owner.running:
            self.cancel()
        else:
            self.owner.new_task()
