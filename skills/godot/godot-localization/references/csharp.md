# godot-localization in C# (Godot 4.8 .NET)

Every GDScript example from `SKILL.md` in C#, under the same headings. CSV and `.po` files,
their registration in `project.godot` and auto-translated Controls are the same in a C#
project. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot
4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the
last compiled assembly.

Contents: reading keys · 2. language setting · 3. text built in code · 4. pseudolocalization
· the translation check · C# gotchas

## 1. A CSV with plurals and contexts (4.6+): reading it from C#

Inside any `Node` (or other `GodotObject`) method:

```csharp
string coins = TrN("COIN", "COINS", count).Replace("{n}", count.ToString());
string close = Tr("CLOSE", "Door");                 // the second argument is the context
```

Outside a `GodotObject`, call `TranslationServer.Translate("KEY")` and
`TranslationServer.TranslatePlural("COIN", "COINS", count)`.

## 2. A language setting that persists

```csharp
using System;
using Godot;

// Language.cs, an autoload named Language.
public partial class Language : Node
{
    private const string Settings = "user://settings.cfg";

    public override void _Ready()
    {
        var config = new ConfigFile();
        if (config.Load(Settings) == Error.Ok && config.HasSectionKey("game", "locale"))
            TranslationServer.SetLocale(config.GetValue("game", "locale").AsString());
        // Otherwise Godot keeps the OS locale it picked at startup.
    }

    public void Choose(string locale)
    {
        TranslationServer.SetLocale(locale);        // auto-translated Controls update at once
        var config = new ConfigFile();
        config.Load(Settings);                      // keep the file's other settings
        config.SetValue("game", "locale", locale);
        config.Save(Settings);
    }

    public string[] Options()
    {
        string[] locales = TranslationServer.GetLoadedLocales();
        Array.Sort(locales, StringComparer.Ordinal);  // code-point order, as GDScript's sort()
        return locales;
    }
}
```

## 3. Text built in code that follows the language

```csharp
using Godot;

// CoinLabel.cs
public partial class CoinLabel : Label
{
    private int _coins;

    public override void _Ready()
    {
        AutoTranslateMode = AutoTranslateModeEnum.Disabled;  // the text below is already translated
        Refresh();
    }

    public void SetCoins(int value)
    {
        _coins = value;
        Refresh();
    }

    public override void _Notification(int what)
    {
        if (what == NotificationTranslationChanged && IsNodeReady())
            Refresh();
    }

    // C# has no String.format(dictionary): replace each named placeholder.
    private void Refresh() => Text = TrN("COIN", "COINS", _coins).Replace("{n}", _coins.ToString());
}
```

## 4. Pseudolocalization while playtesting

```csharp
public override void _UnhandledInput(InputEvent @event)
{
    if (OS.IsDebugBuild() && @event is InputEventKey { Pressed: true, Keycode: Key.F9 })
        TranslationServer.PseudolocalizationEnabled = !TranslationServer.PseudolocalizationEnabled;
}
```

## The translation check

`assets/check_translations.gd` stays GDScript and runs in a C# project after `dotnet build`.
In `.cs` files it reads literal keys in `Tr("KEY")`, `Tr("KEY", "Context")`, `TrN(...)`,
`Atr(...)`, `AtrN(...)` and `TranslationServer.Translate(...)`. Keys built at runtime
(`Tr($"ITEM_{id}")`) are not seen, as in GDScript.

## C# gotchas

- **`FormatException` from `string.Format(Tr("SCORE_LINE"), score)`** → .NET placeholders are
  numbered (`{0}`), and the translations use named ones (`{score}`). Keep the named
  placeholders the check compares and fill them with `.Replace("{score}", ...)`.
- **Decimals show `1,5` while the game is in English (or `1.5` in Spanish)** →
  `ToString()` and `$"{value}"` use the OS culture (`CultureInfo.CurrentCulture`, from
  `LANG`), not `TranslationServer.GetLocale()`. Format with `CultureInfo.InvariantCulture`,
  then `TranslationServer.FormatNumber(text, TranslationServer.GetLocale())` for display.
- **`switch (what) { case NotificationTranslationChanged: ... }` does not compile (CS0266)**
  → notification constants are `long` and `what` is `int`. Compare with `==`, or cast the
  constant: `case (int)NotificationTranslationChanged:`.
- **`Tr` does not exist (CS0103) in a plain C# class** → `Tr()` and `TrN()` are
  `GodotObject` methods. Use `TranslationServer.Translate()` and `TranslatePlural()` there.
