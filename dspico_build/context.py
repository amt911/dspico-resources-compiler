"""Shared state handed from one build step to the next."""

from dataclasses import dataclass, field
from pathlib import Path

from dspico_build.errors import BuildError
from dspico_build.inputs import Features
from dspico_build.lock import Component
from dspico_build.runner import Runner


@dataclass
class BuildContext:
    inputs: Path
    stage: Path
    work: Path
    cache: Path
    lock: dict[str, Component]
    features: Features
    runner: Runner
    artifacts: dict[str, Path] = field(default_factory=dict)
    info: dict[str, object] = field(default_factory=dict)

    def need(self, key: str) -> Path:
        try:
            return self.artifacts[key]
        except KeyError:
            raise BuildError(f"artifact '{key}' missing — did its step run?") from None
