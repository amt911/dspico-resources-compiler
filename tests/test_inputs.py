import hashlib
from pathlib import Path

import pytest

from dspico_build import inputs
from dspico_build.errors import BuildError
from dspico_build.inputs import (
    KNOWN_INPUTS,
    KnownInput,
    flags_from_env,
    select_features,
    verify_inputs,
)

_SIZES = {k.relpath: k.size for k in KNOWN_INPUTS}


def _put(root: Path, relpath: str, data: bytes | None = None) -> None:
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    size = _SIZES.get(relpath)
    path.write_bytes(data if data is not None else b"x" * (size or 8))


def _full_blowfish(root: Path) -> None:
    _put(root, "blowfish/biosnds7.rom")
    _put(root, "blowfish/biosdsi7.rom")


def test_matching_size_unknown_hash_warns(tmp_path: Path) -> None:
    _full_blowfish(tmp_path)
    report = verify_inputs(tmp_path)
    assert report.errors == []
    known = {k.relpath: k.sha1 for k in KNOWN_INPUTS}["blowfish/biosnds7.rom"]
    actual = hashlib.sha1(b"x" * 16384).hexdigest()  # noqa: S324
    assert (
        f"blowfish/biosnds7.rom: SHA-1 {actual} does not match the known dump {known}; "
        "it may still work" in report.warnings
    )
    assert report.present["blowfish/biosnds7.rom"] == actual


def test_wrong_size_errors(tmp_path: Path) -> None:
    _put(tmp_path, "blowfish/biosnds7.rom", b"y" * 100)
    _put(tmp_path, "blowfish/biosdsi7.rom")
    report = verify_inputs(tmp_path)
    assert any("blowfish/biosnds7.rom" in e and "16384" in e and "100" in e for e in report.errors)


def test_missing_ntr_blowfish_errors(tmp_path: Path) -> None:
    _put(tmp_path, "blowfish/biosdsi7.rom")
    report = verify_inputs(tmp_path)
    assert any("biosnds7.rom" in e and "ntrBlowfish.bin" in e for e in report.errors)


def test_ntrblowfish_bin_satisfies_ntr(tmp_path: Path) -> None:
    _put(tmp_path, "blowfish/ntrBlowfish.bin")
    _put(tmp_path, "blowfish/twlBlowfish.bin")
    report = verify_inputs(tmp_path)
    assert report.errors == []
    assert report.warnings and all("SHA-1" in w for w in report.warnings)


def test_missing_twl_warns(tmp_path: Path) -> None:
    _put(tmp_path, "blowfish/biosnds7.rom")
    report = verify_inputs(tmp_path)
    assert report.errors == []
    assert any("biosdsi7.rom" in w and "twlBlowfish.bin" in w for w in report.warnings)


def test_unrecognised_file_warns(tmp_path: Path) -> None:
    _full_blowfish(tmp_path)
    _put(tmp_path, "blowfish/BIOSNDS7.ROM", b"z")
    _put(tmp_path, "ntrboot/boot9strap_ntr.firm.zip", b"z")
    report = verify_inputs(tmp_path)
    warnings = "\n".join(report.warnings)
    assert "unrecognised file blowfish/BIOSNDS7.ROM (expected one of " in warnings
    assert "unrecognised file ntrboot/boot9strap_ntr.firm.zip (expected one of " in warnings
    assert "blowfish/BIOSNDS7.ROM" not in report.present


def test_gitkeep_ignored(tmp_path: Path) -> None:
    _full_blowfish(tmp_path)
    for d in ("blowfish", "wrfuxxed", "ntrboot"):
        _put(tmp_path, f"{d}/.gitkeep", b"")
    assert not any("unrecognised" in w for w in verify_inputs(tmp_path).warnings)


def test_missing_root_errors(tmp_path: Path) -> None:
    report = verify_inputs(tmp_path / "nope")
    assert report.errors == [f"inputs directory {tmp_path / 'nope'} not found"]


def test_known_hash_no_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sha = hashlib.sha1(b"abc").hexdigest()  # noqa: S324
    monkeypatch.setattr(
        inputs,
        "KNOWN_INPUTS",
        (KnownInput("blowfish/biosnds7.rom", 3, sha), KnownInput("blowfish/biosdsi7.rom", 3, sha)),
    )
    _put(tmp_path, "blowfish/biosnds7.rom", b"abc")
    _put(tmp_path, "blowfish/biosdsi7.rom", b"abc")
    report = verify_inputs(tmp_path)
    assert report.errors == []
    assert report.warnings == []
    assert report.present == {"blowfish/biosnds7.rom": sha, "blowfish/biosdsi7.rom": sha}


def test_optional_inputs_in_present_without_warning_when_absent(tmp_path: Path) -> None:
    _full_blowfish(tmp_path)
    report = verify_inputs(tmp_path)
    assert "wrfuxxed/dsimode.nds" not in report.present
    assert not any("dsimode" in w or "ntrboot" in w for w in report.warnings)


def test_features_auto_off(tmp_path: Path) -> None:
    f = select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False)
    assert (f.wrfuxxed, f.ntrboot_3ds, f.ntrboot_dsi) == (False, False, False)
    assert f.notes


def test_wrfuxxed_auto_on(tmp_path: Path) -> None:
    _put(tmp_path, "wrfuxxed/dsimode.nds")
    f = select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False)
    assert f.wrfuxxed
    assert any("wrfuxxed" in n and "dsimode.nds" in n for n in f.notes)


def test_ntrboot_firm_and_gcd(tmp_path: Path) -> None:
    _put(tmp_path, "ntrboot/boot9strap_ntr.firm")
    _put(tmp_path, "ntrboot/default.gcd")
    f = select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False)
    assert (f.ntrboot_3ds, f.ntrboot_dsi) == (True, True)


def test_ntrboot_firm_only(tmp_path: Path) -> None:
    _put(tmp_path, "ntrboot/boot9strap_ntr.firm")
    f = select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False)
    assert (f.ntrboot_3ds, f.ntrboot_dsi) == (True, False)
    assert any("ntrboot 3DS enabled: ntrboot/boot9strap_ntr.firm present" == n for n in f.notes)
    assert f.warnings == (
        "partial ntrboot set: boot9strap_ntr.firm without default.gcd, DSi ntrboot is unavailable",
    )


def test_ntrboot_gcd_only(tmp_path: Path) -> None:
    _put(tmp_path, "ntrboot/default.gcd")
    f = select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False)
    assert (f.ntrboot_3ds, f.ntrboot_dsi) == (False, True)
    assert "only default.gcd present: served on DSi and 3DS" in f.notes
    assert f.warnings == (
        "partial ntrboot set: default.gcd without boot9strap_ntr.firm, it is served on DSi and 3DS",
    )


def test_ntrboot_complete_and_absent_sets_do_not_warn(tmp_path: Path) -> None:
    assert select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False).warnings == ()
    _put(tmp_path, "ntrboot/boot9strap_ntr.firm")
    _put(tmp_path, "ntrboot/default.gcd")
    assert select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=False).warnings == ()


def test_required_wrfuxxed_absent_errors(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match=r"wrfuxxed/dsimode\.nds"):
        select_features(tmp_path, require_wrfuxxed=True, require_ntrboot=False)


def test_required_ntrboot_absent_errors(tmp_path: Path) -> None:
    with pytest.raises(BuildError) as exc:
        select_features(tmp_path, require_wrfuxxed=False, require_ntrboot=True)
    assert "ntrboot/boot9strap_ntr.firm" in str(exc.value)
    assert "ntrboot/default.gcd" in str(exc.value)


def test_required_present_ok(tmp_path: Path) -> None:
    _put(tmp_path, "wrfuxxed/dsimode.nds")
    _put(tmp_path, "ntrboot/default.gcd")
    f = select_features(tmp_path, require_wrfuxxed=True, require_ntrboot=True)
    assert f.wrfuxxed and f.ntrboot_dsi


def test_flags_from_env() -> None:
    assert flags_from_env({}) == (False, False)
    assert flags_from_env({"ENABLE_WRFUXXED": "1"}) == (True, False)
    assert flags_from_env({"ENABLE_NTRBOOT": "1", "ENABLE_WRFUXXED": "0"}) == (False, True)
    assert flags_from_env({"ENABLE_NTRBOOT": "true"}) == (False, False)
