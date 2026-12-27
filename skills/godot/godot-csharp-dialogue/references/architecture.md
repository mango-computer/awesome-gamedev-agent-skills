# Architecture: states, the settle loop, events, extension, save

Contents: the layers · the states and their entries · why each rule · the settle loop · the events ·
extending by inheritance · save and load

## The layers

| Layer | Files | Depends on |
|---|---|---|
| Machine template | `fsm/core` (from `godot-csharp-state-machines`) | nothing |
| Core | `dialogue/core`: `Graph`, `DialogueJson`, `GraphBuilder`, `Markup`, `Expr`, `TextTemplate`, `Variables`, `MachineValues`, `GraphValidator`, `DialogueModel`, `Requests`, `DialogueStates`, `DialogueFlow`, `DialogueSave`, `Events`, `Tuning`, `Translator` | the template |
| Godot | `dialogue/godot`: `DialogueController`, `DialogueResource`, `SpeakerResource`, `DialogueTuningResource`, `DialogueListener`, `DialogueInput` | core, `StateMachineNode` |
| View | `dialogue/view`: `DialogueBoxView`, `FitText`, `DialogueStyle`, `GhostEffect` (a sample custom effect) | the controller's signals |

The core is the model of the machine (its context) plus states plus a façade. The model never
calls Godot and never calls the game: every change goes to its outbox, and the flow delivers it.

## The states and their entries

`StateMachine<T>` is `sealed`: the dialogue composes it. Every state derives from `DialogueState`.

| id | parent | enters | does |
|---|---|---|---|
| `closed` | — (initial) | `From(open).On<CloseRequested>` (100); `From(open).On<StopReached>` with `End` (40) | nothing |
| `open` | — | `From(closed).On<OpenRequested>` | `Enter` starts the conversation from the event (a refused open leaves the model alone); `Exit` ends it with its reason on every way out; `Tick` counts the grace down; another `OpenRequested`: `Restart("replaced")` or `Pass` by `OpenPolicy`; a `Resumed` with no await pending is latched |
| `holding` | open (initial) | `On<StopReached>` with `Wait` or `Await` (10) | `Lasted(seconds)` or `Resumed(name)` continues; with nothing pending, stays |
| `typing` | open | `On<StopReached>` with `Line` (20) | reveals with time; Advance reveals all and stays (the next tick moves on) |
| `shown` | open | `From(typing).When(complete and no choices)` (21) | Advance continues; auto mode continues after `Lasted(AutoDelay)` |
| `choosing` | open | `From(typing).When(complete and choices)` (22); `On<StopReached>` with `Choices` (30) | `Enter` offers the choices; a valid `ChoicePicked` takes it, an invalid one is `Pass` (unhandled) |

Priorities 50-89 are left for states a game adds. No state declares exits: every transition comes
from the target's entry or a `Restart`.

## Why each rule

- **Silent nodes resolve inside the model** (`RunUntilStop`), not in a state: a state entered in a
  step only ticks in the next one, so a state per silent node would cost a frame each.
- **Commands are a stop.** `do` on a node or a choice leaves `CommandIssued` events and returns; the
  flow delivers them and runs the cursor again. A handler that changes a game value (scrap after a
  purchase) is seen by the next line's `{scrap}`.
- **Same-kind restart.** With its state already active, an entry holds it and the event goes to the
  states. `DialogueState.Handle(StopReached)` restarts when `Takes(kind)`: two menus or two waits in
  a row start over. The default is `Pass`; `open` never restarts on a stop (it would end the
  conversation).
- **Grace.** For `Grace` seconds after opening or offering choices, `DialogueState` answers
  Advance and Choose with `Stay`: handled, so the input node marks the press as used, and nothing
  happens.
- **`$` values at line start.** `MachineValues` is one more read-only variable layer (after the
  story's and the game's). The line and its choices are interpolated when the node is reached and
  then fixed, so the typewriter's rune count holds and a save keeps the text as it was said.
- **Latch.** A `Resumed` that arrives with no await pending is remembered; when the cursor reaches an
  `await` of that name it goes on without stopping. Cleared when the conversation ends.

## The settle loop

After every request (`Open`, `Advance`, `Choose`, `Close`, `Resume`) and every `Tick`, the flow
loops until nothing is left, with a cap:

1. deliver the outbox (the game's handlers run outside any machine step);
2. run the requests those handlers made meanwhile, in order (a request from a handler returns
   `Queued`);
3. if the conversation is still open and the cursor has to go on, run it;
4. if the cursor stopped on something that waits, send `StopReached`.

A `Close()` from a command handler therefore lands before the next node's `set` and `do`.

## The events

| Event | Signal on the controller |
|---|---|
| `DialogueStarted(serial, graph)` | `DialogueStarted(dialogue)` |
| `LineStarted(serial, node, speaker, mood, LineText)` | `LineStarted(speaker, mood, text, length)`; `text` has its BBCode, `length` its runes |
| `TextRevealed(serial, visible)` | `TextRevealed(visible)` → `RichTextLabel.VisibleCharacters` |
| `LineCompleted(serial)` | `LineCompleted()` |
| `ChoicesOffered(serial, choices)` | `ChoicesOffered(Array)` of `{ index, id, text }` |
| `ChoiceMade(serial, index, id)` | `ChoiceMade(index, id)` |
| `CommandIssued(serial, name, argument)` | `CommandIssued(command, argument)` and each matching `DialogueListener.Triggered(argument)` |
| `VariableChanged(serial, name, value)` | `VariableChanged(name, value)` |
| `WaitStarted(serial, await, seconds)` | `WaitStarted(awaitName, seconds)` |
| `DialogueEnded(serial, graph, reason)` | `DialogueEnded(dialogue, reason)`: `end`, `closed`, `replaced`, `restored`, `error` or a `Close()` reason |

`serial` numbers the conversation; nothing of a conversation comes after its `DialogueEnded`.

## Extending by inheritance

- **A state:** derive from `DialogueState`; declare its entries; override `OnAdvance`, `OnChoose` or
  `Takes`; drive the conversation with the protected `Continue()`, `ContinueAfterWait()`,
  `RevealAll()` and `Choose(index)`.
- **The flow:** derive from `DialogueFlow` and override `Extend(machine)` to `Add` the state under
  `open`. The machine is built on first use, so the subclass's fields exist.
- **The controller:** derive from `DialogueController` and override `CreateFlow(model)`.
- **A custom stop:** give the node an `await` name and enter on `StopReached` with that name, as
  `HaggleState` does in `SKILL.md`.

## Save and load

`Flow.Snapshot()` returns a `DialogueSave` (cursor, line source, reveal and pause state, offered
choices by id, waits, grace, latch, backlog, end reason) with the machine's `MachineSnapshot`;
`ToJson()`/`FromJson()`. Save between requests (a handler's call throws). Story variables belong to
whoever owns them and are saved there.

`Flow.Restore(save, graphs)` ends an open conversation with `restored`, restores the model, composes
the machine again (with `Extend`), starts it at the saved path without `Enter`, then replays
`DialogueStarted`, `LineStarted`, `TextRevealed`, `LineCompleted`, `ChoicesOffered` and
`WaitStarted` as needed, so a passive view rebuilds. Without the replay a view stays hidden with the
conversation open; without `LineCompleted` the continue mark never shows (the restored machine
starts in `shown` without entering it).
