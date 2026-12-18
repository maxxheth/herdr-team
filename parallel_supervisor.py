"""Survive coordinator death. Never retry a writer with unknown outcome."""

import ctypes
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import time
import traceback

from parallel_store import atomic, connect, plans, session, transaction


def git(root, *args):
    return sp.check_output(["git", "-C", root, *args], stdin=sp.DEVNULL)


def fingerprint(tree, base):
    if git(tree, "rev-parse", "HEAD").decode().strip() != base:
        raise ValueError("Unexpected HEAD change")
    digest = hashlib.sha256(
        git(tree, "diff", "--binary", "--no-ext-diff", "--no-textconv", base)
    )
    digest.update(
        git(
            tree, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", base
        )
    )
    paths = git(tree, "diff", "--name-only", "-z", base) + git(
        tree, "ls-files", "--others", "--exclude-standard", "-z"
    )
    files = sorted(set(os.fsdecode(paths).split("\0")) - {""})
    for name in files:
        f = tree / name
        digest.update(os.fsencode(name) + b"\0")
        if f.is_symlink():
            digest.update(os.fsencode(os.readlink(f)))
        elif f.is_file():
            digest.update(str(f.stat().st_mode).encode())
            with f.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
    return digest.hexdigest(), files


def worker(home, token):
    from parallel_provider import turn

    db = connect(home)
    sid, pid = db.execute(
        "SELECT s,id FROM attempts WHERE token=? AND state='started'", (token,)
    ).fetchone()
    p = next(p for p in plans(db, sid) if p["id"] == pid)
    cfg = session(db, sid)["config"]
    folder = home / "logs" / token
    tree = Path(p["tree"])
    phase = p["phase"]
    # A removed or revised approval must not silently authorize a later turn.
    from parallel_intake import discover

    source = Path(p["input"])
    current = discover([source], home / cfg["inbox"], Path(p["origin"]))
    if not any(
        row["revision"] == p["revision"] and row["id"] == pid and not row["error"]
        for row in current
    ):
        atomic(
            folder / "result.json",
            json.dumps(
                dict(
                    status="approval",
                    summary="Plan revision changed or approval removed",
                )
            ),
        )
        return
    if phase == "analyze" and not tree.exists():
        tree.parent.mkdir(parents=True, exist_ok=True)
        git(p["project"], "worktree", "add", "--detach", "--lock", tree, p["base"])
    if (
        tree.resolve() != tree
        or Path(os.fsdecode(git(tree, "rev-parse", "--show-toplevel")).strip()) != tree
    ):
        raise ValueError("Invalid workspace")
    before, _ = fingerprint(tree, p["base"])
    if before != p.get("digest", hashlib.sha256().hexdigest()):
        raise ValueError("Workspace drift since last transition")
    private_tmp = folder / "tmp"
    private_tmp.mkdir()
    os.environ["TMPDIR"] = str(private_tmp)
    answer = turn(p, phase, tree, folder, cfg)
    after, files = fingerprint(tree, p["base"])
    if phase in ("review", "analyze") and before != after:
        raise ValueError("Read-only turn modified workspace")
    answer.update(digest=after, files=files)
    atomic(folder / "result.json", json.dumps(answer))


def supervise(home, token, fd, repo_fd):
    os.fstat(fd)
    # PR_SET_CHILD_SUBREAPER on Linux. Adopt orphaned grandchildren even after setsid.
    if ctypes.CDLL(None).prctl(36, 1, 0, 0, 0):
        raise RuntimeError("Cannot supervise descendants")
    db = connect(home)
    with transaction(db):
        if not db.execute(
            "UPDATE attempts SET state='started' WHERE token=? AND state='intent'",
            (token,),
        ).rowcount:
            return
        sid = db.execute("SELECT s FROM attempts WHERE token=?", (token,)).fetchone()[0]
        cfg = session(db, sid)["config"]
        plan = next(p for p in plans(db, sid) if p.get("token") == token)
    folder = home / "logs" / token
    child = sp.Popen(
        [sys.executable, __file__, "worker", home, token], start_new_session=True
    )
    start = last = time.monotonic()
    size = 0
    result = None
    while child.poll() is None:
        now = time.monotonic()
        current = sum(f.stat().st_size for f in folder.glob("*") if f.is_file())
        if current != size:
            last, size = now, current
        if now - start > cfg["timeout"] or (cfg["idle"] and now - last > cfg["idle"]):
            os.killpg(child.pid, signal.SIGTERM)
            time.sleep(1)
            # Unreaped group leader prevents PID reuse.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            result = dict(
                status="uncertain",
                summary="Timeout or stalled output. Inspect permission prompts and surviving jobs.",
            )
            break
        time.sleep(0.15)
    try:
        while True:
            if not os.waitpid(-1, os.WNOHANG)[0]:
                if time.monotonic() - start > cfg["timeout"]:
                    result = dict(
                        status="uncertain",
                        summary="Surviving descendant. Reconcile before releasing reservations.",
                    )
                    break
                time.sleep(0.2)
    except ChildProcessError:
        pass
    if not result:
        if child.returncode:
            result = dict(
                status="uncertain",
                summary=f"Worker exited {child.returncode}. Check logs/{token}/supervisor.log",
            )
        else:
            result = json.loads((folder / "result.json").read_text())
            if (
                "digest" in result
                and result["digest"] != fingerprint(Path(plan["tree"]), plan["base"])[0]
            ):
                result = dict(
                    status="uncertain",
                    summary="Late workspace mutation after provider exit",
                )
    os.close(repo_fd)  # SQLite still owns the reservation until collection.
    result["ended"] = time.time()
    with transaction(db):
        db.execute(
            "UPDATE attempts SET state='done',result=? WHERE token=? AND state='started'",
            (json.dumps(result), token),
        )


if __name__ == "__main__":
    mode, root, key, *fds = sys.argv[1:]
    try:
        if mode == "worker":
            worker(Path(root), key)
        else:
            supervise(Path(root), key, int(fds[0]), int(fds[1]))
    except BaseException:
        traceback.print_exc()
        sys.exit(1)
