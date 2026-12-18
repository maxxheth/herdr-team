import unittest
from unittest.mock import patch

from parallel_report import dashboard, report


class ReportTest(unittest.TestCase):
    def test_unmeasured(self):
        output = report({}, [{}], {})
        self.assertIn("Duration unrecorded", output)
        self.assertIn("Retries unrecorded", output)
        self.assertNotIn("%", output)
        self.assertIn("No completed plans", report({}, [], {}))

    @patch("parallel_report.time.time", return_value=20)
    def test_live_approval_and_blocked_time(self, now):
        plan = dict(
            id="build",
            state="AWAITING_APPROVAL",
            blocker="Review | permission",
            history=[
                dict(time=1, state="BLOCKED_RESOURCE"),
                dict(time=3, state="RUNNING"),
                dict(time=12, state="AWAITING_APPROVAL"),
            ],
        )
        output = dashboard(dict(state="RUNNING", start=0), [plan], {"free": 2})
        self.assertIn("Pending approvals (1)", output)
        self.assertIn(r"Review \| permission", output)
        self.assertIn("10.00s", output)
        self.assertIn("free 2", output)

    def test_overlapping_turns(self):
        turns = [
            dict(provider="codex", start=s, end=e)
            for s, e in [(1, 5), (2, 3), (3, 7), (9, 11), (11, None)]
        ]
        output = report(dict(start=0, end=20), [dict(turns=turns)], {})
        self.assertIn("5 turns · 4 timed · Busy 8.00s (40.0% of session)", output)

    def test_evidence_and_control_characters(self):
        plan = dict(
            id="build",
            state="COMPLETED",
            summary="\x1b[32mOK\x1b[0m\r\n# forged",
            files=["a.py", "b.py"],
            retries=1,
            tree="/tmp/build",
            base="abc",
        )
        output = report(dict(peak=2), [plan], {})
        self.assertNotIn("\x1b", output)
        self.assertNotIn("\n# forged", output)
        self.assertIn("a.py, b.py", output)
        self.assertIn("no recorded verification evidence", output)
        self.assertIn("Recorded retries · 1", output)
        self.assertIn("Peak concurrency 2", output)
        plan["evidence"] = "unit tests passed"
        output = report({}, [plan], {})
        self.assertNotIn("no recorded verification evidence", output)
        self.assertIn("unit tests passed", output)
