"""Local per-run limits. No billing service or model-price assumptions."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .workflow import Halt, PROMPTS


def amount(value):
    try:
        number = Decimal(str(value))
        if (not number.is_finite() or number < 0 or number > 10**9
                or number.as_tuple().exponent < -8):
            raise ValueError
        return number
    except (ValueError, InvalidOperation):
        raise Halt("Enter a non-negative amount with up to 8 decimal places.") from None


@dataclass
class Budget:
    cap: Decimal
    rates: dict
    limit: int = 0
    spent: Decimal = Decimal(0)
    tokens: int = 0
    calls: int = 0

    @classmethod
    def create(cls, cap, rates, limit=0):
        if len(rates) != 4 or not isinstance(limit, int) or limit < 0:
            raise Halt("Provide four role estimates and a non-negative token limit.")
        plan = cls(amount(cap), dict(zip(PROMPTS, map(amount, rates))), limit)
        if sum(plan.rates.values()) > plan.cap:
            raise Halt("Total estimated cost exceeds the run budget. No requests sent.")
        return plan

    def reserve(self, role):
        if self.calls >= 4 or role != tuple(PROMPTS)[self.calls]:
            raise Halt("Duplicate or out-of-order request blocked.")
        if self.spent + self.rates[role] > self.cap:
            raise Halt("Cost limit reached.")
        if self.limit and self.tokens >= self.limit:
            raise Halt("Reported token limit reached. No further calls.")
        self.calls += 1
        self.spent += self.rates[role]

    def record(self, usage):
        if not isinstance(usage, dict):
            usage = {}
        pair = (usage.get("input_tokens", usage.get("prompt_tokens")),
                usage.get("output_tokens", usage.get("completion_tokens")))
        if not all(type(n) is int and n >= 0 for n in pair) or pair[1] == 0:
            if self.limit:
                raise Halt("No reliable usage reported. Token guard stopped the run.")
            return
        self.tokens += sum(pair)
        if self.limit and self.tokens > self.limit:
            raise Halt("Reported tokens exceeded the limit. No further calls.")

    def label(self):
        return f"{self.spent:f} / {self.cap:f}  ·  {self.calls}/4"
