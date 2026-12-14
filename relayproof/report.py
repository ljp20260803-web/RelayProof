"""A local timeline that can be opened while the run is in progress."""

import html
import os
import re
import tempfile
from pathlib import Path


def public(text):
    text = re.sub(r"(?i)\b(?:sk-|ghp_|github_pat_|glpat-)[\w.-]+|Bearer\s+\S+", "[redacted]", text)
    text = re.sub(r"(?i)(password|secret|api[_-]?key|token)\s*[:=]\s*.*", r"\1=[redacted]", text)
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", "", text)


STYLE = """
*{box-sizing:border-box}
body{margin:0 auto;padding:40px 6%;max-width:980px;background:#101721;color:#ebf1fa;
font:16px/1.6 'Segoe UI',sans-serif;overflow-wrap:anywhere}
header,summary{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header{border-bottom:1px solid #354354;padding-bottom:20px;justify-content:space-between}
strong{font-size:22px;letter-spacing:-.6px}
small{color:#a7bacd;font-size:14px}
h1{font-size:clamp(22px,4vw,32px);line-height:1.35;margin:26px 0}
details{border-left:3px solid #53667c;padding:16px 21px;margin:12px 0;background:#1a2534}
summary{cursor:pointer;list-style:none}summary:before{content:'+'}details[open] summary:before{content:'−'}
summary b{font-size:18px}summary span{margin-left:auto}
p{white-space:pre-wrap;margin:12px 0 0;color:#d6e0ee}
.pass,.done{color:#6edfc0;border-color:currentColor}
.running{color:#a2c6ff;border-color:currentColor}
.stopped{color:#ffb088;border-color:currentColor}
footer{padding:16px 0;font-weight:600}
"""


class Report:
    def __init__(self, path: Path, task: str, demo=False):
        self.path = path
        self.task = public(task)
        self.mode = "Offline demo · scripted roles" if demo else "Codex CLI"
        self.steps = []
        self.status = "Running"
        self.message = ""
        print(f"RelayProof  /  {self.mode}\n{self.task}", flush=True)

    def start(self, role, model):
        self.steps.append((role, public(model), []))
        print(f"\n{role}  /  {public(model)}", flush=True)
        self.save()

    def note(self, message):
        text = public(message)
        self.steps[-1][2].append(text)
        print(text, flush=True)
        self.save()

    def finish(self, ok, message):
        self.status = "PASS" if ok else "Stopped"
        self.message = public(message)
        print(f"\n{self.status}  /  {self.message}", flush=True)
        self.save()

    def save(self):
        refresh = '<meta http-equiv="refresh" content="3">' if self.status == "Running" else ""
        escape = html.escape
        blocks = []
        for i, (role, model, notes) in enumerate(self.steps):
            state = self.status if i == len(self.steps) - 1 else "Done"
            body = "".join(f"<p>{escape(note)}</p>" for note in notes)
            blocks.append(
                f'<details open class="{state.lower()}"><summary><b>{escape(role)}</b>'
                f'<small>{escape(model)}</small><span>{state}</span></summary>{body}</details>'
            )
        page = f"""<!doctype html><html lang="en"><meta charset="utf-8">{refresh}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RelayProof · {self.status}</title><style>{STYLE}</style>
<header><strong>RelayProof</strong><small>{self.mode}</small></header>
<h1>{escape(self.task)}</h1>{''.join(blocks)}
<footer class="{self.status.lower()}">{self.status} · {escape(self.message)}</footer></html>"""
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
            tmp.write(page.encode("utf-8"))
        try:
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
