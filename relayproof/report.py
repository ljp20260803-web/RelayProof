"""Standalone run dashboard, updated by atomic replacement. No server or CDNs."""
import html
import os
import re
import tempfile
import time
from pathlib import Path


def public(text):
    text = re.sub(r"(?i)\b(?:sk-|ghp_|github_pat_|glpat-|AIza)[\w.-]+|Bearer\s+\S+", "[redacted]", text)
    text = re.sub(r"""(?i)(password|secret|api[_-]?key|token)["']?\s*[:=]\s*.*""", r"\1=[redacted]", text)
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", "", text)


ROLES = ("Plan", "Refine", "Execute", "Verify", "Review")
ZH = dict(zip(ROLES, ("规划", "方案复核", "执行", "本地验证", "独立检查")))
ZH.update({"Done": "已完成", "Running": "运行中", "Waiting": "等待中", "Stopped": "已停止",
           "Skipped": "已跳过", "PASS": "通过", "Local": "本机", "scripted": "预设示例"})


def stage(slot):
    return slot.partition("_")[0]


def positions(models):
    return [slot for role in ROLES
            for slot in [role, *(k for k in models if k.startswith(role + "_"))]]


def role_name(slot):
    original, _, turn = slot.partition("_R")
    role, _, number = original.partition("_")
    if role == "Plan":
        return f"第 {turn or 1} 轮 · 规划 {number or 1}"
    return ZH.get(role, role) + (" " + number if number else "")


class Report:
    def __init__(self, path: Path, task: str, demo=False, zh=False):
        self.path, self.task, self.zh = path, public(task), zh
        self.mode = self.tr("Offline demo · scripted roles", "离线演示 · 预设发言") if demo else "Codex CLI"
        self.file_stats = {}
        self.source_title = self.original_goal = ""
        self.direct = False
        self.steps = {}
        self.models = {r: "scripted" for r in ROLES} if demo else {}
        self.models["Verify"] = "Local"
        self.status = "Running"
        self.message = ""
        self.started = time.monotonic()
        self.current = None
        self.cost = ""
        self.planning_result = ""
        self.skipped = set()
        self.access = []
        self.on_update = None
        self.on_delta = None
        print(f"RelayProof  /  {self.task}", flush=True)

    def tr(self, en, zh=None):
        return (zh or ZH.get(en, en)) if self.zh else en

    def configure(self, models, selected):
        self.models.update({role: public(model) for role, model in models.items()})
        if selected:
            self.mode = self.tr("Selected files", "指定文件模式")

    def tick(self):
        now = time.monotonic()
        if self.current:
            step = self.steps[self.current]
            step["elapsed"] = now - step["start"]
        return now

    def start(self, role, model):
        now = self.tick()
        self.current = role
        self.models[role] = public(model)
        self.steps[role] = dict(start=now, elapsed=0, notes=[], parents=[], tokens=None, returned=None)
        print(f"\n{role}  /  {public(model)}", flush=True)
        self.save()

    def inherits(self, parents):
        self.steps[self.current]["parents"] = parents
        self.save()

    def metrics(self, returned, usage):
        step = self.steps[self.current]
        if isinstance(returned, str):
            step["returned"] = public(returned)
        if isinstance(usage, dict):
            a = usage.get("input_tokens", usage.get("prompt_tokens"))
            b = usage.get("output_tokens", usage.get("completion_tokens"))
            if type(a) is int and type(b) is int and a >= 0 and b >= 0:
                prev = step["tokens"] or (0, 0)
                step["tokens"] = (prev[0]+a, prev[1]+b)

    def has_reply(self):
        return bool(self.steps[self.current]["notes"])

    def note(self, message):
        text = public(message)
        self.steps[self.current]["notes"].append(text)
        print(text, flush=True)
        self.save()

    def finish(self, ok, message):
        self.status = "PASS" if ok else "Stopped"
        if self.direct and self.current and not ok:
            self.steps[self.current]["stopped"] = True
        self.message = public(message)
        print(f"\n{self.status}  /  {self.message}", flush=True)
        self.save()

    def save(self):
        now = self.tick()
        page = self.render(now)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
            tmp.write(page.encode("utf-8"))
        try:
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        if self.on_update:
            self.on_update(self)

    def render(self, now):
        esc, tr = html.escape, self.tr
        active = self.status == "Running"
        refresh = '<meta http-equiv="refresh" content="3">' if active else ""
        steps, cards = [], []
        counts = [s["tokens"] for s in self.steps.values() if s["tokens"]]
        tokens = f"{sum(sum(pair) for pair in counts):,}" if counts else "—"
        slots = list(self.steps) if self.direct else positions(self.models)
        for index, role in enumerate(slots, 1):
            model = self.models.get(role, "—")
            label = tr(role, role_name(role))
            data = self.steps.get(role)
            state = (self.status if role == self.current else "Done") if data else (
                "Waiting" if active and role not in self.skipped else "Skipped")
            if data and data.get("stopped"):
                state = "Stopped"
            style = state.lower()
            link = f'href="#{role}"' if data else 'aria-disabled="true"'
            steps.append(f'<a {link} class="{style}"><i>{index:02}</i><span>{label}'
                         f'<small>{esc(tr(model))}</small></span><em>{tr(state)}</em></a>')
            if not data:
                continue
            meta = []
            if data["parents"]:
                meta.append(tr("Received", "已接收") + " · " + " / ".join((tr(k, role_name(k)) for k in data["parents"])))
            if data["returned"]:
                meta.append(tr("API model", "接口返回") + " · " + esc(data["returned"]))
            if data["tokens"]:
                a, b = data["tokens"]
                meta.append(f"↑ {a:,}  ↓ {b:,} tokens")
                if b == 0:
                    meta.append(tr("Zero reported output · usage uncertain", "接口报告零输出 · 用量可能不完整"))
            if data.get("effort", "default") != "default":
                meta.append(tr("Reasoning", "推理强度") + " · " + esc(data["effort"]))
            if data.get("question"):
                meta.append(tr("Request", "本轮要求") + " · " + esc(data["question"]))
            notes = ""
            for i, note in enumerate(data["notes"]):
                if stage(role) == "Verify":
                    origin, kind = tr("Local verification", "本地实测"), "verified"
                elif stage(role) == "Execute" and i > 0:
                    origin, kind = tr("File change", "文件改动"), "change"
                else:
                    origin, kind = tr("Model reply", "模型陈述"), "reply"
                notes += f'<pre><small class="{kind}">{origin}</small>{esc(note)}</pre>'
            if not notes:
                text = tr("Waiting for a public reply…", "正在等待公开回复…")
                if stage(role) == "Verify":
                    text = tr("Running the local check…", "正在运行本地检查…")
                notes = f'<p>{text}</p>'
            elapsed = f'{data["elapsed"]:.1f}s' if state != "Running" else "•••"
            cards.append(f'<article class="{style}" id="{role}"><header><b>{index:02}　{label}</b>'
                         f'<code>{esc(tr(model))}</code><time>{elapsed}</time>'
                         f'<em>{tr(state)}</em></header><small>{"　·　".join(meta)}</small>{notes}</article>')
        message = self.message
        if self.status == "PASS" and not self.direct:
            message = tr(message, "改动通过本地验证，检查者已给出通过依据")
        elif active:
            message = tr("Updates every 3s", "每 3 秒自动更新")
        tone = self.status.lower()
        cost = (f'<small>{tr("Estimated / cap · calls", "预计费用 / 上限 · 请求数")}</small>'
                f'<b>{esc(self.cost)}</b>') if self.cost else ""
        decision = (f'<div class="notice done">{esc(self.planning_result)}</div>'
                    if self.planning_result else "")
        lang = "zh-CN" if self.zh else "en"
        return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">{refresh}
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RelayProof · {tr(self.status)}</title><style>{STYLE}</style></head><body>
<nav><strong><u>↗</u> RelayProof</strong><small>{esc(self.mode)}</small>
<span class="{tone}"><em>{tr(self.status)}</em></span></nav>
<main><aside><h2>{tr("Run stages", "协作流程")}</h2>{''.join(steps)}
<div class="totals"><small>{tr("Reported tokens", "已报告的 Token 用量")} · {len(counts)}/{sum(stage(k) != "Verify" for k in slots)}</small>
<strong>{tokens}</strong>{cost}<small>{tr("Requested model IDs shown. Local report only.", "显示请求的模型 ID · 报告仅保存在本地")}</small></div></aside>
<section><h2>{tr("Task", "本次任务")}</h2><h1>{esc(self.task)}</h1>
{''.join('<small>' + esc(text) + '</small>' for text in self.access)}
<div class="notice {tone}"><em>{tr(self.status)}</em><span>{esc(message)}</span>
<time>{now-self.started:.1f}s</time></div>
{decision}<h2>{tr("Public handoffs & checks", "公开发言与验证记录")}</h2>{''.join(cards)}</section></main></body></html>"""


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f6fa;color:#162542;font:15px/1.6 system-ui,'Microsoft YaHei',sans-serif;overflow-wrap:anywhere}
nav,header,a,.notice,strong{display:flex;align-items:center;gap:12px}nav{background:#122341;color:white;padding:18px max(4%,(100% - 1180px)/2);gap:20px}
nav small{color:#c7d5ed}nav span,time{margin-left:auto}strong{font-size:22px;letter-spacing:-.7px}u{display:grid;place-items:center;width:32px;height:32px;background:#5ae5bd;color:#102946;border-radius:10px;text-decoration:none}
main{max-width:1230px;margin:auto;padding:36px 24px;display:grid;grid-template-columns:286px minmax(0,1fr);gap:40px}
aside{align-self:start;position:sticky;top:22px}h2{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#61718b;margin:0 0 14px}
a{padding:14px 12px;border-radius:12px;color:inherit;text-decoration:none;margin:4px 0;line-height:1.45}
a[href]:hover,a.running{background:white;box-shadow:0 2px 10px #23334f0e}a span{font-weight:650;flex:1;min-width:0}
i{border:1px solid #d9dfeb;background:white;font:600 12px monospace;border-radius:50%;padding:9px;color:var(--ink)}
small,time{display:block;font-size:13px;color:#5c6c85;font-weight:400}time{white-space:nowrap;font-variant-numeric:tabular-nums}
.totals{border-top:1px solid #dce2ee;padding:20px 10px;margin-top:15px}.totals strong{font-size:28px;margin:3px 0 8px}
h1{font-size:clamp(21px,2.1vw,30px);letter-spacing:-.03em;line-height:1.4;margin:0 0 20px;white-space:pre-wrap}
.notice{background:var(--bg);padding:13px 16px;border-left:3px solid var(--ink);border-radius:8px;margin-bottom:30px;color:var(--ink)}
.done,.pass{--ink:#08644f;--bg:#dcf6ed}.stopped{--ink:#a62b19;--bg:#ffe9e2}.running{--ink:#294bc2;--bg:#e4ecff}
.waiting,.skipped{--ink:#677388;--bg:#e9edf4}em{font:650 12px/1.6 system-ui;color:var(--ink);background:var(--bg);padding:4px 10px;border-radius:14px;white-space:nowrap}
.notice em{padding:0}article{background:white;border:1px solid #dee4ee;box-shadow:0 3px 8px #1a284107;border-radius:16px;padding:22px 24px;margin-bottom:14px;scroll-margin:12px}
header{flex-wrap:wrap}header b{font-size:17px}code{font-size:13px;color:#455778}article small:not(:empty){margin-top:11px}
pre{white-space:pre-wrap;font:inherit;margin:14px 0 0;padding-top:13px;border-top:1px solid #edf0f5;color:#30415c}
pre small{font:600 12px system-ui;margin-bottom:6px}.change{color:#894708}.reply{color:#274da1}.verified{color:#055b4a}
pre+pre{font:13px/1.7 monospace}article.running,article.stopped{border-color:var(--ink)}
@media(max-width:840px){main{display:block;padding:20px 14px}aside{position:static;margin-bottom:22px}a{padding:6px 8px}a small{display:inline;margin-left:8px;font-size:11px}.totals{display:flex;align-items:center;gap:10px;padding:6px 0;margin-top:5px;flex-wrap:wrap}.totals strong{font-size:17px;margin:0}nav{gap:10px;flex-wrap:wrap}nav small{order:3;width:100%}article{padding:16px}header{gap:7px}header b{width:100%}}
"""
