# Headless check of a Godot 4.6+ project's translations: every registered locale has every
# message, placeholders match across languages, tr() keys in scripts (Tr() and TrN() in C#) and
# key-like texts in scenes exist, and imported CSV files are registered. Reads CSV sources (an
# imported CSV without plural or context columns becomes an OptimizedTranslation, which keeps no
# key list) and .po/.mo files.
#
# Import first, so each CSV has its .translation files, then run from the project folder:
#   godot --headless --path . --import
#   godot --headless --path . --script /abs/path/to/check_translations.gd
# Add "-- --strict" to fail on warnings too.
# Exit code 0 means no problems and 1 means problems were found (listed on stderr).
extends SceneTree

const KEY_LIKE := "^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$"
const PLACEHOLDER := "%(?:\\d+\\$)?[-+ 0#]*\\d*(?:\\.\\d+)?[sdifxXcov]|\\{[A-Za-z0-9_]*\\}"
const SCENE_TEXT := "^(?:text|tooltip_text|placeholder_text|title) = \"(.*)\"$"
const DELIMITERS := [",", ";", "\t"]

var problems := PackedStringArray()
var warnings := PackedStringArray()
var messages := {}  # "context\u0004key" or "key" -> where it was found
var plurals := {}  # message id -> plural source text, for tr_n() lookups
var key_re := RegEx.create_from_string(KEY_LIKE)
var placeholder_re := RegEx.create_from_string(PLACEHOLDER)


func _initialize() -> void:
	var strict := OS.get_cmdline_user_args().has("--strict")
	var registered: PackedStringArray = ProjectSettings.get_setting(
			"internationalization/locale/translations", PackedStringArray())
	var by_locale := {}  # locale -> Array[Translation]
	for path in registered:
		if not ResourceLoader.exists(path):
			problems.append("%s is registered but missing; for a CSV, run godot --headless --import"
					% path + " first")
			continue
		var translation := load(path) as Translation
		if translation == null:
			problems.append("%s is registered but is not a Translation" % path)
			continue
		by_locale.get_or_add(translation.locale, []).append(translation)
		if path.get_extension() in ["po", "mo"]:
			for id in translation.get_message_list():
				messages[id] = path

	var files := _project_files("res://")
	for path in files:
		if path.get_extension() == "csv":
			_read_csv(path, registered)
	if by_locale.is_empty():
		problems.append("no translations are registered (Project Settings > Localization >"
				+ " Translations)")

	var fallback: String = ProjectSettings.get_setting("internationalization/locale/fallback", "en")
	var base := fallback if by_locale.has(fallback) else ""
	for id in messages:
		var parts: PackedStringArray = id.split(char(4))
		var key := parts[-1]
		var context := parts[0] if parts.size() > 1 else ""
		var base_text := _lookup(by_locale.get(base, []), id, key, context)
		if base_text == "" and key_re.search(key) == null:
			base_text = key  # gettext style: the source text is the key
		for locale in by_locale:
			var text := _lookup(by_locale[locale], id, key, context)
			var label := key if context == "" else "%s (context %s)" % [key, context]
			if text == "":
				problems.append("%s has no %s translation (from %s); players see the fallback"
						% [label, locale, messages[id]] + " text instead")
			elif base_text != "" and _placeholders(text) != _placeholders(base_text):
				problems.append("%s: the %s text uses %s but the source uses %s" % [
						label, locale, _placeholders(text), _placeholders(base_text)])

	var code_keys := 0
	var call_re := RegEx.create_from_string(
			"\\b(?:a?tr|Tr|Atr|TranslationServer\\.[tT]ranslate)\\(\\s*\"((?:[^\"\\\\]|\\\\.)*)\""
			+ "(?:\\s*,\\s*&?\"((?:[^\"\\\\]|\\\\.)*)\")?\\s*\\)")
	var plural_re := RegEx.create_from_string(
			"\\b(?:a?tr_n|TrN|AtrN)\\(\\s*\"((?:[^\"\\\\]|\\\\.)*)\"\\s*,\\s*\"(?:[^\"\\\\]|\\\\.)*\"\\s*,"
			+ "[^,()]*(?:\\([^()]*\\))?[^,()]*(?:,\\s*&?\"((?:[^\"\\\\]|\\\\.)*)\")?\\s*\\)")
	var scene_re := RegEx.create_from_string(SCENE_TEXT)
	for path in files:
		var ext := path.get_extension()
		if ext not in ["gd", "cs", "tscn"]:
			continue
		var lines := FileAccess.get_file_as_string(path).split("\n")
		for i in lines.size():
			var found: Array[RegExMatch] = []
			if ext != "tscn":
				found.append_array(call_re.search_all(lines[i]))
				found.append_array(plural_re.search_all(lines[i]))
			else:
				var m := scene_re.search(lines[i].strip_edges())
				if m and key_re.search(m.get_string(1)):
					found.append(m)
			for m in found:
				var key := m.get_string(1).c_unescape()
				var context := m.get_string(2).c_unescape() if m.get_group_count() > 1 else ""
				var id := key if context == "" else context + char(4) + key
				code_keys += 1
				if not messages.has(id):
					var what := "the text \"%s\"" % key if ext == "tscn" else "%s(\"%s\")" % [
							"Tr" if ext == "cs" else "tr", key]
					problems.append("%s:%d: %s has no translation in any registered file%s" % [
							path, i + 1, what, " (context %s)" % context if context else ""])

	var keyed := messages.keys().any(func(id: String) -> bool:
			return key_re.search(id.split(char(4))[-1]) != null)
	if keyed and not by_locale.has(fallback):
		warnings.append("the fallback locale '%s' has no translation, so players whose language is"
				% fallback + " missing see raw keys; register one or change"
				+ " internationalization/locale/fallback")
	var test_locale: String = ProjectSettings.get_setting("internationalization/locale/test", "")
	if test_locale != "":
		warnings.append("internationalization/locale/test is '%s'; it also applies to exported"
				% test_locale + " builds, so clear it before shipping")

	for problem in problems:
		push_error(problem)
	for warning in warnings:
		print("WARNING: ", warning)
	print("translation problems: %d, warnings: %d (locales: %s, messages: %d, keys used: %d)" % [
			problems.size(), warnings.size(), ", ".join(PackedStringArray(by_locale.keys())),
			messages.size(), code_keys])
	quit(1 if problems.size() > 0 or (strict and warnings.size() > 0) else 0)


func _lookup(translations: Array, id: String, key: String, context: String) -> String:
	for translation: Translation in translations:
		var text := String(translation.get_message(key, context))
		if text == "" and plurals.has(id):
			text = translation.get_plural_message(key, plurals[id], 1, context)
		if text != "":
			return text
	return ""


func _placeholders(text: String) -> Array:
	var found := placeholder_re.search_all(text.replace("%%", "")).map(
			func(m: RegExMatch) -> String: return m.get_string())
	found.sort()
	return found


# Adds a translation CSV's keys to `messages` and checks that its outputs are registered.
func _read_csv(path: String, registered: PackedStringArray) -> void:
	var import := ConfigFile.new()
	if import.load(path + ".import") != OK or import.get_value("remap", "importer", "") \
			!= "csv_translation":
		return
	var outputs: Array = import.get_value("deps", "dest_files", [])
	if outputs.is_empty():
		problems.append("%s produced no translations: check its delimiter (Import dock) and"
				% path + " that the first row lists locales")
		return
	var unregistered := outputs.filter(func(p: String) -> bool: return not registered.has(p))
	if unregistered.size() == outputs.size():
		warnings.append("%s is imported but none of its translations are registered, so the game"
				% path + " never uses it")
		return
	elif not unregistered.is_empty():
		warnings.append("%s: %s not registered" % [path, ", ".join(PackedStringArray(unregistered))])
	var delimiter: String = DELIMITERS[clampi(import.get_value("params", "delimiter", 0), 0, 2)]
	var file := FileAccess.open(path, FileAccess.READ)
	var header := file.get_csv_line(delimiter)
	var plural_col := header.find("?plural")
	var context_col := header.find("?context")
	var row := 1
	while not file.eof_reached():
		var line := file.get_csv_line(delimiter)
		row += 1
		var key := line[0].strip_edges() if line.size() > 0 else ""
		if key == "" or key.begins_with("?"):
			continue  # extra plural forms, ?pluralrule rows and blank lines
		var context := line[context_col] if context_col > 0 and context_col < line.size() else ""
		var id := key if context == "" else context + char(4) + key
		messages[id] = "%s:%d" % [path, row]
		if plural_col > 0 and plural_col < line.size() and line[plural_col] != "":
			plurals[id] = line[plural_col]


func _project_files(dir: String) -> PackedStringArray:
	var out := PackedStringArray()
	if FileAccess.file_exists(dir.path_join(".gdignore")):
		return out
	for file in DirAccess.get_files_at(dir):
		out.append(dir.path_join(file))
	for sub in DirAccess.get_directories_at(dir):
		if not sub.begins_with("."):
			out.append_array(_project_files(dir.path_join(sub)))
	return out
