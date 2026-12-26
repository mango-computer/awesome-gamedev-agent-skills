"""godot-csharp-bug-patterns: every test in the catalog passes on the Fixed code and fails on the Bad code.

Each catalog section holds three C# blocks in order: Bad, Fixed, Test. Both projects below build the
same tests; one against every Fixed block, one against every Bad block. The second run proves each
test can fail and that its FAIL line names the broken case.
"""
import re

from tests.csharp_harness import DotnetExampleCase, csharp_snippet

CATALOG = "skills/godot/godot-csharp-bug-patterns/references/catalog.md"
BAD, FIXED, TEST = 0, 1, 2

# (heading, file for the code under test, file for its test, test methods it declares)
SECTIONS = [
    ("## 1. Values outside their range", "FireRate.cs", "tests/FireRateTests.cs",
     ["FireRateTests.IntervalHoldsOverTheWholeDomain"]),
    ("## 2. Saves in the middle of a beat", "Campaign.cs", "tests/CampaignTests.cs",
     ["CampaignTests.EveryAutosaveReloadsIntoTheSameWorld"]),
    ("## 3. Events a state drops", "GameFlowMachine.cs", "tests/GameFlowTests.cs",
     ["GameFlowTests.EveryStateAnswersEveryEvent"]),
    ("## 4. Delayed work that outlives its context", "Mortar.cs", "tests/MortarTests.cs",
     ["MortarTests.NoBlastWhilePaused", "MortarTests.NoBlastAfterTheOwnerIsFreed"]),
    ("## 5. Retry that leaves an encounter locked", "Arena.cs", "tests/ArenaTests.cs",
     ["ArenaTests.RetryCanAlwaysFinishTheFight"]),
    ("## 6. One-shot rewards and dead actors", "Interactions.cs", "tests/InteractionTests.cs",
     ["InteractionTests.OneShotRewardsAreIdempotent", "InteractionTests.DeadPlayersDoNotInteract"]),
    ("## 7. Content the interpreter skips", "Conversation.cs", "tests/ConversationCoverageTests.cs",
     ["ConversationCoverageTests.EveryAuthoredLineIsShown"]),
    ("## 8. Engine defaults that are not neutral", "Bindings.cs", "tests/InputBindingTests.cs",
     ["InputBindingTests.EveryPadTriggersTheAction"]),
    ("## 9. What _Ready sees", "SpawnFlash.cs", "tests/SpawnOrderTests.cs",
     ["SpawnOrderTests.ReadySeesTheSpawnPosition"]),
]
TESTS = [name for *_, names in SECTIONS for name in names]


def project(variant):
    files = {}
    for heading, code, test, _ in SECTIONS:
        files[code] = csharp_snippet(CATALOG, heading, variant)
        files[test] = csharp_snippet(CATALOG, heading, TEST)
    return files


class BugPatternCatalog(DotnetExampleCase):
    def test_fixed_code_passes_every_test(self):
        self.run_csharp(project(FIXED), expect_passed=len(TESTS))

    def test_bad_code_fails_every_test(self):
        with self.dotnet_project(project(BAD)) as built:
            code, log = built.godot("--script", "res://tests/GodotTestRunner.cs")
        self.assertEqual(code, 1, log)
        self.assertIn(f"Results: 0 passed, {len(TESTS)} failed", log, log)
        for name in TESTS:
            self.assertRegex(log, rf"FAIL {re.escape(name)}: \S", f"{name} did not fail on the Bad code:\n{log}")
