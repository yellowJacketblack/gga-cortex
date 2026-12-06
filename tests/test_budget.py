import json
import time

import pytest

from gga_cortex.budget import (ABORT_AT_S, BudgetExhausted, CycleLog, DecisionBudget,
                               DecisionReport, GameClock, emit, fallback, safe)


class Obs:
    def __init__(self, elapsed=0.0, frame=None, remaining=None):
        self.elapsed_s, self.frame = elapsed, frame
        self.info = {} if remaining is None else {"remaining_s": remaining}


def test_abort_point_leaves_room_under_the_deadline():
    assert 80 <= ABORT_AT_S < 90


def test_check_raises_at_the_ceiling():
    b = DecisionBudget(abort_at_s=0.01)
    time.sleep(0.02)
    with pytest.raises(BudgetExhausted):
        b.check("x")


def test_call_timeout_is_capped_by_what_remains():
    b = DecisionBudget(abort_at_s=0.5)
    assert b.call_timeout_s(10.0) <= b.remaining_s() + 0.01
    with pytest.raises(BudgetExhausted):
        b.call_timeout_s(10.0)


def test_clock_new_game_on_regression_not_on_slow_tick():
    c = GameClock()
    assert c.observe(Obs(elapsed=0.0, frame=4))
    assert not c.observe(Obs(elapsed=0.9, frame=8))
    assert c.observe(Obs(elapsed=0.2, frame=12))
    assert c.game_index == 1 and c.decisions == 0


def test_clock_stalls_on_still_frames():
    c = GameClock()
    c.observe(Obs(elapsed=0.0, frame=4))
    for _ in range(3):
        c.observe(Obs(elapsed=0.2, frame=4))
    assert c.stalled


def test_meta_is_json_safe_and_truncated():
    b, c = DecisionBudget(), GameClock()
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
    b, c, report = DecisionBudget(), GameClock(), DecisionReport(label="hold ArrowRight")
    c.observe(Obs(elapsed=2.0, frame=8))
    action = emit(report, b, c, log, fallback(None, "seed"))
    log.close()
    lines = (tmp_path / "cycles.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["label"] == "hold ArrowRight"
    assert action.meta["fallback"] == "seed"


def test_cycle_log_never_raises_on_a_bad_path():
    CycleLog("/proc/nope/cycles.jsonl").write({"a": 1})
