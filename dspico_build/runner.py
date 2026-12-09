"""The single side-effect seam for running external commands."""

import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dspico_build.errors import BuildError


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str


class Runner(Protocol):
    def run(
        self,
        cmd: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> CommandResult: ...


class SubprocessRunner:
    """Runs real commands: stdout is echoed live and captured; stderr goes straight to the log."""

    def run(
        self,
        cmd: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> CommandResult:
        try:
            proc = subprocess.Popen(
                list(cmd),
                cwd=cwd,
                env=None if env is None else dict(env),
                stdout=subprocess.PIPE,
                text=True,
                errors="replace",
            )
        except OSError as exc:
            raise BuildError(f"cannot start command: {shlex.join(cmd)}: {exc}") from exc
        lines: list[str] = []
        stream = proc.stdout
        if stream is None:
            raise BuildError(f"cannot read the output of: {shlex.join(cmd)}")
        with stream:
            for line in stream:
                print(line, end="", flush=True)
                lines.append(line)
        returncode = proc.wait()
        if check and returncode != 0:
            raise BuildError(f"command failed ({returncode}): {shlex.join(cmd)}")
        return CommandResult(returncode, "".join(lines))
