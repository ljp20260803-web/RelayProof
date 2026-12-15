"""Project-wide text indexing, scoped model context and approval-gated changes."""

import difflib
import fnmatch
import hashlib
import os
import stat
import shutil
from dataclasses import dataclass
from pathlib import Path

from .workflow import Halt, Snapshot, git

DEFAULT_LIMIT = 200 * 1024
MAX_FILE = 1024 * 1024
FILE_EXCLUSIONS = ("符号链接和硬链接", "二进制和非 UTF-8 文件", f"超过 {MAX_FILE // 1024**2} MB 的文件")
EXCLUSIONS = (
    (".git", ".env*", ".npmrc", ".pypirc", ".netrc"),
    ("*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "credentials*", "secrets*"),
    ("*.rpk", "*.dpapi"),
    ("node_modules", "dist", "build", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"),
)
CONFIG = (
    "pyproject.toml",
    "setup.*",
    "requirements*.txt",
    "package.json",
    "*.lock",
    "*lock.*",
    "dockerfile*",
    "makefile*",
    "go.sum",
    "npm-shrinkwrap.json",
)
ACCESS = {"ask": "请求批准", "auto": "自动批准 · 拦截风险", "full": "完全访问"}
WINDOWS = os.name == "nt"
WINDOWS_EXECUTABLES = frozenset(
    ".exe .com .cmd .bat .scr .msi .msp .cpl .msc .hta .lnk .reg .ps1 .psm1 .psd1 "
    ".vbs .vbe .js .jse .wsf .wsh .sh .bash .zsh .fish .ksh".split()
)


def allowed(name: str, excludes=()) -> bool:
    """Check canonical relative names before opening any file."""
    path = Path(name)
    if name.casefold() == "relay_handoff.md":
        return False
    if not name or path.anchor or ".." in path.parts or "\\" in name or ":" in name or path.as_posix() != name:
        return False
    if not name.isprintable() or not path.parts:
        return False
    for part in path.parts:
        if any(fnmatch.fnmatchcase(part.lower(), pat) for group in EXCLUSIONS for pat in group):
            return False
    return not any(
        path.match(pat.strip("/")) or fnmatch.fnmatchcase(name, pat.strip("/")) for pat in excludes if pat.strip("/")
    )


def excluded(name, excludes):
    return any(not allowed(p.as_posix(), excludes) for p in (Path(name), *Path(name).parents) if p.parts)


def text_file(root: Path, name: str, limit: int = MAX_FILE) -> str:
    """Refuse links, special files and non-text inputs even after indexing."""
    path = root / name
    if not allowed(name) or path.resolve() != path or path.is_symlink() or not path.is_file():
        raise Halt("路径无效或文件被排除，禁止链接及凭据文件")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise Halt("文件超过大小限制或包含硬链接")
        raw = stream.read(limit + 1)
    if len(raw) > limit or b"\x00" in raw:
        raise Halt("文件过大或为二进制文件")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Halt("文件必须为 UTF-8 文本") from None


def ignored(name, rules, directory=False):
    """Apply nested ignore rules in order for folders without a Git checkout."""
    skip = False
    for prefix, pattern in rules:
        if not name.startswith(prefix) or (pattern.endswith("/") and not directory):
            continue
        relative = name[len(prefix) :]
        glob = pattern.removeprefix("!").rstrip("/")
        target = relative if "/" in glob else relative.rsplit("/", 1)[-1]
        if fnmatch.fnmatchcase(target, glob.lstrip("/")):
            skip = not pattern.startswith("!")
    return skip


def candidates(root, excludes):
    if (root / ".git").exists():
        if shutil.which("git"):
            try:
                output = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
            except Halt:
                if (root / ".git" / "HEAD").exists() or (root / ".git").is_file():
                    raise
            else:
                yield from (os.fsdecode(item) for item in output.split(b"\0") if item)
                return
    inherited = {root: []}
    for base, dirs, files in os.walk(root):
        folder = Path(base)
        rules = inherited.pop(folder)
        prefix = "" if root == folder else folder.relative_to(root).as_posix() + "/"
        if ".gitignore" in files:
            try:
                lines = text_file(root, prefix + ".gitignore").splitlines()
            except (Halt, OSError):
                dirs.clear()
                continue
            rules = rules + [(prefix, line.strip()) for line in lines if line.strip() and not line.startswith("#")]
        dirs[:] = [
            d
            for d in dirs
            if allowed(prefix + d, excludes) and not (folder / d).is_symlink() and not ignored(prefix + d, rules, True)
        ]
        inherited.update((folder / d, rules) for d in dirs)
        for name in files:
            if not ignored(prefix + name, rules):
                yield prefix + name


@dataclass(frozen=True)
class Entry:
    size: int
    lines: int
    digest: str
    mode: int


def index_project(root: Path, excludes=()) -> dict[str, Entry]:
    """Return only metadata for safe text files. Never retain the full tree's contents."""
    if not root.is_dir():
        raise Halt("请选择有效的项目目录")
    result = {}
    for name in sorted(candidates(root, excludes)):
        if excluded(name, excludes):
            continue
        try:
            text = text_file(root, name)
            raw = text.encode()
            result[name] = Entry(
                len(raw), len(text.splitlines()), hashlib.sha256(raw).hexdigest(), (root / name).stat().st_mode
            )
        except (Halt, OSError, RuntimeError):
            continue
    return result


def executable_change(root: Path, name: str, old: str, new: str) -> bool:
    if not WINDOWS:
        return Path(name).suffix.lower() in (".sh", ".bat", ".ps1") or os.access(root / name, os.X_OK)

    # Windows X_OK is an existence check. Check launchable types and both sides
    # of the edit so adding or removing an interpreter line still needs approval.
    filename = Path(name).name.rstrip(" .").casefold()
    suffix = Path(filename).suffix
    if suffix in WINDOWS_EXECUTABLES or any(s.lstrip("\ufeff").startswith("#!") for s in (old, new)):
        return True
    return any(
        filename.endswith(ext) for raw in os.environ.get("PATHEXT", "").split(";")
        if (ext := raw.strip().casefold()).startswith(".") and len(ext) > 1
    )


def risk_reasons(root: Path, before: dict, after: dict) -> list[str]:
    names = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    reasons = []
    if before.keys() - after.keys():
        reasons.append("删除或重命名文件")
    if after.keys() - before.keys():
        reasons.append("新建文件")
    if any(
        ".github" in Path(n.casefold() if WINDOWS else n).parts
        or any(fnmatch.fnmatchcase(Path(n).name.lower(), pat) for pat in CONFIG)
        for n in names
    ):
        reasons.append("依赖或构建配置")
    if any(executable_change(root, n, before.get(n, ""), after.get(n, "")) for n in names):
        reasons.append("可执行脚本")
    if len(names) > 5:
        reasons.append("改动超过 5 个文件")
    if (
        sum(
            1
            for line in diff_lines(before, after)
            if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))
        )
        > 300
    ):
        reasons.append("改动超过 300 行")
    return reasons


def diff_lines(before, after):
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        yield from difflib.unified_diff(
            before.get(name, "").splitlines(keepends=True),
            after.get(name, "").splitlines(keepends=True),
            "a/" + name if name in before else "/dev/null",
            "b/" + name if name in after else "/dev/null",
            lineterm="",
        )


class Project:
    """Freeze the indexed scope, disclosing file bodies only as requested."""

    def __init__(self, root, excludes=(), limit=DEFAULT_LIMIT, access="ask", approve=None, names=None):
        self.root = root.resolve()
        self.excludes = tuple(excludes)
        self.restricted = bool(names)
        self.index = index_project(self.root, self.excludes)
        self.scope = {n: self.index[n] for n in names if n in self.index} if names else self.index
        if not self.scope or (names and set(names) != self.scope.keys()):
            raise Halt("项目中没有可读取的文件，或限定路径已被排除")
        if access not in ACCESS or limit <= 0:
            raise Halt("请检查权限与读取预算")
        self.limit, self.access, self.approve = limit, access, approve
        self.original = {}
        self.changed = []
        self.recipients = {}
        self.diff = ""
        self.total = sum(v.size for v in self.scope.values())
        self.on_demand = not names and self.total > limit
        initial = [n for n in self.scope if "/" not in n and n.lower().split(".")[0] == "readme"]
        self.read(initial if self.on_demand else self.scope)

    def read(self, names):
        if not all(isinstance(n, str) and n in self.scope for n in names):
            raise Halt("请求的文件超出允许读取范围")
        selected = self.original.keys() | set(names)
        if sum(self.scope[n].size for n in selected) > self.limit:
            raise Halt(f"超过本次读取预算 {self.limit:,} 字节，请调整预算或缩小读取范围")
        for name in names:
            if name not in self.original:
                text = text_file(self.root, name)
                if hashlib.sha256(text.encode()).hexdigest() != self.scope[name].digest:
                    raise Halt("索引建立后项目已发生变化")
                self.original[name] = text

    def snapshot(self, root):
        current = index_project(root, self.excludes)
        changed = tuple(sorted(n for n in current.keys() | self.index.keys() if current.get(n) != self.index.get(n)))
        if set(changed) - self.original.keys() - set(self.changed):
            raise Halt("检测到已读范围之外的改动，协作已停止")
        digest = hashlib.sha256(repr([(n, current.get(n)) for n in changed]).encode()).hexdigest()
        return Snapshot(b"project", changed, digest)

    def check_destination(self, name):
        path = self.root / name
        if (
            self.restricted
            or not allowed(name)
            or excluded(name, self.excludes)
            or path.resolve() != path
            or not path.parent.is_dir()
            or path.exists()
            or path.is_symlink()
        ):
            raise Halt("新文件必须位于项目内的可用路径")
        rules = []
        for folder in [self.root, *(self.root / part for part in reversed(Path(name).parents) if part.parts)]:
            ignore = folder / ".gitignore"
            if ignore.is_file():
                prefix = "" if folder == self.root else folder.relative_to(self.root).as_posix() + "/"
                if excluded(prefix + ".gitignore", self.excludes):
                    raise Halt("无法核对已排除的忽略规则")
                lines = text_file(self.root, prefix + ".gitignore").splitlines()
                rules.extend((prefix, line.strip()) for line in lines if line.strip() and not line.startswith("#"))
        if ignored(name, rules) or any(ignored(p.as_posix(), rules, True) for p in Path(name).parents if p.parts):
            raise Halt("目标路径已被忽略")

    def authorize(self, updated, cancel):
        self.changed = sorted(
            n for n in self.original.keys() | updated.keys() if self.original.get(n) != updated.get(n)
        )
        if not self.changed:
            raise Halt("没有可写入的改动")
        self.diffs = {}
        for path in self.changed:
            before = {path: self.original[path]} if path in self.original else {}
            after = {path: updated[path]} if path in updated else {}
            self.diffs[path] = "\n".join(line.rstrip("\n") for line in diff_lines(before, after))
        self.diff = "\n".join(self.diffs.values())
        reasons = risk_reasons(self.root, self.original, updated)
        if self.access == "ask" or (self.access == "auto" and reasons):
            if not self.approve or not self.approve(self.changed, self.diff, reasons):
                raise Halt("已拒绝写入，暂存改动已丢弃")
        if cancel and cancel.is_set():
            raise Halt("已停止写入")
        if self.snapshot(self.root).files:
            raise Halt("批准前项目已变化，请重新运行")
