import fcntl
import hashlib
import multiprocessing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import hc_issues as issues


def record(i):
    return issues.record_failure(f"{i:016x}", "team", "core_denied")


class IssueTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)
        env = patch.dict(os.environ, HOME=root.name)
        env.start()
        self.addCleanup(env.stop)
        self.queue = self.home / "private-queue"
        queue = patch.object(issues, "_queue", return_value=self.queue)
        queue.start()
        self.addCleanup(queue.stop)
        self.state = self.home / ".local/state/hc-agents"
        self.log = self.state / issues.LOG
        self.plans = self.state / issues.PLANS

    def test_replay_does_not_reopen_closed_plan(self):
        self.assertTrue(record(6))
        self.plans.write_bytes(b"")
        self.assertTrue(record(6))
        self.assertEqual(self.plans.read_bytes(), b"")
        self.assertTrue(record(7))
        self.assertIn(b"HC-CORE-RO-001", self.plans.read_bytes())

    def test_advisories_expose_only_known_remedies(self):
        self.assertEqual(issues.advisories(self.state), [])
        self.assertTrue(record(2))
        with self.plans.open("a") as log:
            log.write("## private | secret\nsecret\n")
        data = issues.advisories(self.state)
        self.assertEqual([item["id"] for item in data], ["HC-CORE-RO-001", "other"])
        self.assertNotIn("secret", str(data))
        self.plans.chmod(0o640)
        self.assertIsNone(issues.advisories(self.state))

    def test_concurrent(self):
        with multiprocessing.get_context("fork").Pool(4) as pool:
            self.assertTrue(all(pool.map(record, list(range(20)) * 2)))
        self.assertEqual(self.log.read_bytes().count(b"## "), 20)
        self.assertEqual(self.plans.read_bytes().count(b"## "), 1)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        for path in self.state.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_busy_lock(self):
        self.assertTrue(record(0))
        original = self.log.read_bytes()
        with (
            issues._directory(self.state) as fd,
            patch.object(issues, "LOCK_WAIT", 0.01),
        ):
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertFalse(record(1))
            self.assertEqual(self.log.read_bytes(), original)
        self.assertTrue(record(1))

    def test_rotation_restart(self):
        self.assertTrue(record(0))
        original = issues._replace
        for target in (*issues.LOGS, issues.JOURNAL):
            with self.subTest(interrupted_after=target):
                snapshots = [b"x" * issues.LIMIT] + [
                    str(i).encode() for i in range(1, 6)
                ]
                for name, data in zip(issues.LOGS, snapshots):
                    path = self.state / name
                    path.touch(mode=0o600)
                    path.write_bytes(data)

                def interrupted(fd, name, data):
                    original(fd, name, data)
                    if name == target:
                        raise OSError("interrupted after durable write")

                with patch.object(issues, "_replace", interrupted):
                    self.assertFalse(record(1))
                self.assertTrue((self.state / issues.JOURNAL).is_file())
                self.assertTrue(record(1))
                self.assertFalse((self.state / issues.JOURNAL).exists())
                self.assertEqual(self.log.read_bytes().count(b"## "), 1)
                self.assertEqual(
                    [(self.state / name).read_bytes() for name in issues.LOGS[1:]],
                    snapshots[:-1],
                )

    def test_rotation(self):
        self.assertTrue(record(0))
        size = self.log.stat().st_size
        self.log.write_bytes(b"x" * (issues.LIMIT - size))
        self.assertTrue(record(1))
        self.assertEqual(self.log.stat().st_size, issues.LIMIT)
        self.assertTrue(record(2))
        self.assertTrue(record(1))
        self.assertNotIn(b"0000000000000001", self.log.read_bytes())
        for i in range(3, 9):
            self.log.write_bytes(bytes([i]) * issues.LIMIT)
            self.assertTrue(record(i))
        self.assertEqual(
            {p.name for p in self.state.iterdir()}, set(issues.LOGS + [issues.PLANS])
        )
        for i in range(1, 6):
            self.assertEqual(
                (self.state / issues.LOGS[i]).read_bytes(),
                bytes([9 - i]) * issues.LIMIT,
            )

    def test_refusal(self):
        self.assertFalse(issues.record_failure("secret\n", "team", "core_denied"))
        self.assertFalse(issues.record_failure("0" * 16, "unsafe", "core_denied"))
        self.assertFalse(issues.record_failure("0" * 16, "team", "unknown"))
        with patch("hc_issues.os.replace", side_effect=PermissionError):
            self.assertFalse(record(1))
        self.assertEqual(list(self.state.iterdir()), [])
        self.log.symlink_to(self.home / "unrelated")
        self.assertFalse(record(1))
        self.assertFalse((self.home / "unrelated").exists())
        self.log.unlink()
        self.state.chmod(0o755)
        self.assertFalse(record(1))

    def test_symlink_parent(self):
        (self.home / ".local").symlink_to(self.home)
        self.assertFalse(record(1))
        self.assertFalse((self.home / "state").exists())

    def test_fallback(self):
        self.assertEqual(issues.recover_pending(), 0)
        path = issues.fallback("1" * 16, "parallel", "tools_missing")
        self.assertEqual(path.parent, self.queue)
        data = (path / issues.LOG).read_bytes()
        self.assertIn(b"HC-TOOLS-001", data)
        self.assertIn(b"HC-LOG-RO-001", data)
        (path / issues.LOG).write_bytes(b"untrusted text")
        (path / issues.PLANS).write_bytes(b"untrusted text")
        with patch("hc_issues._merge", side_effect=PermissionError):
            self.assertEqual(issues.recover_pending(), 1)
        self.assertFalse((path / issues.VERIFIED).exists())
        self.assertEqual(issues.recover_pending(), 0)
        self.assertEqual(self.log.read_bytes(), data)
        self.assertNotIn(b"untrusted text", self.plans.read_bytes())
        self.assertEqual((path / issues.LOG).read_bytes(), b"untrusted text")
        self.assertTrue((path / issues.VERIFIED).is_file())
        self.log.write_bytes(b"aged out")
        self.assertEqual(issues.recover_pending(), 0)
        self.assertEqual(self.log.read_bytes(), b"aged out")

    def test_manifest_rejected(self):
        path = issues.fallback("2" * 16, "team", "state_denied")
        manifest = path / issues.MANIFEST
        original = manifest.read_bytes()
        for data in [
            original + b"extra",
            b"x" * 129,
            original.replace(b"team", b"external"),
            original.replace(b"Z", b"X"),
        ]:
            manifest.write_bytes(data)
            self.assertEqual(issues.recover_pending(), 1)
        manifest.unlink()
        manifest.symlink_to(path / issues.LOG)
        self.assertEqual(issues.recover_pending(), 1)
        self.assertFalse(self.log.exists())

    def test_pending_batch_and_duplicates(self):
        for i in (1, 1, 2):
            issues.fallback(f"{i:016x}", "council", "state_denied")
        with patch.object(issues, "BATCH", 1):
            for count in (2, 1, 0):
                self.assertEqual(issues.recover_pending(), count)
        self.assertEqual(self.log.read_bytes().count(b"## "), 2)

    def test_recovery(self):
        source = self.home / "run/issue-records"
        source.parent.mkdir(mode=0o700)
        source.mkdir(mode=0o700)
        files = {}
        for name in issues.DIGESTS:
            field = "now | wca586nv | Council" if name == issues.LOG else "P1"
            data = "".join(
                f"\n## {issue} | {field}\nfixture\n"
                for issue in ("HC-CORE-RO-001", "HC-LOG-RO-001")
            ).encode()
            path = source / name
            path.touch(mode=0o600)
            path.write_bytes(data)
            files[name] = data
        self.assertTrue(record(0))
        self.plans.write_bytes(self.plans.read_bytes() + b"updated plan\n")
        with (
            patch.object(issues, "SOURCE", source),
            patch.object(
                issues,
                "DIGESTS",
                {n: hashlib.sha256(d).hexdigest() for n, d in files.items()},
            ),
        ):
            with self.assertRaises(ValueError):
                issues.recover("../wrong")
            issues.recover(issues.LEGACY)
            before = self.log.read_bytes(), self.plans.read_bytes()
            issues.recover(issues.LEGACY)
            self.assertEqual(before, (self.log.read_bytes(), self.plans.read_bytes()))
            self.assertEqual(before[0].count(b"wca586nv"), 2)
            self.assertEqual(before[1].count(b"## "), 2)
            self.assertIn(b"updated plan", before[1])
            for name, data in files.items():
                self.assertEqual((source / name).read_bytes(), data)
            (source / issues.LOG).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                issues.recover(issues.LEGACY)
