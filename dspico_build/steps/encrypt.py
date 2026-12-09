"""Step: build DSRomEncryptor and encrypt the bootloader."""

import shutil
from pathlib import Path

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.sources import checkout
from dspico_build.steps.common import require_file

_BIN_REL = Path("DSRomEncryptor/bin/Release/net9.0")
_BLOWFISH = ("biosnds7.rom", "biosdsi7.rom", "ntrBlowfish.bin", "twlBlowfish.bin")
_MIN_ROM = 32768  # DSRomEncryptor processes the secure area up to 0x8000


def encrypt_rom(ctx: BuildContext, rom: Path, out: Path) -> Path:
    """Encrypt `rom` into `out`; ROMs below 32 KiB are padded on a copy in `ctx.work`."""
    source = rom
    if rom.stat().st_size < _MIN_ROM:
        print(f"- {rom.name} is {rom.stat().st_size} bytes: padded to {_MIN_ROM} for the encryptor")
        source = ctx.work / f"{rom.stem}_padded.nds"
        shutil.copyfile(rom, source)
        with source.open("r+b") as f:
            f.truncate(_MIN_ROM)
    ctx.runner.run(["dotnet", str(ctx.need("encryptor_dll")), str(source), str(out)])
    return require_file(out, "encrypted ROM (DSRomEncryptor produced nothing)")


def run(ctx: BuildContext) -> None:
    bootloader = ctx.need("bootloader_nds")
    repo = checkout(ctx.lock["encryptor"], ctx.cache, ctx.work, ctx.runner)
    ctx.runner.run(["dotnet", "build", "-c", "Release"], cwd=repo)
    bin_dir = repo / _BIN_REL
    if not bin_dir.is_dir():
        raise BuildError(f"DSRomEncryptor build output missing: {bin_dir}")
    dll = require_file(bin_dir / "DSRomEncryptor.dll", "DSRomEncryptor.dll")
    for name in _BLOWFISH:  # the tool looks for these next to itself
        src = ctx.inputs / "blowfish" / name
        if src.is_file():
            shutil.copy2(src, bin_dir / name)
    ctx.artifacts["encryptor_dll"] = dll

    encrypted = encrypt_rom(ctx, bootloader, repo / "default.nds")
    out = ctx.stage / "encryptor"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(encrypted, out / encrypted.name)
    ctx.artifacts["encrypted_nds"] = out / encrypted.name
    print(f"✓ Bootloader encrypted: {encrypted.name}")
