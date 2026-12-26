"""Offline checks for coordinator-mediated provider requests."""

import json
import subprocess
from unittest.mock import patch
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import hc_forward


def request(*argv, **changes):
    fields = dict(argv=list(argv), cwd=".", purpose="inspect", side_effects="none")
    fields.update(changes)
    return {"command_request": fields}


class ForwardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        self.folder = self.base / "private"
        self.folder.mkdir(mode=0o700)
        (self.root / "relative.py").write_text("needle_in_module = 7\n")

    def exchange(self, phase, *requests, assignment="Original assignment", folder=None):
        prompts = []
        final = {"summary": "review complete", "extra": [1, True]}

        def invoke(prompt, index):
            self.assertEqual(index, len(prompts))
            self.assertIn(assignment, prompt)
            prompts.append(prompt)
            return requests[index] if index < len(requests) else final

        result = hc_forward.run(
            self.root, folder or self.folder, phase, assignment, invoke
        )
        self.assertEqual(result, final)
        self.assertEqual(len(prompts), len(requests) + 1)
        return prompts

    def records(self, *numbers):
        return [
            json.loads((self.folder / f"command-{n}.json").read_text()) for n in numbers
        ]

    def test_no_request(self):
        (initial,) = self.exchange("probe")
        self.assertIn(hc_forward.RULES, initial)

    def test_three_reads_then_final_answer(self):
        prompts = self.exchange(
            "probe",
            request("ls"),
            request("cat", "relative.py"),
            request("rg", "needle", "."),
        )
        for prompt in prompts[1:]:
            self.assertIn('"exit_code": 0', prompt)
            self.assertIn('"output"', prompt)
            self.assertIn("relative.py", prompt)
        self.assertIn("needle_in_module", prompts[2])
        self.assertIn("needle_in_module", prompts[3])

    def test_write_phase_status(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        prompt = self.exchange("write", request("git", "status", "--short"))[-1]
        self.assertIn('"exit_code": 0', prompt)
        self.assertIn("?? relative.py", prompt)

    def test_no_match_returns_exit_code(self):
        prompt = self.exchange("probe", request("rg", "absent", "."))[-1]
        self.assertIn('"exit_code": 1', prompt)

    def test_tab_separated_redaction(self):
        row = "\t" * 32768
        self.assertEqual(hc_forward.clean(row), row)
        for name in ("example.pem", "example.key"):
            self.assertEqual(hc_forward.clean(row + name + "\tdata"), "[redacted]")

    def test_secret_redaction(self):
        (self.root / "relative.py").write_text("password=secretvalue\n")
        prompt = self.exchange("probe", request("cat", "relative.py"))[-1]
        self.assertNotIn("secretvalue", prompt)

    def test_only_safe_request_metadata_reaches_history_and_records(self):
        directory = self.root / "cwd_marker"
        directory.mkdir()
        (directory / "argument_marker").write_text("x" * 33000 + "end_data")
        prompts = self.exchange(
            "probe",
            request(
                "cat",
                "argument_marker",
                cwd=directory.name,
                purpose="password=purpose_marker",
            ),
            request("page", "1", "2", purpose="page_marker"),
            request("rg", "missing_marker", ".", purpose="search_marker"),
        )
        self.assertIn("end_data", prompts[2])
        self.assertIn('"exit_code": 1', prompts[3])
        for index, operation in enumerate(("cat", "page", "rg"), 1):
            record = (self.folder / f"command-{index}.json").read_text()
            self.assertIn(f'"operation": "{operation}"', prompts[index])
            self.assertIn(f'"round": {index}', prompts[index])
            self.assertNotIn("_marker", prompts[index] + record)

    def test_denied_request_does_not_echo_fields(self):
        for message in (
            request("operation_marker", "argument_marker", purpose="purpose_marker"),
            request("ls", cwd="cwd_marker", side_effects="effect_marker"),
            request("page", "1", "invalid_marker", purpose="page_marker"),
        ):
            with self.subTest(message=message):
                folder = Path(tempfile.mkdtemp(dir=self.folder))
                with self.assertRaises(hc_forward.ForwardError) as error:
                    hc_forward.run(
                        self.root, folder, "probe", "task", lambda *_: message
                    )
                record = (folder / "command-1.json").read_text()
                self.assertEqual(json.loads(record)["state"], "stopped")
                self.assertNotIn("_marker", record + str(error.exception))

    def assert_blocked(self, message, phase="probe", allowed=0):
        calls = []
        folder = Path(tempfile.mkdtemp(dir=self.folder))

        def invoke(prompt, index):
            calls.append(index)
            self.assertLessEqual(
                index, allowed, "provider resumed after blocked request"
            )
            return message

        with self.assertRaises(hc_forward.ForwardError):
            hc_forward.run(self.root, folder, phase, "inspect", invoke)
        self.assertEqual(calls, list(range(allowed + 1)))

    def test_six_rounds_and_seventh_blocked(self):
        self.exchange("probe", *[request("ls") for _ in range(6)])
        self.assert_blocked(request("ls"), allowed=6)

    def test_byte_boundaries(self):
        for size in (8193, 32767, 32768, 32769):
            with self.subTest(size=size):
                data = "a" * size
                pages = hc_forward.split_pages(data, hc_forward.LIMIT)
                self.assertEqual(len(pages), 1 if size <= 32768 else 2)
                self.assertEqual("".join(pages), data)

    def test_cat_source_boundaries(self):
        limit = 1024 * 1024
        for data, start, partial in (
            ("row\n" * 99, 1, False),
            ("row\n" * 100, 1, False),
            ("row\n" * 101, 1, True),
            ("row\n" * 2, 2, True),
            ("[partial file]\n", 1, False),
            *(
                ("password=".ljust(size, "x"), 1, size > limit)
                for size in (limit - 1, limit, limit + 1)
            ),
        ):
            with self.subTest(size=len(data), start=start):
                folder = Path(tempfile.mkdtemp(dir=self.folder))
                (self.root / "data.txt").write_text(data)
                prompt = self.exchange(
                    "probe", request("cat", "data.txt", str(start)), folder=folder
                )[-1]
                record = json.loads((folder / "command-1.json").read_text())
                self.assertEqual(record["exit_code"], 0)
                self.assertEqual(record["pages"], 1)
                for field in ("source_partial", "partial"):
                    self.assertIs(record[field], partial)
                    self.assertIn(f'"{field}": {json.dumps(partial)}', prompt)
                if data.startswith("[partial file]"):
                    self.assertEqual(record["output"], data.strip())

    def test_cat_unicode_cut_and_replay(self):
        # The first line is redacted so the file boundary fits on two pages.
        prefix = "password=".ljust(1024 * 1024 - 33000 - 3, "x") + "\n"
        (self.root / "data.txt").write_text(prefix + "y" * 33000 + "🌲")
        with patch.object(hc_forward, "execute", wraps=hc_forward.execute) as run:
            prompts = self.exchange(
                "probe",
                request("cat", "data.txt"),
                request("page", "1", "2"),
                request("page", "1", "2"),
            )
            run.assert_called_once()
        records = self.records(1, 2, 3)
        for record, prompt in zip(records, prompts[1:]):
            self.assertTrue(record["source_partial"] and record["partial"])
            self.assertEqual((record["source_round"], record["pages"]), (1, 2))
            self.assertEqual(prompt.count('"source_partial": true'), record["round"])
        self.assertEqual(records[1]["output"], records[2]["output"])
        self.assertEqual(
            records[0]["output"] + records[1]["output"],
            "[redacted]\n" + "y" * 33000 + "\n[partial file]",
        )

    def test_page_snapshot_unicode_and_redaction(self):
        path = self.root / "data.txt"
        body = "a" * 32767 + "🌲" + "b" * 32760
        path.write_text(body + "\npassword=hidden_value\nlast")
        with patch.object(hc_forward, "execute", wraps=hc_forward.execute) as run:
            prompts = self.exchange(
                "probe",
                request("cat", "data.txt"),
                request("page", "1", "3"),
                request("page", "1", "2"),
            )
            run.assert_called_once()
        records = self.records(1, 3, 2)
        self.assertTrue(
            all(
                r["partial"] and r["pages"] == 3 and len(r["output"].encode()) <= 32768
                for r in records
            )
        )
        self.assertEqual(
            "".join(r["output"] for r in records), body + "\n[redacted]\nlast"
        )
        self.assertNotIn("hidden_value", "".join(prompts))
        self.assertTrue(all(r["source_partial"] is False for r in records))

    def assignment_leaving(self, remaining):
        size = hc_forward.CONTEXT_LIMIT - len(hc_forward.RULES.encode()) - remaining
        return "🌲" * (size // 4) + "x" * (size % 4)

    def test_context_near_former_floor(self):
        for remaining in (10000, 10239, 10240, 10241):
            with self.subTest(remaining=remaining):
                prompts = self.exchange(
                    "probe",
                    request("ls"),
                    assignment=self.assignment_leaving(remaining),
                    folder=Path(tempfile.mkdtemp(dir=self.folder)),
                )
                self.assertIn("relative.py", prompts[-1])
                self.assertLess(len(prompts[-1].encode()), hc_forward.CONTEXT_LIMIT)

    def test_minimum_page_budget_replay(self):
        data = "🌲" * 10000
        pages = hc_forward.split_pages(data, 4)
        self.assertEqual(len(pages), len(data))
        self.assertEqual("".join(pages), data)
        cache = {1: (0, pages, False)}
        last = hc_forward.result_page(cache, 1, len(pages))
        self.assertEqual(last["output"], "🌲")
        self.assertTrue(last["partial"])
        self.assertFalse(last["source_partial"])

    def test_context_too_small_before_execution(self):
        with patch.object(hc_forward, "execute") as run:
            with self.assertRaisesRegex(hc_forward.ForwardError, "context limit"):
                self.exchange(
                    "probe",
                    request("ls"),
                    assignment=self.assignment_leaving(1),
                )
            run.assert_not_called()

    def test_escaped_pages_fit_tight_context_without_rerun(self):
        data = ('"\\\t🌲' * 1400) + "end_data"
        (self.root / "data.txt").write_text(data)
        with patch.object(hc_forward, "execute", wraps=hc_forward.execute) as run:
            prompts = self.exchange(
                "probe",
                request("cat", "data.txt"),
                request("page", "1", "2"),
                request("page", "1", "1"),
                assignment=self.assignment_leaving(10000),
            )
            run.assert_called_once()
        records = self.records(1, 2, 3)
        self.assertEqual([r["page"] for r in records], [1, 2, 1])
        self.assertEqual(records[0]["output"], records[2]["output"])
        self.assertEqual(data, records[0]["output"] + records[1]["output"])
        self.assertIn("Earlier results omitted", prompts[-1])
        for prompt, record in zip(prompts[1:], records):
            self.assertLess(len(prompt.encode()), hc_forward.CONTEXT_LIMIT)
            self.assertIn(json.dumps(record["output"], ensure_ascii=False), prompt)

    def test_context_rolls_without_replaying(self):
        data = '"' * (32 * 1024 * 31) + "tail"
        with patch.object(
            hc_forward, "execute", return_value=dict(exit_code=1, output=data)
        ) as run:
            prompts = self.exchange(
                "write",
                request("git", "ls-files"),
                *(request("page", "1", str(n)) for n in (2, 3, 4, 5, 32)),
            )
            run.assert_called_once()
        self.assertTrue(all(len(p.encode()) < 120000 for p in prompts))
        self.assertIn("Earlier results omitted", prompts[-1])
        self.assertIn('"output": "tail"', prompts[-1])
        self.assertIn('"exit_code": 1', prompts[-1])

    def test_page_rejects_unknown_or_invalid_requests(self):
        self.exchange("write", request("ls"))
        for message in (
            request("page", "1", "1"),
            request("page", "1", "0"),
            request("page", "../1", "2"),
            request("page", "1", "2", side_effects="sandbox"),
        ):
            self.assert_blocked(message)
        with self.assertRaisesRegex(hc_forward.ForwardError, "invalid output page"):
            hc_forward.run(
                self.root,
                Path(tempfile.mkdtemp(dir=self.folder)),
                "write",
                "task",
                lambda p, i: request("ls") if not i else request("page", "1", "2"),
            )

    def test_reject_malformed_request(self):
        for message in (
            {"command_request": "ls"},
            {"command_request": {"argv": ["ls"]}},
            request(argv="ls"),
            request(),
            request("cat", 1),
            request("ls", purpose=""),
        ):
            with self.subTest(message=message):
                self.assert_blocked(message)

    def test_reject_shell_and_writes_in_both_phases(self):
        for phase in ("probe", "write"):
            for message in (
                request("sh", "-c", "touch marker"),
                request("git", "add", "relative.py"),
                request("touch", "marker"),
            ):
                with self.subTest(phase=phase, message=message):
                    self.assert_blocked(message, phase)
                    self.assertFalse((self.root / "marker").exists())

    def test_reject_escape(self):
        outside = self.base / "outside.py"
        outside.write_text("private data")
        (self.root / "link.py").symlink_to(outside)
        for message in (
            request("cat", "../outside.py"),
            request("cat", str(outside)),
            request("cat", "link.py"),
            request("ls", cwd=".."),
        ):
            with self.subTest(message=message):
                self.assert_blocked(message)

    def test_parallel_providers_receive_only_their_own_results(self):
        barrier = Barrier(2, timeout=10)

        def provider(name, other):
            folder = self.folder / name
            folder.mkdir(mode=0o700)
            (self.root / name).write_text("contents of " + name)

            def invoke(prompt, index):
                if index == 0:
                    barrier.wait()
                    return request("cat", name)
                self.assertEqual(index, 1)
                self.assertIn("contents of " + name, prompt)
                self.assertNotIn("contents of " + other, prompt)
                return {"summary": name}

            return hc_forward.run(self.root, folder, "probe", name, invoke)

        names = ["first.py", "second.py"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(provider, names, reversed(names)))
        self.assertEqual(results, [{"summary": name} for name in names])
