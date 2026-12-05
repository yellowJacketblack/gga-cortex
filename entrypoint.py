from __future__ import annotations

import os
import time

import polars as pl

from kaggle_evaluation.core.templates import InferenceServer

from .agent import Agent
from .config import CONFIG, RunId
from .play import GameRow, play
from .budget import PlayBudget

# Headroom under timeout_seconds: the gateway's deadline is the backstop, never the target.
PLAY_MARGIN_S = float(os.getenv("GGA_PLAY_MARGIN_S", "90"))


class AgentServer(InferenceServer):
    def __init__(self, config=CONFIG):
        super().__init__(self.predict)
        self.config = config
        self.run_id = RunId.new()
        self.agent = Agent(self.run_id, config)   # one instance, every game in turn

    def predict(self, df: pl.DataFrame) -> float:
        row = GameRow.from_row(df.row(0, named=True))
        deadline_s = self.config.gateway.timeout_seconds - PLAY_MARGIN_S
        self.agent.begin_game(row)
        try:
            return play(row, self.agent, self.kaggle_tools, PlayBudget(deadline_s), self.config.video_dir)
        finally:
            self.agent.end_game(row)   # debrief, then teardown; must complete before the next row


if __name__ == "__main__":
    AgentServer().run()
