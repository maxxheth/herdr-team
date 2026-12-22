"""User-wide admission for Team and Parallel command coordinators on Linux.

Queue tickets are flock leases. Each owner executes its own command, so another
process never needs to read its project, grant, or command payload.
"""

from contextlib import contextmanager
import fcntl
import os
import re
import stat
import sys
import time

from hc_issues import _directory, _state
from hc_pressure import can_scale

WIDTH = 3
GROUPS = 4
BACKLOG = 3
SCALE_AFTER = 2.0
IDLE = 60.0
WAIT = 60.0
POLL = 0.05
AGE = 5.0
TICKET = re.compile(r"(wait|run)-(\d+)-(\d+)-([0-9a-f]{32})")


@contextmanager
def _registry():
    with _directory(_state(), create=True) as parent:
        try:
            os.mkdir("commands", 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        fd = os.open("commands", os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise PermissionError("unsafe command queue")
            yield fd
        finally:
            os.close(fd)


@contextmanager
def _locked(fd, deadline):
    while True:
        if time.monotonic() >= deadline:
            raise TimeoutError("queue timeout")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(min(0.01, POLL))
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _snapshot(fd):
    waiting, busy = [], set()
    for name in os.listdir(fd):
        match = TICKET.fullmatch(name)
        if not match:
            continue
        kind, number, since, key = match.groups()
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if kind == "run":
                    busy.add(int(number))
                elif time.monotonic_ns() - int(since) < WAIT * 1e9:
                    # A suspended owner can retain its lock past the queue deadline.
                    waiting.append((int(number), int(since), key))
            else:
                # A process exited without completing cleanup. Never replay it.
                os.unlink(name, dir_fd=fd)
        finally:
            os.close(handle)
    return waiting, busy


def _warm(fd, group):
    # The last completed command starts the group's idle period. There is
    # no resident daemon. Expired groups need fresh admission on next use.
    try:
        stamp = os.stat(f"idle-{group}", dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return stat.S_ISREG(stamp.st_mode) and 0 <= time.time() - stamp.st_mtime < IDLE


def _choose(fd, key):
    waiting, busy = _snapshot(fd)
    now = time.monotonic_ns()

    # Any ordinary request waiting five seconds joins the priority class.
    def order(ticket):
        priority, since, uid = ticket
        return (priority and now - since < AGE * 1e9, since, uid)

    if not waiting or min(waiting, key=order)[2] != key:
        return None
    used = {slot // WIDTH for slot in busy}
    cold = []
    for group in range(GROUPS):
        if group and group not in used and not _warm(fd, group):
            cold.append(group)
            continue
        for slot in range(group * WIDTH, (group + 1) * WIDTH):
            if slot not in busy:
                return slot
    if cold and (
        len(waiting) >= BACKLOG or now - min(t[1] for t in waiting) >= SCALE_AFTER * 1e9
    ):
        if can_scale():
            return cold[0] * WIDTH
    return None


@contextmanager
def reserve(key, phase):
    """Grant one global slot. Directory locking never spans command execution."""
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("invalid command id")
    start = time.monotonic_ns()
    deadline = start / 1e9 + WAIT
    priority = int(phase not in ("probe", "analyze"))
    name = f"wait-{priority}-{start}-{key}"
    with _registry() as fd:
        with _locked(fd, deadline):
            if any(n.endswith("-" + key) for n in os.listdir(fd)):
                raise FileExistsError("duplicate command")
            lease = os.open(name, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=fd)
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                os.close(lease)
                raise
        slot = None
        try:
            while True:
                with _locked(fd, deadline):
                    candidate = _choose(fd, key)
                    if time.monotonic() >= deadline:
                        raise TimeoutError("queue timeout")
                    if candidate is not None:
                        active = f"run-{candidate}-{start}-{key}"
                        os.rename(name, active, src_dir_fd=fd, dst_dir_fd=fd)
                        slot, name = candidate, active
                        break
                time.sleep(min(POLL, max(0, deadline - time.monotonic())))
            yield slot, (time.monotonic_ns() - start) // 1_000_000
        finally:
            try:
                with _locked(fd, time.monotonic() + 1):
                    if slot is not None and slot >= WIDTH:
                        marker = os.open(
                            f"idle-{slot // WIDTH}",
                            os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                            0o600,
                            dir_fd=fd,
                        )
                        try:
                            info = os.fstat(marker)
                            if (
                                not stat.S_ISREG(info.st_mode)
                                or info.st_nlink != 1
                                or info.st_uid != os.getuid()
                            ):
                                raise PermissionError("unsafe idle marker")
                            os.utime(marker)
                        finally:
                            os.close(marker)
                    os.unlink(name, dir_fd=fd)
            except OSError:
                # Closing the lease is sufficient for reclamation. Never replace
                # an executed command's outcome with an unlock/retry error.
                print(
                    "Command queue cleanup deferred until next admission.",
                    file=sys.stderr,
                )
            finally:
                os.close(lease)
