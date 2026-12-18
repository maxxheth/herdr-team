"""Offline tests. The broker uses an inert child or local fake CLI programs."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import hc_mcp as broker
from test_hc_team import FAKE


def send(session, **fields):
    return session.handle(json.dumps({"jsonrpc": "2.0", **fields}).encode())


def ready(forms=True):
    session = broker.Managed()
    caps = {"elicitation": {"form": {}}} if forms else {}
    send(
        session,
        method="initialize",
        id=1,
        params={"protocolVersion": "2025-11-25", "capabilities": caps},
    )
    send(session, method="notifications/initialized")
    return session


def call(session, tool="herdr_council", args=None, n=2):
    if args is None:
        args = {"mode": "plan", "question": "Synthetic check"}
    return send(
        session, id=n, method="tools/call", params={"name": tool, "arguments": args}
    )


def answer(session, ask, value=True, action="accept"):
    return send(
        session, id=ask["id"], result={"action": action, "content": {"approve": value}}
    )


@contextmanager
def working_at(folder):
    previous = Path.cwd()
    try:
        os.chdir(folder)
        yield
    finally:
        os.chdir(previous)


class BrokerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / "project"
        self.project.mkdir(mode=0o700)
        (self.home / ".local").mkdir()
        self.state = self.home / ".local/state/hc-agents/mcp"
        wd = working_at(self.project)
        wd.__enter__()
        self.addCleanup(wd.__exit__, None, None, None)
        for ctx in (
            patch.dict(os.environ, HERDR_MANAGED_JOB="", HOME=str(self.home)),
            patch.object(broker, "STATE", self.state),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    @patch("hc_mcp.start")
    def test_scope_and_confirmation(self, start):
        session = ready()
        self.assertEqual(
            len(send(session, method="tools/list", id=2)["result"]["tools"]), 7
        )
        ask = call(session)
        self.assertEqual(ask["method"], "elicitation/create")
        self.assertIn(str(self.project), ask["params"]["message"])
        self.assertIn("Synthetic check", ask["params"]["message"])
        self.assertIsNone(
            send(
                session,
                id="wrong",
                result={"action": "accept", "content": {"approve": True}},
            )
        )
        self.assertTrue(call(session, n=3)["result"]["isError"])
        start.assert_not_called()
        process = Mock()
        process.poll.return_value = None
        start.return_value = process
        self.assertEqual(answer(session, ask)["id"], 2)
        self.assertIsNone(answer(session, ask))
        self.assertEqual(
            call(session, n=4)["result"]["structuredContent"]["state"], "running"
        )
        start.assert_called_once()
        self.assertEqual(start.call_args.args[2]["question"], "Synthetic check")
        self.assertEqual(start.call_args.args[0], self.project)

    @patch("hc_mcp.start")
    def test_refusal_and_cancellation(self, start):
        self.assertTrue(call(ready(False))["result"]["isError"])
        for action, value in [
            ("decline", True),
            ("cancel", True),
            ("accept", False),
            ("accept", 1),
            ("accept", "yes"),
        ]:
            session = ready()
            ask = call(session)
            self.assertTrue(answer(session, ask, value, action)["result"]["isError"])
            self.assertIsNone(answer(session, ask))
        session = ready()
        ask = call(session)
        send(session, method="notifications/cancelled", params={"requestId": 2})
        self.assertIsNone(answer(session, ask))
        with patch.dict(os.environ, HERDR_MANAGED_JOB="1"):
            self.assertTrue(call(ready())["result"]["isError"])
        start.assert_not_called()

    @patch("hc_mcp.start")
    def test_timeout_without_input_and_late_acceptance(self, start):
        session = ready()
        with patch.object(broker, "APPROVAL_SECONDS", 0.025):
            ask = call(session)
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        sent = []

        def on_reply(msg):
            sent.append(msg)
            if len(sent) == 1:
                os.write(writer, b'{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
            elif len(sent) == 2:
                raise StopIteration

        with self.assertRaises(StopIteration):
            broker.serve(session, reader, on_reply)
        self.assertEqual([m["id"] for m in sent], [2, 7])
        self.assertTrue(sent[0]["result"]["isError"])
        self.assertIsNone(answer(session, ask))
        start.assert_not_called()

    @patch("hc_mcp.start")
    def test_unsupported_and_hostile_input(self, start):
        session = ready()
        for tool, args in (
            ("shell", {}),
            ("herdr_team", {"mode": "review", "lead": "codex"}),
            ("herdr_team", {"mode": "review", "project": "/"}),
            (
                "herdr_council",
                {"mode": "plan", "question": "ok", "max_member": "astra"},
            ),
            (
                "herdr_parallel",
                {"plans": [{"objective": "a", "acceptance": "b", "project": "/"}]},
            ),
            ("herdr_result", {"run": "../../unrelated"}),
        ):
            self.assertNotIn("method", call(session, tool, args))
        self.assertIn("error", session.handle(b'{"jsonrpc":"2.0","id":1,"id":2}'))
        start.assert_not_called()

    @patch("hc_mcp.subprocess.Popen")
    def test_project_changed(self, popen):
        session = ready()
        ask = call(session)
        self.project.rename(self.home / "moved")
        self.project.mkdir()
        self.assertTrue(answer(session, ask)["result"]["isError"])
        popen.assert_not_called()

    def test_nested_worktree(self):
        subprocess.run(["/usr/bin/git", "init", "-q"], check=True)
        self.assertEqual(
            broker.identity(self.project, "herdr_team")[-3], str(self.project / ".git")
        )
        Path("subfolder").mkdir()
        with working_at(self.project / "subfolder"):
            reply = call(ready(), "herdr_team", {"mode": "swarm", "task": "test"})
            self.assertTrue(reply["result"]["isError"])

    def test_scoped_results(self):
        session = ready()
        run = "b" * 32
        process = Mock()
        session.jobs[run] = dict(process=process, tool="herdr_team")
        process.poll.return_value = None
        self.assertEqual(
            call(session, "herdr_status", {"run": run})["result"]["structuredContent"][
                "state"
            ],
            "running",
        )
        self.assertTrue(
            call(ready(), "herdr_result", {"run": run})["result"]["isError"]
        )
        process.poll.return_value = 2
        self.assertTrue(
            call(session, "herdr_result", {"run": run})["result"]["isError"]
        )
        with broker.hc_issues._directory(
            self.state, private_levels=2, create=True
        ) as root:
            os.mkdir(run, 0o700, dir_fd=root)
        with broker.hc_issues._directory(self.state / run, private_levels=3) as fd:
            broker.hc_issues._replace(
                fd,
                "result.json",
                json.dumps(
                    dict(
                        ok=False,
                        issue="queued",
                        summary="limited",
                        private="do not expose",
                    )
                ).encode(),
            )
        process.poll.return_value = 0
        session.jobs[run] = dict(process=process, tool="herdr_team")
        for tool, key in [("herdr_result", "summary"), ("herdr_issues", "issue")]:
            fields = call(session, tool, {"run": run})["result"]["structuredContent"]
            self.assertEqual(set(fields), {"run", "state", "issue", key})
        (self.state / run / "result.json").unlink()
        (self.state / run / "result.json").symlink_to("/etc/passwd")
        self.assertTrue(
            call(session, "herdr_result", {"run": run})["result"]["isError"]
        )

    @patch("hc_mcp.shutil.which", return_value=None)
    def test_missing_cli_recorded(self, which):
        session = ready()
        reply = answer(session, call(session))["result"]
        self.assertTrue(reply["isError"])
        self.assertEqual(reply["structuredContent"]["issue"], "recorded")
        log = (self.state.parent / "issues.md").read_text()
        self.assertIn("HC-TOOLS-001", log)
        self.assertNotIn("Synthetic check", log)

    @patch("hc_mcp.health.probe", return_value={"core": "ready"})
    @patch("hc_mcp.shutil.which", side_effect=["/private", None, None, None])
    def test_host_discovery_without_paths(self, which, probe):
        reply = call(ready(), "herdr_health", {})["result"]
        files = reply["structuredContent"]["executables"]
        self.assertEqual(files, dict(hc=True, codex=False, claude=False, agy=False))
        self.assertNotIn("/private", str(reply))
        self.assertTrue(call(ready(), "herdr_health", {"path": "/"})["error"])
        probe.assert_called_once()

    def test_provider_environment(self):
        with patch.dict(
            os.environ,
            SECRET_TOKEN="private",
            PYTHONPATH="/untrusted",
            HC_SOCKET="custom",
        ):
            self.assertFalse(
                {"SECRET_TOKEN", "PYTHONPATH", "HC_SOCKET"}
                & broker.environment().keys()
            )

    def test_end_to_end_fakes(self):
        # A unique script and test home keep the live dispatcher and Core unreachable.
        tools = self.home / ".local/bin"
        tools.mkdir(parents=True)
        for name in ("codex", "agy", "claude", "hc"):
            exe = tools / name
            exe.write_text(FAKE)
            exe.chmod(0o700)
        scripts = self.home / "scripts"
        scripts.mkdir()
        for path in broker.HERE.glob("*.py"):
            if not path.name.startswith("test"):
                shutil.copyfile(path, scripts / path.name)
        child = scripts / "hc_mcp.py"
        source = child.read_text()
        assignment = "HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)"
        main = 'if __name__ == "__main__":'
        self.assertEqual(source.count(assignment), 1)
        self.assertEqual(source.count(main), 1)
        source = source.replace(assignment, "HOME = HERE.parent")
        guard = f"""
    assert HOME == Path({str(self.home)!r}) == Path.home()
    assert STATE == Path({str(self.state)!r})
    for name in ("codex", "agy", "claude", "hc"):
        assert shutil.which(name) == str(HOME / ".local/bin" / name)
"""
        child.write_text(source.replace(main, main + guard))
        with (
            patch.object(broker, "HERE", scripts),
            patch.object(broker, "HOME", self.home),
        ):
            session = ready()
            ask = call(session)
            reply = answer(session, ask)
            run = reply["result"]["structuredContent"]["run"]
            process = session.jobs[run]["process"]
            self.assertNotIn("Synthetic check", repr(process.args))
            self.assertEqual(process.wait(timeout=15), 0)
            result = call(session, "herdr_result", {"run": run})["result"][
                "structuredContent"
            ]
            self.assertEqual(result["state"], "completed", result)
            self.assertIn("Mixed opinions", result["summary"])
            self.assertNotIn("Synthetic check", result["summary"])
            self.assertEqual(len(list(self.home.glob("*.json"))), 3)
            self.assertEqual((self.state / run).stat().st_mode & 0o777, 0o700)
