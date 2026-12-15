"""Project indexing, context limits, acceptance and write boundaries."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from relayproof.budget import Budget
from relayproof.exchange import Exchange
from relayproof.project import Project, index_project, risk_reasons
from relayproof.report import Report
from relayproof.workflow import Halt, PROMPTS, run


class ProjectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.file = self.root / "a.py"
        self.file.write_bytes(b"x = 1\n")
        self.edit = {"file": "a.py", "old": "1", "new": "2"}
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_excluded(self):
        for name in [
            ".env.local",
            "id_rsa",
            "a.key",
            "a.pem",
            "credentials.json",
            "secrets.yaml",
            ".npmrc",
            "x.rpk",
            "test.DPAPI",
            "ignored.log",
            "extra.txt",
            "big.py",
        ]:
            (self.root / name).write_text("x" * (1024 * 1024 + 1) if name == "big.py" else "secret")
        (self.root / ".gitignore").write_text("*.log\nignored/\n")
        for name in ["node_modules", "ignored", ".venv", "private"]:
            directory = self.root / name
            directory.mkdir()
            (directory / "a.py").write_text("hidden")
        (self.root / "binary").write_bytes(b"a\0b")
        (self.root / "invalid").write_bytes(b"\xff")
        (self.root / "linked").write_text("hidden")
        os.link(self.root / "linked", self.root / "linked2")
        if os.name != "nt":
            (self.root / "alias").symlink_to(self.file)
        self.assertEqual(set(index_project(self.root, ["private/", "extra.*"])), {"a.py", ".gitignore"})

    def test_budget_and_drift(self):
        other = self.root / "other.py"
        other.write_text("z" * 100)
        scope = Project(self.root, limit=10)
        scope.read(["a.py"])
        with self.assertRaisesRegex(Halt, "预算"):
            scope.read(["other.py"])
        with self.assertRaises(Halt):
            scope.read(["../outside"])
        other.write_text("changed")
        with self.assertRaisesRegex(Halt, "范围之外"):
            scope.snapshot(self.root)

    def test_risks(self):
        self.assertTrue(risk_reasons(self.root, {"a": ""}, {}))
        self.assertTrue(risk_reasons(self.root, {}, {"b": "new"}))
        for name in ("pyproject.toml", "package-lock.json", "build.sh", ".github/workflows/a.yml", "requirements.txt"):
            self.assertTrue(risk_reasons(self.root, {name: "1"}, {name: "2"}))
        self.assertTrue(risk_reasons(self.root, {"a": "1"}, {"a": "1\n" * 302}))
        self.assertTrue(risk_reasons(self.root, {str(i): "0" for i in range(6)}, {str(i): "1" for i in range(6)}))
        # Windows may grant X_OK to any existing file. Keep the conservative prompt.
        expected = ["可执行脚本"] if os.access(self.file, os.X_OK) else []
        self.assertEqual(risk_reasons(self.root, {"a.py": "1"}, {"a.py": "2"}), expected)
        with patch("relayproof.project.os.access", return_value=False):
            self.assertFalse(risk_reasons(self.root, {"a.py": "1"}, {"a.py": "2"}))

    def run_exchange(self, scope, edit, read=False):
        self.report = Report(self.base / "report.html", "change")
        self.budget = Budget.create(0, [0] * 4)
        team = dict.fromkeys(PROMPTS, "openai:test")
        replies = ["plan", "agree", json.dumps(edit), "PASS\nverified"]
        if read:
            replies.insert(0, '{"read":["a.py"]}')

        def chat(provider, model, prompt):
            self.packets.append(json.loads(prompt.splitlines()[-1]))
            return replies.pop(0), model, {"input_tokens": 5, "output_tokens": 3}

        self.packets = []
        ask = Exchange(scope.original, self.report, self.budget, folder=True, compact=True, project=scope)
        with patch("relayproof.exchange.chat", side_effect=chat):
            return run(self.root, "change", team, lambda: 0, self.report, ask)

    def test_reject_leaves_disk_unchanged(self):
        approve = Mock(return_value=False)
        self.assertEqual(self.run_exchange(Project(self.root, approve=approve), self.edit), 1)
        approve.assert_called_once()
        self.assertIn("+x = 2", approve.call_args.args[1])
        self.assertEqual(self.file.read_text(), "x = 1\n")
        self.assertNotIn("Verify", self.report.steps)

    def test_read_more(self):
        (self.root / "large").write_text("z" * 100)
        executable = os.access(self.file, os.X_OK)
        approve = Mock(return_value=executable)
        project = Project(self.root, limit=30, access="auto", approve=approve)
        self.assertEqual(self.run_exchange(project, self.edit, True), 0, self.report.message)
        self.assertEqual(self.packets[0]["files"], {})
        self.assertEqual(self.packets[1]["files"], {"a.py": "x = 1\n"})
        self.assertEqual(self.budget.tokens, 40)
        self.assertEqual(self.file.read_text(), "x = 2\n")
        if executable:
            approve.assert_called_once()
        else:
            approve.assert_not_called()

    def test_risky_write_requires_approval(self):
        config = self.root / "pyproject.toml"
        config.write_text("a = 1\n")
        for edit in [
            dict(self.edit, file=config.name),
            {"file": "a.py", "op": "delete"},
            {"file": "a.py", "op": "rename", "to": "other.py"},
            {"op": "create", "file": "b.py", "new": "1"},
        ]:
            approve = Mock(return_value=False)
            scope = Project(self.root, access="auto", approve=approve)
            self.assertEqual(self.run_exchange(scope, edit), 1)
            approve.assert_called_once()
            self.assertTrue(approve.call_args.args[2])
            self.assertTrue(self.file.exists())
            self.assertEqual(config.read_text(), "a = 1\n")

    def test_rename_approved_and_reviewer_sees_delta(self):
        scope = Project(self.root, access="auto", approve=lambda *args: True)
        self.assertEqual(
            self.run_exchange(scope, {"file": "a.py", "op": "rename", "to": "b.py"}), 0, self.report.message
        )
        self.assertFalse(self.file.exists())
        self.assertEqual(self.packets[-1]["files"], {"b.py": "x = 1\n"})
        self.assertEqual(self.packets[-1]["original"], {"a.py": "x = 1\n"})

    def test_invalid_destination_and_file_scope(self):
        for name in ("../secret", "id_rsa", ".env", "hidden/b.py", "a.py"):
            scope = Project(self.root, access="full")
            self.assertEqual(self.run_exchange(scope, {"op": "create", "file": name, "new": "test"}), 1)
        scope = Project(self.root, access="full", names=["a.py"])
        self.assertEqual(self.run_exchange(scope, {"op": "create", "file": "new.py", "new": "test"}), 1)
        self.assertFalse((self.root / "new.py").exists())

    def test_concurrent_change_during_approval(self):
        def approve(*args):
            self.file.write_text("manual")
            return True

        self.assertEqual(self.run_exchange(Project(self.root, approve=approve), self.edit), 1)
        self.assertEqual(self.file.read_text(), "manual")
