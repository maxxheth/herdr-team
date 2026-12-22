import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from parallel_intake import classify, discover


class IntakeTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.inbox = self.root / "approved"
        self.inbox.mkdir()
        self.repo = self.root / "project"
        self.init(self.repo)

    def init(self, repo):
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=test",
                "-c",
                "user.email=test@example.org",
                "commit",
                "-qm",
                "base",
                "--allow-empty",
            ],
            check=True,
        )

    def backlog(self, *entries):
        path = self.inbox / "plans.json"
        path.write_text(
            json.dumps({"plans": [dict(objective="Fix bug", **p) for p in entries]})
        )
        plans = discover([path], self.root / "other", self.repo)
        classify(plans)
        return plans

    def test_markdown(self):
        file = self.inbox / "Do work.md"
        file.write_text(
            "---\npriority: 2\nresources: api, db\nprovider: team\n---\nAdd tests"
        )
        (plan,) = discover([], self.inbox, self.repo)
        self.assertIn("missing project", plan["error"])
        (plan,) = discover([file], self.inbox, self.repo)
        self.assertIn("missing project", plan["error"])
        (plan,) = discover([file], self.root / "other", self.repo)
        self.assertFalse(plan["error"])
        self.assertEqual(plan["id"], "Do-work")
        self.assertEqual(plan["resources"], ["api", "db"])
        self.assertEqual(plan["provider"], "team")
        self.assertEqual(plan["objective"], "Add tests")
        self.assertEqual(len(plan["base"]), 40)
        file.write_text("---\nproject: .\n---\nAdd tests")
        (changed,) = discover([], self.inbox, self.repo)
        self.assertFalse(changed["error"])
        self.assertNotEqual(plan["revision"], changed["revision"])

    def test_independent_and_locked(self):
        second = self.root / "second"
        self.init(second)
        link = self.root / "linked"
        subprocess.run(
            [
                "git",
                "-C",
                str(self.repo),
                "worktree",
                "add",
                "-q",
                "--detach",
                str(link),
            ],
            check=True,
        )
        for target, resources, expected in [
            (second, [], "INDEPENDENT"),
            (second, ["db"], "CONDITIONALLY_INDEPENDENT"),
            (link, [], "CONDITIONALLY_INDEPENDENT"),
        ]:
            plans = self.backlog(
                dict(resources=["db"]),
                dict(
                    project=str(target), resources=resources, priority=4, review="claude"
                ),
            )
            self.assertEqual(plans[0]["review"], "claude")
            self.assertEqual([p["classification"] for p in plans], [expected] * 2)

    def test_dependency_graph(self):
        plans = self.backlog(
            dict(id="a", deps=["b"]),
            dict(id="b"),
            dict(id="c", deps=["d"]),
            dict(id="d", deps=["c"]),
            dict(id="e", deps=["x"]),
            dict(id="f", deps=["e"]),
        )
        self.assertEqual(plans[0]["classification"], "DEPENDENT")
        self.assertFalse(plans[0]["error"])
        for p in plans[2:]:
            self.assertEqual(p["classification"], "CONFLICTING")
        self.assertIn("cycle", plans[2]["error"])
        self.assertIn("missing", plans[4]["error"])
        self.assertIn("blocked", plans[5]["error"])

    def test_invalid(self):
        plans = self.backlog(
            dict(id="same"),
            dict(id="same"),
            dict(id="../bad"),
            dict(approved=False),
            dict(status="draft"),
            dict(project=".."),
            dict(provider="max"),
            dict(priority=True),
            dict(deps=[{}]),
        )
        self.assertTrue(all(p["error"] for p in plans))
        self.assertTrue(all("/" not in p["id"] for p in plans))

    def test_directory(self):
        (self.inbox / "broken.json").write_text("{")
        (self.inbox / "empty.md").write_text("")
        (self.inbox / "link.md").symlink_to(self.inbox / "empty.md")
        (self.inbox / "one.md").write_text("Update documentation")
        (self.inbox / "other.txt").write_text("ignored")
        plans = discover([self.inbox], self.root / "other", self.repo)
        self.assertEqual(len(plans), 4)
        self.assertEqual(sum(not p["error"] for p in plans), 1)

    def test_drafts_and_aliases(self):
        drafts = self.root / "Drafts"
        drafts.mkdir()
        file = drafts / "fix.md"
        file.write_text("Fix a bug")
        alias = self.root / "alias"
        alias.symlink_to(drafts)
        for path in (self.root, alias / "fix.md", file):
            (plan,) = discover([path], self.inbox, self.repo)
            self.assertTrue(plan["error"])

    def test_project_revision(self):
        other = self.root / "other"
        self.init(other)
        path = self.root / "fix.md"
        path.write_text("Fix a bug")
        (a,) = discover([path], self.inbox, self.repo)
        (b,) = discover([path], self.inbox, other)
        self.assertNotEqual(a["revision"], b["revision"])

    def test_ambiguous_approval(self):
        path = self.inbox / "plans.json"
        for text in (
            '{"approved":false,"approved":true,"objective":"Fix bug"}',
            '{"status":"draft","plans":[{"objective":"Fix bug"}]}',
        ):
            path.write_text(text)
            (plan,) = discover([path], self.root / "other", self.repo)
            self.assertTrue(plan["error"])
