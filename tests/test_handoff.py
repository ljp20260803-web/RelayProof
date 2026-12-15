"""Offline checks of handoff evidence, transport parameters and Qt interactions."""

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
from relayproof.direct import DirectSession
from relayproof.exchange import ENDPOINTS, Exchange, chat, isolated_codex
from relayproof.handoff import (
    FILENAME,
    PROMPT,
    read_handoff,
    render_handoff,
    write_handoff,
)
from relayproof.planning import Planning
from relayproof.project import Project
from relayproof.report import Report
from relayproof.workflow import Halt, git, run


class Efforts(unittest.TestCase):
    def test_payloads(self):
        env = {key: "fixture-key" for _, key in ENDPOINTS.values()}
        for provider in ENDPOINTS:
            for level, limit in zip(("default", "low", "medium", "high", "xhigh"), (4096, 4096, 8192, 16384, 32768)):
                with (
                    self.subTest(provider=provider, level=level),
                    patch.dict(os.environ, env),
                    patch("relayproof.exchange.urllib.request.build_opener") as build,
                ):
                    response = build.return_value.open.return_value.__enter__.return_value
                    if provider == "sta1n":
                        response.readline.side_effect = io.BytesIO(
                            b'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\ndata: [DONE]\n'
                        ).readline
                    elif provider == "openai":
                        response.read.return_value = json.dumps(
                            {
                                "status": "completed",
                                "output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}],
                            }
                        )
                    else:
                        response.read.return_value = '{"choices":[{"message":{"content":"OK"},"finish_reason":"stop"}]}'
                    self.assertEqual(chat(provider, "example", "test", level)[0], "OK")
                    data = json.loads(build.return_value.open.call_args.args[0].data)
                    self.assertEqual(data["max_output_tokens" if provider == "openai" else "max_tokens"], limit)
                    if level == "default":
                        self.assertNotIn("reasoning", data)
                        self.assertNotIn("reasoning_effort", data)
                    elif provider == "openai":
                        self.assertEqual(data["reasoning"], {"effort": level})
                    else:
                        self.assertEqual(data["reasoning_effort"], "high" if level == "xhigh" else level)

    def test_bad_effort_no_retry(self):
        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "example"}),
            patch("relayproof.exchange.urllib.request.build_opener") as build,
        ):
            build.return_value.open.side_effect = urllib.error.HTTPError("", 400, "private", {}, None)
            with self.assertRaisesRegex(Halt, "改回默认"):
                chat("deepseek", "m", "prompt", "high")
            self.assertEqual(build.return_value.open.call_count, 1)

    def test_codex_optional_arg(self):
        with patch("relayproof.exchange.subprocess.run") as launch:
            launch.return_value = subprocess.CompletedProcess([], 0, stdout='{"type":"turn.completed"}')
            isolated_codex("test", "question")
            self.assertNotIn("model_reasoning_effort", str(launch.call_args.args[0]))
            isolated_codex("test", "question", "xhigh")
            self.assertIn("model_reasoning_effort=xhigh", launch.call_args.args[0])


class TemporaryProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.code = self.root / "a.py"
        self.code.write_text("x = 1\n")
        self.report = Report(self.base / "report.html", "检查任务")
        self.target = self.root / FILENAME
        env = patch.dict(
            os.environ, {"OPENAI_API_KEY": "test-fixture-key", "XDG_STATE_HOME": tmp.name, "LOCALAPPDATA": tmp.name}
        )
        env.start()
        self.addCleanup(env.stop)

    def edit(self, old="1", new="2"):
        return (json.dumps({"file": "a.py", "old": old, "new": new}), "mock", None)


class Handoff(TemporaryProject):
    def test_git_ignore_idempotence_prepend_and_stale_preview(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "a.py")
        git(
            self.root,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "test",
        )
        scope = Project(self.root)
        write_handoff(self.root, "旧记录")
        write_handoff(self.root, "新记录", prepend=True)
        self.assertEqual(read_handoff(self.root), "新记录\n\n---\n\n旧记录")
        self.assertEqual((self.root / ".git/info/exclude").read_text().count("/" + FILENAME), 1)
        self.assertEqual(git(self.root, "status", "--porcelain"), b"")
        self.assertFalse(scope.snapshot(self.root).files)
        with self.assertRaises(Halt):
            write_handoff(self.root, "stale", expected=b"old")
        write_handoff(self.root, "替换")
        self.assertEqual(read_handoff(self.root), "替换")

    def test_links_blocked(self):
        outside = self.base / "original"
        outside.write_text("untouched")
        self.target.symlink_to(outside)
        with self.assertRaises(Halt):
            write_handoff(self.root, "bad")
        self.target.unlink()
        git(self.root, "init", "-q")
        exclude = self.root / ".git/info/exclude"
        exclude.unlink(missing_ok=True)
        exclude.symlink_to(outside)
        with self.assertRaises(Halt):
            write_handoff(self.root, "bad")
        self.assertFalse(self.target.exists())
        self.assertEqual(outside.read_text(), "untouched")

    def test_direct_changes_and_follow_after_export(self):
        session = DirectSession(
            Project(self.root, access="full"),
            self.report,
            "openai:a",
            verify=[sys.executable, "-c", "print('passed 2 tests')"],
        )
        with patch("relayproof.exchange.chat", side_effect=[self.edit(), self.edit("2", "3")]) as ask:
            session.turn("第一次", effort="medium")
            self.assertEqual(ask.call_args.kwargs["effort"], "medium")
            write_handoff(self.root, render_handoff(self.report), ignore=False)
            session.turn("第二次", effort="high")
            self.assertEqual(ask.call_args.kwargs["effort"], "high")
            self.assertNotIn(FILENAME, ask.call_args.args[2])
        self.report.source_title = "Codex · old"
        text = render_handoff(self.report)
        self.assertEqual(text.count("\n## "), 6)
        for value in ("Codex · old", "a.py  (+1 / -1)", "退出码 0", "passed 2 tests", "第二次", str(self.report.path)):
            self.assertIn(value, text)

    def test_rejected_no_false_edits_and_redaction(self):
        session = DirectSession(Project(self.root, access="ask", approve=lambda *_: False), self.report, "openai:a")
        with patch("relayproof.exchange.chat", return_value=self.edit()), self.assertRaises(Halt):
            session.turn("test-fixture-key")
        result = render_handoff(self.report)
        self.assertIn("拒绝写入", result)
        self.assertIn("未记录到实际文件改动", result)
        self.assertNotIn("test-fixture-key", result)
        write_handoff(self.root, result + "\nBearer private\napi_key=private\nsk-xyz\n密码：private")
        self.assertNotIn("private\n", self.target.read_text())
        self.assertNotIn("sk-xyz", self.target.read_text())

    def test_multi_efforts_and_changes(self):
        models = {k: "openai:" + k for k in ("Plan", "Refine", "Execute", "Review")}
        plan = Planning(models, 1)
        project = Project(self.root, access="full")
        exchange = Exchange(
            [], self.report, folder=True, project=project, planning=plan, efforts={"Plan": "high", "Execute": "low"}
        )
        with patch(
            "relayproof.exchange.chat",
            side_effect=[("plan", "a", None), ("ok", "b", None), self.edit(), ("PASS\nverified", "d", None)],
        ) as ask:
            result = run(
                self.root, "task", plan.models, [sys.executable, "-c", "print('all good')"], self.report, exchange
            )
        self.assertEqual(result, 0)
        self.assertEqual([c.kwargs.get("effort") for c in ask.call_args_list], ["high", None, "low", None])
        text = render_handoff(self.report)
        self.assertIn("a.py  (+1 / -1)", text)
        self.assertIn("all good", text)

    def test_single_cli_export(self):
        with (
            patch.object(Path, "cwd", return_value=self.root),
            patch("relayproof.exchange.chat", return_value=self.edit()) as ask,
        ):
            self.assertEqual(
                main(
                    [
                        "run",
                        "test",
                        "--single",
                        "--effort",
                        "high",
                        "--model",
                        "openai:test",
                        "--access",
                        "full",
                        "--export-handoff",
                    ]
                ),
                0,
            )
        self.assertTrue(self.target.exists())
        self.assertEqual(ask.call_args.kwargs["effort"], "high")


try:
    from PyQt5.QtWidgets import QApplication, QPlainTextEdit, QPushButton
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Requires Qt")
class HandoffUI(TemporaryProject):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def test_copy_write_and_reimport(self):
        from relayproof.desktop_qt import Window
        from relayproof.ui_dialogs import Sheet, export_handoff

        with patch("relayproof.profile.store_key", return_value=""):
            w = Window()
        self.addCleanup(w.deleteLater)
        w.run_root, w.run_report = self.root, self.report
        self.report.finish(True, "done")

        def choose(dialog):
            editor = dialog.findChild(QPlainTextEdit)
            editor.setPlainText("我的进度")
            if copy_only:
                next(b for b in dialog.findChildren(QPushButton) if b.text() == "仅复制内容").click()
            else:
                dialog.submit_btn.click()
            return dialog.result()

        with patch.object(Sheet, "exec_", choose), patch("relayproof.ui_dialogs.QApplication.clipboard") as clipboard:
            copy_only = True
            export_handoff(w)
            clipboard.return_value.setText.assert_called_with("我的进度")
            self.assertFalse(self.target.exists())
            copy_only = False
            export_handoff(w)
            clipboard.return_value.setText.assert_called_with(PROMPT)
            self.assertEqual(read_handoff(self.root), "我的进度")
            w.select_root(self.root)
            self.assertFalse(w.resume_file.isHidden())
            w.resume_file.click()
            self.assertEqual(w.memory, "我的进度")
            self.assertTrue(w.resume_file.isHidden())

    def test_effort_picker_and_restore(self):
        from relayproof.desktop_qt import Window
        from relayproof.ui_dialogs import Sheet

        def choose(dialog):
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "高").click()
            dialog.submit_btn.click()
            return dialog.result()

        with patch("relayproof.profile.store_key", return_value=""), patch.object(Sheet, "exec_", choose):
            w = Window()
            self.addCleanup(w.deleteLater)
            with patch.object(w, "load"):
                w.pick_model("Plan")
            self.assertEqual(w.efforts["Plan"], "high")
            w.set_direct_effort("xhigh")
            w.save()
            other = Window()
            self.addCleanup(other.deleteLater)
            self.assertEqual(other.efforts["Plan"], "high")
            self.assertEqual(other.direct_effort, "xhigh")
