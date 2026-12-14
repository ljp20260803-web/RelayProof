"""Native model picker and live public handoffs. No listening socket."""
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
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .budget import Budget
from .exchange import ENDPOINTS, Exchange, NoRedirect, route
from .report import Report, ZH
from .workflow import Halt, PROMPTS, child_env, run

PROVIDERS = {"Codex": "codex", "STA1N": "sta1n", "Gemini": "gemini",
             "Claude": "claude", "DeepSeek": "deepseek", "OpenAI API": "openai"}
INK, NAVY, MUTED, GREEN = "#132a46", "#10243d", "#51647c", "#087963"
BG, WHITE = "#edf2f8", "#ffffff"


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
    plan = Budget.create(cap, prices, int(tokens))
    seen = set()
    for model in models.values():
        provider, name = route(model)
        if not name.strip() or name.startswith("-"):
            raise Halt("请为四个角色选择有效模型")
        seen.add(name.casefold())
        if provider == "codex":
            if not shutil.which("codex"):
                raise Halt("找不到 Codex CLI")
        elif not os.getenv(ENDPOINTS[provider][1]):
            raise Halt("请先设置 " + ENDPOINTS[provider][1])
    if len(seen) < 2:
        raise Halt("协作模式至少需要两个不同的模型 ID")
    return plan


class Desktop:
    def __init__(self, root):
        self.root = root
        root.title("RelayProof   /   多模型协作")
        root.geometry(f"{min(1180, root.winfo_screenwidth()-40)}x{min(810, root.winfo_screenheight()-90)}")
        root.minsize(960, 620)
        root.configure(bg=BG)
        self.events = queue.Queue()
        self.cache, self.loading, self.rows = {}, set(), {}
        self.stop = threading.Event()
        self.running, self.path = False, None
        self.project = tk.StringVar(value=str(Path.cwd()))
        self.filename = tk.StringVar()
        self.task = tk.StringVar()
        self.verify = tk.StringVar(value=json.dumps([sys.executable, "-B", "check.py"], ensure_ascii=False))
        self.cap, self.tokens = tk.StringVar(value="0"), tk.StringVar(value="0")
        self.status = tk.StringVar(value="待运行")
        self.message = tk.StringVar(value="正在读取本机 Codex 模型目录…")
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
        self.label(left, "01   项目与任务", 12, INK, True).pack(anchor="w")
        for text, var, pick in [("仓库", self.project, self.pick_root), ("文件", self.filename, self.pick_file),
                                ("任务", self.task, None), ("验证", self.verify, None)]:
            line = self.row(left)
            self.label(line, text).pack(side="left", padx=(0, 9))
            if pick:
                self.button(line, "选择", pick).pack(side="right", padx=(6, 0))
            ttk.Entry(line, textvariable=var).pack(side="left", fill="x", expand=True)
        line = self.row(left)
        self.label(line, "02   分配角色", 12, INK, True).pack(side="left")
        self.button(line, "刷新目录", self.refresh).pack(side="right")
        self.label(left, "角色        平台                    模型 ID，可直接输入                    每次预估", 9, MUTED).pack(anchor="w")
        for role in PROMPTS:
            line = self.row(left)
            self.label(line, ZH[role], 9, INK, True).pack(side="left", padx=(0, 4))
            source = ttk.Combobox(line, values=list(PROVIDERS), width=11, state="readonly")
            source.set("Codex")
            source.pack(side="left", padx=4)
            price = tk.StringVar(value="0")
            ttk.Entry(line, textvariable=price, width=7).pack(side="right", padx=(6, 0))
            model = ttk.Combobox(line, width=23)
            model.pack(side="left", fill="x", expand=True)
            self.rows[role] = (source, model, price)
            model.bind("<KeyRelease>", lambda e, r=role: self.filter_models(r, e.keysym))
            source.bind("<<ComboboxSelected>>", lambda e, r=role: self.select(r))
        self.label(left, "03   本次预算", 12, INK, True).pack(anchor="w", pady=(7, 0))
        line = self.row(left)
        for title, var in [("费用上限", self.cap), ("Token 上限", self.tokens)]:
            self.label(line, title, 9).pack(side="left")
            ttk.Entry(line, textvariable=var, width=11).pack(side="left", padx=(6, 14))
        self.label(left, "预估按次计费，所有金额使用相同单位。Token 为 0 时不限，回复后检查，单次请求可能超额。", 9, MUTED, False, 490).pack(anchor="w")
        self.label(right, "公开发言与执行结果", 12, INK, True).pack(anchor="w")
        self.label(right, self.count, 9, GREEN).pack(anchor="w", pady=6)
        self.log = ScrolledText(right, width=42, wrap="word", bg="#f7f9fc", fg=INK, relief="flat",
                                font=(font, 10), padx=12, pady=12, spacing3=4, height=15)
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("heading", foreground=GREEN, font=(font, 10, "bold"), spacing1=10)
        self.log.insert("end", "从左侧选择干净的 Git 仓库与一个可共享的文件。\n\n"
                        "规划 → 方案复核 → 执行 → 本地验证 → 独立检查\n\n"
                        "这里会显示各角色的公开回复、交接来源、实际修改和检查结果。\n\n"
                        "先点「离线体验」可查看示例，不会调用模型。")
        self.log.configure(state="disabled")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        self.load("codex")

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

    def pick_root(self):
        path = filedialog.askdirectory(parent=self.root)
        if path:
            self.project.set(path)
            self.filename.set("")

    def pick_file(self):
        path = filedialog.askopenfilename(parent=self.root, initialdir=self.project.get())
        if path:
            try:
                self.filename.set(Path(path).relative_to(Path(self.project.get())).as_posix())
            except ValueError:
                self.message.set("请选择仓库内的文件")

    def select(self, role):
        source, model, price = self.rows[role]
        key = PROVIDERS[source.get()]
        model.set("")
        price.set("0" if key == "codex" else "")
        model.configure(values=[])
        self.load(key)

    def filter_models(self, role, key):
        if key in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        source, model, _ = self.rows[role]
        names = self.cache.get(PROVIDERS[source.get()], [])
        term = model.get().strip().casefold()
        model.configure(values=[n for n in names if term in n.casefold()])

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

        def fetch():
            try:
                self.events.put(("list", provider, catalog(provider), ""))
            except Exception as exc:
                error = str(exc) if isinstance(exc, Halt) else "模型目录暂不可用，可手动输入 ID"
                self.events.put(("list", provider, [], error))
        threading.Thread(target=fetch, daemon=True).start()

    def populate(self, provider):
        names = self.cache[provider]
        for i, (source, model, price) in enumerate(self.rows.values()):
            if PROVIDERS[source.get()] == provider:
                model.configure(values=names)
                if not model.get() and names and provider == "codex":
                    model.set(names[i % len(names)])
        self.message.set(f"{provider} · 已载入 {len(names)} 个模型，实际可用性取决于账号权限")

    def start(self, sample=False):
        if self.running:
            return
        try:
            if sample:
                task = "Fix addition in maths.py"
                models = {r: "scripted" for r in PROMPTS}
            else:
                task = self.task.get().strip()
                root = Path(self.project.get()).resolve()
                file = self.filename.get()
                if not task or not file or not root.is_dir():
                    raise Halt("请选择项目、文件并填写任务")
                models = {r: PROVIDERS[s.get()] + ":" + m.get().strip()
                          for r, (s, m, p) in self.rows.items()}
                verify = json.loads(self.verify.get())
                budget = validate(models, verify, [p.get() for _, _, p in self.rows.values()],
                                  self.cap.get(), self.tokens.get())
                desc = "\n".join(f"{ZH[k]}  ·  {v}" for k, v in models.items())
                if not messagebox.askokcancel(
                    "确认运行", f"{root}\n{file}\n\n{desc}\n\n预计费用 {sum(budget.rates.values())} / "
                    f"{budget.cap}\n文件、任务和前序发言会发给所选服务。执行后写入文件。"
                    f"验证会以本机权限执行，请在隔离环境内运行可信代码。\n\n{self.verify.get()}",
                    parent=self.root):
                    return
            folder = Path(tempfile.mkdtemp(prefix="relayproof-")).resolve()
            if not sample and folder.is_relative_to(root):
                folder.rmdir()
                raise Halt("请把临时目录放在项目之外")
        except (Halt, ValueError, OSError) as exc:
            self.message.set(str(exc) if isinstance(exc, Halt) else "检查路径、预算或验证参数的 JSON 格式")
            return
        self.path = folder / "report.html"
        self.stop.clear()
        self.running = True
        self.launcher.configure(state="disabled")
        self.message.set("本次配置已锁定，修改只影响下次运行")
        self.status.set("准备中")

        def worker():
            try:
                report = Report(self.path, task, sample, zh=True)
                report.configure(models, not sample)
                report.on_update = self.post
                report.save()
                if sample:
                    from .cli import demo
                    demo(report)
                else:
                    run(root, task, models, verify, report, Exchange([file], report, budget, self.stop))
            except Exception as exc:
                self.events.put(("error", type(exc).__name__))
            finally:
                self.events.put(("end",))
        threading.Thread(target=worker).start()

    def post(self, report):
        entries = [("任务", report.task)]
        total = 0
        for key, step in report.steps.items():
            label = ZH[key] + "    " + report.models[key]
            lines = []
            if step["elapsed"] > 0.01:
                lines.append(f"{step['elapsed']:.1f}s")
            if step["parents"]:
                lines.append("收到 " + " / ".join(ZH[p] for p in step["parents"]))
            if step["returned"]:
                lines.append("接口返回 " + step["returned"])
            if step["tokens"]:
                total += sum(step["tokens"])
                lines.append("↑ %d  ↓ %d tokens" % step["tokens"])
                if step["tokens"][1] == 0:
                    lines.append("接口报告零输出，用量可能不完整")
            lines.extend(step["notes"] or ["等待结果…"])
            entries.append((label, "\n".join(lines)))
        if report.message:
            entries.append((ZH[report.status], report.message))
        info = f"已报告 Token  {total:,}" if total else "暂无 Token 统计"
        if report.cost:
            info += "   ·   预计费用 / 上限  " + report.cost
        self.events.put(("board", ZH[report.status], info, entries))

    def poll(self):
        while True:
            try:
                kind, *data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "list":
                provider, names, error = data
                self.loading.discard(provider)
                if names:
                    self.cache[provider] = names
                    self.populate(provider)
                else:
                    self.message.set(error)
            elif kind == "board":
                status, info, entries = data
                self.status.set(status)
                self.count.set(info)
                self.log.configure(state="normal")
                self.log.delete("1.0", "end")
                for label, body in entries:
                    self.log.insert("end", label + "\n", "heading")
                    self.log.insert("end", body + "\n")
                self.log.configure(state="disabled")
                self.log.see("end")
            elif kind == "error":
                self.status.set("运行异常")
                self.message.set("本次运行已中止 · " + data[0])
            elif kind == "end":
                self.running = False
                self.launcher.configure(state="normal")
                if self.status.get() != "运行异常":
                    self.message.set("本次运行已结束，请检查报告与本地文件")
        self.root.after(100, self.poll)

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
