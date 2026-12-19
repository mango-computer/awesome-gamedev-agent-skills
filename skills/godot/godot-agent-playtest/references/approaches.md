# Kinds of playtest bots and what their results mean

Read this when choosing which bots to run, when someone asks for RL or LLM agents, or when
explaining what a bot playtest can and cannot show. Every claim cites the primary source it was
checked against on 2026-12-19.

Contents: the families · what bots cannot judge · choosing for a Godot project · LLM agents on
this harness · sources

## The families

| Family | Finds well | Cannot do | Evidence |
|---|---|---|---|
| Scripted routes and input replay | Regressions on known paths; whole playthroughs; bugs reproduced exactly when the game is deterministic | Anything off the route; scripts need rewriting when the game changes | Rare built gameplay tests into Sea of Thieves (GDC 2019); a deterministic engine that replays input played each build start to finish (GDC 2015) |
| Large-scale deterministic replay | Replaying recorded games to check a code change | It is expensive: Riot spent about a year of several engineers on determinism, and replays on another OS diverged more | Riot tech blog, 2017 |
| Random input ("monkey") | Crashes, exceptions, hangs; the same seed repeats the same sequence | Only reaches the easy places | Android Monkey docs |
| Curiosity or count-based exploration | Coverage; "unreachable" places that can be reached; spots where agents get trapped; missing collision | Collects data rather than playing well; people read the results from heatmaps | EA SEED, Gordillo et al., IEEE CoG 2021 |
| Navigation-mesh followers | Predictable, reproducible reachability | Miss navigation bugs and stuck spots off the expected paths | EA SEED, Bergdahl et al., IEEE CoG 2020 |
| Reinforcement learning | Exploits, stuck positions, difficulty estimates at thousands of actions per second | Complements scripting rather than replacing it; no idea how the game is meant to be played; training takes days and ML skills | Bergdahl et al. 2020; EA SEED 2023 |
| Agents that predict difficulty and churn | Per-level pass and churn rates from agent play plus a player model | The AI pass rate alone predicts human pass rates poorly; needs human data to fit | Roohi et al., CHI PLAY 2020 and 2021 |
| LLM and vision-language agents | Spotting glitches in screenshots (up to about 83 % in VideoGameQA-Bench); playing from a structured state (TITAN, 95 % task completion in its study) | Hallucinated bugs, weak on small details, slow; the best models finished 0.48 % of VideoGameBench games; TITAN raised 30 % false alarms | GlitchBench (CVPR 2024), VideoGameQA-Bench (NeurIPS 2025), VideoGameBench (2025), TITAN (2025) |

The harness implements the first, third, fourth and fifth families: `route`, `random` (count-
based novelty) and `seek` (NavigationServer2D paths).

## What bots cannot judge

- **Fun and feel.** Surveys of game testing found developers still test almost everything by
  hand and consider fun impossible to capture in an automated test (Politowski et al. 2021,
  2022). In their 2022 survey developers wanted coverage agents most, and hunted crashes and
  stuck states first.
- **Human preference.** A bot's success rate is evidence about the bot. Agents that outperform
  humans do not move like them (King, Gudmundsson et al. 2018), and an agent's average pass
  rate is a poor predictor of people's (Roohi et al. 2020).
- **Mood.** Player-modelling tools that simulate players describe their output as an
  approximation (PathOS). The report's experience lines are proxies for a human playtest to check.

## Choosing for a Godot project

1. **Every change:** one `route` through the main path as a smoke test, after the gate of
   `godot-dev-cycle`. Fast, exact, catches regressions.
2. **Every level change:** `seek` to each goal: reachability and nav mesh mismatches.
3. **Before a release or overnight:** `random` with many seeds and long time limits: crashes,
   snags, softlocks, leaks.
4. **When a run fails:** replay its log as a route with the same seed, fix, replay again.

A game with jumping, combat or puzzles needs routes or a custom policy: the built-in policies
move in eight directions and press the `--extra` actions at random. Write a policy by extending
`Policy` (C#: `PlaytestPolicy`) and returning the actions to hold each tick.

## LLM agents on this harness

An LLM agent (such as the coding agent running this skill) works best one level above the bots:

- **Read, decide, write.** Read the report and the JSONL around a finding, decide what to try,
  and write a route file or a probe change; the bots do the fast, repeatable playing.
- **Write routes from the observation.** The probe's `observe()` is a structured state, the
  form TITAN played from; a route is a few `playtest_input` lines the agent can write and replay.
- **Do not judge from pixels alone.** Screenshot judges miss small details and invent bugs
  (GlitchBench, VideoGameQA-Bench); confirm a visual finding in the running game.
- **Keep the run reproducible.** An LLM in the loop is not deterministic; record its inputs
  (every run logs them) and replay the log, never the conversation.

## Sources

- Masella (Rare), "Automated Testing of Gameplay Features in Sea of Thieves", GDC 2019: https://gdcvault.com/play/1026366/Automated-Testing-of-Gameplay-Features
- Provinciano, "Automated Testing and Instant Replays", GDC 2015: https://gdcvault.com/play/1021826/Automated-Testing-and-Instant-Replays
- Riot Games, determinism in League of Legends, 2017: https://www.riotgames.com/en/news/determinism-league-legends-implementation
- Android Monkey: https://developer.android.com/studio/test/other-testing-tools/monkey
- Gordillo, Bergdahl, Tollmar, Gisslén, IEEE CoG 2021: https://arxiv.org/abs/2103.13798
- Bergdahl, Gordillo, Tollmar, Gisslén, IEEE CoG 2020: https://arxiv.org/abs/2103.15819
- EA SEED, ML research for AAA game testing, 2023: https://www.ea.com/technology/news/seed-ml-research-aaa-game-testing
- Gudmundsson et al. (King), IEEE CIG 2018
- Roohi et al., CHI PLAY 2020 and 2021: https://arxiv.org/abs/2008.12937 , https://arxiv.org/abs/2107.12061
- Taesiri et al., GlitchBench, CVPR 2024: https://arxiv.org/abs/2312.05291
- Taesiri et al., VideoGameQA-Bench, NeurIPS 2025: https://arxiv.org/abs/2505.15952
- Zhang et al., VideoGameBench, 2025: https://arxiv.org/abs/2505.18134
- Wang et al. (NetEase), TITAN, 2025: https://arxiv.org/abs/2509.22170
- Politowski et al., AST 2021: https://arxiv.org/abs/2103.06431 ; GAS 2022: https://arxiv.org/abs/2202.12777
- Stahlke, Nova, Mirza-Babaei, PathOS: https://github.com/samanthastahlke/PathOS
