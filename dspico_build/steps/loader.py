"""Step: build pico-loader and collect the files the SD card needs."""

import shutil
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.sources import checkout
from dspico_build.steps.common import make

DATA_FILES = ("aplist.bin", "savelist.bin", "patchlist.bin")


def _picoloader9(repo: Path) -> Path:
    exact = repo / "picoLoader9.bin"
    if exact.is_file():
        return exact
    candidates = sorted(p for p in repo.glob("picoLoader9*.bin") if p.is_file())
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise BuildError(f"no picoLoader9*.bin found at the root of {repo}")
    listing = ", ".join(p.name for p in candidates)
    raise BuildError(f"ambiguous picoLoader9 binaries in {repo}: {listing}")


def _required(path: Path) -> Path:
    if not path.is_file():
        raise BuildError(f"pico-loader did not produce {path.name}: {path}")
    return path


def run(ctx: BuildContext) -> None:
    repo = checkout(ctx.lock["pico-loader"], ctx.cache, ctx.work, ctx.runner, submodules=True)
    make(ctx, repo)
    files = {
        "picoLoader7.bin": _required(repo / "picoLoader7.bin"),
        "picoLoader9.bin": _picoloader9(repo),
        **{name: _required(repo / "data" / name) for name in DATA_FILES},
    }
    out = ctx.stage / "pico-loader"
    out.mkdir(parents=True, exist_ok=True)
    for name, src in files.items():
        shutil.copyfile(src, out / name)
    ctx.artifacts["loader_dir"] = out
    print(f"✓ pico-loader built: {', '.join(files)}")
