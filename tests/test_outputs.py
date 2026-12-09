import json
from pathlib import Path

import pytest

import dspico_build
from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import Features, InputReport
from dspico_build.lock import Component
from dspico_build.outputs import staged_output, write_build_info
from tests.fakes import FakeRunner


def _ctx(tmp_path: Path) -> BuildContext:
    return BuildContext(
        inputs=tmp_path / "in",
        stage=tmp_path / "stage",
        work=tmp_path / "work",
        cache=tmp_path / "cache",
        lock={"dldi": Component("dldi", "https://example.com/dldi", "main", "a" * 40)},
        features=Features(wrfuxxed=True, ntrboot_3ds=False, ntrboot_dsi=True, notes=("n1",)),
        runner=FakeRunner(),
    )


def test_need_missing_artifact_names_key(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    with pytest.raises(BuildError, match="artifact 'dldi' missing"):
        ctx.need("dldi")
    ctx.artifacts["dldi"] = tmp_path / "x.dldi"
    assert ctx.need("dldi") == tmp_path / "x.dldi"


def test_staged_output_swaps_on_success(tmp_path: Path) -> None:
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "old.txt").write_text("old")
    with staged_output(out, "r1") as stage:
        (stage / "new.txt").write_text("new")
    assert not (out / "old.txt").exists()
    assert (out / "new.txt").read_text() == "new"
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".dspico-")] == []


def test_staged_output_without_existing_out_root(tmp_path: Path) -> None:
    out = tmp_path / "outputs"
    with staged_output(out, "r1") as stage:
        (stage / "new.txt").write_text("new")
    assert (out / "new.txt").read_text() == "new"
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".dspico-")] == []


@pytest.mark.parametrize("exc", [RuntimeError("boom"), KeyboardInterrupt()])
def test_staged_output_keeps_old_on_failure(tmp_path: Path, exc: BaseException) -> None:
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "old.txt").write_text("old")
    with pytest.raises(type(exc)), staged_output(out, "r1") as stage:
        (stage / "partial.txt").write_text("p")
        raise exc
    assert (out / "old.txt").read_text() == "old"
    assert not (out / "partial.txt").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".dspico-")] == []


def test_build_info_has_commits_and_input_hashes(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    ctx.features = Features(
        wrfuxxed=True, ntrboot_3ds=False, ntrboot_dsi=True, notes=("n1",), warnings=("fw1",)
    )
    ctx.info["firmware_slots"] = {"roms/default.nds": "encrypted bootloader"}
    stage = tmp_path / "stage"
    stage.mkdir()
    report = InputReport(present={"blowfish/a.bin": "1" * 40}, warnings=["w1"])
    path = write_build_info(stage, ctx, report, "tc-1.0")
    assert path == stage / "BUILD_INFO.json"
    text = path.read_text()
    assert text.endswith("\n")
    assert json.loads(text) == {
        "version": dspico_build.__version__,
        "components": {
            "dldi": {"url": "https://example.com/dldi", "branch": "main", "commit": "a" * 40}
        },
        "features": {"wrfuxxed": True, "ntrboot_3ds": False, "ntrboot_dsi": True, "notes": ["n1"]},
        "inputs": {"blowfish/a.bin": "1" * 40},
        "warnings": ["w1", "fw1"],
        "firmware_slots": {"roms/default.nds": "encrypted bootloader"},
        "toolchain": "tc-1.0",
    }
    assert str(tmp_path) not in text


def _leftovers(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.name.startswith(".dspico-"))


def test_staged_output_restores_sole_old_dir_when_dspico_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "outputs"
    old = tmp_path / ".dspico-old-dead"
    old.mkdir()
    (old / "good.txt").write_text("good")
    with pytest.raises(RuntimeError), staged_output(out, "r2"):
        assert (out / "good.txt").read_text() == "good"
        raise RuntimeError("boom")
    assert (out / "good.txt").read_text() == "good"
    assert _leftovers(tmp_path) == []
    assert ".dspico-old-dead" in capsys.readouterr().out


def test_staged_output_removes_leftover_staging(tmp_path: Path) -> None:
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "keep.txt").write_text("keep")
    stale = tmp_path / ".dspico-staging-dead"
    stale.mkdir()
    (stale / "half.txt").write_text("half")
    with pytest.raises(RuntimeError), staged_output(out, "r2"):
        assert not stale.exists()
        raise RuntimeError("boom")
    assert (out / "keep.txt").read_text() == "keep"
    assert _leftovers(tmp_path) == []


def test_staged_output_removes_leftover_old_when_dspico_exists(tmp_path: Path) -> None:
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "cur.txt").write_text("cur")
    stale = tmp_path / ".dspico-old-dead"
    stale.mkdir()
    (stale / "older.txt").write_text("older")
    with staged_output(out, "r2") as stage:
        (stage / "new.txt").write_text("new")
    assert (out / "new.txt").read_text() == "new"
    assert _leftovers(tmp_path) == []


def test_staged_output_several_old_dirs_without_dspico_errors(tmp_path: Path) -> None:
    out = tmp_path / "outputs"
    for n in ("a", "b"):
        (tmp_path / f".dspico-old-{n}").mkdir()
    match = r"\.dspico-old-a.*\.dspico-old-b"
    with pytest.raises(BuildError, match=match), staged_output(out, "r"):
        pytest.fail("body must not run")
    assert _leftovers(tmp_path) == [".dspico-old-a", ".dspico-old-b"]
    assert not out.exists()
