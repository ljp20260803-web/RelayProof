import contextlib
import io
import sys
import unittest
from decimal import Decimal
from unittest.mock import patch

from relayproof.budget import Budget, amount
from relayproof.cli import main
from relayproof.workflow import Halt


class LimitTests(unittest.TestCase):
    def test_exact_decimal(self):
        plan = Budget.create("0.53", ["0.38", "0.15", "0", "0"])
        for role in ("Plan", "Refine", "Execute", "Review"):
            plan.reserve(role)
        self.assertEqual(plan.spent, Decimal("0.53"))
        self.assertIn("4/4", plan.label())
        with self.assertRaises(Halt):
            plan.reserve("Review")

    def test_missing_or_invalid_price(self):
        for value in ("", "NaN", "-1", "Infinity", "0.000000001"):
            with self.subTest(value=value), self.assertRaises(Halt):
                amount(value)

    def test_refuse_duplicate_call(self):
        plan = Budget.create("1", [0, 0, 0, 0])
        plan.reserve("Plan")
        with self.assertRaises(Halt):
            plan.reserve("Plan")
        self.assertEqual(plan.calls, 1)

    def test_estimate_refused_before_requests(self):
        with patch("relayproof.cli.run") as call, contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            main(["run", "task", "--model", "example", "--file", "a.py", "--apply",
                  "--budget", "0.52", "--rates", "0.38", "0.15", "0", "0", "--verify", "echo"])
        call.assert_not_called()

    def test_limit_at_boundary(self):
        plan = Budget.create("0", [0]*4, 10)
        plan.reserve("Plan")
        plan.record({"input_tokens": 8, "output_tokens": 2})
        with self.assertRaises(Halt):
            plan.reserve("Refine")

    def test_reported_overrun(self):
        plan = Budget.create("0", [0]*4, 10)
        with self.assertRaises(Halt):
            plan.record({"prompt_tokens": 9, "completion_tokens": 2})
        self.assertEqual(plan.tokens, 11)

    def test_missing_or_suspect_usage(self):
        for usage in (None, {}, {"prompt_tokens": 7, "completion_tokens": 0},
                      {"input_tokens": -2, "output_tokens": 2}):
            with self.subTest(usage=usage), self.assertRaises(Halt):
                Budget.create("0", [0]*4, 20).record(usage)

    def test_budget_requires_selected_files(self):
        with patch("relayproof.cli.run") as call, contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            main(["run", "task", "--model", "example", "--apply", "--token-limit",
                  "123", "--verify", sys.executable, "-V"])
        call.assert_not_called()
