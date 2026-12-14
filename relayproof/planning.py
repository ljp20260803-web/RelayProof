"""Bounded, simultaneous-view planning rounds for the desktop exchange."""
from .report import stage, role_name
from .workflow import Halt

MODES = ("节省 · 1 轮", "标准 · 2 轮", "深度 · 3 轮", "自定义")


def round_count(mode, custom):
    if mode in MODES[:3]:
        return MODES.index(mode) + 1
    if mode == MODES[3] and 0 < len(custom) <= 2 and custom.isdecimal() and int(custom):
        return int(custom)
    raise Halt("自定义规划轮数请输入 1 至 99 的整数")


def excerpts(replies):
    """Keep all participants visible without replaying earlier rounds."""
    if not replies:
        return {}
    width = 1200 // len(replies)
    if width < 1:
        raise Halt("规划人数超出交接长度，请减少规划模型")
    left = (width - 1) // 2
    return {k: v if len(v) <= width else v[:left] + "…" + v[len(v) - (width - left - 1):]
            for k, v in replies.items()}


class Planning:
    def __init__(self, models, rounds):
        if type(rounds) is not int or not 1 <= rounds <= 99:
            raise Halt("规划轮数必须在 1 至 99 之间")
        self.rounds = rounds
        self.members = [k for k in models if stage(k) == "Plan"]
        if not self.members or len({models[k] for k in self.members}) != len(self.members):
            raise Halt("请选择不同的规划模型")
        self.keys = {}
        self.origins = {}
        for r in range(1, rounds + 1):
            for k in self.members:
                slot = k if r == 1 else f"{k}_R{r}"
                self.keys[slot] = r
                self.origins[slot] = k
        self.origins.update((k, k) for k in models if stage(k) != "Plan")
        self.models = {k: models[origin] for k, origin in self.origins.items()}
        self.previous = {}
        self.visible = {}
        self.current = {}
        self.votes = []
        self.skipped = set()
        self.outcome = ""
        self.winner = None

    def context(self, slot):
        r = self.keys[slot]
        # In economy mode only, peers contribute in sequence during the same round.
        shared = excerpts(self.current) if self.rounds == 1 else self.visible.copy()
        return dict(handoffs=shared, planning_round=r, round_limit=self.rounds,
                    planner_count=len(self.members), current_slot=slot)

    def record(self, slot, answer):
        """Only a complete, unabridged proposal can win a unanimous vote."""
        r = self.keys[slot]
        head, _, body = answer.partition("\n")
        candidate = head.removeprefix("AGREE ").strip()
        valid = (r > 1 and head == "AGREE " + candidate and body.strip()
                 and candidate in self.visible and self.visible[candidate] == self.previous[candidate]
                 and not any(line.strip().startswith(("AGREE ", "REVISE", "BLOCKED"))
                             for line in body.splitlines())
                 and not self.previous[candidate].startswith(("AGREE ", "REVISE", "BLOCKED")))
        self.votes.append(candidate if valid else None)
        if valid:
            self.current[slot] = self.previous[candidate]
        elif head == "REVISE" and body.strip():
            self.current[slot] = body.strip()
        else:
            self.current[slot] = answer
        if len(self.current) != len(self.members):
            return
        if len(self.members) > 1 and valid and all(v == candidate for v in self.votes):
            self.winner = candidate
            self.skipped = {k for k, n in self.keys.items() if n > r}
            self.previous = {candidate: self.previous[candidate]}
            self.outcome = (f"第 {r} 轮全员同意「{role_name(candidate)}」"
                            f" · 跳过 {len(self.skipped)} 次规划调用")
        else:
            self.previous = self.current
            if r == self.rounds:
                if self.rounds == 1:
                    self.outcome = "节省模式 · 已完成一轮顺序规划"
                elif len(self.members) == 1:
                    self.outcome = f"已完成 {r} 轮单模型规划与自查"
                else:
                    self.outcome = f"已达 {r} 轮上限，未确认全员一致 · 交由方案复核处理分歧"
        self.visible = excerpts(self.previous)
        self.votes = []
        self.current = {}


def instructions(packet):
    r, limit = packet["planning_round"], packet["round_limit"]
    if limit == 1:
        return ("Propose a minimal plan with acceptance criteria. Consider earlier plans if present. "
                "Identify an agreement or correction. Read only.")
    if r == 1:
        return ("Independently propose a concrete plan, risks and acceptance criteria. "
                "No other first-round answers are provided. Do not implement or claim tests. Read only.")
    if packet["planner_count"] == 1:
        return ("Critically recheck your preceding proposal. Give a self-contained revised plan, "
                "risks and observable acceptance criteria. Read only.")
    return ("Compare the proposals in handoffs from the preceding round, and address disagreements. "
            "Read only. If you accept one complete proposal without changes, first line exactly "
            "AGREE <slot> using its literal key, then justify the choice on the next line. "
            "Do not vote for excerpts marked with an ellipsis. If you have any changes or reservations, "
            "first line exactly REVISE, then give a self-contained replacement plan including the "
            "specific correction and acceptance criteria. Preserve these English protocol words. "
            + ("Seek a final common plan. Identify any remaining risks." if r == limit else
               "Challenge assumptions and propose a better solution where needed."))
