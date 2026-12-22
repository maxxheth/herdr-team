"""Offline admission and recovery checks across independent coordinator processes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import fcntl
import json
import multiprocessing as mp
import os
from pathlib import Path
import queue
import tempfile
import time
import unittest
from unittest.mock import patch

import hc_capacity as capacity
import hc_forward as forward
from test_hc_forward import request


def key():
    return os.urandom(16).hex()


def burst(events, release, phase, pressure):
    def work(_):
        with capacity.reserve(key(), phase) as (slot, wait):
            events.put((slot, wait))
            if not release.wait(10):
                raise TimeoutError("test release")

    with (
        patch.object(capacity, "can_scale", return_value=not pressure),
        ThreadPoolExecutor(5) as pool,
    ):
        list(pool.map(work, range(5)))


def abandon():
    with capacity.reserve(key(), "probe"):
        os._exit(17)


class Capacity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.registry = self.root / ".local/state/hc-agents/commands"
        self.ctx = mp.get_context("spawn")

    def full_primary(self, stack):
        for i in range(3):
            slot, _ = stack.enter_context(capacity.reserve(key(), "write"))
            self.assertEqual(slot, i)

    def load(self, pressure, peak):
        events = self.ctx.Queue()
        release = self.ctx.Event()
        jobs = [
            self.ctx.Process(target=burst, args=(events, release, phase, pressure))
            for phase in ("probe", "analyze", "write", "review")
        ]
        for job in jobs:
            job.start()
        try:
            active = [events.get(timeout=8)[0] for _ in range(peak)]
            self.assertEqual(sorted(active), list(range(peak)))
            with self.assertRaises(queue.Empty):
                events.get(timeout=0.25)
            self.assertEqual(len(list(self.registry.glob("run-*"))), peak)
        finally:
            release.set()
            for job in jobs:
                job.join(10)
                if job.is_alive():
                    job.kill()
                    job.join()
        self.assertTrue(all(job.exitcode == 0 for job in jobs))
        for _ in range(20 - peak):
            self.assertLess(events.get(timeout=2)[0], peak)
        self.assertFalse(list(self.registry.glob("run-*")))
        self.assertFalse(list(self.registry.glob("wait-*")))
        events.close()

    def test_mixed_process_burst(self):
        self.load(False, 12)

    def test_pressure_keeps_base_capacity(self):
        self.load(True, 3)

    def test_delay_warm_reuse_and_idle_retirement(self):
        with (
            ExitStack() as active,
            patch.object(capacity, "can_scale", return_value=True) as scale,
        ):
            self.full_primary(active)
            with capacity.reserve(key(), "review") as (slot, wait):
                self.assertEqual(slot, 3)
                self.assertGreaterEqual(wait, 2000)
            scale.assert_called_once()
            with capacity.reserve(key(), "write") as (slot, wait):
                self.assertEqual(slot, 3)
            scale.assert_called_once()
            stamp = time.time() - 61
            os.utime(self.registry / "idle-1", (stamp, stamp))
            with patch.object(capacity, "WAIT", 0.1), self.assertRaises(TimeoutError):
                with capacity.reserve(key(), "write"):
                    self.fail("idle coordinator still admitting")
        self.assertFalse(list(self.registry.glob("wait-*")))

    def test_probe_priority_and_aging(self):
        now = time.monotonic_ns()
        for seconds, expected in [(1, "probe"), (6, "write")]:
            waiting = [(1, now - seconds * 10**9, "write"), (0, now, "probe")]
            with patch.object(capacity, "_snapshot", return_value=(waiting, set())):
                self.assertEqual(capacity._choose(None, expected), 0)
                other = "probe" if expected == "write" else "write"
                self.assertIsNone(capacity._choose(None, other))

    def test_expired_owner_holding_wait_lock_does_not_block(self):
        with capacity._registry():
            pass
        since = time.monotonic_ns() - 61_000_000_000
        name = self.registry / f"wait-0-{max(0, since)}-{key()}"
        with name.open("x") as ticket, patch.object(capacity, "WAIT", 0.2):
            fcntl.flock(ticket, fcntl.LOCK_EX)
            with capacity.reserve(key(), "write") as (slot, _):
                self.assertEqual(slot, 0)
                self.assertTrue(name.exists())
        with capacity.reserve(key(), "write"):
            self.assertFalse(name.exists())

    def test_cleanup_failure_does_not_mask_completion(self):
        with (
            patch("hc_capacity.os.unlink", side_effect=PermissionError),
            patch("sys.stderr"),
        ):
            with capacity.reserve(key(), "probe"):
                pass
        with capacity.reserve(key(), "probe") as (slot, _):
            self.assertEqual(slot, 0)
            self.assertEqual(len(list(self.registry.glob("run-*"))), 1)

    def test_duplicate_in_flight(self):
        uid = key()
        with capacity.reserve(uid, "probe"), self.assertRaises(FileExistsError):
            with capacity.reserve(uid, "write"):
                self.fail("same request admitted twice")

    def test_stale_slot_reclaimed(self):
        owner = self.ctx.Process(target=abandon)
        owner.start()
        owner.join(10)
        self.assertEqual(owner.exitcode, 17)
        with capacity.reserve(key(), "write") as (slot, _):
            self.assertEqual(slot, 0)
            self.assertEqual(len(list(self.registry.glob("run-*"))), 1)

    def test_replay_never_executes_twice(self):
        def invoke(prompt, index):
            return request("ls") if index == 0 else dict(status="ok")

        with patch.object(
            forward, "execute", return_value=dict(exit_code=0, output="ok")
        ) as execute:
            forward.run(self.root, self.root, "probe", "task", invoke)
            with self.assertRaisesRegex(forward.ForwardError, "duplicate"):
                forward.run(self.root, self.root, "probe", "task", invoke)
            execute.assert_called_once()
        record = json.loads((self.root / "command-1.json").read_text())
        self.assertEqual(record["state"], "completed")
        self.assertRegex(record["request_id"], "^[0-9a-f]{32}$")
        self.assertIn("queue_ms", record)
        self.assertIn("execution_ms", record)

    def test_separate_deadlines(self):
        def check(root, phase, req, deadline):
            self.assertGreater(deadline - time.monotonic(), 29)
            return dict(exit_code=0, output="ok")

        def invoke(prompt, index):
            return request("ls") if index == 0 else dict(status="ok")

        with (
            ExitStack() as stack,
            patch.object(capacity, "can_scale", return_value=True),
            patch.object(forward, "execute", side_effect=check),
        ):
            self.full_primary(stack)
            with (
                patch.object(capacity, "WAIT", 0.1),
                self.assertRaisesRegex(forward.ForwardError, "queue timeout"),
            ):
                forward.run(self.root, self.root, "probe", "task", invoke)
            folder = self.root / "other"
            folder.mkdir()
            forward.run(self.root, folder, "probe", "task", invoke)
            record = json.loads((folder / "command-1.json").read_text())
            self.assertGreaterEqual(record["queue_ms"], 2000)
            self.assertEqual(record["coordinator"], 2)

    def test_unsafe_directory_fails_closed(self):
        self.registry.parent.mkdir(mode=0o700, parents=True)
        self.registry.symlink_to(self.root)
        with self.assertRaises(OSError):
            with capacity.reserve(key(), "review"):
                self.fail("unsafe queue")
