"""Provider retirement across interactive, managed and persisted jobs."""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import hc_team as team
import test_hc_team as fixtures
from parallel_engine import budget, reserve, DEFAULT, validate_provider_config


class Retirement(unittest.TestCase):
    def setUp(self):
        self.cli = fixtures.Test()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)
        self.trap = self.cli.home / "agy"
        self.trap.write_text('#!/bin/sh\ntouch "$HOME/unexpected"\nexit 1\n')
        self.trap.chmod(0o700)
        self.addCleanup(
            lambda: self.assertFalse((self.cli.home / "unexpected").exists())
        )

    def test_ignored_terminal(self):
        (self.cli.home / "hc").write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
with (Path.home() / "events").open("a") as stream:
    print(json.dumps(sys.argv[1:]),file=stream)
if sys.argv[1]=="ls":
    print(json.dumps([dict(address=p,cwd=os.getcwd(),argv=[p]) for p in ["agy","codex","claude"]]))
""")
        for args in ((), ("--send", "test"), ("--team", "test"), ("--read",)):
            rc, out = self.cli.launch(*args)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("agy", out)
        calls = [
            json.loads(line)
            for line in (self.cli.home / "events").read_text().splitlines()
        ]
        self.assertFalse(any("agy" in cmd for cmd in calls))
        self.assertEqual(sum(cmd[0] == "send" for cmd in calls), 4)
        self.assertEqual(sum(cmd[0] == "read" for cmd in calls), 2)

    def test_managed_routes(self):
        for args in (
            ("--auto", "work"),
            ("--lead", "claude", "work"),
            ("--review",),
            (fixtures.COUNCIL, "plan", "work"),
        ):
            rc, out = self.cli.launch(*args)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("gemini", out)

    def test_scope_limits_and_no_lost_probes(self):
        for scope in team.SCOPES:
            instance = team.Team.__new__(team.Team)
            instance.root = instance.run = self.cli.home
            instance.task = "example"

            def job(name, *args):
                if name == "plan":
                    return dict(
                        scope=scope,
                        lead="codex",
                        tasks=["work"],
                        independent=False,
                        probes=["investigate"] * 8,
                    )
                return "pass", "ok"

            with (
                patch.object(instance, "job", job),
                patch.object(team, "pool", wraps=team.pool) as pool,
            ):
                evidence = instance.plan(None, False)[3]
            self.assertEqual(
                [e["name"] for e in evidence], [f"probe-{i}" for i in range(8)]
            )
            for call in pool.call_args_list:
                roles = [role for i, role in call.args[0]]
                for role in set(roles):
                    self.assertLessEqual(roles.count(role), 3)

    def test_disagreement_and_missing_review(self):
        self.cli.git("status", "--short")
        (self.cli.root / "a").write_text("edited")
        instance = team.Team.__new__(team.Team)
        instance.root = instance.run = self.cli.root
        for results in ([("pass", "clear"), ("fail", "defect")], [("pass", "clear")]):
            with (
                patch.object(instance, "reviews", return_value=results),
                patch.object(instance, "implement") as writer,
            ):
                with self.assertRaises(RuntimeError):
                    instance.execute(SimpleNamespace(review=True))
                writer.assert_not_called()

    def test_legacy_config_and_reservations(self):
        for key, value in (
            ("reserve", {"agy": 1}),
            ("providers", ["codex", "agy"]),
            ("affinity", {"project": "agy"}),
        ):
            with self.assertRaisesRegex(ValueError, key):
                validate_provider_config(DEFAULT | {key: value})
        self.assertEqual(budget({}, "team", DEFAULT), {"codex": 3, "claude": 3})
        self.assertIn(
            "agy", reserve(None, None, {"config": DEFAULT}, {"assigned": "agy"}, [], {})
        )
