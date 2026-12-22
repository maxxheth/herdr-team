import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import hc_dispatch as dispatch

TEAM = "herdr_team"
COUNCIL = "herdr_council"
PARALLEL = "herdr_parallel"
PLAN = {"objective": "private", "acceptance": "checks"}
PROJECT = Path.cwd()


class DispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for p in (
            patch.dict(os.environ, {}, clear=True),
            patch("sys.stdout", io.StringIO()),
            patch("sys.stderr", io.StringIO()),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_job(self, tool, **args):
        request = dispatch.build_request(tool, args, PROJECT)
        return dispatch.execute(request, PROJECT, self.folder)

    def test_reject(self):
        for tool, args in (
            ("other", {}),
            (TEAM, None),
            (TEAM, dict(mode="auto")),
            (TEAM, dict(mode="review", task=None)),
            (TEAM, dict(mode="review", max_case=True)),
            (TEAM, dict(mode="auto", lead="agy", task="a")),
            (TEAM, dict(mode="swarm", lead="claude", task="a")),
            (TEAM, dict(mode="auto", lead="other", task="a")),
            (TEAM, dict(mode="auto", task="é" * 4000)),
            (TEAM, dict(mode="auto", task="a\r")),
            (TEAM, dict(mode="auto", task="\n ")),
            (COUNCIL, dict(mode="plan", question="q", evidence=["/tmp"])),
            (COUNCIL, dict(mode="review", question="q", research=["localhost"])),
            (COUNCIL, dict(mode="assess", question="q", research=[{}])),
            (PARALLEL, dict(plans=[])),
            (PARALLEL, dict(plans=[PLAN] * 9)),
            (PARALLEL, dict(plans=[dict(PLAN, project="/")])),
            (PARALLEL, dict(plans=[dict(PLAN, provider="team")])),
            (PARALLEL, dict(plans=[dict(PLAN, objective=False)])),
        ):
            with self.subTest(tool=tool), self.assertRaises(ValueError):
                dispatch.build_request(tool, args, PROJECT)

    @patch("hc_council.convene")
    def test_council(self, convene):
        def report(*args, **kwargs):
            print("private")
            print("Herdr Council of Experts | advice")

        convene.side_effect = report
        answer = self.run_job(
            COUNCIL,
            mode="plan",
            question=" ask\nthis ",
            research=["docs.python.org"] * 2,
        )
        convene.assert_called_once_with(
            PROJECT, "plan", "ask\nthis", [], research=["docs.python.org"]
        )
        self.assertEqual(
            answer, dict(ok=True, summary="Herdr Council of Experts | advice")
        )

    @patch("hc_team.main")
    def test_team(self, main):
        main.side_effect = lambda *_: print("Reviews passed\n" + "é" * 20000)
        result = self.run_job(TEAM, mode="auto", task="--max-case", lead="claude")
        self.assertTrue(result["ok"])
        self.assertLessEqual(len(result["summary"].encode()), 32768)
        args, root = main.call_args.args
        self.assertEqual(root, PROJECT)
        self.assertIsNone(args.max_case)
        self.assertEqual(args.lead, ("claude", "--max-case"))
        self.run_job(TEAM, mode="swarm", task="fix")
        self.assertEqual(main.call_args.args[0].swarm, "fix")

    @patch("hc_team.main")
    def test_review(self, main):
        def review(args, root):
            self.assertTrue(args.review)
            print("Open findings\nissue")
            raise SystemExit("private")

        main.side_effect = review
        self.assertEqual(
            self.run_job(TEAM, mode="review"),
            dict(ok=False, summary="Open findings\nissue"),
        )
        main.side_effect = RuntimeError("secret-error")
        self.assertNotIn("secret-error", self.run_job(TEAM, mode="review")["summary"])

    def test_preflight_reports_without_raw_path(self):
        with (
            patch("hc_preflight.shutil.which", return_value=None),
            patch("hc_issues.record_failure", return_value=False),
            patch("hc_issues.recover_pending", return_value=0),
            patch("hc_issues.fallback", return_value="/private"),
        ):
            for tool in (TEAM, COUNCIL):
                args = {} if tool == TEAM else {"question": "private question"}
                result = self.run_job(tool, mode="review", **args)
                self.assertEqual(result["issue"], "queued")
                self.assertIn("No providers launched.", result["summary"])
                self.assertNotIn("private", result["summary"])

    @patch("hc_team.main")
    def test_nested_or_tampered(self, main):
        request = dict(tool=TEAM, mode="review", lead="codex")
        self.assertFalse(dispatch.execute(request, PROJECT, self.folder)["ok"])
        os.environ["HERDR_MANAGED_JOB"] = "1"
        self.assertFalse(self.run_job(TEAM, mode="review")["ok"])
        main.assert_not_called()

    @patch("hc_parallel.run")
    def test_parallel(self, run):
        sid = "a" * 32
        path = self.folder / "plans.json"

        def fake():
            if "--dry-run" in sys.argv:
                self.assertEqual(sys.argv[1:], ["--dry-run", str(path)])
                print(
                    json.dumps(
                        dict(
                            id="plans-1",
                            blocker="",
                            project=str(PROJECT),
                            candidates=["codex"],
                            review="codex",
                        )
                    )
                )
            else:
                self.assertEqual(sys.argv[1:], [str(path)])
                print("Session", sid, flush=True)
                print("private")
            return 0

        run.side_effect = fake
        db = sqlite3.connect(self.folder / "registry.db")
        try:
            db.execute("CREATE TABLE plans(s,body)")
            db.execute(
                "INSERT INTO plans VALUES (?,?)",
                (
                    sid,
                    json.dumps(
                        dict(PLAN, id="plans-1", state="COMPLETED", summary="done")
                    ),
                ),
            )
            db.commit()
        finally:
            db.close()
        with patch.object(dispatch.hc_parallel, "HOME", self.folder):
            result = self.run_job(PARALLEL, plans=[PLAN])
        self.assertEqual(result, dict(ok=True, summary="plans-1 | COMPLETED\ndone"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            json.loads(path.read_text()),
            [
                dict(
                    PLAN,
                    provider="codex",
                    review="codex",
                    project=str(PROJECT),
                    approved=True,
                )
            ],
        )

    @patch("hc_parallel.run")
    def test_blocked_preview(self, run):
        def blocked():
            print('{"id":"plans-1","blocker":"private"}')
            return 0

        run.side_effect = blocked
        result = self.run_job(PARALLEL, plans=[PLAN])
        self.assertFalse(result["ok"])
        self.assertNotIn("private", result["summary"])
        run.assert_called_once()

    @patch("hc_parallel.run")
    def test_native_opt_in_denied(self, run):
        def fake():
            dispatch.hc_parallel.config(self.folder, None)
            return 0

        run.side_effect = fake
        with patch(
            "hc_parallel.config", return_value={"depth": 1, "max_agents": 2}
        ) as config:
            result = self.run_job(PARALLEL, plans=[PLAN])
            self.assertFalse(result["ok"])
            self.assertIs(dispatch.hc_parallel.config, config)
            config.assert_called_once()
        run.assert_called_once()

    def check_intake(self, change, actual_checkout):
        path = self.folder / "plans.json"
        native_run = dispatch.hc_parallel.run

        def run():
            code = native_run()
            if "--dry-run" in sys.argv and change:
                data = json.loads(path.read_text())
                data[0].update(change)
                path.write_text(json.dumps(data))
            return code

        with (
            patch("hc_parallel.HOME", self.folder),
            patch("hc_parallel.run", side_effect=run) as passes,
            patch("hc_parallel.metrics", return_value={}),
            patch(
                "parallel_intake._checkout",
                side_effect=[("common", "base"), actual_checkout],
            ) as checkout,
            patch("hc_parallel.add", return_value=[]) as admission,
            patch("hc_parallel.drive", side_effect=AssertionError) as drive,
            patch("os.umask"),
        ):
            result = self.run_job(PARALLEL, plans=[PLAN])
        self.assertFalse(result["ok"])
        self.assertEqual(passes.call_count, 2)
        self.assertEqual(checkout.call_count, 2)
        drive.assert_not_called()
        return admission

    def test_modified_plan_after_preview(self):
        self.check_intake(
            {"objective": "unapproved"}, ("common", "base")
        ).assert_not_called()

    def test_extra_field_after_preview(self):
        self.check_intake({"priority": 2}, ("common", "base")).assert_not_called()

    def test_changed_base_after_preview(self):
        self.check_intake({}, ("common", "different")).assert_not_called()

    def test_changed_repo_after_preview(self):
        self.check_intake({}, ("different", "base")).assert_not_called()

    def test_unchanged_intake_reaches_admission(self):
        self.check_intake({}, ("common", "base")).assert_called_once()
