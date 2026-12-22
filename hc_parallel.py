"""Execute independent, approved plans with a local transactional registry."""

import argparse
import errno
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import sys
import time
import uuid

from hc_preflight import state_blocked
from parallel_intake import discover, classify
from parallel_engine import (
    DEFAULT,
    PROFILES,
    FINISHED,
    config,
    initialize,
    launch,
    metrics,
    tick,
    choices,
    release,
    validate_provider_config,
)
from parallel_store import (
    atomic,
    connect,
    lock,
    transaction,
    save,
    plans,
    session,
    transition,
)
from parallel_report import dashboard, report

HOME = Path.home() / ".local/state/hc-agents/parallel"


def cli():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--session", help="Session ID, defaults to latest")
    ap.add_argument("--profile", choices=PROFILES)
    ap.add_argument("--max-concurrent", type=int)
    ap.add_argument("--all-approved", action="store_true")
    ap.add_argument(
        "--include-new",
        action="store_true",
        help="Rescan approved inbox during this batch (once per poll, until idle)",
    )
    ap.add_argument(
        "--refresh-config",
        action="store_true",
        help="Reload policy on resume of a drained session",
    )
    group = ap.add_mutually_exclusive_group()
    for name in (
        "init",
        "dry-run",
        "status",
        "sessions",
        "report",
        "pause",
        "stop",
        "resume",
        "archive",
        "prune-logs",
    ):
        group.add_argument("--" + name, action="store_true")
    group.add_argument("--inspect", metavar="PLAN")
    group.add_argument(
        "--resolve",
        metavar="TOKEN",
        help="Certify uncertain worker and descendants stopped, mark attempt failed and release resources",
    )
    args = ap.parse_args()
    if any(
        v is not None and not v.strip()
        for v in [*args.paths, args.session, args.inspect, args.resolve]
    ):
        ap.error("Empty paths or identifiers are not allowed")
    args.paths = list(map(Path, args.paths))
    if args.refresh_config and not args.resume:
        ap.error("--refresh-config requires --resume")
    if os.getenv("HERDR_MANAGED_JOB") and not (
        args.status or args.report or args.inspect
    ):
        ap.error("Managed workers cannot start or control sessions")
    if any((args.paths, args.all_approved, args.include_new)) and any(
        (
            args.session,
            args.status,
            args.sessions,
            args.inspect,
            args.report,
            args.pause,
            args.stop,
            args.resume,
            args.archive,
            args.resolve,
            args.prune_logs,
            args.init,
        )
    ):
        ap.error("Do not mix a new selection with a session command")
    if args.paths and (args.all_approved or args.include_new):
        ap.error("Choose explicit paths or inbox")
    return args


def setup():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        HOME.is_symlink()
        or HOME.stat().st_uid != os.getuid()
        or HOME.stat().st_mode & 0o077
    ):
        raise ValueError(f"Require private directory (0700) {HOME}")
    for name in ("plans/drafts", "plans/approved", "sessions", "logs", "reports"):
        (HOME / name).mkdir(parents=True, exist_ok=True)


def preview(rows, c):
    classify(rows)
    print(
        "Detached worktrees at pinned HEAD. Shared repository and named resources serialize."
    )
    print(json.dumps(dict(config=c, observed=metrics(HOME)), indent=2))
    seen = set()
    while rows:
        ready = [p for p in rows if p["error"] or set(p["deps"]) <= seen]
        for p in ready:
            p["phase"] = "write"
            print(
                json.dumps(
                    dict(
                        id=p["id"],
                        classification=p["classification"],
                        blocker=p["error"],
                        project=p["project"],
                        base=p["base"],
                        priority=p["priority"],
                        candidates=choices(p, c),
                        review=p["review"],
                        deps=p["deps"],
                        resources=p["resources"],
                    )
                )
            )
            rows.remove(p)
            seen.add(p["id"])


def add(db, s, rows):
    old = plans(db, s["id"])
    fresh = []
    for p in rows:
        prev = db.execute(
            "SELECT s FROM plans WHERE id=? AND revision=?", (p["id"], p["revision"])
        ).fetchone()
        if prev:
            if prev[0] != s["id"]:
                print(f"Already registered {p['id']} in {prev[0]}", flush=True)
            continue
        if any(r["id"] == p["id"] for r in old):
            print("Ignoring revised active ID", p["id"], flush=True)
            continue
        fresh.append(p)
    classify(old + fresh)
    for p in fresh:
        initialize(p, HOME, s["id"])
    save(db, s, fresh)
    return fresh


def display(s, rows, full=False):
    return (report if full else dashboard)(s, rows, metrics(HOME))


def drive(db, sid, inbox):
    requested = None

    def drain(sig, frame):
        nonlocal requested
        requested = "PAUSING"

    signal.signal(signal.SIGTERM, drain)
    signal.signal(signal.SIGINT, drain)
    children = []
    stamp = 0
    previous = None
    while True:
        children = [child for child in children if child.poll() is None]
        if inbox and not requested:
            fresh = discover([], inbox, Path.cwd())
            with transaction(db):
                current = session(db, sid)
                if current["state"] == "RUNNING":
                    add(db, current, fresh)
        s, rows, jobs = tick(db, HOME, sid, requested)
        for token, handle, repo_handle in jobs:
            try:
                children.append(launch(HOME, token, handle, repo_handle))
            except OSError as exc:
                handle.close()
                repo_handle.close()
                print("Launch failed", exc, file=sys.stderr)
        signature = [p["state"] for p in rows]
        if (
            signature != previous
            or time.monotonic() - stamp >= s["config"]["report_interval"]
            or s["end"]
        ):
            print(display(s, rows), flush=True)
            previous = signature
            stamp = time.monotonic()
        if s["end"]:
            path = HOME / "reports" / (sid + ".md")
            atomic(path, display(s, rows, True))
            print(path)
            return int(any(p["state"] not in FINISHED for p in rows))
        time.sleep(s["config"]["poll"])


def main():
    os.umask(0o077)
    args = cli()
    if args.dry_run:
        c = config(HOME, args)
        preview(discover(args.paths, HOME / c["inbox"], Path.cwd()), c)
        return 0
    try:
        setup()
        db = connect(HOME)
    except OSError as exc:
        if exc.errno not in (errno.EACCES, errno.EROFS, errno.EPERM):
            raise
        state_blocked("parallel")
    except sqlite3.OperationalError:
        if os.access(HOME, os.W_OK | os.X_OK):
            raise
        state_blocked("parallel")
    if args.sessions:
        for (body,) in db.execute("SELECT body FROM sessions ORDER BY rowid DESC"):
            prior = json.loads(body)
            print(prior["id"], prior["state"], time.ctime(prior["start"]))
        return 0
    if args.init:
        if not (HOME / "config.json").exists():
            atomic(
                HOME / "config.json",
                json.dumps(
                    {k: v for k, v in DEFAULT.items() if k != "concurrent"}, indent=2
                )
                + "\n",
            )
        print(HOME)
        return 0
    if args.prune_logs:
        cutoff = time.time() - 86400 * config(HOME, args)["retention_days"]
        for (token,) in db.execute(
            "SELECT token FROM attempts WHERE state='collected' AND started<?",
            (cutoff,),
        ):
            folder = HOME / "logs" / token
            if folder.is_dir() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder)
        return 0
    if any(
        (
            args.status,
            args.sessions,
            args.inspect,
            args.report,
            args.pause,
            args.stop,
            args.resume,
            args.archive,
            args.resolve,
        )
    ):
        with transaction(db):
            s = session(db, args.session)
            sid = s["id"]
            rows = plans(db, sid)
            if args.status or args.report:
                print(display(s, rows, args.report))
                return 0
            if args.inspect:
                print(
                    json.dumps(
                        next(p for p in rows if p["id"] == args.inspect), indent=2
                    )
                )
                return 0
            if args.pause or args.stop:
                if not s["end"]:
                    s["state"] = "PAUSING" if args.pause else "STOPPING"
                    save(db, s)
                    print(s["state"], sid)
                    return 0
                if not args.stop:
                    raise ValueError("Already inactive")
    else:
        if args.session:
            raise ValueError("--session requires a control or query option")
        c = config(HOME, args)
        inbox = HOME / c["inbox"]
        rows = discover(args.paths, inbox, Path.cwd())
        sid = uuid.uuid4().hex
        s = dict(id=sid, start=time.time(), end=None, config=c, state="RUNNING", peak=0)
        with transaction(db):
            if not add(db, s, rows):
                db.execute("DELETE FROM sessions WHERE s=?", (sid,))
                print("No new plans")
                return 0
        print("Session", sid, flush=True)
        with lock(HOME / "sessions" / sid / "coordinator.lock"):
            return drive(db, sid, inbox if args.include_new else None)
    with lock(HOME / "sessions" / sid / "coordinator.lock"):
        with transaction(db):
            s = session(db, sid)
            rows = plans(db, sid)
            if args.resolve:
                p = next(p for p in rows if p.get("uncertain") == args.resolve)
                with lock(HOME / "logs" / args.resolve / "lock"):
                    db.execute(
                        "UPDATE attempts SET state='resolved' WHERE token=?",
                        (p.pop("uncertain"),),
                    )
                    release(db, sid, p)
                    transition(p, "FAILED", "Operator confirmed termination")
            elif args.archive:
                for p in rows:
                    if p["state"] == "COMPLETED":
                        transition(p, "ARCHIVED")
            elif args.stop:
                for p in rows:
                    if p["state"] == "PAUSED" or p["state"].startswith("BLOCKED"):
                        transition(p, "CANCELLED")
                s["state"] = "STOPPED"
            elif args.resume:
                if s["state"] == "STOPPED":
                    raise ValueError("Stopped session cannot resume")
                if args.refresh_config:
                    if not s["end"]:
                        raise ValueError("Drain session before refreshing policy")
                    s["config"] = config(HOME, args)
                validate_provider_config(s["config"])
                if s["end"]:
                    s.update(state="RUNNING", end=None)
                for p in rows:
                    if not p["error"] and p["state"] in (
                        "PAUSED",
                        "BLOCKED_RESOURCE",
                        "BLOCKED_DEPENDENCY",
                        "BLOCKED_PERMISSION",
                    ):
                        transition(p, "QUEUED")
            save(db, s, rows)
        if args.resume:
            return drive(db, sid, None)
        print(display(s, rows))
        return 0


def run():
    try:
        return main()
    except (
        ValueError,
        OSError,
        KeyError,
        StopIteration,
        sqlite3.Error,
        RuntimeError,
    ) as exc:
        print(
            "Parallel stopped.", str(exc) or "Unknown plan or attempt", file=sys.stderr
        )
        return 2


if __name__ == "__main__":
    sys.exit(run())
