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
    pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="tc-1", run_id="r1")
    info = json.loads((out_root / "BUILD_INFO.json").read_text())
    assert info["toolchain"] == "tc-1"
    assert (out_root / "marker").read_text() == "ok"
    assert not ctx.work.exists()
    out = capsys.readouterr().out
    assert [line for line in out.splitlines() if line.startswith("[")] == [
        f"[{i}/8] {n}" for i, n in enumerate(NAMES, start=1)
    ]


def test_step_logging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pipeline, "STEPS", tuple((n, lambda c: None) for n in NAMES))
    pipeline.run_build(
        _ctx(tmp_path),
        out_root=tmp_path / "o" / "dspico",
        report=InputReport(),
        toolchain="t",
        run_id="r1",
    )
    out = capsys.readouterr().out
    assert "[1/8] dldi" in out
    assert "[8/8] sd_card" in out


def _assert_failed_cleanly(ctx: BuildContext, out_root: Path) -> None:
    assert (out_root / "previous").read_text() == "keep"
    assert not (out_root / "BUILD_INFO.json").exists()
    assert not (out_root / "marker").exists()
    assert not ctx.work.exists()
    leftovers = [p.name for p in out_root.parent.iterdir() if p.name.startswith(".dspico-")]
    assert leftovers == []


def _previous(tmp_path: Path) -> Path:
    out_root = tmp_path / "outputs" / "dspico"
    out_root.mkdir(parents=True)
    (out_root / "previous").write_text("keep")
    return out_root


@pytest.mark.parametrize("fail_at", range(len(NAMES)))
def test_failing_step_keeps_previous_output_and_removes_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_at: int
) -> None:
    def ok(ctx: BuildContext) -> None:
        (ctx.stage / "marker").write_text("x")

    def boom(ctx: BuildContext) -> None:
        (ctx.stage / "marker").write_text("x")
        raise BuildError("boom")

    steps = tuple((n, boom if i == fail_at else ok) for i, n in enumerate(NAMES))
    monkeypatch.setattr(pipeline, "STEPS", steps)
    out_root = _previous(tmp_path)
    ctx = _ctx(tmp_path)
    with pytest.raises(BuildError, match="boom"):
        pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="t", run_id="r1")
    _assert_failed_cleanly(ctx, out_root)


def test_write_build_info_failure_keeps_previous_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ok(ctx: BuildContext) -> None:
        (ctx.stage / "marker").write_text("x")

    def bad_info(*args: object, **kwargs: object) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "STEPS", tuple((n, ok) for n in NAMES))
    monkeypatch.setattr(pipeline, "write_build_info", bad_info)
    out_root = _previous(tmp_path)
    ctx = _ctx(tmp_path)
    with pytest.raises(OSError, match="disk full"):
        pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="t", run_id="r1")
    _assert_failed_cleanly(ctx, out_root)


def test_build_info_is_in_stage_before_the_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = pipeline.write_build_info
    seen: dict[str, bool] = {}

    def spy(stage: Path, *args: object, **kwargs: object) -> Path:
        # the previous output is still live: the swap has not happened yet
        seen["previous_live"] = (out_root / "previous").exists()
        seen["stage_is_staging"] = stage.name.startswith(".dspico-staging-")
        return real(stage, *args, **kwargs)  # type: ignore[arg-type]

    def ok(ctx: BuildContext) -> None:
        (ctx.stage / "marker").write_text("x")

    monkeypatch.setattr(pipeline, "STEPS", tuple((n, ok) for n in NAMES))
    monkeypatch.setattr(pipeline, "write_build_info", spy)
    out_root = _previous(tmp_path)
    ctx = _ctx(tmp_path)
    pipeline.run_build(ctx, out_root=out_root, report=InputReport(), toolchain="t", run_id="r1")
    assert seen == {"previous_live": True, "stage_is_staging": True}
    assert (out_root / "marker").exists() and (out_root / "BUILD_INFO.json").exists()


def test_run_id_names_the_staging_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def probe(ctx: BuildContext) -> None:
        seen.append(ctx.stage.name)

    monkeypatch.setattr(pipeline, "STEPS", (("probe", probe),))
    ctx = _ctx(tmp_path)  # work dir is called "run1": the id must not come from it
    pipeline.run_build(
        ctx, out_root=tmp_path / "o" / "dspico", report=InputReport(), toolchain="t", run_id="xyz"
    )
    assert seen == [".dspico-staging-xyz"]
