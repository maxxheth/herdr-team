"""Read-only, default-account connectivity check. Never launch hc."""

import json
import os
from pathlib import Path
import socket
import stat
import struct
import sys
import time

_RUNTIME = Path("/run/user")
_TIMEOUT = 1.0
_LIMIT = 65536
_REQUEST = b'{"jsonrpc":"2.0","method":"server.status","params":{},"id":1}\n'


def _home(uid):
    import pwd

    return Path(pwd.getpwuid(uid).pw_dir)


def default_environment() -> bool:
    """Can a default endpoint check describe this CLI invocation?"""
    if (
        sys.platform != "linux"
        or os.getenv("HC_SESSION", "default") != "default"
        or os.getenv("HC_SOCKET")
    ):
        return False
    try:
        uid = os.getuid()
        home = _home(uid)
        runtime = _RUNTIME / str(uid)
        defaults = {
            "HOME": home,
            "XDG_RUNTIME_DIR": runtime,
            "XDG_STATE_HOME": home / ".local/state",
            "XDG_CONFIG_HOME": home / ".config",
        }
        if any(Path(os.getenv(k) or v) != v for k, v in defaults.items()):
            return False
        if not runtime.is_dir():
            return False  # hc may fall back to the state directory.
        try:
            (home / ".config/herdr-core/config.toml").lstat()
        except FileNotFoundError:
            return True
    except (KeyError, OSError):
        pass
    return False


def _private(path, uid):
    info = path.lstat()
    return (
        stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o077
    )


def _state(home, relative, uid):
    """Directory permission estimate only. Never create a test file."""
    path = home / ".local/state" / relative
    try:
        if path.resolve(strict=True) != path or not _private(path, uid):
            return "unavailable"
        if path.stat().st_mode & stat.S_IWUSR and os.access(path, os.W_OK | os.X_OK):
            return "writable"
        return "read_only"
    except FileNotFoundError:
        return "missing"
    except (OSError, RuntimeError):
        return "unavailable"


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _invalid_constant(value):
    raise ValueError


def _valid(line):
    """Check the required v0.1.23 server.status fields, discard all content."""
    reply = json.loads(
        line.decode(), object_pairs_hook=_unique, parse_constant=_invalid_constant
    )
    if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0" or "error" in reply:
        return False
    if type(reply.get("id")) is not int or reply["id"] != 1:
        return False
    result = reply.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("core"), dict):
        return False
    return (
        all(isinstance(result["core"].get(k), str) for k in ("id", "name"))
        and isinstance(result.get("version"), str)
        and isinstance(result.get("holders"), list)
        and all(
            type(result.get(k)) is int and result[k] >= 0
            for k in ("pid", "uptime_ms", "live", "finished")
        )
        and result["pid"] > 0
    )


def _peer_uid(client):
    creds = client.getsockopt(
        socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("iII")
    )
    return struct.unpack("iII", creds)[1]


def _core(uid):
    runtime = _RUNTIME / str(uid)
    directory = runtime / "herdr-core"
    endpoint = directory / "default.sock"
    deadline = time.monotonic() + _TIMEOUT

    def remaining():
        budget = deadline - time.monotonic()
        if budget <= 0:
            raise TimeoutError
        return budget

    try:
        if not _private(runtime, uid) or not _private(directory, uid):
            return "untrusted"
        info = endpoint.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != uid:
            return "untrusted"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(remaining())
            client.connect(str(endpoint))
            if _peer_uid(client) != uid:
                return "untrusted"
            client.settimeout(remaining())
            client.sendall(_REQUEST)
            line = bytearray()
            while len(line) < _LIMIT:
                client.settimeout(remaining())
                chunk = client.recv(min(4096, _LIMIT - len(line)))
                if not chunk:
                    break
                line.extend(chunk)
                if b"\n" in chunk:
                    return (
                        "ready"
                        if line.endswith(b"\n") and _valid(line)
                        else "invalid_reply"
                    )
            return "invalid_reply"
    except FileNotFoundError:
        return "missing"
    except PermissionError:
        return "permission_denied"
    except ConnectionRefusedError:
        return "refused"
    except TimeoutError:
        return "timeout"
    except (ValueError, RecursionError):
        return "invalid_reply"
    except OSError:
        return "unavailable"


def probe() -> dict:
    """Return only coarse results. Ignore session, path and endpoint overrides."""
    report = {
        "core": "unsupported",
        "core_state": "unavailable",
        "issue_state": "unavailable",
    }
    if sys.platform != "linux" or not hasattr(socket, "SO_PEERCRED"):
        return report
    uid = os.getuid()
    report["core"] = _core(uid)
    try:
        home = _home(uid)
    except (KeyError, OSError):
        return report
    report["core_state"] = _state(home, "herdr-core/default", uid)
    report["issue_state"] = _state(home, "hc-agents", uid)
    return report


if __name__ == "__main__":
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["core"] == "ready" else 1)
