import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import parallel_provider as provider

SCRIPT = """
import json, os, sys
from pathlib import Path
args = sys.argv
name = Path(args[0]).name
assert os.environ["HERDR_MANAGED_JOB"] == "1"
assert "private" not in repr(args)
prompt = sys.stdin.read()
if name == "agy":
    assert "--input-format" in args and "-p" not in args
    prompt = json.loads(prompt)["message"]["content"]
assert "private" in prompt
Path("../record").write_text(json.dumps([name, args, prompt]))
if os.getenv("DENIED"):
    print("permission denied", file=sys.stderr)
    sys.exit(1)
answer = os.environ["RESPONSE"]
if name == "codex":
    Path(args[args.index("-o")+1]).write_text(answer)
elif name == "agy":
    print(json.dumps({"event":"result", "result":{"status":"SUCCESS","response":answer}}))
    if os.getenv("EXTRA"):
        print(json.dumps({"event":"error"}))
else:
    print(answer)
"""


class Provider(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.tree = self.home / "repo"
        self.tree.mkdir()
        for name in ("codex", "claude", "agy"):
            program = self.home / name
            program.write_text(f"#!{sys.executable}\n" + SCRIPT)
            program.chmod(0o700)
        self.plan = dict(
            id="x",
            text="private",
            assigned="claude",
            review="agy",
            catalog=[dict(id="y", objective="peer-objective", text="other-secret")],
        )
        env = patch.dict(os.environ, PATH=str(self.home))
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, phase, **fields):
        folder = Path(tempfile.mkdtemp(dir=self.home))
        os.environ["RESPONSE"] = json.dumps(
            dict(status="ok", summary="result") | fields
        )
        return provider.turn(self.plan, phase, self.tree, folder, {})

    def record(self):
        return json.loads((self.home / "record").read_text())

    def test_analysis(self):
        response = self.invoke(
            "analyze", deps=["y"], resources=["db:test"], acceptance="tests"
        )
        self.assertEqual(response["status"], "ok")
        role, args, prompt = self.record()
        self.assertEqual(role, "codex")
        self.assertIn("read-only", args)
        self.assertIn("peer-objective", prompt)
        self.assertNotIn("other-secret", prompt)
        for deps in (["z"], ["x"], "y", [{}], ["y", "y"]):
            self.assertEqual(
                self.invoke("analyze", deps=deps, resources=[], acceptance="tests")[
                    "status"
                ],
                "failed",
            )

    def test_review(self):
        response = self.invoke("review", status="reject", evidence="bad regression")
        self.assertEqual(response["status"], "reject")
        role, args, prompt = self.record()
        self.assertEqual(role, "agy")
        self.assertNotIn("--mode", args)
        self.assertIn("--disable-slash-commands", args)
        settings = json.loads(args[args.index("--settings") + 1])
        self.assertEqual(settings["agentMode"], "")
        self.assertTrue(
            {"mcp(*)", "unsandboxed(*)", "write_file(*)"}
            <= set(settings["permissions"]["deny"])
        )
        self.assertNotIn("peer-objective", prompt)
        with patch.dict(os.environ, EXTRA="1"):
            self.assertEqual(self.invoke("review", evidence="ok")["status"], "failed")

    def test_writer_and_blockers(self):
        self.assertEqual(self.invoke("write", evidence="tests")["status"], "ok")
        role, args, prompt = self.record()
        self.assertEqual(role, "claude")
        self.assertIn("default", args)
        self.assertNotIn("peer-objective", prompt)
        for fields in (
            {},
            {"evidence": False},
            {"summary": " ", "evidence": "ok"},
            {"status": "reject", "evidence": "ok"},
        ):
            self.assertEqual(self.invoke("repair", **fields)["status"], "failed")
        self.assertEqual(self.invoke("write", status="approval")["status"], "approval")
        with patch.dict(os.environ, DENIED="1"):
            self.assertEqual(self.invoke("write")["status"], "permission")
        self.plan["assigned"] = "team"
        self.assertEqual(self.invoke("write")["status"], "unavailable")
        with patch.dict(os.environ, PATH=""):
            self.assertEqual(self.invoke("analyze")["status"], "unavailable")

    def test_shared_isolation_flags(self):
        for role, flags in {
            "codex": (
                "--ignore-user-config",
                "hooks",
                "apps",
                "plugins",
                "multi_agent",
                "multi_agent_v2",
            ),
            "claude": (
                "--safe-mode",
                "--strict-mcp-config",
                "--disable-slash-commands",
            ),
            "agy": ("--settings", "--input-format", "--output-format"),
        }.items():
            args, _ = provider.command(role, "write", {})
            for flag in flags:
                self.assertEqual(args.count(flag), 1)
        args, _ = provider.command("codex", "write", dict(max_agents=2, depth=1))
        self.assertEqual(args[args.index("multi_agent") - 1], "--enable")
        for feature in ("hooks", "apps", "plugins", "multi_agent_v2"):
            self.assertEqual(args[args.index(feature) - 1], "--disable")

    def test_delegation(self):
        config = dict(max_agents=2, depth=1)
        for phase, cfg in (("review", config), ("analyze", config), ("write", {})):
            args, _ = provider.command("codex", phase, cfg)
            self.assertNotIn("--enable", args)
        args, _ = provider.command("codex", "write", config)
        self.assertIn("--enable", args)
        self.assertIn("agents.max_depth=1", args)
        self.assertIn("agents.max_threads=2", args)
        with self.assertRaises(ValueError):
            provider.command("codex", "write", dict(max_agents=6, depth=1))

    def test_team_requires_explicit_assignment_and_report(self):
        self.plan["assigned"] = "team"
        with (
            patch("parallel_provider.shutil.which", return_value="/fake"),
            patch("parallel_provider.check_ready"),
            patch("parallel_provider.hc_team.Team") as factory,
        ):
            team = factory.return_value
            team.run = self.home
            self.assertEqual(self.invoke("write")["status"], "uncertain")
            (self.home / "report.txt").write_text("Reviews passed\n\nchecks completed")
            self.assertEqual(self.invoke("repair")["status"], "ok")
            team.execute.side_effect = RuntimeError("interrupted")
            self.assertEqual(self.invoke("write")["status"], "uncertain")
            self.assertEqual(self.invoke("review", evidence="checked")["status"], "ok")
            self.assertEqual(factory.call_count, 3)
