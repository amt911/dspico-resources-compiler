"""Helpers shared by the build steps."""

import os
import shutil
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError

_DEFAULT_DLDITOOL = "/opt/wonderful/thirdparty/blocksds/core/tools/dlditool/dlditool"


def require_file(path: Path, what: str) -> Path:
    """`path` itself when it is a file; otherwise a BuildError naming `what` was expected."""
    if not path.is_file():
        raise BuildError(f"missing {what}: {path}")
    return path


def make(ctx: BuildContext, repo: Path, *args: str) -> None:
    """Run `male` (Wonderful's make wrapper) when present, plain parallel `make` otherwise."""
    cmd = ["male"] if shutil.which("male") else ["make", f"-j{os.cpu_count() or 1}"]
    ctx.runner.run([*cmd, *args], cwd=repo)


def find_one(root: Path, pattern: str, *, max_depth: int = 2) -> Path:
    """The single file under `root` (at most `max_depth` levels deep) matching `pattern`."""
    matches = sorted(
        p
        for p in root.rglob(pattern)
        if p.is_file() and len(p.relative_to(root).parts) <= max_depth
    )
    if not matches:
        raise BuildError(f"no {pattern} found under {root} (depth <= {max_depth})")
    if len(matches) > 1:
        listing = ", ".join(str(m) for m in matches)
        raise BuildError(f"expected one {pattern} under {root}, found {len(matches)}: {listing}")
    return matches[0]


def dldi_patch(ctx: BuildContext, target: Path) -> None:
    """Patch `target` in place with the built DSpico DLDI driver."""
    dldi = ctx.need("dldi")
    tool = os.environ.get("DLDITOOL", _DEFAULT_DLDITOOL)
    if not (os.path.isfile(tool) and os.access(tool, os.X_OK)):
        raise BuildError(f"dlditool not found or not executable: {tool}")
    ctx.runner.run([tool, str(dldi), str(target)])
