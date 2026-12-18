"""Private Herdr preflight incidents and one explicit historical import (Linux)."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import time


LOG = "issues.md"
PLANS = "open-issues.md"
LOGS = [LOG] + [f"{LOG}.{i}" for i in range(1, 6)]
LIMIT = 1 << 20
LEGACY = "wca586nv"
SOURCE = Path("/tmp/hc-council-wca586nv/issue-records")
# Pin both reviewed sanitized files. Never import arbitrary provider output.
DIGESTS = {
    LOG: "c02ebcea42982fae0ead2e933a902a7360ed1c7b07d37ad68b20dd6467f9a171",
    PLANS: "0b24d6f07817931c031614a78bdfe0f3773c20b9fb582ae6934d0ab1866975c2",
}
FAILURES = {
    "core_denied": (
        "HC-CORE-RO-001",
        "Core access denied",
        "Check registry and lock access without creating another registry. "
        "Verify denied and permitted access with fixtures. Restore original access settings if needed.",
    ),
    "state_denied": (
        "HC-LOG-RO-001",
        "Private issue state inaccessible",
        "Check ownership and narrowly scoped state access. Verify rotation and readback in fixtures. "
        "Avoid exposing private records. Restore previous access settings if needed.",
    ),
    "core_unavailable": (
        "HC-CORE-UNAVAILABLE-001",
        "Core unavailable",
        "Inspect existing Core status before restarting to avoid duplicate jobs. "
        "Verify timeout and healthy fixtures. Restore previous Core settings if needed.",
    ),
    "job_failed": (
        "HC-MCP-INCOMPLETE-001",
        "The coordinator did not produce a successful final report",
        "Review private job logs and repository changes, check for surviving jobs before retrying. "
        "Separate substantive review findings from infrastructure failures. "
        "Verify resolution with a simulated job. Disable the integration to roll back.",
    ),
    "tools_missing": (
        "HC-TOOLS-001",
        "Required command unavailable",
        "Review command discovery and approved installation paths to avoid untrusted tools. "
        "Verify missing and present fixtures. Restore prior paths if needed.",
    ),
}


def _require(condition):
    if not condition:
        raise ValueError("unsafe or unverifiable incident state")


@contextmanager
def _directory(path, private_levels=1, create=False):
    """Walk via directory descriptors so no component follows a symlink."""
    _require(path.is_absolute() and ".." not in path.parts)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for i, part in enumerate(path.parts[1:], 1):
            if create and i >= len(path.parts) - 3:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    os.fsync(fd)
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if i >= len(path.parts) - private_levels:
                info = os.fstat(fd)
                _require(
                    info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700
                )
        yield fd
    finally:
        os.close(fd)


def _read(fd, name, limit=None, *, missing=b""):
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return missing
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(handle)
        _require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == 0o600
        )
        _require(limit is None or info.st_size <= limit)
        data = stream.read(-1 if limit is None else limit + 1)
        _require(len(data) == info.st_size)
        return data


def _replace(fd, name, data):
    temp = ".incident-" + secrets.token_hex(12)
    handle = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(handle)
        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
        _require(_read(fd, name) == data)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


JOURNAL = ".issues-rotation"
LOCK_WAIT = 0.5


def _lock(fd):
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _finish_rotation(fd, logs, journal):
    # Keep the source intact until its destination and next step are durable.
    # A crash before the checkpoint simply repeats the same atomic copy.
    _require(len(journal) > 1 and journal[:1] in b"012345")
    step, entry = int(journal[:1]), journal[1:]
    for i in range(step, 0, -1):
        if logs[i - 1]:
            _replace(fd, LOGS[i], logs[i - 1])
        _replace(fd, JOURNAL, str(i - 1).encode() + entry)
    _replace(fd, LOG, entry)
    os.unlink(JOURNAL, dir_fd=fd)
    os.fsync(fd)


def _merge(path, records, create=False):
    with _directory(path, create=create) as fd:
        _lock(fd)
        logs = [_read(fd, name, LIMIT) for name in LOGS]
        journal = _read(fd, JOURNAL, LIMIT + 1, missing=None)
        if journal is not None:
            _finish_rotation(fd, logs, journal)
            logs = [_read(fd, name, LIMIT) for name in LOGS]
        plans = original = _read(fd, PLANS)
        additions = b""
        for issue, run, entry, plan in records:
            prefix = b"## " + issue.encode() + b" | "
            key = b" | " + run.encode() + b" | "
            if any(
                line.startswith(prefix) and key in line
                for log in logs
                for line in log.splitlines()
            ):
                # We write plans before log entries. A later, manual closure
                # must survive re-import of the same historical occurrence.
                continue
            additions += entry
            if not any(line.startswith(prefix) for line in plans.splitlines()):
                plans += plan
        if plans != original:
            _replace(fd, PLANS, plans)
        if additions:
            _require(len(additions) <= LIMIT)
            if len(logs[0]) + len(additions) > LIMIT:
                journal = b"5" + additions
                _replace(fd, JOURNAL, journal)
                _finish_rotation(fd, logs, journal)
            else:
                _replace(fd, LOG, logs[0] + additions)


TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MANIFEST = "incident.v1"
VERIFIED = "verified.v1"
BATCH = 16


def _incident(run, mode, code, stamp):
    _require(isinstance(run, str) and re.fullmatch("[0-9a-f]{16}", run))
    _require(mode in ("team", "parallel", "council") and code in FAILURES)
    issue, evidence, remedy = FAILURES[code]
    stage = (
        "MCP completion. Expected a successful final report"
        if code == "job_failed"
        else "preflight. Expected prerequisites available"
    )

    entry = (
        f"\n## {issue} | {stamp} | {run} | {mode} | version unknown\n"
        f"Open, P1. Run {mode} {stage}. "
        f"{evidence}. Cause unverified. No automatic retry or bypass.\n"
    )
    plan = f"\n## {issue} | P1 | open, pending review\n{evidence}. {remedy}\n"
    return issue, run, entry.encode(), plan.encode()


def _state():
    return Path.home() / ".local/state/hc-agents"


def advisories(directory):
    """Only report predefined operational categories, never job or log contents."""
    try:
        with _directory(directory) as fd:
            plans = _read(fd, PLANS, LIMIT)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return None
    known = {issue.encode(): (issue, remedy) for issue, _, remedy in FAILURES.values()}
    result = {}
    for line in plans.splitlines():
        if line.startswith(b"## "):
            key = line[3:].partition(b" | ")[0]
            if key in known:
                issue, remedy = known[key]
                result[issue] = remedy
            else:
                result["other"] = "Check additional open issues from the trusted host."
    return [{"id": key, "action": value} for key, value in result.items()]


def record_failure(run_id, mode, code):
    """Return True only for a verified central record."""
    try:
        stamp = datetime.now(timezone.utc).strftime(TIME_FORMAT)
        _merge(_state(), [_incident(run_id, mode, code, stamp)], create=True)
        return True
    except (OSError, ValueError, TypeError, RuntimeError):
        return False


def _queue():
    # Separate test homes and other profiles even when the Unix uid is shared.
    profile = hashlib.sha256(os.fsencode(_state())).hexdigest()[:16]
    return Path("/tmp") / f"hc-issues-{os.geteuid()}-{profile}"


def _records(run, mode, code, stamp):
    records = [_incident(run, mode, code, stamp)]
    if code != "state_denied":
        records.append(_incident(run, mode, "state_denied", stamp))
    return records


def fallback(run_id, mode, code):
    """Publish a small fixed-format manifest only after writing both originals."""
    try:
        stamp = datetime.now(timezone.utc).strftime(TIME_FORMAT)
        records = _records(run_id, mode, code, stamp)
        manifest = f"{run_id} {mode} {code} {stamp}\n".encode("ascii")
        queue = _queue()
        try:
            queue.mkdir(mode=0o700)
        except FileExistsError:
            pass
        with _directory(queue) as root:
            name = "hc-issues-" + secrets.token_hex(12)
            os.mkdir(name, 0o700, dir_fd=root)
            os.fsync(root)
            path = queue / name
            _merge(path, records)
            with _directory(path, private_levels=2) as fd:
                _replace(fd, MANIFEST, manifest)
            return path
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def _parse(data):
    _require(data.endswith(b"\n"))
    run, mode, code, stamp = data[:-1].decode("ascii").split(" ")
    parsed = datetime.strptime(stamp, TIME_FORMAT)
    _require(parsed.strftime(TIME_FORMAT) == stamp)
    return _records(run, mode, code, stamp)


def recover_pending() -> int:
    """Count failures or deferred records. Never import contents of Markdown files."""
    failures = attempts = 0
    try:
        queue = _queue()
        with _directory(queue) as root, os.scandir(root) as children:
            for child in children:
                if not re.fullmatch("hc-issues-[0-9a-f]{24}", child.name):
                    continue
                try:
                    with _directory(queue / child.name, private_levels=2) as fd:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        data = _read(fd, MANIFEST, 128)
                        marker = hashlib.sha256(data).hexdigest().encode()
                        if receipt := _read(fd, VERIFIED, 64):
                            _require(receipt == marker)
                            continue
                        records = _parse(data)
                        if attempts >= BATCH:
                            failures += 1
                            continue
                        attempts += 1
                        _merge(_state(), records, create=True)
                        _replace(fd, VERIFIED, marker)
                except (OSError, ValueError, RuntimeError):
                    failures += 1
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RuntimeError):
        failures += 1
    return failures


def recover(run):
    _require(run == LEGACY)
    with _directory(SOURCE, private_levels=2) as fd:
        files = {}
        for name, digest in DIGESTS.items():
            data = _read(fd, name, 4096)
            _require(hashlib.sha256(data).hexdigest() == digest)
            files[name] = [b"\n## " + block for block in data.split(b"\n## ")[1:]]
    records = []
    for code, entry, plan in zip(
        ("core_denied", "state_denied"), files[LOG], files[PLANS], strict=True
    ):
        issue = FAILURES[code][0]
        prefix = f"\n## {issue} | ".encode()
        _require(
            entry.startswith(prefix)
            and plan.startswith(prefix)
            and f" | {run} | ".encode() in entry.splitlines()[1]
        )
        records.append((issue, run, entry, plan))
    _merge(_state(), records, create=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--recover", choices=[LEGACY])
    group.add_argument("--recover-pending", action="store_true")
    args = parser.parse_args()
    if args.recover_pending:
        if remaining := recover_pending():
            parser.exit(
                1,
                f"{remaining} imports pending. Check state access and repeat if the batch limit was reached.\n",
            )
        print("No pending imports in this account's current queue.")
        parser.exit(0)
    try:
        recover(args.recover)
    except (OSError, ValueError, RuntimeError):
        parser.exit(
            1,
            "Issue recovery failed. Check source integrity and private state access. Originals retained.\n",
        )
    print(
        "Verified both central incident records. Current plans and originals retained."
    )
