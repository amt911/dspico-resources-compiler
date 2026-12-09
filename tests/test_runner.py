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

    def make_artifact(cwd: Path | None) -> None:
        (tmp_path / "a.nds").write_text("x")

    fake.on(["make", "build"], stdout="ok", effect=make_artifact)
    fake.on(["git", "fail"], returncode=2)
    result = fake.run(["make", "build", "-j2"], cwd=tmp_path)
    assert result.stdout == "ok"
    assert (tmp_path / "a.nds").exists()
    assert fake.calls == [(("make", "build", "-j2"), tmp_path)]
    assert fake.run(["unknown"]).returncode == 0
    with pytest.raises(BuildError):
        fake.run(["git", "fail"])
    assert fake.run(["git", "fail"], check=False).returncode == 2


def test_stderr_is_not_captured_in_stdout() -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr)"
    assert SubprocessRunner().run(["python3", "-c", code]).stdout == "out\n"


def test_missing_binary_raises_build_error() -> None:
    with pytest.raises(BuildError, match="definitely-not-a-binary-xyz"):
        SubprocessRunner().run(["definitely-not-a-binary-xyz"])


def test_undecodable_bytes_do_not_raise() -> None:
    code = "import sys; sys.stdout.buffer.write(b'a\\xffb\\n')"
    assert SubprocessRunner().run(["python3", "-c", code]).stdout == "a�b\n"


def test_fake_runner_rejects_duplicate_prefix() -> None:
    fake = FakeRunner()
    fake.on(["git", "clone"])
    with pytest.raises(ValueError, match="git clone"):
        fake.on(["git", "clone"], stdout="again")


def test_fake_runner_longest_prefix_wins_regardless_of_order() -> None:
    for specific_first in (True, False):
        fake = FakeRunner()
        regs = [(["git"], "generic"), (["git", "rev-parse"], "specific")]
        for prefix, out in regs if not specific_first else reversed(regs):
            fake.on(prefix, stdout=out)
        assert fake.run(["git", "rev-parse", "HEAD"]).stdout == "specific"
        assert fake.run(["git", "status"]).stdout == "generic"


def test_fake_runner_failure_message_is_shell_quoted() -> None:
    fake = FakeRunner()
    fake.on(["x"], returncode=1)
    with pytest.raises(BuildError, match="'a b'"):
        fake.run(["x", "a b"])
