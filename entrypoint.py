"""Local stand-in for the competition's inference server.

Speaks the endpoint the deployed kaggle_evaluation/gga/gga_inference_server.py speaks, so a local
run exercises the path the harness uses: predict takes {"observation": ..., "tools": [...]} or
{"ping": True} and returns {"tool": ..., "params": ..., "meta": ...}. The gateway owns the browser,
the clock and the recording; this file only reconstructs, calls step, and validates the reply.

Off a rerun, InferenceServer.run_local_gateway starts GGAGateway in process, which is why a local
run needs Chromium and a display. On a rerun the host starts gga_inference_server.py instead.
"""
from __future__ import annotations

import dataclasses
import json
import traceback
from typing import Any

from kaggle_evaluation.core.templates import InferenceServer

from gga.protocol import Observation, ToolSpec

from .agent import Agent
from .config import CONFIG, RunId

_FRAME_FIELDS = ("frames", "history")


def _reconstruct_observation(obs_dict: dict[str, Any]) -> Observation:
    """Rebuild an Observation from the dict. A missing list or dict field is empty."""
    values: dict[str, Any] = {}
    for field in dataclasses.fields(Observation):
        value = obs_dict.get(field.name)
        if value is None and field.default_factory is not dataclasses.MISSING:
            value = field.default_factory()
        elif field.name not in obs_dict:
            if field.default is dataclasses.MISSING:
                raise KeyError(f"the observation has no {field.name!r}")
            value = field.default
        if field.name in _FRAME_FIELDS:
            value = [(t, jpeg) for t, jpeg in (value or ())]
        values[field.name] = value
    return Observation(**values)


def _reconstruct_tools(tools_dicts: list[dict[str, Any]]) -> list[ToolSpec]:
    return [ToolSpec(name=t["name"], description=t["description"], parameters=t["parameters"])
            for t in tools_dicts]


def _string_keys(value: object, where: str) -> None:
    """json.dumps would turn {1: ...} into {"1": ...}; the relay refuses it outright."""
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{where} has a non-string key {key!r}; dict keys must be strings")
            _string_keys(item, f"{where}[{key!r}]")
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            _string_keys(item, f"{where}[{i}]")


def _action_reply(action: Any) -> dict[str, Any]:
    """The reply, held to JSON. A reply the relay cannot carry ends the game, not the turn."""
    params = action.params
    meta = getattr(action, "meta", None) or {}
    if not isinstance(params, dict) or not isinstance(meta, dict):
        raise TypeError("Action.params and Action.meta must be dicts")
    _string_keys(params, "Action.params")
    _string_keys(meta, "Action.meta")
    try:
        return json.loads(json.dumps({"tool": str(action.tool), "params": params, "meta": meta}))
    except (TypeError, ValueError) as exc:
        raise TypeError(f"params and meta may hold only JSON values: {exc}") from None


class AgentServer(InferenceServer):
    def __init__(self, config=CONFIG):
        super().__init__(self.predict)
        self.config = config
        self.run_id = RunId.new()
        self.agent = Agent(self.run_id, config)   # one instance, every game in turn

    def predict(self, request: dict[str, Any]) -> dict[str, Any]:
        if request.get("ping"):
            return {"ready": True}
        try:
            obs = _reconstruct_observation(request["observation"])
            tools = _reconstruct_tools(request["tools"])
            return _action_reply(self.agent.step(obs, tools))
        except Exception as exc:  # step should not raise, but a raise here costs the game
            print(f"[gga-cortex] Agent error:\n{traceback.format_exc()}")
            return {"tool": "skip", "params": {},
                    "meta": {"fallback": "agent_error", "error": str(exc)[:200]}}


if __name__ == "__main__":
    AgentServer().run()
