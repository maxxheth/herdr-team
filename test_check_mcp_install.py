import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_mcp_install as checker


class InstallCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.source = self.home / "checkout"
        self.source.mkdir()
        self.target = self.home / ".local/share/herdr-mcp"
        self.target.mkdir(parents=True, mode=0o700)
        for name in ("hc_mcp.py", "parallel_job.py"):
            (self.source / name).write_bytes(b"fixture")
            (self.target / name).write_bytes(b"fixture")
            (self.target / name).chmod(0o600)

    def problems(self):
        return list(checker.issues(self.source, self.target))

    def test_cli(self):
        script = self.source / "check_mcp_install.py"
        script.write_bytes(Path(checker.__file__).read_bytes())

        def run():
            return subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(script)],
                env=dict(os.environ, HOME=str(self.home)),
                capture_output=True,
                text=True,
            )

        self.assertEqual(run().returncode, 0)
        (self.target / "parallel_job.py").write_bytes(b"changed")
        (self.target / "hc_mcp.py").unlink()
        (self.target / "extra").mkdir()
        result = run()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            result.stderr.splitlines(),
            [
                "Unexpected: 'extra'",
                "Missing: 'hc_mcp.py'",
                "Changed: 'parallel_job.py'",
            ],
        )

    def test_permissions_and_owner(self):
        self.target.chmod(0o755)
        self.assertTrue(self.problems())
        self.target.chmod(0o700)
        with patch.object(checker.os, "getuid", return_value=os.getuid() + 1):
            self.assertTrue(self.problems())
        (self.target / "hc_mcp.py").chmod(0o644)
        self.assertIn("hc_mcp.py", self.problems()[0])

    def test_reject_links_on_either_side(self):
        for directory in (self.source, self.target):
            with self.subTest(directory=directory):
                path = directory / "hc_mcp.py"
                path.unlink()
                path.symlink_to(directory / "parallel_job.py")
                self.assertIn("hc_mcp.py", self.problems()[0])
                path.unlink()
                path.write_bytes(b"fixture")
                path.chmod(0o600)

    def test_empty_inventory(self):
        for directory in (self.source, self.target):
            for path in directory.iterdir():
                path.unlink()
        self.assertTrue(self.problems())
