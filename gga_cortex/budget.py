"""Per-decision and per-game budgets, and the record each decision leaves.

The relay's deadline is config.decision_limit_s() -- GGA_DECISION_LIMIT_S if set, else the
competition's gateway_config.json. In the evaluation a decision that misses it ends the game
at its best score; under gga.runner a skip is played and the game runs on. Both are true at
once, so the abort point is set for the evaluation: the limit minus a reserve, leaving room
to serialize a fallback inside the deadline rather than after it.

Nothing raises out of step(). An exhausted budget becomes the harness's own fallback action,
carrying the reason in Action.meta -- the key scoring.caveats counts -- and a full record in
cycles.jsonl for review.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

from gga.protocol import fallback_action

from . import config

LABEL_CHARS, NOTE_CHARS = 40, 120


class BudgetExhausted(Exception):
    """Raised by a cycle that overruns. safe() turns it into a fallback Action."""


def abort_at_s(limit_s: float | None = None) -> float:
    """Where the decision gives up: the limit less a reserve of abort_reserve_fraction,
    floored at abort_reserve_min_s, never eating the whole limit."""
    limit = config.decision_limit_s() if limit_s is None else float(limit_s)
    reserve = max(config.cortex("abort_reserve_min_s"), limit * config.cortex("abort_reserve_fraction"))
    return limit - min(limit, reserve)


class DecisionBudget:
    def __init__(self, limit_s: float | None = None, cycles: int = 6, calls: int = 1,
                 target_s: float | None = None):
        limit = config.decision_limit_s() if limit_s is None else float(limit_s)
        target = config.cortex("reply_target_s") if target_s is None else float(target_s)
        self.limit_s = limit
        self.t0 = time.monotonic()
        self.abort_at = self.t0 + abort_at_s(limit)
        self.target = self.t0 + target
        self.cycles_left = cycles
        self.calls_left = calls

    def elapsed_s(self) -> float:
        return time.monotonic() - self.t0

    def remaining_s(self) -> float:
        return max(0.0, self.abort_at - time.monotonic())

    def over_target(self) -> bool:
        return time.monotonic() > self.target

    def check(self, stage: str) -> None:
        if self.remaining_s() <= 0:
            raise BudgetExhausted(f"{stage}: ceiling")

    def spend_cycle(self) -> None:
        self.cycles_left -= 1
        if self.cycles_left < 0:
            raise BudgetExhausted("cycles")

    def call_timeout_s(self, ceiling_s: float) -> float:
        """One model call: the caller's ceiling, capped by what is left."""
        if self.calls_left <= 0:
            raise BudgetExhausted("calls")
        self.calls_left -= 1
        left = self.remaining_s()
        if left <= 0:
            raise BudgetExhausted("wall")
        return min(left, ceiling_s)

    def pace(self) -> None:
        """Sleep out the target so a local run repeats. A slow decision sleeps none."""
        time.sleep(max(0.0, self.target - time.monotonic()))


class GameClock:
    """New-game and stall detection, and the episode clock. Every threshold is a parameter.

    obs.elapsed_s restarts near 0 per game -- one Agent serves the whole run -- and is the
    only boundary signal there is. A drop over new_game_drop_s is a new game. obs.frame not
    advancing for stall_run decisions is a stall. obs.info["remaining_s"] is the episode clock.
    """

    def __init__(self, stall_run: int | None = None, new_game_drop_s: float | None = None):
        self.stall_run = int(config.cortex("stall_run")) if stall_run is None else int(stall_run)
        self.new_game_drop_s = (config.cortex("new_game_drop_s")
                                if new_game_drop_s is None else float(new_game_drop_s))
        self.game_index = -1
        self.decisions = 0
        self.remaining_s: float | None = None
        self._last_elapsed: float | None = None
        self._last_frame: int | None = None
        self._still = 0

    def observe(self, obs) -> bool:
        elapsed = float(getattr(obs, "elapsed_s", 0.0) or 0.0)
        frame = getattr(obs, "frame", None)
        new_game = (self._last_elapsed is None
                    or elapsed < self._last_elapsed - self.new_game_drop_s)
        if new_game:
            self.game_index += 1
            self.decisions = 0
            self._still = 0
            self._last_frame = None
        else:
            self.decisions += 1
            self._still = self._still + 1 if frame is not None and frame == self._last_frame else 0
        left = (getattr(obs, "info", None) or {}).get("remaining_s")
        self.remaining_s = float(left) if isinstance(left, (int, float)) else None
        self._last_elapsed = elapsed
        if frame is not None:
            self._last_frame = frame
        return new_game

    @property
    def stalled(self) -> bool:
        return self._still >= self.stall_run

    @property
    def elapsed_s(self) -> float:
        return self._last_elapsed or 0.0


@dataclass
class DecisionReport:
    """One decision's record: compact for Action.meta, full for cycles.jsonl.

    `fallback` is the meta key scoring.caveats reads, so it must be set whenever the
    decision was not the agent's own choice.
    """

    game_index: int = 0
    decision: int = 0
    frame: int | None = None
    cycles: int = 0
    candidates: int = 0
    label: str = ""
    entropy: float | None = None
    margin: float | None = None
    hypothesis: str = ""
    fallback: str | None = None
    notes: str = ""

    def meta(self, budget: DecisionBudget, clock: GameClock) -> dict:
        m: dict = {"g": self.game_index, "d": self.decision,
                   "ms": int(budget.elapsed_s() * 1000), "cyc": self.cycles}
        if clock.remaining_s is not None:
            m["left"] = round(clock.remaining_s, 1)
        if clock.stalled:
            m["stall"] = True
        if budget.over_target():
            m["over"] = True
        if self.candidates:
            m["c"] = self.candidates
        if self.label:
            m["a"] = self.label[:LABEL_CHARS]
        if self.margin is not None:
            m["m"] = round(self.margin, 3)
        if self.hypothesis:
            m["h"] = self.hypothesis[:LABEL_CHARS]
        if self.fallback:
            m["fallback"] = self.fallback[:LABEL_CHARS]
        if self.notes:
            m["n"] = self.notes[:NOTE_CHARS]
        return m

    def record(self, budget: DecisionBudget, clock: GameClock) -> dict:
        return {"g": self.game_index, "d": self.decision, "t": round(clock.elapsed_s, 2),
                "frame": self.frame, "left": clock.remaining_s, "stalled": clock.stalled,
                "ms": round(budget.elapsed_s() * 1000), "over": budget.over_target(),
                "cycles": self.cycles, "candidates": self.candidates,
                "label": self.label, "entropy": self.entropy, "margin": self.margin,
                "hypothesis": self.hypothesis, "fallback": self.fallback, "notes": self.notes}


def _default_log() -> str:
    base = "/kaggle/working" if os.path.isdir("/kaggle/working") else "."
    return os.path.join(base, "gga_cortex_cycles.jsonl")


class CycleLog:
    """Append-only JSONL of every decision's full record. Logging never costs a turn."""

    def __init__(self, path: str | None = None):
        self.path = path or os.getenv("GGA_CORTEX_LOG") or _default_log()
        self._fh = None

    def write(self, record: dict) -> None:
        try:
            if self._fh is None:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                self._fh = open(self.path, "a", buffering=1)
            self._fh.write(json.dumps(record, default=str) + "\n")
        except Exception:
            pass

    def close(self) -> None:
        try:
            if self._fh is not None:
                self._fh.close()
        except Exception:
            pass


def fallback(report: DecisionReport | None = None, reason: str = "budget"):
    """The harness's own no-op: skip. It leaves held state alone, so a failure cannot wedge a key."""
    if report is not None:
        report.fallback = report.fallback or reason
    return fallback_action({"fallback": reason[:LABEL_CHARS]})


def safe(fn, report: DecisionReport, *args, **kwargs):
    """Run a faculty; an exhausted budget becomes a fallback Action instead of a lost turn."""
    try:
        return fn(*args, **kwargs)
    except BudgetExhausted as exc:
        return fallback(report, str(exc))


def emit(report: DecisionReport, budget: DecisionBudget, clock: GameClock,
         log: CycleLog, action):
    """Merge the meta onto the action and write the full record. Called once, at the end."""
    action.meta = {**getattr(action, "meta", {}), **report.meta(budget, clock)}
    log.write(report.record(budget, clock))
    return action
