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
    skipped: int = 0
    extra_calls: int = 0

    extra: int = 0
    extra_limit: int = 0

    def allow_reads(self, count):
        if type(count) is not int or not 0 <= count <= 5:
            raise Halt("补读次数应为 0 至 5。")
        if sum(self.rates.values()) + count * max(self.rates.values()) > self.cap:
            raise Halt("含补读的预计费用超出预算，请减少补读次数或调整上限。")
        self.extra_limit = count

    def reserve_read(self, slot):
        if (self.extra >= self.extra_limit or not self.calls or
                tuple(self.rates)[self.calls + self.skipped - 1] != slot):
            raise Halt("已到补读调用上限。")
        if self.limit and self.tokens >= self.limit:
            raise Halt("Reported token limit reached. No further calls.")
        self.spent += self.rates[slot]
        self.extra += 1

    @classmethod
    def create(cls, cap, rates, limit=0, slots=None):
        slots = tuple(PROMPTS if slots is None else slots)
        if not slots or len(set(slots)) != len(slots) or len(rates) != len(slots) or not isinstance(limit, int) or limit < 0:
            raise Halt("Provide one estimate per call and a non-negative token limit.")
        plan = cls(amount(cap), dict(zip(slots, map(amount, rates))), limit)
        if sum(plan.rates.values()) > plan.cap:
            raise Halt("Total estimated cost exceeds the run budget. No requests sent.")
        return plan

    def skip_planning(self, slot):
        index = self.calls + self.skipped
        if not slot.startswith("Plan_") or index >= len(self.rates) or tuple(self.rates)[index] != slot:
            raise Halt("Invalid planning skip.")
        self.skipped += 1

    def reserve(self, role):
        index = self.calls + self.skipped
        if index >= len(self.rates) or role != tuple(self.rates)[index]:
            raise Halt("Duplicate or out-of-order request blocked.")
        if self.spent + self.rates[role] > self.cap:
            raise Halt("Cost limit reached.")
        if self.limit and self.tokens >= self.limit:
            raise Halt("Reported token limit reached. No further calls.")
        self.calls += 1
        self.spent += self.rates[role]

    def reserve_context(self, slot):
        """Charge an extra context round before sending its request."""
        if self.spent + self.rates[slot] > self.cap:
            raise Halt("追加读取会超过本次费用上限")
        if self.limit and self.tokens >= self.limit:
            raise Halt("已达到 Token 上限")
        self.spent += self.rates[slot]
        self.extra_calls += 1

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
        return (f"{self.spent:f} / {self.cap:f}  ·  "
                f"{self.calls+self.extra+self.extra_calls}/{len(self.rates)+self.extra_limit+self.extra_calls}")
