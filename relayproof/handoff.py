"""Prepare a local, editable handoff from recorded events without contacting any model."""

import difflib
import json
import os
import re
import shlex
import stat
import tempfile
from datetime import datetime
from pathlib import Path

from .exchange import EFFORTS, ENDPOINTS
from .report import public, role_name, stage
from .workflow import Halt, git

FILENAME = "RELAY_HANDOFF.md"
PROMPT = "请读取项目根目录的 RELAY_HANDOFF.md，核对当前代码改动与验证状态，接着之前的进度继续完成剩余任务。"
LIMIT = 2 * 1024 * 1024


def sanitize(text: str) -> str:
    """Redact known active credentials and common token formats, including edited text."""
    for _, key in ENDPOINTS.values():
        secret = os.getenv(key)
        if secret and len(secret) >= 4:
            text = text.replace(secret, "[已脱敏]")
    text = re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1[已脱敏]@", text)
    text = re.sub(r"(?i)(?:data:[^\s,]*,|Bearer\s+)[^\s)]+", "[已脱敏]", text)
    text = re.sub(
        r"(?i)(?:--(?:api[-_]?key|password|token|secret)\s+|(?:密钥|秘钥|密码|解锁码)\s*[：:=]\s*)\S+", "[已脱敏]", text
    )
    text = re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
        "[已移除私钥]",
        text,
        flags=re.DOTALL,
    )
    text = re.sub(r"(?<![\w-])[a-zA-Z0-9_+-]{40,}={0,2}", "[已脱敏]", text)
    return public(text).strip()


def describe_command(command):
    """Preserve useful verification flags without embedding inline programs or credentials."""
    parts = [Path(command[0]).name]
    for arg in command[1:]:
        if arg in ("-c", "-e", "--eval", "-Command", "/c"):
            parts.extend([arg, "[已隐藏内联命令]"])
            break
        if re.search(r"(?i)password|secret|api[-_]?key|credential|token|authorization|://[^/]+@", arg):
            parts.append("[已隐藏敏感参数]")
            break
        parts.append(arg)
    return sanitize(shlex.join(parts))[:500]


def file_stats(before, after):
    """Count net insertions and deletions relative to the run's original version."""
    result = {}
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) == after.get(path):
            continue
        old = before.get(path, "").splitlines(keepends=True)
        new = after.get(path, "").splitlines(keepends=True)
        common = sum(m.size for m in difflib.SequenceMatcher(None, old, new).get_matching_blocks())
        result[path] = (len(new) - common, len(old) - common)
    return result


def _excerpt(text):
    text = sanitize(text)
    try:
        obj = json.loads(text.strip(chr(96)).removeprefix("json"))
    except (ValueError, RecursionError):
        obj = None
    if isinstance(obj, dict) and ("edits" in obj or "file" in obj):
        text = str(obj.get("summary") or "提出文件修改方案，实际写入见文件清单。")
    return " ".join(text.split())[:360]


def render_handoff(report) -> str:
    """Keep model summaries separate from observed changes and verification results."""
    models, progress, checks = [], [], []
    for slot, step in report.steps.items():
        name = role_name(slot)
        if stage(slot) == "Verify":
            details = " · ".join(step["notes"]).replace("Verification exit ", "退出码 ")
            if step.get("command"):
                details = step["command"] + " · " + details
            if step.get("output"):
                details += " · 输出节选 " + step["output"]
            checks.append(f"- {name} · {details or '未取得结果'}")
            continue
        effort = step.get("effort", "default")
        model = report.models[slot]
        if effort != "default":
            model += " · 推理 " + EFFORTS[effort]
        models.append(f"{name} {model}")
        if step.get("question") and step["question"] != report.task:
            progress.append(f"- 本轮要求 · {_excerpt(step['question'])}")
        if step["notes"]:
            progress.append(f"- {name} · {_excerpt(step['notes'][0])}")
    files = []
    for path, counts in report.file_stats.items():
        numbers = f"+{counts[0]} / -{counts[1]}" if counts is not None else "未统计行数"
        files.append(f"- {path}  ({numbers})")
    stopped = report.status != "PASS"
    status = "已停止" if stopped else "本次运行完成"
    reason = report.message or "未记录结果"
    mode = "单模型接着干" if report.direct else "多模型协作"
    lines = [
        "# RelayProof 项目交接",
        "",
        "## 1. 交接信息",
        "- 时间 · " + datetime.now().astimezone().isoformat(timespec="seconds"),
        "- 模式 · " + mode,
        "- 模型 · " + (" / ".join(models) or "未调用"),
        "- 来源 · " + (report.source_title or "本机新任务"),
        f"- 状态 · {status} · {reason}",
        "",
        "## 2. 原始任务目标",
        report.original_goal or report.task,
    ]
    if report.original_goal and report.original_goal != report.task:
        lines.extend(["", "本次要求 · " + report.task])
    lines.extend(
        [
            "",
            "## 3. 已完成的工作",
            "以下为各轮公开回复摘要，写入和测试结果见后两节。",
            *(progress or ["- 暂无公开回复。"]),
            "",
            "## 4. 修改过的文件",
            *(files or ["- 未记录到实际文件改动。"]),
            "",
            "## 5. 本地验证与实测结果",
            *(checks or ["- 未执行验证或未取得结果。"]),
            "",
            "## 6. 尚未解决的问题与下一步计划",
            "- 尚未解决 · " + (reason if stopped else "请核对任务是否全部完成，可在此补充。"),
            "- 下一步 · "
            + ("先检查停止原因，再修复并重新验证。" if stopped else "对照当前文件和验证记录，继续未完成的要求。"),
            "",
            "完整报告 · " + str(report.path.absolute()),
        ]
    )
    return sanitize("\n".join(lines)) + "\n"


def set_origin(report, entry, memory):
    if entry and memory:
        report.source_title = f"{entry.source} · {entry.title}"
        match = re.search(r"【最初目标】\s*(.+?)(?:【最近进展】|\Z)", memory, flags=re.DOTALL)
        if match:
            report.original_goal = sanitize(match[1])[:2000]
    elif memory:
        report.source_title = "RelayProof 上次协作"


def read_previous(path: Path) -> bytes | None:
    """Read a previous version for optimistic concurrency checks."""
    try:
        resolved = path.resolve()
    except RuntimeError:
        raise Halt("交接路径包含循环链接") from None
    if path.is_symlink() or resolved != path:
        raise Halt("交接路径不允许使用符号链接")
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT:
        raise Halt("交接文件必须是小于 2 MiB 的普通文件，不能使用硬链接")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise Halt("交接文件太大，请先归档旧记录")
    return raw


def read_handoff(root):
    data = read_previous(root.resolve() / FILENAME)
    if data is None:
        return ""
    try:
        return sanitize(data.decode("utf-8-sig"))
    except UnicodeError:
        raise Halt("现有交接文件不是 UTF-8 文本") from None


def _write(path, content, prior):
    if len(content) > LIMIT:
        raise Halt("交接内容太长，请先归档旧记录")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    try:
        if read_previous(path) != prior:
            raise Halt("文件已被其他程序修改，请重新预览")
        if prior is not None:
            os.chmod(tmp.name, stat.S_IMODE(path.stat().st_mode) & 0o777)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _ignore(root):
    dot = root / ".git"
    if dot.is_symlink():
        raise Halt("无法安全修改 Git 忽略规则")
    if not dot.exists():
        return
    if git(root, "ls-files", "--", FILENAME).strip():
        raise Halt("交接文件已由 Git 跟踪，本机忽略无效。请取消勾选或仅复制内容。")
    directory = Path(os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).strip())
    if directory.resolve() != directory or (dot.is_dir() and directory != dot):
        raise Halt("Git 元数据目录异常")
    if dot.is_file():
        worktree = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir")).strip())
        if (
            worktree.parent != directory / "worktrees"
            or Path(os.fsdecode(read_previous(worktree / "gitdir") or b"").strip()) != dot
        ):
            raise Halt("无法确认工作树对应的 Git 目录")
    target = directory / "info/exclude"
    old = read_previous(target)
    rule = ("/" + FILENAME).encode()
    data = old or b""
    if rule in data.splitlines() or FILENAME.encode() in data.splitlines():
        return
    target.parent.mkdir(exist_ok=True)
    newline = b"\n" if data and not data.endswith(b"\n") else b""
    _write(target, data + newline + rule + b"\n", old)


def write_handoff(root: Path, text: str, *, prepend=False, ignore=True, expected=...) -> Path:
    """Write only after explicit export. Reject unsafe destinations and stale previews."""
    root = root.resolve()
    path = root / FILENAME
    prior = read_previous(path)
    if expected is not ... and prior != expected:
        raise Halt("交接文件已变化，请重新预览")
    text = sanitize(text)
    if not text:
        raise Halt("交接内容不能为空")
    if prepend and prior:
        text += "\n\n---\n\n" + read_handoff(root)
    data = (text + "\n").encode()
    if ignore:
        _ignore(root)
    _write(path, data, prior)
    return path
