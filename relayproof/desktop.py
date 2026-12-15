"""Native model picker and live public handoffs. No listening socket."""
import difflib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from .profile import activate, store_key, history_dir, previous, remember, task_index, saved_team, save_team
from .budget import Budget
from .planning import MODES, Planning, round_count
from . import permissions as access
from .exchange import ENDPOINTS, Exchange, NoRedirect, route
from .report import Report, ZH, role_name, stage, positions, public
from .workflow import Halt, PROMPTS, child_env, run

PROVIDERS = {"OpenAI API": "openai", "Codex": "codex", "STA1N": "sta1n", "阿里云": "aliyun", "Gemini": "gemini",
             "Claude": "claude", "DeepSeek": "deepseek"}
INK, NAVY, MUTED, GREEN = "#132a46", "#10243d", "#51647c", "#087963"
BG, WHITE = "#edf2f8", "#ffffff"


TEAM = {
    "Plan": ("STA1N", "[次][抗截断]gemini-4-carbon-high"),
    "Refine": ("STA1N", "[次][Kiro]claude-sonnet-5-5"),
    "Execute": ("OpenAI API", "gpt-4.1-mini"),
    "Review": ("OpenAI API", "gpt-4o-mini"),
}


def catalog(provider):
    if provider == "codex":
        with tempfile.TemporaryDirectory() as tmp:
            data = subprocess.run(["codex", "debug", "models"], capture_output=True,
                                  env=child_env(), cwd=tmp, timeout=20, check=True)
        rows = json.loads(data.stdout)["models"]
        names = [r["slug"] for r in rows if r.get("visibility") == "list"]
    else:
        base, key = ENDPOINTS[provider]
        headers = {}
        if provider == "sta1n":
            url, field = "https://sta1n.ai/api/pricing", "model_name"
        else:
            if not os.getenv(key):
                raise Halt(f"请先设置 {key} 再读取目录")
            url, field = base + "models", "id"
            headers = {"Authorization": "Bearer " + os.environ[key]}
            if provider == "claude":
                headers = {"x-api-key": os.environ[key], "anthropic-version": "2023-06-01"}
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.build_opener(NoRedirect).open(request, timeout=15) as res:
            names = [r[field] for r in json.loads(res.read(4_000_000))["data"]]
    names = list(dict.fromkeys(n for n in names if isinstance(n, str)
                               and n.isprintable() and 0 < len(n) <= 256))
    if not names:
        raise Halt("目录为空，请手动输入可用模型 ID")
    return names


def validate(models, verify, prices, cap, tokens):
    if not isinstance(verify, list) or not verify or not all(isinstance(x, str) and x for x in verify):
        raise Halt("验证命令必须是非空 JSON 字符串数组")
    if not tokens.isdecimal():
        raise Halt("Token 限制需为非负整数")
    plan = Budget.create(cap, prices, int(tokens), slots=models)
    for model in models.values():
        provider, name = route(model)
        if not name.strip() or name.startswith("-"):
            raise Halt("请为四个角色选择有效模型")
        if provider == "codex":
            if not shutil.which("codex"):
                raise Halt("找不到 Codex CLI")
        elif not os.getenv(ENDPOINTS[provider][1]):
            raise Halt("请先设置 " + ENDPOINTS[provider][1])
    return plan


class Desktop:
    def __init__(self, root):
        self.root = root
        root.title("RelayProof 0.7.0   /   多模型协作")
        root.geometry(f"{min(1180, root.winfo_screenwidth()-40)}x{min(810, root.winfo_screenheight()-90)}")
        root.minsize(960, 620)
        root.configure(bg=BG)
        self.events = queue.Queue()
        self.cache, self.loading, self.rows = {}, set(), {}
        self.stop = threading.Event()
        self.running, self.path = False, None
        self.local_check = ""
        self.project = tk.StringVar()
        self.title = tk.StringVar(value="可搜索原聊天名称")
        self.groups, self.browse, self.price_boxes = {}, {}, {}
        self.lookup = None
        self.errors = {}
        self.generation = {}
        self.filename = tk.StringVar()
        self.verify = tk.StringVar(value="内置检查")
        self.permission = tk.StringVar(value=access.ASK)
        self.read_limit = tk.StringVar(value="2")
        self.backup = None
        self.keep = tk.BooleanVar(value=False)
        self.use_git = tk.BooleanVar(value=False)
        self.memory = None
        self.cap, self.tokens = tk.StringVar(value="0"), tk.StringVar(value="0")
        self.status = tk.StringVar(value="待运行")
        self.message = tk.StringVar(value="点击 API 连接，或直接离线体验")
        self.count = tk.StringVar(value="等待任务")
        font = "Microsoft YaHei UI" if os.name == "nt" else "TkDefaultFont"
        self.font = font
        root.option_add("*Font", (font, 10))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", padding=4, arrowsize=12, fieldbackground=WHITE)
        style.configure("TEntry", padding=5, fieldbackground=WHITE)
        top = tk.Frame(root, bg=NAVY, padx=22, pady=12)
        top.pack(fill="x")
        self.label(top, "RelayProof", 17, WHITE, True).pack(side="left")
        self.label(top, "   /   模型协作台", 11, "#bcd1ed").pack(side="left")
        self.label(top, self.status, 11, "#71edce", True).pack(side="right")
        self.button(top, "API 连接", self.connections, GREEN).pack(side="right", padx=14)
        self.history_btn = self.button(top, "上次协作", self.history)
        self.history_btn.pack(side="right")
        self.undo_btn = self.button(top, "撤销上次修改", self.undo)
        self.undo_btn.configure(state="disabled")
        self.undo_btn.pack(side="right", padx=8)
        bottom = tk.Frame(root, bg=WHITE, padx=16, pady=10)
        bottom.pack(side="bottom", fill="x")
        self.launcher = self.button(bottom, "开始协作  →", self.start, GREEN)
        self.launcher.pack(side="right")
        self.button(bottom, "停止后续调用", self.cancel).pack(side="right", padx=6)
        self.button(bottom, "打开报告", self.open_report).pack(side="right")
        self.button(bottom, "离线体验", lambda: self.start(True)).pack(side="right", padx=6)
        self.label(bottom, self.message, 9, MUTED, False, 460).pack(side="left")
        main = tk.Frame(root, bg=BG)
        main.pack(fill="both", expand=True, padx=14, pady=14)
        config = tk.Frame(main, bg=WHITE)
        config.pack(side="left", fill="both", expand=True, padx=(0, 12))
        canvas = tk.Canvas(config, width=500, height=400, highlightthickness=0, bg=WHITE)
        scroll = ttk.Scrollbar(config, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        left = tk.Frame(canvas, bg=WHITE, padx=16, pady=9)
        panel = canvas.create_window((0, 0), window=left, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(panel, width=e.width))
        left.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        right = tk.Frame(main, bg=WHITE, padx=14, pady=10)
        right.pack(side="right", fill="both", expand=True)
        self.label(left, "01   你希望 AI 完成什么？", 12, INK, True).pack(anchor="w")
        line = self.row(left)
        self.button(line, "按名称选任务", self.choose_task, GREEN).pack(side="left")
        self.button(line, "新任务", self.new_task).pack(side="right")
        self.label(line, self.title, 9, MUTED, False, 220).pack(side="left", padx=8)
        self.label(left, "本次要求  ·  例如“修复导出失败，保留现有文件名”", 9, MUTED).pack(anchor="w")
        self.task = ScrolledText(left, width=30, height=3, wrap="word", relief="flat",
                                 highlightthickness=1, highlightbackground="#95aabc",
                                 highlightcolor=GREEN, padx=8, pady=5, font=(font, 10))
        self.task.pack(fill="x", pady=4)
        line = self.row(left)
        self.label(line, "项目目录", 9).pack(side="left", padx=(0, 9))
        self.button(line, "选目录", self.pick_root).pack(side="right", padx=(6, 0))
        ttk.Entry(line, textvariable=self.project).pack(side="left", fill="x", expand=True)
        line = self.row(left)
        self.label(line, "修改权限", 9, INK, True).pack(side="left")
        self.permission_box = ttk.Combobox(line, values=access.MODES, state="readonly",
                                           textvariable=self.permission, width=14)
        self.permission_box.pack(side="left", padx=8)
        self.button(line, "限定文件", self.pick_file).pack(side="right")
        self.scope_btn = self.button(line, "整个项目", lambda: self.filename.set(""), GREEN)
        self.scope_btn.pack(side="right", padx=4)
        self.hint = self.label(left, access.HINTS[access.ASK], 9, GREEN, False, 460)
        self.hint.pack(anchor="w")
        self.permission.trace_add("write", self.show_permission)
        self.project.trace_add("write", self.reset_scope)
        line = self.row(left)
        self.label(line, "验证方式", 9).pack(side="left", padx=(0, 9))
        ttk.Entry(line, textvariable=self.verify).pack(side="left", fill="x", expand=True)
        self.label(line, "补读上限", 9).pack(side="left", padx=6)
        ttk.Spinbox(line, from_=0, to=5, width=3, textvariable=self.read_limit,
                    state="readonly").pack(side="left")
        self.label(line, " 次").pack(side="left")
        line = self.row(left)
        for title, var in [("额外核对 Git 工作区", self.use_git), ("在本机保存本次协作", self.keep)]:
            tk.Checkbutton(line, text=title, variable=var, bg=WHITE, activebackground=WHITE).pack(side="left")
        line = self.row(left)
        self.label(line, "02   分配角色", 12, INK, True).pack(side="left")
        self.button(line, "刷新目录", self.refresh).pack(side="right")
        self.button(line, "保存组合", self.save_selection, GREEN).pack(side="right", padx=4)
        self.button(line, "我的组合", self.restore_selection).pack(side="right")
        line = self.row(left)
        self.button(line, "跨平台协作", lambda: self.preset(True), GREEN).pack(side="left")
        self.button(line, "仅 OpenAI", lambda: self.preset(False)).pack(side="left", padx=5)
        self.connections_label = tk.StringVar()
        self.button(line, "三平台 · 阿里云复审", lambda: self.preset(True, aliyun=True)).pack(side="left")
        self.label(left, self.connections_label, 9, GREEN).pack(anchor="w")
        line = self.row(left)
        self.mode = tk.StringVar(value=MODES[1])
        self.custom = tk.StringVar(value="4")
        self.label(line, "规划轮数", 9, INK, True).pack(side="left")
        ttk.Combobox(line, values=MODES, textvariable=self.mode, width=12,
                     state="readonly").pack(side="left", padx=6)
        self.spinner = ttk.Spinbox(line, from_=1, to=99, width=4, textvariable=self.custom)
        self.call_count = tk.StringVar()
        self.label(line, self.call_count, 9, GREEN).pack(side="right")
        self.round_hint = tk.StringVar()
        self.label(left, self.round_hint, 9, MUTED, False, 460).pack(anchor="w")
        self.limits = tk.Frame(left, bg=WHITE)
        for role in PROMPTS:
            group = tk.Frame(left, bg=WHITE)
            group.pack(fill="x")
            self.groups[role] = group
            self.new_row(role, "OpenAI API")
        line = self.row(left)
        self.advanced = self.button(line, "＋ 预算与估价", self.toggle_budget)
        self.advanced.pack(side="left")
        self.mode.trace_add("write", self.update_count)
        self.custom.trace_add("write", self.update_count)
        self.read_limit.trace_add("write", self.update_count)
        self.update_count()
        self.label(line, "估价 0 仍可能收费 · 每行按每次请求估价", 9, MUTED).pack(side="left", padx=8)
        line = self.row(self.limits)
        for title, var in [("预计费用上限", self.cap), ("Token 上限", self.tokens)]:
            self.label(line, title, 9).pack(side="left")
            ttk.Entry(line, textvariable=var, width=10).pack(side="left", padx=(6, 12))
        self.label(self.limits, "按次估价，金额请用相同单位。Token 为 0 时不限，回复后检查，单次可能超额。", 9, MUTED, False, 450).pack(anchor="w")
        self.task_summary = tk.StringVar()
        self.label(right, self.task_summary, 10, INK, True, 410).pack(anchor="w", pady=(0, 8))
        self.label(right, "开始后会向所选模型发送任务和相关项目内容，调用可能计费。", 9, MUTED, False, 410).pack(anchor="w", pady=(0, 6))
        self.task.bind("<<Modified>>", self.preview_task)
        self.filename.trace_add("write", self.preview_task)
        self.preview_task()
        self.label(right, "公开发言与执行结果", 12, INK, True).pack(anchor="w")
        self.label(right, self.count, 9, GREEN, False, 410).pack(anchor="w", pady=6)
        self.proof = tk.StringVar(value="无本地实测")
        self.proof_bar = tk.Label(right, textvariable=self.proof, bg="#edf2fa", fg=INK,
                                  anchor="w", justify="left", padx=10, pady=7, font=(font, 10, "bold"))
        self.proof_bar.pack(fill="x", pady=(0, 8))
        self.log = ScrolledText(right, width=42, wrap="word", bg="#f7f9fc", fg=INK, relief="flat",
                                font=(font, 10), padx=12, pady=12, spacing3=4, height=15)
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("heading", foreground=GREEN, font=(font, 10, "bold"), spacing1=10)
        self.log.tag_config("model", foreground="#274da1", background="#e7efff", spacing1=10)
        self.log.tag_config("change", foreground="#894708", background="#fff1d9", spacing1=10)
        self.log.tag_config("proof", foreground="#055b4a", background="#def5ec", spacing1=10)
        self.log.insert("end", "从「按名称选任务」找原来的聊天，或直接填写本次要求。\n\n"
                        "选择任务只带入标题和目录，不读取原聊天正文。默认在整个项目按需找文件，无需手选。\n\n"
                        "开始后，任务、部分目录、相关文件片段和发言会发给所选模型。补读会增加调用，可能收费。\n\n"
                        "点 ＋ 为同一阶段添加模型，点数量搜索目录。执行统一写入，本地验证后由各检查者独立给出结论。\n\n"
                        "第二轮起只带上一轮方案节选，交接最多 1200 字。全员明确同意同一个完整方案才会提前结束规划。\n\n"
                        "内置检查验证 Python、JSON 和 TOML 语法，其余文件只检查非空文本。自定义命令使用本机权限。")
        self.log.configure(state="disabled")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        for provider in ("openai", "sta1n", "aliyun"):
            if os.name == "nt" and not os.getenv(ENDPOINTS[provider][1]):
                try:
                    value = store_key(provider)
                    if value:
                        activate(provider, value)
                except (Halt, OSError, ValueError):
                    self.message.set("请重新配置 " + provider)
        self.key_status()
        if getattr(sys, "frozen", False):
            bundle = Path(sys.executable).with_name("RelayProof.rpk")
            if bundle.is_file() and not bundle.is_symlink():
                if all(os.getenv(ENDPOINTS[k][1]) for k in ("openai", "sta1n", "aliyun")):
                    if not self.restore_selection(quiet=True):
                        self.preset(True, aliyun=True)
                else:
                    root.after_idle(lambda: self.unlock(bundle))
                return
        if not self.restore_selection(quiet=True) and os.getenv("OPENAI_API_KEY"):
            self.load("openai")

    def preview_task(self, *_):
        if self.task.edit_modified():
            self.task.edit_modified(False)
        self.scope_btn.configure(bg=GREEN if not self.filename.get() else "#e5edf6",
                                 fg=WHITE if not self.filename.get() else INK)
        if self.running:
            return
        task = self.task.get("1.0", "end-1c").strip()
        self.task_summary.set("任务预览   " + (task[:85] or "请先选择任务或填写要求") +
                              "\n读取   " + (self.filename.get()[:75] or "整个项目 · 按需发送片段"))

    def show_permission(self, *_):
        mode = self.permission.get()
        self.hint.configure(text=access.HINTS[mode], fg="#b7430c" if mode == access.FULL else GREEN)

    def reset_scope(self, *_):
        self.filename.set("")
        self.permission.set(access.ASK)

    def new_task(self):
        if self.running:
            return
        self.memory = None
        self.history_btn.configure(text="上次协作")
        self.title.set("新任务")
        self.project.set("")
        self.filename.set("")
        self.verify.set("内置检查")
        self.task.delete("1.0", "end")
        self.task.focus_set()

    def choose_task(self):
        if self.running:
            return
        from datetime import datetime
        data = task_index()
        labels = [(datetime.fromtimestamp(t).strftime("%m-%d %H:%M") + "   " + site + "   " +
                   name.replace("\n", " ") + "    ·    " + (folder or "请另选目录"))
                  for t, site, name, folder, _ in data]

        def choose(index):
            _, site, name, folder, _ = data[index]
            self.new_task()
            self.title.set(site + " · " + name[:18])
            self.project.set(folder)
            self.task.insert("1.0", name + "\n")
            self.task.mark_set("insert", "end-1c")
            self.message.set("已带入名称和目录。补充要求后直接开始，文件自动读取。")
        return self.search_window("按原名称找任务 · 仅本机标题和目录", lambda: labels, choose,
                                  "未找到任务。可直接填写新任务。", aliases=[row[4] for row in data])

    def search_window(self, title, items, choose, empty, provider=None, aliases=None):
        win = tk.Toplevel(self.root, bg=WHITE)
        win.title(title)
        win.transient(self.root)
        win.geometry(f"{min(820, self.root.winfo_screenwidth()-80)}x480")
        win.grab_set()
        panel = tk.Frame(win, bg=WHITE, padx=16, pady=14)
        panel.pack(fill="both", expand=True)
        self.label(panel, title, 12, INK, True).pack(anchor="w")
        query, status = tk.StringVar(), tk.StringVar()
        row = self.row(panel)
        self.label(row, "搜索").pack(side="left", padx=(0, 8))
        entry = ttk.Entry(row, textvariable=query)
        entry.pack(side="left", fill="x", expand=True)
        self.button(row, "清空", lambda: query.set("")).pack(side="right", padx=4)
        bottom = self.row(panel)
        bottom.pack_configure(side="bottom")
        self.label(bottom, status, 9, MUTED, False, 420).pack(side="left")
        body = tk.Frame(panel)
        body.pack(fill="both", expand=True, pady=6)
        results = tk.Listbox(body, exportselection=False, activestyle="none", borderwidth=0,
                             selectbackground=GREEN, selectforeground=WHITE)
        sy = ttk.Scrollbar(body, orient="vertical", command=results.yview)
        sx = ttk.Scrollbar(body, orient="horizontal", command=results.xview)
        results.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        results.pack(fill="both", expand=True)
        matches = []

        def refresh(*_):
            matches.clear()
            results.delete(0, "end")
            terms = query.get().casefold().split()
            names = items()
            for i, name in enumerate(names):
                searchable = (name + (" " + aliases[i] if aliases else "")).casefold()
                if all(t in searchable for t in terms):
                    matches.append(i)
                    results.insert("end", name)
            if matches:
                results.selection_set(0)
                status.set(f"匹配 {len(matches)} / {len(names)}")
            elif names:
                status.set("没有匹配，清空搜索可查看全部")
            else:
                status.set(self.errors.get(provider, empty))

        def close():
            self.lookup = None
            win.destroy()

        def confirm(event=None):
            if results.curselection():
                i = matches[results.curselection()[0]]
                close()
                choose(i)
        self.button(bottom, "选用", confirm, GREEN).pack(side="right")
        self.button(bottom, "取消", close).pack(side="right", padx=6)
        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", lambda e: close())
        win.bind("<Return>", confirm)
        results.bind("<Double-Button-1>", confirm)
        entry.bind("<Down>", lambda e: results.focus_set())
        query.trace_add("write", refresh)
        if provider:
            self.lookup = (provider, refresh)
        refresh()
        entry.focus_set()
        return query, results, confirm

    def browse_models(self, slot):
        site, model, price = self.rows[slot]
        provider = PROVIDERS[site.get()]
        if provider not in self.cache:
            self.load(provider)

        def choose(i):
            model.set(self.cache[provider][i])
            self.price_changed(slot)
        return self.search_window(role_name(slot) + " · " + site.get() + " · 选择模型",
                                  lambda: self.cache.get(provider, []), choose,
                                  "正在加载目录…", provider)

    def new_row(self, slot, label, value=""):
        role = stage(slot)
        line = self.row(self.groups[role])
        self.label(line, ZH[role] if role == slot else "   ↳", 9, INK, True).pack(side="left")
        site = ttk.Combobox(line, values=list(PROVIDERS), width=10, state="readonly")
        site.set(label)
        site.pack(side="left", padx=4)
        price = tk.StringVar(value="0" if self.cap.get() == "0" else "")
        model = ttk.Combobox(line, width=12, height=15)
        line.model = model
        model.set(value)
        self.rows[slot] = (site, model, price)
        self.rows = {k: self.rows[k] for k in positions(self.rows) if k in self.rows}
        if role == slot:
            action = self.button(line, "＋", lambda: self.add_member(role), GREEN)
        else:
            action = self.button(line, "－", lambda: self.remove_member(slot))
        action.pack(side="right")
        self.browse[slot] = self.button(line, "选模型", lambda: self.browse_models(slot))
        self.browse[slot].pack(side="right", padx=3)
        self.price_boxes[slot] = ttk.Entry(line, width=6, textvariable=price)
        if self.limits.winfo_manager():
            self.price_boxes[slot].pack(side="right", padx=2)
        model.pack(side="left", fill="x", expand=True)
        model.bind("<<ComboboxSelected>>", lambda e: self.price_changed(slot))
        site.bind("<<ComboboxSelected>>", lambda e: self.select(slot))
        if hasattr(self, "call_count"):
            self.update_count()

    def price_changed(self, slot):
        if self.cap.get() != "0":
            self.rows[slot][2].set("")
            if not self.limits.winfo_manager():
                self.toggle_budget()

    def update_count(self, *_):
        if self.mode.get() == MODES[3]:
            self.spinner.pack(side="left")
        else:
            self.spinner.pack_forget()
        try:
            rounds = round_count(self.mode.get(), self.custom.get())
        except Halt as exc:
            self.call_count.set("请输入有效轮数")
            self.round_hint.set(str(exc))
            return
        n = sum(stage(k) == "Plan" for k in self.rows)
        maximum = len(self.rows) + n * (rounds - 1) + int(self.read_limit.get() or 0)
        self.call_count.set(f"含补读最多 {maximum} 次")
        if rounds == 1:
            hint = "一轮顺序规划，后面的模型可补充前面的方案。"
        elif n == 1:
            hint = f"单模型规划后自查 {rounds - 1} 次。点规划行的 ＋ 加入其他模型讨论。"
        else:
            hint = "首轮独立规划，之后交叉评议。全员同意同一方案即结束规划。"
        self.round_hint.set(hint)

    def add_member(self, role):
        i = 2
        while f"{role}_{i}" in self.rows:
            i += 1
        slot = f"{role}_{i}"
        label = self.rows[role][0].get()
        self.new_row(slot, label)
        self.select(slot)
        self.rows[slot][1].focus_set()
        self.message.set("已增加一行。可换平台，点右侧数量可搜索模型。")
        return slot

    def remove_member(self, slot):
        self.rows.pop(slot)[0].master.destroy()
        self.price_boxes.pop(slot)
        self.browse.pop(slot)
        self.update_count()

    def clear_extras(self):
        for key in list(self.rows):
            if key != stage(key):
                self.remove_member(key)

    def chosen(self):
        result = {}
        for slot, (site, model, _) in self.rows.items():
            name = model.get().strip()
            if not name or len(name) > 256 or not name.isprintable() or name.startswith("-") or public(name) != name:
                raise Halt("请填写有效的模型 ID · " + role_name(slot))
            value = PROVIDERS[site.get()] + ":" + name
            if any(value == previous and stage(k) == stage(slot) for k, previous in result.items()):
                raise Halt(role_name(slot) + " 与同阶段其他模型重复，请换一个模型")
            result[slot] = value
        return result

    def save_selection(self):
        try:
            rounds = round_count(self.mode.get(), self.custom.get())
            save_team({"models": self.chosen(), "rounds": rounds, "mode": self.mode.get()})
            self.message.set("已保存平台、模型和轮数，下次启动自动恢复。任务和密钥不写入组合。")
        except (OSError, Halt) as exc:
            self.message.set(str(exc) if isinstance(exc, Halt) else "无法保存组合")

    def restore_selection(self, quiet=False):
        if self.running:
            return False
        team = saved_team()
        mode, custom = MODES[1], "4"
        try:
            if isinstance(team, dict) and "models" in team:
                mode = team.get("mode")
                custom = str(team.get("rounds")) if mode == MODES[3] else "4"
                round_count(mode, custom)
                team = team["models"]
            if not isinstance(team, dict) or not all(k in team for k in PROMPTS):
                raise ValueError
            names = {v: k for k, v in PROVIDERS.items()}
            rows = []
            for slot, model in team.items():
                if (stage(slot) not in PROMPTS or
                        (slot != stage(slot) and not slot.partition("_")[2].isdigit())):
                    raise ValueError
                provider, name = route(model)
                rows.append((slot, names[provider], name))
        except (Halt, ValueError, KeyError, AttributeError):
            if not quiet:
                self.message.set("暂无可用组合。选好模型后点击「保存组合」。")
            return False
        self.clear_extras()
        self.custom.set(custom)
        self.mode.set(mode)
        for slot, label, name in rows:
            if slot not in self.rows:
                self.new_row(slot, label, name)
            site, model, price = self.rows[slot]
            site.set(label)
            model.configure(values=[])
            model.set(name)
            price.set("0" if self.cap.get() == "0" else "")
            self.browse[slot].configure(text="选模型")
        for provider in dict.fromkeys(PROVIDERS[s.get()] for s, _, _ in self.rows.values()):
            if provider == "codex" or os.getenv(ENDPOINTS[provider][1]):
                self.load(provider)
        self.message.set("已恢复上次保存的模型组合")
        return True

    def key_status(self):
        ready = [label for label, provider in (("OpenAI", "openai"), ("STA1N", "sta1n"), ("阿里云", "aliyun"))
                 if os.getenv(ENDPOINTS[provider][1])]
        self.connections_label.set("已载入 " + " / ".join(ready) if ready else "尚未载入密钥")

    def unlock(self, path):
        from .profile import open_bundle
        code = simpledialog.askstring("私人配置", "输入解锁码载入私人配置，仅本次使用。\n取消可使用普通模式。", show="*", parent=self.root)
        if not code:
            return
        try:
            with path.open("rb") as file:
                keys = open_bundle(file.read(16385), code)
        except (Halt, OSError, ImportError) as exc:
            messagebox.showerror("私人配置", str(exc) if isinstance(exc, Halt) else "配置不可用", parent=self.root)
            return
        for provider, value in keys.items():
            activate(provider, value)
        self.key_status()
        if not self.restore_selection(quiet=True):
            self.preset(True, aliyun="aliyun" in keys)

    def preset(self, mixed, aliyun=False):
        if self.running:
            return
        self.clear_extras()
        for role, (site, model, price) in self.rows.items():
            label, name = TEAM[role] if mixed else ("OpenAI API", "")
            if aliyun and role == "Review":
                label, name = "阿里云", "kimi-k3.1-pro"
            site.set(label)
            model.configure(values=[])
            model.set(name)
            self.browse[role].configure(text="选模型")
            price.set("0" if self.cap.get() == "0" else "")
        for provider in dict.fromkeys(PROVIDERS[s.get()] for s, _, _ in self.rows.values()):
            if os.getenv(ENDPOINTS[provider][1]):
                self.load(provider)
        if self.cap.get() != "0" and not self.limits.winfo_manager():
            self.toggle_budget()
        self.message.set("已切换组合，请核对密钥和各角色估价")

    def toggle_budget(self):
        for field in self.price_boxes.values():
            if self.limits.winfo_manager():
                field.pack_forget()
            else:
                field.pack(side="right", before=field.master.model, padx=2)
        if self.limits.winfo_manager():
            self.limits.pack_forget()
            self.advanced.configure(text="＋ 预算与估价")
        else:
            self.limits.pack(fill="x")
            self.advanced.configure(text="－ 预算与估价")

    def row(self, parent):
        line = tk.Frame(parent, bg=WHITE)
        line.pack(fill="x", pady=3)
        return line

    def label(self, parent, text, size=10, color=INK, bold=False, wrap=0):
        kw = {"textvariable": text} if isinstance(text, tk.StringVar) else {"text": text}
        return tk.Label(parent, bg=parent["bg"], fg=color, justify="left", wraplength=wrap,
                        font=(self.font, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, text, callback, color="#e5edf6"):
        return tk.Button(parent, text=text, command=callback, relief="flat", bg=color,
                         fg=WHITE if color == GREEN else INK, padx=9, pady=2, cursor="hand2")

    def connections(self):
        if self.running:
            self.message.set("请在本次运行结束后切换密钥")
            return
        window = tk.Toplevel(self.root)
        window.title("API 连接  ·  RelayProof")
        window.transient(self.root)
        window.grab_set()
        panel = tk.Frame(window, bg=WHITE, padx=24, pady=20)
        panel.pack(fill="both", expand=True)
        self.label(panel, "API 连接", 15, INK, True).pack(anchor="w")
        site = ttk.Combobox(panel, state="readonly", width=44,
                            values=[s for s, p in PROVIDERS.items() if p in ENDPOINTS])
        site.set("OpenAI API")
        site.pack(fill="x", pady=9)
        detail = tk.StringVar()
        self.label(panel, detail, 9, MUTED).pack(anchor="w")
        entry = ttk.Entry(panel, show="*", width=48)
        entry.pack(fill="x", pady=8)
        save = tk.BooleanVar(value=False)
        tk.Checkbutton(panel, text="保存在此账号的系统密钥库", variable=save, bg=WHITE,
                       activebackground=WHITE).pack(anchor="w")
        self.label(panel, "不勾选时新密钥只在本次会话中生效，旧密钥仍保留。", 9, MUTED).pack(anchor="w")
        error = tk.StringVar()
        self.label(panel, error, 9, "#9d402a").pack(anchor="w")
        line = self.row(panel)

        def describe(event=None):
            entry.delete(0, "end")
            save.set(False)
            error.set("")
            base, key = ENDPOINTS[PROVIDERS[site.get()]]
            detail.set(base + ("   ·   当前已连接" if os.getenv(key) else "   ·   尚未加载密钥"))

        def apply(action):
            provider = PROVIDERS[site.get()]
            key = ENDPOINTS[provider][1]
            try:
                if action == "forget":
                    if not messagebox.askyesno("移除连接", "清除本程序保存的该平台密钥？", parent=window):
                        return
                    os.environ.pop(key, None)
                    store_key(provider, "")
                else:
                    value = store_key(provider) if action == "load" else entry.get().strip()
                    if not value:
                        raise Halt("未找到密钥，请输入后应用")
                    activate(provider, value)
                    if action == "set" and save.get():
                        store_key(provider, value)
                self.key_status()
                self.cache.pop(provider, None)
                self.loading.discard(provider)
                self.generation[provider] = self.generation.get(provider, 0) + 1
                for key, (site_row, model_row, _) in self.rows.items():
                    if PROVIDERS[site_row.get()] == provider:
                        model_row.configure(values=[])
                        self.browse[key].configure(text="选模型")
                if action != "forget":
                    self.load(provider)
                else:
                    self.message.set("已移除 " + provider)
                window.destroy()
            except (Halt, OSError, subprocess.SubprocessError) as exc:
                error.set(str(exc) if isinstance(exc, Halt) else "系统密钥库不可用，未完成操作")
        site.bind("<<ComboboxSelected>>", describe)
        describe()
        for text, action in [("读取已保存", "load"), ("移除密钥", "forget"), ("应用连接", "set")]:
            self.button(line, text, lambda a=action: apply(a),
                        GREEN if action == "set" else "#e5edf6").pack(side="left", padx=4)
        entry.focus_set()

    def history(self):
        if self.running:
            return
        try:
            if not self.project.get():
                raise Halt("请选择项目")
            project = Path(self.project.get()).resolve()
            path, text = previous(project)
        except (Halt, OSError):
            self.message.set("本项目暂无历史。勾选保存后运行一次即可。")
            return
        win = tk.Toplevel(self.root)
        win.title("上次协作 · 确认要带入的内容")
        win.transient(self.root)
        win.grab_set()
        body = ScrolledText(win, width=75, height=21, wrap="word")
        body.pack(fill="both", expand=True, padx=10, pady=10)
        body.insert("end", text)
        line = tk.Frame(win)
        line.pack(fill="x", padx=10, pady=8)
        self.button(line, "查看上次报告", lambda: webbrowser.open(path.as_uri())).pack(side="left")

        def reuse():
            self.memory = (project, body.get("1.0", "end").strip()[:1200])
            self.history_btn.configure(text="已带入 · 可取消")
            self.message.set("下次运行会向所选模型发送此摘要")
            win.destroy()

        def reset():
            self.memory = None
            self.history_btn.configure(text="上次协作")
            self.message.set("下次不带入历史")
            win.destroy()
        self.button(line, "不带入", reset).pack(side="right")
        self.button(line, "下次携带摘要（最多 1200 字）", reuse, GREEN).pack(side="right", padx=8)

    def pick_root(self):
        path = filedialog.askdirectory(parent=self.root)
        if path:
            self.project.set(path)
            self.filename.set("")

    def pick_file(self):
        path = filedialog.askopenfilenames(parent=self.root, initialdir=self.project.get())
        if path:
            try:
                if not self.project.get():
                    self.project.set(str(Path(path[0]).parent))
                names = [Path(f).relative_to(Path(self.project.get())).as_posix() for f in path]
                self.filename.set(json.dumps(names, ensure_ascii=False) if len(names) != 1 else names[0])
            except ValueError:
                self.message.set("请选择仓库内的文件")

    def select(self, role):
        source, model, price = self.rows[role]
        key = PROVIDERS[source.get()]
        model.set("")
        self.browse[role].configure(text="选模型")
        price.set("0" if key == "codex" or self.cap.get() == "0" else "")
        model.configure(values=[])
        if not price.get() and not self.limits.winfo_manager():
            self.toggle_budget()
        self.load(key)

    def refresh(self):
        for provider in {PROVIDERS[s.get()] for s, _, _ in self.rows.values()}:
            self.cache.pop(provider, None)
            self.load(provider)

    def load(self, provider):
        if provider in self.cache:
            self.populate(provider)
            return
        if provider in self.loading:
            return
        self.loading.add(provider)
        self.errors.pop(provider, None)
        generation = self.generation.get(provider, 0)

        def fetch():
            try:
                self.events.put(("list", provider, generation, catalog(provider), ""))
            except Exception as exc:
                error = str(exc) if isinstance(exc, Halt) else "模型目录暂不可用，可手动输入 ID"
                self.events.put(("list", provider, generation, [], error))
        threading.Thread(target=fetch, daemon=True).start()

    def populate(self, provider):
        names = self.cache[provider]
        if provider == "openai":
            defaults = ["gpt-4.1-mini", "gpt-4o-mini", "gpt-5.4-mini", "gpt-5.4-nano"]
            names = list(dict.fromkeys([n for n in defaults if n in names] + names))
        for i, (slot, (source, model, price)) in enumerate(self.rows.items()):
            if PROVIDERS[source.get()] == provider:
                model.configure(values=names)
                self.browse[slot].configure(text=f"选 · {len(names)}")
                if slot != stage(slot):
                    continue
                if not model.get() and names and provider == "codex":
                    model.set(names[i % len(names)])
                if not model.get() and provider == "openai":
                    ready = [n for n in defaults if n in names]
                    if ready:
                        model.set(ready[i % len(ready)])
        self.message.set(f"{provider} · 已载入 {len(names)} 个模型，实际可用性取决于账号权限")

    def start(self, sample=False):
        if self.running:
            return
        try:
            rounds = round_count(self.mode.get(), self.custom.get())
            if sample:
                task = "两个模拟模型规划 · 修复 colors.json 的红色值"
                models = {r: "scripted" for r in PROMPTS}
            else:
                task = self.task.get("1.0", "end-1c").strip()
                root = Path(self.project.get()).resolve()
                file = self.filename.get()
                if not task or not self.project.get().strip() or not root.is_dir():
                    raise Halt("请选择项目目录并填写任务，无需选择文件。")
                team = self.chosen()
                planning = Planning(team, rounds)
                models = planning.models
                files = json.loads(file) if file.startswith("[") else ([file] if file else [])
                if not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
                    raise Halt("文件列表格式错误")
                permission = self.permission.get()
                portable = not self.use_git.get()
                keep = self.keep.get()
                memory = self.memory[1] if self.memory and self.memory[0] == root else ""
                check = self.verify.get().strip()
                built_in = check in ("内置检查", "内置语法检查")
                if built_in:
                    verify = ["syntax"]
                elif check.startswith("["):
                    verify = json.loads(check)
                else:
                    import shlex
                    verify = shlex.split(check, posix=os.name != "nt")
                    if os.name == "nt":
                        verify = [x.strip('"') for x in verify]
                budget = validate(models, verify, [self.rows[k][2].get() for k in planning.origins.values()],
                                  self.cap.get(), self.tokens.get())
                if budget.cap and any(budget.rates[k] == 0 and route(v)[0] != "codex"
                                      for k, v in models.items()):
                    raise Halt("已设置费用上限，请展开预算并为每个 API 角色填写正数估价")
                budget.allow_reads(int(self.read_limit.get()))
            folder = Path(tempfile.mkdtemp(prefix="relayproof-", dir=history_dir() if not sample and keep else None)).resolve()
            if not sample and folder.is_relative_to(root):
                folder.rmdir()
                raise Halt("请把临时目录放在项目之外")
        except (Halt, ValueError, OSError) as exc:
            self.message.set(str(exc) if isinstance(exc, Halt) else "检查路径、预算或验证参数的 JSON 格式")
            return
        if not sample:
            self.memory = None
            self.history_btn.configure(text="上次协作")
        self.local_check = "" if sample or built_in else check
        self.path = folder / "report.html"
        self.stop.clear()
        self.running = True
        self.task_summary.set(("离线体验" if sample else "本次任务") + "   " + task[:85] +
                              "\n读取   " + ("临时示例" if sample else (file[:75] or "整个项目") + " · " + permission))
        self.launcher.configure(state="disabled")
        self.permission_box.configure(state="disabled")
        self.undo_btn.configure(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.message.set("离线体验 · 无模型费用" if sample else "正在读取项目 · " + permission)
        self.status.set("准备中" if sample else "正在索引")
        self.proof.set("无本地实测")

        def worker():
            policy = None
            try:
                report = Report(self.path, task, sample, zh=True)
                report.configure(models, not sample)
                report.on_update = self.post
                report.save()
                if sample:
                    from .folder import example
                    example(report, rounds=rounds)
                else:
                    from .workflow import git
                    from .folder import syntax_check
                    tracked = None if portable else {os.fsdecode(p) for p in git(root, "ls-files", "-z").split(b"\0")}
                    project = access.Project(root, task, self.stop, files, tracked)
                    policy = access.WritePolicy(permission, project, "" if built_in else check,
                                                self.request_write, self.stop)
                    report.mode = ("限定文件" if files else "项目按需读取") + " · " + permission
                    report.access = project.events.copy()
                    report.save()
                    if not project.views and not budget.extra_limit:
                        raise Halt("未匹配文件，请开启补读或补充任务关键词。未调用模型。")
                    def local_test():
                        changed = list(policy.backup[1])
                        return syntax_check(root, changed, access.MAX_TOTAL, allow_text=True)
                    local_test.label = "内置检查 · Python / JSON / TOML 语法，其他仅检查非空文本，未做功能测试"
                    ask = Exchange(files, report, budget, self.stop, folder=portable, memory=memory, compact=True,
                                   planning=planning, policy=policy)
                    run(root, task, models, local_test if built_in else verify, report, ask,
                        selected=project if portable else None)
                    if keep:
                        remember(report, root)
            except Halt as exc:
                report.finish(False, str(exc))
            except Exception as exc:
                self.events.put(("error", type(exc).__name__))
            finally:
                self.events.put(("end", policy.backup if policy else None))
        threading.Thread(target=worker).start()

    def post(self, report):
        entries = [("任务", report.task, "heading")]
        if report.access:
            entries.append((report.mode, "\n".join(report.access), "heading"))
        proof = "无本地实测"
        uncertain = False
        total = 0
        for key, step in report.steps.items():
            if key == "Verify":
                notes = step["notes"]
                result = next((x for x in notes if x.startswith("Verification exit ")), "")
                if result:
                    proof = "本地验证 · 退出码 " + result.split()[-1]
                    if notes[0].startswith("Syntax only"):
                        proof += "  ·  仅语法"
                    if notes[0].startswith("内置检查"):
                        proof += "  ·  仅语法或文本检查"
                elif report.status == "Running":
                    proof = "本地验证中 · 暂无退出码"
                else:
                    proof = "本地验证未完成 · 无退出码"
                evidence = ([self.local_check] if self.local_check else []) + notes
                entries.append(("本地实测", "\n".join(evidence) or "检查中…", "proof"))
                continue
            label = "模型陈述  /  " + role_name(key) + "    " + report.models[key]
            lines = []
            if step["elapsed"] > 0.01:
                lines.append(f"{step['elapsed']:.1f}s")
            if step["parents"]:
                lines.append("收到 " + " / ".join(role_name(p) for p in step["parents"]))
            if step["returned"]:
                lines.append("接口返回 " + step["returned"])
            if step["tokens"]:
                total += sum(step["tokens"])
                lines.append("↑ %d  ↓ %d tokens" % step["tokens"])
                if step["tokens"][1] == 0:
                    uncertain = True
                    lines.append("接口报告零输出，用量不完整，费用仅为估算")
            elif step["notes"] and not report.mode.startswith("离线") and report.models[key] != "scripted":
                uncertain = True
                lines.append("接口未报告用量，费用仅为估算")
            notes = step["notes"]
            lines.extend(notes[:1] or ["等待结果…"])
            entries.append((label, "\n".join(lines), "model"))
            # Only workflow-generated notes follow the single executor reply.
            if stage(key) == "Execute" and len(notes) > 1:
                entries.append(("文件改动 · 本机记录", "\n".join(notes[1:]), "change"))
        if report.planning_result:
            idx = 1 + sum(stage(k) == "Plan" for k in report.steps)
            entries.insert(idx, ("规划结论", report.planning_result, "heading"))
        if report.message:
            entries.append((ZH[report.status], report.message, "heading"))
        if report.status == "PASS":
            proof += "  ·  复审通过"
        info = f"已报告 Token  {total:,}" if total else "暂无 Token 统计"
        if uncertain:
            info += "（不完整）"
        if report.current and stage(report.current) == "Plan":
            info = role_name(report.current) + "  ·  " + info
        if report.cost:
            info += "   ·   预计费用 / 上限  " + report.cost
        if report.planning_result:
            info += "\n" + report.planning_result
        self.events.put(("board", ZH[report.status], info, entries, proof))

    def poll(self):
        while True:
            try:
                kind, *data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "list":
                provider, generation, names, error = data
                if generation != self.generation.get(provider, 0):
                    continue
                self.loading.discard(provider)
                if names:
                    self.cache[provider] = names
                    self.populate(provider)
                else:
                    self.message.set(error)
                    self.errors[provider] = error
                if self.lookup and self.lookup[0] == provider:
                    self.lookup[1]()
            elif kind == "approve":
                reply, args = data
                approved = False
                try:
                    if not self.stop.is_set():
                        self.status.set("等待写入批准")
                        approved = self.approve_dialog(*args)
                finally:
                    reply.put(approved)
            elif kind == "board":
                status, info, entries, proof = data
                self.proof.set(proof)
                self.status.set(status)
                self.count.set(info)
                self.log.configure(state="normal")
                self.log.delete("1.0", "end")
                for label, body, tag in entries:
                    self.log.insert("end", label + "\n", tag)
                    self.log.insert("end", body + "\n")
                self.log.configure(state="disabled")
                self.log.see("end")
            elif kind == "error":
                self.status.set("运行异常")
                self.message.set("本次运行已中止 · " + data[0])
            elif kind == "end":
                self.running = False
                self.launcher.configure(state="normal")
                if data[0]:
                    self.backup = data[0]
                self.undo_btn.configure(state="normal" if self.backup else "disabled")
                self.permission_box.configure(state="readonly")
                if self.permission.get() == access.FULL:
                    self.permission.set(access.ASK)
                if self.status.get() != "运行异常":
                    self.message.set("已写入，本窗口可撤销上次修改" if data[0] else "本次未修改项目文件")
        self.root.after(100, self.poll)

    def request_write(self, *args):
        reply = queue.Queue()
        self.events.put(("approve", reply, args))
        return reply.get()

    def approve_dialog(self, root, before, after, reasons, command):
        win = tk.Toplevel(self.root, bg=WHITE)
        win.title("RelayProof · 批准修改")
        win.transient(self.root)
        win.geometry(f"{min(860, self.root.winfo_screenwidth()-50)}x{min(630, self.root.winfo_screenheight()-100)}")
        win.minsize(560, 380)
        approved = False
        def decide(allow=False):
            nonlocal approved
            approved = allow
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", decide)
        win.bind("<Escape>", lambda _: decide())
        self.label(win, f"允许修改这 {len(before)} 个文件吗？", 14, INK, True).pack(anchor="w", padx=18, pady=(14, 3))
        self.label(win, str(root), 9, MUTED, False, 740).pack(anchor="w", padx=18)
        line = tk.Frame(win, bg=BG, padx=14, pady=10)
        line.pack(side="bottom", fill="x")
        self.button(line, "批准写入" if not command else "批准写入并运行命令",
                    lambda: decide(True), GREEN).pack(side="right")
        reject = self.button(line, "拒绝修改", decide)
        reject.pack(side="right", padx=8)
        self.label(line, "拒绝会停止本次任务。已调用的模型可能计费。", 9, MUTED, False, 320).pack(side="left")
        body = ScrolledText(win, wrap="char", relief="flat", bg="#f6f8fb", fg=INK,
                            font=(self.font, 10), padx=10, pady=8)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        for tag, color, bg in [("add", "#055b4a", "#dcf9eb"), ("remove", "#a32b21", "#ffe5e1"),
                               ("file", "#0e4294", "#dbe9ff"), ("risk", "#9a410a", "#fff0db")]:
            body.tag_config(tag, foreground=color, background=bg)
        if reasons:
            body.insert("end", "需审批 · " + "、".join(reasons) + "\n", "risk")
        if command:
            body.insert("end", "自定义命令将以本机权限运行，可能影响项目之外的文件，无法随修改撤销。\n"
                        + command + "\n", "risk")
        for name, old in before.items():
            body.insert("end", "\n  " + name + "  \n", "file")
            diff = difflib.unified_diff(old.splitlines(True), after[name].splitlines(True), lineterm="")
            for part in list(diff)[2:]:
                tag = "add" if part.startswith("+") else "remove" if part.startswith("-") else ""
                text = part.replace("\r\n", "\n")
                if not text.endswith("\n"):
                    text += "\n" if text.startswith("@@") else "  [无末尾换行]\n"
                body.insert("end", text, tag)
        body.configure(state="disabled")
        win.grab_set()
        reject.focus_set()
        win.wait_window()
        return approved

    def undo(self):
        if not self.backup or self.running:
            return
        root, before, _ = self.backup
        if not messagebox.askyesno("撤销上次修改", f"恢复以下文件的写入前内容？\n{root}\n" +
                                    "\n".join(before) + "\n仅撤销程序写入，验证命令的副作用不会撤销。", parent=self.root):
            return
        try:
            access.undo(self.backup)
        except (OSError, Halt) as exc:
            self.message.set(str(exc) if isinstance(exc, Halt) else "撤销失败，请检查文件权限。")
            return
        self.backup = None
        self.undo_btn.configure(state="disabled")
        self.message.set("已撤销上次写入。原报告记录的是撤销前结果。")
        self.proof.set("文件已恢复 · 如需验证请重新运行")

    def cancel(self):
        if self.running:
            self.stop.set()
            self.message.set("等待当前步骤结束，不再发送后续请求。离线演示会自行完成。")

    def close(self):
        if self.running:
            self.cancel()
        else:
            self.root.destroy()

    def open_report(self):
        if self.path and self.path.exists():
            webbrowser.open(self.path.as_uri())
        else:
            self.message.set("暂无报告，请先运行任务")


def launch():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
    return 0
