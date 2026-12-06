# Laws

Binding on every file in gga_cortex. A change that conflicts with a law loses.

## Goal

Highest final rank on the better of two private runs. Scores normalize to [0,1] between a floor
where doing nothing scores 0 and a human baseline that scores 1, then average unweighted. One
game at 0 costs 1/32. Iterate on public, decide on private, keep the better run. Never leave a
game at 0 by never starting it.

## Fixed environment

1. One Agent plays every game in sequence.
2. step(obs, tools) -> Action is the only entry point.
3. The game does not pause while the agent decides.
4. GGA_DECISION_LIMIT_S, default 90 s, is per decision. Episodes are 10 minutes. Missing it ends
   the game at its best score.
5. The fallback tool is skip. wait releases every held input.
6. params and meta are dicts with string keys holding JSON values.
7. game_id, title, genre arrive only for published games.
8. gateway_config.json has four keys, all optional. No fifth.
9. tools is authoritative; handle_tool validates against tool.parameters.

## Clock

10. Read the limit from GGA_DECISION_LIMIT_S, falling back to timeout_seconds. Never a literal.
11. Read the episode from info.remaining_s. Cadence from info.fps and info.grid_frames. Boundary
    from elapsed_s regressing. Stall from frame not advancing.
12. Abort at the limit less a reserve, never later than remaining_s. Sooner wins.
13. Every threshold is a parameter with a named default.

## Play

14. One multiple-choice question per turn. State is the screenshot, the brief, the previous
    action. The model returns a probability per option; play the most probable after adjustment.
15. The option set is fixed: one wait, 59 keys and pairs, 195 clicks on a 15x13 grid. At most 255.
16. hold X holds X until the next turn.
17. REPLY_SECONDS is pacing, not the deadline.
18. The ballot comes from live tools names.
19. Clicks clamp to info.width and info.height.
20. Start the game before pursuing anything.

## Report

21. Every decision emits a report; it is the cycle's exit condition.
22. Compact in Action.meta, full in cycles.jsonl. meta["fallback"] whenever not the agent's own.
23. begin_game, observe_result, end_game run inside step, because only step is called.
24. Reports are drafted into the repository for review.

## Memory

25. Global: genre priors, lexicon. Game: affordance grid, key-effect vector, hypotheses, guards.
26. The game partition resets at the boundary. Only the debrief writes global.
27. Everything decays.
