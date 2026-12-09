import json
from pathlib import Path

import pytest

from dspico_build import pipeline
from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import Features, InputReport
from dspico_build.lock import Component
from tests.fakes import FakeRunner

NAMES = ["dldi", "bootloader", "encrypt", "wrfuxxed", "firmware", "loader", "launcher", "sd_card"]


def _ctx(tmp_path: Path) -> BuildContext:
    work = tmp_path / "work" / "run1"
    work.mkdir(parents=True)
    (work / "junk").write_text("x")
    comp = Component("c", "https://example.invalid/c", "main", "a" * 40)
    return BuildContext(
        inputs=tmp_path / "in",
        stage=tmp_path,
        work=work,
        cache=tmp_path / "cache",
        lock={"c": comp},
        features=Features(False, False, False, ()),
        runner=FakeRunner(),
    )


def test_steps_order() -> None:
    assert [name for name, _ in pipeline.STEPS] == NAMES


def test_build_info_written_on_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def noop(ctx: BuildContext) -> None:
        (ctx.stage / "marker").write_text("ok")

    monkeypatch.setattr(pipeline, "STEPS", tuple((n, noop) for n in NAMES))
    out_root = tmp_path / "outputs" / "dspico"
    ctx = _ctx(tmp_path)
    pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="tc-1")
    info = json.loads((out_root / "BUILD_INFO.json").read_text())
    assert info["toolchain"] == "tc-1"
    assert (out_root / "marker").read_text() == "ok"
    assert not ctx.work.exists()
    err = capsys.readouterr().err + capsys.readouterr().out
    assert err == "" or "[1/8]" in err


def test_step_logging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pipeline, "STEPS", tuple((n, lambda c: None) for n in NAMES))
    pipeline.run_build(
        _ctx(tmp_path), out_root=tmp_path / "o" / "dspico", report=InputReport(), toolchain="t"
    )
    out = capsys.readouterr().out
    assert "[1/8] dldi" in out
    assert "[8/8] sd_card" in out


def test_failing_step_keeps_previous_output_and_removes_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(ctx: BuildContext) -> None:
        raise BuildError("boom")

    monkeypatch.setattr(pipeline, "STEPS", (("a", lambda c: None), ("b", boom)))
    out_root = tmp_path / "outputs" / "dspico"
    out_root.mkdir(parents=True)
    (out_root / "previous").write_text("keep")
    ctx = _ctx(tmp_path)
    with pytest.raises(BuildError, match="boom"):
        pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="t")
    assert (out_root / "previous").read_text() == "keep"
    assert not ctx.work.exists()
