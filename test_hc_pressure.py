import unittest
from unittest.mock import patch

from hc_pressure import can_scale


class PressureTests(unittest.TestCase):
    def setUp(self):
        self.parent = "/sys/fs/cgroup/users/"
        self.leaf = self.parent + "session/"
        self.files = {
            "/proc/loadavg": "1.5 2 3 4/100 999",
            "/proc/meminfo": "MemTotal: 8388608 kB\nMemAvailable: 4194304 kB",
            "/proc/self/cgroup": "0::/users/session",
            "/proc/pressure/cpu": "some avg10=0.75 avg60=0.05",
            self.parent + "cgroup.controllers": "cpu memory",
            self.leaf + "cgroup.controllers": "",
            self.leaf + "cpu.max": "max 100000",
            self.leaf + "memory.max": "max",
        }
        for target, options in (
            ("_read", {"side_effect": self.read}),
            ("os.cpu_count", {"return_value": 8}),
            ("os.sched_getaffinity", {"return_value": {0, 1, 2, 3}}),
        ):
            mock = patch("hc_pressure." + target, **options)
            mock.start()
            self.addCleanup(mock.stop)

    def read(self, path):
        if str(path) not in self.files:
            raise FileNotFoundError(path)
        return self.files[str(path)]

    def test_host_only_without_psi(self):
        self.files["/proc/self/cgroup"] = "1:cpu:/users"
        del self.files["/proc/pressure/cpu"]
        self.assertTrue(can_scale())

    def test_cpu_capacity(self):
        self.assertTrue(can_scale())
        with patch("hc_pressure.os.sched_getaffinity", return_value={0}):
            self.assertFalse(can_scale())
        self.files[self.parent + "cpu.max"] = "200000 100000"
        self.assertTrue(can_scale())
        self.files[self.parent + "cpu.max"] = "199999 100000"
        self.assertFalse(can_scale())

    def test_namespaced_root_limit(self):
        self.files["/proc/self/cgroup"] = "0::/"
        self.files["/sys/fs/cgroup/cpu.max"] = "100000 100000"
        self.assertFalse(can_scale())

    def test_host_load_and_stalls(self):
        for key, value in (
            ("/proc/loadavg", "6.4 0 0"),
            ("/proc/pressure/cpu", "some avg10=20.00"),
            (self.parent + "cpu.pressure", "some avg10=25"),
            (self.leaf + "memory.pressure", "some avg10=10"),
            ("/proc/meminfo", "MemTotal: 8388608 kB\nMemAvailable: 1048576 kB"),
        ):
            with self.subTest(key=key), patch.dict(self.files, {key: value}):
                self.assertFalse(can_scale())

    def test_memory_limits(self):
        for path in (self.parent + "memory.high", self.parent + "memory.max"):
            with self.subTest(path=path), patch.dict(self.files, {path: str(4 << 30)}):
                self.assertFalse(can_scale())  # Missing usage for a finite limit.
                self.files[self.parent + "memory.current"] = str(3 << 30)
                self.assertTrue(can_scale())
                self.files[self.parent + "memory.current"] = str((3 << 30) + 1)
                self.assertFalse(can_scale())

    def test_invalid_metrics_and_unresolved_group(self):
        for key in (
            "/proc/meminfo",
            "/proc/loadavg",
            self.leaf + "cpu.max",
            "/proc/pressure/cpu",
        ):
            with self.subTest(key=key), patch.dict(self.files, {key: "bad"}):
                self.assertFalse(can_scale())
        del self.files[self.parent + "cgroup.controllers"]
        self.assertFalse(can_scale())
