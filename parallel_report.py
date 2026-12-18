"""Markdown snapshots of recorded HERDR Parallel activity."""

from collections import Counter, defaultdict
import re
import time

APPROVAL = {"AWAITING_APPROVAL", "BLOCKED_PERMISSION"}
TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "ARCHIVED"}


def _text(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(map(_text, value)) or "—"
    if value is None:
        return "—"
    raw = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", str(value))
    clean = " ".join("".join(c if c.isprintable() else " " for c in raw).split())
    return re.sub(r"([\\|`*\[\]<>])", r"\\\1", clean) or "—"


def _elapsed(start, end):
    if start is not None and end is not None and end >= start:
        return end - start


def _duration(seconds):
    return "unrecorded" if seconds is None else f"{seconds:.2f}s"


def _blocked(plan, until):
    events = [e for e in plan.get("history", []) if e.get("time") is not None]
    if not events:
        return None
    total = 0
    for i, event in enumerate(events):
        state = event.get("state", "")
        if state.startswith("BLOCKED") or state in APPROVAL:
            end = events[i + 1]["time"] if i + 1 < len(events) else until
            seconds = _elapsed(event["time"], end)
            if seconds is None:
                return None
            total += seconds
    return total


def _counts(items):
    return (
        ", ".join(f"{_text(k)} {v}" for k, v in sorted(Counter(items).items()))
        or "none"
    )


def _overview(session, plans, metrics, until):
    approvals = [p for p in plans if p.get("state") in APPROVAL]
    lines = [
        f"Session **{_text(session.get('id'))}** · {_text(session.get('state'))} · "
        f"Duration {_duration(_elapsed(session.get('start'), until))} · Peak concurrency {_text(session.get('peak'))}",
        "",
        f"**{len(plans)} plans** · {_counts(p.get('state') or 'unknown' for p in plans)}",
        "",
        f"**Pending approvals ({len(approvals)})**",
    ]
    for p in approvals:
        lines.append(
            f"- {_text(p.get('id'))} · {_text(p.get('blocker') or p.get('objective'))}"
        )
    if metrics:
        lines += ["", " · ".join(f"{_text(k)} {_text(v)}" for k, v in metrics.items())]
    lines += [
        "",
        "| Plan | Project | State | Phase | Assigned | Review | Blocked time | Blocker |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in plans:
        cells = [
            _text(p.get(k))
            for k in ("id", "project", "state", "phase", "assigned", "review")
        ]
        cells.extend([_duration(_blocked(p, until)), _text(p.get("blocker"))])
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _until(session):
    if session.get("end") is None and session.get("state") == "RUNNING":
        return time.time()
    return session.get("end")


def dashboard(session, plans, metrics):
    lines = _overview(session, plans, metrics, _until(session))
    return "\n".join(["# HERDR Parallel dashboard", "", *lines, ""])


def _providers(plans, start, until):
    by_provider = defaultdict(list)
    for plan in plans:
        for turn in plan.get("turns", []):
            by_provider[turn.get("provider") or "unknown"].append(turn)
    if not by_provider:
        return ["No provider turns recorded."]
    lines = [
        "Provider utilization counts overlapping intervals once per provider. Only timed turns are included.",
        "",
    ]
    for provider, turns in sorted(by_provider.items()):
        spans = sorted(
            (t["start"], t["end"])
            for t in turns
            if _elapsed(t.get("start"), t.get("end")) is not None
        )
        busy = 0
        last = None
        for left, right in spans:
            last = max(left, last) if last is not None else left
            busy += max(0, right - last)
            last = max(last, right)
        measured = _duration(busy) if spans else "unrecorded"
        if spans and _elapsed(start, until) and spans[0][0] >= start and last <= until:
            measured += f" ({busy / (until - start):.1%} of session)"
        lines.append(
            f"- {_text(provider)} · {len(turns)} turns · {len(spans)} timed · "
            f"Busy {measured} · {_counts(t.get('status') or 'unknown' for t in turns)}"
        )
    return lines


def _next(plan):
    state = plan.get("state")
    if state in APPROVAL:
        return "Review the pending request before continuing."
    if state == "COMPLETED":
        return "Check the evidence against the acceptance criteria before integration."
    if state == "FAILED" or (state or "").startswith("BLOCKED"):
        return "Investigate the blocker and review the last recorded result before retrying."
    if state in TERMINAL:
        return "No further work scheduled."
    if state == "DRAFT":
        return "Review scope and acceptance criteria before approval."
    if state == "PAUSED":
        return "Review the pause reason before resuming."
    return "Check the current phase and outstanding acceptance criteria."


def report(session, plans, metrics):
    until = _until(session)
    lines = [
        "# HERDR Parallel session report",
        "",
        "## Executive summary",
        "",
        *_overview(session, plans, metrics, until),
        "",
        f"Partially implemented, awaiting verification or resolution · {sum(bool(p.get('files')) and p.get('state') not in ('COMPLETED', 'ARCHIVED') for p in plans)}",
        "",
        "### Achievements",
        "",
    ]
    completed = [p for p in plans if p.get("state") == "COMPLETED"]
    lines.extend(
        [
            f"- {_text(p.get('id'))} · {_text(p.get('summary') or 'Completed without a recorded summary')}"
            for p in completed
        ]
        or ["No completed plans recorded."]
    )
    lines += ["", "### Decisions and next steps", ""]
    for p in plans:
        lines.append(f"- {_text(p.get('id'))} · {_next(p)}")
    lines += ["", "## Plan details"]
    for p in plans:
        lines += ["", f"### {_text(p.get('id'))} · {_text(p.get('project'))}", ""]
        for label, key in (
            ("Revision", "revision"),
            ("Objective", "objective"),
            ("Analysis", "analysis"),
            ("Dependencies", "deps"),
            ("Resources", "resources"),
            ("Acceptance criteria", "acceptance"),
            ("Assigned team", "assigned"),
            ("Review", "review"),
            ("Workspace", "tree"),
            ("Base", "base"),
            ("Changed paths", "files"),
            ("Result", "summary"),
            ("Verification evidence", "evidence"),
            ("Findings", "findings"),
            ("Limitations or blockers", "blocker"),
            ("Repairs", "repairs"),
            ("Retries", "retries"),
        ):
            lines.append(f"- **{label}** {_text(p.get(key))}")
        lines.append(f"- **Next step** {_next(p)}")
        if p.get("turns"):
            lines += ["", "#### Provider turns", ""]
            for turn in p["turns"]:
                fields = [
                    _text(turn.get(k)) for k in ("provider", "phase", "status", "token")
                ]
                fields.append(_duration(_elapsed(turn.get("start"), turn.get("end"))))
                lines.append("- " + " · ".join(fields))
        if p.get("history"):
            lines += ["", "#### Recorded transitions", ""]
            for event in p["history"]:
                lines.append(
                    "- "
                    + " · ".join(
                        _text(event.get(k))
                        for k in ("time", "state", "phase", "message")
                    )
                )
    lines += ["", "## Performance", ""]
    for key in ("retries", "repairs"):
        values = [p[key] for p in plans if p.get(key) is not None]
        if not values:
            lines.append(f"- {key.title()} unrecorded")
            continue
        lines.append(
            f"- Recorded {key} · {sum(values)} across {len(values)} of {len(plans)} plans"
        )
    lines += [
        "",
        *_providers(plans, session.get("start"), until),
        "",
        "## Retrospective",
        "",
    ]
    observations = []
    for p in plans:
        name = _text(p.get("id"))
        if p.get("repairs") or p.get("retries"):
            observations.append(
                f"- {name} required additional attempts. Review the findings before repeating this work."
            )
        wait = _blocked(p, until)
        if wait:
            observations.append(
                f"- {name} spent {_duration(wait)} blocked or awaiting approval. Check prerequisites before the next run."
            )
        if p.get("state") == "COMPLETED" and not p.get("evidence"):
            observations.append(
                f"- {name} has no recorded verification evidence. Confirm acceptance before integration."
            )
    lines.extend(
        observations
        or [
            "No recorded delays, repeated attempts or missing completion evidence to highlight."
        ]
    )
    return "\n".join(lines) + "\n"
