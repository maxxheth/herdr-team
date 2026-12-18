"""Small, synchronous MCP stdio server for the single read-only Herdr check."""

import json
from pathlib import Path
import sys

# Python -I -S ignores cwd, PYTHONPATH, user packages and site hooks.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hc_health import probe  # noqa: E402

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
TOOL = {
    "name": "herdr_health",
    "description": (
        "Read connectivity to the local default Herdr Core and estimate state "
        "access from this process. Never starts Core, lists jobs or writes files. "
        "This check grants no authorization for delegation."
    ),
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "annotations": {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}
LIMIT = 64 * 1024


def error(number, message):
    return {"error": {"code": number, "message": message}}


class Session:
    def __init__(self):
        self.phase = "new"

    def dispatch(self, method, params):
        if method == "ping":
            return {"result": {}}
        if self.phase == "new" and method == "initialize":
            version = params.get("protocolVersion")
            if not isinstance(version, str):
                return error(-32602, "Missing protocol version")
            self.phase = "initializing"
            return {
                "result": {
                    "protocolVersion": version if version in VERSIONS else VERSIONS[0],
                    "serverInfo": {"name": "herdr-health", "version": "0.1.0"},
                    "capabilities": {"tools": {"listChanged": False}},
                }
            }
        if self.phase != "ready":
            return error(-32600, "Initialization required")
        if method == "tools/list":
            return {"result": {"tools": [TOOL]}}
        if method != "tools/call":
            return error(-32601, "Method not found")
        if params.get("name") != TOOL["name"] or params.get("arguments", {}) != {}:
            return error(-32602, "Expected herdr_health without arguments")
        report = probe()
        return {
            "result": {
                "content": [{"type": "text", "text": json.dumps(report)}],
                "structuredContent": report,
                "isError": False,
            }
        }

    def handle(self, line):
        response = {"jsonrpc": "2.0", "id": None}
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            return response | error(-32700, "Invalid JSON")
        if (
            not isinstance(msg, dict)
            or msg.get("jsonrpc") != "2.0"
            or not isinstance(msg.get("method"), str)
        ):
            return response | error(-32600, "Invalid request")
        if "id" not in msg:
            if (
                msg["method"] == "notifications/initialized"
                and self.phase == "initializing"
            ):
                self.phase = "ready"
            return None
        if type(msg["id"]) not in (str, int):
            return response | error(-32600, "Invalid request ID")
        response["id"] = msg["id"]
        params = msg.get("params", {})
        if not isinstance(params, dict):
            return response | error(-32602, "Invalid parameters")
        return response | self.dispatch(msg["method"], params)


def main():
    session = Session()
    for line in iter(lambda: sys.stdin.buffer.readline(LIMIT + 1), b""):
        if len(line) > LIMIT or not line.endswith(b"\n"):
            return 1
        result = session.handle(line)
        if result is not None:
            print(json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
