from pathlib import Path

import pytest

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import Features
from dspico_build.lock import Component
from dspico_build.steps import firmware, wrfuxxed
from tests.fakes import FakeRunner

NAMES = ("dldi", "wrfuxxed", "firmware", "firm-to-nds")


def _component(name: str) -> Component:
    return Component(
        name=name, url=f"https://example.invalid/{name}", branch="main", commit="a" * 40
    )


def _ctx(
    tmp_path: Path, *, wrfuxxed_on: bool = False, f3ds: bool = False, dsi: bool = False
) -> BuildContext:
    for d in ("inputs", "stage", "work", "cache"):
        (tmp_path / d).mkdir(exist_ok=True)
    ctx = BuildContext(
        inputs=tmp_path / "inputs",
        stage=tmp_path / "stage",
        work=tmp_path / "work",
        cache=tmp_path / "cache",
        lock={n: _component(n) for n in NAMES},
        features=Features(wrfuxxed=wrfuxxed_on, ntrboot_3ds=f3ds, ntrboot_dsi=dsi, notes=()),
        runner=FakeRunner(),
    )
    enc = ctx.stage / "encryptor" / "default.nds"
    enc.parent.mkdir()
    enc.write_bytes(b"ENC")
    ctx.artifacts["encrypted_nds"] = enc
    ctx.artifacts["dldi"] = ctx.stage / "dldi" / "d.dldi"
    return ctx


def _fake(ctx: BuildContext) -> FakeRunner:
    assert isinstance(ctx.runner, FakeRunner)
    return ctx.runner


def _repo(ctx: BuildContext) -> Path:
    repo = ctx.work / "firmware"
    (repo / "roms").mkdir(parents=True)
    return repo


def _inputs(ctx: BuildContext, rel: str, data: bytes) -> None:
    p = ctx.inputs / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def _patch_checkout(
    monkeypatch: pytest.MonkeyPatch,
    ctx: BuildContext,
    seen: list[tuple[str, dict[str, object]]] | None = None,
) -> Path:
    repo = _repo(ctx)
    f2n = ctx.work / "firm-to-nds"
    f2n.mkdir()

    def fake_checkout(component: Component, *a: object, **k: object) -> Path:
        if seen is not None:
            seen.append((component.name, dict(k)))
        return {"firmware": repo, "firm-to-nds": f2n}[component.name]

    monkeypatch.setattr(firmware, "checkout", fake_checkout)
    return repo


def test_macro_uncommented_once(tmp_path: Path) -> None:
    f = tmp_path / "CMakeLists.txt"
    f.write_text("  #DSPICO_ENABLE_WRFUXXED # c\n")
    firmware.enable_wrfuxxed_macro(f)
    assert f.read_text() == "  DSPICO_ENABLE_WRFUXXED # c\n"


def test_macro_missing_errors(tmp_path: Path) -> None:
    f = tmp_path / "CMakeLists.txt"
    f.write_text("nothing\n")
    with pytest.raises(BuildError, match="found 0"):
        firmware.enable_wrfuxxed_macro(f)


def test_macro_twice_errors(tmp_path: Path) -> None:
    f = tmp_path / "CMakeLists.txt"
    f.write_text("#DSPICO_ENABLE_WRFUXXED\n  # DSPICO_ENABLE_WRFUXXED\n")
    with pytest.raises(BuildError, match="found 2"):
        firmware.enable_wrfuxxed_macro(f)


def test_place_roms_plain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _patch_checkout(monkeypatch, ctx)
    (repo / "roms" / "upstream.nds").write_bytes(b"STALE")
    slots = firmware.place_roms(ctx, repo)
    assert sorted(p.name for p in (repo / "roms").glob("*.nds")) == ["default.nds"]
    assert (repo / "roms" / "default.nds").read_bytes() == b"ENC"
    assert not (repo / "roms" / "default.nds").is_symlink()
    assert slots == {"roms/default.nds": "encrypted bootloader"}
    assert _fake(ctx).calls == []


def test_place_roms_both_ntrboot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, f3ds=True, dsi=True)
    repo = _patch_checkout(monkeypatch, ctx)
    _inputs(ctx, "ntrboot/boot9strap_ntr.firm", b"F")
    _inputs(ctx, "ntrboot/default.gcd", b"GCD")
    f2n = ctx.work / "firm-to-nds"

    def convert(_cwd: Path | None) -> None:
        (repo / "roms" / "ntrboot.nds").write_bytes(b"CONV")

    _fake(ctx).on(["python3"], effect=convert)
    slots = firmware.place_roms(ctx, repo)
    expected = (
        "python3",
        str(f2n / "firm_to_nds.py"),
        str(ctx.inputs / "ntrboot/boot9strap_ntr.firm"),
        str(repo / "roms" / "ntrboot.nds"),
    )
    assert _fake(ctx).calls == [(expected, None)]
    assert (repo / "roms" / "ntrbootdsi.nds").read_bytes() == b"GCD"
    assert slots == {
        "roms/default.nds": "encrypted bootloader",
        "roms/ntrboot.nds": "ntrboot/boot9strap_ntr.firm (converted)",
        "roms/ntrbootdsi.nds": "ntrboot/default.gcd",
    }


def test_place_roms_gcd_only_goes_to_ntrboot_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path, dsi=True)
    repo = _patch_checkout(monkeypatch, ctx)
    _inputs(ctx, "ntrboot/default.gcd", b"GCD")
    slots = firmware.place_roms(ctx, repo)
    assert slots == {
        "roms/default.nds": "encrypted bootloader",
        "roms/ntrboot.nds": "ntrboot/default.gcd",
    }
    assert (repo / "roms" / "ntrboot.nds").read_bytes() == b"GCD"
    assert not (repo / "roms" / "ntrbootdsi.nds").exists()


def test_place_roms_firm_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, f3ds=True)
    repo = _patch_checkout(monkeypatch, ctx)
    _inputs(ctx, "ntrboot/boot9strap_ntr.firm", b"F")

    def convert(_cwd: Path | None) -> None:
        (repo / "roms" / "ntrboot.nds").write_bytes(b"CONV")

    _fake(ctx).on(["python3"], effect=convert)
    slots = firmware.place_roms(ctx, repo)
    assert slots == {
        "roms/default.nds": "encrypted bootloader",
        "roms/ntrboot.nds": "ntrboot/boot9strap_ntr.firm (converted)",
    }
    assert (repo / "roms" / "ntrboot.nds").read_bytes() == b"CONV"
    assert not (repo / "roms" / "ntrbootdsi.nds").exists()


def test_firm_to_nds_without_output_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, f3ds=True)
    repo = _patch_checkout(monkeypatch, ctx)
    _inputs(ctx, "ntrboot/boot9strap_ntr.firm", b"F")
    with pytest.raises(BuildError, match="ntrboot.nds"):
        firmware.place_roms(ctx, repo)


def test_wrfuxxed_slots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, wrfuxxed_on=True)
    repo = _patch_checkout(monkeypatch, ctx)
    _inputs(ctx, "wrfuxxed/dsimode.nds", b"DSI")
    ctx.artifacts["wrfuxxed_bin"] = ctx.stage / "wrfuxxed" / "uartBufv060.bin"
    ctx.artifacts["wrfuxxed_bin"].parent.mkdir()
    ctx.artifacts["wrfuxxed_bin"].write_bytes(b"UART")
    slots = firmware.place_roms(ctx, repo)
    assert slots == {
        "roms/default.nds": "encrypted bootloader",
        "roms/dsimode.nds": "wrfuxxed/dsimode.nds",
        "data/uartBufv060.bin": "built WRFUxxed payload",
    }
    assert (repo / "roms" / "dsimode.nds").read_bytes() == b"DSI"
    assert (repo / "data" / "uartBufv060.bin").read_bytes() == b"UART"


def test_wrfuxxed_skipped_when_feature_off(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    wrfuxxed.run(ctx)
    assert _fake(ctx).calls == []
    assert "wrfuxxed_bin" not in ctx.artifacts


def test_wrfuxxed_builds_and_patches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, wrfuxxed_on=True)
    repo = ctx.work / "wrfuxxed"
    repo.mkdir()
    monkeypatch.setattr(wrfuxxed, "checkout", lambda *a, **k: repo)
    patched: list[Path] = []
    monkeypatch.setattr(wrfuxxed, "make", lambda *a: (repo / "uartBufv060.bin").write_bytes(b"U"))
    monkeypatch.setattr(wrfuxxed, "dldi_patch", lambda _c, t: patched.append(t))
    wrfuxxed.run(ctx)
    assert patched == [repo / "uartBufv060.bin"]
    assert ctx.need("wrfuxxed_bin") == ctx.stage / "wrfuxxed" / "uartBufv060.bin"
    assert ctx.need("wrfuxxed_bin").read_bytes() == b"U"


def test_firmware_uf2_renamed_and_registered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path)
    repo = _patch_checkout(monkeypatch, ctx)
    (repo / "CMakeLists.txt").write_text("#DSPICO_ENABLE_WRFUXXED\n")

    def build(_cwd: Path | None) -> None:
        (repo / "build").mkdir()
        (repo / "build" / "pico_whatever.uf2").write_bytes(b"UF2")

    _fake(ctx).on(["bash", "compile.sh"], effect=build)
    firmware.run(ctx)
    out = ctx.stage / "firmware" / "DSpico.uf2"
    assert ctx.need("firmware_uf2") == out
    assert out.read_bytes() == b"UF2"
    assert (("bash", "compile.sh"), repo) in _fake(ctx).calls
    assert ctx.info["firmware_slots"] == {"roms/default.nds": "encrypted bootloader"}
    assert (repo / "CMakeLists.txt").read_text() == "#DSPICO_ENABLE_WRFUXXED\n"


def test_run_enables_macro_and_uses_submodules_with_wrfuxxed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path, wrfuxxed_on=True)
    seen: list[tuple[str, dict[str, object]]] = []
    repo = _patch_checkout(monkeypatch, ctx, seen)
    (repo / "CMakeLists.txt").write_text("  #DSPICO_ENABLE_WRFUXXED # c\n")
    _inputs(ctx, "wrfuxxed/dsimode.nds", b"DSI")
    uart = ctx.stage / "wrfuxxed" / "uartBufv060.bin"
    uart.parent.mkdir()
    uart.write_bytes(b"U")
    ctx.artifacts["wrfuxxed_bin"] = uart

    def build(_cwd: Path | None) -> None:
        (repo / "build").mkdir()
        (repo / "build" / "x.uf2").write_bytes(b"UF2")

    _fake(ctx).on(["bash", "compile.sh"], effect=build)
    firmware.run(ctx)
    assert (repo / "CMakeLists.txt").read_text() == "  DSPICO_ENABLE_WRFUXXED # c\n"
    assert ("firmware", {"submodules": True}) in seen


def test_run_without_wrfuxxed_artifact_fails_before_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path, wrfuxxed_on=True)
    seen: list[tuple[str, dict[str, object]]] = []
    _patch_checkout(monkeypatch, ctx, seen)
    with pytest.raises(BuildError, match="wrfuxxed_bin"):
        firmware.run(ctx)
    assert seen == []


def test_missing_input_names_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path, dsi=True)
    repo = _patch_checkout(monkeypatch, ctx)
    with pytest.raises(BuildError, match=r"ntrboot/default\.gcd"):
        firmware.place_roms(ctx, repo)


def test_stale_roms_removed_case_insensitively(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path)
    repo = _patch_checkout(monkeypatch, ctx)
    (repo / "roms" / "Old.NDS").write_bytes(b"STALE")
    firmware.place_roms(ctx, repo)
    assert [p.name for p in (repo / "roms").iterdir()] == ["default.nds"]
