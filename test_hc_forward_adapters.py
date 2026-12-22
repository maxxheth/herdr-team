"""Offline forwarding tests. All providers and the hc executable are fixtures."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import hc_forward as forward
import hc_team
import parallel_provider
import test_hc_team as team
import test_provider as parallel
from test_hc_forward import request


class Adapters(unittest.TestCase):
    def test_worker_tools(self):
        for writing in (False, True):
            cmd = hc_team.command("codex", "medium", writing)
            for tool in ("shell_tool", "unified_exec"):
                self.assertEqual(cmd[cmd.index(tool) - 1], "--disable")
            for role in ("claude", "sonnet"):
                cmd = hc_team.command(role, "medium", writing)
                self.assertNotIn("Bash", cmd[cmd.index("--tools") + 1])
            for role in ("agy", "helium"):
                cmd = hc_team.command(role, "medium", writing)
                deny = json.loads(cmd[cmd.index("--settings") + 1])["permissions"][
                    "deny"
                ]
                self.assertIn("command(*)", deny)
                self.assertIn("unsandboxed(*)", deny)

    def test_team_probe_and_writer_resume(self):
        case = team.Test()
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = team.FAKE.replace(
            'elif "Implement only" in prompt:',
            """
elif ("inspect tests" in prompt or "Implement only" in prompt) and "Coordinator results" not in prompt:
    data = dict(command_request=dict(argv=["cat","a"],cwd=".",purpose="verify",side_effects="none"))
elif "Implement only" in prompt:
    assert "Coordinator results" in prompt and '"exit_code": 0' in prompt
""",
        )
        for provider in ("agy", "codex"):
            (case.home / provider).write_text(script)
        rc, out = case.launch("--auto", "test")
        self.assertEqual(rc, 0, out)
        (run,) = case.home.glob("hc-team-*")
        for step in ("probe-0", "implement-1", "implement-2"):
            self.assertTrue((run / step / "command-1.json").is_file())
            self.assertIn(
                "Coordinator results", (run / (step + "-r1") / "prompt").read_text()
            )
        self.assertIn("original", (run / "probe-0-r1" / "prompt").read_text())
        self.assertFalse((run / "plan" / "command-1.json").exists())

    def test_parallel_all_providers(self):
        case = parallel.Provider()
        case.setUp()
        self.addCleanup(case.doCleanups)
        (case.tree / "source.py").write_text("sample_data")
        for role in ("codex", "claude", "agy"):
            tool = case.home / role
            tool.write_text(
                tool.read_text().replace(
                    'answer = os.environ["RESPONSE"]',
                    """answer = os.environ["RESPONSE"]
if "Coordinator results" not in prompt:
    answer = json.dumps(dict(command_request=dict(argv=["cat","source.py"],cwd=".",purpose="verify",side_effects="none")))
else:
    assert "sample_data" in prompt
""",
                )
            )
            case.plan["assigned"] = role
            self.assertEqual(case.invoke("write", evidence="checked")["status"], "ok")
            self.assertIn("Coordinator results", case.record()[2])

    def test_parallel_denial(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("parallel_provider.shutil.which", return_value="fake"),
            patch(
                "parallel_provider._invoke",
                return_value=request("sh", "-c", "touch marker"),
            ) as invoke,
        ):
            tree = Path(tmp)
            result = parallel_provider.turn(
                dict(assigned="codex"), "write", tree, tree, {}
            )
            self.assertIn(result["status"], ("permission", "approval"))
            invoke.assert_called_once()
            self.assertFalse((tree / "marker").exists())


class Controls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "tree"
        self.root.mkdir()

    def run_one(self, msg, phase="write"):
        prompts = []

        def invoke(prompt, index):
            prompts.append(prompt)
            return msg if not index else {"status": "ok"}

        forward.run(self.root, self.folder, phase, "check", invoke)
        return prompts[-1]

    def test_build_grant_only_matches_one_root_and_target(self):
        msg = request("make", "build", side_effects="sandbox")
        grant = dict(root=str(self.root), cwd=".", target="build")
        (self.root / "Makefile").write_text("build:\n\t@touch product && echo built\n")
        with patch.dict(os.environ, HC_APPROVED_MAKE=json.dumps(grant)):
            for other in (
                dict(root=str(self.folder)),
                dict(target="deps"),
                dict(cwd="subdir"),
            ):
                with patch.dict(os.environ, HC_APPROVED_MAKE=json.dumps(grant | other)):
                    with self.assertRaisesRegex(
                        forward.ForwardError, "approval required"
                    ):
                        forward.command(self.root, "write", msg["command_request"])
            prompt = self.run_one(msg)
        self.assertIn("built", prompt)
        self.assertIn('"exit_code": 0', prompt)
        self.assertFalse((self.root / "product").exists())

    def test_running_command_times_out(self):
        (self.root / "Makefile").write_text("test:\n\t@sleep 10\n")
        with patch.object(forward, "TIMEOUT", 0.25):
            with self.assertRaisesRegex(forward.ForwardError, "timeout"):
                self.run_one(request("make", "test", side_effects="sandbox"))

    def test_timeout(self):
        with patch.object(forward, "TIMEOUT", 0):
            with self.assertRaisesRegex(forward.ForwardError, "timeout"):
                self.run_one(request("ls"))

    def test_oversize(self):
        (self.root / "big.txt").write_text("x" * 9000)
        with self.assertRaisesRegex(forward.ForwardError, "output limit"):
            self.run_one(request("cat", "big.txt"))

    def test_one_shot_max(self):
        with self.assertRaisesRegex(forward.ForwardError, "Max"):
            self.run_one(request("ls"), "max")

    def test_mixed_response_denied(self):
        with self.assertRaises(forward.ForwardError):
            self.run_one(request("ls") | {"verdict": "pass"})

    def test_probe_cannot_run_tests(self):
        with self.assertRaises(forward.ForwardError):
            self.run_one(request("make", "test", side_effects="sandbox"), "probe")

    def test_sandbox(self):
        (self.root / ".env").write_text("confidential")
        (self.root / "test_check.py").write_text("""import os, unittest
class Test(unittest.TestCase):
    def test_sandbox(self):
        self.assertFalse(os.path.exists(".env"))
        self.assertNotIn("HC_TEST_SECRET",os.environ)
        with self.assertRaises(OSError):
            open("marker","w")
        print("isolated_ok")
""")
        with patch.dict(os.environ, HC_TEST_SECRET="example"):
            prompt = self.run_one(
                request("python3", "-m", "unittest", side_effects="sandbox")
            )
        self.assertIn("isolated_ok", prompt)
        self.assertIn('"exit_code": 0', prompt)
        self.assertFalse((self.root / "marker").exists())

    def test_linked_tree(self):
        def git(*args):
            subprocess.run(
                ["git", "-C", self.root, *args], check=True, capture_output=True
            )

        git("init", "-q")
        git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-m",
            "base",
        )
        linked = self.folder / "linked"
        git("worktree", "add", "--detach", linked)
        self.root = linked
        (linked / "new.py").touch()
        prompt = self.run_one(request("git", "status", "--short"))
        self.assertIn("?? new.py", prompt)
