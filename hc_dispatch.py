"""Fixed dispatcher for a single authorized job in a trusted child process."""

from contextlib import redirect_stdout, closing
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from types import SimpleNamespace

import hc_council
import hc_parallel
import hc_team
from hc_preflight import Blocked


def _schema(properties, *required):
    return dict(
        type="object",
        properties=properties,
        required=list(required),
        additionalProperties=False,
    )


_TEXT = dict(type="string", minLength=1, maxLength=8000)
_PLAN = _schema(dict(objective=_TEXT, acceptance=_TEXT), "objective", "acceptance")
INPUTS = {
    "herdr_council": _schema(
        dict(
            mode=dict(type="string", enum=["plan", "review", "assess"]),
            question=_TEXT,
            research=dict(type="array", items=dict(type="string", maxLength=253)),
        ),
        "mode",
        "question",
    ),
    "herdr_team": {
        **_schema(
            dict(
                mode=dict(type="string", enum=["auto", "review", "swarm"]),
                task=_TEXT,
                lead=dict(type="string", enum=["codex", "claude", "agy"]),
            ),
            "mode",
        ),
        "oneOf": [
            {"properties": {"mode": {"const": "auto"}}, "required": ["task"]},
            {"properties": {"mode": {"const": "review"}}, "maxProperties": 1},
            {
                "properties": {"mode": {"const": "swarm"}},
                "required": ["task"],
                "maxProperties": 2,
            },
        ],
    },
    "herdr_parallel": _schema(
        dict(plans=dict(type="array", items=_PLAN, minItems=1, maxItems=8)), "plans"
    ),
}


def _require(condition):
    if not condition:
        raise ValueError("Invalid managed request")


def _text(value):
    _require(type(value) is str and 0 < len(value) <= 8000 and value.strip())
    _require(all(c.isprintable() or c == "\n" for c in value))
    return value.strip()


def build_request(tool, args: dict, project: Path) -> dict:
    """Validate without reading the workspace or expanding user input as paths."""
    _require(type(tool) is str and tool in INPUTS and type(args) is dict)
    schema = INPUTS[tool]
    _require(set(schema["required"]) <= args.keys() <= schema["properties"].keys())
    result = {"tool": tool}
    if tool == "herdr_parallel":
        plans = args["plans"]
        _require(type(plans) is list and 1 <= len(plans) <= 8)
        result["plans"] = []
        for plan in plans:
            _require(type(plan) is dict and plan.keys() == {"objective", "acceptance"})
            result["plans"].append(
                {k: _text(plan[k]) for k in ("objective", "acceptance")}
            )
    else:
        mode = args["mode"]
        _require(type(mode) is str and mode in schema["properties"]["mode"]["enum"])
        result["mode"] = mode
        if tool == "herdr_council":
            result["question"] = _text(args["question"])
            hosts = args.get("research", [])
            _require(type(hosts) is list and all(type(h) is str for h in hosts))
            try:
                result["research"] = hc_council.research_domains(hosts)
            except RuntimeError:
                raise ValueError("Invalid research domain") from None
        else:
            _require(("task" in args) == (mode != "review"))
            if mode != "review":
                result["task"] = _text(args["task"])
            if "lead" in args:
                lead = args["lead"]
                _require(
                    mode == "auto"
                    and type(lead) is str
                    and lead in schema["properties"]["lead"]["enum"]
                )
                result["lead"] = lead
    _require(len(json.dumps(result, ensure_ascii=False).encode()) <= 8000)
    return result


def _report(ok, text):
    clean = "".join(c for c in text if c.isprintable() or c == "\n")
    data = clean.encode()
    if len(data) > 32768:
        clean = data[:32740].decode(errors="ignore") + "\n[report truncated]"
    return {"ok": ok, "summary": clean}


class _Output:
    """Tee Python prints to the private log, retaining only a final report or session ID."""

    def __init__(self):
        self.log = sys.stdout
        self.report = ""
        self.sid = None
        self.session_prefix = False

    def write(self, text):
        if text.startswith(
            ("Open findings\n", "Reviews passed\n", "Herdr Council of Experts | ")
        ):
            self.report = text
        if self.session_prefix and re.fullmatch("[0-9a-f]{32}", text):
            self.sid = text
        if text.strip():
            self.session_prefix = text == "Session"
        return self.log.write(text)

    def flush(self):
        self.log.flush()


def _guard_intake(path, rows):
    """Bind both native discoveries to the approved rows and a single checkout."""
    native = hc_parallel.discover
    checkout = None

    def discover(paths, approved, project):
        nonlocal checkout
        _require(paths == [path] and path.is_file() and not path.is_symlink())
        plans = native(paths, approved, project)
        _require(len(plans) == len(rows))
        for index, (plan, row) in enumerate(zip(plans, rows), 1):
            _require(
                not plan["error"]
                and plan["id"] == f"plans-{index}"
                and plan["source"] == f"{path}#{index}"
                and plan["text"] == json.dumps(row, sort_keys=True)
                and all(
                    plan[key] == row[key]
                    for key in (
                        "project",
                        "provider",
                        "review",
                        "objective",
                        "acceptance",
                    )
                )
            )
            current = plan["repo"], plan["base"]
            _require(all(current))
            if checkout is None:
                checkout = current
            _require(current == checkout)
        return plans

    return discover


def _run_parallel(path, discover, *flags):
    # In the isolated child, guard the actual config loaded on each pass,
    # including any changes between preview and session registration.
    native_config = hc_parallel.config
    native_discover = hc_parallel.discover

    def scoped_config(home, args):
        config = native_config(home, args)
        if config["depth"] or config["max_agents"]:
            raise ValueError("Native agents are outside this approval")
        return config

    original = sys.argv
    try:
        hc_parallel.config = scoped_config
        hc_parallel.discover = discover
        sys.argv = ["hc-parallel", *flags, str(path)]
        return hc_parallel.run()
    finally:
        sys.argv = original
        hc_parallel.config = native_config
        hc_parallel.discover = native_discover


def _parallel(plans, project, folder):
    path = folder / "plans.json"
    rows = [
        dict(p, project=str(project), provider="codex", review="codex", approved=True)
        for p in plans
    ]
    with path.open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(rows, stream)
    discover = _guard_intake(path, rows)
    preview = io.StringIO()
    with redirect_stdout(preview):
        code = _run_parallel(path, discover, "--dry-run")
    # The native dry run reports blockers as data, even on exit zero.
    checks = [
        json.loads(line)
        for line in preview.getvalue().splitlines()
        if line.startswith('{"id":')
    ]
    if (
        code
        or len(checks) != len(rows)
        or any(
            p["blocker"]
            or p["project"] != str(project)
            or p["review"] != "codex"
            or p["candidates"] != ["codex"]
            for p in checks
        )
    ):
        return _report(False, "Parallel dry run did not approve every plan.")
    output = _Output()
    with redirect_stdout(output):
        code = _run_parallel(path, discover)
    if not output.sid:
        return _report(False, "No new Parallel session was recorded.")
    uri = (hc_parallel.HOME / "registry.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        records = hc_parallel.plans(db, output.sid)
    lines = [f"{p['id']} | {p['state']}\n{p.get('summary') or ''}" for p in records]
    ok = (
        code == 0
        and len(records) == len(rows)
        and all(p["state"] == "COMPLETED" for p in records)
    )
    return _report(ok, "\n\n".join(lines) or "Parallel did not return results.")


def execute(request: dict, project: Path, folder: Path) -> dict:
    """Run only after the parent has authorized this exact request and cwd."""
    failure = _report(False, "Managed job stopped. Check the private job log.")
    try:
        _require(not os.getenv("HERDR_MANAGED_JOB") and Path.cwd() == project)
        args = request.copy()
        tool = args.pop("tool")
        _require(build_request(tool, args, project) == request)
        if tool == "herdr_parallel":
            return _parallel(args["plans"], project, folder)
        mode = args["mode"]
        output = _Output()
        try:
            with redirect_stdout(output):
                if tool == "herdr_council":
                    hc_council.convene(
                        project, mode, args["question"], [], research=args["research"]
                    )
                else:
                    task = args.get("task")
                    hc_team.main(
                        SimpleNamespace(
                            review=mode == "review",
                            status=False,
                            max_case=None,
                            lead=(args["lead"], task) if "lead" in args else None,
                            swarm=task if mode == "swarm" else None,
                            auto=task if mode == "auto" else None,
                        ),
                        project,
                    )
        except SystemExit as exc:
            if isinstance(exc.__cause__, Blocked):
                raise exc.__cause__
            print(exc, file=sys.stderr)
            if output.report.startswith("Open findings\n"):
                return _report(False, output.report)
            return failure
        return _report(True, output.report) if output.report else failure
    except Blocked as exc:
        print(exc, file=sys.stderr)
        if exc.safe_summary and exc.issue:
            return dict(_report(False, exc.safe_summary), issue=exc.issue)
        return failure
    except (Exception, SystemExit) as exc:
        print(exc, file=sys.stderr)
        return failure
