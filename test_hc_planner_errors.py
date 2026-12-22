import unittest

import test_hc_team as fixtures


class PlannerErrors(unittest.TestCase):
    def setUp(self):
        self.cli = fixtures.Test()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)

    def assert_stopped(self, reason, raw, code=0):
        rc, output = self.cli.launch(
            "--auto", "test", PLAN_RAW=raw, PLAN_EXIT=str(code)
        )
        self.assertNotEqual(rc, 0)
        self.assertIn("Planner " + reason, output)
        self.assertNotIn("PRIVATE", output)
        self.assertNotIn("implement-", output)
        self.assertNotIn("probe-", output)
        self.assertEqual((self.cli.root / "a").read_text(), "original")

    def test_provider_failure(self):
        self.assert_stopped("provider failure", "PRIVATE", 7)
        self.assert_stopped("provider failure", "PRIVATE", 1)

    def test_empty(self):
        self.assert_stopped("empty response", "")
        self.assert_stopped("empty response", "   ")

    def test_malformed(self):
        for raw in ("PRIVATE", '["PRIVATE"]'):
            with self.subTest(raw=raw):
                self.assert_stopped("malformed response", raw)

    def test_permission_failure(self):
        self.assert_stopped("permission denied", "Permission denied PRIVATE", 1)
        self.assert_stopped(
            "permission denied",
            '"command" permission for PRIVATE in headless mode was auto-denied.',
            1,
        )

        self.assert_stopped(
            "permission denied", 'a tool required the "command" permission PRIVATE', 1
        )

    def test_stderr_denial_overrides_valid_plan(self):
        claude = self.cli.home / "claude"
        claude.write_text(
            fixtures.FAKE.replace(
                'if "PLAN_RAW" in os.environ:',
                'print("Permission denied PRIVATE", file=sys.stderr)\n    if "PLAN_RAW" in os.environ:',
            )
        )
        rc, output = self.cli.launch("--auto", "test")
        self.assertNotEqual(rc, 0)
        self.assertIn("Planner permission denied", output)
        self.assertNotIn("PRIVATE", output)
        self.assertNotIn("implement-", output)

    def test_quoted_denial(self):
        rc, output = self.cli.launch("--auto", "permission denied")
        self.assertEqual(rc, 0, output)
        self.assertIn("implement-", output)
