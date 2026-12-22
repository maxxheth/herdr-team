"""Deterministic scheduling. The session driver owns transitions, SQLite arbitrates sessions."""

from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time
import uuid

from parallel_store import lock, transition, transaction, plans, session, save
from parallel_intake import classify
from hc_team import repository_lock

PROFILES = {"conservative": 1, "balanced": 3, "high": 6}
DEFAULT = dict(
    profile="balanced",
    concurrent=3,
    limits=dict(codex=3, claude=1),
    providers=["codex"],
    reserve={},
    affinity={},
    coordinator="codex",
    max_agents=0,
    depth=0,
    retries=1,
    repairs=1,
    timeout=3600,
    idle=0,
    disk_mb=2048,
    memory_mb=1024,
    max_load=0,
    poll=1,
    report_interval=60,
    retention_days=30,
    inbox="plans/approved",
)
FINISHED = {"COMPLETED", "ARCHIVED"}
ACTIVE = {"ANALYZING", "RUNNING", "REVIEWING", "REMEDIATING"}
PHASES = dict(
    analyze="ANALYZING", write="RUNNING", review="REVIEWING", repair="REMEDIATING"
)


def validate_provider_config(settings):
    for key in ("providers", "limits", "reserve", "affinity"):
        values = settings.get(key, DEFAULT[key])
        if not isinstance(values, type(DEFAULT[key])):
            raise ValueError(f"Invalid provider setting {key}")
        if key == "affinity":
            values = values.values()
        if "agy" in values:
            field = key + (".agy" if key in ("limits", "reserve") else "")
            raise ValueError(
                f"Retired agy in {field}. Update Parallel config and refresh "
                "the drained session before resuming."
            )


def config(home, args):
    path = home / "config.json"
    raw = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(raw, dict) or raw.keys() - DEFAULT.keys():
        raise ValueError("Invalid config keys")
    validate_provider_config(raw)
    c = DEFAULT | raw
    c["profile"] = args.profile or c["profile"]
    if not isinstance(c["profile"], str) or c["profile"] not in PROFILES:
        raise ValueError("Invalid profile")
    c["concurrent"] = (
        args.max_concurrent
        if args.max_concurrent is not None
        else PROFILES[c["profile"]]
        if args.profile
        else raw.get("concurrent", PROFILES[c["profile"]])
    )
    for k, v in DEFAULT.items():
        if type(c[k]) is not type(v) or (type(v) is int and c[k] < 0):
            raise ValueError(f"Invalid config {k}")
    if (
        not all(c[k] for k in ("concurrent", "poll", "timeout", "report_interval"))
        or c["depth"] > 1
        or c["max_agents"] > 5
    ):
        raise ValueError("Invalid limits")
    if (
        c["coordinator"] != "codex"
        or "codex" not in c["providers"]
        or not all(isinstance(k, str) for k in c["providers"])
        or not set(c["providers"]) <= DEFAULT["limits"].keys()
    ):
        raise ValueError("Require codex and only supported providers")
    if (
        any(v not in c["providers"] for v in c["affinity"].values())
        or not c["inbox"].strip()
    ):
        raise ValueError("Invalid provider affinity or inbox")
    for key in ("limits", "reserve"):
        if any(
            k not in DEFAULT["limits"] or type(v) is not int or v < 0
            for k, v in c[key].items()
        ):
            raise ValueError("Invalid provider budgets")
    return c


def metrics(home):
    mem = next(
        int(line.split()[1]) // 1024
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )
    disk = shutil.disk_usage(home if home.exists() else home.anchor)
    return dict(
        memory_mb=mem,
        disk_mb=disk.free // 1048576,
        load_1m=round(os.getloadavg()[0], 2),
    )


def choices(p, c):
    if p["phase"] == "analyze":
        return [c["coordinator"]]
    if p["phase"] == "review":
        return [p["review"]]
    if p.get("assigned"):
        return [p["assigned"]]
    if p["provider"] != "auto":
        return [p["provider"]]
    return list(
        dict.fromkeys(
            k
            for k in (
                c["affinity"].get(p["project"]),
                p.get("preferred"),
                *c["providers"],
            )
            if k in c["providers"] and k not in p.get("offline", [])
        )
    )


def budget(p, k, c):
    if k == "team":
        return dict.fromkeys(DEFAULT["limits"], 3)
    native = k == "codex" and p["phase"] in ("write", "repair") and c["depth"]
    return {k: 1 + (c["max_agents"] if native else 0)}


def initialize(p, home, sid):
    p["team_version"] = 2
    p.update(
        phase="analyze",
        history=[],
        turns=[],
        retries=0,
        repairs=0,
        assigned="",
        summary="",
        evidence="",
        findings="",
        files=[],
        tree=str(home / "sessions" / sid / "trees" / p["id"]),
    )
    if not p["error"]:
        transition(p, "APPROVED")
    transition(p, "PENDING")
    if p["error"]:
        transition(
            p,
            "BLOCKED_DEPENDENCY" if "depend" in p["error"] else "AWAITING_APPROVAL",
            p["error"],
        )
    else:
        transition(p, "QUEUED")


def release(db, sid, p):
    db.execute("DELETE FROM reservations WHERE s=? AND id=?", (sid, p["id"]))


def harvest(db, home, s, p):
    token = p["token"]
    state, raw = db.execute(
        "SELECT state,result FROM attempts WHERE token=?", (token,)
    ).fetchone()
    try:
        with lock(home / "logs" / token / "lock"):
            pass
    except BlockingIOError:
        return
    if state != "done":
        result = dict(
            status="unavailable" if state == "intent" else "uncertain",
            summary=f"Lost supervisor ({state}) {token}",
        )
    else:
        result = json.loads(raw)
    status = result["status"]
    note = result["summary"]
    turn = p["turns"][-1]
    turn.update(
        end=result.get("ended", time.time()),
        status=status,
        message=note,
        evidence=result.get("evidence", ""),
    )
    p.pop("token")
    p["files"] = result.get("files", p["files"])
    if "digest" in result:
        p["digest"] = result["digest"]
    phase = p["phase"]
    if status == "ok" and phase in ("write", "repair") and not p["files"]:
        status = "approval"
        note = (
            "No tracked or untracked deliverable. Verify whether this work was already satisfied. "
            + note
        )
    if status == "ok":
        if phase == "analyze":
            p["analysis"] = note
            for key in ("deps", "resources"):
                p[key] = sorted(set(p[key] + result.get(key, [])))
            p["preferred"] = result.get("preferred")
            p["acceptance"] = p["acceptance"] or result.get("acceptance")
            p["phase"] = "write"
            transition(p, "QUEUED")
            if not p["acceptance"]:
                transition(p, "AWAITING_APPROVAL", "Missing acceptance criteria")
        elif phase == "review":
            p["findings"] = note + " " + result["evidence"]
            transition(p, "COMPLETED")
        else:
            p.update(summary=note, evidence=result["evidence"], phase="review")
            transition(p, "QUEUED")
    elif (
        status == "reject"
        and phase == "review"
        and p["repairs"] < s["config"]["repairs"]
    ):
        p.update(
            findings=note + " " + result["evidence"],
            phase="repair",
            repairs=p["repairs"] + 1,
        )
        transition(p, "QUEUED")
    elif (
        status == "unavailable"
        and p["retries"] < s["config"]["retries"]
        and (state == "intent" or phase in ("review", "analyze"))
    ):
        p["retries"] += 1
        transition(p, "QUEUED", note)
    else:
        if phase == "review":
            p["findings"] = note + " " + result.get("evidence", "")
        transition(
            p,
            dict(
                permission="BLOCKED_PERMISSION",
                approval="AWAITING_APPROVAL",
                unavailable="BLOCKED_RESOURCE",
                uncertain="AWAITING_APPROVAL",
            ).get(status, "FAILED"),
            note,
        )
    if status == "uncertain":
        p["uncertain"] = token
    elif phase == "analyze" or p["state"] != "QUEUED":
        release(db, s["id"], p)
    db.execute(
        "UPDATE attempts SET state=? WHERE token=?",
        ("uncertain" if status == "uncertain" else "collected", token),
    )


def validate_saved_plan(p):
    for key in ("provider", "assigned", "review", "preferred"):
        if p.get(key) == "agy":
            raise ValueError(
                f"Saved plan {key} uses retired agy. Submit a newly approved revision "
                "with codex or claude."
            )
    if "team" in (p.get("provider"), p.get("assigned")) and p.get("team_version") != 2:
        raise ValueError(
            "Saved team plan predates the two-provider roster. "
            "Submit a newly approved revision to approve the current team."
        )


def reserve(db, home, s, p, rows, used):
    c = s["config"]
    validate_provider_config(c)
    try:
        validate_saved_plan(p)
    except ValueError as exc:
        return str(exc)
    reason = "No eligible provider"
    if p["phase"] == "write" and (
        p["review"] not in c["providers"] or not shutil.which(p["review"])
    ):
        return "Reviewer unavailable or disabled: " + p["review"]
    for k in choices(p, c):
        slots = budget(p, k, c)
        if any(
            name not in c["providers"] or not shutil.which(name) for name in slots
        ) or (k == "team" and not shutil.which("hc")):
            reason = f"Unavailable or disabled provider {k}"
            continue
        if any(
            n + used[name] + c["reserve"].get(name, 0) > c["limits"].get(name, 0)
            for name, n in slots.items()
        ):
            reason = f"Provider capacity reserved ({k})"
            continue
        break
    else:
        return reason
    resources = {
        "repo:" + p["repo"],
        "plan:" + p["id"],
        *("shared:" + r for r in p["resources"]),
    }
    if p["size"] == "large":
        resources.add("heavy-build")
    for name in sorted(resources):
        owner = db.execute(
            "SELECT s,id FROM reservations WHERE resource=?", (name,)
        ).fetchone()
        if owner and owner != (s["id"], p["id"]):
            return f"{name} held by {'/'.join(owner)}"
    try:
        repo_handle = lock(repository_lock(p["repo"]))
    except BlockingIOError:
        return "Repository in use by another managed job"
    token = uuid.uuid4().hex
    folder = home / "logs" / token
    folder.mkdir()
    handle = lock(folder / "lock")
    for name in resources:
        db.execute(
            "INSERT OR IGNORE INTO reservations VALUES(?,?,?)", (name, s["id"], p["id"])
        )
    if p["phase"] in ("write", "repair"):
        p["assigned"] = k
    p["catalog"] = [
        dict(id=r["id"], objective=r["objective"][:500])
        for r in rows
        if r["repo"] == p["repo"] and not r["error"] and r != p
    ]
    p["token"] = token
    now = time.time()
    db.execute(
        "INSERT INTO attempts VALUES(?,?,?,'intent',?,?,NULL)",
        (token, s["id"], p["id"], json.dumps(slots), now),
    )
    p["turns"].append(dict(provider=k, phase=p["phase"], start=now, token=token))
    transition(p, "ASSIGNED")
    transition(p, PHASES[p["phase"]])
    used.update(slots)
    return token, handle, repo_handle


def tick(db, home, sid, drain=None):
    launches = []
    with transaction(db):
        s = session(db, sid)
        rows = plans(db, sid)
        c = s["config"]
        if drain and s["state"] != "STOPPING":
            s["state"] = drain
        for p in rows:
            if p.get("token"):
                harvest(db, home, s, p)
        reconsider = []
        for p in rows:
            if p["state"] == "BLOCKED_DEPENDENCY" and p["error"].startswith(
                ("missing dependency ", "blocked dependency ")
            ):
                p["error"] = ""
                reconsider.append(p)
        classify(rows)
        for p in reconsider:
            if not p["error"]:
                transition(p, "QUEUED")
        for p in rows:
            if p["state"] == "QUEUED" and p["error"]:
                transition(p, "BLOCKED_DEPENDENCY", p["error"])
                release(db, sid, p)
        used = Counter()
        live = 0
        for state, slots in db.execute(
            "SELECT state,slots FROM attempts WHERE state IN ('started','intent','uncertain','done')"
        ):
            used.update(json.loads(slots))
            live += 1
        byid = {p["id"]: p for p in rows}
        intake = any(
            p["phase"] == "analyze" and p["state"] in ACTIVE | {"QUEUED"} for p in rows
        )
        m = metrics(home)
        waiting = {}
        for p in sorted(
            rows,
            key=lambda p: (
                p["phase"] in ("review", "repair"),
                p["priority"] + int((time.time() - p["history"][0]["time"]) / 300),
            ),
            reverse=True,
        ):
            if s["state"] == "STOPPING" and p["state"].startswith("BLOCKED"):
                transition(p, "CANCELLED")
            if p["state"] != "QUEUED":
                continue
            if s["state"] != "RUNNING":
                transition(p, "PAUSED" if s["state"] == "PAUSING" else "CANCELLED")
                release(db, sid, p)
                continue
            if intake and p["phase"] == "write":
                continue
            if not intake and any(byid[d]["state"] not in FINISHED for d in p["deps"]):
                continue
            if live >= c["concurrent"]:
                reason = "Concurrency limit"
            elif (
                m["memory_mb"] < c["memory_mb"]
                or m["disk_mb"] < c["disk_mb"]
                or (c["max_load"] and m["load_1m"] > c["max_load"])
            ):
                reason = f"Resource reserve {m}"
            else:
                reason = reserve(db, home, s, p, rows, used)
            if isinstance(reason, str):
                waiting[p["id"]] = reason
            else:
                launches.append(reason)
                live += 1
        active = sum(bool(p.get("token")) for p in rows)
        s["peak"] = max(active, s["peak"])
        if not active:
            for p in rows:
                if p["id"] in waiting:
                    transition(p, "BLOCKED_RESOURCE", waiting[p["id"]])
                    release(db, sid, p)
            if not intake:
                for p in rows:
                    if p["state"] == "QUEUED":
                        transition(
                            p,
                            "BLOCKED_DEPENDENCY",
                            "Waiting for "
                            + ", ".join(
                                d for d in p["deps"] if byid[d]["state"] not in FINISHED
                            ),
                        )
            if not any(p["state"] == "QUEUED" for p in rows):
                s["state"] = {"STOPPING": "STOPPED", "PAUSING": "PAUSED"}.get(
                    s["state"], "FINISHED"
                )
                s["end"] = time.time()
        save(db, s, rows)
    return s, rows, launches


def launch(home, token, handle, repo_handle):
    with (
        handle,
        repo_handle,
        (home / "logs" / token / "supervisor.log").open("wb") as log,
    ):
        return sp.Popen(
            [
                sys.executable,
                Path(__file__).with_name("parallel_supervisor.py"),
                "supervise",
                home,
                token,
                str(handle.fileno()),
                str(repo_handle.fileno()),
            ],
            stdin=sp.DEVNULL,
            stdout=log,
            stderr=sp.STDOUT,
            pass_fds=(handle.fileno(), repo_handle.fileno()),
            start_new_session=True,
        )
