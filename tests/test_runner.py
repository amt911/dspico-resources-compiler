from pathlib import Path

import pytest

from dspico_build.errors import BuildError
from dspico_build.runner import SubprocessRunner
from tests.fakes import FakeRunner


def test_subprocess_runner_returns_stdout() -> None:
    result = SubprocessRunner().run(["python3", "-c", "print('hi')"])
    assert result.stdout == "hi\n"
    assert result.returncode == 0


def test_subprocess_runner_raises_with_command_in_message() -> None:
    with pytest.raises(BuildError) as exc:
        SubprocessRunner().run(["python3", "-c", "import sys; sys.exit(3)"])
    assert "(3)" in str(exc.value)
    assert "sys.exit(3)" in str(exc.value)


def test_check_false_returns_code() -> None:
    result = SubprocessRunner().run(["python3", "-c", "import sys; sys.exit(3)"], check=False)
    assert result.returncode == 3


def test_fake_runner_records_and_runs_effect(tmp_path: Path) -> None:
    fake = FakeRunner()
    fake.on(["make", "build"], stdout="ok", effect=lambda cwd: (tmp_path / "a.nds").write_text("x"))
    fake.on(["git", "fail"], returncode=2)
    result = fake.run(["make", "build", "-j2"], cwd=tmp_path)
    assert result.stdout == "ok"
    assert (tmp_path / "a.nds").exists()
    assert fake.calls == [(("make", "build", "-j2"), tmp_path)]
    assert fake.run(["unknown"]).returncode == 0
    with pytest.raises(BuildError):
        fake.run(["git", "fail"])
    assert fake.run(["git", "fail"], check=False).returncode == 2
