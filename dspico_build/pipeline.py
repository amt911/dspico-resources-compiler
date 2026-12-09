"""Run the build steps in order inside an atomically swapped output directory."""

import shutil
from collections.abc import Callable
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.inputs import InputReport
from dspico_build.outputs import staged_output
from dspico_build.outputs import write_build_info as write_build_info  # patched by tests
from dspico_build.steps import (
    bootloader,
    dldi,
    encrypt,
    firmware,
    launcher,
    loader,
    sd_card,
    wrfuxxed,
)

STEPS: tuple[tuple[str, Callable[[BuildContext], None]], ...] = (
    ("dldi", dldi.run),
    ("bootloader", bootloader.run),
    ("encrypt", encrypt.run),
    ("wrfuxxed", wrfuxxed.run),
    ("firmware", firmware.run),
    ("loader", loader.run),
    ("launcher", launcher.run),
    ("sd_card", sd_card.run),
)


def run_build(
    ctx: BuildContext, *, out_root: Path, report: InputReport, toolchain: str, run_id: str
) -> None:
    """Run every step into a staging dir; `ctx.work` is deleted even on failure."""
    try:
        with staged_output(out_root, run_id) as stage:
            ctx.stage = stage
            total = len(STEPS)
            for index, (name, step) in enumerate(STEPS, start=1):
                print(f"[{index}/{total}] {name}", flush=True)
                step(ctx)
            write_build_info(stage, ctx, report, toolchain)
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)
