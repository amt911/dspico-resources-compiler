"""Step: build the WRFUxxed payload and DLDI-patch it (only with the wrfuxxed feature)."""

import shutil

from dspico_build.context import BuildContext
from dspico_build.sources import checkout
from dspico_build.steps.common import dldi_patch, find_one, make


def run(ctx: BuildContext) -> None:
    if not ctx.features.wrfuxxed:
        print("- WRFUxxed skipped (feature not enabled)")
        return
    ctx.need("dldi")  # fail before the (slow) checkout and build
    repo = checkout(ctx.lock["wrfuxxed"], ctx.cache, ctx.work, ctx.runner)
    make(ctx, repo)
    built = find_one(repo, "uartBufv060.bin")
    dldi_patch(ctx, built)
    out = ctx.stage / "wrfuxxed"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, out / built.name)
    ctx.artifacts["wrfuxxed_bin"] = out / built.name
    print(f"✓ WRFUxxed built and DLDI-patched: {built.name}")
