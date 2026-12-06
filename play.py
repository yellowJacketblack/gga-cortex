"""Play one game end to end over the harness HTTP boundary and return its score.

One call per predict row. The gateway process owns the browser; this module owns the
process. GGA_RUNNER_FD is a pipe whose write end only this process holds, so the gateway
tears itself down if the agent dies mid-episode.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from gga_cortex.budget import PlayBudget, TurnBudget, BudgetExhausted

STARTUP_TIMEOUT_S = 90
POLL_INTERVAL_S = 0.05


@dataclass(frozen=True)
class GameRow:
    id: str
    game_id: str
    title: str
    genre: str

    @classmethod
    def from_row(cls, row: dict) -> "GameRow":
        return cls(str(row["id"]), str(row["game_id"]), str(row.get("title", "")), str(row.get("genre", "")))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str, timeout: float):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def _post(url: str, body: dict, timeout: float):
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class GameProcess:
    def __init__(self, row: GameRow, video_dir: str, minutes: float | None = None):
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self._read_fd, self._keep_fd = os.pipe()
        cmd = ["xvfb-run", "-a", "python", "-m", "gga.gateway",
               "--game", row.game_id, "--port", str(self.port), "--video-dir", video_dir]
        if minutes is not None:
            cmd += ["--minutes", str(minutes)]
        env = {**os.environ, "GGA_RUNNER_FD": str(self._read_fd)}
        self.proc = subprocess.Popen(cmd, env=env, pass_fds=(self._read_fd,),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(self._read_fd)

    def wait_ready(self, timeout_s: float = STARTUP_TIMEOUT_S) -> None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"gateway exited with {self.proc.returncode} before ready")
            try:
                if _get(f"{self.base}/health", 2)["ok"]:
                    return
            except (urllib.error.URLError, OSError, json.JSONDecodeError):
                time.sleep(0.2)
        raise TimeoutError("gateway never became ready")

    def close(self) -> None:
        try:
            _post(f"{self.base}/stop", {}, 30)
        except Exception:
            pass
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        os.close(self._keep_fd)


def play(row: GameRow, agent, tools, play_budget: PlayBudget, video_dir: str) -> float:
    """Drive one episode. Always returns a float; a crash scores the floor, not an exception."""
    game = GameProcess(row, video_dir)
    score = 0.0
    try:
        game.wait_ready()
        while True:
            if play_budget.remaining_s() <= 1.0:
                break
            try:
                obs = _get(f"{game.base}/observation", play_budget.remaining_s())
            except urllib.error.HTTPError as e:
                if e.code == 410:
                    break
                raise
            turn = TurnBudget(play_budget, agent.config.budgets.turn)
            action = agent.step(obs, tools, turn)
            status, result = _post(f"{game.base}/action",
                                   {"tool": action.tool, "params": action.params},
                                   play_budget.remaining_s())
            agent.observe_result(status, result)
            if _get(f"{game.base}/health", 5)["terminal"]:
                break
        health = _get(f"{game.base}/health", 10)
        score = float(health.get("score") or 0.0)
    except (BudgetExhausted, TimeoutError, RuntimeError, OSError, urllib.error.URLError):
        agent.report.episode_failure(row.id, play_budget.as_record())
    finally:
        game.close()
    return score
