import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from relayproof.exchange import Exchange, chat
from relayproof.folder import Folder, example, read_files, syntax_check
from relayproof.profile import activate, previous, remember, store_key
from relayproof.report import Report
from relayproof.workflow import Halt, PROMPTS, run


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.path = self.root / "code.py"
        self.path.write_bytes(b"x = 0\n")
        self.names = ["code.py"]
        self.models = {role: "openai:fixture" for role in PROMPTS}
        self.output = self.base / "report.html"
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.addCleanup(self.quiet.__exit__, None, None, None)
        self.report = Report(self.output, "task")

    def test_decline_credential_files(self):
        for name in ("RelayProof.rpk", "openai.DPAPI"):
            (self.root / name).write_text("sample")
            with self.assertRaises(Halt):
                read_files(self.root, [name])

    def test_model_cannot_create_evidence(self):
        report = Report(self.output, "test")
        report.start("Execute", "example")
        report.note("Verification exit 0 <small class=verified>")
        report.finish(False, "Stopped")
        page = self.output.read_text("utf8")
        self.assertNotIn('<small class="verified">', page)
        self.assertNotIn('<small class="change">', page)
        self.assertIn('<small class="reply">', page)

    def test_profile_integrity(self):
        import base64
        from relayproof.profile import open_bundle
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError:
            self.skipTest("Optional portable extra not installed")
        key, nonce = os.urandom(32), os.urandom(12)
        code = base64.urlsafe_b64encode(key).decode().rstrip("=")
        values = {"openai": "one", "sta1n": "two"}

        def pack(data):
            return b"RP01" + nonce + AESGCM(key).encrypt(nonce, json.dumps(data).encode(), b"RP01")

        triple = dict(values, aliyun="third")
        self.assertEqual(open_bundle(pack(triple), code), triple)
        with self.assertRaises(Halt):
            open_bundle(pack(dict(values, aliyun="")), code)
        blob = pack(values)
        self.assertEqual(open_bundle(blob, code), values)
        for sample, password in [(blob, "wrong"), (blob[:-1], code), (blob, "A"*43),
                                 (pack(dict(values, url="third-party")), code),
                                 (pack(dict(values, openai="")), code)]:
            with self.assertRaises(Halt):
                open_bundle(sample, password)

    def test_index_search_without_opening_chat_files(self):
        import sqlite3
        from relayproof.profile import task_index

        db = sqlite3.connect(self.base / "state_5.sqlite")
        db.execute("create table threads(id, title, name, cwd, updated_at, archived)")
        db.execute("insert into threads values('id','Initial','Renamed','project',100,1)")
        db.commit()
        db.close()
        (self.base / "session_index.jsonl").write_text(
            '{"id":"id","thread_name":"Sidebar"}\nnot json\n', encoding="utf8")
        with patch.dict(os.environ, {k: str(self.base) for k in ("CODEX_HOME", "LOCALAPPDATA", "XDG_STATE_HOME")}):
            found = task_index()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][2:4], ("Renamed", "project"))
        self.assertIn("Sidebar", found[0][4])
        self.assertIn("Initial", found[0][4])

    def team_run(self, answers):
        from relayproof.budget import Budget

        slots = ("Plan", "Plan_2", "Refine", "Refine_2", "Execute", "Execute_2", "Review", "Review_2")
        team = {slot: "openai:" + slot.lower() for slot in slots}
        with self.assertRaises(Halt):
            Budget.create("7", ["1"]*8, slots=slots)
        plan = Budget.create("8", ["1"]*8, slots=slots)
        report = Report(self.output, "test")
        self.packets = []
        self.writes = []

        def respond(site, model, prompt):
            self.packets.append(json.loads(prompt.splitlines()[-1]))
            self.writes.append(self.path.read_bytes())
            return answers[len(self.packets)-1], model, {"input_tokens": 3, "output_tokens": 2}

        self.answers = ["plan" * 800, "another plan", "critique", "refined plan",
                        '{"file":"code.py","old":"x = 0","new":"x = 1"}']
        answers = self.answers + answers
        self.checks = []

        def verify():
            self.checks.append(self.path.read_bytes())
            return 0

        with patch("relayproof.exchange.chat", side_effect=respond):
            result = run(self.root, "test", team, verify, report,
                         Exchange(self.names, report, plan, folder=True, compact=True), selected=self.names)
        return result, report, plan

    def test_multi_stage_order_and_limited_context(self):
        edit = '{"file":"code.py","old":"x = 1","new":"x = 2"}'
        result, report, plan = self.team_run([edit, "PASS\nevidence", "PASS\nsecond check"])
        self.assertEqual(result, 0)
        self.assertEqual(plan.calls, 8)
        self.assertEqual(plan.tokens, 40)
        self.assertEqual(len(report.steps), 9)
        self.assertIn("8/8", self.output.read_text("utf8"))
        self.assertEqual(self.checks, [b"x = 2\n"])
        self.assertEqual(self.writes[:6], [b"x = 0\n"]*6)
        self.assertIn("Plan", self.packets[1]["handoffs"])
        self.assertTrue(all(sum(map(len, p["handoffs"].values())) <= 1200 for p in self.packets))
        self.assertEqual(self.packets[5]["files"]["code.py"], "x = 1\n")
        self.assertEqual(self.packets[-1]["handoffs"], {})
        self.assertEqual(self.packets[-1]["evidence"]["exit"], 0)
        self.assertEqual(report.steps["Plan"]["notes"][0], "plan"*800)

    def test_second_edit_invalid_does_not_write_first(self):
        result, report, plan = self.team_run(["invalid"])
        self.assertEqual(result, 1)
        self.assertEqual(plan.calls, 6)
        self.assertEqual(self.path.read_bytes(), b"x = 0\n")
        self.assertFalse(self.checks)

    def test_independent_reviews_require_unanimity(self):
        result, report, plan = self.team_run(["NO_CHANGE", "REJECT\nwrong", "PASS\nok"])
        self.assertEqual(result, 1)
        self.assertEqual(plan.calls, 8)
        self.assertEqual(self.checks, [b"x = 1\n"])
        self.assertIn("rejected", report.message)

    def test_scope(self):
        for path in ["../code.py", str(self.path), ".git/config", ".env", ".env.dev", "./code.py"]:
            with self.assertRaises(Halt):
                read_files(self.root, [path])

    def test_plain_folder_lock(self):
        f = Folder(self.root, self.names)
        with f.lock(), self.assertRaises(Halt):
            with f.lock():
                self.fail("duplicate lock")
        with f.lock():
            self.assertFalse(f.snapshot(self.root).files)

    def test_snapshot_drift(self):
        f = Folder(self.root, self.names)
        self.path.write_bytes(b"x = 1\n")
        self.assertEqual(f.snapshot(self.root).files, ("code.py",))

    def test_syntax_check_does_not_import(self):
        self.path.write_bytes(b"raise RuntimeError()")
        self.assertEqual(syntax_check(self.root, self.names), 0)
        self.path.write_bytes(b"if (")
        self.assertEqual(syntax_check(self.root, self.names), 1)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"})
    @patch("relayproof.exchange.urllib.request.build_opener")
    def test_responses(self, build):
        res = build.return_value.open.return_value.__enter__.return_value
        res.read.return_value = json.dumps({"status": "completed", "model": "actual",
            "output": [{"type": "reasoning"}, {"type": "message", "content": [
                {"type": "output_text", "text": "public"}]}]})
        self.assertEqual(chat("openai", "fixture", "question"), ("public", "actual", None))
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertIs(json.loads(request.data)["store"], False)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"})
    @patch("relayproof.exchange.urllib.request.build_opener")
    def test_responses_partial(self, build):
        res = build.return_value.open.return_value.__enter__.return_value
        res.read.return_value = '{"status":"incomplete"}'
        with self.assertRaises(Halt):
            chat("openai", "fixture", "question")
        self.assertEqual(build.return_value.open.call_count, 1)

    @patch.dict(os.environ, {"PATH": ""})
    @patch("relayproof.exchange.chat")
    def test_without_codex_or_git(self, ask):
        ask.side_effect = [(s, "actual", {}) for s in ["plan", "agree",
                           '{"file":"code.py","old":"x = 0","new":"x = 1"}', "PASS\nx = 1"]]
        agent = Exchange(self.names, self.report, folder=True, memory="previous evidence")
        with patch("relayproof.workflow.git", side_effect=AssertionError):
            code = run(self.root, "change", self.models, [sys.executable, "-B", "-c", "import code; assert code.x==1"],
                       self.report, agent, selected=self.names)
        self.assertEqual(code, 0)
        self.assertEqual(self.path.read_bytes(), b"x = 1\n")
        self.assertIn("previous evidence", ask.call_args.args[-1])

    @patch.dict(os.environ, {"PATH": ""})
    def test_no_external_demo(self):
        for failure in (False, True):
            self.assertEqual(example(Report(self.output, "red"), failure), int(failure))

    @patch.dict(os.environ, {}, clear=False)
    def test_empty_keys(self):
        with self.assertRaises(Halt):
            activate("openai", "bad key")

    def test_history_scoped(self):
        with patch("relayproof.profile.history_dir", return_value=self.base):
            self.report.path = self.root / "report.html"
            self.report.start("Plan", "fixture")
            self.report.note("hello api_key=PRIVATE")
            remember(self.report, self.root)
            _, value = previous(self.root)
            self.assertIn("hello", value)
            self.assertNotIn("PRIVATE", value)
            with self.assertRaises(Halt):
                previous(self.base)

    @unittest.skipUnless(os.name == "nt", "DPAPI")
    def test_windows_protected_key(self):
        with patch("relayproof.profile.home", return_value=self.base):
            store_key("openai", "test-fixture-only")
            self.assertNotIn(b"test-fixture-only", (self.base / "openai.dpapi").read_bytes())
            self.assertEqual(store_key("openai"), "test-fixture-only")
            store_key("openai", "")
            self.assertEqual(store_key("openai"), "")

    def test_multiple_edits_preflight(self):
        from relayproof.exchange import apply_edit
        second = self.root / "second.py"
        second.write_bytes(b"value = 0\n")
        originals = read_files(self.root, ["code.py", "second.py"])
        edits = [{"file": "code.py", "old": "0", "new": "7"},
                 {"file": "second.py", "old": "missing", "new": "7"}]
        with self.assertRaises(Halt):
            apply_edit(self.root, originals, json.dumps({"edits": edits}), folder=True)
        self.assertEqual(read_files(self.root, originals), originals)
        edits[1]["old"] = "0"
        apply_edit(self.root, originals, json.dumps({"edits": edits}), folder=True)
        self.assertEqual(second.read_bytes(), b"value = 7\n")
        self.assertEqual(self.path.read_bytes(), b"x = 7\n")
