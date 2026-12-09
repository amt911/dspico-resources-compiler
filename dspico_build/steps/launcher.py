"""Step: build pico-launcher (LAUNCHER.nds and its `_pico/` resources)."""

import shutil

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.sources import checkout
from dspico_build.steps.common import make


def run(ctx: BuildContext) -> None:
    repo = checkout(ctx.lock["pico-launcher"], ctx.cache, ctx.work, ctx.runner, submodules=True)
    make(ctx, repo)
    nds = repo / "LAUNCHER.nds"
    pico = repo / "_pico"
    if not nds.is_file():
        raise BuildError(f"pico-launcher did not produce LAUNCHER.nds: {nds}")
    if not pico.is_dir():
        raise BuildError(f"pico-launcher did not produce the _pico directory: {pico}")
    out = ctx.stage / "pico-launcher"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copyfile(nds, out / "LAUNCHER.nds")
    shutil.copytree(pico, out / "_pico")
    ctx.artifacts["launcher_dir"] = out
    print("✓ pico-launcher built: LAUNCHER.nds + _pico/")
