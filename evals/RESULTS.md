# Eval results (2026-11-11)

How the v2 skills were tested before release, and what came out. These are model-judged
results, not user studies; read the method notes before quoting a number. The 3.0 routing
review used a different method, so its numbers don't compare with these. See
[Game Loop verification](GAME-LOOP.md#routing-review).

## 1. Trigger accuracy

**Set:** `evals/triggers.json`, 366 prompts written the way people type in a coding agent:
237 should-trigger (3 per skill), 79 near-misses (1 per skill, shares keywords with the skill
but needs another one or none), 30 prompts that need 2 or 3 skills, and 20 that need none.

**Method:** a separate agent saw only the skill names and descriptions plus the prompts, never
the expected answers, and picked 0 to 3 skills per prompt. Three judges split the prompts. We
ran it with Claude Opus 5.5 and Claude Haiku 5.5, on the descriptions before this release and
on the final ones. `router` is ignored when scoring.

| Judge | Descriptions | Precision | Recall | Should | Near-miss | Combo | None |
|---|---|--:|--:|--:|--:|--:|--:|
| Opus 5.5 | before (31,355 chars total) | 0.984 | 0.979 | 99.6% | 97.5% | 80.0% | 100% |
| Opus 5.5 | v2 (29,866 chars total) | 0.973 | 0.963 | 98.7% | 97.5% | 80.0% | 100% |
| Haiku 5.5 | before | 0.958 | 0.979 | 99.2% | 91.1% | 90.0% | 100% |
| Haiku 5.5 | v2 | 0.945 | 0.966 | 97.9% | 96.2% | 90.0% | 100% |

**What it means:** triggering stayed about where it was while the descriptions got shorter and
now name their neighbours. The small model got much better at near-misses (91.1% to 96.2%).
Most of the remaining "errors" are an engine skill loaded together with its matching discipline
skill (for example `godot-ui-control` with `game-ui-ux`), which the router allows.

**Why the descriptions are short:** Claude Code lists skill descriptions within a budget of 1% of
the model's context window and drops the descriptions of the least-used skills when the list is
too long ([Claude Code docs](https://code.claude.com/docs/en/skills)). The first rewrite of the
descriptions reached 56,142 characters for the full pack; the v2 set is 29,866.

## 2. Outcome A/B for the two new skills

**Method:** the same three tasks were given to an agent with the skill and to one without it.
A third agent, told only "assistant A" and "assistant B", fact-checked both on the web and
scored them. One run per side, so treat small gaps as ties.

| Skill | Round 1 (with vs without) | Changes made | Round 2 (with vs without) |
|---|---|---|---|
| `unity-build-size` | 22.5 vs 23 (tie) | Web audio, exceptions and Minify caveats, Steam patch diagnosis, Android video and symbols | **8.2 vs 7.5** (won 2 of 3) |
| `game-docs` | 112 vs 122 (lost all 3) | Draft real core mechanics instead of a template; smallest edits in the user's style; no to-dos in user docs | **8.4 vs 8.0** (won all 3) |

## 3. Repo checks

- `python scripts/validate-skills.py`: 80 skill files, 0 errors, 0 warnings.
- `python -m unittest discover -s tests`: all pass; Godot tests run with Godot 4.7.2 headless.
- Every changed GDScript block parse-checked with Godot 4.7.2; web snippets run in headless
  Chromium against Phaser 4.2.1, PixiJS 8.22.0 and three r187; Luau blocks compiled with
  luau-compile 0.746; pygame-ce, LÖVE 11.5, Bevy 0.20.1, Defold 1.14.1 and Ebitengine 2.10.6
  snippets built or run where the toolchain was available.
- Not run: the Unity Editor, Unreal Editor, Roblox Studio and .NET builds of Godot C#.
  (Godot .NET builds have run in CI since 3.0.0.)

## 4. `godot-csharp-bug-patterns` (2026-12-21)

**Triggers.** 29 prompts: the new skill's own plus those of its five neighbours
(`godot-csharp-headless-testing`, `godot-csharp`, `godot-state-machines`, `save-systems`,
`godot-agent-playtest`). Three runs, with Claude Haiku 5.5 as the judge. The `claude` CLI was not
logged in on the test machine. Instead, each selector prompt from `--print-prompt` went to a fresh
Haiku subagent, one prompt per call, and `run-trigger-evals.py` scored the saved answers through a
`--judge-cmd` that replays them.

| Run | Should | Near-miss | Combo | Precision | Recall |
|---|--:|--:|--:|--:|--:|
| 1 | 19/19 | 8/8 | 2/2 | 80.0% | 100% |
| 2 | 19/19 | 8/8 | 2/2 | 78.0% | 100% |
| 3 | 19/19 | 8/8 | 1/2 | 81.6% | 96.9% |

- The skill was picked for its three should prompts in all three runs, and never for its own
  near-miss or for a neighbour's prompt.
- Precision is low because companion skills are picked next to the target, such as `godot-csharp`
  next to the new skill.
- The one failure, `combo.06` missing `rpg`, involves none of these skills.
- A held-out set of 7 prompts was written after scoring and passed 21 of 21 runs. Its should
  prompts were a retry lock, skipped dialogue lines, `_Ready` order and an audit. Its near-misses
  were a GDScript review, a Unity reward bug and a Godot C# build error.
- The description was not changed. Two of the held-out prompts are now in `triggers.json`
  (`godot-csharp-bug-patterns.s4` and `.nm2`).

**Outcome.** We wrote three small Godot 4.8 .NET projects and planted catalog bugs in them. Each
bug has a hidden reference test that fails on the original code.

- *Review* (turret defense): a fire interval that goes negative with Overclock, a `CreateTimer`
  bolt that lands while paused, a crate that pays every time, a dead player who can loot, and pads
  other than device 0. Two decoys: a pause-menu timer that must run while paused, and an
  already-clamped formula.
- *Symptoms* (relay and arena): two player reports, a stale autosave after Continue and an arena
  that Retry leaves locked, plus an unreported game-flow state that drops death and victory.
- *Tests* (dialogue and barks): lines on `end` and `choices` nodes that never show, a bark whose
  `_Ready` reads its position before `SayAt` sets it, `Vector3.Zero` used as "radio", and an
  unreported NPC reward granted on every talk.

Claude Sonnet 5.5 did each task with the skill and without it, three runs per side. For every run
we built the final project, ran the agent's own tests on the original code, and ran the reference
tests on the final code. Claude Opus 5.5 then compared each with/without pair blind (A and B
shuffled), given the ground truth and those results.

| Task | Pairs won with the skill | Overall score, 3 pairs (with vs without) | Planted bugs fixed (with vs without) |
|---|--:|--:|--:|
| Review | 3 of 3 | 27 vs 21 | 15/15 vs 12/15 |
| Symptoms | 3 of 3 | 26 vs 23 | 9/9 vs 9/9 |
| Tests | 3 of 3 | 27 vs 20 | 12/12 vs 9/12 |

**What it means.**

- The bugs that any careful reader finds were found and fixed on both sides: the reported ones, the
  unreported flow bug and the unplanted idle-turret burst that all six Review runs found.
- The skill decided the bugs that need a rule before they look like bugs. Its runs fixed the dead
  player looting (3 of 3 against 0 of 3) and the repeated NPC reward (3 of 3 against 0 of 3).
  The runs without the skill saw both and called them design questions.
- Where both sides fixed everything (Symptoms), the skill's runs won on proof. Their tests swept
  every state and event pair, every save point and several deaths.
- The cost is scope. The skill's runs changed more than was asked: damage range checks, a boss
  defeat during GameOver counted as a win, validator rewrites. The judges marked them lower on
  precision in all three tasks.
- No run broke the decoy.

**Limits.**

- The fixtures were written after reading the catalog, so they hold the patterns the skill names.
  A real code base would dilute that.
- Each pair had one judge.
- Subagents may not write report files, so the report each run returned as text was saved as its
  `REPORT.md`.
- Two Tests pairs were judged again after a grader fix. The grader had under-counted two runs'
  failing tests on the original code. The skill side won both before and after the fix.

## Method limits

- Judges are models, not users, and each cell is one run.
- The prompt set was written by one agent before the ownership rules changed, so a few expected
  answers reflect the old split between skills.
- Run it yourself with `scripts/run-trigger-evals.py --judge-cmd ...` (see `evals/README.md`).
