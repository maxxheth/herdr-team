import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import hc_team as team
import test_hc_team as fixtures


class ProbeErrors(unittest.TestCase):
    def setUp(self):
        self.cli = fixtures.Test()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)

    def run_probes(self, cases):
        fake = fixtures.FAKE.replace(
            'probes=["inspect tests"]', f"probes={list(cases)!r}"
        ).replace(
            'elif "Implement only" in prompt:',
            "\n".join(
                f"elif {key!r} in prompt:\n    {action}"
                for key, action in cases.items()
            )
            + '\nelif "Implement only" in prompt:',
        )
        for executable in ("agy", "claude", "codex"):
            (self.cli.home / executable).write_text(fake)
        rc, output = self.cli.launch("--auto", "test")
        (run,) = self.cli.home.glob("hc-team-*")
        records = json.loads((run / "probes.json").read_text())
        self.assertEqual(
            [r["name"] for r in records], [f"probe-{i}" for i in range(len(cases))]
        )
        self.assertNotIn("PRIVATE", output)
        if rc:
            for record in records:
                if "error" in record:
                    self.assertIn(
                        f"{record['name']} ({record['model']}): {record['error']}",
                        output,
                    )
            self.assertFalse(list(run.glob("implement-*")))
            self.assertNotIn("implement-", output)
            self.assertEqual((self.cli.root / "a").read_text(), "original")
        return rc, output, records, run

    def test_concurrent_denials_keep_mixed_results(self):
        rc, output, records, _ = self.run_probes(
            {
                "check-zero": 'data=dict(verdict="pass",summary="PRIVATE permission denied")',
                "check-one": 'data=dict(verdict="fail",summary="PRIVATE risk")',
                "check-two": 'data=dict(verdict="blocked",summary="PRIVATE reason")',
                "check-three": 'print("command permission was auto-denied PRIVATE",file=sys.stderr); sys.exit(1)',
                "check-four": 'print("PRIVATE"); sys.exit(0)',
                "check-five": "sys.exit(0)",
                "check-six": 'print(json.dumps(dict(event="permission_required",message="PRIVATE"))); data=dict(verdict="pass",summary="ignored")',
                "check-seven": 'print("PRIVATE",file=sys.stderr); sys.exit(9)',
            }
        )
        self.assertNotEqual(rc, 0, output)
        self.assertEqual(
            [r.get("error") for r in records],
            [
                None,
                None,
                "blocked",
                "permission denied",
                "malformed response",
                "empty response",
                "permission denied",
                "provider failure",
            ],
        )
        self.assertEqual(records[0]["verdict"], "pass")
        self.assertEqual(records[1]["verdict"], "fail")
        self.assertEqual(records[1]["summary"], "PRIVATE risk")

    def test_invalid_schema_and_provider_responses(self):
        rc, output, records, _ = self.run_probes(
            {
                "check-empty": "sys.exit(0)",
                "check-verdict": 'data=dict(verdict="PRIVATE",summary="PRIVATE")',
                "check-summary": 'data=dict(verdict="pass",summary="  ")',
                "check-stream": 'print("PRIVATE"); sys.exit(0)',
                "check-timeout": "sys.exit(124)",
            }
        )
        self.assertNotEqual(rc, 0, output)
        self.assertEqual(
            [r.get("error") for r in records],
            ["empty response"] + ["malformed response"] * 3 + ["timeout"],
        )

    def test_nonzero_tool_denial(self):
        rc, output, records, _ = self.run_probes(
            {
                "check-denial": 'print(json.dumps(dict(event="tool_result",result=dict(status="PERMISSION_DENIED")))); sys.exit(1)',
            }
        )
        self.assertNotEqual(rc, 0, output)
        self.assertEqual(records[0]["error"], "permission denied")

    def test_source_quotes_are_not_permission_events(self):
        rc, output, records, _ = self.run_probes(
            {
                "check-read": 'print(json.dumps(dict(event="tool_result",result=dict(status="SUCCESS",content="permission denied")))); data=dict(verdict="pass",summary="ok")',
            }
        )
        self.assertEqual(rc, 0, output)
        self.assertEqual(records[0]["verdict"], "pass")

    def test_negative_finding_is_evidence(self):
        rc, output, records, run = self.run_probes(
            {
                "check-risk": 'data=dict(verdict="fail",summary="PRIVATE risk")',
            }
        )
        self.assertEqual(rc, 0, output)
        self.assertEqual(records[0]["verdict"], "fail")
        self.assertIn(json.dumps(records), (run / "implement-1" / "prompt").read_text())


class ProbeExceptions(unittest.TestCase):
    def test_local_errors_are_aggregated_before_swarm(self):
        errors = [
            RuntimeError("Probe context unavailable"),
            OSError("PRIVATE"),
            TimeoutError("PRIVATE"),
            ValueError("PRIVATE"),
            RuntimeError("Job input too large. Split this task."),
        ]

        def job(name, *args):
            if name == "plan":
                return dict(
                    scope="large",
                    lead="codex",
                    independent=True,
                    tasks=["a", "b"],
                    probes=["test"] * len(errors),
                )
            raise errors[int(name.split("-")[1])]

        with tempfile.TemporaryDirectory() as tmp:
            instance = team.Team.__new__(team.Team)
            instance.root = instance.run = Path(tmp)
            instance.task = "test"
            instance.job = job
            with (
                patch.object(instance, "swarm") as swarm,
                self.assertRaises(RuntimeError) as exc,
            ):
                instance.execute(SimpleNamespace(review=False, lead=None, swarm=True))
            swarm.assert_not_called()
            self.assertNotIn("PRIVATE", str(exc.exception))
            records = json.loads((instance.run / "probes.json").read_text())
            self.assertEqual(
                [record["error"] for record in records],
                [
                    "context unavailable",
                    "launch failure",
                    "timeout",
                    "probe failure",
                    "input too large",
                ],
            )
