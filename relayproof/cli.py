import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .report import Report
from .workflow import PROMPTS, run


def demo(report, fail=False):
    """Script the role replies, but use an actual Git diff and Python check."""
    def scripted(root, role, model, packet):
        if role == "Plan":
            return "Fix add(a, b) and test positive and negative inputs."
        if role == "Refine":
            return "Accept the plan. Include zero to catch a constant result."
        if role == "Execute":
            operator = "*" if fail else "+"
            (root / "maths.py").write_text(f"def add(a, b):\n    return a {operator} b\n", encoding="utf-8")
            return f"Changed the operator from subtraction to {operator}."
        code = (root / "maths.py").read_text(encoding="utf-8")
        if "return a + b" in code:
            return "PASS\nThe diff uses addition. Positive, negative and zero checks passed."
        return "REJECT\nUnexpected operator."

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "maths.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (root / "check.py").write_text(
            "from maths import add\n"
            "for a,b,total in [(2,3,5),(-2,1,-1),(0,0,0)]:\n"
            "    if add(a,b) != total: raise SystemExit(1)\n", encoding="utf-8"
        )
        for args in [
            ["init", "-q"], ["add", "maths.py", "check.py"],
            ["-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
             "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture"],
        ]:
            subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", *args],
                           cwd=root, check=True, capture_output=True)
        return run(root, report.task, {k: "scripted" for k in PROMPTS},
                   [sys.executable, "-B", "check.py"], report, scripted)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="relayproof")
    modes = parser.add_subparsers(dest="mode", required=True)
    sample = modes.add_parser("demo", help="Run a temporary offline Git example")
    sample.add_argument("--fail", action="store_true", help="Deliberately fail the check")
    live = modes.add_parser("run", help="Allow the executor to edit the current Git project")
    live.add_argument("task")
    live.add_argument("--model", required=True, help="Base Codex model ID")
    for role in PROMPTS:
        live.add_argument(f"--{role.lower()}-model", help=f"Override the {role} model")
    live.add_argument("--apply", required=True, action="store_true",
                      help="Allow workspace writes and run the local check with your permissions")
    live.add_argument("--verify", nargs=argparse.REMAINDER, help="Last option: executable and arguments")
    args = parser.parse_args(argv)
    if not shutil.which("git"):
        parser.error("Git is required.")
    is_demo = args.mode == "demo"
    root = Path.cwd().resolve()
    if not is_demo:
        if not args.verify or not args.task.strip():
            parser.error("Supply a task and end with --verify PROGRAM [ARG ...].")
        if not shutil.which("codex"):
            parser.error("Codex CLI is required for live runs.")
    directory = Path(tempfile.mkdtemp(prefix="relayproof-")).resolve()
    if not is_demo and directory.is_relative_to(root):
        directory.rmdir()
        parser.error("Choose a temporary directory outside the project.")
    path = directory / "report.html"
    print(f"Report: {path}", flush=True)
    task = "Fix addition in maths.py" if is_demo else args.task
    report = Report(path, task, is_demo)
    if is_demo:
        return demo(report, args.fail)
    models = {role: getattr(args, role.lower() + "_model") or args.model for role in PROMPTS}
    return run(root, task, models, args.verify, report)
