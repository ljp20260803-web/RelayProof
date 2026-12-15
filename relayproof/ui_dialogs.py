"""Qt configuration sheets. Project and provider state is committed on confirmation."""

import os
import subprocess

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from . import handoff as transfer
from .budget import amount
from .desktop import PROVIDERS
from .exchange import EFFORTS, ENDPOINTS, route
from .planning import MODES, round_count
from .profile import (
    activate,
    extract_handoff,
    open_bundle,
    previous,
    session_index,
    store_key,
)
from .project import ACCESS, EXCLUSIONS, FILE_EXCLUSIONS, index_project
from .report import public, role_name, stage
from .sessions import with_log_status
from .ui_theme import box, button, frame, label, refresh_icons, shadow
from .workflow import PROMPTS, Halt

LABELS = {value: key for key, value in PROVIDERS.items()}


def combo(items, value):
    control = QComboBox()
    control.addItems(list(items))
    control.setCurrentText(value)
    return control


def scroll_area(content, height=280):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(content)
    scroll.setMinimumHeight(height)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return scroll


class Sheet(QDialog):
    def __init__(self, owner, title, width=540):
        super().__init__(owner, Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(title)
        self.owner = owner
        self.dark = owner.dark
        self.setFixedWidth(width + 64)
        surface = frame("modal")
        box(self, margin=32).addWidget(surface)
        shadow(surface, owner.dark, 48, 12, 45)
        self.body = box(surface, spacing=14, margin=24)
        bar = box(horizontal=True)
        bar.addWidget(label(title, "title"), 1)
        bar.addWidget(button("", self.reject, "link", "close"))
        self.body.addLayout(bar)
        self.error = label("", "muted", True)
        self.error.hide()

    def show_error(self, text):
        self.error.setText(str(text))
        self.error.show()
        self.adjustSize()

    def actions(self, accept="确定", apply=None, extras=()):
        self.body.addWidget(self.error)
        row = box(horizontal=True)
        for item in extras:
            row.addWidget(item)
        row.addStretch()
        row.addWidget(button("取消", self.reject, "outline"))

        def submit():
            try:
                if apply and apply() is False:
                    return
                self.accept()
            except (Halt, ValueError, OSError, ImportError, subprocess.SubprocessError) as exc:
                self.show_error(str(exc) if isinstance(exc, Halt) else "请检查输入和本机权限")

        self.submit_btn = button(accept, submit, "primary")
        row.addWidget(self.submit_btn)
        self.body.addLayout(row)

    def exec_(self):
        overlay = QWidget(self.parentWidget())
        overlay.setGeometry(self.parentWidget().rect())
        overlay.setStyleSheet("background:rgba(8,12,20,63);")
        overlay.show()
        refresh_icons(self, self.owner.dark)
        try:
            return super().exec_()
        finally:
            overlay.deleteLater()
            self.deleteLater()


def confirm(owner, title, details, action, warning=""):
    dialog = Sheet(owner, title, 595)
    if warning:
        dialog.body.addWidget(label(warning, "warn", True))
    text = label(details, "copy", True)
    text.setTextInteractionFlags(Qt.TextSelectableByMouse)
    text.setMaximumWidth(540)
    dialog.body.addWidget(scroll_area(text, min(385, max(90, text.heightForWidth(525) + 18))))
    dialog.actions(action)
    return dialog.exec_()


def unlock(owner, path):
    dialog = Sheet(owner, "私人配置")
    field = QLineEdit()
    field.setEchoMode(QLineEdit.Password)
    field.setPlaceholderText("输入解锁码，载入本次会话")
    dialog.body.addWidget(field)

    def apply():
        with path.open("rb") as stream:
            keys = open_bundle(stream.read(16385), field.text())
        for provider, value in keys.items():
            if not os.getenv(ENDPOINTS[provider][1]):
                activate(provider, value)
        field.clear()

    dialog.actions("解锁", apply)
    field.returnPressed.connect(lambda: dialog.submit_btn.click())
    dialog.exec_()


def permissions(owner):
    dialog = Sheet(owner, "项目权限", 465)
    descriptions = [
        "写入前预览差异，由你批准或拒绝。",
        "普通修改自动写入，风险改动仍需批准。",
        "自动写入当前项目内所有允许的改动。",
    ]

    def select(mode):
        if mode == "full":
            if not owner.root:
                dialog.show_error("请先选择项目目录")
                return
            if owner.root not in owner.full_confirmed:
                if not confirm(
                    dialog.owner,
                    "开启完全访问？",
                    f"{owner.root}\n\n模型提出的文件改动将直接写入此项目。排除规则仍然生效。",
                    "确认开启",
                    "本项目将跳过写入审批",
                ):
                    return
                owner.full_confirmed.add(owner.root)
        owner.access = mode
        owner.update_controls()
        dialog.accept()

    for (key, name), description in zip(ACCESS.items(), descriptions):
        title = name + ("     ✓" if owner.access == key else "")
        row = button("", lambda k=key: select(k), "warn" if key == "full" else "side")
        row.setProperty("choice", True)
        row.setFixedHeight(69)
        layout = box(row, spacing=2, margin=(12, 5, 12, 5))
        for text, style in ((title, "strong"), (description, "muted")):
            line = label(text, style)
            if key == "full":
                line.setStyleSheet("color:#CF850E")
            layout.addWidget(line)
        dialog.body.addWidget(row)
    dialog.body.addWidget(dialog.error)
    dialog.exec_()


def effort_control(initial, change):
    control = frame("segment")
    row = box(control, True, 2, 3)
    buttons = {}

    def select(key):
        for value, btn in buttons.items():
            btn.setChecked(value == key)
        change(key)

    for key, text in EFFORTS.items():
        choice = button(text, lambda k=key: select(k), "segment")
        choice.setCheckable(True)
        choice.setChecked(key == initial)
        buttons[key] = choice
        row.addWidget(choice)
    return control


def choose_effort(owner):
    dialog = Sheet(owner, "推理强度", 475)

    def apply(key):
        owner.set_direct_effort(key)
        dialog.accept()

    dialog.body.addWidget(effort_control(owner.direct_effort, apply))
    dialog.body.addWidget(label("默认由模型决定。更高档位可能增加用量和等待时间。", "muted", True))
    dialog.exec_()


def model_picker(owner, parent, models, slot, single=False, efforts=None):
    dialog = Sheet(parent, "选择模型 · " + role_name(slot), 550)
    provider, current = route(models[slot])
    site = combo(PROVIDERS, LABELS[provider])
    query = QLineEdit()
    query.setPlaceholderText("搜索模型")
    results = QListWidget()
    results.setMinimumHeight(162)
    count = label("", "muted")
    entry = QLineEdit(current)
    entry.setPlaceholderText("或直接输入完整模型 ID")
    bar = box(horizontal=True)
    bar.addWidget(site, 1)
    bar.addWidget(button("刷新目录", lambda: owner.load(PROVIDERS[site.currentText()])))
    dialog.body.addLayout(bar)
    for item in (query, count, results, entry):
        dialog.body.addWidget(item)

    direct = single and slot == "Execute" and efforts is None
    if efforts is None:
        efforts = owner.efforts
    chosen = owner.direct_effort if direct else efforts.get(slot, "default")

    def select_effort(key):
        nonlocal chosen
        chosen = key

    intensity = box(horizontal=True, spacing=6)
    intensity.addWidget(label("推理强度", "muted"))
    intensity.addStretch()
    intensity.addWidget(effort_control(chosen, select_effort))
    dialog.body.addLayout(intensity)

    def populate(filter_changed=False):
        key = PROVIDERS[site.currentText()]
        names = owner.catalogs.get(key, [])
        items = names or list(dict.fromkeys(route(m)[1] for m in models.values() if route(m)[0] == key))
        hits = [n for n in items if query.text().lower() in n.lower()]
        results.clear()
        results.addItems(hits)
        if filter_changed or not entry.text():
            entry.setText(hits[0] if hits else "")
        if entry.text() in hits:
            results.setCurrentRow(hits.index(entry.text()))
        status = owner.catalog_status.get(key, "")
        if status and names:
            count.setText(f"本机缓存 {len(hits)} / {len(names)}  ·  {status}")
        elif status:
            count.setText(status + (" · 仅显示已选 ID" if items else ""))
        else:
            count.setText(f"{len(hits)} / {len(items)} 个模型" if names else "等待平台目录")
        count.setToolTip(count.text())

    def change():
        entry.clear()
        query.clear()
        populate()
        current_key = PROVIDERS[site.currentText()]
        if current_key not in owner.catalogs or owner.catalog_status.get(current_key):
            owner.load(current_key)

    site.currentTextChanged.connect(change)
    query.textChanged.connect(lambda _: populate(filter_changed=True))
    results.itemClicked.connect(lambda item: entry.setText(item.text()))

    def choose(item):
        entry.setText(item.text())
        dialog.submit_btn.click()

    def apply(add=False):
        name = entry.text().strip()
        if not name or not name.isprintable() or len(name) > 256 or name.startswith("-") or public(name) != name:
            raise Halt("请输入有效模型 ID")
        value = PROVIDERS[site.currentText()] + ":" + name
        role = stage(slot)
        if any(v == value and stage(k) == role and (add or k != slot) for k, v in models.items()):
            raise Halt("同一阶段已使用该模型")
        target = slot
        if add:
            number = 2
            while f"{role}_{number}" in models:
                number += 1
            target = f"{role}_{number}"
        models[target] = value
        if direct:
            owner.set_direct_effort(chosen)
        else:
            efforts[target] = chosen

    def append():
        try:
            apply(True)
            dialog.accept()
        except Halt as exc:
            dialog.show_error(exc)

    dialog.actions("使用模型", apply, [] if single else [button("＋ 追加并行模型", append)])
    results.itemDoubleClicked.connect(choose)
    entry.returnPressed.connect(dialog.submit_btn.click)
    owner.catalog_changed.connect(populate)
    populate()
    if provider not in owner.catalogs or owner.catalog_status.get(provider):
        owner.load(provider)
    try:
        return dialog.exec_()
    finally:
        owner.catalog_changed.disconnect(populate)


def orchestration(owner):
    dialog = Sheet(owner, "完整编排与轮数", 660)
    models = owner.models.copy()
    efforts = owner.efforts.copy()
    row = box(horizontal=True)
    mode = combo(MODES, owner.mode)
    custom = QSpinBox()
    custom.setRange(1, 99)
    custom.setValue(owner.rounds)
    summary = label("", "muted")
    for item in (mode, custom, summary):
        row.addWidget(item)
    row.addStretch()
    row.addWidget(button("刷新目录", lambda: owner.refresh_catalogs(models)))
    dialog.body.addLayout(row)

    def count():
        custom.setVisible(mode.currentText() == MODES[3])
        rounds = round_count(mode.currentText(), custom.text())
        summary.setText(owner.count(models, rounds))

    mode.currentTextChanged.connect(count)
    custom.valueChanged.connect(count)
    area = QWidget()
    layout = box(area, spacing=6, margin=(0, 0, 8, 0))

    def edit(slot):
        if model_picker(owner, dialog, models, slot, efforts=efforts):
            build()

    def remove(slot):
        del models[slot]
        efforts.pop(slot, None)
        build()

    def build():
        while layout.count():
            item = layout.takeAt(0).widget()
            if item:
                item.deleteLater()
        for role in PROMPTS:
            for key in [k for k in models if stage(k) == role]:
                provider, name = route(models[key])
                line = QWidget()
                fields = box(line, True, 6)
                for text, width in [(role_name(key), 104), (LABELS[provider], 85)]:
                    field = label(text, "strong" if width == 104 else "muted")
                    field.setFixedWidth(width)
                    fields.addWidget(field)
                level = efforts.get(key, "default")
                prefix = f"〔{EFFORTS[level]}〕 " if level != "default" else ""
                model = button(prefix + name, lambda k=key: edit(k), "side")
                model.setMinimumWidth(0)
                model.setToolTip(name)
                model.setSizePolicy(model.sizePolicy().Ignored, model.sizePolicy().Preferred)
                fields.addWidget(model, 1)
                if key == role:
                    fields.addWidget(button("编辑 / ＋", lambda k=key: edit(k), "link"))
                else:
                    fields.addWidget(button("移除", lambda k=key: remove(k), "link"))
                fields.itemAt(3).widget().setFixedWidth(74)
                layout.addWidget(line)
        layout.addStretch()
        count()

    build()
    dialog.body.addWidget(scroll_area(area, 245))
    feedback = label("", "muted", True)
    dialog.body.addWidget(feedback)

    def status():
        feedback.setText(
            "  ".join(owner.catalog_status.values())
            or "已缓存 " + str(sum(map(len, owner.catalogs.values()))) + " 个模型"
        )

    owner.catalog_changed.connect(status)

    def apply():
        owner.rounds = round_count(mode.currentText(), custom.text())
        owner.mode = mode.currentText()
        owner.set_models(models, efforts)

    dialog.actions("应用编排", apply)
    try:
        dialog.exec_()
    finally:
        owner.catalog_changed.disconnect(status)


def verification(owner):
    dialog = Sheet(owner, "验证与保存")
    check = QLineEdit(owner.verify)
    check.setPlaceholderText("留空使用内置语法检查，或输入验证命令")
    git = QCheckBox("额外核对 Git 工作区")
    git.setChecked(owner.git)
    keep = QCheckBox("在本机保存本次协作")
    keep.setChecked(owner.keep)
    for item in (check, label("内置检查支持 Python、JSON、TOML。自定义命令以本机权限执行。", "muted", True), git, keep):
        dialog.body.addWidget(item)

    def apply():
        owner.verify = check.text().strip()
        owner.git = git.isChecked()
        owner.keep = keep.isChecked()
        owner.update_controls()

    dialog.actions("保存", apply)
    dialog.exec_()


def budget(owner):
    dialog = Sheet(owner, "预算与估价", 555)
    area = QWidget()
    form = QFormLayout(area)
    fields = {}
    for key, title, value in [
        ("cap", "费用上限", owner.cap),
        ("tokens", "Token 上限", owner.tokens),
        ("limit", "读取预算（KB）", owner.limit),
    ]:
        fields[key] = QLineEdit(str(value))
        form.addRow(title, fields[key])
    if owner.single:
        fields["direct"] = QLineEdit(owner.direct_rate)
        form.addRow("主力模型 · 每次估价", fields["direct"])
        form.addRow(label("单模型每次追问或复审单独计算上限。复审沿用下方各槽位估价。", "muted", True))
    for slot in owner.models:
        fields[slot] = QLineEdit(owner.rates.get(slot, "0"))
        form.addRow(role_name(slot) + " · 每次估价", fields[slot])
    dialog.body.addWidget(scroll_area(area, 320))
    dialog.body.addWidget(
        label("费用和 Token 上限填 0 表示不限。按次估价不代表账单，追加读取也会产生调用。", "muted", True)
    )

    def apply():
        values = {k: v.text().strip() for k, v in fields.items()}
        if not values["tokens"].isdecimal() or not values["limit"].isdecimal() or int(values["limit"]) < 1:
            raise Halt("Token 上限应为非负整数，读取预算应为正整数")
        for key in ["cap", *owner.models]:
            amount(values[key])
        if owner.single:
            amount(values["direct"])
            owner.direct_rate = values["direct"]
        owner.cap = values["cap"]
        owner.tokens = values["tokens"]
        owner.limit = int(values["limit"])
        owner.rates = {slot: values[slot] for slot in owner.models}
        owner.update_controls()

    dialog.actions("保存预算", apply)
    dialog.exec_()


def connections(owner):
    dialog = Sheet(owner, "API 平台连接")
    site = combo([LABELS[k] for k in ENDPOINTS], "OpenAI API")
    state = label("", "muted")
    key = QLineEdit()
    key.setEchoMode(QLineEdit.Password)
    key.setPlaceholderText("输入 API 密钥")
    keep = QCheckBox("保存至本机系统密钥库")
    keep.setToolTip("下次启动会自动载入，已有环境变量优先")

    def provider():
        return PROVIDERS[site.currentText()]

    def status():
        key.clear()
        keep.setChecked(False)
        state.setText("已载入密钥" if os.getenv(ENDPOINTS[provider()][1]) else "尚未载入密钥")
        owner.key_status()

    def manage(remove=False):
        try:
            if remove:
                if not confirm(owner, "移除密钥", f"从系统密钥库和本次会话移除 {site.currentText()} 密钥？", "移除"):
                    return
                store_key(provider(), "")
                os.environ.pop(ENDPOINTS[provider()][1], None)
            else:
                saved = store_key(provider())
                if not saved:
                    raise Halt("这个平台尚未保存密钥")
                activate(provider(), saved)
            owner.reset_catalog(provider())
            status()
        except (Halt, OSError, subprocess.SubprocessError) as exc:
            dialog.show_error(str(exc))

    site.currentTextChanged.connect(status)
    status()
    for item in (site, state, key, keep):
        dialog.body.addWidget(item)

    def apply():
        name = provider()
        variable = ENDPOINTS[name][1]
        previous_key = os.getenv(variable)
        if key.text().strip():
            activate(name, key.text().strip())
        if keep.isChecked():
            value = os.getenv(variable)
            if not value:
                raise Halt("请输入密钥")
            try:
                store_key(name, value)
            except (Halt, OSError, subprocess.SubprocessError):
                if previous_key is None:
                    os.environ.pop(variable, None)
                else:
                    os.environ[variable] = previous_key
                raise
        owner.reset_catalog(name)
        status()

    dialog.actions("应用", apply, [button("读取已保存", manage), button("移除", lambda: manage(True), "danger")])
    dialog.exec_()


def handoff_preview(owner, entry, existing=""):
    """Commit only the text that the user previewed. Never restore removed text on reopen."""
    dialog = Sheet(owner, "接力上下文预览", 690)
    result = []
    caps = [2000, 4000, 8000]
    initial = 8000 if len(existing) > 4000 else 4000
    limit = combo([f"{n:,} 字" for n in caps], f"{initial:,} 字")
    count = label("", "muted")
    row = box(horizontal=True)
    row.addWidget(label(entry.source, "badge"))
    row.addWidget(count, 1)
    row.addWidget(limit)
    dialog.body.addLayout(row)
    editor = QPlainTextEdit()
    editor.setMinimumHeight(295)
    dialog.body.addWidget(editor)
    dialog.body.addWidget(
        label("已过滤思考过程和工具日志。请检查敏感内容，确认后仅在本次会话发送给所选模型。", "muted", True)
    )
    draft = [existing or None]

    def update():
        text = editor.toPlainText()
        count.setText(f"当前 {len(text):,} 字")
        if editor.document().isModified():
            draft[0] = text

    def resize():
        cap = caps[limit.currentIndex()]
        if draft[0] is not None:
            value = draft[0]
            if len(value) > cap:
                value = value[: cap // 4] + "…（已裁剪）" + value[-(cap - cap // 4 - 6) :]
        else:
            value = extract_handoff(entry, cap)
        editor.blockSignals(True)
        editor.setPlainText(value)
        editor.document().setModified(False)
        editor.blockSignals(False)
        update()

    def apply():
        value = editor.toPlainText().strip()
        if not value or len(value) > caps[limit.currentIndex()]:
            raise Halt("请填写接力内容，并控制在所选字数以内")
        result.append(value)

    def resize_safe():
        try:
            resize()
        except Halt as exc:
            dialog.show_error(exc)

    editor.textChanged.connect(update)
    limit.currentIndexChanged.connect(resize_safe)
    dialog.actions("确认带入", apply)
    resize()
    return result[0] if dialog.exec_() and result else None


def tasks(owner, source="antigravity"):
    from .ui_sessions import SessionPicker

    dialog = Sheet(owner, "按名称选任务", 900)
    dialog.setFixedHeight(min(660, dialog.screen().availableGeometry().height()))
    entries = with_log_status(session_index(include_branches=True))
    SessionPicker(dialog, entries, source)
    dialog.exec_()


def history(owner):
    if owner.handoff:
        owner.edit_context()
        return
    if not owner.root:
        owner.message("请先选择项目目录")
        return
    try:
        path, summary = previous(owner.root)
    except (OSError, Halt) as exc:
        owner.message(str(exc))
        return
    dialog = Sheet(owner, "上次协作摘要", 635)
    text = QPlainTextEdit(owner.memory or summary)
    text.setMinimumHeight(290)
    dialog.body.addWidget(text)
    dialog.body.addWidget(label("最多带入 1,200 字，可编辑后再确认。", "muted"))

    def set_memory(value):
        if len(value) > 1200:
            raise Halt("摘要超过 1,200 字，请精简")
        owner.memory = value
        owner.update_controls()
        dialog.accept()

    dialog.actions(
        "带入摘要",
        lambda: set_memory(text.toPlainText()),
        [button("上次报告", lambda: owner.open_report(path)), button("不带入", lambda: set_memory(""))],
    )
    dialog.exec_()


def exclusions(owner):
    if not owner.root:
        owner.pick_root()
        if not owner.root:
            return
    dialog = Sheet(owner, "排除项管理", 605)
    dialog.body.addWidget(label("默认排除规则", "strong"))
    dialog.body.addWidget(
        label(
            "\n".join("  ".join(group) for group in EXCLUSIONS) + "\n" + "、".join(FILE_EXCLUSIONS) + "及忽略项",
            "muted",
            True,
        )
    )
    editor = QPlainTextEdit("\n".join(owner.excludes))
    editor.setPlaceholderText("每行一条项目相对路径或通配符，例如 logs/ 或 *.local")
    editor.setMaximumHeight(115)
    dialog.body.addWidget(editor)
    info = label("", "muted", True)
    dialog.body.addWidget(info)

    def patterns():
        return [s.strip() for s in editor.toPlainText().splitlines() if s.strip()]

    def preview():
        try:
            entries = index_project(owner.root, patterns())
            info.setText(f"可读 {len(entries):,} 个文件 · {sum(v.size for v in entries.values()):,} 字节")
        except (Halt, OSError, ValueError) as exc:
            info.setText(str(exc))

    preview()

    def apply():
        index_project(owner.root, patterns())
        owner.save_excludes(patterns())

    dialog.actions("保存规则", apply, [button("更新预览", preview)])
    dialog.exec_()


def export_handoff(owner):
    """Let the user choose between clipboard-only and a reviewed local file."""
    if owner.running or not owner.run_report:
        return
    root = owner.run_root
    dialog = Sheet(owner, "交回官方", 720)
    dialog.body.addWidget(
        label(str(root / transfer.FILENAME) if root else "未选择项目，可直接复制交接内容。", "mono", True)
    )
    editor = QPlainTextEdit(transfer.render_handoff(owner.run_report))
    editor.setMinimumHeight(285)
    dialog.body.addWidget(editor)
    options = box(horizontal=True)
    ignore = QCheckBox("写入 .git/info/exclude（仅本机忽略）")
    ignore.setChecked(bool(root and (root / ".git").exists()))
    ignore.setEnabled(ignore.isChecked())
    options.addWidget(ignore)
    options.addStretch()
    strategy = combo(["覆盖", "追加到顶部"], "覆盖")
    blocked = ""
    prior = None
    if root:
        try:
            prior = transfer.read_previous(root / transfer.FILENAME)
        except (OSError, Halt, RuntimeError) as exc:
            blocked = str(exc)
    if prior is not None:
        options.addWidget(label("已有交接文件", "muted"))
        options.addWidget(strategy)
    else:
        strategy.hide()
    dialog.body.addLayout(options)
    dialog.body.addWidget(
        label(blocked or "请检查敏感内容。写入后回到原对话，粘贴提示词即可。不会改写官方聊天记录。", "muted", True)
    )

    def content():
        text = transfer.sanitize(editor.toPlainText())
        if not text:
            raise Halt("请填写交接内容")
        return text

    def copy_only():
        try:
            QApplication.clipboard().setText(content())
        except Halt as exc:
            dialog.show_error(exc)
            return
        owner.message("已复制交接内容，未写入文件。请在原对话中粘贴。")
        dialog.accept()

    def write():
        transfer.write_handoff(
            root, content(), prepend=strategy.currentIndex() == 1, ignore=ignore.isChecked(), expected=prior
        )
        QApplication.clipboard().setText(transfer.PROMPT)
        owner.message("已写入 RELAY_HANDOFF.md，交接提示词已复制。回到原对话粘贴即可。")

    dialog.actions("写入 RELAY_HANDOFF.md 并复制提示词", write, [button("仅复制内容", copy_only, "outline")])
    dialog.submit_btn.setEnabled(bool(root and not blocked))
    dialog.exec_()
