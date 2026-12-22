import json
import tempfile
import unittest
from unittest.mock import patch

import hc_probe as probe
import hc_team as team
import test_hc_team as fixtures


class Investigation(unittest.TestCase):
    def setUp(self):
        self.cli = fixtures.Test()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)
        self.root = self.cli.root

    def test_session_permissions(self):
        for role, kwargs in (
            ("claude", {"planning": True}),
            ("sonnet", {"investigating": True}),
        ):
            args = team.command(role, "medium", False, **kwargs)
            self.assertIn("--disable-slash-commands", args)
            self.assertIn("--strict-mcp-config", args)
            self.assertEqual(args[args.index("--tools") + 1], "")
            with self.assertRaises(RuntimeError):
                team.command(role, "medium", True, **kwargs)

    def test_snapshot_in_fake_auto(self):
        folder = self.root / "plugin"
        folder.mkdir()
        f = folder / "grading.php"
        f.write_text("original")
        self.cli.git("add", "plugin")
        f.write_text("new working source")
        before = (self.root / ".git/index").read_bytes()
        rc, output = self.cli.launch("--auto", "inspect grading")
        self.assertEqual(rc, 0, output)
        (run,) = self.cli.home.glob("hc-team-*")
        snapshot = run / "source-probe-0" / "source.json"
        data = json.loads(snapshot.read_text())
        self.assertIn(snapshot.read_text(), (run / "probe-0" / "prompt").read_text())
        self.assertEqual(data["staged"], ["plugin/grading.php"])
        self.assertEqual(len(data["recent_commits"]), 1)
        self.assertEqual(data["excerpts"][0]["source"], "new working source")
        self.assertTrue(data["excerpts"][0]["bytes_differ_from_index"])
        self.assertEqual(before, (self.root / ".git/index").read_bytes())
        self.assertEqual(f.read_text(), "new working source")

    def test_exclusions_and_bounds(self):
        outside = self.cli.home / "outside"
        outside.mkdir()
        (outside / "leak.py").write_text("PRIVATE")
        (self.root / "dir").mkdir()
        for name in (
            "dir/leak.py",
            "linked.py",
            "hard.py",
            "config.php",
            "secrets.py",
            ".hidden.py",
            "ignored.bin",
        ):
            (self.root / name).write_text("PRIVATE")
        (self.root / "unsafe.js").write_text('api_key = "PRIVATE"')
        for i, value in enumerate(
            ("Bearer PRIVATE", "db://user:PRIVATE@host", 'token = "PRIVATE"')
        ):
            (self.root / f"auth{i}.py").write_text(value)
            self.assertRegex(value, probe.SENSITIVE)
        for i in range(30):
            (self.root / f"source{i}.py").write_text("x" * 5000)
        self.cli.git("add", ".")
        (self.root / "untracked.js").write_text("PRIVATE")
        (self.root / "dir").rename(self.root / "original")
        (self.root / "dir").symlink_to(outside)
        (self.root / "linked.py").unlink()
        (self.root / "linked.py").symlink_to(outside / "leak.py")
        (self.root / "hard.py").unlink()
        (self.root / "hard.py").hardlink_to(outside / "leak.py")
        target = self.cli.home / "snapshot"
        with self.assertRaisesRegex(RuntimeError, "input too large"):
            probe.prepare_probe(self.root, target, "source29", 500)
        data = (target / "source.json").read_text()
        self.assertNotIn("PRIVATE", data)
        self.assertLessEqual(len(data), probe.MAX_CONTEXT)
        self.assertEqual(json.loads(data)["excerpts"][0]["path"], "source29.py")

    def test_plain_project_snapshot(self):
        root = self.cli.home / "plain"
        root.mkdir()
        (root / "src").mkdir()
        (root / "src/main.php").write_text("project code")
        (root / ".hidden.py").write_text("PRIVATE")
        (root / "other").symlink_to(self.root)
        (self.root / "outside.py").write_text("PRIVATE")
        with patch("hc_probe.metadata", side_effect=AssertionError):
            context = probe.snapshot(root, "main")
        self.assertFalse(context["tracked_only"])
        self.assertEqual(context["partial_paths"], ["src/main.php"])
        self.assertEqual(context["excerpts"][0]["source"], "project code")

    def test_broken_index_cannot_silently_become_empty_context(self):
        (self.root / ".git/index").write_bytes(b"broken")
        with self.assertRaisesRegex(RuntimeError, "^Probe context unavailable$"):
            probe.prepare_probe(self.root, self.cli.home / "snapshot", "inspect", 4096)

    def test_context_failure_stops_before_provider(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("hc_team.tempfile.mkdtemp", return_value=tmp),
            patch("hc_probe.snapshot", side_effect=OSError("PRIVATE")),
            patch("hc_team.launch") as launch,
        ):
            with self.assertRaisesRegex(RuntimeError, "^Probe context unavailable$"):
                team.Team(self.root, "task").job(
                    "probe-0", "sonnet", "medium", "inspect"
                )
            launch.assert_not_called()

    def test_successful_transcript_can_quote_denial(self):
        folder = self.cli.home / "probe-2"
        folder.mkdir()
        (folder / "log").write_text("user: investigate permission denied")
        (folder / "answer").write_text('{"verdict":"pass","summary":"ok"}')
        self.assertEqual(
            team.investigation_response(folder, "test", 0)["verdict"], "pass"
        )
