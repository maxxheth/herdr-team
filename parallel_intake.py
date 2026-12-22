"""Read approved work without evaluating plan content or changing checkouts."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
PROVIDERS = ("codex", "claude")


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _blank(source, project, text="", error=""):
    return dict(
        id="invalid-" + _digest(source)[:16],
        source=source,
        project=str(project),
        repo="",
        base="",
        text=text,
        revision=_digest(text),
        objective="",
        acceptance="",
        provider="auto",
        review="codex",
        priority=0,
        deps=[],
        resources=[],
        size="medium",
        error=error,
    )


def _markdown(text):
    fields = {}
    if text.startswith("---\n"):
        header, sep, text = text[4:].partition("\n---")
        if not sep or (text and not text.startswith("\n")):
            raise ValueError("unterminated metadata")
        for line in header.splitlines():
            if not line.strip():
                continue
            key, sep, value = line.partition(":")
            key = key.strip().lower()
            if not sep or not key or key in fields:
                raise ValueError("invalid or repeated metadata key")
            fields[key] = value.strip()
    # Keep the whole body available even when a short objective is supplied.
    fields["body"] = text.strip()
    return fields


def _items(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            value = json.loads(value)
        else:
            value = value.split(",") if value else []
    if not isinstance(value, list) or any(
        not isinstance(s, str) or not s.strip() for s in value
    ):
        raise ValueError("expected a list of nonempty strings")
    return list(dict.fromkeys(s.strip() for s in value))


def _string(value):
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("expected a string")
    return value.strip()


def _checkout(project):
    result = subprocess.run(
        [
            "git",
            "-C",
            str(project),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
            "--show-toplevel",
            "--verify",
            "HEAD",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode or len(result.stdout.splitlines()) != 3:
        raise ValueError("project needs a Git working tree with a commit")
    repo, root, base = result.stdout.splitlines()
    if Path(root).resolve() != project:
        raise ValueError("project must be the Git working tree root")
    return str(Path(repo).resolve(strict=True)), base


def _plan(fields, source, text, default_id, project, inbox):
    plan = _blank(source, project, text)
    try:
        if not isinstance(fields, dict):
            raise ValueError("expected a plan object")
        ident = _string(fields.get("id", default_id))
        if not ID.fullmatch(ident):
            raise ValueError("invalid plan ID")
        plan["id"] = ident
        if (
            str(fields.get("approved", True)).lower() != "true"
            or str(fields.get("status", "approved")).lower()
            not in ("approved", "ready")
            or str(fields.get("draft", False)).lower() != "false"
        ):
            raise ValueError("plan is draft or unapproved")
        objective = _string(
            fields.get("objective", fields.get("task", fields.get("body", "")))
        )
        if not objective or not objective.strip("# \n\t-*"):
            raise ValueError("missing objective")
        if re.match(r"(?i)^#*\s*\[?draft\b", objective):
            raise ValueError("draft plan")
        acceptance = fields.get("acceptance", fields.get("acceptance_criteria", ""))
        if isinstance(acceptance, list):
            acceptance = "\n".join(_items(acceptance))
        provider = _string(
            fields.get("provider", fields.get("provider_affinity", "auto"))
        )
        review = _string(fields.get("review", "codex"))
        size = _string(fields.get("size", "medium"))
        priority = fields.get("priority", 0)
        deps = _items(
            fields.get("deps", fields.get("depends_on", fields.get("dependencies", [])))
        )
        if any(not ID.fullmatch(d) for d in deps):
            raise ValueError("invalid dependency ID")
        if "agy" in (provider, review):
            raise ValueError("The agy provider is retired. Choose codex or claude.")
        if provider not in (*PROVIDERS, "auto", "team") or review not in PROVIDERS:
            raise ValueError("unknown provider or reviewer")
        if size not in ("small", "medium", "large"):
            raise ValueError("unknown plan size")
        if not re.fullmatch(r"-?[0-9]+", str(priority)):
            raise ValueError("priority must be an integer")
        plan.update(
            objective=objective,
            acceptance=_string(acceptance),
            provider=provider,
            review=review,
            priority=int(priority),
            size=size,
            deps=deps,
            resources=_items(fields.get("resources", [])),
        )
        target = _string(fields.get("project", "" if inbox else str(project)))
        if not target:
            raise ValueError("missing project")
        root = (project / Path(target).expanduser()).resolve(strict=True)
        plan["project"] = str(root)
        plan["repo"], plan["base"] = _checkout(root)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        plan["error"] = str(exc)
    plan["revision"] = _digest(plan["project"] + "\0" + text)
    return plan


def _json_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field")
    return fields


def _read(path, project, inbox):
    if any(part.lower() in ("draft", "drafts") for part in path.parts):
        raise ValueError("draft directory")
    if re.search(r"(?i)(^|[._ -])drafts?([._ -]|$)", path.stem):
        raise ValueError("draft filename")
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular plan file")
    text = path.read_text(encoding="utf-8-sig")
    default = re.sub(r"[^A-Za-z0-9_.-]+", "-", path.stem).strip(".-_")
    if path.suffix.lower() in (".md", ".markdown"):
        yield _plan(_markdown(text), str(path), text, default, project, inbox)
    elif path.suffix.lower() == ".json":
        data = json.loads(text, object_pairs_hook=_json_fields)
        if isinstance(data, dict) and ("plans" in data or "backlog" in data):
            if len(data) != 1:
                raise ValueError("put metadata on each plan in the backlog")
            data = data.get("plans", data.get("backlog"))
            if not isinstance(data, list):
                raise ValueError("expected a plan list")
        if isinstance(data, list):
            for i, entry in enumerate(data, 1):
                yield _plan(
                    entry,
                    f"{path}#{i}",
                    json.dumps(entry, sort_keys=True),
                    f"{default}-{i}",
                    project,
                    inbox,
                )
        else:
            yield _plan(data, str(path), text, default, project, inbox)
    else:
        raise ValueError("unsupported plan format")


def discover(paths, approved: Path, project: Path):
    """Read the explicit selection or the approved inbox, retaining blockers."""
    project = project.resolve()
    plans = []
    for root in paths or [approved]:
        root = root.absolute()
        if root.is_symlink() or any(p.is_symlink() for p in root.parents):
            plans.append(_blank(str(root), project, error="symlink input"))
            continue
        if not paths and not root.exists():
            continue
        files = [root]
        if root.is_dir():
            files = sorted(
                p
                for p in root.rglob("*")
                if p.suffix.lower() in (".md", ".markdown", ".json")
                and not any(part.startswith(".") for part in p.relative_to(root).parts)
            )
        for path in files:
            try:
                inbox = not paths or path.resolve().is_relative_to(approved.resolve())
                for row in _read(path, project, inbox):
                    row.update(input=str(path), origin=str(project))
                    plans.append(row)
            except (OSError, ValueError, RuntimeError) as exc:
                plans.append(_blank(str(path), project, error=str(exc)))
    groups = defaultdict(list)
    for plan in plans:
        groups[plan["id"]].append(plan)
    unique = []
    for ident, group in groups.items():
        plan = group[0]
        if len(group) > 1:
            sources = ", ".join(p["source"] for p in group)
            plan["error"] = f"duplicate plan ID {ident} in {sources}"
            plan["revision"] = _digest(
                "duplicate:" + "".join(p["revision"] for p in group)
            )
        unique.append(plan)
    return sorted(unique, key=lambda p: -p["priority"])


def classify(plans):
    """Mark graph blockers and identify shared locks across the batch."""
    by_id = {p["id"]: p for p in plans}
    owners = defaultdict(list)
    for plan in plans:
        for resource in set(plan["resources"]):
            owners[("resource", resource)].append(plan)
        if plan["repo"]:
            owners[("repo", plan["repo"])].append(plan)
        plan["classification"] = "DEPENDENT" if plan["deps"] else "INDEPENDENT"
    for group in owners.values():
        if len(group) > 1:
            for plan in group:
                if not plan["deps"]:
                    plan["classification"] = "CONDITIONALLY_INDEPENDENT"

    pending = {ident for ident, p in by_id.items() if not p["error"]}
    while pending:
        ready = set()
        for ident in pending:
            plan = by_id[ident]
            for dep in plan["deps"]:
                if dep not in by_id or by_id[dep]["error"]:
                    reason = "missing" if dep not in by_id else "blocked"
                    plan["error"] = f"{reason} dependency {dep}"
                    break
            if plan["error"] or pending.isdisjoint(plan["deps"]):
                ready.add(ident)
        if not ready:
            for ident in pending:
                by_id[ident]["error"] = "dependency cycle or depends on a cycle"
            break
        pending -= ready
    for plan in plans:
        if plan["error"]:
            plan["classification"] = "CONFLICTING"
