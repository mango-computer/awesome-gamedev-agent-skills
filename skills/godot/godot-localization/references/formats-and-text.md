# Translation formats, locales and text rendering (Godot 4.8)

Contents: 1. CSV rules · 2. gettext workflow · 3. Locales and fallback · 4. Per-language
resources · 5. Fonts and scripts · 6. Right-to-left and BiDi · 7. Pseudolocalization settings ·
8. Numbers · 9. Contexts and translation domains

## 1. CSV rules

- UTF-8 (the docs ask for no byte order mark). First row: any header for the key column, then
  one locale code per column (`en`, `es`, `pt_BR`).
- Keys are case-sensitive. Columns whose header starts with `_` are ignored.
- Special columns (4.6+), anywhere after the first: `?plural` holds the plural source text
  for `tr_n()`; `?context` holds the context for `tr(key, context)`. Rows right after a plural
  key hold its further forms, with the first column and the special columns empty. An optional
  `?pluralrule` row sets a locale's rule, for example `nplurals=2; plural=(n >= 2);`.
- Import options (Import dock, or the `[params]` of the `.csv.import` file):
  - `delimiter`: Comma (`0`), Semicolon (`1`) or Tab (`2`). Spreadsheets in many European
    locales export with semicolons.
  - `unescape_translations` (on) turns `\n` in cells into line breaks; `unescape_keys` (off)
    does the same for keys.
  - `compress`: Disabled writes a `Translation`; Auto (default) writes an
    `OptimizedTranslation` (smaller, no key list) unless the file has plurals or contexts.
- Output: one `<name>.<locale>.translation` file per locale next to the CSV. Register these,
  not the CSV. Reimport after every edit (`godot --headless --import` outside the editor).

## 2. gettext workflow

1. **Template:** Project Settings > Localization > Template Generation. Add the scenes and
   scripts to scan, then Generate POT. It collects `tr()`, `tr_n()`, `atr()`, `atr_n()` with
   constant arguments, Control texts (`text`, `tooltip_text`, `placeholder_text`, `title`,
   item texts; not the text of `LineEdit`, `TextEdit` or `CodeEdit`), and follows each node's
   auto-translate mode and `translation_context`. A `# TRANSLATORS:` comment above a line
   becomes a note for translators; `# NO_TRANSLATE` skips a string.
2. **One file per language** with the gettext tools:
   `msginit --no-translator --input=messages.pot --locale=es` creates `es.po`;
   `msgmerge --update --backup=none es.po messages.pot` updates it after a new template.
3. **Plural forms** use `msgid_plural` with `msgstr[0]`, `msgstr[1]`... and the file's
   `Plural-Forms` header; **contexts** use `msgctxt`. The `Language:` header sets the locale.
4. **Register** the `.po` (or a compiled `.mo`: `msgfmt es.po --no-hash -o es.mo`, smaller and
   faster to load) directly; no import step.
5. Entries with an empty `msgstr` or marked `fuzzy` are not used: players see the source text.

## 3. Locales and fallback

- Codes are `language_Script_COUNTRY_VARIANT`: `en`, `en_US`, `zh_Hans_CN`. `set_locale()`
  standardizes the input (`en-US` becomes `en_US`).
- At startup Godot uses the OS locale (`OS.get_locale()`, `OS.get_locale_language()`), unless
  `--language` is passed or `internationalization/locale/test` is set (which also applies to
  exports).
- A regional locale uses the closest translation: `es_MX` gets `es`. A locale with no
  translation at all uses `internationalization/locale/fallback` (default `en`); with no
  fallback translation either, players see the raw keys.
- `TranslationServer.get_loaded_locales()` lists the registered locales;
  `get_locale_name("es")` returns the English name; `compare_locales(a, b)` scores a match from
  0 to 10; `find_translations(locale, exact)` returns the matching `Translation` objects.

## 4. Per-language resources

Project Settings > Localization > Remaps swaps a resource for another per locale: voice lines,
textures with text, localized videos. In `project.godot`:

```ini
[internationalization]
locale/translation_remaps={
"res://audio/intro.ogg": PackedStringArray("res://audio/intro_es.ogg:es", "res://audio/intro_fr.ogg:fr")
}
```

`load()` after `set_locale()` returns the remapped file; nodes that already hold the old
resource keep it until the scene is reloaded or the resource is loaded again. Fonts are not
remapped: use fallbacks.

## 5. Fonts and scripts

- The default project font covers few scripts. Set a project font in
  `gui/theme/custom_font` or a theme, and give it fallbacks: Advanced Import Settings >
  Fallbacks on the font file (`Font.fallbacks` in code).
- Godot also falls back to system fonts on Windows, macOS, Linux, Android and iOS (and
  `SystemFont` resources work there), but not on the web, where every glyph must come from a
  bundled font. Android system font loading can be unreliable, so bundle fonts there too.
- `Font.has_char(code)` tests one character, so a script can scan translations for characters
  a font lacks before players see boxes.
- `internationalization/rendering/text_driver`: the Advanced text server (default) shapes
  complex scripts and right-to-left text; the Fallback server does neither.
- `internationalization/locale/include_text_server_data` adds about 4 MB of line-breaking data
  (dictionaries for Burmese, Chinese, Japanese, Khmer, Lao and Thai) to exports.

## 6. Right-to-left and BiDi

- Switching to a right-to-left locale (`ar`, `fa`, `he`) mirrors Control layout: anchors and
  offsets, horizontal alignment, and the order of children in containers. Node2D/Node3D
  positions and the coordinate system are not mirrored.
- `Control.layout_direction`: `INHERITED` (default), `APPLICATION_LOCALE`, `LTR`, `RTL`,
  `SYSTEM_LOCALE` (`LOCALE` is the deprecated name of `APPLICATION_LOCALE`). The root's value
  comes from `internationalization/rendering/root_node_layout_direction`;
  `force_right_to_left_layout_direction` is for testing only. `is_layout_rtl()` tells the
  current direction.
- Text controls have `text_direction` (`AUTO` follows the first strong character), `language`
  for shaping, and `structured_text_bidi_override` so file paths, URLs and emails keep their
  order inside right-to-left text.
- Pseudolocalization's `fake_bidi` imitates right-to-left text, but it does not replace a real
  check with Arabic or Hebrew text and fonts.

## 7. Pseudolocalization settings

Under `internationalization/pseudolocalization/` (Advanced settings):

| Setting | Default | Effect |
|---|---|---|
| `use_pseudolocalization` | false | Turns it on; read at startup (at runtime use `TranslationServer.pseudolocalization_enabled`) |
| `replace_with_accents` | true | `Hello` becomes `Ĥéłłô`; also shows missing glyphs |
| `double_vowels` | false | Lengthens words |
| `expansion_ratio` | 0.0 | Pads strings; 0.3 = 30% longer |
| `fake_bidi` | false | Imitates right-to-left text |
| `override` | false | Replaces every character with `*` |
| `prefix`, `suffix` | `[`, `]` | Marks where each string starts and ends, exposing clipping |
| `skip_placeholders` | true | Leaves `%s`, `%d` untouched |

After changing settings at runtime, call `TranslationServer.reload_pseudolocalization()`. The
editor itself has `--editor-pseudolocalization`.

## 8. Numbers

- `TranslationServer.format_number("1234.5", "ar")` returns `١٢٣٤٫٥`; `parse_number()` converts
  back; `get_percent_sign(locale)` returns the locale's percent sign.
- `Control.localize_numeral_system` (on by default) converts digits that Controls draw
  themselves, such as `SpinBox` and `ProgressBar` values and list numbers. Digits inside a
  translated string are left as written, so put them through `format_number()` first.

## 9. Contexts and translation domains

- `Control.translation_context` lets an auto-translated Control use a context entry, so two
  buttons with the key `CLOSE` can read "Cerrar" and "Cerca". `tooltip_auto_translate_mode`
  controls the tooltip separately.
- A `TranslationDomain` is a separate set of translations, mainly for editor plugins and
  add-ons that must not clash with the game's keys (`TranslationServer.get_or_add_domain()`,
  `Object.set_translation_domain()`). Names starting with `godot.` are reserved; the game uses
  the main domain.
