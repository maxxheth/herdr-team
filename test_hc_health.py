import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import struct
import unittest
from unittest.mock import MagicMock, patch

import hc_health as health


def reply(**overrides):
    doc = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "core": {"id": "sensitive", "name": "private"},
            "version": "0.1.23",
            "pid": 123,
            "uptime_ms": 30,
            "holders": [],
            "live": 1,
            "finished": 0,
        },
    }
    doc.update(overrides)
    return json.dumps(doc).encode() + b"\n"


@unittest.skipUnless(sys.platform == "linux", "Linux peer credentials")
class HealthTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.runtime = self.home / str(os.getuid())
        self.runtime.mkdir(mode=0o700)
        self.endpoint = self.runtime / "herdr-core/default.sock"
        self.endpoint.parent.mkdir(mode=0o700)
        for p in (
            patch.object(health, "_RUNTIME", self.home),
            patch.object(health, "_home", return_value=self.home),
            patch.dict(os.environ, {"HOME": str(self.home)}, clear=True),
        ):
            p.start()
            self.addCleanup(p.stop)

    def exchange(self, data):
        # The sandbox may deny even SO_PEERCRED on anonymous Unix pairs.
        self.endpoint.touch()
        client = MagicMock(spec=socket.socket)
        client.__enter__.return_value = client
        client.getsockopt.return_value = struct.pack("iII", 123, os.getuid(), 0)
        pending = bytearray(data or b"")

        def receive(n):
            if data is None:
                raise TimeoutError
            chunk = bytes(pending[:n])
            del pending[:n]
            return chunk

        client.recv.side_effect = receive
        with (
            patch.object(health.stat, "S_ISSOCK", return_value=True),
            patch.object(socket, "socket", return_value=client) as factory,
        ):
            report = health.probe()
        factory.assert_called_once_with(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect.assert_called_once_with(str(self.endpoint))
        self.client = client
        return report

    def test_single_status_no_leak_or_redirect(self):
        os.environ.update(
            HC_SOCKET="/tmp/ignored", HOME="/ignored", XDG_RUNTIME_DIR="/ignored"
        )
        self.assertEqual(
            self.exchange(reply()),
            {
                "core": "ready",
                "issue_state": "missing",
                "core_state": "missing",
            },
        )
        self.assertEqual(
            json.loads(self.client.sendall.call_args.args[0]),
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "server.status",
                "params": {},
            },
        )
        self.client.sendall.assert_called_once()
        self.client.getsockopt.assert_called_once_with(
            socket.SOL_SOCKET, socket.SO_PEERCRED, 12
        )
        self.assertTrue(self.client.sendall.call_args.args[0].endswith(b"\n"))
        self.assertFalse((self.home / ".local").exists())

    def test_invalid(self):
        for data in (
            reply(id=True),
            reply(id=2),
            reply(result={}),
            reply(error={}),
            reply(jsonrpc="1"),
            reply()[:-1],
            b"bad\n",
            b"\xff\n",
            b" " * 65536 + reply(),
            reply().replace(b'{"jsonrpc"', b'{"id":1,"jsonrpc"'),
        ):
            self.assertEqual(self.exchange(data)["core"], "invalid_reply")

    def test_timeout(self):
        with patch.object(health, "_TIMEOUT", 0.1):
            self.assertEqual(self.exchange(None)["core"], "timeout")

    def test_untrusted_peer_gets_nothing(self):
        with patch.object(health, "_peer_uid", return_value=os.getuid() + 1):
            self.assertEqual(self.exchange(None)["core"], "untrusted")
            self.client.sendall.assert_not_called()

    def test_endpoint(self):
        self.assertEqual(health.probe()["core"], "missing")
        self.endpoint.symlink_to("missing")
        self.assertEqual(health.probe()["core"], "untrusted")
        self.endpoint.unlink()
        self.endpoint.touch()
        self.assertEqual(health.probe()["core"], "untrusted")
        with patch.object(health.stat, "S_ISSOCK", return_value=True):
            for error, expected in (
                (ConnectionRefusedError(), "refused"),
                (PermissionError("secret"), "permission_denied"),
            ):
                with patch.object(socket.socket, "connect", side_effect=error):
                    self.assertEqual(health.probe()["core"], expected)
        self.endpoint.parent.chmod(0o755)
        self.assertEqual(health.probe()["core"], "untrusted")

    def test_state(self):
        base = self.home / ".local/state"
        core = base / "herdr-core/default"
        core.mkdir(parents=True, mode=0o700)
        issue = base / "hc-agents"
        issue.mkdir(mode=0o500)
        self.assertEqual(
            health.probe(),
            {
                "core": "missing",
                "core_state": "writable",
                "issue_state": "read_only",
            },
        )
        issue.rmdir()
        issue.symlink_to(core)
        core.chmod(0o755)
        self.assertEqual(health.probe()["issue_state"], "unavailable")
        self.assertEqual(health.probe()["core_state"], "unavailable")

    def test_cli_defaults(self):
        self.assertTrue(health.default_environment())
        for key in (
            "HOME",
            "XDG_RUNTIME_DIR",
            "XDG_STATE_HOME",
            "XDG_CONFIG_HOME",
            "HC_SESSION",
            "HC_SOCKET",
        ):
            with patch.dict(os.environ, {key: "other"}):
                self.assertFalse(health.default_environment())
        with patch.dict(
            os.environ,
            HC_SESSION="default",
            HC_READY_MS="1000",
            HC_TERMINAL_SOCKET="set",
        ):
            self.assertTrue(health.default_environment())
        config = self.home / ".config/herdr-core/config.toml"
        config.parent.mkdir(parents=True)
        config.touch()
        self.assertFalse(health.default_environment())
