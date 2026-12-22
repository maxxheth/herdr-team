"""Nonblocking Linux resource checks for optional coordinator concurrency."""

import os
from pathlib import Path


def _read(path):
    return path.read_text(encoding="utf-8").strip()


def _optional(path):
    try:
        return _read(path)
    except FileNotFoundError:
        return None


def _headroom(total, available):
    return total >= available >= max(1 << 30, total * 0.15)


def _pressure_ok(directory, suffix=""):
    # PSI reports the percentage of time at least one task was stalled.
    for resource, threshold in (("cpu", 20), ("memory", 10)):
        data = _optional(directory / (resource + suffix))
        if data is not None:
            some = next(line for line in data.splitlines() if line.startswith("some "))
            fields = dict(field.split("=") for field in some.split()[1:])
            if not 0 <= float(fields["avg10"]) < threshold:
                return False
    return True


def _group_ok(group):
    quota = _optional(group / "cpu.max")
    if quota is not None:
        budget, period = quota.split()
        if int(period) <= 0 or (budget != "max" and int(budget) < 2 * int(period)):
            return False
    for name in ("memory.high", "memory.max"):
        limit = _optional(group / name)
        if limit not in (None, "max"):
            total = int(limit)
            if not _headroom(total, total - int(_read(group / "memory.current"))):
                return False
    return _pressure_ok(group, ".pressure")


def can_scale() -> bool:
    """Allow extra work only with spare CPU capacity and memory headroom."""
    try:
        proc = Path("/proc")
        cpus = os.cpu_count() or 0
        if cpus < 2 or len(os.sched_getaffinity(0)) < 2:
            return False
        if not 0 <= float(_read(proc / "loadavg").split()[0]) < cpus * 0.8:
            return False
        info = dict(line.split(":", 1) for line in _read(proc / "meminfo").splitlines())
        total = int(info["MemTotal"].split()[0]) * 1024
        available = int(info["MemAvailable"].split()[0]) * 1024
        if not _headroom(total, available) or not _pressure_ok(proc / "pressure"):
            return False

        root = Path("/sys/fs/cgroup")
        membership = _read(proc / "self/cgroup")
        if not membership:
            return False
        for line in membership.splitlines():
            if line.count(":") < 2:
                return False
            if line.startswith("0::"):
                path = Path(line[3:])
                if not path.is_absolute() or ".." in path.parts:
                    return False
                group = root / path.relative_to("/")
                # A parent slice may enforce a tighter limit than the leaf.
                if not _group_ok(root):
                    return False
                while group != root:
                    if _optional(group / "cgroup.controllers") is None:
                        return False
                    if not _group_ok(group):
                        return False
                    group = group.parent
                break
        return True
    except (AttributeError, OSError, ValueError, IndexError, KeyError, StopIteration):
        return False
