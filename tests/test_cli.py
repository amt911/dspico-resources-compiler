from pathlib import Path

import pytest

from dspico_build import cli, pipeline
from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import KNOWN_INPUTS


def _paths(tmp_path: Path) -> list[str]:
    for d in ("inputs", "outputs", "cache", "work"):
        (tmp_path / d).mkdir(exist_ok=True)
    ntr = tmp_path / "inputs" / "blowfish" / "biosnds7.rom"
    ntr.parent.mkdir(exist_ok=True)
    ntr.write_bytes(b"x" * 16384)  # right size, wrong hash: a warning only
    return [
        f"--inputs={tmp_path / 'inputs'}",
        f"--outputs={tmp_path / 'outputs'}",
        f"--cache={tmp_path / 'cache'}",
        f"--work={tmp_path / 'work'}",
        "--lock=components.lock.json",
    ]


def _bad_input(tmp_path: Path) -> None:
    p = tmp_path / "inputs" / KNOWN_INPUTS[0].relpath
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"wrong")


def test_cli_verify_inputs_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = _paths(tmp_path)
    assert cli.main([*args, "verify-inputs"], {}) == 0
    capsys.readouterr()
    _bad_input(tmp_path)
    assert cli.main([*args, "verify-inputs"], {}) == 1
    assert KNOWN_INPUTS[0].relpath in capsys.readouterr().out


def test_cli_build_refuses_on_input_errors_before_any_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    called: list[int] = []
    monkeypatch.setattr(pipeline, "run_build", lambda *a, **k: called.append(1))
    args = _paths(tmp_path)
    _bad_input(tmp_path)
    assert cli.main([*args, "build"], {}) == 1
    assert called == []
    assert KNOWN_INPUTS[0].relpath in capsys.readouterr().err
    assert list((tmp_path / "work").iterdir()) == []


def test_cli_env_flags_map_to_required(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[bool, bool]] = []

    def fake_select(root: Path, *, require_wrfuxxed: bool, require_ntrboot: bool) -> None:
        seen.append((require_wrfuxxed, require_ntrboot))
        raise BuildError("stop")

    monkeypatch.setattr(cli, "select_features", fake_select)
    args = _paths(tmp_path)
    cli.main([*args, "build"], {"ENABLE_NTRBOOT": "1"})
    cli.main([*args, "build", "--wrfuxxed"], {})
    cli.main([*args, "build"], {})
    assert seen == [(False, True), (True, False), (False, False)]


def test_cli_default_subcommand_is_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []

    def fake_build(args: object, env: object) -> int:
        ran.append(1)
        return 0

    monkeypatch.setattr(cli, "_build", fake_build)
    assert cli.main([], {}) == 0
    assert ran == [1]


def test_cli_build_error_exit_1_and_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(ctx: BuildContext, **kw: object) -> None:
        raise BuildError("step exploded")

    monkeypatch.setattr(pipeline, "run_build", fail)
    assert cli.main([*_paths(tmp_path), "build"], {}) == 1
    assert "ERROR: step exploded" in capsys.readouterr().err


def test_cli_oserror_is_converted_without_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(ctx: BuildContext, **kw: object) -> None:
        raise PermissionError("disk says no")

    monkeypatch.setattr(pipeline, "run_build", fail)
    assert cli.main([*_paths(tmp_path), "build"], {}) == 1
    err = capsys.readouterr().err
    assert "ERROR: disk says no" in err
    assert "Traceback" not in err


def test_cli_bad_lock_exits_1_and_leaves_no_work_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [a for a in _paths(tmp_path) if not a.startswith("--lock")]
    assert cli.main([*args, f"--lock={tmp_path / 'nope.json'}", "build"], {}) == 1
    assert "ERROR:" in capsys.readouterr().err
    assert list((tmp_path / "work").iterdir()) == []


def test_cli_interrupt_in_real_run_cleans_up_and_keeps_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(ctx: BuildContext) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "STEPS", (("a", interrupt),))
    args = _paths(tmp_path)
    prev = tmp_path / "outputs" / "dspico"
    prev.mkdir()
    (prev / "previous").write_text("keep")
    assert cli.main([*args, "build"], {}) == 130
    assert (prev / "previous").read_text() == "keep"
    assert list((tmp_path / "work").iterdir()) == []
    assert [p.name for p in (tmp_path / "outputs").iterdir()] == ["dspico"]


def test_cli_keyboard_interrupt_exits_130(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(ctx: BuildContext, **kw: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "run_build", fail)
    assert cli.main([*_paths(tmp_path), "build"], {}) == 130


def test_cli_build_success_passes_run_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    got: dict[str, object] = {}

    def ok(ctx: BuildContext, *, out_root: Path, **kw: object) -> None:
        got["work"] = ctx.work
        got["out"] = out_root
        got["toolchain"] = kw["toolchain"]
        got["run_id"] = kw["run_id"]

    monkeypatch.setattr(pipeline, "run_build", ok)
    monkeypatch.setattr(cli, "TOOLCHAIN_FILE", tmp_path / "missing.txt")
    assert cli.main([*_paths(tmp_path), "build"], {}) == 0
    work = got["work"]
    assert isinstance(work, Path)
    assert work.parent == tmp_path / "work"
    assert work.name.count("-") == 1 and len(work.name.split("-")[1]) == 6
    assert got["run_id"] == work.name
    assert got["out"] == tmp_path / "outputs" / "dspico"
    assert got["toolchain"] == "unknown"
    assert "wrfuxxed disabled" in capsys.readouterr().out


def test_cli_update_lock_prints_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "update_lock", lambda path, runner: ["x: aaaaaaa -> bbbbbbb"])
    assert cli.main([*_paths(tmp_path), "update-lock"], {}) == 0
    assert "x: aaaaaaa -> bbbbbbb" in capsys.readouterr().out
    monkeypatch.setattr(cli, "update_lock", lambda path, runner: [])
    assert cli.main([*_paths(tmp_path), "update-lock"], {}) == 0
    assert "lock is up to date" in capsys.readouterr().out


def test_cli_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = _paths(tmp_path)
    cache = tmp_path / "cache"
    (cache / "d").mkdir()
    (cache / "d" / "f").write_text("x")
    (cache / "g").write_text("x")
    assert cli.main([*args, "clean"], {}) == 0
    assert cache.is_dir() and list(cache.iterdir()) == []
    out = capsys.readouterr().out
    assert "d" in out and "g" in out
    assert cli.main([*args, "clean"], {}) == 0
    assert "nothing to clean" in capsys.readouterr().out
    assert cli.main([f"--cache={tmp_path / 'nope'}", "clean"], {}) == 0
    assert "nothing to clean" in capsys.readouterr().out


def test_cli_help_and_toolchain_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"], {})
    assert exc.value.code == 0
    f = tmp_path / "tc.txt"
    f.write_text("gcc 1\n")
    monkeypatch.setattr(cli, "TOOLCHAIN_FILE", f)
    assert cli.read_toolchain() == "gcc 1"
    capsys.readouterr()


def test_cli_unreadable_toolchain_file_builds_with_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "tc.txt"
    bad.write_bytes(b"\xff\xfe\x80 not utf-8")
    got: dict[str, object] = {}

    def ok(ctx: BuildContext, **kw: object) -> None:
        got["toolchain"] = kw["toolchain"]

    monkeypatch.setattr(pipeline, "run_build", ok)
    monkeypatch.setattr(cli, "TOOLCHAIN_FILE", bad)
    assert cli.main([*_paths(tmp_path), "build"], {}) == 0
    assert got["toolchain"] == "unknown"


def test_cli_prints_feature_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pipeline, "run_build", lambda *a, **k: None)
    args = _paths(tmp_path)
    (tmp_path / "inputs/ntrboot").mkdir()
    (tmp_path / "inputs/ntrboot/default.gcd").write_bytes(b"gcd")
    assert cli.main([*args, "build"], {}) == 0
    assert "warning: partial ntrboot set: default.gcd without boot9strap_ntr.firm" in (
        capsys.readouterr().out
    )


def test_sigterm_handler_turns_into_the_interrupt_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import os
    import signal

    previous = signal.getsignal(signal.SIGTERM)

    def killed(*a: object, **k: object) -> None:
        os.kill(os.getpid(), signal.SIGTERM)

    monkeypatch.setattr(pipeline, "run_build", killed)
    try:
        assert cli.main([*_paths(tmp_path), "build"], {}) == 130
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert "interrupted" in capsys.readouterr().err
