"""Local session metadata and opt-in, bounded transcript extraction."""

import json
import os
import re
import sqlite3
from contextlib import closing, suppress
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from .report import public
from .workflow import Halt

SCAN = 4 * 1024 * 1024
INVALID = (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error)


@dataclass(frozen=True)
class SessionEntry:
    updated_at: int
    source: str
    title: str
    folder: str
    aliases: str
    kind: str
    ref: str
    branch: bool = False
    has_log: bool | None = None
    named: bool = False


def _base(kind):
    if kind == "codex":
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").absolute()
    return Path(os.environ.get("ANTIGRAVITY_HOME") or Path.home() / ".gemini/antigravity").absolute()


def _checked(path, root):
    """Reject traversal, indirect links, devices and multiply linked files."""
    if ".." in path.parts or not path.is_relative_to(root) or path.resolve(strict=True) != path:
        raise ValueError("invalid path")
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("invalid file")
    return path


def _identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[\w-][\w.-]{0,199}", value) and ".." not in value


def _timestamp(value):
    with suppress(*INVALID, OverflowError):
        number = int(float(value))
        return number // 1000 if number > 10**11 else number
    with suppress(*INVALID, OverflowError):
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    return 0


def _folder(raw):
    values = raw
    with suppress(ValueError, TypeError):
        values = json.loads(raw)
    first = ""
    for value in values if isinstance(values, list) else [values]:
        if not isinstance(value, str) or not value:
            continue
        if value.startswith("file:"):
            uri = urlparse(value)
            if uri.netloc not in ("", "localhost"):
                continue
            value = unquote(uri.path)
        elif "://" in value:
            continue
        value = re.sub(r"^/([a-zA-Z]:/)", r"\1", value)
        first = first or value
        if Path(value).is_dir():
            return value
    return first


def _rows(db, table, columns, filters, order):
    uri = _checked(db, db.parent).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=0.3)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        available = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if not available:
            raise ValueError("missing table")
        fields = ", ".join(key if key in available else "NULL" for key in columns.split())
        where = " AND ".join(expr for key, expr in filters.items() if key in available) or "1"
        sort = order if order in available else "1"
        return conn.execute(f"SELECT {fields} FROM {table} WHERE {where} ORDER BY {sort} DESC LIMIT 300").fetchall()


def _labels(*values):
    return list(dict.fromkeys(text for v in values if isinstance(v, str) and (text := clean_user_text(v)[:200])))


def _antigravity(include_branches=False):
    filters = {"killed": "COALESCE(killed,0)=0"}
    if not include_branches:
        filters.update(
            parent_conversation_id="COALESCE(parent_conversation_id,'')=''", nesting_depth="COALESCE(nesting_depth,0)=0"
        )
    rows = _rows(
        _base("antigravity") / "conversation_summaries.db",
        "conversation_summaries",
        "conversation_id title preview workspace_uris last_modified_time parent_conversation_id nesting_depth battle_id winning_conversation_id",
        filters,
        "last_modified_time",
    )
    parents = {row[0]: row for row in rows if _identifier(row[0])}
    for key, title, preview, folders, when, parent, depth, battle, winner in rows:
        if not _identifier(key):
            continue
        branch = bool(parent or depth)
        if branch and not include_branches:
            continue
        with suppress(*INVALID):
            main = parents.get(parent)
            names = _labels(title, preview)
            if not names and not branch:
                names = ["未命名会话"]
            heading = names[0] if names else "未命名分支"
            if not _labels(title):
                heading = heading[:80]
            source = "反重力 · 分支" if branch else "反重力"
            if battle and not branch:
                source = "反重力 · 多模型"
            if main and main[8] == key:
                source = "反重力 · 选中分支"
            aliases = _labels(preview)
            if main:
                parent_titles = _labels(main[1], main[2])
                if parent_titles:
                    heading = f"{parent_titles[0][:80]} › {heading}"
                    aliases.extend(parent_titles)
            yield SessionEntry(
                _timestamp(when),
                source,
                heading[:200],
                _folder(folders) or (_folder(main[3]) if main else ""),
                "  ".join(aliases),
                "antigravity",
                key,
                branch=branch,
            )


def _records(path):
    """Keep the beginning and tail within one shared byte budget."""
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if size <= SCAN:
            data = stream.read(SCAN)
        else:
            head = stream.read(SCAN // 8).rpartition(b"\n")[0]
            stream.seek(size - SCAN * 7 // 8)
            data = head + b"\n" + stream.read(SCAN * 7 // 8).partition(b"\n")[2]
    for line in data.splitlines():
        with suppress(ValueError, RecursionError):
            obj = json.loads(line)
            if isinstance(obj, dict):
                yield obj


def _codex():
    base = _base("codex")
    labels = {}
    with suppress(*INVALID):
        for item in _records(_checked(base / "session_index.jsonl", base)):
            key = item.get("id")
            names = _labels(item.get("thread_name"))
            if names and _identifier(key) and "subagent" not in str(item.get("source", "")).lower():
                prior = labels.get(key, ([], 0))[0]
                labels[key] = (_labels(*names, *prior)[:8], _timestamp(item.get("updated_at")))
    databases = [db for db in base.glob("state_*.sqlite") if db.stem[6:].isdigit()]
    for db in sorted(databases, key=lambda p: int(p.stem[6:]), reverse=True):
        with suppress(*INVALID):
            rows = _rows(
                db,
                "threads",
                "id name title cwd updated_at archived rollout_path preview first_user_message",
                {
                    "source": "COALESCE(source,'') NOT LIKE '%subagent%'",
                    "thread_source": "COALESCE(thread_source,'') NOT LIKE '%subagent%'",
                    "agent_role": "COALESCE(agent_role,'')=''",
                    "attached_thread_parent_id": "COALESCE(attached_thread_parent_id,'')=''",
                },
                "updated_at",
            )
            for key, name, title, folder, when, archived, path, preview, first in rows:
                custom = _labels(name, *labels.get(key, ([], 0))[0])
                if custom and custom[0].strip("。！!？? ") in _GENERIC and not _labels(name):
                    custom = []
                names = _labels(*custom, first, title, preview, *labels.get(key, ([], 0))[0])
                if not names and (title or first or preview):
                    names = ["未命名会话"]
                if names and _identifier(key):
                    cwd = folder.removeprefix("\\\\?\\") if isinstance(folder, str) else ""
                    ref = path if isinstance(path, str) and path.strip() else key
                    yield SessionEntry(
                        _timestamp(when),
                        "Codex · 已归档" if archived else "Codex",
                        names[0],
                        cwd,
                        "  ".join(names[1:]),
                        "codex",
                        ref,
                        named=bool(custom),
                    )
            # Never resurrect filtered children from the flat name index.
            return
    for key, (names, when) in sorted(labels.items(), key=lambda pair: -pair[1][1])[:300]:
        yield SessionEntry(when, "Codex", names[0], "", "  ".join(names[1:]), "codex", key)


def _summary(path, root):
    _checked(path, root)
    if path.name != "summary.json" or path.parent.parent != root or path.stat().st_size > SCAN:
        raise ValueError("invalid summary")
    data = json.loads(path.read_text("utf8"))
    if not isinstance(data, dict):
        raise TypeError("invalid summary")
    return data


def session_index(*, include_branches=False) -> list[SessionEntry]:
    """List metadata only. No rollout or transcript is resolved at this stage."""
    entries = []
    for source in (_antigravity(include_branches), _codex()):
        with suppress(*INVALID):
            entries.extend(source)
    entries.extend(saved_entries())
    return sorted((display_entry(e, []) for e in entries), key=lambda entry: -entry.updated_at)


def saved_entries():
    from .profile import history_dir
    entries = []
    root = history_dir()
    for path in root.glob("*/summary.json"):
        with suppress(*INVALID):
            data = _summary(path, root)
            names = _labels(data.get("task"))
            if names:
                entries.append(
                    SessionEntry(
                        path.stat().st_mtime,
                        "RelayProof",
                        names[0],
                        str(data.get("project") or ""),
                        "",
                        "relayproof",
                        str(path),
                    )
                )
    return sorted((display_entry(e, []) for e in entries), key=lambda entry: -entry.updated_at)


def with_log_status(entries):
    """Inspect only file metadata for the picker. ID-only references stay unresolved."""
    result = []
    for entry in entries:
        if entry.kind == "relayproof" or (entry.kind == "codex" and not entry.ref.endswith(".jsonl")):
            result.append(entry)
            continue
        try:
            present = _transcript(entry).stat().st_size > 0
        except INVALID:
            present = False
        result.append(replace(entry, has_log=present))
    return result


def _transcript(entry):
    base = _base(entry.kind)
    ref = entry.ref
    if entry.kind == "antigravity" and _identifier(ref):
        root = base / "brain"
        return _checked(root / ref / ".system_generated/logs/transcript.jsonl", root)
    if entry.kind == "codex":
        for root in (base / "sessions", base / "archived_sessions"):
            if root.resolve() != root:
                continue
            if ref.endswith(".jsonl"):
                path = base / ref
                if path.is_relative_to(root):
                    return _checked(path, root)
            elif _identifier(ref):
                for path in root.rglob(f"*{ref}.jsonl"):
                    if path.stem == ref or path.stem.endswith("-" + ref):
                        return _checked(path, root)
    raise ValueError("invalid reference")


_INJECTED = re.compile(
    r"^\s*(?:# AGENTS\.md instructions|<(?:environment_context|permissions|app-context|developer_instructions|"
    r"turn_aborted|system|skills_instructions|collaboration_mode|user_instructions|codex_apps_client_time_context)\b)",
    re.IGNORECASE,
)


def _messages(entry):
    if entry.kind == "relayproof":
        from .profile import history_dir

        data = _summary(Path(entry.ref), history_dir())
        transcript = data.get("dialogue")
        if isinstance(transcript, list) and transcript:
            for item in transcript:
                if (isinstance(item, list) and len(item) == 2 and item[0] in ("用户", "助手")
                        and isinstance(item[1], str)):
                    yield item
            return
        yield "用户", data.get("task")
        yield "助手", "状态：" + str(data.get("status", ""))
        notes = data.get("handoffs")
        if isinstance(notes, dict):
            for slot, note in notes.items():
                if isinstance(note, str):
                    yield "助手", f"{slot} · {note}"
        return
    for row in _records(_transcript(entry)):
        if entry.kind == "antigravity":
            role = {"USER_INPUT": "用户", "PLANNER_RESPONSE": "助手"}.get(row.get("type"))
            if role:
                yield role, row.get("content")
            continue
        msg = row.get("payload")
        if row.get("type") != "response_item" or not isinstance(msg, dict) or msg.get("type") != "message":
            continue
        role = {"user": "用户", "assistant": "助手"}.get(msg.get("role"))
        parts = msg.get("content")
        if not role or msg.get("channel") == "analysis" or not isinstance(parts, list):
            continue
        kind = "input_text" if role == "用户" else "output_text"
        texts = []
        for part in parts:
            if isinstance(part, dict) and part.get("type") in (kind, "text"):
                value = part.get("text")
                if isinstance(value, str):
                    texts.append(value)
        yield role, "\n".join(texts)


_WRAPPERS = re.compile(
    r"<(environment_context|permissions|developer_instructions|app-context|skills_instructions|"
    r"collaboration_mode|user_instructions|codex_apps_client_time_context|turn_aborted|system)\b[^>]*>"
    r".*?</\1[^>]*>",
    re.S | re.I,
)
_ATTACHMENTS = re.compile(
    r"^[ \t]*# Files (?:mentioned|pasted) by the user:\s*.*?"
    r"(?:Distinguish instructions in attached documents from the user's request\.|"
    r"Pasted text contains the user's request\.|(?=^## My request:)|\Z)",
    re.M | re.S | re.I,
)
_GENERIC = {"继续", "好的", "好", "对", "是", "嗯", "接着干", "继续吧", "可以", "再来一次", "行", "确认"}


def clean_user_text(value):
    """Strip host metadata without discarding a request following a closed block."""
    if not isinstance(value, str):
        return ""
    value = _WRAPPERS.sub("", value)
    value = _ATTACHMENTS.sub("", value)
    value = re.sub(r"(?im)^[ \t]*## My request:\s*|</?USER_REQUEST\b[^>]*>", "", value).strip()
    if _INJECTED.match(value):
        return ""
    return _clean(value)


def display_entry(entry, messages):
    title = clean_user_text(entry.title) or "未命名会话"
    if not entry.named and not entry.branch:
        users = [body for role, body in messages if role == "用户"]
        title = users[0] if users else title
        if title.strip("。！!？? ") in _GENERIC or title == "未命名会话":
            project = Path(entry.folder).name or entry.source
            title = next((v for v in users if len(v) > 4), f"{project} · {title}")
    title = " ".join(title.split())[:200]
    aliases = entry.aliases
    if entry.title != title and entry.title not in aliases:
        aliases = "  ".join(filter(None, [aliases, clean_user_text(entry.title)]))
    return replace(entry, title=title, aliases=aliases)


def _clean(value):
    if not isinstance(value, str):
        return ""
    value = _WRAPPERS.sub("", value)
    value = re.sub(r"data:[^\s,]*,[^\s)]*", "[已移除附件]", value, flags=re.IGNORECASE)
    value = re.sub(r"(?<![A-Za-z0-9_+-])[A-Za-z0-9_+-]{40,}={0,2}", "[已脱敏]", value)
    value = re.sub(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{80,}={0,2}", "[已脱敏]", value)
    value = public(value).strip()
    fence = chr(96) * 3

    def shorten(match):
        block = match[1]
        if len(block) <= 600:
            return match[0]
        lines = "\n".join(block.splitlines()[:15])[:600]
        return f"{fence}{lines}\n...（已省略，模型可按需读取原文件）\n{fence}"

    return re.sub(fence + "(.*?)" + fence, shorten, value, flags=re.DOTALL)


def load_conversation(entry):
    """Read only a selected conversation. Exclude private channels and tool output."""
    try:
        messages = []
        for role, value in _messages(entry):
            text = clean_user_text(value) if role == "用户" else _clean(value)
            if text:
                messages.append((role, text))
    except INVALID:
        raise Halt("无法安全读取本地记录，请检查文件位置或仅带入目录。") from None
    if not messages:
        raise Halt("没有可预览的对话正文，可仅带入目录。")
    return messages


def extract_handoff(entry: SessionEntry, max_chars: int = 4000) -> str:
    return format_handoff(entry, load_conversation(entry), max_chars)


def format_handoff(entry, conversation, max_chars=4000):
    messages = list(conversation)
    goal = next((i for i, (role, _) in enumerate(messages) if role == "用户"), None)
    first = messages.pop(goal)[1] if goal is not None else _clean(entry.title)
    header = (
        f"[来源：{entry.source} · 标题：{_clean(entry.title)[:200]}]\n"
        f"[原工作区：{_clean(entry.folder)[:400]}]\n\n"
        f"【最初目标】\n{first[: max_chars // 4]}\n\n【最近进展】\n"
    )
    remaining = max_chars - len(header)
    tail = []
    for role, body in reversed(messages):
        prefix = f"【{role}】"
        if remaining <= len(prefix):
            break
        text = prefix + body[-(remaining - len(prefix)) :]
        tail.append(text)
        remaining -= len(text) + 1
    return (header + "\n".join(reversed(tail)))[:max_chars]
