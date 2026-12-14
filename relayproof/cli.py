import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import webbrowser

from pathlib import Path

from .budget import Budget
from .exchange import ENDPOINTS, Exchange, route
from .report import Report
from .workflow import Halt, PROMPTS, run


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
    modes.add_parser("gui", help="Launch the native desktop workspace")
    sample = modes.add_parser("demo", help="Run a temporary offline Git example")
    sample.add_argument("--fail", action="store_true", help="Deliberately fail the check")
    live = modes.add_parser("run", help="Allow the executor to edit the current Git project")
    for mode in (sample, live):
        mode.add_argument("--open", action="store_true", help="Open the local dashboard")
        mode.add_argument("--zh", action="store_true", help="Chinese dashboard labels")
    live.add_argument("task")
    live.add_argument("--folder", action="store_true", help="Only compare explicitly selected files, without Git")
    live.add_argument("--file", action="append", help="Select a tracked UTF-8 file for one literal edit. Repeat for context.")
    live.add_argument("--team", action="store_true", help="Require at least two distinct requested model IDs")
    live.add_argument("--model", required=True, help="Base model, e.g. codex:ID or gemini:ID with --file")
    for role in PROMPTS:
        live.add_argument(f"--{role.lower()}-model", help=f"Override the {role} model")
    live.add_argument("--apply", required=True, action="store_true",
                      help="Allow workspace writes and run the local check with your permissions")
    live.add_argument("--verify", nargs=argparse.REMAINDER, help="Last option: executable and arguments")
    live.add_argument("--budget", help="Estimated total cost ceiling, requires --rates and --file")
    live.add_argument("--rates", nargs=4, help="Flat estimates in role order and the same unit as --budget")
    live.add_argument("--token-limit", type=int, default=0, help="Stop after reaching reported token limit")
    args = parser.parse_args(argv)
    if args.mode == "gui":
        try:
            from .desktop import launch
        except ImportError:
            parser.error("Install Python with Tk support to use the desktop workspace.")
        return launch()
    budget = None
    if args.mode == "run" and args.folder and not args.file:
        parser.error("--folder requires --file")
    if args.mode == "run" and not args.folder and not shutil.which("git"):
        parser.error("Git is required.")
    is_demo = args.mode == "demo"
    root = Path.cwd().resolve()
    if not is_demo:
        if not args.verify or not args.task.strip():
            parser.error("Supply a task and end with --verify PROGRAM [ARG ...].")
        models = {role: getattr(args, role.lower() + "_model") or args.model for role in PROMPTS}
        try:
            routes = [route(model) for model in models.values()]
            if args.budget is not None or args.rates or args.token_limit:
                if not args.file or (args.budget is None) != (args.rates is None):
                    parser.error("Limits require --file. Use --budget and --rates together.")
                budget = Budget.create(args.budget or 0, args.rates or [0]*4, args.token_limit)
        except Halt as exc:
            parser.error(str(exc))
        if any(not name.strip() or name.startswith("-") for _, name in routes):
            parser.error("Supply valid model IDs.")
        if args.team and len({name.casefold() for _, name in routes}) < 2:
            parser.error("--team requires two distinct model IDs.")
        providers = {provider for provider, _ in routes}
        if not args.file and providers != {"codex"}:
            parser.error("API models require --file. Selected content goes to all roles.")
        for provider in providers - {"codex"}:
            key = ENDPOINTS[provider][1]
            if not os.environ.get(key):
                parser.error(f"Set {key} before starting.")
        if "codex" in providers and not shutil.which("codex"):
            parser.error("Codex CLI is required for live runs.")
    directory = Path(tempfile.mkdtemp(prefix="relayproof-")).resolve()
    if not is_demo and directory.is_relative_to(root):
        directory.rmdir()
        parser.error("Choose a temporary directory outside the project.")
    path = directory / "report.html"
    print(f"Report: {path}", flush=True)
    portable = is_demo and (getattr(sys, "frozen", False) or not shutil.which("git"))
    task = ("Correct red in colors.json" if portable else "Fix addition in maths.py") if is_demo else args.task
    report = Report(path, task, is_demo, zh=args.zh)
    if not is_demo:
        report.configure(models, bool(args.file))
    report.save()
    if args.open:
        webbrowser.open(path.as_uri())
    if portable:
        from .folder import example
        return example(report, args.fail)
    if is_demo:
        return demo(report, args.fail)
    if args.file:
        return run(root, task, models, args.verify, report,
                   Exchange(args.file, report, budget, folder=args.folder),
                   selected=args.file if args.folder else None)
    models = {role: route(model)[1] for role, model in models.items()}
    return run(root, task, models, args.verify, report)
