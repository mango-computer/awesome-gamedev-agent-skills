---
name: godot-csharp-dialogue
description: >
  Godot 4 C# visual-novel dialogue as a reusable component: an engine-free core on the
  godot-csharp-state-machines template (JSON conversations with choices, conditions, variables,
  commands, waits and awaits; lines that read the game's state machines with $player.Health;
  typewriter with pauses and speed; validation; save and load mid-line), a DialogueController node that talks to the game only through signals, command
  listeners (trigger and listener), and a passive view whose font fits the box and whose look is
  a swappable style resource; xUnit, an exhaustive explorer and a view oracle. Use when a Godot
  .NET project needs a tested dialogue box, choice buttons that trigger game code, text that
  overflows its box, a conversation stuck after a command or an await, or a save loaded
  mid-dialogue. Not for Ink or Yarn and engine-neutral graph design (`dialogue-systems`), VN
  routes, backlog and skip-read (`visual-novel`), or GDScript text boxes (`godot-ui-control`).
---

# Godot C# Dialogue (4.x .NET)

A dialogue box built like `godot-csharp-state-machines`: every rule lives in plain C# under
`dotnet test`; one node couples it to the game through signals; a view only draws. Layers, from
the inside out: the state machine template (copied unchanged), the dialogue core (data, markup,
expressions, variables, validation, a model that walks the graph, states, a flow façade), the
Godot layer (controller, resources, listeners, input) and the view (box, font fitting, styles).
Targets **Godot 4.8 .NET** with **.NET 10**; read the `.csproj` first.

## When to use

- A Godot C# game needs a dialogue or visual-novel box that any scene can drive, with branching
  choices, conditions on story and game variables, and commands the level answers.
- Choice buttons must start game code (open a door, buy, play a cutscene) without the dialogue
  knowing that code.
- Lines overflow their box, the look must change per scene or per game, or the same component must
  serve two games.
- A conversation hangs after a command or an await, the next line shows a value from before the
  command, or a loaded save shows nothing.

## Workflow

1. **Copy the code**, keeping the folders (the scene files reference these paths):
   - from `godot-csharp-state-machines`: its core (`*.cs`) → `res://fsm/core/`, and its
     `StateMachineNode.cs` and `StateDebugLabel.cs` → `res://fsm/godot/`;
   - `assets/core` → `res://dialogue/core/`, `assets/godot` → `res://dialogue/godot/`,
     `assets/view` → `res://dialogue/view/`;
   - optionally `assets/data` → `res://data/` (two conversations, speakers, styles, portraits).
   The core has no `using Godot`; keep it that way.
2. **Set up the tests:** `assets/tests/unit/` → `tests/Unit/` (its `.csproj` links
   `fsm/core` and `dialogue/core` without Godot), the template's `FsmCoreTests.cs` next to them,
   and add `<Compile Remove="tests/Unit/**" />` plus an empty `tests/Unit/.gdignore` to the game.
   `assets/tests/engine/` → `res://tests/` with `godot-csharp-headless-testing`'s runner.
3. **Write conversations** as JSON (`references/data-and-markup.md`): a node has a line, `set`,
   `do` (commands) and one exit (`next`, `choices`, `branch`, `end`); `wait`/`await` pause before
   `next`. Text takes BBCode, `{expression}`, `$machine.Property`, `[pause=s]` and `[speed=f]`.
4. **Wire the scene:** a `DialogueController` (speakers, tuning, story variables, the game variable
   names and commands it may use, so it validates), a `DialogueBoxView` with a `DialogueStyle` (its
   `Effects` hold custom text effects such as `GhostEffect`), a
   `DialogueInput`, and one `DialogueListener` per command, its `Triggered(argument)` connected to
   the level in the editor. Give the controller a child `StateMachineNode` named `StateMachine` if
   other nodes reference it from the editor.
5. **Drive it from the game:** `StartDialogue(resource)`, `SetGameVariable(name, value)`,
   `Values.Add(name, machine, model)` so lines read a machine (or `ValueSources` in the editor),
   `Resume(name)` after an await, `SaveJson()`/`LoadJson()` in the save file. Listen to its
   signals; never reach into the view.
6. **Verify before you finish:**
   - `dotnet build`, then `dotnet test tests/Unit` (core, flow, explorer) and
     `godot --headless --path . --fixed-fps 60 --script res://tests/GodotTestRunner.cs` (controller,
     view, the core's rune count against `RichTextLabel`, every shipped line fitting every style);
   - run the scene headless and grep the log for `ERROR:`: a dialogue the validator refuses prints
     its problems there;
   - look at it with a window (headless draws nothing): the name readable on the panel, the text
     not clipped, the portrait for the mood.

## Architecture

| Piece | Role |
|---|---|
| `DialogueModel` | The context: walks the graph (silent nodes inside the model), types the line with time, offers choices, waits, keeps a bounded backlog, leaves every change in an outbox |
| States | `closed`; `open` { `holding`, `typing`, `shown`, `choosing` }, all deriving from `DialogueState` |
| `MachineValues` | The `$` names: read-only getters of the game's machines (state, path, time, a state's properties, the context's) and of any object |
| `DialogueFlow` | The façade: composes the machine (lazily), sends requests, settles the loop, saves and loads; inherit it and override `Extend()` to add states |
| `DialogueController` | Ticks the flow, turns events into signals, hands commands to listeners, validates on open |
| `DialogueBoxView` | Listens and draws; asks the controller to advance or choose |

The rules that make it hold (`references/architecture.md` has the state table and the loop):

- **Commands are a stop of the cursor.** The flow hands them to the game and resumes; the next line
  reads what the game did.
- **The settle loop has an order:** deliver the outbox, run what handlers asked meanwhile, resume the
  cursor only if the conversation is still open, then tell the machine where the cursor stopped. A
  `Close()` from a command lands before the next node changes anything.
- **A stop of the active state's kind restarts it** (two menus or two waits in a row), because an
  entry whose state is active holds it. `DialogueState.Takes()` does it once for every state.
- **The input grace swallows the press** that opened the dialogue (handled, does nothing), so it
  does not reach the world and open it again.
- **A `Resume` before its await is latched** for that await, in that conversation.
- **A `$` value is read when its line starts**, with the line's choices: the line does not change
  while it is typed (the rune count would no longer hold), and a loaded line keeps the value it was
  said with. Each `$` name is checked against the registered sources when the dialogue opens.
- **Loading retells:** it ends the open conversation (`restored`) and replays the events a passive
  view needs to rebuild.
- **The view decides nothing:** the continue mark follows the machine's `shown`, the visible
  characters follow the model, clicks become requests.

## Patterns

### 1. Opening a conversation from the game

```csharp
// A door that asks Cargo to open the store. The level wires a DialogueListener for "open_door".
public partial class StoreDoor : Area3D
{
    [Export] public DialogueController Dialogue { get; set; }
    [Export] public DialogueResource Conversation { get; set; }

    public void Talk(int scrap)
    {
        Dialogue.SetGameVariable("scrap", scrap);       // read in conditions and {scrap}
        Dialogue.StartDialogue(Conversation);
    }

    // Connected to the "open_door" DialogueListener's Triggered(argument) in the editor.
    public void OnOpenDoor(string argument) => Dialogue.Resume("door_open");
}
```

`Resume("door_open")` runs while the command is delivered, before the cursor reaches the
`await: "door_open"` node; the latch keeps it for that node.

### 2. A game state by inheritance

```csharp
// A haggle: `await: "haggle"` enters here; the third press accepts.
public sealed class HaggleState : DialogueState
{
    private int _offers;

    protected override void Entries(StateEntries<DialogueModel> enter) =>
        enter.From(DialogueIds.Open)
            .On<StopReached>((m, e) => e.Kind == StopKind.Await && m.AwaitName == "haggle")
            .Priority(DialogueIds.Extensions + 5).Because("haggle");

    public override void Enter(in TransitionRecord t) => _offers = 0;

    protected override Next OnAdvance()
    {
        if (++_offers == 3)
            ContinueAfterWait();
        return Stay;
    }

    protected override bool Takes(StopKind kind) => kind == StopKind.Await;
}

public sealed class ShopFlow : DialogueFlow
{
    public ShopFlow(DialogueModel model) : base(model) { }

    protected override void Extend(StateMachine<DialogueModel> machine) =>
        machine.Add("haggling", new HaggleState(), parent: DialogueIds.Open);
}
```

The state gets the grace and the same-kind restart from `DialogueState`. A controller uses it by
overriding `CreateFlow(model)`. Priorities 50-89 are for game states; `Describe()` must show no
ties.

### 3. Changing the look

`view.ApplyStyle(GD.Load<DialogueStyle>("res://data/styles/parchment.tres"))` swaps colours,
sizes, panel, portrait side, choice look, the text and name fonts (`TextFont`, `NameFont`; bold and
italics are variations of the text font), the text outline and the line spacing while the
conversation stays where it is. Font sizes are a range: `FitText` picks the largest that fits the
whole line, measured with the same font, outline and spacing.

## Gotchas

- **The next line shows the value from before a command** → the command did not stop the cursor.
  Commands must be a stop: deliver, let the game answer, then resume.
- **A conversation waits forever after a command** → the game resumed the await before the cursor
  reached it. Latch early resumes (`OpenState` does).
- **Two menus or two waits in a row: old buttons stay, or the second wait ends at once** → the
  state was already active and its entry held it. Restart on a stop of the same kind.
- **The key that opened the dialogue also skips its first line, or opens it again** → no input
  grace, or the grace returned `Pass` (unhandled). Return `Stay`.
- **The last letter never shows, or the line keeps typing after it looks complete** → a tag Godot
  counts differently from the core: `[img]` is one character (not its path), `[br]`, `[hr]`,
  `[char]` and the invisible marks are one, `[dropcap]` is none. Before using a tag the table in
  `references/data-and-markup.md` does not list, measure it against `GetTotalCharacterCount()`.
- **A custom effect's tag shows as text and throws the typewriter off** → the effect is not in the
  view's `Effects`, so neither the label nor the core knows it. Add it there (it needs a public
  `bbcode` field); the validator warns about such tags.
- **The typewriter runs ahead of or behind the text** → characters were counted in UTF-16 `char`s;
  `RichTextLabel.VisibleCharacters` counts runes without tags (an emoji is one, `[lb]` is one).
- **A loaded save shows an empty box** → loading emitted nothing for the view. Replay the state.
- **Text overflows the box** → a fixed font size. Fit between a minimum and a maximum, measuring
  the whole line with its markup (not the part typed so far), and test every shipped line in every
  style at the box size.
- **A `$value` in a line shows an older value than the HUD** → values are read when the line starts
  and kept while it is typed. Say the new value in the next line.
- **A dialogue is refused in one scene and opens in another (`reads '$player.Health', which no
  registered machine or object has`)** → each controller validates `$` names against its own sources.
  Register the machine (`Values.Add`) before `StartDialogue`, for instance in the actor's `_Ready`.
- **`FitText` returns the same height for every size** → setting `Text` to the same string does
  not reparse; clear it first.
- **An exported node path to the controller's `StateMachine` is null** → paths resolve when the
  scene is instantiated, before the controller's `_Ready` creates the node. Put the node in the
  scene (the controller uses it) and build the flow in `_EnterTree`.
- **`case LineCompleted:` does not compile in the controller (CS0079)** → it names the event that
  `[Signal] LineCompleted` generates. Write `case global::Dialogue.LineCompleted:`.
- **A test that types for 12 s times out after 10** → with `--fixed-fps` the runner's timeout is game
  time (600 frames). Pass `--timeout` for long runs.

## References

- Read `references/architecture.md` for the state table and entries, the settle loop, the events,
  extension by inheritance, and save and load.
- Read `references/data-and-markup.md` for the JSON fields, expressions, markup, `$` values from the
  game's machines, validation and translation.
- Read `references/testing.md` for the explorer and its invariants, the engine tests, the view
  oracle, and the mutation list.
- `assets/` is the component, its tests and sample data; copy it as in the workflow.

## Related skills

- `godot-csharp-state-machines`: the machine template this component composes.
- `dialogue-systems`: graph design, Ink and Yarn, localization IDs.
- `visual-novel`: routes, backlog, skip-read and save-anywhere in a whole VN.
- `godot-csharp-headless-testing`: the engine test runner.
- `game-ui-ux`: readable text boxes and choice layouts.

## Version notes

Last verified 2026-12-27 on Godot 4.8-stable .NET, .NET SDK 10.0.405, xUnit 2.9.3:
`tests/test_csharp_dialogue.py` builds the assets into a project and runs the unit suite (explorer
included), the engine tests and this skill's examples. In the test project the component came from,
it also passed about 1.6 M explored sequences (`FSM_EXPLORE=full`), 20 min of bot play with a
per-frame view oracle, and 25 mutations, all caught.

- `RichTextLabel.VisibleCharacters`, `GetTotalCharacterCount()` and `GetParsedText()` agreed with the
  core's rune count on BBCode, emoji with skin tones, `[lb]`, unknown tags and combining marks.
- Changing only `bold_font_size` did not change the measured height of a `[b]` run with the default
  theme on 4.8; `FitText` measures the real markup and sets all five sizes either way.
