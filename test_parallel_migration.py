import unittest

from parallel_engine import DEFAULT, validate_provider_config, validate_saved_plan


class ParallelMigrationTests(unittest.TestCase):
    def test_retired_limit_requires_refresh_even_if_disabled(self):
        self.assertEqual(DEFAULT["limits"], {"codex": 3, "claude": 1})
        validate_provider_config(DEFAULT)
        with self.assertRaisesRegex(ValueError, "limits.agy"):
            validate_provider_config({"limits": {**DEFAULT["limits"], "agy": 0}})

    def test_retired_pins_cannot_fall_back(self):
        for key in ("provider", "assigned", "review", "preferred"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "agy"):
                validate_saved_plan({"provider": "auto", key: "agy"})

    def test_legacy_teams_require_new_approval(self):
        for key in ("provider", "assigned"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "roster"):
                validate_saved_plan({key: "team"})
        validate_saved_plan({"provider": "team", "team_version": 2})
        validate_saved_plan({"provider": "auto", "assigned": "claude"})
