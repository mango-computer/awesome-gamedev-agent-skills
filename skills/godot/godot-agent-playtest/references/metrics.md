# What the report measures and how to read it

Read this when a report line needs explaining, when tuning a threshold, or when turning the
report into a fix list. Every threshold is an option of `scripts/playtest_report.py`.

Contents: performance · functionality · experience proxies · from report to fix list · sources

## Performance

| Check | Default | Level | Why this number |
|---|---|---|---|
| Frame budget | `1000 / --fps` = 16.7 ms | | Unity's profiling guide sets the budget per frame (16.66 ms at 60 fps) and says one frame over it is already a visible hitch; Android vitals counts frames over 16 ms as slow. |
| p95 over budget | | ERROR | Most frames are too slow: a steady cost, not a spike. |
| p99 over budget | | WARNING | Spikes rather than a steady cost. |
| Frames over budget | | WARNING | Counted, with the worst one's place from the nearest `hitch` event. Frame times come from the `playtest_frames` events. |
| Frozen frame | `--freeze-ms 700` | ERROR | Android vitals: a frame over 700 ms is frozen and should never happen. |
| Warm-up | `--warmup 1` s | NOTE | The first second (loading, first compilations) is reported apart, as Android does for the first frame. |
| Orphan nodes grow, ending at 10 or more | | WARNING | Nodes removed from the tree and never freed. Debug builds only. |
| `objects` or `mem_static` grow through the second half | from the middle to the end: over 10 % and over 50 objects (1 MiB of memory) | WARNING | A leak keeps growing after the level has loaded everything (Chrome DevTools: memory that ends above its baseline is a leak suspect). |

How to read the numbers:

- **Percentiles, not averages.** An average hides stutter; percentiles show it (NVIDIA's
  frame-pacing work). The report uses nearest-rank percentiles over every frame after the warm-up.
  A p99 over a few hundred frames rests on a handful of frames: play longer before trusting it.
- **Headless with `--fixed-fps` is CPU cost.** The engine does not wait for the clock, so the
  time between frames is the work of one frame: scripts, physics, navigation. There is no
  rendering. A frame cost of 0.1 ms does not mean the game runs at 10 000 fps on a phone.
  Measure rendering in a windowed run (drop `--headless` and `--fixed-fps`) or on the device;
  the same harness and report work there and the frame times include waiting for vsync.
- **The engine's own time monitors are no help here.** `Performance.TIME_PROCESS` reads 0.0
  during the first real second and then holds the slowest frame of the previous second,
  refreshed once a second (on 4.8: 40 ms while the average frame took 2.6 ms). That is one
  maximum per second, not percentiles, and a whole headless run can be shorter than a second.
  The harness times every frame with `Time.get_ticks_usec()` instead.
- **Memory monitors are debug-only.** `mem_static` and `orphans` are 0 in release exports.

## Functionality

| Finding | Level | What it means | First move |
|---|---|---|---|
| `error` event or an `ERROR:`/`SCRIPT ERROR:` log line | ERROR | Engine or script error while playing. Grouped by `message` and `source`; log lines already in a run are not repeated. | Fix the first one; later ones often follow from it. |
| Crash (`handle_crash`, `Unhandled exception`) in `--log` | ERROR | The process died. | The log lines above it name the call. |
| No `run_end` | ERROR | Crash, hang or kill. | Pass the Godot log with `--log`. |
| `playtest_softlock` | ERROR | None of eight directions, half a second each, got the player a cell away: walls, a closed door, a menu that never closes. | Replay the run's log as a route to reproduce it. |
| `playtest_unreachable` | ERROR | No navigation path reaches within half a cell of the goal. | Compare the path end with the goal: a wall, a gap in the mesh, or a goal off the mesh. |
| `playtest_no_goal` | ERROR | The seeker got no 2D `player` and `goal` from the probe. | Fill `observe()`. |
| `playtest_stuck` then `playtest_unstuck` | WARNING | A snag: held movement 3 s without getting 16 px away, then escaped. | Collision corners, gaps narrower than the player, or a nav mesh `agent_radius` too small. |
| Seeker hit the time limit (reason `time_limit`) | WARNING | Something the seeker cannot handle: a key, a door, an enemy. | Raise `--time-limit` once; then look at where it stopped. |
| `run_end` reason `route_end` | NOTE | The route stopped before the level ended. | Extend the route or accept it as a partial smoke test. |

A bot's softlock is real for players only if a player could reach the same spot; replay it and
look before filing it.

## Experience proxies

These are signals about where a person might feel something, read from what a bot did. They are
never errors and never measured moods. Player-modelling research is explicit that behaviour data
gives probabilities, not feelings: a player who barely acts may be absorbed or bored
(Yannakakis et al.), and in Tomb Raider: Underworld the players who died often and took longest
were a play style ("Solvers"), not frustrated players (Drachen, Canossa and Yannakakis). Bots
make this weaker still: they do not get tired, read, or think.

| Signal | Default | Possible reading | Also consistent with |
|---|---|---|---|
| Deaths clustered in one spot (`--death-cluster 3` in one square of 2 × 2 cells) | WARNING | A difficulty spike; frustration risk (Hunicke and Chapman's Hamlet watches repeated deaths in one encounter) | A challenge players enjoy (Gilleade and Dix); a bot that cannot do what people can |
| Completion over 1.5 × `--expect-seconds` | WARNING | Confusing route or too hard | A slow bot, an exploring policy |
| Completion under 0.5 × `--expect-seconds` | NOTE | Too easy, or a shortcut | A skilled route |
| A stretch with no game event and no new cell (`--quiet-seconds 20`) | WARNING | Boredom risk: nothing new to see or do | Time a thinking player would want (puzzles, reading) |
| Near misses (`playtest_near_miss` events) | NOTE | Tension, a sense of almost making it (Reid 1986; Clark et al. 2009 found near misses raise the wish to keep playing when the player is in control) | Frustration for some players |
| Segments between checkpoints | NOTE | Where time and deaths go; the pacing curve | |
| The bot lost (`run_end` result `lose`) | NOTE | The game can be lost on that path | |

A quiet stretch is not `godot-telemetry`'s `hesitation`: that is no player input for
`hesitation_s` (5 s) during play, while a quiet stretch is `--quiet-seconds` (20 s) of a bot
pressing input and reaching no new place and no game event.

Flow (Chen; Csikszentmihalyi) needs challenge matched to skill; a bot has no skill curve, so the
report does not claim flow. Use the segment notes to see whether difficulty rises smoothly,
then confirm with people. Easier is not always worse: in Lomas et al.'s large online
experiments, players played longer when the game was easier.

## From report to fix list

1. Every `ERROR`, functionality first: they break the game for everyone.
2. Performance `ERROR`s, then `WARNING`s with a place attached.
3. Snags (`playtest_stuck`) at places players will walk.
4. Experience warnings: hand them to a human playtest with the place, the time and the run to
   replay, and ask the tester what they felt there.

After each fix, re-run the same seeds and routes and compare the two reports.

## Sources

- Unity, best practices for profiling game performance: https://unity.com/how-to/best-practices-for-profiling-game-performance
- Android vitals, slow and frozen frames: https://developer.android.com/topic/performance/vitals/render
- NVIDIA, stutter and frame-time percentiles (GDC 2015): https://developer.download.nvidia.com/assets/events/GDC15/GEFORCE/Stutter_Avoidance_GDC15.pdf
- Chrome DevTools, memory problems: https://developer.chrome.com/docs/devtools/memory-problems
- Godot `Performance` class: https://docs.godotengine.org/en/stable/classes/class_performance.html
- Yannakakis, Spronck, Loiacono and André, "Player Modeling", Dagstuhl 2013: https://drops.dagstuhl.de/entities/document/10.4230/DFU.Vol6.12191.45
- Drachen, Canossa and Yannakakis, IEEE CIG 2009: https://www.um.edu.mt/library/oar/bitstream/123456789/22900/1/CIG09_IOI.pdf
- Hunicke and Chapman, "AI for Dynamic Difficulty Adjustment in Games": https://users.cs.northwestern.edu/~hunicke/pubs/Hamlet.pdf
- Gilleade and Dix, ACE 2004: https://eprints.lancs.ac.uk/id/eprint/12452/
- Chen, "Flow in Games (and Everything Else)", CACM 2007
- Lomas, Patel, Forlizzi and Koedinger, CHI 2013
- Clark et al., Neuron 2009: https://pmc.ncbi.nlm.nih.gov/articles/PMC2658737/ ; Reid, Journal of Gambling Behavior 1986
