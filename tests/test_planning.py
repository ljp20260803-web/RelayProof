"""Round boundaries, spending and consensus without real provider calls."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from relayproof.budget import Budget
from relayproof.exchange import Exchange
from relayproof.planning import MODES, Planning, excerpts, round_count
from relayproof.report import Report
from relayproof.workflow import Halt, run

TEAM = dict(Plan="openai:a", Plan_2="sta1n:b", Refine="aliyun:c",
            Execute="openai:d", Review="openai:e")
VOTE = "AGREE Plan_2\nBest coverage."


class RoundTests(unittest.TestCase):
    def exercise(self, rounds, replies, team=TEAM, token_limit=0):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = root = base / "project"
        root.mkdir()
        (root / "test.json").write_text('{"x":0}', encoding="utf8")
        self.plan = plan = Planning(team, rounds)
        rates = [2 if name == "Plan_2" else 1 for name in plan.origins.values()]
        self.budget = budget = Budget.create(sum(rates), rates, token_limit, plan.models)
        self.sent = []

        def respond(provider, model, prompt):
            self.sent.append(json.loads(prompt.splitlines()[-1]))
            answer = replies[len(self.sent)-1]
            return answer, model, {"input_tokens": 7, "output_tokens": 3}

        replies = replies + ["final plan", '{"file":"test.json","old":"0","new":"1"}', "PASS\nchecked"]
        with patch("relayproof.exchange.chat", side_effect=respond), contextlib.redirect_stdout(io.StringIO()):
            self.report = report = Report(base / "run.html", "change x", zh=True)
            ask = Exchange(["test.json"], report, budget, folder=True, compact=True, planning=plan)
            result = run(root, report.task, plan.models,
                         lambda: int(json.loads((root / "test.json").read_text())["x"] != 1),
                         report, ask, selected=ask.names)
        return result

    def test_modes_custom_and_cap(self):
        self.assertEqual([round_count(m, "7") for m in MODES], [1, 2, 3, 7])
        for invalid in ["", "-2", "0", "100", "1.5"]:
            with self.assertRaises(Halt):
                round_count(MODES[3], invalid)
        planned = Planning(dict(TEAM, Plan_3="sta1n:f"), 2)
        self.assertEqual(len(planned.keys), 6)
        self.assertEqual(len(planned.models), 9)
        with self.assertRaises(Halt):
            Budget.create(8, [1]*9, slots=planned.models)

    def test_one_sequential_round(self):
        self.assertEqual(self.exercise(1, ["first", "second"]), 0)
        self.assertEqual(self.sent[1]["handoffs"], {"Plan": "first"})
        self.assertEqual(self.budget.calls, 5)

    def test_standard_isolation_and_consensus(self):
        self.assertEqual(self.exercise(2, ["A", "B", VOTE, VOTE]), 0)
        self.assertEqual(self.sent[0]["handoffs"], {})
        self.assertEqual(self.sent[1]["handoffs"], {})
        for packet in self.sent[2:4]:
            self.assertEqual(packet["handoffs"], {"Plan": "A", "Plan_2": "B"})
        self.assertEqual(self.plan.winner, "Plan_2")
        self.assertEqual(self.sent[4]["handoffs"], {"Plan_2": "B"})
        self.assertEqual(self.sent[-1]["handoffs"], {})

    def test_early_exit_skips_cost_and_continues(self):
        self.assertEqual(self.exercise(5, ["A", "B", VOTE, VOTE]), 0)
        self.assertEqual(self.budget.calls, 7)
        self.assertEqual(self.budget.skipped, 6)
        self.assertEqual(self.budget.spent, 9)
        self.assertIn("Verify", self.report.steps)
        self.assertIn("跳过 6 次规划调用", self.report.path.read_text("utf8"))
        self.assertEqual(self.budget.tokens, 70)
        self.assertNotIn("Plan_R3", self.report.steps)

    def test_disagreement_preserves_revised_drafts(self):
        answers = ["A", "B", VOTE, "REVISE\nC", "REVISE\nD", "REVISE\nE"]
        self.assertEqual(self.exercise(3, answers), 0)
        self.assertEqual(self.sent[4]["handoffs"], {"Plan_R2": "B", "Plan_2_R2": "C"})
        self.assertEqual(self.sent[6]["handoffs"], {"Plan_R3": "D", "Plan_2_R3": "E"})
        self.assertIsNone(self.plan.winner)
        self.assertIn("未确认全员一致", self.plan.outcome)

    def test_never_infer_consensus(self):
        for reply in ["agree", "AGREE Plan_2", "AGREE Unknown\nok", "AGREE Plan\nok",
                      "AGREE Plan_2\nREVISE\nnew"]:
            with self.subTest(reply=reply):
                plan = Planning(TEAM, 3)
                for key, answer in zip(plan.keys, ["A", "B", VOTE, reply]):
                    plan.record(key, answer)
                self.assertFalse(plan.skipped)
                self.assertIsNone(plan.winner)

    def test_limited_context_and_no_vote_for_truncated_text(self):
        for n in range(1, 20):
            trimmed = excerpts({i: "a"*5000 for i in range(n)})
            self.assertLessEqual(sum(map(len, trimmed.values())), 1200)
        plan = Planning(TEAM, 3)
        for key, answer in zip(plan.keys, ["A", "b"*9999, VOTE, VOTE]):
            plan.record(key, answer)
        self.assertFalse(plan.skipped)

    def test_single_planner_and_token_stop(self):
        solo = {k: v for k, v in TEAM.items() if k != "Plan_2"}
        self.assertEqual(self.exercise(3, ["A", "B", "C"], solo), 0)
        self.assertIn("自查", self.plan.outcome)
        self.assertIsNone(self.plan.winner)
        self.assertEqual(self.exercise(2, ["A", "B"], token_limit=20), 1)
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn("Execute", self.report.steps)
