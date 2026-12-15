import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from relayproof.budget import Budget
from relayproof.exchange import Exchange, propose
from relayproof.permissions import ASK, SMART, FULL, Project, WritePolicy, undo
from relayproof.report import Report
from relayproof.workflow import Halt, PROMPTS, run


class PermissionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        (self.root / "lib").mkdir(parents=True)
        self.a = self.root / "app.py"
        self.a.write_bytes(b"import lib.rules\r\n")
        self.b = self.root / "lib/rules.py"
        self.old = b"# data\r\n" * 9000 + b"count = 1\r\n"
        self.b.write_bytes(self.old)
        self.stop = threading.Event()
        self.confirm = Mock(return_value=True)
        self.verify = Mock(return_value=0, label="check")
        self.quiet = redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.addCleanup(self.quiet.__exit__, None, None, None)

    def workflow(self, mode=ASK, limit=2, request=None):
        project = Project(self.root, "app.py", self.stop)
        self.policy = WritePolicy(mode, project, "", self.confirm, self.stop)
        self.assertNotIn("lib/rules.py", project.views)
        self.report = Report(self.root.parent / "test.html", "app.py")
        self.budget = Budget.create("6", ["1"] * 4, 100)
        self.budget.allow_reads(limit)
        ask = Exchange([], self.report, self.budget, self.stop, folder=True, compact=True, policy=self.policy)
        self.packets = []
        replies = iter([request or '{"read":["lib/rules.py"],"line":9001}', "plan", "refine",
                        '{"file":"lib/rules.py","old":"count = 1","new":"count = 2"}',
                        "PASS\nchecked"])
        def fake(provider, model, prompt):
            self.packets.append(json.loads(prompt.splitlines()[-1]))
            return next(replies), model, {"input_tokens": 2, "output_tokens": 3}
        with patch("relayproof.exchange.chat", fake):
            return run(self.root, "app.py", {k: "openai:test" for k in PROMPTS}, self.verify,
                       self.report, ask, selected=project)

    def test_model_can_read_elsewhere_then_ask_once_before_writing(self):
        def approve(root, before, after, reasons, command):
            self.assertEqual(self.b.read_bytes(), self.old)
            self.assertEqual(list(before), ["lib/rules.py"])
            self.assertIn("count = 2", after["lib/rules.py"])
            return True
        self.confirm.side_effect = approve
        self.assertEqual(self.workflow(), 0, self.report.message)
        self.assertEqual(len(self.packets), 5)
        self.assertNotIn("lib/rules.py", self.packets[0]["files"])
        self.assertIn("count = 1", self.packets[1]["files"]["lib/rules.py"])
        self.assertIn("count = 2", self.packets[-1]["files"]["lib/rules.py"])
        self.assertLess(len(json.dumps(self.packets[-1])), 15000)
        self.assertEqual(self.budget.tokens, 25)
        self.assertEqual(self.budget.spent, 5)
        self.assertEqual(self.report.steps["Plan"]["tokens"], (4, 6))
        self.confirm.assert_called_once()
        self.verify.assert_called_once()
        self.assertTrue(self.b.read_bytes().endswith(b"count = 2\r\n"))
        undo(self.policy.backup)
        self.assertEqual(self.b.read_bytes(), self.old)

    def test_decline_stops_before_any_write_verification_or_review(self):
        self.confirm.return_value = False
        self.assertEqual(self.workflow(), 1)
        self.assertIn("已拒绝", self.report.message)
        self.assertEqual(self.b.read_bytes(), self.old)
        self.verify.assert_not_called()
        self.assertIsNone(self.policy.backup)
        self.assertEqual(len(self.packets), 4)

    def test_search_full_and_undo_conflict(self):
        self.assertEqual(self.workflow(FULL, request='{"search":"count = 1"}'), 0)
        self.confirm.assert_not_called()
        self.b.write_bytes(b"manual")
        with self.assertRaises(Halt):
            undo(self.policy.backup)
        self.assertEqual(self.b.read_bytes(), b"manual")

    def test_smart_code_requires_approval(self):
        self.assertEqual(self.workflow(SMART), 0)
        self.confirm.assert_called_once()
        self.assertTrue(self.confirm.call_args.args[3])

    def test_smart_text_vs_command(self):
        path = self.root / "readme.md"
        path.write_bytes(b"test one")
        for cmd in ("", "python test.py"):
            p = Project(self.root, "doc", self.stop, ["readme.md"])
            policy = WritePolicy(SMART, p, cmd, self.confirm, self.stop)
            policy.apply(self.root, p.original, {"readme.md": "test two"}, True)
            self.assertEqual(self.confirm.call_count, int(bool(cmd)))
            undo(policy.backup)

    def test_read_budget_and_price(self):
        self.assertEqual(self.workflow(limit=0), 1)
        self.assertEqual(len(self.packets), 1)
        with self.assertRaises(Halt):
            Budget.create("4", ["1"] * 4, 0).allow_reads(1)

    def test_no_escape_no_secrets_or_hardlinks(self):
        (self.root / ".env").write_bytes(b"private")
        (self.root / "credentials.json").write_bytes(b"{}")
        (self.root / "bad.py").write_bytes(b'api_key = "dummyvalue"')
        (self.root / "a.rpk").write_bytes(b"private")
        os.link(self.a, self.root / "hard.py")
        project = Project(self.root, "app.py", self.stop)
        for name in ("../outside", ".env", "credentials.json", "bad.py", "a.rpk", "hard.py", "app.py"):
            with self.subTest(name=name), self.assertRaises(Halt):
                project.read({"read": [name]}, project.original)
        self.assertNotIn("bad.py", project.views)
        self.assertNotIn(".env", project.paths)

    def test_optional_file_boundary(self):
        p = Project(self.root, "app", self.stop, ["app.py"])
        with self.assertRaises(Halt):
            p.read({"read": ["lib/rules.py"]}, p.original)
        self.assertEqual(p.read({"search": "count = 1"}, p.original), {})
        with self.assertRaises(Halt):
            propose(p.original, '{"file":"app.py","old":"import","new":"abc"}', visible={})

    def test_change_while_awaiting_approval_does_not_get_overwritten(self):
        def edit(*args):
            self.b.write_bytes(b"manual")
            return True
        self.confirm.side_effect = edit
        self.assertEqual(self.workflow(), 1)
        self.assertEqual(self.b.read_bytes(), b"manual")
        self.verify.assert_not_called()

    def test_stop_during_prompt(self):
        self.confirm.side_effect = lambda *args: self.stop.set() or True
        self.assertEqual(self.workflow(), 1)
        self.assertEqual(self.b.read_bytes(), self.old)
        self.verify.assert_not_called()
