"""Per-attempt prompt measurements. Only keep sizes and file names."""

import json


def size(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    return len(value.encode("utf-8"))


def measure(provider, prompt, context):
    files = context.get("files", {})
    versions = {}
    for tag, mapping in (("正文", files), ("原版", context.get("original"))):
        if isinstance(mapping, dict):
            versions.update({(tag, path): size(text) for path, text in mapping.items()})
    return {
        "provider": provider,
        "files": versions,
        "diff_names": tuple(files) if isinstance(files, list) else (),
        "tree_count": len(context.get("tree", {})),
        "sections": {key: size(context[key]) for key in SECTIONS if context.get(key)},
        "total": size(prompt),
        "complete": False,
        "tokens": None,
    }


SECTIONS = {
    "tree": "目录索引",
    "previous_run": "接力前情",
    "history": "近期对话",
    "task": "本轮任务",
    "requests": "近期要求",
    "diff": "改动差异",
    "handoffs": "模型交接",
    "evidence": "验证记录",
}


def kb(n):
    return f"{n / 1024:,.2f} KB" if n >= 1024 else f"{n:,} B"


def summary(record):
    files = record["files"]
    count = len({name for _, name in files})
    parts = []
    if count:
        parts.append(f"项目 {count} 个文件 ({kb(sum(files.values()))})")
    for key, title in SECTIONS.items():
        if key in record["sections"] and (key != "task" or not parts):
            parts.append(f"{title} ({kb(record['sections'][key])})")
    return "发送上下文  ·  " + " + ".join(parts)


def details(records):
    rows = ["按请求列出，追加读取会重发已有内容。文件按 UTF-8 正文计量，完整提示还含指令和格式字符。"]
    for i, (slot, record) in enumerate(records, 1):
        tokens = record["tokens"]
        usage = "平台未返回用量" if record["complete"] else "尚未确认收到回复"
        if tokens:
            usage = f"平台 Token ↑ {tokens[0]:,}  ↓ {tokens[1]:,}"
        rows.append(f"\n第 {i} 次 · {slot} · {record['provider']} · 完整提示 {record['total']:,} 字节 · {usage}")
        if "previous_run" not in record["sections"]:
            rows.append("未附带接力前情")
        for key, n in record["sections"].items():
            extra = f"（{record['tree_count']} 条，仅路径和统计）" if key == "tree" else ""
            rows.append(f"{SECTIONS[key]}{extra}  ·  {kb(n)}")
        for (tag, name), n in record["files"].items():
            rows.append(f"{tag}  ·  {name}  ·  {n / 1024:.3f} KB（{n:,} 字节）")
        for name in record["diff_names"]:
            rows.append("仅差异  ·  " + name)
    return "\n".join(rows)
