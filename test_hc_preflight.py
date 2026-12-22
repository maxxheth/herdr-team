import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import hc_council
import hc_issues
import hc_parallel
import hc_preflight
import hc_team
import parallel_provider


class Readiness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report = dict(core="ready", core_state="read_only", issue_state="writable")
        self.start(patch.dict(os.environ, HOME=temp.name))
        self.start(patch.object(hc_issues, "_queue", return_value=self.root / "queue"))
        self.default = self.start(
            patch("hc_health.default_environment", return_value=True)
        )
        self.probe = self.start(patch("hc_health.probe", return_value=self.report))
        self.run = self.start(patch("subprocess.run"))
        self.run.return_value.returncode = 0
        self.which = self.start(patch("shutil.which", return_value="/test/hc"))

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def test_reuses_existing_without_start(self):
        hc_preflight.check_ready("council")
        self.probe.assert_called_once_with()
        self.run.assert_not_called()
        self.assertFalse((self.root / ".local").exists())

    def test_denied_before_fanout(self):
        self.report.update(core="permission_denied", issue_state="read_only")
        with patch("hc_council.pool") as pool, patch("hc_council.launch") as launch:
            with self.assertRaisesRegex(hc_preflight.Blocked, "socket access denied"):
                hc_council.convene(self.root, "plan", "private question", [])
            pool.assert_not_called()
            launch.assert_not_called()
        self.run.assert_not_called()
        log = hc_issues._state() / "issues.md"
        self.assertEqual(log.read_text().count("HC-CORE-RO-001"), 1)
        self.assertNotIn("private question", log.read_text())

    def test_provider_missing_and_issue_access(self):
        with patch("hc_council.pool") as pool:
            self.which.side_effect = lambda name: None if name == "claude" else "/test"
            with self.assertRaisesRegex(hc_preflight.Blocked, "claude"):
                hc_council.convene(self.root, "plan", "private question", [])
            self.which.side_effect = None
            self.report["issue_state"] = "read_only"
            with self.assertRaisesRegex(hc_preflight.Blocked, "incident log"):
                hc_council.convene(self.root, "plan", "private question", [])
            pool.assert_not_called()
            self.run.assert_not_called()

    def test_lock_failure_before_team(self):
        self.report.update(issue_state="read_only")
        args = SimpleNamespace(
            status=False, lead=None, swarm=None, auto="x", review=False, max_case=None
        )
        with (
            patch("hc_team.Team") as team,
            self.assertRaisesRegex(SystemExit, "lock directory"),
        ):
            hc_team.main(args, self.root)
        team.assert_not_called()
        self.run.assert_not_called()

    def test_interrupted_parallel_team_preflight(self):
        self.report.update(core="timeout")
        with patch("hc_team.Team") as team:
            outcome = parallel_provider.team_turn(self.root, self.root, "private")
        self.assertEqual(outcome["status"], "unavailable")
        self.assertIn("timeout", outcome["summary"])
        team.assert_not_called()
        self.run.assert_not_called()

    def test_no_parallel_core_start(self):
        self.report.update(core="missing", core_state="writable")
        with self.assertRaisesRegex(
            hc_preflight.Blocked, "outside the Parallel worker"
        ):
            hc_preflight.check_ready("parallel")
        self.run.assert_not_called()
        self.default.return_value = False
        with self.assertRaisesRegex(hc_preflight.Blocked, "custom Core endpoint"):
            hc_preflight.check_ready("parallel")
        self.run.assert_not_called()

    def test_parallel_state_access(self):
        with (
            patch("hc_parallel.cli", return_value=SimpleNamespace(dry_run=False)),
            patch("hc_parallel.os.umask"),
            patch("hc_parallel.setup", side_effect=PermissionError(13, "denied")),
            self.assertRaisesRegex(hc_preflight.Blocked, "coordination state"),
        ):
            hc_parallel.main()
        self.probe.assert_not_called()
        self.run.assert_not_called()

    def test_cold_start_once(self):
        self.report.update(core="missing", core_state="writable")
        hc_preflight.check_ready("team")
        self.run.assert_called_once()
        self.assertEqual(
            self.run.call_args.args[0], ["hc", "server", "status", "--json"]
        )
        self.run.reset_mock()
        self.report.update(core="refused", core_state="read_only")
        with self.assertRaisesRegex(hc_preflight.Blocked, "startup state"):
            hc_preflight.check_ready("team")
        self.run.assert_not_called()

    def test_custom_endpoint_follows_cli(self):
        self.default.return_value = False
        self.run.side_effect = subprocess.TimeoutExpired("hc", 12)
        with self.assertRaisesRegex(
            hc_preflight.Blocked, "startup or connection failed"
        ):
            hc_preflight.check_ready("team")
        self.probe.assert_not_called()
        self.run.assert_called_once()

    def test_recovery_even_if_socket_denied(self):
        self.report.update(core="permission_denied")
        self.assertIsNotNone(hc_issues.fallback("0" * 16, "team", "state_denied"))
        with self.assertRaises(hc_preflight.Blocked):
            hc_preflight.check_ready("council")
        self.assertIn("0" * 16, (hc_issues._state() / "issues.md").read_text())
        self.run.assert_not_called()

    def test_fallback_and_replay(self):
        self.which.return_value = None
        with patch("hc_issues.record_failure", return_value=False):
            with self.assertRaisesRegex(
                hc_preflight.Blocked, "Private recovery records"
            ):
                hc_preflight.check_ready("team")
        self.which.return_value = "/test/hc"
        hc_preflight.check_ready("team")
        data = (hc_issues._state() / "issues.md").read_text()
        self.assertIn("HC-TOOLS-001", data)
        self.assertIn("HC-LOG-RO-001", data)


class Stdio(unittest.TestCase):
    script = Path(__file__).with_name("hc_health_mcp.py").resolve()

    def invoke(self, data):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-S", self.script],
            input=data,
            capture_output=True,
            timeout=5,
            check=False,
        )

    def test_health_only(self):
        # Do not send a valid probe to a live endpoint from the test suite.
        requests = [
            {"method": "tools/list", "id": 0},
            {
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
                "id": 1,
            },
            {"method": "notifications/initialized"},
            {"method": "tools/list", "id": 2},
            {"method": "tools/call", "params": {"name": "herdr_team"}, "id": 3},
            {
                "method": "tools/call",
                "params": {
                    "name": "herdr_health",
                    "arguments": {"path": "/tmp/private"},
                },
                "id": 4,
            },
            {"method": "tools/call", "params": {"name": "herdr_health"}},
            {"method": "ping", "id": 5},
        ]
        lines = [json.dumps({"jsonrpc": "2.0", **req}) for req in requests]
        proc = self.invoke(("\n".join(lines) + "\n").encode())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        messages = [json.loads(s) for s in proc.stdout.splitlines()]
        self.assertEqual([m["id"] for m in messages], list(range(6)))
        tools = messages[2]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["herdr_health"])
        self.assertFalse(tools[0]["inputSchema"]["additionalProperties"])
        for i in (0, 3, 4):
            self.assertIn("error", messages[i])
        self.assertNotIn(b"/tmp/private", proc.stdout)

    def test_mock_success(self):
        import hc_health_mcp

        session = hc_health_mcp.Session()
        session.phase = "ready"
        report = dict(core="ready", core_state="writable", issue_state="writable")
        with patch("hc_health_mcp.probe", return_value=report) as probe:
            result = session.dispatch(
                "tools/call", {"name": "herdr_health", "arguments": {}}
            )["result"]
        self.assertEqual(result["structuredContent"], report)
        self.assertEqual(json.loads(result["content"][0]["text"]), report)
        probe.assert_called_once_with()

    def test_malformed_and_oversize(self):
        self.assertEqual(
            json.loads(self.invoke(b"{bad\n").stdout)["error"]["code"], -32700
        )
        self.assertNotEqual(self.invoke(b"x" * 65536 + b"\n").returncode, 0)
