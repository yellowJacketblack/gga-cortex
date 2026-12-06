# gga-cortex

Generalist Gaming Agent — bounded deliberation, blackboard workspace, audited feedback loop.

Status: scaffolding. `budget.py`, `entrypoint.py` and `play.py` are in. `agent.py` and `config.py`
are not, so nothing runs end to end yet.

`AGENT.md` is binding on every file here. A change that conflicts with it loses.

## What this is

An agent that plays games it has never seen, one `Agent` for every game of a run. Each turn it
asks one multiple-choice question and plays the most probable option after the structural
adjustments. Every decision is budgeted and reported.

## Running

Chromium, Xvfb and the model live in the notebook, so runs happen there, after the Setup cell.
From the repository root:

    python -m gga_cortex.entrypoint

No arguments: it plays every mounted game through the deployed gateway. Subset and shorten it with
the gateway's own variables:

    GGA_GAMES=off_line GGA_MINUTES=1 python -m gga_cortex.entrypoint

Off a rerun it writes a placeholder `submission.parquet`, so the notebook version can be submitted.

## Submitting

The host starts the competition's inference server, `kaggle_evaluation/gga/gga_inference_server.py`,
which loads `/kaggle/working/agent.py`. `submission/agent.py` is that file:

    from gga_cortex.agent import Agent

`entrypoint.py` serves the same endpoint locally: `predict` takes
`{"observation": ..., "tools": [...]}` or `{"ping": True}` and returns
`{"tool": ..., "params": ..., "meta": ...}`.

## What the agent gets

Each turn: a JPEG frame, the frames since the previous grid point, the game's brief and controls,
the previous action and its verdict, the episode clock, and the tool list with its schemas. Nothing
else. `game_id`, `title` and `genre` arrive only for the four published games —
`asteroid_capitalist`, `blarglike`, `off_line`, `cavebots`.

## What the agent can do

Eleven tools, bounded to the viewport, enumerated from `tools` at runtime: `wait`, `skip`, the
pointer tools `click`, `move`, `drag`, and the keyboard tools `press_key`, `hold_keys`, `key_down`,
`key_up`. `skip` is the harness fallback and changes nothing. `wait` releases every held input.

The ballot draws from a fixed 255 options in every game: one `wait`, 59 keys and key pairs, 195
clicks at cell centres of a 15x13 grid. `hold X` holds X until the next turn. Editing `KEYS` or
`GRID` changes what the agent can do.

## Layout

    gga_cortex/         agent, config, budget, entrypoint, play
    tests/              budget and config tests
    kaggle_evaluation/  gateway_config.json
    AGENT.md            laws

`gateway_config.json` carries four keys, all optional: `row_id_column`, `target_column`,
`timeout_seconds`, `files`.

## Scoring

Per game, normalized to [0,1] between a floor where doing nothing scores 0 and a human baseline
that scores 1, then averaged unweighted across every game. One game at 0 costs 1/32. Public games
score publicly and private games privately; the goal is the better of two private runs.

## Constraints

No internet. RTX Pro 6000. `kit/` carries Playwright, Chromium and its system packages. The model is
`nace-ai/drex-max`, weights and loader under the Nace.AI Open RAIL-M license.
