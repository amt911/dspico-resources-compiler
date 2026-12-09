"""Step: assemble the SD card tree and assert the layout the boot chain reads."""

import shutil
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError

REQUIRED_SD_PATHS = (
    "_picoboot.nds",
    "_pico/picoLoader7.bin",
    "_pico/picoLoader9.bin",
    "_pico/aplist.bin",
    "_pico/savelist.bin",
    "_pico/patchlist.bin",
)


def _copy_into(src_root: Path, dest_root: Path) -> None:
    """Copy every file under `src_root` into `dest_root`, refusing to overwrite."""
    for src in sorted(src_root.rglob("*")):
        dest = dest_root / src.relative_to(src_root)
        if src.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        if dest.exists():
            raise BuildError(
                f"name collision in SD card: _pico/{dest.relative_to(dest_root).as_posix()}"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


def assemble(ctx: BuildContext) -> Path:
    launcher = ctx.need("launcher_dir")
    loader = ctx.need("loader_dir")
    sd = ctx.stage / "sd_card"
    if sd.exists():
        shutil.rmtree(sd)
    (sd / "_pico").mkdir(parents=True)
    _copy_into(launcher / "_pico", sd / "_pico")
    _copy_into(loader, sd / "_pico")
    shutil.copyfile(launcher / "LAUNCHER.nds", sd / "_picoboot.nds")
    return sd


def check_sd(sd: Path) -> None:
    missing = [p for p in REQUIRED_SD_PATHS if not (sd / p).is_file()]
    if missing:
        raise BuildError(f"SD card layout incomplete, missing: {', '.join(missing)}")
    empty = [p for p in REQUIRED_SD_PATHS if (sd / p).stat().st_size == 0]
    if empty:
        raise BuildError(f"SD card layout has empty files: {', '.join(empty)}")


def run(ctx: BuildContext) -> None:
    sd = assemble(ctx)
    check_sd(sd)
    ctx.artifacts["sd_card"] = sd
    print(f"✓ SD card assembled and verified: {sd}")
