"""Step: build the Pico firmware (edo9300 fork) with the ROMs placed in its slots."""

import re
import shutil
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.sources import checkout
from dspico_build.steps.common import find_one

_MACRO = re.compile(r"^(\s*)#\s*(DSPICO_ENABLE_WRFUXXED)", re.MULTILINE)


def enable_wrfuxxed_macro(cmakelists: Path) -> None:
    """Uncomment the single `DSPICO_ENABLE_WRFUXXED` line of the firmware's CMakeLists.txt."""
    text = cmakelists.read_text()
    found = len(_MACRO.findall(text))
    if found != 1:
        raise BuildError(
            f"CMakeLists.txt: expected one commented DSPICO_ENABLE_WRFUXXED line, found {found}"
        )
    cmakelists.write_text(_MACRO.sub(r"\1\2", text))


def _copy_slot(src: Path, dest: Path) -> None:
    if not src.is_file():
        raise BuildError(f"missing input for {dest.parent.name}/{dest.name}: {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def place_roms(ctx: BuildContext, repo: Path) -> dict[str, str]:
    """Copy the ROMs into the firmware's `roms/` slots; returns slot -> source description."""
    roms = repo / "roms"
    roms.mkdir(exist_ok=True)
    for stale in roms.iterdir():
        if stale.suffix.lower() == ".nds":
            stale.unlink()  # never serve an upstream placeholder ROM
    slots: dict[str, str] = {}

    _copy_slot(ctx.need("encrypted_nds"), roms / "default.nds")
    slots["roms/default.nds"] = "encrypted bootloader"

    if ctx.features.wrfuxxed:
        _copy_slot(ctx.inputs / "wrfuxxed/dsimode.nds", roms / "dsimode.nds")
        slots["roms/dsimode.nds"] = "wrfuxxed/dsimode.nds"
        _copy_slot(ctx.need("wrfuxxed_bin"), repo / "data" / "uartBufv060.bin")
        slots["data/uartBufv060.bin"] = "built WRFUxxed payload"

    gcd = ctx.inputs / "ntrboot/default.gcd"
    if ctx.features.ntrboot_3ds:
        tool = checkout(ctx.lock["firm-to-nds"], ctx.cache, ctx.work, ctx.runner)
        target = roms / "ntrboot.nds"
        ctx.runner.run(
            [
                "python3",
                str(tool / "firm_to_nds.py"),
                str(ctx.inputs / "ntrboot/boot9strap_ntr.firm"),
                str(target),
            ]
        )
        if not target.is_file():
            raise BuildError(f"firm_to_nds.py did not produce {target}")
        slots["roms/ntrboot.nds"] = "ntrboot/boot9strap_ntr.firm (converted)"
        if ctx.features.ntrboot_dsi:
            _copy_slot(gcd, roms / "ntrbootdsi.nds")
            slots["roms/ntrbootdsi.nds"] = "ntrboot/default.gcd"
    elif ctx.features.ntrboot_dsi:
        _copy_slot(gcd, roms / "ntrboot.nds")
        slots["roms/ntrboot.nds"] = "ntrboot/default.gcd"
    return slots


def run(ctx: BuildContext) -> None:
    ctx.need("encrypted_nds")  # fail before the (slow) checkout
    ctx.need("dldi")
    if ctx.features.wrfuxxed:
        ctx.need("wrfuxxed_bin")
    repo = checkout(ctx.lock["firmware"], ctx.cache, ctx.work, ctx.runner, submodules=True)
    if ctx.features.wrfuxxed:
        enable_wrfuxxed_macro(repo / "CMakeLists.txt")
    ctx.info["firmware_slots"] = place_roms(ctx, repo)
    ctx.runner.run(["bash", "compile.sh"], cwd=repo)
    built = find_one(repo / "build", "*.uf2")
    out = ctx.stage / "firmware"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, out / "DSpico.uf2")
    ctx.artifacts["firmware_uf2"] = out / "DSpico.uf2"
    print(f"✓ Firmware built: {built.name} -> DSpico.uf2")
