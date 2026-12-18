"""Single user, local disk. Registry transactions never span model calls."""

import contextlib
import fcntl
import json
import os
import sqlite3
import time


def connect(home):
    db = sqlite3.connect(home / "registry.db", timeout=15, isolation_level=None)
    db.execute("PRAGMA foreign_keys=ON")
    if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
        raise RuntimeError("Local SQLite WAL required")
    db.execute("PRAGMA synchronous=FULL")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1):
        raise RuntimeError("Unsupported registry version")
    if not version:
        db.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS sessions(s TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS plans(
          s TEXT REFERENCES sessions, id TEXT, revision TEXT, body TEXT NOT NULL,
          PRIMARY KEY(s,id), UNIQUE(id,revision));
        CREATE TABLE IF NOT EXISTS reservations(
          resource TEXT PRIMARY KEY, s TEXT, id TEXT,
          FOREIGN KEY(s,id) REFERENCES plans);
        CREATE TABLE IF NOT EXISTS attempts(
          token TEXT PRIMARY KEY, s TEXT, id TEXT, state TEXT, slots TEXT,
          started REAL, result TEXT, FOREIGN KEY(s,id) REFERENCES plans);
        CREATE INDEX IF NOT EXISTS active ON attempts(state);
        PRAGMA user_version=1;
        COMMIT;
        """)
    return db


@contextlib.contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def lock(path):
    # Never unlink a lock inode or explicitly unlock a shared file description.
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = path.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        handle.close()
        raise
    return handle


def session(db, sid=None):
    row = (
        db.execute("SELECT body FROM sessions WHERE s=?", (sid,)).fetchone()
        if sid
        else db.execute(
            "SELECT body FROM sessions ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
    )
    if not row:
        raise ValueError("No matching session")
    return json.loads(row[0])


def plans(db, sid):
    return [
        json.loads(r[0])
        for r in db.execute("SELECT body FROM plans WHERE s=? ORDER BY rowid", (sid,))
    ]


def save(db, s, rows=()):
    db.execute(
        "INSERT INTO sessions VALUES(?,?) ON CONFLICT(s) DO UPDATE SET body=excluded.body",
        (s["id"], json.dumps(s)),
    )
    for p in rows:
        db.execute(
            "INSERT INTO plans VALUES(?,?,?,?) ON CONFLICT(s,id) DO UPDATE SET body=excluded.body",
            (s["id"], p["id"], p["revision"], json.dumps(p)),
        )


def transition(p, state, message=""):
    if (p.get("state"), p.get("blocker")) == (state, message):
        return
    p.update(state=state, blocker=message)
    p["history"].append(
        dict(time=time.time(), state=state, phase=p["phase"], message=message)
    )


def atomic(path, content):
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    with temp.open("w") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
