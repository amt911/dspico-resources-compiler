"""Step: build the DSpico DLDI driver."""

import shutil

from dspico_build.context import BuildContext
from dspico_build.sources import checkout
from dspico_build.steps.common import find_one, make


def run(ctx: BuildContext) -> None:
    repo = checkout(ctx.lock["dldi"], ctx.cache, ctx.work, ctx.runner)
    make(ctx, repo)
    built = find_one(repo, "*.dldi")
    out = ctx.stage / "dldi"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, out / built.name)
    ctx.artifacts["dldi"] = out / built.name
    print(f"✓ DLDI driver: {built.name}")
