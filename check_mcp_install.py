"""Read-only comparison of the private Herdr MCP runtime with this checkout."""

from pathlib import Path
import os
import stat
import sys


def issues(source, target):
    def private(path, mode):
        info = path.lstat()
        return info.st_uid == os.getuid() and info.st_mode == mode

    if not private(target, stat.S_IFDIR | 0o700):
        yield "Unexpected installation directory ownership, type or permissions"
        return
    expected = {
        p.name: p
        for p in source.iterdir()
        if p.name.startswith(("hc_", "parallel_")) and p.name.endswith(".py")
    }
    if not expected:
        yield "No runtime files found in checkout"
        return
    installed = {p.name for p in target.iterdir()}
    for name in sorted(expected.keys() | installed):
        if name not in expected:
            yield f"Unexpected: {name!r}"
        elif not stat.S_ISREG(expected[name].lstat().st_mode):
            yield f"Unexpected checkout file type: {name!r}"
        elif name not in installed:
            yield f"Missing: {name!r}"
        elif not private(target / name, stat.S_IFREG | 0o600):
            yield f"Check ownership, type or permissions: {name!r}"
        elif expected[name].read_bytes() != (target / name).read_bytes():
            yield f"Changed: {name!r}"


if __name__ == "__main__":
    try:
        problems = list(
            issues(
                Path(__file__).resolve().parent, Path.home() / ".local/share/herdr-mcp"
            )
        )
    except OSError as error:
        sys.exit(str(error))
    if problems:
        sys.exit("\n".join(problems))
    print("Installed Herdr MCP files and permissions match this checkout.")
