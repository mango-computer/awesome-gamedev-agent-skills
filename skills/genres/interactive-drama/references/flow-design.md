# Interactive drama flow design (depth)

Detail behind `SKILL.md`: how to shape the branches, keep their number in check, design each
genre element, pick a Godot tool, log choices and localise branching text. Facts carry their
source at the end; anything a source did not state is marked as advice.

Contents: 1. Structures · 2. Keeping combinations under control · 3. Genre elements in depth ·
4. Godot narrative tools · 5. Choice telemetry · 6. Localising branching text · 7. Testing
every path · Sources

## 1. Structures

Sam Kabo Ashwell's catalogue of choice-based structures [1] gives names for the shapes; the
ones an interactive drama uses:

| Structure | Shape | Cost | In an interactive drama |
|---|---|---|---|
| Branch and bottleneck | branches rejoin at events every route shares; state carries the difference | needs heavy state tracking and a long story | the default chapter shape |
| Gauntlet | one thread with side branches that end or rejoin fast | cheapest; can feel punishing | action scenes where a failure costs something |
| Sorting hat | early branching sorts the player into mostly linear routes | close to writing several games | a late chapter split by a defining decision |
| Loop and grow / spoke and hub | the story returns to a hub and state opens new options | needs a reason to return | investigation scenes |
| Floating modules (storylets) | content unlocked by state, no trunk | hard to write in order | optional side scenes between bottlenecks |
| Time cave | heavy branching, little merging | most content unseen | avoid beyond a short prologue |

Two names that are not in that article but are common: "branch and merge" or "foldback" for
options that split and immediately rejoin (ink's gathers do this [6]), and "delayed branching"
(Dan Fabulich's term [2]): a choice records a score now and the story branches on it later.

**Map to the beat graph:**

- A chapter starts at a bottleneck beat, branches inside, and ends in a `branch` beat that folds
  the chapter into a few variables (`trust`, `partner_alive`).
- A delayed consequence is a flag set on an edge plus a `branch` or a choice `if` chapters
  later. The checker's `unread-var` warning finds flags that never pay off.
- A character's death is a flag. Later scenes branch around it, so every later chapter must
  work with that character absent [11].
- Several protagonists alternate by chapter and share flags. Some meetings can be fixed
  whatever the player did, which keeps the combinations down [12].

## 2. Keeping combinations under control

- **The arithmetic.** Ten two-way choices that each branch for good make 1,024 endings [3].
  `check_beat_graph.py` reports the route count per ending: if it doubles with every chapter,
  the chapters are not folding back.
- **Fold scene results into a few stats.** Short's "narrative states" approach rolls each
  scene's outcome into story-level counters and picks endings from the top two or three [4];
  Failbetter's rule for their quality-based stories is to keep the number of qualities
  down [5].
- **Few big decisions.** One studio plans three to five "crossroads" choices per chapter and
  lets smaller choices pay off much later [13]. Reserve fully separate routes for those.
- **Reuse.** Send different options to the same reply, varied by a line or two (advice from a
  GDC 2024 talk, press report only [7]).
- **Budget what a player sees.** Published figures: a first playthrough shows less than half
  the content in one game [11], and about half in another [13]. Scenes most players miss are
  the price of choices that matter; spend on them knowingly.

## 3. Genre elements in depth

**Timed choices.** No studio publishes timer lengths, so tune them in playtests. On timeout:
one team picks silence only when silence was one of the shown options [8]; another picks an
answer because, by their account of earlier data, players chose silence under 1% of the
time (press report [9]). Either way the default is a real outcome. Lines that play while the
player decides never carry information they need [8]. Offer a timer-off setting.

**Investigation.** A hub beat with one choice per clue (hidden once taken) and a leave option.
Clues raise a counter that later opens an option or makes a scene easier; a careless search
should make the story harder, not stop it.

**Quick-time events.** Treat both results as story: one studio described its QTEs as not a
success-or-failure mechanism, with no game-over screen [10], and another set "no game over" as
a design anchor [14]. Offer automatic success as an accessibility option [8]. Use one press
for reactions and a mash count for effort; ignore key repeat.

**Meters.** Relationship or trust counters change in small steps on edges and are read by a
few thresholds. Notices such as "she will remember that" are a trade-off: Telltale added them
because players went weeks between episodes, and its own lead writer disliked them because
their absence suggests nothing changed [15]; a later team dropped them because flagging what
matters also flags what does not and invites reloading [8]. Character reactions can carry the
same message.

**Several protagonists.** Alternate them by chapter, give each one defining choice, and add
short catch-up scenes when a co-op or chapter order leaves one behind (press report [16]).

**Delayed consequences.** Make the payoff clearly visible when it lands; a press report of a
GDC 2023 quest-design talk says delayed consequences make the biggest impression [17].

**Flowchart and statistics.** Telltale ended each episode on a screen comparing five critical
decisions with other players while tracking dozens more [18]; another studio added a story
tree because players doubted their choices mattered [13]. Show this run's path, earlier runs'
branches and locked nodes for the rest (`FlowchartRecord`).

**Replay.** Chapter select from the flowchart, and a story balanced so every ending is
reachable [19]. The checker's `ending-unreached` error guards the second.

## 4. Godot narrative tools

Checked 2026-12-19 on each repository and its licence file.

| Tool | Latest | Licence | Language | Notes |
|---|---|---|---|---|
| Plain JSON + `StoryDirector` (this skill) | — | yours | GDScript and C# | full control; the checker reads the same files |
| ink 1.2.1 (2026-05-05) with GodotInk | GodotInk 1.1.2 (2024-02-12; its `main` targets Godot 4.4.1) | MIT both | C# (.NET build; GDScript can call it) | exact position saves with `SaveState()`/`LoadState()` |
| inkgd | 0.5.0 pre-release (2023) | MIT | GDScript | no commits since January 2024; its README points to GodotInk |
| Yarn Spinner for Godot (GDScript) | 3.3.3 "Early Access" (2026-11-19) | Yarn Spinner Public Licence 1.0 (not MIT: visible credit required) | GDScript | saves variables only, not the position in a node |
| Yarn Spinner for Godot (C#) | 0.3.23 (2026-10-06) | MIT | C# | marked work in progress, no official support |
| Dialogic 2 | 2.0-alpha-20 (2026-07-21) | MIT | GDScript only | visual timeline editor; alpha 20 changed how state is stored |
| Dialogue Manager | 4.3.0 "for Godot 4.8" (2026-12-19) | MIT | GDScript and a C# wrapper | stateless runtime: the game owns all state |

Pick by what the beat graph needs from the tool: Dialogue Manager or Dialogic for the lines
inside a beat while the beat graph owns the branches; ink (GodotInk, C#) when writers want the
whole story in ink, then its state JSON replaces `to_save()`. Integration code belongs to
`dialogue-systems`.

## 5. Choice telemetry

No standard event list for choices was found in public sources; this one is advice. Record it
through `godot-telemetry`'s `Telemetry` autoload, which already handles consent, sessions, run
ids, clocks and flushing. Its core events cover runs and chapters; the story's own events take
the `drama_` prefix and keep durations in integer milliseconds, as its event contract asks:

| Moment | Call | Fields |
|---|---|---|
| New game or chapter replay | `Telemetry.start_run({...})` (core `run_start`) | `story_version`, `replay` |
| Chapter starts and ends | `Telemetry.start_level("ch2")`, `Telemetry.end_level("complete")` | core `level_start`, `level_end` |
| A choice | `Telemetry.track("drama_choice", {...})` | `beat`, `edge`, `choose_ms`, `timed_out`, `first_visit` (of this beat in the run) |
| A quick-time event | `Telemetry.track("drama_qte", {...})` | `beat`, `success`, `presses`, `assist` |
| End of a chapter | `Telemetry.track("drama_chapter_state", {...})` | `chapter`, the folded chapter variables |
| An ending | `Telemetry.track("drama_ending", {"ending": id})`, then `Telemetry.end_run("complete")` | `ending`; play time is `run_end`'s `run_ms` |

Compute global percentages from the first pick per run, excluding replays and reloads, or the
numbers drift toward what curious players try second. Collect only after consent and honour
deletion requests; Unity's analytics SDK, for example, stays dormant until the game starts
collection and offers a data-deletion call [20]. Godot ships no analytics client:
`godot-telemetry` records on the device only after consent, and its backends reference covers
uploading the files or sending them to a service.

## 6. Localising branching text

- Every line and choice is a string ID (`FERRY_RADIO_TRUTH`); `tr(id)` looks it up. Never build
  a sentence from fragments chosen by different branches: word order differs between languages.
- Variants (a character's gender, a plural) are separate IDs or `tr(id, context)` and
  `tr_n()`; Godot has no grammatical gender of its own [21].
- CSV tables take `?context` and `?plural` columns since Godot 4.6; PO files merge better in
  git, and the editor can generate the POT template [21].
- Turn on pseudolocalisation, which lengthens every string and adds accents, and check the
  choice buttons and timer bars for overflow [21].
- Voice lines follow the same IDs, so a branch edit that changes a line also lists the audio
  to record again. `godot-localization` owns the translation files.

## 7. Testing every path

- **Exhaustive walk:** `scripts/check_beat_graph.py` follows every edge with every state it can
  reach. It is exact for this format; for ink or Yarn, walk the compiled story with the
  runtime instead (`visual-novel` step 6).
- **Random runs:** ChoiceScript's tools test every option and both sides of every condition,
  and run thousands of seeded random playthroughs that count how often each line is hit [22];
  Failbetter runs its content thousands of times outside the engine to find stuck runs, and
  notes that such bots do not play like people [23]. Use random runs when the state space is
  too big to walk.
- **Route tests** (Pattern 4) pin the routes that must survive edits; **save tests** load a
  slot made mid-branch and finish the route.
- **A person** still plays each chapter: timers, QTE windows and pacing are felt, not computed.

## Sources

Checked 2026-12-19. "Press report" means a secondary article about a talk.

1. Ashwell, Standard Patterns in Choice-Based Games (2015): https://heterogenoustasks.wordpress.com/2015/01/26/standard-patterns-in-choice-based-games/
2. Fabulich, By the Numbers (2011): https://www.choiceofgames.com/2011/07/by-the-numbers-how-to-write-a-long-interactive-novel-that-doesnt-suck/
3. Strong-Morse, Vignette Structure (2010): https://choiceofgames.com/2010/01/vignette-structure-as-a-means-of-controlling-branching
4. Short, Narrative States (2019): https://emshort.blog/2019/11/23/narrative-states/
5. Failbetter, Don't Poke That (2011): https://www.failbettergames.com/dont-poke-that-narrative-engineering-principles-part-1
6. inkle, Writing With Ink: https://github.com/inkle/ink/blob/master/Documentation/WritingWithInk.md
7. Game Developer on Nessa Cannon's GDC 2024 talk (press report): https://www.gamedeveloper.com/design/how-to-build-branching-narrative-when-you-don-t-have-a-big-budget-
8. Gearbox, New Tales from the Borderlands dev diary 1 (2022): https://2k.com/games/borderlands/new-tales-from-the-borderlands/news/dev-diary-1
9. PC Gamer on AdHoc's GDC 2026 talk (press report): https://www.pcgamer.com/games/adventure/dispatch-doesnt-let-you-derail-conversations-with-blank-vacant-stares-because-less-than-1-percent-of-players-ever-chose-to-stay-silent-in-telltale-games/
10. Game Developer interview with Guillaume de Fondaumière (2009): https://www.gamedeveloper.com/design/heavy-dreams-pushing-interactive-narrative
11. PlayStation Blog on Until Dawn's butterfly effect (2015): https://blog.playstation.com/archive/2015/08/18/new-until-dawn-trailer-highlights-the-butterfly-effect-in-action/
12. MobileSyrup interview with Caroline Marchal (2022): https://mobilesyrup.com/2022/07/24/how-interior-night-approaches-narrative-in-as-dusk-falls-and-the-impact-of-player-agency/
13. GamesHorizon interview with Caroline Marchal (2024): https://gameshorizon.com/features/as-dusk-falls-director-dissects-the-interactive-drama/
14. Microsoft feature on As Dusk Falls (2022): https://news.microsoft.com/source/features/work-life/multi-player-votes-and-in-depth-narrative-choices-set-as-dusk-falls-apart-from-other-interactive-games/
15. Game Developer interview with Sean Vanaman (2015): https://gamedeveloper.com/design/-t-m-i-preserving-the-suspension-of-disbelief-through-ambiguity
16. Game Developer on Tom Heaton's GDC 2023 talk (press report): https://www.gamedeveloper.com/marketing/evolving-a-horror-aesthetic-with-the-dark-pictures-anthology
17. Game Developer on Paweł Sasko's GDC 2023 talk (press report): https://www.gamedeveloper.com/marketing/10-key-takeaways-from-the-quest-design-of-cyberpunk-2077-and-the-witcher-3
18. Telltale postmortem by Kevin Bruner (2013): https://www.gamedeveloper.com/design/classic-postmortem-telltale-games-the-walking-dead-2012
19. PlayStation Blog on Late Shift (2017): https://blog.playstation.com/archive/2017/03/08/ps4s-late-shift-is-a-unique-live-action-crime-thriller-in-which-you-dictate-the-story
20. Unity Analytics privacy and consent: https://docs.unity.com/en-us/analytics/privacy-and-consent/manage-data-privacy
21. Godot docs, Internationalizing games and TranslationServer: https://docs.godotengine.org/en/stable/tutorials/i18n/
22. Choice of Games, Testing ChoiceScript games automatically: https://www.choiceofgames.com/make-your-own-games/testing-choicescript-games-automatically
23. Failbetter, Quality assurance in Mask of the Rose (2022): https://www.failbettergames.com/news/quality-assurance-in-mask-of-the-rose

Tools: https://github.com/inkle/ink, https://github.com/paulloz/godot-ink,
https://github.com/ephread/inkgd, https://github.com/YarnSpinnerTool/YarnSpinner-Godot-GDScript,
https://github.com/YarnSpinnerTool/YarnSpinner-Godot, https://github.com/dialogic-godot/dialogic,
https://github.com/nathanhoad/godot_dialogue_manager,
https://yarnspinner.dev/docs/godot/gdscript/05-connecting-to-your-game/04-variables-and-storage/,
https://dialogue.nathanhoad.net/v4.x/variables-and-state.
