"""End-to-end tests for interactive-drama's check_beat_graph.py (fixtures built in a temporary folder)."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/genres/interactive-drama"
CHECK = SKILL / "scripts/check_beat_graph.py"
EXAMPLE = SKILL / "assets/night_ferry.beats.json"


def run(*args):
    done = subprocess.run([sys.executable, str(CHECK), *map(str, args)], capture_output=True, encoding="utf-8",
                          timeout=120)
    return done.returncode, done.stdout + done.stderr


def story(beats, vars_=None, endings=None, start="a"):
    data = {"story": "fixture", "version": 1, "start": start, "vars": vars_ or {}, "beats": beats}
    if endings is not None:
        data["endings"] = endings
    return data


def end(name):
    return {"lines": [], "ending": name}


class CheckBeatGraphTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)

    def write(self, data, name="story.beats.json"):
        path = self.folder / name
        path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2), encoding="utf-8")
        return path

    def check_json(self, data, *args):
        code, out = run(self.write(data), "--json", *args)
        return code, json.loads(out)

    def codes(self, report, severity):
        return sorted(issue["code"] for issue in report[severity])

    def test_the_example_story_passes_and_lists_its_routes(self):
        code, out = run(EXAMPLE)
        self.assertEqual(code, 0, out)
        self.assertIn("Summary: 0 errors, 0 warnings, 4 notes in 1 files checked", out)
        self.assertIn("ending 'dawn_together': 28 route(s); shortest: radio:truth > dock:leave > boathouse:guess > "
                      "jump:success", out)
        self.assertIn("ending 'found_alone': 24 route(s); shortest: radio:lie > dock:rope > dock:prints > dock:leave "
                      "> boathouse:deduce > jump:success", out)
        self.assertIn("ending 'lost_at_sea': 116 route(s)", out)
        self.assertIn("9/9 beats and 3/3 endings reached across 230 states", out)
        code, out = run(EXAMPLE, "--json", "--strict")
        report = json.loads(out)
        self.assertEqual(code, 0, out)
        self.assertEqual((report["tool"], report["schema"], report["error_count"], report["warning_count"]),
                         ("check_beat_graph", 1, 0, 0))
        self.assertEqual(report["coverage"][0]["routes"], {"dawn_together": 28, "found_alone": 24, "lost_at_sea": 116})
        self.assertFalse(report["truncated"])

    def test_the_skill_md_example_passes(self):
        block = re.findall(r"```json\n(.*?)```", (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.S)[0]
        code, out = run(self.write(block))
        self.assertEqual(code, 0, out)
        self.assertIn("Summary: 0 errors, 0 warnings, 3 notes in 1 files checked", out)
        self.assertIn("ending 'together': 1 route(s); shortest: radio:truth", out)

    def test_a_choice_menu_with_nothing_on_offer_is_stuck(self):
        code, report = self.check_json(story({
            "a": {"choices": [{"id": "go", "to": "b"}, {"id": "stay", "to": "c"}]},
            "b": {"choices": [{"id": "open", "to": "done", "if": [["key", "==", True]]}]},
            "c": {"choices": [{"id": "take", "to": "b", "set": {"key": True}}]},
            "done": end("done")}, {"key": False}))
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report, "errors"), ["stuck"])
        self.assertIn("'b' is a dead end here: no choice is offered (route: a:go)", report["errors"][0]["message"])
        self.assertEqual(report["errors"][0]["line"], 21)

    def test_a_gated_timer_default_is_stuck(self):
        code, report = self.check_json(story({
            "a": {"timer": 5, "default": "wait", "choices": [
                {"id": "wait", "to": "done", "if": [["calm", "==", True]]}, {"id": "run", "to": "done"}]},
            "done": end("done")}, {"calm": False}))
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report, "errors"), ["stuck"])
        self.assertIn("timer of 'a' runs out but its default 'wait' is not offered", report["errors"][0]["message"])
        self.assertEqual(self.codes(report, "warnings"), ["dead-choice", "unwritten-var"])

    def test_schema_targets_and_variables_are_errors(self):
        code, report = self.check_json(story({
            "a": {"next": "b", "ending": "x"},
            "b": {"choices": [{"id": "go", "to": "nowhere"}, {"id": "go", "to": "e"}]},
            "c": {"timer": 3, "default": "later", "choices": [{"id": "now", "to": "e", "add": {"mood": 1}}]},
            "d": {"qte": {"success": {"to": "e"}}},
            "e": {"branch": [{"id": "x", "to": "e2", "if": [["trust", ">", True]]}, {"id": "y", "to": "e2",
                                                                                     "set": {"trust": "high"}}]},
            "e2": end("end")}, {"trust": 0}))
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report, "errors"), ["missing-target", "schema", "schema", "schema", "schema",
                                                        "schema", "schema", "undeclared-var"])
        messages = " | ".join(issue["message"] for issue in report["errors"])
        self.assertIn("beat 'a' needs exactly one of", messages)
        self.assertIn("goes to 'nowhere', which is not a beat", messages)
        self.assertIn("unique in its beat (got 'go')", messages)
        self.assertIn("its 'default' 'later' is not one of its choices", messages)
        self.assertIn("a QTE needs both a 'success' and a 'fail' edge", messages)
        self.assertIn("uses 'mood', which is not in 'vars'", messages)

    def test_unreached_ending_dead_choice_and_unreachable_beat(self):
        code, report = self.check_json(story({
            "a": {"choices": [{"id": "help", "to": "b", "add": {"trust": 1}}, {"id": "ignore", "to": "b"}]},
            "b": {"choices": [{"id": "hug", "to": "best", "if": [["trust", ">=", 5]]}, {"id": "leave", "to": "plain"}]},
            "best": end("best"), "plain": end("plain"),
            "cut_scene": {"next": "plain"}}, {"trust": 0}, ["best", "plain", "secret"]))
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report, "errors"), ["ending-unreached", "ending-unreached"])
        self.assertEqual(self.codes(report, "warnings"), ["dead-choice", "unreachable-beat", "unreachable-beat"])
        self.assertIn("choice 'hug' is never offered", " ".join(i["message"] for i in report["warnings"]))

    def test_warnings_fail_only_with_strict(self):
        data = story({"a": {"next": "b"}, "b": end("b"), "orphan": {"next": "b"}})
        code, out = run(self.write(data))
        self.assertEqual(code, 0, out)
        self.assertIn("WARNING story.beats.json:", out)
        self.assertIn("beat 'orphan' is never reached", out)
        code, out = run(self.write(data), "--strict")
        self.assertEqual(code, 1, out)

    def test_a_loop_with_no_way_out(self):
        code, report = self.check_json(story({
            "a": {"choices": [{"id": "in", "to": "room"}, {"id": "out", "to": "done"}]},
            "room": {"choices": [{"id": "wait", "to": "room"}, {"id": "door", "to": "done", "if": [["open", "==", True]]}]},
            "done": end("done")}, {"open": False}))
        self.assertEqual(code, 1)
        self.assertEqual(self.codes(report, "errors"), ["no-way-out"])
        self.assertIn("1 state(s) can never reach an ending, e.g. at 'room' (route: a:in)", report["errors"][0]["message"])

    def test_an_unguarded_counter_hits_the_state_limit(self):
        data = story({"a": {"choices": [{"id": "dig", "to": "a", "add": {"depth": 1}}, {"id": "stop", "to": "b"}]},
                      "b": {"branch": [{"id": "deep", "to": "c", "if": [["depth", ">", 3]]}, {"id": "shallow", "to": "c"}]},
                      "c": end("c")}, {"depth": 0})
        code, report = self.check_json(data, "--max-states", "50")
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(report, "warnings"), ["state-limit"])
        self.assertTrue(report["coverage"][0]["state_limit_hit"])
        self.assertEqual(self.check_json(data, "--max-states", "50", "--strict")[0], 1)

    def test_unread_flags_and_a_qte_failure_that_changes_nothing(self):
        code, report = self.check_json(story({
            "a": {"choices": [{"id": "lie", "to": "q", "set": {"lied": True}}, {"id": "truth", "to": "q"}]},
            "q": {"qte": {"action": "ui_accept", "window": 1, "success": {"to": "z"}, "fail": {"to": "z"}}},
            "z": end("z")}, {"lied": False}))
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(report, "warnings"), ["qte-no-consequence", "unread-var"])

    def test_a_loop_that_changes_nothing_has_unbounded_routes(self):
        code, out = run(self.write(story({
            "a": {"choices": [{"id": "look", "to": "a"}, {"id": "go", "to": "b"}]}, "b": end("b")})))
        self.assertEqual(code, 0, out)
        self.assertIn("ending 'b': unbounded routes (a loop changes nothing); shortest: a:go", out)

    def test_folders_bad_json_and_limits(self):
        self.write(story({"a": end("a")}), "one.beats.json")
        (self.folder / "chapter").mkdir()
        self.write('{"start": "a",\n "beats": {},\n}', "chapter/two.beats.json")
        self.write("not a story", "notes.json")
        code, out = run(self.folder, "--json")
        report = json.loads(out)
        self.assertEqual(code, 1, out)
        self.assertEqual(report["files_checked"], 2)
        self.assertEqual([(i["code"], i["file"], i["line"]) for i in report["errors"]],
                         [("json", "chapter/two.beats.json", 3)])
        code, out = run(self.folder, "--max-issues", "1")
        self.assertIn("... and 2 more", out)
        self.assertIn("Summary: 1 errors, 0 warnings, 2 notes in 2 files checked", out)
        self.assertEqual(run(self.folder / "missing.beats.json")[0], 2)
        empty = self.folder / "empty"
        empty.mkdir()
        self.assertEqual(run(empty)[0], 2)
        code, out = run("--help")
        self.assertEqual(code, 0)
        self.assertIn("exit codes: 0 no errors", out)


if __name__ == "__main__":
    unittest.main()
