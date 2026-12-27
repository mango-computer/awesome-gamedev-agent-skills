# Conversations: JSON, expressions, markup, machine values, validation, translation

Contents: a conversation · nodes · expressions · text markup · values from the game's machines ·
validation · translation · in code

## A conversation

```json
{
  "start": "shop",
  "nodes": {
    "shop": { "speaker": "cargo", "mood": "happy", "line": "You have {scrap}.[pause=0.3] What can I get you?",
      "choices": [
        { "id": "buy", "text": "Upgrade ({cost})", "if": "scrap >= cost", "to": "bought", "do": ["buy:10"] },
        { "id": "door", "text": "Open the warehouse", "to": "door", "do": ["open_door:warehouse"] },
        { "text": "Bye", "to": "bye", "set": { "trust": "trust + 1" } } ] },
    "bought": { "speaker": "cargo", "line": "You have {scrap} left.", "next": "shop" },
    "door": { "await": "door_open", "next": "shop" },
    "bye": { "speaker": "cargo", "line": "Come back!", "end": true }
  }
}
```

`DialogueJson.Parse(json, id)` reads it with comments and trailing commas and rejects unknown
fields (a typo such as `"chocies"` is an error, not an ignored field).

## Nodes

| Field | Meaning |
|---|---|
| `speaker`, `mood`, `line` | A line to type; `mood` picks the speaker's portrait |
| `set` | Assignments to story variables; each value is an expression (a JSON `true` or `3` is stored as the expression `"true"`, `"3"`); all values are computed before any is stored |
| `do` | Commands `"name:argument"`; the game answers them before the conversation goes on |
| `next` | The next node |
| `choices` | `{ id, text, if, to, set, do }`; without `id`, a choice is its position (`"0"`, `"1"`); only choices whose `if` holds are offered |
| `branch` | `[{ if, to }, …]`: the first that holds; the last, without `if`, is the default |
| `wait` | Seconds to wait, then `next` |
| `await` | A name the game resumes with `Resume(name)`, then `next` |
| `end` | Ends after the line (or at once) |

A node has exactly one of `next`, `choices`, `branch`, `end`. A node without a line, choices, wait or
await is silent: the cursor passes through it.

## Expressions

Numbers (doubles), texts in `'…'` or `"…"`, `true`/`false`, variables, `+` and `-` (`+` joins texts),
`== != < <= > >=`, `and or not`, parentheses, and the inline conditional `c ? a : b` (lowest
precedence, right-associative, only the chosen branch is evaluated). `and` binds tighter than `or`.
Story variables come
first, then the game's (read-only). An unknown name or comparing a text with a number ends the
conversation with `error` (`Model.LastError` says why); the validator catches most of them first.

In text, `{expression}` is replaced by its value (`3`, not `3.0`); `{{` and `}}` are literal braces.
A plural is a conditional: `"I trust you {trust} {trust == 1 ? 'time' : 'times'} more."`.

## Text markup

- Godot's BBCode passes through. The typewriter drives `RichTextLabel.VisibleCharacters`, so the
  core counts exactly what Godot 4.8 counts (each row measured against `GetTotalCharacterCount()`;
  the engine tests keep checking it):

  | Tag | Counts |
  |---|---|
  | Formatting (`[b]`, `[color]`, `[font_size]`, `[wave]`, `[p]`, `[table]`…) | nothing |
  | `[img…]path[/img]` | one (the image; the path is not text); unclosed, the rest of the line is the path |
  | `[br]`, `[hr]` | one |
  | `[char=2665]` | one (that character; an invalid code shows `�` and Godot logs an error) |
  | `[lrm]`, `[rlm]`, `[zwj]`, `[zwnj]`, `[wj]`, `[shy]` and the other direction marks | one (invisible) |
  | `[/ul]`, `[/ol]` | a line break, unless the text already ends with one |
  | `[dropcap]…[/dropcap]` | nothing (the letter is always shown) |

- `LineText.Counted` holds those characters (punctuation pauses use it); `LineText.Plain` is the
  readable text for the backlog (no image paths, with the drop cap).
- `[lb]` and `[rb]` are one bracket each. An unknown tag such as `[stray]` is text, as Godot shows it,
  and the validator warns about it.
- Custom effects: a `RichTextEffect` marked `[Tool]` with a public `bbcode` field (as
  `assets/view/GhostEffect.cs`, `[ghost]…[/ghost]`). Add it to the view's `Effects`: the view installs
  it in its text and measurer and registers the tag on the controller, so the core treats it as
  markup and the validator stays quiet.
- `[pause=0.4]` waits 0.4 s at that point; `[speed=0.5]…[/speed]` types at half speed.
- `DialogueTuning.SentencePause` and `CommaPause` add pauses after punctuation inside a line.
- Visible length is counted in runes, as `RichTextLabel.VisibleCharacters` counts: an emoji is one
  (two UTF-16 `char`s), a skin tone another, a combining mark another.

## Values from the game's machines

A `$name` in a line, in an `{expression}` or in an `if` reads a value of one of the game's state
machines, or of any object, through its getter. Register each source on the controller's `Values`
under a name, from code, or list it in the controller's `ValueSources` in the editor (a
`StateMachineNode`, or any node for its properties):

```csharp
public sealed class Lamp
{
    public float Charge { get; set; } = 0.75f;
}

public sealed class OnState : State<Lamp>
{
    public int Watts { get; set; } = 40;
}

public static class LampValues
{
    public static StateMachine<Lamp> Register(MachineValues values)
    {
        var lamp = new Lamp();
        var machine = new StateMachine<Lamp>("lamp", lamp);
        machine.Add("on", new OnState(), initial: true);
        machine.Start();
        values.Add("lamp", machine, lamp);          // dialogueController.Values in a scene
        return machine;
    }
}
```

```json
{ "start": "a", "nodes": {
  "a": { "speaker": "chispa", "line": "The lamp is $lamp.state at $lamp.Charge, using $lamp.on.Watts W.", "next": "b" },
  "b": { "branch": [ { "if": "$lamp.on and $lamp.Charge < 0.2", "to": "low" }, { "to": "bye" } ] },
  "low": { "speaker": "chispa", "line": "Charge it, it is at $lamp.Charge.", "end": true },
  "bye": { "speaker": "chispa", "line": "Bye!", "end": true } } }
```

| Name | Value |
|---|---|
| `$m.state`, `$m.path`, `$m.time` | The leaf state, the active path, the seconds in that state |
| `$m.on` | `true` while the state `on` is active |
| `$m.on.Watts` | The getter of the state `on` (active or not) |
| `$m.Charge` | The getter of the context given when the machine was registered |
| `$m.Arm.Grip` | Each further dot reads into the value |

- On a machine, built-in names come first, then state ids, then the context. On any other object,
  `$n.Property` is its getter. A source registered with an empty name is the default: `$Charge`.
- Values are read-only (a `set` to a `$` name is a validation error) and are read when the line
  starts, together with its choices: a line does not change while it is typed, and a loaded line keeps
  the value it was said with.
- Enums read as their names (`$m.Mode == 'Turbo'`); numbers print like other numbers (`0.75`, `3`).
- `$$` is a literal `$`; a `$` not followed by a letter (`$5`) is text; a name stops before a dot
  that ends a sentence.
- The controller registers its own machine as `$dialogue` (`$dialogue.NodeId`).
- A getter that throws, or a null halfway along a name, ends the conversation with `error` and the
  reason, as an unknown variable does.

## Validation

`GraphValidator.Validate(graph, options)` returns errors and warnings. With no options it checks the
shape: the start, targets, exactly one exit, `wait`/`await` with `next`, empty choice lists,
duplicate choice ids, expressions and markup, unreachable nodes (warning), branches without a
default (warning) and silent cycles (nodes that jump to each other without a line, a choice or a
wait). With `ValidationOptions` it also checks story and game variable names, writes to game
variables, commands and speakers, tags that will show as text and invalid `[char=…]` codes
(warnings), and each `$` name against the registered sources
(`MachineValues = values.Knows`: the objects as they are now, and the declared type where a value is
null). `DialogueController` validates each dialogue the first time it opens and refuses one with
errors, printing them with `GD.PushError`.

## Translation

`ITranslator.Translate(key, source)` runs before interpolation. Keys are `graph:node` for a line and
`graph:node:choiceId` for a choice text. `DictionaryTranslator` takes a dictionary; a Godot project
can wrap `TranslationServer`.

## In code

```csharp
DialogueGraph graph = new GraphBuilder("demo", "hello")
    .Node("hello", n => n.Says("chispa", "Hello, {name}.").Mood("happy").Next("question"))
    .Node("question", n => n.Says("chispa", "Coming along?")
        .Choice("Yes", "go", @if: "trust > 0", set: new() { ["trust"] = "trust + 1" }, @do: new[] { "door:open" })
        .Choice("No", "stay"))
    .Node("go", n => n.Says("chispa", "Let's go!").End())
    .Node("stay", n => n.Wait(1.0).Next("hello"))
    .Build();
```
