import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from relayproof.cli import main
from relayproof.report import Report
from relayproof.workflow import PROMPTS, codex, run


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "repo"
        self.root.mkdir()
        self.source = self.root / "source.txt"
        self.source.write_bytes(b"before")
        for args in [["init", "-q"], ["add", "."], ["commit", "-qm", "Base"]]:
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled", *args],
                cwd=self.root, capture_output=True, check=True,
            )
        self.output = base / "report.html"
        self.models = {role: role.lower() for role in PROMPTS}
        self.calls = []
        self.responses = {role: "handoff" for role in PROMPTS}
        self.responses["Review"] = "PASS\nChecked source.txt"
        self.edits = {"Execute": b"after"}

    def ask(self, root, role, model, packet):
        self.assertEqual(self.models[role], model)
        self.assertEqual(list(packet["handoffs"]), self.calls)
        self.calls.append(role)
        if role == "Review":
            self.assertEqual(packet["evidence"]["exit"], 0)
        if role in self.edits:
            self.source.write_bytes(self.edits[role])
        return self.responses[role]

    def exercise(self, check="pass"):
        with contextlib.redirect_stdout(io.StringIO()):
            return run(self.root, "test", self.models, [sys.executable, "-c", check],
                       Report(self.output, "test"), self.ask)

    def test_handoff_and_pass(self):
        self.assertEqual(self.exercise(), 0)
        self.assertEqual(self.calls, list(PROMPTS))
        self.assertIn("Verification exit 0", self.output.read_text("utf-8"))

    def test_no_change_skips_verification_and_review(self):
        self.edits.clear()
        self.assertEqual(self.exercise("open('ran', 'w').close()"), 1)
        self.assertFalse((self.root / "ran").exists())
        self.assertEqual(self.calls, ["Plan", "Refine", "Execute"])

    def test_refuse_dirty_checkout(self):
        (self.root / "private.txt").write_bytes(b"untracked")
        self.assertEqual(self.exercise(), 1)
        self.assertEqual(self.calls, [])

    def test_existing_run_owns_lock(self):
        lock = self.root / ".git" / "relayproof.lock"
        lock.write_text("123", encoding="ascii")
        self.assertEqual(self.exercise(), 1)
        self.assertEqual(self.calls, [])
        self.assertEqual(lock.read_text("ascii"), "123")

    def test_read_only_edit(self):
        self.edits["Plan"] = b"too early"
        self.assertEqual(self.exercise(), 1)
        self.assertEqual(self.calls, ["Plan"])

    def test_test_failure(self):
        self.assertEqual(self.exercise("raise SystemExit(4)"), 1)
        self.assertNotIn("Review", self.calls)
        self.assertIn("Verification exit 4", self.output.read_text("utf-8"))

    def test_verifier_mutation(self):
        self.assertEqual(self.exercise("open('source.txt','w').write('drift')"), 1)
        self.assertNotIn("Review", self.calls)

    def test_review_mutation(self):
        self.edits["Review"] = b"not tested"
        self.assertEqual(self.exercise(), 1)

    def test_no_evidence(self):
        self.responses["Review"] = "PASS"
        self.assertEqual(self.exercise(), 1)

    def test_rejection(self):
        self.responses["Review"] = "REJECT\nMissing edge case"
        self.assertEqual(self.exercise(), 1)

    def test_blocker_and_escaping(self):
        self.responses["Plan"] = "BLOCKED\n<script>token=example-secret"
        self.assertEqual(self.exercise(), 1)
        page = self.output.read_text("utf-8")
        self.assertNotIn("<script>", page)
        self.assertNotIn("example-secret", page)
        self.assertNotIn('http-equiv="refresh"', page)
        self.assertEqual(self.calls, ["Plan"])

    def test_cli_contract(self):
        with patch("relayproof.workflow.subprocess.run") as launch:
            launch.return_value = subprocess.CompletedProcess([], 0, stdout="done")
            for role in PROMPTS:
                self.assertEqual(codex(self.root, role, "example", {"task": "hello"}), "done")
                args = launch.call_args.args[0]
                self.assertIn("workspace-write" if role == "Execute" else "read-only", args)
                self.assertIn("--ephemeral", args)
                self.assertIn("hello", launch.call_args.kwargs["input"])
                self.assertFalse(launch.call_args.kwargs.get("shell", False))

    def test_write_opt_in_required(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            main(["run", "task", "--model", "example", "--verify", "echo", "ok"])
        self.assertEqual(exc.exception.code, 2)
