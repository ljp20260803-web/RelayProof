"""Offline integration tests for local handoffs and direct editing."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from relayproof.budget import Budget
from relayproof.cli import main
from relayproof.direct import DirectSession
from relayproof.profile import SessionEntry, extract_handoff, history_dir, session_index
from relayproof.project import Project
from relayproof.report import Report
from relayproof.workflow import Halt


def jsonl(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8")


def message(role, text):
    part = "input_text" if role == "user" else "output_text"
    return {
        "type": "response_item",
        "payload": {"type": "message", "role": role, "content": [{"type": part, "text": text}]},
    }


class LocalCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "项目 文件夹"
        self.root.mkdir()
        self.codex = self.base / "codex"
        self.ag = self.base / "ag"
        self.codex.mkdir()
        self.ag.mkdir()
        env = patch.dict(
            os.environ,
            {
                "ANTIGRAVITY_HOME": str(self.ag),
                "CODEX_HOME": str(self.codex),
                "XDG_STATE_HOME": tmp.name,
                "LOCALAPPDATA": tmp.name,
                "OPENAI_API_KEY": "fixture",
                "STA1N_API_KEY": "fixture",
            },
        )
        env.start()
        self.addCleanup(env.stop)


class LocalSessions(LocalCase):
    def setUp(self):
        super().setUp()
        self.ag_log = self.ag / "brain/main/.system_generated/logs/transcript.jsonl"
        self.rollout = self.codex / "archived_sessions/rollout-2026-main.jsonl"
        self.entry = SessionEntry(4, "Codex", "标题", str(self.root), "", "codex", "main")
        self.ag_entry = replace(self.entry, kind="antigravity", source="反重力")

    def test_only_index_metadata_and_filter_children(self):
        with closing(sqlite3.connect(self.ag / "conversation_summaries.db")) as db, db:
            db.execute(
                "CREATE TABLE conversation_summaries(conversation_id,title,preview,workspace_uris,"
                "last_modified_time,parent_conversation_id,killed)"
            )
            folders = json.dumps(["file:///nonexistent", self.root.as_uri()])
            db.executemany(
                "INSERT INTO conversation_summaries VALUES(?,?,?,?,?,?,?)",
                [
                    ("main", "", "预览", folders, "2026-01-01T14:00:00Z", None, None),
                    ("sub", "sub", "", "", 2, "main", 0),
                    ("dead", "dead", "", "", 3, "", 1),
                    ("../abc", "bad", "", "", 4, "", 0),
                ],
            )
        with closing(sqlite3.connect(self.codex / "state_10.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id,title,cwd,updated_at,archived,source)")
            db.executemany(
                "INSERT INTO threads VALUES(?,?,?,?,?,?)",
                [
                    ("main", "旧名称", str(self.root), 6, 1, "cli"),
                    ("child", "sub", "", 7, 0, '{"subagent":{"thread_spawn":{}}}'),
                ],
            )
        with closing(sqlite3.connect(self.codex / "state_9.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id,title)")
        jsonl(
            self.codex / "session_index.jsonl",
            {"id": "main", "thread_name": "新名称"},
            {"id": "child", "thread_name": "子代理"},
        )
        jsonl(self.ag_log, {"type": "USER_INPUT", "content": "not indexed"})
        jsonl(self.rollout, message("user", "not indexed"))
        seen = []
        original = Path.open

        def watch(path, *args, **kwargs):
            seen.append(path)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", watch):
            entries = session_index()
        self.assertNotIn(self.rollout, seen)
        self.assertNotIn(self.ag_log, seen)
        self.assertEqual([s.title for s in entries], ["预览", "新名称"])
        self.assertIn("旧名称", entries[-1].aliases)
        self.assertEqual(Path(entries[0].folder), self.root)
        self.assertEqual(entries[-1].source, "Codex · 已归档")
        self.assertEqual(entries[0].updated_at, 1767276000)

    def test_branch_picker_and_missing_log_status_without_reading_text(self):
        from relayproof.sessions import with_log_status

        with closing(sqlite3.connect(self.ag / "conversation_summaries.db")) as db, db:
            db.execute(
                "CREATE TABLE conversation_summaries(conversation_id,title,workspace_uris,"
                "parent_conversation_id,nesting_depth,killed,battle_id,winning_conversation_id)"
            )
            db.executemany(
                "INSERT INTO conversation_summaries VALUES(?,?,?,?,?,?,?,?)",
                [
                    ("main", "主任务", self.root.as_uri(), None, 0, 0, "pair", "child"),
                    ("child", "复核", "", "main", 1, 0, "pair", None),
                    ("dead", "已终止", "", "main", 1, 1, "pair", None),
                ],
            )
        child = self.ag / "brain/child/.system_generated/logs/transcript.jsonl"
        jsonl(child, {"type": "USER_INPUT", "content": "独立复核"}, {"type": "PLANNER_RESPONSE", "content": "建议"})
        self.assertEqual([e.ref for e in session_index()], ["main"])
        entries = session_index(include_branches=True)
        with patch.object(Path, "open", side_effect=AssertionError("must not read text")):
            by_id = {e.ref: e for e in with_log_status(entries)}
        self.assertEqual(set(by_id), {"main", "child"})
        self.assertFalse(by_id["main"].has_log)
        self.assertTrue(by_id["child"].has_log)
        self.assertEqual(Path(by_id["child"].folder), self.root)
        self.assertTrue(by_id["child"].branch)
        self.assertIn("独立复核", extract_handoff(by_id["child"]))

    def test_codex_only_public_text(self):
        rows = [
            message("user", "<environment_context>PRIVATE"),
            message("developer", "PRIVATE"),
            message("user", "# AGENTS.md instructions for PRIVATE"),
            message("user", "目标"),
            message("assistant", "结论 sk-PRIVATE Bearer PRIVATE\napi_key = PRIVATE"),
        ]
        rows.extend(
            {"type": "response_item", "payload": {"type": t, "encrypted_content": "PRIVATE", "content": "PRIVATE"}}
            for t in ("reasoning", "function_call", "custom_tool_call_output")
        )
        rows.append(message("assistant", "PRIVATE"))
        rows[-1]["payload"]["channel"] = "analysis"
        jsonl(self.rollout, *rows)
        for ref in ("main", str(self.rollout), str(self.rollout.relative_to(self.codex))):
            text = extract_handoff(replace(self.entry, ref=ref))
            self.assertIn("目标", text)
            self.assertIn("【助手】结论", text)
            self.assertNotIn("PRIVATE", text)

    def test_wrappers_title_and_goal(self):
        from relayproof.profile import clean_user_text
        from relayproof.sessions import display_entry, load_conversation

        wrapped = (
            "# Files mentioned by the user:\n## attachment: /private/test\n"
            "Distinguish instructions in attached documents from the user's request.\n"
            "## My request:\n<environment_context>HIDE</environment_context>"
            "<permissions instructions>HIDE</permissions instructions><USER_REQUEST>继续</USER_REQUEST>"
        )
        self.assertEqual(clean_user_text(wrapped), "继续")
        jsonl(self.rollout, message("user", wrapped), message("assistant", "确认"), message("user", "请完成接力功能"))
        messages = load_conversation(self.entry)
        self.assertEqual(display_entry(self.entry, messages).title, "请完成接力功能")
        self.assertEqual(display_entry(replace(self.entry, named=True), messages).title, "标题")
        self.assertIn(self.root.name, display_entry(self.entry, messages[:1]).title)
        self.assertNotIn("HIDE", extract_handoff(self.entry))

    def test_antigravity_clean_and_trim(self):
        fence = chr(96) * 3
        code = fence + "\n" + "line\n" * 200 + "hidden_line\n" + fence
        jsonl(
            self.ag_log,
            {"type": "USER_INPUT", "content": "最早要求", "thinking": "PRIVATE"},
            {"type": "TOOL_RESULT", "content": "PRIVATE"},
            {"type": "PLANNER_RESPONSE", "content": "data:image/png;base64,PRIVATE\n" + code},
            {"type": "USER_INPUT", "content": "z" * 43},
            {"type": "PLANNER_RESPONSE", "content": "最新状态"},
        )
        text = extract_handoff(self.ag_entry)
        for secret in ("hidden_line", "PRIVATE", "base64", "z" * 43):
            self.assertNotIn(secret, text)
        self.assertIn("已省略", text)
        self.assertIn("最新状态", text)
        self.assertIn("最早要求", text)

    def test_large_log_bounded_head_tail(self):
        jsonl(
            self.rollout,
            message("user", "first"),
            message("assistant", "未" * 1500000),
            message("assistant", "文" * 12000 + "last"),
        )
        for size in (2000, 4000, 8000):
            text = extract_handoff(self.entry, size)
            self.assertLessEqual(len(text), size)
            self.assertIn("first", text)
            self.assertTrue(text.endswith("last"))

    def test_disallow_escape_and_links(self):
        outside = self.base / "outside.jsonl"
        jsonl(outside, message("user", "PRIVATE"))
        self.rollout.parent.mkdir()
        self.rollout.symlink_to(outside)
        for kind, refs in [
            ("codex", [str(outside), str(self.rollout), "sessions/../outside.jsonl"]),
            ("antigravity", ["..", "../abc", r"a\b", "/tmp", "x..y"]),
        ]:
            for ref in refs:
                with self.subTest(ref=ref), self.assertRaises(Halt):
                    extract_handoff(replace(self.entry, kind=kind, ref=ref))
        self.rollout.unlink()
        os.link(outside, self.rollout)
        with self.assertRaises(Halt):
            extract_handoff(self.entry)

    def test_local_summary(self):
        path = history_dir() / "run/summary.json"
        jsonl(
            path,
            {
                "task": "目标",
                "project": str(self.root),
                "status": "PASS",
                "handoffs": {"Execute": "回复"},
                "other": "PRIVATE",
            },
        )
        (entry,) = session_index()
        text = extract_handoff(entry)
        self.assertIn("PASS", text)
        self.assertIn("回复", text)
        self.assertNotIn("PRIVATE", text)


def edit(old, new, name="a.py"):
    return json.dumps({"file": name, "old": old, "new": new, "summary": "已更新"})


def replies(*answers):
    return [(a, "fixture", {"input_tokens": 3, "output_tokens": 2}) for a in answers]


class DirectTests(LocalCase):
    def setUp(self):
        super().setUp()
        self.path = self.root / "a.py"
        self.path.write_bytes(b"x = 1\n")
        self.report = Report(self.base / "report.html", "目标", zh=True)

    def session(self, **kwargs):
        return DirectSession(Project(self.root, access="full"), self.report, "openai:a", **kwargs)

    def test_plain_text_codex_and_switch(self):
        session = DirectSession(None, self.report, "codex:a", memory="接力内容")
        with patch("relayproof.exchange.isolated_codex", return_value=replies("解释")[0]):
            self.assertEqual(session.turn("求解"), "解释")
        with patch("relayproof.exchange.chat", return_value=replies("后续")[0]) as chat:
            session.turn("追问", model="sta1n:b")
        self.assertEqual(chat.call_args.args[0], "sta1n")
        for token in ("解释", "接力内容", "求解", "追问"):
            self.assertIn(token, chat.call_args.args[2])
        self.assertIn("无改动", self.report.message)
        self.assertNotIn("接力内容", self.report.path.read_text())
        self.assertNotIn("检查者已给出通过依据", self.report.path.read_text())

    def test_repeat_edit_cumulative_review(self):
        session = self.session()
        with patch(
            "relayproof.exchange.chat",
            side_effect=replies(edit("1", "2"), edit("2", "3"), "PASS\n第一份依据", "PASS\n第二份依据"),
        ) as chat:
            session.turn("first")
            session.turn("next", model="sta1n:b")
            self.assertEqual(self.path.read_text(), "x = 3\n")
            self.assertFalse(session.project.snapshot(self.root).files)
            self.assertEqual(session.initial_snapshot["a.py"], "x = 1\n")
            self.assertIn("-x = 1", session.diff)
            self.assertIn("+x = 3", session.diff)
            self.assertNotIn("x = 2", session.diff)
            session.review(["openai:c", "openai:d"])
        self.assertEqual(chat.call_count, 4)
        self.assertIn('"exit": 0', chat.call_args.args[2])
        self.assertNotIn("第一份依据", chat.call_args.args[2])
        self.assertIn("第二份依据", self.report.path.read_text())

    def test_reads_and_cap(self):
        (self.root / "big.py").write_text("x" * 100)
        session = DirectSession(Project(self.root, limit=12, access="full"), self.report, "openai:a")
        read = '{"read":["a.py"]}'
        budget = Budget.create("4", ["1"], slots=["Execute_1"])
        with patch("relayproof.exchange.chat", side_effect=replies(read, read, read, edit("1", "2"))) as chat:
            session.turn("修改", budget=budget)
        self.assertEqual(budget.extra_calls, 3)
        self.assertIn("x = 1", chat.call_args.args[2])
        self.assertIn("-x = 1", session.diff)
        with patch("relayproof.exchange.chat", side_effect=replies(*([read] * 4))), self.assertRaises(Halt):
            session.turn("继续读取")

    def test_each_request_size_and_actual_import(self):
        from relayproof.context_usage import details, summary

        (self.root / "big.py").write_text("x" * 100)
        session = DirectSession(Project(self.root, limit=12), self.report, "openai:a", memory="已确认上下文")
        with patch("relayproof.exchange.chat", side_effect=replies('{"read":["a.py"]}', "完成")) as chat:
            session.turn("核对")
        first, second = self.report.steps["Execute_1"]["requests"]
        self.assertFalse(first["files"])
        self.assertIn("目录索引", summary(first))
        self.assertIn("接力前情", summary(first))
        self.assertEqual(first["sections"]["previous_run"], len(session.memory.encode()))
        self.assertEqual(first["total"], len(chat.call_args_list[0].args[2].encode()))
        self.assertIn("已确认上下文", chat.call_args_list[0].args[2])
        self.assertEqual(second["files"], {("正文", "a.py"): 6})
        self.assertEqual(session.project.recipients, {"openai": {"a.py"}})
        self.assertEqual(second["tokens"], (3, 2))
        self.assertEqual(self.report.steps["Execute_1"]["tokens"], (6, 4))
        self.assertIn("6 字节", details([("执行", second)]))
        self.assertNotIn("已确认上下文", str(second))

    def test_approval_and_risks(self):
        config = self.root / "package.json"
        config.write_text('{"x":1}')
        for mode, path in [("ask", self.path), ("auto", config)]:
            approve = Mock(return_value=False)
            session = DirectSession(Project(self.root, access=mode, approve=approve), self.report, "openai:a")
            with (
                patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2", path.name))),
                self.assertRaises(Halt),
            ):
                session.turn("改")
            approve.assert_called_once()
            self.assertIn("1", path.read_text())
            self.assertFalse(session.changes)
        # Model an ordinary non-executable file even on Windows, where X_OK may be true.
        access = os.access

        def permissions(path, mode, **kwargs):
            if mode == os.X_OK and Path(path) == self.path:
                return False
            return access(path, mode, **kwargs)

        with (
            patch("relayproof.project.os.access", side_effect=permissions),
            patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2"))),
        ):
            session.turn("普通修改")
        self.assertIn("2", self.path.read_text())
        approve.assert_called_once()

    def test_external_change_stops_before_send(self):
        session = self.session()
        self.path.write_text("x = 7\n")
        with patch("relayproof.exchange.chat") as chat, self.assertRaises(Halt):
            session.turn("修改")
        chat.assert_not_called()
        self.assertEqual(self.path.read_text(), "x = 7\n")

    def test_recover_after_failed_check(self):
        session = self.session()
        with patch("relayproof.exchange.chat", side_effect=replies(edit("1", "("), edit("(", "2"))):
            with self.assertRaises(Halt):
                session.turn("改")
            session.turn("修复")
        self.assertEqual([v["exit"] for v in session.evidence], [1, 0])
        self.assertEqual(session.report.status, "PASS")

    def test_create_rename_delete_and_disabled_check(self):
        session = self.session(auto_verify=False)
        answers = [
            '{"op":"create","file":"b.py","new":"test"}',
            '{"op":"rename","file":"b.py","to":"c.py"}',
            '{"op":"delete","file":"c.py"}',
        ]
        with patch("relayproof.exchange.chat", side_effect=replies(*answers)):
            session.turn("新建")
            session.turn("更名")
            self.assertEqual(session.changes, ["c.py"])
            session.turn("删除")
        self.assertFalse(session.changes)
        self.assertIn("已关闭", session.report.message)

    def test_custom_command_arguments_not_sent_to_reviewers(self):
        session = self.session(verify=[sys.executable, "-c", "pass", "private_argument"])
        with patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2"), "PASS\nyes", "PASS\nyes")) as chat:
            session.turn("改")
            session.review(["openai:b", "openai:c"])
        self.assertNotIn("private_argument", chat.call_args.args[2])
        self.assertNotIn("private_argument", self.report.path.read_text())

    def test_custom_verification_guard(self):
        session = self.session(verify=[sys.executable, "-c", "open('a.py','w').write('external')"])
        with patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2"))), self.assertRaises(Halt):
            session.turn("改")
        self.assertIsNone(session.evidence[-1]["exit"])

    def test_switch_after_quota_failure_preserves_unsatisfied_request(self):
        session = self.session()
        with patch("relayproof.exchange.chat", side_effect=[Halt("quota"), *replies("收到")]) as chat:
            with self.assertRaises(Halt):
                session.turn("修复最后一个问题")
            self.assertEqual(session.retry_task, "修复最后一个问题")
            session.turn("继续", model="sta1n:new")
        self.assertIn("修复最后一个问题", chat.call_args.args[2])
        self.assertFalse(session.retry_task)

    def test_review_requires_evidence_and_different_models(self):
        session = self.session()
        with patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2"), "PASS", "REJECT\n需要测试")) as chat:
            session.turn("修改")
            with self.assertRaises(Halt):
                session.review(["openai:a", "openai:b"])
            with self.assertRaises(Halt):
                session.review(["openai:c", "openai:b"])
            self.assertEqual(chat.call_count, 3)
        self.assertEqual(self.report.status, "Stopped")

    def test_single_cli_question_in_empty_folder(self):
        self.path.unlink()
        with (
            patch.object(Path, "cwd", return_value=self.root),
            patch("relayproof.exchange.chat", side_effect=replies("answer")),
        ):
            self.assertEqual(main(["run", "问题", "--single", "--model", "openai:a"]), 0)
        self.assertFalse(list(self.root.iterdir()))

    def test_single_cli(self):
        with (
            patch.object(Path, "cwd", return_value=self.root),
            patch("relayproof.exchange.chat", side_effect=replies(edit("1", "2"))),
        ):
            self.assertEqual(
                main(["run", "修改", "--single", "--model", "openai:a", "--access", "full", "--read-kb", "2"]), 0
            )
        self.assertIn("2", self.path.read_text())


try:
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import (
        QApplication,
        QListWidget,
        QPlainTextEdit,
        QPushButton,
    )
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Qt not installed")
class DirectDesktop(LocalCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from relayproof.desktop_qt import Window

        super().setUp()
        with patch("relayproof.profile.store_key", return_value=""):
            self.window = Window()
        self.window.resize(1040, 680)
        self.window.show()
        self.addCleanup(self.window.deleteLater)
        self.entry = SessionEntry(30, "反重力", "修复测试", str(self.root), "", "antigravity", "main")
        jsonl(self.ag / "brain/main/.system_generated/logs/transcript.jsonl", {"type": "USER_INPUT", "content": "测试"})
        (self.root / "a.py").write_bytes(b"x = 1\n")
        QTest.qWait(40)

    def test_local_preview_requires_selection_then_one_click_import(self):
        from relayproof import ui_dialogs, ui_sessions

        window = self.window
        window.task.setPlainText("原任务")
        other = replace(self.entry, source="Codex", kind="codex", ref="other", title="第二个任务")

        def choose(dialog):
            dialog.show()
            picker = dialog.findChild(ui_sessions.SessionPicker)
            results = dialog.findChild(QListWidget)
            QTest.qWait(120)
            self.assertEqual(results.count(), 1)
            self.assertEqual(results.currentRow(), -1)
            read.assert_not_called()
            picker.buttons["codex"].click()
            self.assertEqual(results.count(), 1)
            self.assertIn("第二个任务", results.item(0).text())
            picker.buttons["antigravity"].click()
            results.setCurrentRow(0)
            QTest.qWait(180)
            self.assertIs(picker.pages.currentWidget(), picker.view)
            self.assertIn("测试", picker.editor.toPlainText())
            self.assertEqual(window.task.toPlainText(), "原任务")
            self.assertFalse(window.memory)
            picker.edit.click()
            editor = dialog.findChild(QPlainTextEdit)
            editor.selectAll()
            editor.insertPlainText("已编辑")
            picker.limit.setCurrentIndex(2)
            self.assertEqual(editor.toPlainText(), "已编辑")
            self.assertTrue(dialog.submit_btn.isEnabled())
            dialog.submit_btn.click()
            return dialog.result()

        with (
            patch.object(ui_dialogs, "session_index", return_value=[self.entry, other]),
            patch.object(ui_sessions, "load_conversation", wraps=ui_sessions.load_conversation) as read,
            patch.object(ui_dialogs.Sheet, "exec_", choose),
        ):
            ui_dialogs.tasks(window)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(window.memory, "已编辑")
        self.assertEqual(window.root, self.root)
        self.assertEqual(window.memory_state.text(), "已接力")
        self.assertIs(window.stack.currentWidget(), window.audit)
        self.assertEqual(window.audit.transcript.messages, [("用户", "测试")])
        self.assertEqual(window.audit.input.toPlainText(), "")
        self.assertTrue(window.audit.dock.isVisible())
        self.assertFalse(window.running)
        window.clear_context()
        self.assertFalse(window.memory)

    def test_directory_only_missing_log_and_project_name_fallback(self):
        from relayproof import ui_dialogs, ui_sessions

        missing = replace(self.entry, folder="", ref="missing")
        known = replace(self.entry, source="Codex", kind="codex", ref="other")
        self.window.memory = "之前的内容"
        self.window.task.setPlainText("旧标题")

        def choose(dialog):
            picker = dialog.findChild(ui_sessions.SessionPicker)
            picker.results.setCurrentRow(0)
            self.assertFalse(dialog.submit_btn.isEnabled())
            self.assertFalse(picker.directory.isEnabled())
            self.assertIn(self.root.name, picker.link.itemText(1))
            picker.link.setCurrentIndex(1)
            picker.directory.click()
            return dialog.result()

        with (
            patch.object(ui_dialogs, "session_index", return_value=[missing, known]),
            patch.object(ui_sessions, "load_conversation") as read,
            patch.object(ui_dialogs.Sheet, "exec_", choose),
        ):
            ui_dialogs.tasks(self.window)
        read.assert_not_called()
        self.assertEqual(self.window.root, self.root)
        self.assertFalse(self.window.task.toPlainText())
        self.assertFalse(self.window.memory)

    def test_preview_switch_filter_and_cancel(self):
        import time
        from relayproof import ui_dialogs, ui_sessions

        other = replace(self.entry, ref="other", title="第二条")
        self.window.task.setPlainText("未改动")

        def load(entry):
            if entry.ref == "main":
                time.sleep(0.2)
            return [("用户", entry.title)]

        def choose(dialog):
            picker = dialog.findChild(ui_sessions.SessionPicker)
            picker.results.setCurrentRow(0)
            QTest.qWait(105)
            picker.results.setCurrentRow(1)
            QTest.qWait(300)
            self.assertIn("第二条", picker.editor.toPlainText())
            self.assertNotIn("修复测试", picker.editor.toPlainText())
            picker.search.setText("没有结果")
            self.assertFalse(picker.editor.toPlainText())
            self.assertFalse(dialog.submit_btn.isEnabled())
            dialog.reject()
            return dialog.result()

        with (
            patch.object(ui_dialogs, "session_index", return_value=[self.entry, other]),
            patch.object(ui_dialogs, "with_log_status", side_effect=lambda entries: entries),
            patch.object(ui_sessions, "load_conversation", side_effect=load),
            patch.object(ui_dialogs.Sheet, "exec_", choose),
        ):
            ui_dialogs.tasks(self.window)
        self.assertEqual(self.window.task.toPlainText(), "未改动")
        self.assertFalse(self.window.memory)

    def test_sidebar_separate_source_shortcuts(self):
        from relayproof import ui_dialogs

        with patch.object(ui_dialogs, "tasks") as tasks:
            for name, kind in (("反重力任务", "antigravity"), ("Codex 任务", "codex")):
                next(b for b in self.window.findChildren(QPushButton) if b.text().strip() == name).click()
                tasks.assert_called_with(self.window, kind)

    def test_mode_and_model_persist_without_handoff(self):
        from relayproof.desktop_qt import Window

        w = self.window
        w.handoff, w.memory = self.entry, "仅限本次接力"
        w.set_single(True)

        def pick(owner, parent, models, slot, single):
            models[slot] = "sta1n:fixture"
            return single

        with patch("relayproof.desktop_qt.dialogs.model_picker", side_effect=pick):
            w.pick_direct()
        with patch("relayproof.profile.store_key", return_value=""):
            next_window = Window()
        self.addCleanup(next_window.deleteLater)
        self.assertTrue(next_window.single)
        self.assertEqual(next_window.direct_model, "sta1n:fixture")
        self.assertFalse(next_window.memory)

    def test_missing_project_can_be_attached_without_losing_handoff(self):
        window = self.window
        window.handoff, window.memory = self.entry, "原始上下文"
        with patch("relayproof.desktop_qt.QFileDialog.getExistingDirectory", return_value=str(self.root)):
            window.pick_root()
        self.assertEqual(window.memory, "原始上下文")
        window.select_root(None)
        self.assertFalse(window.memory)

    def test_multi_preflight_and_handoff(self):
        from relayproof.desktop_qt import PRESETS
        from relayproof.ui_run import start_run

        w = self.window
        w.set_models(PRESETS["仅 OpenAI"])
        w.rounds = 1
        w.select_root(self.root)
        w.task.setPlainText("改动")
        w.access = "auto"
        w.handoff, w.memory = self.entry, "已确认内容"
        w.update_controls()
        with patch("relayproof.ui_run.dialogs.confirm", return_value=False) as confirm:
            start_run(w)
            self.assertIn("来自反重力（5 字）", confirm.call_args.args[2])
            self.assertEqual(w.memory, "已确认内容")
        with (
            patch("relayproof.ui_run.dialogs.confirm", return_value=True),
            patch(
                "relayproof.exchange.chat", side_effect=replies("plan", "agree", edit("1", "2"), "PASS\nverified")
            ) as chat,
        ):
            start_run(w)
            for _ in range(200):
                QTest.qWait(15)
                if not w.running:
                    break
            self.assertEqual(w.status.text(), "复审通过")
            self.assertFalse(w.memory)
            self.assertTrue(all("已确认内容" in call.args[2] for call in chat.call_args_list))

    def test_live_clock_markdown_and_safe_context(self):
        from relayproof.ui_timeline import TaskTitle
        from PyQt5.QtWidgets import QLabel
        import time

        w = self.window
        audit = w.audit
        audit.begin("很长的标题" * 100, False, True, "已删改的内容", "Codex")
        step = dict(start=time.monotonic(), notes=[], returned=None, elapsed=0, tokens=None, parents=[])
        audit.render_step("Execute_1", "fixture", step, "", "", "")
        _, heading, answer = audit.parts["Execute_1"]
        initial = heading.text()
        QTest.qWait(460)
        self.assertNotEqual(initial, heading.text())
        self.assertTrue(audit.clock.isActive())
        self.assertTrue(any("已删改的内容" in v.text() for v in audit.findChildren(QLabel)))
        title = audit.findChild(TaskTitle)
        self.assertEqual(title.text().count("\n"), 1)
        self.assertTrue(title.text().endswith("…"))
        self.assertEqual(title.toolTip(), "很长的标题" * 100)
        audit.process("partial", ("Execute_1", "**正在输出**"))
        self.assertIn("正在接收回复", heading.text())
        self.assertEqual(answer.toPlainText().strip(), "正在输出")
        step["notes"] = ["**完成**\n\n1. 项目\n2. 检查\n\n- 说明\n\n" + chr(96) * 3 + "\nprint(1)\n" + chr(96) * 3]
        audit.render_step("Execute_1", "fixture", step, "", "", "")
        self.assertFalse(audit.clock.isActive())
        self.assertIn("<ol", answer.toHtml())
        self.assertIn("<ul", answer.toHtml())
        self.assertIn("Mono", answer.toHtml())
        self.assertFalse(answer.openLinks())
        self.assertIsNone(answer.loadResource(2, None))
        w.pulse.stop()

    def test_dock_switch_review_and_shortcut(self):
        from relayproof.desktop_qt import PRESETS

        w = self.window
        w.set_models(PRESETS["仅 OpenAI"])
        w.set_single(True)
        w.select_root(self.root)
        w.direct_model = "openai:first"
        w.access = "auto"
        w.task.setPlainText("完成修改")
        w.handoff, w.memory = self.entry, "已确认内容"
        w.update_controls()

        def wait():
            for _ in range(200):
                QTest.qWait(15)
                if not w.running:
                    return
            self.fail(w.footer.text())

        answers = replies("分析", edit("1", "2"), "PASS\n合格", "PASS\n同意")
        with (
            patch("relayproof.ui_run.dialogs.confirm", return_value=True) as confirm,
            patch("relayproof.exchange.chat", side_effect=answers) as chat,
        ):
            w.start_btn.click()
            wait()
            self.assertIn("来自反重力（5 字）", confirm.call_args.args[2])
            self.assertTrue(w.audit.dock.isVisible())
            self.assertFalse(w.audit.review.isVisible())
            self.assertIn("无改动", w.audit.proof.text())
            self.assertNotIn("Verify_1", w.audit.parts)
            self.assertIn("跳过", w.audit.steps[1].text())
            self.assertFalse(w.audit.clock.isActive())
            self.assertIn("接力前情", w.audit.read_btn.text())
            self.assertIn("已确认内容", chat.call_args.args[2])
            self.assertIn("a.py", w.audit.details.toPlainText())
            w.direct_model = "sta1n:second"
            w.update_controls()
            w.audit.input.setPlainText("接着改")
            QTest.keyClick(w.audit.input, Qt.Key_Return, Qt.ControlModifier)
            wait()
            self.assertIn("分析", chat.call_args.args[2])
            self.assertTrue(w.audit.review.isVisible())
            self.assertEqual((self.root / "a.py").read_text(), "x = 2\n")
            w.audit.review.click()
            wait()
            self.assertEqual(w.status.text(), "复审通过")
            self.assertEqual(chat.call_count, 4)
            self.assertNotIn("已确认内容", chat.call_args.args[2])
            self.assertEqual(len(w.audit.labels), 3)
            self.assertTrue(w.audit.chat_bar.isVisible())
            self.assertFalse(w.audit.progress_bar.isVisible())
            self.assertIn("同意", w.path.read_text())
            w.audit.chat_back.click()
            self.assertTrue(w.settings.isEnabled())
            self.assertIsNone(w.direct)

    def test_chat_visible_tail_is_independent_of_send_context_and_disk(self):
        from relayproof.ui_chat import Chat, open_chat
        from relayproof.sessions import saved_entries, load_conversation
        from relayproof.desktop_qt import Window
        w = self.window
        view = [(role, f"{role}仅供本机回看 {i}") for i in range(30) for role in ("用户", "助手")]
        chat = Chat(self.entry, None, view, "只发送这段已编辑内容")
        w.direct_model = "openai:first"
        with patch("relayproof.ui_run.dialogs.confirm", return_value=True), patch(
            "relayproof.exchange.chat", side_effect=replies("收到新问题", "第二次回复")
        ) as api:
            open_chat(w, chat)
            QTest.qWait(150)
            timeline = w.audit.transcript
            self.assertEqual(timeline.start, 36)
            bar = w.audit.scroll.verticalScrollBar()
            self.assertEqual(bar.value(), bar.maximum())
            self.assertGreater(bar.value(), 0)
            bar.setValue(0)
            timeline.more.click()
            QTest.qWait(100)
            self.assertEqual(timeline.start, 12)
            self.assertLess(bar.value(), bar.maximum())
            w.audit.latest.click()
            QTest.qWait(100)
            self.assertEqual(bar.value(), bar.maximum())
            w.audit.input.setPlainText("保留这个草稿")
            w.audit.chat_back.click()
            w.history_btn.click()
            self.assertEqual(w.audit.input.toPlainText(), "保留这个草稿")
            self.assertIs(w.chat, chat)
            self.assertFalse(saved_entries())
            api.assert_not_called()
            w.audit.save_local.click()
            for task in ("新问题", "第二个问题"):
                w.audit.input.setPlainText(task)
                w.audit.send.click()
                for _ in range(150):
                    QTest.qWait(15)
                    if not w.running:
                        break
                self.assertFalse(w.running)
                self.assertIn("只发送这段已编辑内容", api.call_args.args[2])
                self.assertNotIn("仅供本机回看", api.call_args.args[2])
            self.assertEqual(api.call_count, 2)
            self.assertIn("收到新问题", api.call_args.args[2])
            w.audit.chat_back.click()
            w.history_btn.click()
            self.assertEqual(w.audit.transcript.messages[-1], ("助手", "第二次回复"))
            self.assertIn("第二个问题", w.memory)
            self.assertNotIn("仅供本机回看", w.memory)
            self.assertEqual(w.audit.input.toPlainText(), "")
            saved = saved_entries()
            self.assertEqual(len(saved), 1)
            self.assertNotIn("仅供本机回看", Path(saved[0].ref).read_text())
            self.assertEqual(load_conversation(saved[0])[-4:], chat.turns)
            with patch("relayproof.profile.store_key", return_value=""):
                other = Window()
            self.addCleanup(other.deleteLater)
            other.show()
            other.history_btn.click()
            self.assertTrue(other.audit.input.isVisible())
            self.assertEqual(other.audit.transcript.messages[-4:], chat.turns)
            self.assertEqual(api.call_count, 2)

    def test_recent_switch_isolates_drafts_and_context(self):
        from relayproof.ui_chat import Chat, open_chat
        w = self.window
        a = Chat(self.entry, None, [("用户", "第一条")], "上下文甲")
        b = Chat(replace(self.entry, title="第二条"), None, [("用户", "第二条")], "上下文乙")
        open_chat(w, a)
        w.audit.input.setPlainText("草稿甲")
        open_chat(w, b)
        self.assertFalse(w.audit.input.toPlainText())
        w.audit.input.setPlainText("草稿乙")
        w.recent_buttons[1].click()
        self.assertEqual(w.audit.input.toPlainText(), "草稿甲")
        self.assertEqual(w.memory, "上下文甲")
        w.recent_buttons[1].click()
        self.assertEqual(w.audit.input.toPlainText(), "草稿乙")
        self.assertEqual(w.memory, "上下文乙")

    def test_short_bubble_stays_compact_and_long_content_wraps(self):
        from PyQt5.QtWidgets import QFrame
        from relayproof.ui_chat import Chat, open_chat
        from relayproof.ui_timeline import Answer
        w = self.window
        short = [("用户", "1"), ("助手", "第一行回复。\n\n第二行回复。")]
        open_chat(w, Chat(self.entry, None, short, "上一轮问答"))
        sizes = []
        for width, height in [(1040, 680), (1280, 820), (1660, 1050)]:
            w.resize(width, height)
            QTest.qWait(80)
            transcript = w.audit.transcript
            bubble = transcript.findChild(QFrame, "question")
            sizes.append(bubble.height())
            self.assertLessEqual(bubble.height(), bubble.findChild(Answer).height() + 24)
            self.assertLess(transcript.stack.itemAt(2).widget().y(), bubble.height() + 35)
        self.assertEqual(len(set(sizes)), 1)
        text = "测试很长的中文内容自动换行。" * 40
        open_chat(w, Chat(self.entry, None, [("用户", text)], "本机回看"))
        QTest.qWait(100)
        bubble = w.audit.transcript.findChild(QFrame, "question")
        body = bubble.findChild(Answer)
        self.assertGreater(bubble.height(), sizes[0] * 2)
        self.assertEqual(body.toPlainText(), text)
        self.assertEqual(body.verticalScrollBar().maximum(), 0)
