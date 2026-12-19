---
name: godot-localization
description: >
  Godot 4 localization: tr() and tr_n() keys in CSV files (plural and context columns since 4.6)
  or gettext .po files, TranslationServer language switching, auto-translated Controls,
  pseudolocalization, font fallbacks for CJK and right-to-left layout, with a headless check for
  missing keys and placeholders. Use for translating a Godot game, a language menu, raw keys or
  English left on screen, or text that overflows or shows boxes in other languages. Not for
  branching dialogue (`dialogue-systems`), UI layout and sizing (`game-ui-ux`) or Control
  widgets (`godot-ui-control`).
---

# Godot localization (4.x)

Ship a game in several languages: every string goes through a translation, the player can switch
language at runtime, and a check proves no key is missing. Targets **Godot 4.8**; CSV plural and
context columns need **4.6+**. Read the `[internationalization]` section of `project.godot` and
list the `.csv`, `.po` and `.translation` files first.

## When to use

- Externalizing strings, adding a language, or building a language menu.
- Keys like `MENU_PLAY` or English text showing in a translated build.
- Plurals ("1 coin / 3 coins"), word order in sentences with numbers or names.
- Text that overflows in long languages, boxes instead of Chinese, Japanese or Arabic letters,
  or right-to-left layout.

**Not this skill:** dialogue trees and their string IDs are `dialogue-systems` (it hands the IDs
to `tr()`); making containers grow with longer text is `game-ui-ux` and `godot-ui-control`.

## Workflow

1. **Inspect.** Note how text reaches the screen: Control `text` set in scenes (translated
   automatically when it equals a key) or strings built in code. Grep scripts for literal
   strings shown to players.
2. **Pick a format.**

   | Format | Key | Best for |
   |---|---|---|
   | CSV (Pattern 1) | `MENU_PLAY` style keys, one column per locale | Small and medium games, spreadsheets, one file for all languages |
   | gettext `.po` | The source text itself (`msgid`) | Translator tools, comments for translators, per-language files |

   For `.po`, generate the template in **Project Settings > Localization > Template
   Generation** (scenes and scripts you add there are scanned for `tr()`, `tr_n()`, `atr()`
   and Control texts), then create one `.po` per language from it.
3. **Externalize strings.** Scenes: put the key in `text`. Code: `tr("KEY")`, plurals with
   `tr_n()`, and named placeholders filled after translation:
   `tr("SCORE_LINE").format({"score": score})`. Set `auto_translate_mode` to Disabled on
   Controls that show player input, names or other data.
4. **Register the files** in **Project Settings > Localization > Translations**: for a CSV,
   the `.translation` files the importer writes next to it (`text.en.translation`,
   `text.es.translation`); `.po` and `.mo` files directly. An imported CSV is not used until
   its outputs are registered.
5. **Switch languages** with `TranslationServer.set_locale()` and save the choice (Pattern 2).
   At startup Godot uses the OS locale. Try a language without changing the OS with
   `godot --path . --language es`.
6. **Fonts and scripts.** Check that the game's fonts cover each language. Give the main font
   fallbacks (font import dock > Advanced Import Settings > Fallbacks) or bundle a font per
   script; web builds have no system fonts to fall back on. Turn on
   `internationalization/locale/include_text_server_data` (about 4 MB) when shipping Thai,
   Khmer, Lao, Burmese, Chinese or Japanese, so lines break between words.
7. **Check it.** Import, then run the bundled check from the project (path relative to this
   skill):
   ```bash
   godot --headless --path <project> --import
   godot --headless --path <project> --script <skill>/assets/check_translations.gd
   ```
   It exits 1 when a registered locale lacks a message, a translation's placeholders differ
   from the source, a `tr()`/`tr_n()`/`atr()` literal or a key-like scene text (`MENU_PLAY`)
   has no translation, or a registered file is missing. It warns about imported CSVs that are
   not registered, a fallback locale with no translation and a leftover
   `internationalization/locale/test`; `-- --strict` fails on those too. A pass prints
   `translation problems: 0`. Then play once with pseudolocalization on (Pattern 4) to find
   clipped text, and once in Arabic or Hebrew if you ship a right-to-left language.

## Patterns

### 1. A CSV with plurals and contexts (4.6+)

```text
keys,?plural,?context,en,es
MENU_PLAY,,,Play,Jugar
SCORE_LINE,,,"Score: {score}","Puntos: {score}"
COIN,COINS,,{n} coin,{n} moneda
,,,{n} coins,{n} monedas
CLOSE,,Door,Close,Cerrar
CLOSE,,Distance,Near,Cerca
```

The row after `COIN` holds its further plural forms, so its first column stays empty. Read them
with `tr_n("COIN", "COINS", count)`, and a context with `tr("CLOSE", "Door")` or a Control's
`translation_context`. Columns whose header starts with `_` are ignored, which suits translator
notes. Save as UTF-8.
After import, register the outputs in `project.godot`:

```ini
[internationalization]
locale/translations=PackedStringArray("res://i18n/text.en.translation", "res://i18n/text.es.translation")
```

### 2. A language setting that persists

```gdscript
# language.gd, an autoload named Language.
extends Node

const SETTINGS := "user://settings.cfg"


func _ready() -> void:
	var config := ConfigFile.new()
	if config.load(SETTINGS) == OK and config.has_section_key("game", "locale"):
		TranslationServer.set_locale(config.get_value("game", "locale"))
	# Otherwise Godot keeps the OS locale it picked at startup.


func choose(locale: String) -> void:
	TranslationServer.set_locale(locale)  # auto-translated Controls update at once
	var config := ConfigFile.new()
	config.load(SETTINGS)  # keep the file's other settings
	config.set_value("game", "locale", locale)
	config.save(SETTINGS)


func options() -> Array[String]:
	var out: Array[String] = []
	for locale in TranslationServer.get_loaded_locales():
		out.append(locale)
	out.sort()
	return out
```

`TranslationServer.get_locale_name(locale)` gives English names ("Spanish"); a menu usually shows
each language in its own words, so keep those names untranslated in the menu itself.

### 3. Text built in code that follows the language

```gdscript
# coin_label.gd
extends Label

var coins := 0


func _ready() -> void:
	auto_translate_mode = AUTO_TRANSLATE_MODE_DISABLED  # the text below is already translated
	_refresh()


func set_coins(value: int) -> void:
	coins = value
	_refresh()


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED and is_node_ready():
		_refresh()


func _refresh() -> void:
	text = tr_n("COIN", "COINS", coins).format({"n": coins})
```

`NOTIFICATION_TRANSLATION_CHANGED` reaches every node when the locale changes, and also when the
node enters the tree, before `_ready()`; hence the `is_node_ready()` guard.

### 4. Pseudolocalization while playtesting

```gdscript
func _unhandled_input(event: InputEvent) -> void:
	if OS.is_debug_build() and event is InputEventKey and event.pressed \
			and event.keycode == KEY_F9:
		TranslationServer.pseudolocalization_enabled = not TranslationServer.pseudolocalization_enabled
```

Translated text then shows as `[Ĥéłłô]`, refreshed at once. Raise
`internationalization/pseudolocalization/expansion_ratio` (0.3 = 30% longer) to find labels
that clip; to change such settings while the game runs, set them with
`ProjectSettings.set_setting()` and call `TranslationServer.reload_pseudolocalization()`. Text
that never passes through a translation (auto-translate off and no `tr()`) stays plain, which
also exposes it.

## Gotchas

- **Raw keys on screen.** The translation is not registered, the CSV was edited but not
  reimported (the editor reimports on focus; a command-line build needs `--import`), or the
  player's language is missing and the fallback locale (`internationalization/locale/fallback`,
  default `en`) has no translation either.
- **`CSV file 'res://x.csv' does not contain any translation.`** The file uses `;` or tabs and
  the import's `delimiter` is still Comma. Set it in the Import dock and reimport.
- **An empty cell shows English.** A blank translation is skipped, so the fallback locale's text
  appears without any warning. The bundled check reports it.
- **A player called "Play" sees "Jugar".** Auto-translation also translates player data that
  happens to equal a key. Disable `auto_translate_mode` on those Controls.
- **The label keeps the old language.** It was set from `tr()` once. Refresh it on
  `NOTIFICATION_TRANSLATION_CHANGED` (Pattern 3).
- **A Control shows `{n} coin` or the wrong sense of a word.** A Control cannot choose a plural
  form: with a plural key as its text it shows the first form, placeholder included. Use
  `tr_n()` in code (Pattern 3). For a key with contexts, set the Control's
  `translation_context`.
- **Format errors or numbers in the wrong place.** Placeholders differ between languages, or
  positional `%s` forces English word order. Use named placeholders and keep them identical.
- **Boxes instead of letters** (tofu). The font has no glyphs for that script. Add fallback
  fonts; Godot falls back to system fonts only on desktop and mobile, never on the web.
- **Lines break mid-word in Thai or Japanese in the export only.** Turn on
  `include_text_server_data`; exports leave that data out by default.
- **Everyone gets the same language in the shipped game.** `internationalization/locale/test`
  is set; it applies to exports too.
- **`es_MX` players.** They get the `es` translation; a language with no translation at all falls
  back to the fallback locale.
- **A `.po` line stays in English.** Its `msgstr` is empty or the entry is marked `fuzzy`; Godot
  skips both.
- **A tool reads no keys from a `.translation` file.** A CSV without plural or context columns
  imports as an `OptimizedTranslation`, which stores no source keys and logs
  `OptimizedTranslation does not store the message texts`. Read the CSV instead, as the check
  does.
- **Digits stay Western in Arabic.** `localize_numeral_system` converts digits Controls draw
  themselves (spin boxes, progress bars), not numbers inside text. Use
  `TranslationServer.format_number(str(value), locale)`.

## References

- [references/formats-and-text.md](references/formats-and-text.md): read for the full CSV rules,
  the gettext workflow (template generation, `msgmerge`, `.mo`), locale codes and fallback,
  per-language resources (remaps), fonts, right-to-left and BiDi settings, pseudolocalization
  settings, number formatting, translation contexts on Controls, and translation domains for
  plugins.
- Read [references/csharp.md](references/csharp.md) when the project uses C# (a `.csproj`
  next to `project.godot`): Patterns 2 to 4 in C#, and the C# traps (named placeholders,
  number formatting by OS culture, `Tr()` outside a `GodotObject`).
- [assets/check_translations.gd](assets/check_translations.gd): the headless check used in
  step 7; it also reads `Tr()`/`TrN()` keys in `.cs` files.

## Related skills

- `godot-ui-control`: containers and themes that let translated text grow.
- `game-ui-ux`: layout rules for long languages and readable text.
- `dialogue-systems`: dialogue line IDs, which can be translation keys.
- `godot-export`: export presets; check that translation files are included.
- `save-systems`: where to keep the language setting with other options.

## Version notes

Last verified 2026-12-19 with Godot 4.8-stable: the bundled check, Patterns 2, 3 and 4 and a CSV
like Pattern 1 were run headless; the importer warning, fallback, `.po` and
`OptimizedTranslation` behaviour above were reproduced.

- CSV `?plural`, `?pluralrule` and `?context` columns are new in 4.6
  (https://docs.godotengine.org/en/4.8/tutorials/i18n/localization_using_spreadsheets.html).
  In 4.6 the CSV importer's `compress` option changed from a boolean to Disabled/Auto (default
  Auto), which falls back to a plain `Translation` when a file has plurals or contexts
  (https://docs.godotengine.org/en/4.8/tutorials/migrating/upgrading_to_godot_4.6.html).
- `Control.auto_translate` is deprecated in favour of `Node.auto_translate_mode`;
  `TranslationServer.get_translation_object()` is deprecated in favour of `find_translations()`
  (4.8 class reference).
- The POT tab is named **Template Generation** in 4.8, and there is no command-line flag to
  generate it (https://docs.godotengine.org/en/4.8/tutorials/i18n/localization_using_gettext.html).
- C#: Godot 4.8 .NET with .NET 10; every block in `references/csharp.md` and the check on a
  C# project run in `tests/test_csharp_presentation.py`.
