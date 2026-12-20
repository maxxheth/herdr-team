import json
import unittest

import test_hc_team as fixtures


def result(response):
    return json.dumps(
        {"event": "result", "result": {"status": "SUCCESS", "response": response}}
    )


class PlannerErrors(unittest.TestCase):
    def setUp(self):
        self.cli = fixtures.Test()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)

    def assert_stopped(self, reason, raw, code=0):
        rc, output = self.cli.launch("--auto", "test", AGY_RAW=raw, AGY_EXIT=str(code))
        self.assertNotEqual(rc, 0)
        self.assertIn("Planner " + reason, output)
        self.assertNotIn("PRIVATE", output)
        self.assertNotIn("implement-", output)
        self.assertNotIn("probe-", output)
        self.assertEqual((self.cli.root / "a").read_text(), "original")

    def test_provider_failure(self):
        self.assert_stopped(
            "provider failure",
            '{"event":"user","message":"fix permission denied"}\n'
            '{"event":"error","message":"quota exceeded"}',
        )
        self.assert_stopped("provider failure", "PRIVATE", 7)
        self.assert_stopped("provider failure", '{"event":"error","message":"PRIVATE"}')

    def test_empty(self):
        self.assert_stopped("empty response", "")
        self.assert_stopped("empty response", result("   "))

    def test_malformed(self):
        for raw in ("PRIVATE", result("PRIVATE"), result('["PRIVATE"]')):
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

    def test_permission_event_overrides_valid_plan(self):
        plan = dict(
            scope="small", lead="codex", tasks=["test"], probes=[], independent=False
        )
        for event in (
            {"event": "permission_denied", "message": "PRIVATE"},
            {"event": "tool_result", "result": {"status": "PERMISSION_REQUIRED"}},
        ):
            with self.subTest(event=event):
                self.assert_stopped(
                    "permission denied",
                    json.dumps(event) + "\n" + result(json.dumps(plan)),
                )

    def test_stderr_denial_overrides_valid_plan(self):
        agy = self.cli.home / "agy"
        agy.write_text(
            fixtures.FAKE.replace(
                'if "AGY_RAW" in os.environ:',
                'print("Permission denied PRIVATE", file=sys.stderr)\n    if "AGY_RAW" in os.environ:',
            )
        )
        rc, output = self.cli.launch("--auto", "test")
        self.assertNotEqual(rc, 0)
        self.assertIn("Planner permission denied", output)
        self.assertNotIn("PRIVATE", output)
        self.assertNotIn("implement-", output)

    def test_quoted_denial_is_not_a_permission_event(self):
        agy = self.cli.home / "agy"
        agy.write_text(
            fixtures.FAKE.replace(
                'print(json.dumps(dict(event="init")))',
                'print(json.dumps(dict(event="user", message="permission denied")))',
            )
        )
        rc, output = self.cli.launch("--auto", "test")
        self.assertEqual(rc, 0, output)
        self.assertIn("implement-", output)
