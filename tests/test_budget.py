import json
import time

import pytest

from gga_cortex.budget import (BudgetExhausted, CycleLog, DecisionBudget, DecisionReport,
                               GameClock, abort_at_s, emit, fallback, safe)


class Obs:
    def __init__(self, elapsed=0.0, frame=None, remaining=None):
        self.elapsed_s, self.frame = elapsed, frame
        self.info = {} if remaining is None else {"remaining_s": remaining}


def test_abort_point_is_below_the_limit_and_never_negative():
    assert 80 <= abort_at_s(90) < 90
    assert 0 < abort_at_s(5) < 5          # the reserve is clamped to the limit
    assert abort_at_s(600) == 540         # 10% of a long limit


def test_abort_point_follows_the_limit_not_a_literal():
    assert abort_at_s(30) == 27


def test_check_raises_at_the_ceiling():
    b = DecisionBudget(limit_s=90)
    b.abort_at = time.monotonic() + 0.01
    time.sleep(0.02)
    with pytest.raises(BudgetExhausted):
        b.check("x")


def test_call_timeout_is_capped_by_what_remains():
    b = DecisionBudget(limit_s=90)
    b.abort_at = time.monotonic() + 0.5
    assert b.call_timeout_s(10.0) <= b.remaining_s() + 0.01
    with pytest.raises(BudgetExhausted):
        b.call_timeout_s(10.0)


def test_clock_new_game_on_regression_not_on_slow_tick():
    c = GameClock(stall_run=3, new_game_drop_s=1.0)
    assert c.observe(Obs(elapsed=0.0, frame=4))
    assert not c.observe(Obs(elapsed=0.9, frame=8))
    assert c.observe(Obs(elapsed=0.2, frame=12))
    assert c.game_index == 1 and c.decisions == 0


def test_clock_stalls_after_the_configured_run():
    c = GameClock(stall_run=2, new_game_drop_s=1.0)
    c.observe(Obs(elapsed=0.0, frame=4))
    c.observe(Obs(elapsed=0.2, frame=4))
    assert not c.stalled
    c.observe(Obs(elapsed=0.4, frame=4))
    assert c.stalled


def test_meta_is_json_safe_and_truncated():
    b, c = DecisionBudget(limit_s=90), GameClock(stall_run=3)
    c.observe(Obs(elapsed=1.0, frame=8, remaining=599.0))
    m = DecisionReport(label="x" * 200, notes="y" * 500, margin=0.02).meta(b, c)
    json.dumps(m)
    assert len(m["a"]) == 40 and len(m["n"]) == 120 and m["left"] == 599.0


def test_safe_returns_skip_with_the_reason():
    report = DecisionReport()
    action = safe(lambda: (_ for _ in ()).throw(BudgetExhausted("wall")), report)
    assert action.tool == "skip" and action.meta["fallback"] == "wall"


def test_fallback_reason_is_capped():
    assert len(fallback(None, "z" * 100).meta["fallback"]) == 40


def test_emit_writes_one_line_and_merges_meta(tmp_path):
    log = CycleLog(str(tmp_path / "cycles.jsonl"))
    b, c = DecisionBudget(limit_s=90), GameClock(stall_run=3)
    report = DecisionReport(label="hold ArrowRight")
    c.observe(Obs(elapsed=2.0, frame=8))
    action = emit(report, b, c, log, fallback(None, "seed"))
    log.close()
    lines = (tmp_path / "cycles.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["label"] == "hold ArrowRight"
    assert action.meta["fallback"] == "seed"


def test_cycle_log_never_raises_on_a_bad_path():
    CycleLog("/proc/nope/cycles.jsonl").write({"a": 1})
