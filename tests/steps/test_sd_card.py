from pathlib import Path

import pytest

from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import Features
from dspico_build.lock import Component
from dspico_build.steps import launcher, loader, sd_card
from tests.fakes import FakeRunner

LOADER_DATA = ("aplist.bin", "savelist.bin", "patchlist.bin")


def _component(name: str) -> Component:
    return Component(
        name=name, url=f"https://example.invalid/{name}", branch="main", commit="a" * 40
    )


def _ctx(tmp_path: Path) -> BuildContext:
    for d in ("inputs", "stage", "work", "cache"):
        (tmp_path / d).mkdir(exist_ok=True)
    return BuildContext(
        inputs=tmp_path / "inputs",
        stage=tmp_path / "stage",
        work=tmp_path / "work",
        cache=tmp_path / "cache",
        lock={n: _component(n) for n in ("pico-loader", "pico-launcher")},
        features=Features(wrfuxxed=False, ntrboot_3ds=False, ntrboot_dsi=False, notes=()),
        runner=FakeRunner(),
    )


def _fake(ctx: BuildContext) -> FakeRunner:
    assert isinstance(ctx.runner, FakeRunner)
    return ctx.runner


def _loader_repo(
    ctx: BuildContext, monkeypatch: pytest.MonkeyPatch, *, bins: tuple[str, ...]
) -> Path:
    repo = ctx.work / "pico-loader"
    (repo / "data").mkdir(parents=True)
    for name in ("picoLoader7.bin", *bins):
        (repo / name).write_bytes(name.encode())
    for name in LOADER_DATA:
        (repo / "data" / name).write_bytes(name.encode())
    monkeypatch.setattr(loader, "checkout", lambda *a, **k: repo)
    return repo


def test_loader_prefers_exact_picoloader9(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    seen: list[dict[str, object]] = []

    repo = _loader_repo(ctx, monkeypatch, bins=("picoLoader9.bin", "picoLoader9_extra.bin"))

    def fake_checkout(component: Component, *a: object, **k: object) -> Path:
        seen.append(dict(k))
        return repo

    monkeypatch.setattr(loader, "checkout", fake_checkout)
    loader.run(ctx)
    out = ctx.need("loader_dir")
    assert out == ctx.stage / "pico-loader"
    assert (out / "picoLoader9.bin").read_bytes() == b"picoLoader9.bin"
    assert sorted(p.name for p in out.iterdir()) == sorted(
        ["picoLoader7.bin", "picoLoader9.bin", *LOADER_DATA]
    )
    assert seen == [{"submodules": True}]
    assert _fake(ctx).calls  # make ran


def test_loader_single_variant_renamed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    _loader_repo(ctx, monkeypatch, bins=("picoLoader9_DSPico.bin",))
    loader.run(ctx)
    assert (ctx.need("loader_dir") / "picoLoader9.bin").read_bytes() == b"picoLoader9_DSPico.bin"


def test_loader_two_variants_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    _loader_repo(ctx, monkeypatch, bins=("picoLoader9_a.bin", "picoLoader9_b.bin"))
    with pytest.raises(BuildError, match=r"picoLoader9_a\.bin.*picoLoader9_b\.bin"):
        loader.run(ctx)


def test_loader_no_variant_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    _loader_repo(ctx, monkeypatch, bins=())
    with pytest.raises(BuildError, match="picoLoader9"):
        loader.run(ctx)


def test_loader_ignores_subdir_binaries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _loader_repo(ctx, monkeypatch, bins=("picoLoader9.bin",))
    (repo / "sub").mkdir()
    (repo / "sub" / "picoLoader9_x.bin").write_bytes(b"X")
    loader.run(ctx)
    assert (ctx.need("loader_dir") / "picoLoader9.bin").read_bytes() == b"picoLoader9.bin"


def test_loader_missing_aplist_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _loader_repo(ctx, monkeypatch, bins=("picoLoader9.bin",))
    (repo / "data" / "aplist.bin").unlink()
    with pytest.raises(BuildError, match=r"aplist\.bin"):
        loader.run(ctx)


def test_loader_missing_picoloader7_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _loader_repo(ctx, monkeypatch, bins=("picoLoader9.bin",))
    (repo / "picoLoader7.bin").unlink()
    with pytest.raises(BuildError, match=r"picoLoader7\.bin"):
        loader.run(ctx)


def _launcher_repo(ctx: BuildContext, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = ctx.work / "pico-launcher"
    (repo / "_pico" / "themes").mkdir(parents=True)
    (repo / "_pico" / "themes" / "t.bin").write_bytes(b"T")
    (repo / "LAUNCHER.nds").write_bytes(b"NDS")
    seen: list[dict[str, object]] = []

    def fake_checkout(component: Component, *a: object, **k: object) -> Path:
        seen.append(dict(k))
        return repo

    monkeypatch.setattr(launcher, "checkout", fake_checkout)
    ctx.info["launcher_seen"] = seen
    return repo


def test_launcher_registers_dir_with_submodules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(tmp_path)
    _launcher_repo(ctx, monkeypatch)
    launcher.run(ctx)
    out = ctx.need("launcher_dir")
    assert out == ctx.stage / "pico-launcher"
    assert (out / "LAUNCHER.nds").read_bytes() == b"NDS"
    assert (out / "_pico" / "themes" / "t.bin").read_bytes() == b"T"
    assert ctx.info["launcher_seen"] == [{"submodules": True}]


def test_launcher_missing_pico_dir_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _launcher_repo(ctx, monkeypatch)
    (repo / "_pico" / "themes" / "t.bin").unlink()
    (repo / "_pico" / "themes").rmdir()
    (repo / "_pico").rmdir()
    with pytest.raises(BuildError, match="_pico"):
        launcher.run(ctx)


def test_launcher_missing_nds_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(tmp_path)
    repo = _launcher_repo(ctx, monkeypatch)
    (repo / "LAUNCHER.nds").unlink()
    with pytest.raises(BuildError, match=r"LAUNCHER\.nds"):
        launcher.run(ctx)


def _stage_artifacts(ctx: BuildContext) -> tuple[Path, Path]:
    ld = ctx.stage / "pico-loader"
    ld.mkdir(parents=True)
    for name in ("picoLoader7.bin", "picoLoader9.bin", *LOADER_DATA):
        (ld / name).write_bytes(name.encode())
    la = ctx.stage / "pico-launcher"
    (la / "_pico" / "themes").mkdir(parents=True)
    (la / "_pico" / "themes" / "t.bin").write_bytes(b"T")
    (la / "LAUNCHER.nds").write_bytes(b"NDS")
    ctx.artifacts["loader_dir"] = ld
    ctx.artifacts["launcher_dir"] = la
    return ld, la


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_assemble_layout(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _stage_artifacts(ctx)
    sd = sd_card.assemble(ctx)
    assert sd == ctx.stage / "sd_card"
    assert _tree(sd) == {
        "_picoboot.nds",
        "_pico/themes/t.bin",
        "_pico/picoLoader7.bin",
        "_pico/picoLoader9.bin",
        "_pico/aplist.bin",
        "_pico/savelist.bin",
        "_pico/patchlist.bin",
    }
    assert (sd / "_picoboot.nds").read_bytes() == b"NDS"


def test_assemble_name_collision_errors(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _, la = _stage_artifacts(ctx)
    (la / "_pico" / "aplist.bin").write_bytes(b"OTHER")
    with pytest.raises(BuildError, match=r"_pico/aplist\.bin"):
        sd_card.assemble(ctx)


def test_assemble_replaces_stale_sd(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _stage_artifacts(ctx)
    (ctx.stage / "sd_card").mkdir()
    (ctx.stage / "sd_card" / "stale.txt").write_text("x")
    sd_card.assemble(ctx)
    assert "stale.txt" not in _tree(ctx.stage / "sd_card")


def test_check_sd_lists_all_missing(tmp_path: Path) -> None:
    sd = tmp_path / "sd"
    (sd / "_pico").mkdir(parents=True)
    (sd / "_pico" / "picoLoader7.bin").write_bytes(b"x")
    with pytest.raises(BuildError) as exc:
        sd_card.check_sd(sd)
    msg = str(exc.value)
    expected = [p for p in sd_card.REQUIRED_SD_PATHS if p != "_pico/picoLoader7.bin"]
    assert len(expected) == 5
    positions = [msg.index(p) for p in expected]
    assert positions == sorted(positions)
    assert "picoLoader7.bin" not in msg


def test_check_sd_passes_when_complete(tmp_path: Path) -> None:
    sd = tmp_path / "sd"
    for rel in sd_card.REQUIRED_SD_PATHS:
        (sd / rel).parent.mkdir(parents=True, exist_ok=True)
        (sd / rel).write_bytes(b"x")
    sd_card.check_sd(sd)


def test_run_registers_sd_card_and_checks(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _stage_artifacts(ctx)
    sd_card.run(ctx)
    assert ctx.need("sd_card") == ctx.stage / "sd_card"


def test_run_without_loader_dir_errors(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    ctx.artifacts["launcher_dir"] = ctx.stage / "pico-launcher"
    with pytest.raises(BuildError, match="loader_dir"):
        sd_card.run(ctx)


def test_check_sd_rejects_empty_required_file(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _stage_artifacts(ctx)
    sd = sd_card.assemble(ctx)
    sd_card.check_sd(sd)
    (sd / "_pico" / "aplist.bin").write_bytes(b"")
    with pytest.raises(BuildError, match=r"empty.*_pico/aplist\.bin"):
        sd_card.check_sd(sd)


def test_assemble_keeps_empty_directories(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _, la = _stage_artifacts(ctx)
    (la / "_pico" / "empty" / "nested").mkdir(parents=True)
    sd = sd_card.assemble(ctx)
    assert (sd / "_pico" / "empty" / "nested").is_dir()
