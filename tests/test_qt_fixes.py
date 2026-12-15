"""Regression checks for the native model picker and staged approvals."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QLineEdit, QListWidget, QPushButton
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Requires the optional Qt desktop")
class DesktopFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from relayproof.desktop_qt import Window

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        env = patch.dict(os.environ, {"XDG_STATE_HOME": directory.name, "LOCALAPPDATA": directory.name})
        env.start()
        self.addCleanup(env.stop)
        with patch("relayproof.profile.store_key", return_value=""):
            self.window = Window()
        self.addCleanup(self.window.deleteLater)

    def test_startup_loads_saved_keys_without_overwriting_environment(self):
        from relayproof.desktop_qt import PROVIDERS, Window
        from relayproof.exchange import ENDPOINTS
        from relayproof.workflow import Halt

        self.assertEqual(set(ENDPOINTS), {"openai", "sta1n", "aliyun", "deepseek"})
        self.assertEqual(set(PROVIDERS.values()), set(ENDPOINTS))
        attempted = []

        def lookup(provider, *, timeout):
            attempted.append(provider)
            if provider == "deepseek":
                raise Halt("locked")
            return "fixture-" + provider

        with patch.dict(os.environ, {"OPENAI_API_KEY": "session-only"}), patch(
            "relayproof.profile.store_key", side_effect=lookup
        ), patch("relayproof.desktop_qt.catalog") as catalog:
            for name in ("STA1N_API_KEY", "ALIYUN_API_KEY", "DEEPSEEK_API_KEY"):
                os.environ.pop(name, None)
            window = Window()
            self.addCleanup(window.deleteLater)
            self.assertCountEqual(attempted, ["sta1n", "aliyun", "deepseek"])
            self.assertEqual(os.environ["OPENAI_API_KEY"], "session-only")
            self.assertEqual(os.environ["STA1N_API_KEY"], "fixture-sta1n")
            self.assertEqual(os.environ["ALIYUN_API_KEY"], "fixture-aliyun")
            self.assertTrue(window.keys_ready())
            self.assertEqual(window.connected.text(), "3 已载入")
            self.assertNotIn("fixture-", window.footer.text())
            catalog.assert_not_called()

    def test_legacy_codex_selection_does_not_break_desktop(self):
        from relayproof.desktop_qt import MIXED, Window
        from relayproof.profile import home, save_team
        from relayproof.ui_dialogs import LABELS

        (home() / "main-model").write_text("codex:legacy")
        save_team({"models": dict(MIXED, Refine="codex:legacy")})
        with patch("relayproof.profile.store_key", return_value=""):
            window = Window()
            self.addCleanup(window.deleteLater)
        self.assertNotIn("codex", LABELS)
        self.assertEqual(window.direct_model, MIXED["Execute"])
        self.assertNotIn("codex:legacy", window.models.values())

    def test_directory_fallback_and_rejection(self):
        from relayproof.catalogs import cached_catalog

        w = self.window
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
            w.catalog_done("openai", 0, ["test-model"], "")
            w.catalog_done("openai", 0, [], "网络中断")
            self.assertEqual(w.catalogs["openai"], ["test-model"])
            self.assertEqual(cached_catalog("openai"), ["test-model"])
            w.catalog_done("openai", 0, [], "HTTP 401", True)
            self.assertNotIn("openai", w.catalogs)
            self.assertFalse(cached_catalog("openai"))
            w.catalog_versions["openai"] = 1
            w.catalog_done("openai", 0, ["stale"], "")
            self.assertFalse(cached_catalog("openai"))

    def test_search_selects_complete_model_id(self):
        from relayproof.ui_dialogs import Sheet, model_picker

        window = self.window
        models = {"Plan": "sta1n:original"}
        window.catalogs["sta1n"] = ["other", "gemini-test-a", "gemini-test-b"]

        def filter_and_apply(dialog):
            query, identifier = dialog.findChildren(QLineEdit)
            QTest.keyClicks(query, "gemini")
            self.assertEqual(dialog.findChild(QListWidget).currentRow(), 0)
            self.assertEqual(identifier.text(), "gemini-test-a")
            dialog.submit_btn.click()
            return dialog.result()

        with patch.object(Sheet, "exec_", filter_and_apply):
            self.assertTrue(model_picker(window, window, models, "Plan"))
        self.assertEqual(models["Plan"], "sta1n:gemini-test-a")

    def test_multiple_files_commit_only_after_last_approval(self):
        from relayproof.desktop_qt import PRESETS
        from relayproof.ui_run import start_run

        window = self.window
        window.set_models(PRESETS["仅 OpenAI"])
        window.rounds = 1
        window.root = self.root
        window.task.setPlainText("Update three files")
        files = ["a.py", "b.py", "c.py"]
        changes = [{"file": name, "old": "1", "new": "2"} for name in files]
        for name in files:
            (self.root / name).write_text("x = 1\n")

        def contents():
            return [(self.root / name).read_text() for name in files]

        def wait_for(condition):
            for _ in range(250):
                QTest.qWait(20)
                if condition():
                    return
            self.fail(window.footer.text())

        def click(text):
            buttons = window.audit.approval.findChildren(QPushButton)
            next(b for b in buttons if b.text() == text).click()

        os.environ["OPENAI_API_KEY"] = "fixture"
        for reject in (True, False):
            answers = ["plan", "agree", json.dumps({"edits": changes}), "PASS\nverified"]
            replies = [(text, "test", None) for text in answers]
            with patch("relayproof.ui_run.dialogs.confirm", return_value=True), patch(
                "relayproof.exchange.chat", side_effect=replies
            ):
                start_run(window)
                wait_for(lambda: window.audit.pending is not None)
                for index, name in enumerate(files, 1):
                    self.assertEqual(window.audit.file_label.text(), f"{name} · {index} / 3")
                    self.assertIn(f"--- a/{name}", window.audit.preview.toPlainText())
                    self.assertEqual(window.audit.preview.toPlainText().count("--- a/"), 1)
                    self.assertEqual(contents(), ["x = 1\n"] * 3)
                    if reject and index == 2:
                        click("拒绝")
                        break
                    click("批准此文件")
                wait_for(lambda: not window.running)
                self.assertEqual(contents(), ["x = 1\n" if reject else "x = 2\n"] * 3)
                self.assertEqual(window.status.text(), "已中止" if reject else "复审通过")
