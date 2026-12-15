"""Selected-file mode for a plain folder. Only the approved scope is hashed."""
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .workflow import Halt, Snapshot

LIMIT = 48000


def read_files(root, names, limit=LIMIT):
    if not root.is_dir() or not names:
        raise Halt("Choose a project folder and at least one file.")
    result, size = {}, 0
    for name in names:
        relative = Path(name)
        path = root / relative
        if (not name or relative.anchor or ".." in relative.parts or ":" in name
                or "\\" in name or relative.as_posix() != name
                or any(s.lower().startswith(".env") or s.lower() == ".git" for s in relative.parts)
                or relative.suffix.lower() in (".rpk", ".dpapi")
                or path.resolve() != path or not path.is_file() or path.is_symlink()
                or path.stat().st_nlink != 1):
            raise Halt("Use exact project-relative file paths. No links, credentials, .git or .env files.")
        size += path.stat().st_size
        if size > limit:
            raise Halt(f"Selected files exceed {limit} bytes.")
        try:
            result[name] = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            raise Halt("Selected files must be UTF-8 text.") from None
        if sum(len(v.encode()) for v in result.values()) > limit or "\x00" in result[name]:
            raise Halt("Binary input refused.")
    return result


class Folder:
    def __init__(self, root, names):
        self.root = root
        self.names = tuple(names)
        self.original = read_files(root, self.names)

    def snapshot(self, root):
        current = read_files(root, self.names)
        changed = tuple(n for n in current if current[n] != self.original[n])
        digest = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
        return Snapshot(b"folder", changed, digest)

    @contextmanager
    def lock(self):
        name = hashlib.sha256(os.fsencode(os.path.normcase(self.root))).hexdigest()
        path = Path(tempfile.gettempdir()) / ("relayproof-" + name + ".lock")
        try:
            f = path.open("x", encoding="ascii")
        except FileExistsError:
            raise Halt("Another run holds this folder lock.") from None
        try:
            with f:
                f.write(str(os.getpid()))
            yield
        finally:
            path.unlink(missing_ok=True)


def example(report, fail=False, rounds=None):
    """Run an offline, deterministic example without external executables."""
    from .workflow import PROMPTS, run
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        file = root / "colors.json"
        file.write_text('{"red": "#00ff00"}', encoding="utf-8")
        report.mode = report.tr("Offline demo · scripted roles", "离线演示 · 预设发言")
        def scripted(root, role, model, packet):
            if role.startswith("Plan") and rounds:
                if packet["planning_round"] > 1:
                    return "AGREE Plan\n同意第一项方案，保留键名并验证红色通道。"
                if role == "Plan":
                    return "只改 red 的值为 #ff0000，保留原有键名，再核对 JSON。"
                return "检查 RGB 的三个通道，要求红色为 255，绿色和蓝色均为 0。"
            if role == "Plan":
                return "Correct the red color in colors.json."
            if role == "Refine":
                return "Agreed. Verify the exact RGB value and keep the key unchanged."
            if role == "Execute":
                value = "#0000ff" if fail else "#ff0000"
                file.write_text(json.dumps({"red": value}), encoding="utf-8")
                return f"Set red to {value}."
            return "PASS\nThe new value is red. The JSON check passed."
        def verify():
            return int(json.loads(file.read_text("utf-8")) != {"red": "#ff0000"})
        models = {r: "scripted" for r in PROMPTS}
        if rounds:
            from .planning import Planning
            models.update(Plan="模拟 A", Plan_2="模拟 B")
            scripted.planning = Planning(models, rounds)
            models = scripted.planning.models
        return run(root, report.task, models, verify,
                   report, scripted, selected=["colors.json"])


def syntax_check(root, files, limit=LIMIT, allow_text=False):
    """Parse selected files only. Never import or execute them."""
    import ast
    import tomllib
    parsers = {".py": ast.parse, ".json": json.loads, ".toml": tomllib.loads}
    for name, content in read_files(root, files, limit).items():
        suffix = Path(name).suffix.lower()
        if allow_text and suffix not in parsers:
            if not content.strip():
                return 1
            continue
        try:
            parsers[suffix](content)
        except (KeyError, SyntaxError, ValueError, RecursionError):
            return 1
    return 0
