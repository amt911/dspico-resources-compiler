"""Verify user-supplied inputs by size and SHA-1, and decide which optional features to build."""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dspico_build.errors import BuildError


@dataclass(frozen=True)
class KnownInput:
    relpath: str
    size: int | None
    sha1: str


KNOWN_INPUTS: tuple[KnownInput, ...] = (
    KnownInput("blowfish/biosnds7.rom", 16384, "24f67bdea115a2c847c8813a262502ee1607b7df"),
    KnownInput("blowfish/biosdsi7.rom", 65536, "c7c7570bfe51c3c7c5da3b01331b94e7e7cb4f53"),
    KnownInput("blowfish/ntrBlowfish.bin", 4256, "84e467f2485078e401a17a5f231e3fe6e9686648"),
    KnownInput("blowfish/twlBlowfish.bin", 4096, "2dea11191f28c6cc1956dadb8941affd4b2b5102"),
    KnownInput("wrfuxxed/dsimode.nds", None, "2d65fb7a0c62a4f08954b98c95f42b804fccfd26"),
    KnownInput("ntrboot/boot9strap_ntr.firm", None, "26bf0b603ec1c72fa648b27c5d547de05d447748"),
    KnownInput("ntrboot/default.gcd", None, "eca89918bbff86090a43e67f2805d9743e2ac343"),
)

_INPUT_DIRS = ("blowfish", "wrfuxxed", "ntrboot")
_NTR = ("blowfish/biosnds7.rom", "blowfish/ntrBlowfish.bin")
_TWL = ("blowfish/biosdsi7.rom", "blowfish/twlBlowfish.bin")
_WRFU = "wrfuxxed/dsimode.nds"
_FIRM = "ntrboot/boot9strap_ntr.firm"
_GCD = "ntrboot/default.gcd"


@dataclass
class InputReport:
    present: dict[str, str] = field(default_factory=dict)  # relpath -> sha1
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Features:
    wrfuxxed: bool
    ntrboot_3ds: bool
    ntrboot_dsi: bool
    notes: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def _sha1(path: Path) -> str:
    digest = hashlib.sha1()  # noqa: S324 - content identification, not security
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def verify_inputs(root: Path) -> InputReport:
    report = InputReport()
    if not root.is_dir():
        report.errors.append(f"inputs directory {root} not found")
        return report

    known = {k.relpath: k for k in KNOWN_INPUTS}
    for item in KNOWN_INPUTS:
        path = root / item.relpath
        if not path.is_file():
            continue
        size = path.stat().st_size
        if item.size is not None and size != item.size:
            report.errors.append(f"{item.relpath}: expected {item.size} bytes, found {size}")
            continue
        actual = _sha1(path)
        report.present[item.relpath] = actual
        if actual != item.sha1:
            report.warnings.append(
                f"{item.relpath}: SHA-1 {actual} does not match the known dump {item.sha1}; "
                "it may still work"
            )

    if not any((root / rel).is_file() for rel in _NTR):
        report.errors.append(f"missing NTR Blowfish: provide {_NTR[0]} or {_NTR[1]}")
    if not any((root / rel).is_file() for rel in _TWL):
        report.warnings.append(
            f"no TWL Blowfish ({_TWL[0]} or {_TWL[1]}): DSi-mode features will be unavailable"
        )

    for dirname in _INPUT_DIRS:
        directory = root / dirname
        if not directory.is_dir():
            continue
        expected = ", ".join(k.relpath for k in KNOWN_INPUTS if k.relpath.startswith(dirname + "/"))
        for path in sorted(directory.rglob("*")):
            rel = path.relative_to(root).as_posix()
            if path.is_file() and path.name != ".gitkeep" and rel not in known:
                report.warnings.append(f"unrecognised file {rel} (expected one of {expected})")
    return report


def select_features(root: Path, *, require_wrfuxxed: bool, require_ntrboot: bool) -> Features:
    has_wrfu = (root / _WRFU).is_file()
    has_firm = (root / _FIRM).is_file()
    has_gcd = (root / _GCD).is_file()
    notes: list[str] = []
    warnings: list[str] = []

    if require_wrfuxxed and not has_wrfu:
        raise BuildError(f"--wrfuxxed requires {_WRFU}, which is missing")
    if require_ntrboot and not (has_firm or has_gcd):
        raise BuildError(f"--ntrboot requires {_FIRM} or {_GCD}; neither is present")

    if has_wrfu:
        notes.append(f"wrfuxxed enabled: {_WRFU} present")
    else:
        notes.append(f"wrfuxxed disabled: {_WRFU} absent")

    ntrboot_3ds = has_firm
    ntrboot_dsi = has_gcd
    if has_firm:
        notes.append(f"ntrboot 3DS enabled: {_FIRM} present")
    if has_gcd:
        notes.append(f"ntrboot DSi enabled: {_GCD} present")
    if has_firm and not has_gcd:
        warnings.append(
            "partial ntrboot set: boot9strap_ntr.firm without default.gcd, "
            "DSi ntrboot is unavailable"
        )
    if has_gcd and not has_firm:
        ntrboot_dsi = True
        notes.append("only default.gcd present: served on DSi and 3DS")
        warnings.append(
            "partial ntrboot set: default.gcd without boot9strap_ntr.firm, "
            "it is served on DSi and 3DS"
        )
    if not (has_firm or has_gcd):
        notes.append(f"ntrboot disabled: {_FIRM} and {_GCD} absent")
    return Features(has_wrfu, ntrboot_3ds, ntrboot_dsi, tuple(notes), tuple(warnings))


def flags_from_env(env: Mapping[str, str]) -> tuple[bool, bool]:
    return env.get("ENABLE_WRFUXXED") == "1", env.get("ENABLE_NTRBOOT") == "1"
