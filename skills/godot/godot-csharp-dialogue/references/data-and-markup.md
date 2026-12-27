# Conversations: JSON, expressions, markup, validation, translation

Contents: a conversation · nodes · expressions · text markup · validation · translation · in code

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
`== != < <= > >=`, `and or not`, parentheses. `and` binds tighter than `or`. Story variables come
first, then the game's (read-only). An unknown name or comparing a text with a number ends the
conversation with `error` (`Model.LastError` says why); the validator catches most of them first.

In text, `{expression}` is replaced by its value (`3`, not `3.0`); `{{` and `}}` are literal braces.

## Text markup

- Godot's BBCode passes through and does not count as visible text.
- `[lb]` and `[rb]` are one bracket each. An unknown tag such as `[stray]` is text, as Godot shows it.
- `[pause=0.4]` waits 0.4 s at that point; `[speed=0.5]…[/speed]` types at half speed.
- `DialogueTuning.SentencePause` and `CommaPause` add pauses after punctuation inside a line.
- Visible length is counted in runes, as `RichTextLabel.VisibleCharacters` counts: an emoji is one
  (two UTF-16 `char`s), a skin tone another, a combining mark another.

## Validation

`GraphValidator.Validate(graph, options)` returns errors and warnings. With no options it checks the
shape: the start, targets, exactly one exit, `wait`/`await` with `next`, empty choice lists,
duplicate choice ids, expressions and markup, unreachable nodes (warning), branches without a
default (warning) and silent cycles (nodes that jump to each other without a line, a choice or a
wait). With `ValidationOptions` it also checks story and game variable names, writes to game
variables, commands and speakers. `DialogueController` validates each dialogue the first time it
opens and refuses one with errors, printing them with `GD.PushError`.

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
