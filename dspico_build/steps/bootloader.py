"""Step: build the DSpico bootloader and DLDI-patch it."""

import shutil

from dspico_build.context import BuildContext
from dspico_build.sources import checkout
from dspico_build.steps.common import dldi_patch, find_one, make


def run(ctx: BuildContext) -> None:
    ctx.need("dldi")  # fail before the (slow) checkout and build
    repo = checkout(ctx.lock["bootloader"], ctx.cache, ctx.work, ctx.runner, submodules=True)
    make(ctx, repo)
    built = find_one(repo, "BOOTLOADER.nds")
    dldi_patch(ctx, built)
    out = ctx.stage / "bootloader"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, out / built.name)
    ctx.artifacts["bootloader_nds"] = out / built.name
    print(f"✓ Bootloader built and DLDI-patched: {built.name}")
