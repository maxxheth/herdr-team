"""Offline checks for coordinator-mediated provider requests."""

import subprocess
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

    def exchange(self, phase, *requests):
        prompts = []
        final = {"summary": "review complete", "extra": [1, True]}

        def invoke(prompt, index):
            self.assertEqual(index, len(prompts))
            self.assertIn("Original assignment", prompt)
            prompts.append(prompt)
            return requests[index] if index < len(requests) else final

        result = hc_forward.run(
            self.root, self.folder, phase, "Original assignment", invoke
        )
        self.assertEqual(result, final)
        self.assertEqual(len(prompts), len(requests) + 1)
        return prompts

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

    def test_secret_redaction(self):
        (self.root / "relative.py").write_text("password=secretvalue\n")
        prompt = self.exchange("probe", request("cat", "relative.py"))[-1]
        self.assertNotIn("secretvalue", prompt)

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

    def test_fourth_request_blocked(self):
        self.assert_blocked(request("ls"), allowed=3)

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
