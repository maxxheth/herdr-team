"""End-to-end tests using disposable Git repositories and local provider doubles."""

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

CLI = Path(__file__).resolve().with_name("hc_parallel.py")
FAKE = """
import json
from pathlib import Path
import sys
import time

role = Path(sys.argv[0]).name
prompt = sys.stdin.read()
phase = prompt.splitlines()[0].split()[-1]
plan = json.loads(prompt.splitlines()[-1])
key = plan["id"]
home = Path.home()

def record(event):
    with (home / "events").open("a") as log:
        print(json.dumps([key, phase, event, role, time.monotonic_ns()]), file=log)

record("start")
answer = dict(status="ok", summary="processed " + key, evidence="checked output",
              preferred="codex", deps=[], resources=[], acceptance="output exists")
output = Path("output")
if phase == "write":
    if key == "denied":
        answer.update(status="permission", summary="need access")
    else:
        assert Path("source").read_text() == "base"
        output.write_text(key)
        if key in ("one", "two", "three", "recover"):
            (home / key).touch()
            # A bounded barrier keeps the overlap test independent of launch jitter.
            names = ["release"] if key == "recover" else ["one", "two", "three"]
            deadline = time.monotonic() + 8
            while not all((home / n).exists() for n in names):
                assert time.monotonic() < deadline
                time.sleep(.02)
elif phase == "repair":
    assert "fix me" in plan["findings"]
    output.write_text("fixed")
elif phase == "review":
    if key=="reject" and output.read_text()=="reject":
        answer.update(status="reject",evidence="fix me")
    elif key=="late":
        import subprocess
        subprocess.Popen([sys.executable,"-c","import time; time.sleep(.5); open('bad','w').close()"],start_new_session=True)
    else:
        assert output.read_text() in (key,"fixed")
record("end")
payload = json.dumps(answer)
if role == "codex":
    Path(sys.argv[sys.argv.index("-o")+1]).write_text(payload)
else:
    print(payload)
"""


class ParallelCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.state = self.home / ".local/state/hc-agents/parallel"
        self.state.mkdir(mode=0o700, parents=True)
        limits = dict(codex=3, claude=1)
        config = dict(
            providers=list(limits),
            limits=limits,
            concurrent=3,
            disk_mb=0,
            memory_mb=0,
            poll=1,
        )
        (self.state / "config.json").write_text(json.dumps(config))
        for name in limits:
            script = self.home / name
            script.write_text(f"#!{sys.executable}\n" + FAKE)
            script.chmod(0o700)
        self.env = dict(
            HOME=str(self.home),
            PATH=f"{self.home}:/usr/bin:/bin",
            GIT_CONFIG_NOSYSTEM="1",
        )
        self.repo = self.repository("main")
        self.backlog = self.home / "plans.json"

    def repository(self, name):
        repo = self.home / name
        repo.mkdir()
        (repo / "source").write_text("base")
        for args in (
            ["init", "-q"],
            ["add", "source"],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "commit",
                "-qm",
                "base",
            ],
        ):
            subprocess.run(["git", *args], cwd=repo, env=self.env, check=True)
        (repo / "source").write_text("dirty")
        return repo

    def select(self, *plans):
        self.backlog.write_text(
            json.dumps([dict(objective="create output", **plan) for plan in plans])
        )

    def cli(self, *args, code=0):
        proc = subprocess.run(
            [sys.executable, CLI, *args],
            env=self.env,
            cwd=self.repo,
            capture_output=True,
            text=True,
            timeout=40,
        )
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout

    def plans(self):
        db = sqlite3.connect(self.state / "registry.db")
        try:
            return {
                key: json.loads(body)
                for key, body in db.execute("SELECT id, body FROM plans")
            }
        finally:
            db.close()

    def event(self, key, phase, event):
        rows = [
            json.loads(line) for line in (self.home / "events").read_text().splitlines()
        ]
        matches = [row for row in rows if row[:3] == [key, phase, event]]
        self.assertEqual(len(matches), 1, rows)
        return matches[0][3:]

    def test_concurrent_writers_and_followup(self):
        self.select(
            dict(id="one", provider="codex"),
            dict(id="two", project=str(self.repository("second")), provider="codex"),
            dict(id="three", project=str(self.repository("third")), provider="claude"),
            dict(id="follow", deps=["two"], provider="claude"),
        )
        self.cli("--dry-run", self.backlog)
        self.assertFalse((self.home / "events").exists())
        self.cli(self.backlog)
        plans = self.plans()
        self.assertEqual(set(plans), {"one", "two", "three", "follow"})
        for key, plan in plans.items():
            self.assertEqual(plan["state"], "COMPLETED", plan)
            repo = Path(plan["project"])
            self.assertEqual((repo / "source").read_text(), "dirty")
            self.assertFalse((repo / "output").exists())
            self.assertEqual((Path(plan["tree"]) / "output").read_text(), key)
        keys = ("one", "two", "three")
        starts = [self.event(k, "write", "start") for k in keys]
        self.assertEqual([r for r, t in starts], ["codex", "codex", "claude"])
        self.assertLess(
            max(t for r, t in starts),
            min(self.event(k, "write", "end")[1] for k in keys),
        )
        role, start = self.event("follow", "write", "start")
        self.assertEqual(role, "claude")
        self.assertGreater(start, self.event("two", "review", "end")[1])
        self.assertGreater(start, self.event("one", "review", "end")[1])

    def test_inbox_repair_and_dedup(self):
        inbox = self.state / "plans/approved"
        inbox.mkdir(parents=True)
        (inbox / "reject.md").write_text(
            f"---\nproject: {self.repo}\nacceptance: keep this\n---\nCreate output"
        )
        self.cli("--all-approved")
        p = self.plans()["reject"]
        self.assertEqual(p["repairs"], 1)
        self.assertEqual(p["acceptance"], "keep this")
        self.assertIn("No new plans", self.cli())
        self.event("reject", "write", "start")
        self.cli("--archive")
        self.assertEqual(self.plans()["reject"]["state"], "ARCHIVED")

    def test_retired_assignments_block_only_affected_work(self):
        self.select(
            dict(id="old", provider="agy"),
            dict(id="oldreview", review="agy"),
            dict(id="valid", provider="codex"),
        )
        self.assertIn("retired", self.cli("--dry-run", self.backlog))
        self.cli(self.backlog, code=1)
        rows = self.plans()
        self.assertEqual(rows["valid"]["state"], "COMPLETED")
        for name in ("old", "oldreview"):
            self.assertEqual(rows[name]["turns"], [])
            self.assertIn("retired", rows[name]["error"])

    def test_saved_legacy_team_cannot_resume_with_new_roster(self):
        self.select(dict(id="oldteam", provider="team"))
        self.cli(self.backlog, code=1)
        with sqlite3.connect(self.state / "registry.db") as db:
            db.execute("UPDATE plans SET body=json_remove(body,'$.team_version')")
            db.execute(
                "UPDATE sessions SET body=json_set(body,'$.config.limits.agy',1)"
            )
        self.cli("--resume", code=2)
        self.cli("--resume", "--refresh-config", code=1)
        row = self.plans()["oldteam"]
        self.assertIn("roster", row["blocker"])
        self.assertEqual(len(row["turns"]), 1)

    def test_resource_and_provider_limits(self):
        self.select(dict(id="offline", provider="claude"))
        (self.home / "claude").unlink()
        self.cli(self.backlog, code=1)
        self.assertEqual(self.plans()["offline"]["state"], "BLOCKED_RESOURCE")
        self.assertIn(
            '"concurrent": 1',
            self.cli("--dry-run", "--profile", "conservative", self.backlog),
        )
        self.select(dict(id="limited"))
        (self.state / "config.json").write_text('{"reserve":{"codex":3}}')
        self.cli(self.backlog, code=1)
        self.assertEqual(self.plans()["limited"]["turns"], [])

    def test_late_review_mutation_quarantined(self):
        self.select(dict(id="late"))
        self.cli(self.backlog, code=1)
        plan = self.plans()["late"]
        self.assertEqual(plan["state"], "AWAITING_APPROVAL")
        self.select(dict(id="blocked"))
        self.cli(self.backlog, code=1)
        self.assertEqual(self.plans()["blocked"]["turns"], [])

    def test_timeout_keeps_reservation(self):
        (self.state / "config.json").write_text('{"timeout":2}')
        self.select(dict(id="recover"))
        self.cli(self.backlog, code=1)
        plan = self.plans()["recover"]
        self.assertIn("uncertain", plan)
        self.cli("--resume", code=1)
        self.event("recover", "write", "start")
        self.cli("--resolve", plan["uncertain"])
        self.assertEqual(self.plans()["recover"]["state"], "FAILED")

    def test_blank_selection(self):
        for args in [("",), ("--session", ""), ("--inspect", " "), ("--resolve", "")]:
            self.cli(*args, code=2)
        self.assertFalse((self.state / "registry.db").exists())

    def test_changed_approval(self):
        with self.active_writer() as process:
            self.backlog.unlink()
            (self.home / "release").touch()
            process.communicate(timeout=10)
            self.assertEqual(process.returncode, 1)
        self.assertEqual(self.plans()["recover"]["state"], "AWAITING_APPROVAL")

    def test_competing_session(self):
        with self.active_writer() as process:
            self.assertIn("Already registered", self.cli(self.backlog))
            self.backlog = self.home / "other.json"
            self.select(dict(id="busy"))
            self.cli(self.backlog, code=1)
            self.assertEqual(self.plans()["busy"]["turns"], [])
            (self.home / "release").touch()
            output, _ = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, output)
        self.cli("--resume")
        self.assertEqual(self.plans()["busy"]["state"], "COMPLETED")

    def test_permission_does_not_stall_queue(self):
        self.select(
            dict(id="denied", priority=10),
            dict(id="next"),
            dict(id="dependent", deps=["denied"]),
        )
        self.cli(self.backlog, code=1)
        plans = self.plans()
        self.assertEqual(plans["denied"]["state"], "BLOCKED_PERMISSION")
        self.assertEqual(plans["dependent"]["state"], "BLOCKED_DEPENDENCY")
        self.assertEqual(plans["next"]["state"], "COMPLETED")
        self.assertGreater(
            self.event("next", "write", "start")[1],
            self.event("denied", "write", "end")[1],
        )
        self.assertNotIn("write", [t["phase"] for t in plans["dependent"]["turns"]])
        self.assertIn("denied", self.cli("--status"))
        self.assertIn("need access", self.cli("--report"))
        (report,) = (self.state / "reports").glob("*.md")
        self.assertIn("need access", report.read_text())

    @contextmanager
    def active_writer(self):
        self.select(dict(id="recover"))
        with subprocess.Popen(
            [sys.executable, CLI, self.backlog],
            cwd=self.repo,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as process:
            try:
                deadline = time.monotonic() + 15
                while not (self.home / "recover").exists():
                    if process.poll() is not None:
                        self.fail(process.stdout.read())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
                yield process
            finally:
                (self.home / "release").touch()
                if process.poll() is None:
                    process.kill()

    def test_pause_drains_writer_and_stop_cancels_review(self):
        with self.active_writer() as process:
            self.cli("--pause")
            (self.home / "release").touch()
            output, _ = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 1, output)
        plan = self.plans()["recover"]
        self.assertEqual(plan["state"], "PAUSED")
        self.assertEqual(plan["phase"], "review")
        self.cli("--stop")
        self.assertEqual(self.plans()["recover"]["state"], "CANCELLED")
        self.event("recover", "write", "end")

    def test_resume_after_coordinator_kill(self):
        with self.active_writer() as process:
            process.kill()
            process.wait(timeout=5)
            self.assertIn("recover", self.cli("--status"))
        self.cli("--resume")
        plan = self.plans()["recover"]
        self.assertEqual(plan["state"], "COMPLETED", plan)
        self.assertEqual(
            [t["phase"] for t in plan["turns"]], ["analyze", "write", "review"]
        )
        self.event("recover", "write", "start")


if __name__ == "__main__":
    unittest.main()
