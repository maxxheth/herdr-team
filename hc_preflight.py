"""One check per authorized managed dispatch. Never run a provider here."""

import secrets
import shutil
import subprocess
import sys

import hc_health
import hc_issues


class Blocked(RuntimeError):
    """Stopped before any provider launch."""

    def __init__(self, message, *, safe_summary=None, issue=None):
        super().__init__(message)
        self.safe_summary = safe_summary
        self.issue = issue


def _stop(mode, code, detail):
    run = secrets.token_hex(8)
    if hc_issues.record_failure(run, mode, code):
        issue = "recorded"
        saved = "Incident recorded."
    else:
        path = hc_issues.fallback(run, mode, code)
        issue = "queued" if path else "save_failed"
        saved = (
            f"Permanent log unavailable. Private recovery records in {path}."
            if path
            else "Could not save permanent or temporary records."
        )
    summary = f"Herdr preflight {run}. {detail} No providers launched."
    raise Blocked(f"{summary} {saved}", safe_summary=summary, issue=issue)


def _start_or_connect(mode):
    # A detached Core could be adopted by Parallel's descendant supervisor.
    if mode == "parallel":
        _stop(
            mode,
            "core_unavailable",
            "Verify the running Core outside the Parallel worker.",
        )
    # Only in an authorized dispatch. This command can autostart Core on Unix.
    try:
        result = subprocess.run(
            ["hc", "server", "status", "--json"],
            timeout=12,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            return
    except (OSError, subprocess.TimeoutExpired):
        pass
    _stop(
        mode,
        "core_unavailable",
        "Core startup or connection failed. Verify the existing session before retrying.",
    )


def state_blocked(mode):
    _stop(
        mode,
        "state_denied",
        "Cannot open the private coordination state. Check its permissions and mount.",
    )


def check_ready(mode):
    """For Team, Council and explicit Team assignments inside Parallel."""
    if pending := hc_issues.recover_pending():
        print(f"Herdr has {pending} pending incident imports.", file=sys.stderr)
    if not shutil.which("hc"):
        _stop(mode, "tools_missing", "The hc executable is missing from PATH.")
    missing = [tool for tool in ("codex", "claude", "agy") if not shutil.which(tool)]
    if missing:
        _stop(
            mode,
            "tools_missing",
            f"Provider executable missing from PATH. {', '.join(missing)}.",
        )
    if hc_health.default_environment():
        report = hc_health.probe()
        core = report["core"]
        if core == "permission_denied":
            _stop(
                mode,
                "core_denied",
                f"Core socket access denied. Core state {report['core_state']}, "
                f"issue state {report['issue_state']}. Check the launch environment.",
            )
        if core not in ("ready", "missing", "refused"):
            _stop(
                mode,
                "core_unavailable",
                f"Core status {core}. Check the default Core endpoint before retrying.",
            )
        if report["issue_state"] in ("read_only", "unavailable"):
            _stop(
                mode,
                "state_denied",
                "The incident log or repository lock directory is inaccessible.",
            )
        if core != "ready":
            if report["core_state"] in ("read_only", "unavailable"):
                _stop(
                    mode,
                    "core_denied",
                    f"Core socket {core}. Core startup state is inaccessible.",
                )
            _start_or_connect(mode)
    elif mode == "parallel":
        _stop(
            mode,
            "core_unavailable",
            "Cannot verify this custom Core endpoint without risking a daemon start "
            "in the supervised worker. Parallel Team needs a running default Core.",
        )
    else:
        _start_or_connect(mode)
