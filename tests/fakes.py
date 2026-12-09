"""Test doubles for the side-effect seams."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dspico_build.errors import BuildError
from dspico_build.runner import CommandResult

Effect = Callable[[Path | None], None]


@dataclass(frozen=True)
class _Script:
    prefix: tuple[str, ...]
    returncode: int
    stdout: str
    effect: Effect | None


class FakeRunner:
    """Records calls and answers from scripted responses; unscripted commands succeed."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple[str, ...], Path | None]] = []
        self._scripts: list[_Script] = []

    def on(
        self,
        prefix: Sequence[str],
        *,
        returncode: int = 0,
        stdout: str = "",
        effect: Effect | None = None,
    ) -> None:
        self._scripts.append(_Script(tuple(prefix), returncode, stdout, effect))

    def run(
        self,
        cmd: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        check: bool = True,
    ) -> CommandResult:
        del env
        argv = tuple(cmd)
        self.calls.append((argv, cwd))
        returncode, stdout = 0, ""
        for script in reversed(self._scripts):
            if argv[: len(script.prefix)] == script.prefix:
                returncode, stdout = script.returncode, script.stdout
                if script.effect is not None:
                    script.effect(cwd)
                break
        if check and returncode != 0:
            raise BuildError(f"command failed ({returncode}): {' '.join(argv)}")
        return CommandResult(returncode, stdout)
