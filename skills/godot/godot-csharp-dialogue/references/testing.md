# Testing the dialogue component

Contents: the unit suite · the explorer · engine tests · the view oracle · mutations

## The unit suite

`assets/tests/unit` runs with `dotnet test` and no Godot package: expressions, interpolation,
markup and runes, variables (atomic `set`, change events), JSON and the builder, the validator,
every flow behaviour (typing over time, advance revealing first, choices that hold, commands before
the next line, two menus and two waits in a row, awaits and the latch, grace, closing from a command,
opening from the end signal, open policy, error ends, pauses and speed, instant and auto, translation,
backlog), `$` values from a machine (built-in names, states, the context, chains, escapes, read at
line start, unreadable values, validation, save and load), extension by inheritance (a game state, the grace for free, `Describe()` with no ties),
and save and load at every step of a conversation. `FlowSim` wraps a flow with an event log and a
1/60 s clock.

## The explorer

`ExplorationTests` takes 9 situations (closed, just opened, in grace, mid-typing, shown, choosing,
holding, ending into another conversation, auto and instant on) and tries every pair of 15 actions
(advance, choose 0-3 and 9, a tick, a long tick, close, open the same or another, resume the right
or a wrong await, toggle auto, toggle instant) with pauses between them, then plays to the end. Some
actions run inside handlers: a command closes the conversation, an end opens another. It runs on a
shop conversation and on generated conversations the validator accepts. Invariants every step:

- the active state and the model agree (`closed` ⇔ not open; `shown` ⇒ complete without choices;
  `choosing` ⇒ choices offered; `holding` ⇒ a wait or an await);
- the event grammar: one start and one end per serial, nothing after an end, a choice made from the
  last offered, revealed runes never go back;
- a command is handled before the next line reads it, and a close from a command comes before any
  next line;
- no loop or blocked record in the machine, no error, and the flow settled;
- an end is reachable (a player who advances, picks the choice that leaves and resumes awaits).

A quick run takes seconds; `FSM_EXPLORE=full` tries more seeds and pauses (about 1.6 M sequences in
100 s on the lab). It catches a missing same-kind restart, commands that do not stop the cursor, and
the loop in the wrong order. When it reports a stuck player, check the policy first: a player who
always picks "back" can loop legitimately.

## Engine tests

`assets/tests/engine` runs under `godot-csharp-headless-testing`'s runner with `--fixed-fps 60`:

- `ControllerTests`: the signals in order over a whole conversation, a command reaching only its
  listeners (and a listener resuming the await), input handled only when the dialogue took it, the
  dialogue going on with the tree paused, two controllers sharing nothing, a broken dialogue refused
  with its problems (allow its `ERROR:` lines in the gate), the machine node in `Manual`.
- `MachineValuesNodeTests`: a machine registered from code with its context, exported sources (a
  `StateMachineNode` and a node whose `StringName` arrives as text), `$dialogue`, and a typo refused
  when the dialogue opens.
- `ViewTests`: the core's rune count equals `GetTotalCharacterCount()` and `GetParsedText()` on hard
  lines; the font is the largest that fits; the view follows the controller (name, portrait per mood,
  partial text while typing, the mark only in `shown`, a button per choice, focus restored); a long
  line shrinks and a short one grows back; every shipped line fits in every style; a style change
  moves nothing in the conversation. Every row of `Markup`'s tag table (images, breaks, `[char]`,
  the invisible marks, drop caps, nested lists, a custom effect installed in the label) is checked
  against `GetTotalCharacterCount()`; the text font, outline and spacing reach the text, the
  measurer, the name and the buttons, and a wide spacing shrinks the font so the line still fits; an
  installed effect's tag is markup for the core.

Set `Root.Size` (1280×720) first: a headless root is 64×64 and the layout would be meaningless.

## The view oracle

A seeded bot clicks and presses at random in a scene with the component and checks every frame that
the view mirrors the model: visible ⇔ open, the line's text and visible runes, the speaker's name,
one button per offered choice and none outside `choosing`, the continue mark only in `shown`, and
the line fitting. On the lab it found that loading mid-conversation told the view nothing. After
the random play it takes a directed tour (open a conversation, reach a menu, pick a choice with an
await) so the oracle sees every state in every run: random coverage depends on the content, and a
longer conversation once left a seed short of `choosing`. The
runner's timeout is game time under `--fixed-fps`: raise it with `--timeout` for long runs.

## Mutations

Break one rule at a time in a copy of the project and check its tests fail. The lab's list of 41
covers the expression language, rune counting, BBCode counting, atomic `set`, silent cycles, commands
as a stop, the loop order, both same-kind restarts, the grace, revealing before advancing, the open
policy, the latch, pauses, choice conditions, the backlog bound, end reasons, the replay after
loading, saving the reveal, listeners per controller, running while paused, validation, font
fitting, the view's reveal and its continue mark, and for `$` values the escape, a name that takes a
sentence's period, `state` read as the path, the context before the states, a writable value and
a controller that skips the check, and for the text an image counted by its path, a drop cap
counted, `[br]` not counted, a break after every list end, effects ignored, pauses from the readable
text, a conditional that evaluates both branches, no warning for unknown tags, a measurer without
the line spacing and a view that does not register its effects. Check every pattern still exists before starting,
and report a mutation that does not build apart from a survivor.
