"""Local desktop file discovery and write decisions. No provider calls here."""
import difflib
import hashlib
import json
import os
import re
import stat
from pathlib import Path

from .exchange import commit_files
from .folder import Folder, read_files
from .workflow import Halt, Snapshot


ASK, SMART, FULL = MODES = ("请求批准", "帮我批准", "完全访问权限")
HINTS = {
    ASK: "自动读取项目文件。写入前展示差异，由你批准或拒绝。",
    SMART: "小幅文档和样式修改可自动通过。代码、多文件和自定义命令需批准。",
    FULL: "项目内自动读写，不再询问。仅限本次任务，不扩大系统权限。",
}
SKIP = {"node_modules", "vendor", "build", "dist", "target", "out", "outputs",
        "coverage", "venv", "env", "__pycache__", "site-packages", "cache",
        "backups", "logs", "sessions", "private", "secrets"}
TEXT = set(("py pyw js mjs cjs jsx ts tsx vue svelte html htm css scss less json toml "
            "md rst txt yaml yml xml ini sql rs go java kt rb php c h cpp hpp cs swift "
            "dart lua sh ps1 bat cmd gradle").split())
PRIVATE = re.compile(r"(?i)(?:credential|password|secret|api[-_]?key|access[-_]?token|"
                     r"private[-_]?key|^auth[.]json$|^id_rsa|^key[s]?[.]|^token[s]?[.])")
SENSITIVE = re.compile(
    r"(?i)-----BEGIN [\w ]*PRIVATE KEY-----|\b(?:sk-|ghp_|github_pat_|glpat-|AIza)[\w.-]{12,}"
    r"|\bBearer\s+[\w.-]{10,}|(?:password|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"'][^\s\"']+")


def terms(task):
    task = task.casefold()[:4000]
    words = set(re.findall(r"[a-z][a-z0-9_]{1,}", task))
    for t in re.findall(r"[\u4e00-\u9fff]+", task):
        words.update(t[i:i+2] for i in range(len(t)-1))
    aliases = {"登录": "login", "注册": "register", "导出": "export", "导入": "import",
               "颜色": "color", "按钮": "button", "样式": "style", "设置": "settings",
               "首页": "index", "配置": "config", "模型": "model", "权限": "permission",
               "验证": "verify", "界面": "desktop", "规划": "planning", "测试": "test"}
    words.update(value for key, value in aliases.items() if key in task)
    return sorted(words.difference({"修改", "修复", "文件", "项目", "代码", "问题", "帮我",
                                    "一下", "功能", "fix", "the", "please", "change", "file",
                                    "py", "js", "ts", "json", "md", "css", "txt", "html"}))[:80]


MAX_FILE = 2_000_000
MAX_TOTAL = 12_000_000


def catalog(root, stop, tracked=None):
    if root in (Path(root.anchor), Path.home().resolve()) or not root.is_dir():
        raise Halt("请选择具体的项目文件夹，不能自动扫描磁盘根目录或用户主目录。")
    names = []
    for directory, dirs, entries in os.walk(root):
        if stop.is_set():
            raise Halt("已停止查找文件。")
        parent = Path(directory)
        safe = []
        for d in dirs:
            if (d.startswith(".") and d != ".github") or d.lower() in SKIP or PRIVATE.search(d):
                continue
            try:
                path = parent / d
                if (not path.is_symlink() and path.resolve() == path and
                        not getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    safe.append(d)
            except (OSError, RuntimeError):
                continue
        dirs[:] = sorted(safe)
        for name in sorted(entries):
            if (name.startswith(".") or PRIVATE.search(name) or name.lower() in
                    {"cookies.txt", "cookies.json", "auth.json", "session.json", "kubeconfig"}
                    or name.lower().endswith((".min.js", ".min.css", "-lock.json", ".rpk", ".dpapi",
                                              ".pem", ".key", ".p12", ".pfx", ".sqlite", ".db", ".jsonl"))):
                continue
            path = parent / name
            rel = path.relative_to(root).as_posix()
            if not rel.isprintable() or (tracked is not None and rel not in tracked):
                continue
            try:
                info = path.lstat()
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE
                        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    continue
            except OSError:
                continue
            names.append(rel)
    return names


def excerpt(body, offset=0, width=4000):
    start = max(0, min(offset - width // 3, len(body) - width))
    return body[start:start + width]


class Project(Folder):
    """Lazy project reads. Pin every shared file, keep edits inside visible snippets."""
    def __init__(self, root, task, stop, names=None, tracked=None):
        self.root, self.stop = root, stop
        self.original, self.views, self.after = {}, {}, None
        self.events = []
        if names:
            self.paths = list(dict.fromkeys(names))
            if tracked is not None and not set(names).issubset(tracked):
                raise Halt("启用 Git 核对时只能选择已跟踪文件。")
            self.original = read_files(root, names)
            if any(SENSITIVE.search(v) or PRIVATE.search(Path(n).name) or not n.isprintable()
                   for n, v in self.original.items()):
                raise Halt("文件疑似含密钥，已停止发送。")
            self.views = self.original.copy()
        else:
            self.paths = catalog(root, stop, tracked)
            words = terms(task)
            def score(name):
                rel = name.casefold()
                base = Path(rel).name
                return (1000 * (base in task.casefold()) +
                        sum(15 if w in base else 5 for w in words if w in rel))
            self.paths.sort(key=lambda n: (-score(n), n))
            top = []
            for name, body in self.scan():
                lower = body.casefold()
                hits = [lower.find(w) for w in words if w in lower]
                weight = score(name) + len(hits) * 2
                if weight or not top:
                    top.append((weight, name, body, min(hits, default=0)))
                    top.sort(key=lambda row: -row[0])
                    del top[3:]
            for weight, name, body, offset in top:
                if weight or len(self.paths) == 1:
                    self.original[name] = body
                    self.views[name] = excerpt(body, offset)
        if not self.paths:
            raise Halt("未找到可读取的项目文件，请核对目录。")
        self.events.append(f"项目索引 {len(self.paths)} 项 · 首次读取 " +
                           ("、".join(self.views) or "仅文件目录"))

    def scan(self, search=""):
        scanned = 0
        for name in self.paths:
            if self.stop.is_set():
                raise Halt("已停止读取。")
            if not search and scanned > 6_000_000:
                break
            if (not search and Path(name).suffix.lower()[1:] not in TEXT and
                    Path(name).name.lower() not in ("makefile", "dockerfile", "readme")):
                continue
            try:
                body = read_files(self.root, [name], MAX_FILE)[name]
            except (OSError, RuntimeError, Halt):
                continue
            scanned += len(body)
            if body.strip() and not SENSITIVE.search(body):
                yield name, body

    def snapshot(self, root):
        expected = self.after if self.after is not None else self.original
        if expected and read_files(root, expected, MAX_TOTAL) != expected:
            raise Halt("读取过的文件又有变化，已停止，避免发送或覆盖新内容。")
        changed = {k: v for k, v in expected.items() if self.original[k] != v}
        digest = hashlib.sha256(json.dumps(changed, sort_keys=True).encode()).hexdigest()
        return Snapshot(b"project", tuple(changed), digest)

    def context(self, files):
        return {n: v if files[n] == self.original[n] else excerpt(files[n], self.change_offset(n, files))
                for n, v in self.views.items()}

    def change_offset(self, name, files):
        return len(os.path.commonprefix([self.original[name], files[name]]))

    def review(self, files):
        before, after = {}, {}
        for name, current in files.items():
            old = self.original[name]
            if max(len(old), len(current)) <= 4000:
                before[name], after[name] = old, current
                continue
            a, b = old.splitlines(True), current.splitlines(True)
            groups = list(difflib.SequenceMatcher(None, a, b).get_grouped_opcodes(3))
            before[name] = "\n…\n".join("".join(a[g[0][1]:g[-1][2]]) for g in groups)
            after[name] = "\n…\n".join("".join(b[g[0][3]:g[-1][4]]) for g in groups)
        if sum(len(v) for v in (*before.values(), *after.values())) > 48000:
            raise Halt("改动对比超过复审上下文上限，未发送复审。可撤销上次写入。")
        return before, after

    def read(self, request, files, review=False):
        if "search" in request:
            q = request["search"]
            if not isinstance(q, str) or not 1 <= len(q.strip()) <= 120:
                raise Halt("模型的搜索词无效。")
            q = q.casefold()
            def matches():
                for name, body in self.scan(q):
                    pos = body.casefold().find(q)
                    if pos >= 0 or q in name.casefold():
                        yield name, body, max(0, pos)
        else:
            names = request.get("read")
            line = request.get("line", 1)
            if (type(line) is not int or line < 1 or not isinstance(names, list)
                    or not 1 <= len(names) <= 4 or any(not isinstance(n, str) or n not in self.paths for n in names)):
                raise Halt("补读仅允许项目索引内的文件，每次最多 4 个。")
            def matches():
                for n in names:
                    body = read_files(self.root, [n], MAX_FILE)[n]
                    if SENSITIVE.search(body):
                        raise Halt("文件疑似含凭据，已停止补读。")
                    yield n, body, sum(map(len, body.splitlines(True)[:line-1]))
        result = {}
        for name, body, offset in matches():
            current = self.after if review else self.original
            if name in current and current[name] != body:
                raise Halt("补读文件已被其他程序修改。")
            if name not in self.original:
                self.original[name] = body
                if self.after is not None:
                    self.after[name] = body
                if sum(len(v.encode()) for v in self.original.values()) > MAX_TOTAL:
                    raise Halt("本次读取文件合计超出本地缓存上限。")
            files.setdefault(name, body)
            result[name] = excerpt(files[name], offset)
            if len(result) == 4:
                break
        if not review:
            self.views.update(result)
        self.events.append("补读 " + ("、".join(result) or "未找到匹配内容"))
        return result


def risks(before, after, command):
    reasons = []
    if command:
        reasons.append("写入后会以本机权限执行自定义命令")
    if len(before) > 1:
        reasons.append("同时修改多个文件")
    for name, old in before.items():
        new = after[name]
        if Path(name).suffix.lower() not in {".md", ".txt", ".rst", ".css"}:
            reasons.append("涉及程序、配置或其他可执行内容")
        if not new.strip() or len(new) < len(old) * .8 or SENSITIVE.search(new):
            reasons.append("内容大幅减少或含疑似凭据")
        if re.search(r"(?i)https?:|url\s*\(|@import|<|javascript:|data:", new):
            reasons.append("包含链接或嵌入内容")
        patch = difflib.unified_diff(old.splitlines(True), new.splitlines(True), n=0)
        changed = [line for line in patch if line.startswith(("+", "-"))]
        if len(changed) > 14 or sum(map(len, changed)) > 600:
            reasons.append("变更范围较大")
    return list(dict.fromkeys(reasons))


class WritePolicy:
    def __init__(self, mode, project, command, confirm, stop):
        if mode not in MODES:
            raise Halt("无效的修改权限。")
        self.mode, self.project = mode, project
        self.command, self.confirm, self.stop = command, confirm, stop
        self.backup = None

    def apply(self, root, original, updated, folder):
        if root != self.project.root or original != self.project.original or original.keys() != updated.keys():
            raise Halt("修改超出本次文件范围。")
        before = {n: v for n, v in original.items() if updated[n] != v}
        after = {n: updated[n] for n in before}
        if not before or self.stop.is_set():
            raise Halt("已停止，未写入。")
        if any(SENSITIVE.search(v) and not SENSITIVE.search(before[n]) for n, v in after.items()):
            raise Halt("改动包含疑似凭据，已停止写入及后续发送。")
        reasons = risks(before, after, self.command) if self.mode == SMART else []
        prompt = self.mode == ASK or bool(reasons)
        if prompt and not self.confirm(root, before, after, reasons, self.command):
            raise Halt("已拒绝修改，未写入文件，未运行验证和复审。")
        if self.stop.is_set():
            raise Halt("已停止，未写入。")
        commit_files(root, original, updated, folder, MAX_TOTAL)
        self.project.after = updated.copy()
        self.backup = (root, before, after)
        return "已批准写入" if prompt else self.mode + " · 自动写入"


def undo(backup):
    root, before, after = backup
    if read_files(root, after, MAX_TOTAL) != after:
        raise Halt("写入后文件又有变化，已取消撤销，避免覆盖新内容。")
    commit_files(root, after, before, True, MAX_TOTAL)
