import shutil
from pathlib import Path

import pytest

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import Features
from dspico_build.lock import Component
from dspico_build.steps import bootloader, common, dldi, encrypt
from tests.fakes import FakeRunner

BIN_REL = Path("DSRomEncryptor/bin/Release/net9.0")
_SEEN: tuple[list[int], list[Path]] = ([], [])
BLOWFISH = ("biosnds7.rom", "biosdsi7.rom", "ntrBlowfish.bin", "twlBlowfish.bin")


def _component(name: str) -> Component:
    return Component(
        name=name, url=f"https://example.invalid/{name}", branch="main", commit="a" * 40
    )


@pytest.fixture
def ctx(tmp_path: Path) -> BuildContext:
    for d in ("inputs", "stage", "work", "cache"):
        (tmp_path / d).mkdir()
    return BuildContext(
        inputs=tmp_path / "inputs",
        stage=tmp_path / "stage",
        work=tmp_path / "work",
        cache=tmp_path / "cache",
        lock={n: _component(n) for n in ("dldi", "bootloader", "encryptor")},
        features=Features(wrfuxxed=False, ntrboot_3ds=False, ntrboot_dsi=False, notes=()),
        runner=FakeRunner(),
    )


def _fake(ctx: BuildContext) -> FakeRunner:
    assert isinstance(ctx.runner, FakeRunner)
    return ctx.runner


def _repo(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, module: object, name: str) -> Path:
    repo = ctx.work / name
    repo.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "checkout", lambda *a, **k: repo)
    monkeypatch.setattr(shutil, "which", lambda _n: None)
    return repo


def test_dldi_artifact_copied_and_registered(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(ctx, monkeypatch, dldi, "dldi")

    def build(_cwd: Path | None) -> None:
        (repo / "out").mkdir()
        (repo / "out" / "d.dldi").write_bytes(b"D")

    _fake(ctx).on(["make"], effect=build)
    dldi.run(ctx)
    assert ctx.need("dldi") == ctx.stage / "dldi" / "d.dldi"
    assert ctx.need("dldi").read_bytes() == b"D"


def test_dldi_no_artifact_errors(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo(ctx, monkeypatch, dldi, "dldi")
    with pytest.raises(BuildError, match=r"\*\.dldi"):
        dldi.run(ctx)


def _bootloader_setup(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, tool: Path) -> Path:
    repo = _repo(ctx, monkeypatch, bootloader, "bootloader")
    monkeypatch.setenv("DLDITOOL", str(tool))

    def build(_cwd: Path | None) -> None:
        (repo / "BOOTLOADER.nds").write_bytes(b"B")

    _fake(ctx).on(["make"], effect=build)
    return repo


def test_bootloader_patched_with_dldi(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tool = tmp_path / "dlditool"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    repo = _bootloader_setup(ctx, monkeypatch, tool)
    ctx.artifacts["dldi"] = ctx.stage / "dldi" / "d.dldi"
    bootloader.run(ctx)
    patch_call = (str(tool), str(ctx.artifacts["dldi"]), str(repo / "BOOTLOADER.nds"))
    assert (patch_call, None) in _fake(ctx).calls
    assert ctx.need("bootloader_nds") == ctx.stage / "bootloader" / "BOOTLOADER.nds"
    assert ctx.need("bootloader_nds").read_bytes() == b"B"


def test_bootloader_without_dldi_errors(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _bootloader_setup(ctx, monkeypatch, tmp_path / "dlditool")
    with pytest.raises(BuildError, match="artifact 'dldi' missing"):
        bootloader.run(ctx)


def test_dldi_patch_tool_not_executable_errors(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DLDITOOL", str(tmp_path / "nope"))
    ctx.artifacts["dldi"] = tmp_path / "d.dldi"
    with pytest.raises(BuildError, match="nope"):
        common.dldi_patch(ctx, tmp_path / "x.nds")


def test_find_one_multiple_matches_lists_candidates(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "one.dldi").write_bytes(b"1")
    (tmp_path / "two.dldi").write_bytes(b"2")
    with pytest.raises(BuildError) as exc:
        common.find_one(tmp_path, "*.dldi")
    assert "one.dldi" in str(exc.value) and "two.dldi" in str(exc.value)


def test_find_one_respects_max_depth(tmp_path: Path) -> None:
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "x.dldi").write_bytes(b"1")
    with pytest.raises(BuildError):
        common.find_one(tmp_path, "*.dldi")


def test_make_prefers_male(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _n: "/usr/bin/male")
    common.make(ctx, tmp_path, "all")
    assert _fake(ctx).calls == [(("male", "all"), tmp_path)]


def _full_encrypt(
    ctx: BuildContext,
    monkeypatch: pytest.MonkeyPatch,
    *,
    produce_output: bool,
    rom_size: int = 40000,
) -> Path:
    repo = _repo(ctx, monkeypatch, encrypt, "encryptor")
    bin_dir = repo / BIN_REL
    sizes, parents = _SEEN
    sizes.clear()
    parents.clear()

    def build(_cwd: Path | None) -> None:
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / "DSRomEncryptor.dll").write_bytes(b"dll")

    def run_tool(_cwd: Path | None) -> None:
        argv = _fake(ctx).calls[-1][0]
        sizes.append(Path(argv[2]).stat().st_size)
        parents.append(Path(argv[2]).parent)
        if produce_output:
            Path(argv[3]).write_bytes(b"E")

    _fake(ctx).on(["dotnet", "build"], effect=build)
    _fake(ctx).on(["dotnet", str(bin_dir / "DSRomEncryptor.dll")], effect=run_tool)
    rom = ctx.stage / "bootloader" / "BOOTLOADER.nds"
    rom.parent.mkdir()
    rom.write_bytes(b"x" * rom_size)
    ctx.artifacts["bootloader_nds"] = rom
    return bin_dir


def test_encrypt_copies_only_present_blowfish(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _full_encrypt(ctx, monkeypatch, produce_output=True)
    (ctx.inputs / "blowfish").mkdir()
    for name in ("biosnds7.rom", "ntrBlowfish.bin"):
        (ctx.inputs / "blowfish" / name).write_bytes(b"k")
    encrypt.run(ctx)
    present = {n for n in BLOWFISH if (bin_dir / n).exists()}
    assert present == {"biosnds7.rom", "ntrBlowfish.bin"}


def test_encrypt_no_output_errors(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> None:
    _full_encrypt(ctx, monkeypatch, produce_output=False)
    with pytest.raises(BuildError, match="default.nds"):
        encrypt.run(ctx)


def test_encrypt_missing_dll_errors(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(ctx, monkeypatch, encrypt, "encryptor")
    ctx.artifacts["bootloader_nds"] = repo / "BOOTLOADER.nds"
    _fake(ctx).on(["dotnet", "build"], effect=lambda cwd: (repo / BIN_REL).mkdir(parents=True))
    with pytest.raises(BuildError, match="DSRomEncryptor.dll"):
        encrypt.run(ctx)


def test_encrypt_missing_bin_dir_errors(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(ctx, monkeypatch, encrypt, "encryptor")
    ctx.artifacts["bootloader_nds"] = repo / "BOOTLOADER.nds"
    with pytest.raises(BuildError, match="net9.0"):
        encrypt.run(ctx)


def test_encrypt_pads_small_rom_in_work_not_in_place(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _full_encrypt(ctx, monkeypatch, produce_output=True, rom_size=1000)
    rom = ctx.need("bootloader_nds")
    encrypt.run(ctx)
    assert rom.stat().st_size == 1000
    assert _SEEN[0] == [32768]
    assert _SEEN[1] == [ctx.work]
    assert ctx.need("encrypted_nds") == ctx.stage / "encryptor" / "default.nds"
    assert ctx.need("encryptor_dll") == bin_dir / "DSRomEncryptor.dll"


def test_encrypt_large_rom_not_copied(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> None:
    _full_encrypt(ctx, monkeypatch, produce_output=True, rom_size=40000)
    encrypt.run(ctx)
    assert _SEEN[0] == [40000]
    assert _SEEN[1] == [ctx.stage / "bootloader"]


def test_encrypt_announces_padding(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _full_encrypt(ctx, monkeypatch, produce_output=True, rom_size=1000)
    encrypt.run(ctx)
    assert "padded" in capsys.readouterr().out.lower()


def test_encrypt_large_rom_prints_no_padding_notice(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _full_encrypt(ctx, monkeypatch, produce_output=True, rom_size=40000)
    encrypt.run(ctx)
    assert "padded" not in capsys.readouterr().out.lower()


def test_require_file_returns_path_and_names_what(tmp_path: Path) -> None:
    present = tmp_path / "a.bin"
    present.write_bytes(b"x")
    assert common.require_file(present, "thing") == present
    with pytest.raises(BuildError, match=r"missing thing: .*nope\.bin"):
        common.require_file(tmp_path / "nope.bin", "thing")
