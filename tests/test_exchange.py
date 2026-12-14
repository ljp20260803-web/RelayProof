import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from relayproof.cli import main
from relayproof.exchange import Exchange, apply_edit, chat, isolated_codex, read_stream, route, sources
from relayproof.report import Report
from relayproof.workflow import Halt, PROMPTS, child_env, run


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.file = self.repo / "a.py"
        self.file.write_bytes(b"x = 1\r\n")
        (self.repo / ".env").write_bytes(b"PRIVATE")
        for cmd in [["init", "-q"], ["add", "-f", "a.py", ".env"], ["commit", "-qm", "fixture"]]:
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled", *cmd],
                           cwd=self.repo, check=True, capture_output=True)
        self.output = self.base / "run.html"
        self.report = Report(self.output, "translate <img> api_key=secret123", zh=True)
        self.files = sources(self.repo, ["a.py"])
        self.edit = {"file": "a.py", "old": "x = 1", "new": "x = 2"}

    def test_reject_unsafe_input(self):
        for name in (".env", "missing.py", "../a.py", str(self.file), ".git/config"):
            with self.subTest(name=name), self.assertRaises(Halt):
                sources(self.repo, [name])

    def test_one_precise_edit(self):
        apply_edit(self.repo, self.files, json.dumps(self.edit))
        self.assertEqual(self.file.read_bytes(), b"x = 2\r\n")

    def test_fail_closed(self):
        for obj in [None, {}, dict(self.edit, file="../escape"), dict(self.edit, old=""),
                    dict(self.edit, new="x = 1"), dict(self.edit, old=" "), dict(self.edit, old="y")]:
            with self.subTest(obj=obj), self.assertRaises(Halt):
                apply_edit(self.repo, self.files, json.dumps(obj))
        self.assertEqual(self.file.read_bytes(), b"x = 1\r\n")

    def test_concurrent_edit(self):
        self.file.write_bytes(b"manual")
        with self.assertRaises(Halt):
            apply_edit(self.repo, self.files, json.dumps(self.edit))
        self.assertEqual(self.file.read_bytes(), b"manual")

    def test_team_requires_distinct_models(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["run", "task", "--team", "--model", "same", "--refine-model", "codex:same",
                  "--apply", "--verify", "check"])

    def test_preflight_missing_key(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit), \
                contextlib.redirect_stderr(io.StringIO()):
            main(["run", "task", "--model", "gemini:test", "--file", "a.py", "--apply", "--verify", "check"])

    def test_provider_validation(self):
        self.assertEqual(route("codex:abc"), ("codex", "abc"))
        self.assertEqual(route("sta1n:x"), ("sta1n", "x"))
        with self.assertRaises(Halt):
            route("other:abc")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "secret123"})
    @patch("relayproof.exchange.urllib.request.build_opener")
    def test_http_error_no_retry(self, build):
        build.return_value.open.side_effect = urllib.error.HTTPError("", 429, "secret123", {}, None)
        with self.assertRaisesRegex(Halt, "HTTP 429") as exc:
            chat("gemini", "test", "task")
        self.assertNotIn("secret123", str(exc.exception))
        self.assertEqual(build.return_value.open.call_count, 1)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "example"})
    @patch("relayproof.exchange.urllib.request.build_opener")
    def test_truncated_api_reply(self, build):
        stream = build.return_value.open.return_value.__enter__.return_value
        stream.read.return_value = json.dumps({"choices": [{"message": {"content": "half"},
                                                            "finish_reason": "length"}]})
        with self.assertRaisesRegex(Halt, "incomplete"):
            chat("deepseek", "test", "task")

    @patch("relayproof.exchange.subprocess.run")
    def test_codex_final_public_message_only(self, launch):
        events = [{"type": "item.completed", "item": {"type": "reasoning", "text": "hidden"}},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "finished"}},
                  {"type": "turn.completed", "usage": {"input_tokens": 4, "output_tokens": 1}}]
        launch.return_value = subprocess.CompletedProcess([], 0, stdout="\n".join(map(json.dumps, events)))
        self.assertEqual(isolated_codex("model", "task")[0], "finished")
        self.assertIn("read-only", launch.call_args.args[0])

    @patch("relayproof.exchange.chat")
    def test_provider_handoffs_and_board(self, request):
        names = ["openai:a", "claude:b", "deepseek:c", "gemini:d"]
        models = dict(zip(PROMPTS, names))
        request.side_effect = [(answer, "returned", {"prompt_tokens": 10, "completion_tokens": 2})
                               for answer in ["first", "second", json.dumps(self.edit), "PASS\nx is two"]]
        self.report.configure(models, True)
        self.report.save()
        self.assertIn('http-equiv="refresh"', self.output.read_text("utf8"))
        with contextlib.redirect_stdout(io.StringIO()):
            result = run(self.repo, "task", models, [sys.executable, "-B", "-c", "import a; assert a.x==2"],
                         self.report, Exchange(["a.py"], self.report))
        self.assertEqual(result, 0)
        self.assertEqual([c.args[0] for c in request.call_args_list], ["openai", "claude", "deepseek", "gemini"])
        for call in request.call_args_list:
            self.assertNotIn("PRIVATE", call.args[2])
        packet = json.loads(request.call_args.args[2].split("\n")[-1])
        self.assertEqual(packet["original"], self.files)
        self.assertEqual(packet["files"]["a.py"], "x = 2\r\n")
        self.assertEqual(list(packet["handoffs"]), ["Plan", "Refine", "Execute"])
        html = self.output.read_text("utf8")
        for item in ["48", "4/4", "已接收", "本地验证", "returned", "Verification exit 0", *names]:
            self.assertIn(item, html)
        for item in ["<img>", "secret123", 'http-equiv="refresh"']:
            self.assertNotIn(item, html)

    def test_stream_completion(self):
        stream = (b': heartbeat\n\n'
                  b'data: {"model":"g","choices":[{"delta":{"content":"PASS"}}]}\n\n'
                  b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                  b'data: [DONE]\n')
        self.assertEqual(read_stream(io.BytesIO(stream)), ("PASS", "g", None))

    def test_interrupted_stream(self):
        for stream in [b'data: [DONE]\n', b'data: {"choices":[{"delta":{"content":"PASS"}}]}\n',
                       b'data: {"choices":[{"finish_reason":"length"}]}\n']:
            with self.assertRaises(Halt):
                read_stream(io.BytesIO(stream))

    @patch.dict(os.environ, {"STA1N_API_KEY": "private", "GEMINI_API_KEY": "private"})
    def test_verifier_environment(self):
        self.assertNotIn("STA1N_API_KEY", child_env())
        self.assertNotIn("GEMINI_API_KEY", child_env())
