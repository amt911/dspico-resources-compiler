"""build.sh against a fake docker/podman (no real engine exists in the test container)."""

import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
BUILD_SH = REPO / "build.sh"
FAKE_ENGINE = Path(__file__).resolve().parent / "fake-engine"
IMAGE = "dspico-compiler:2.0.0"
SYSTEM_PATH = "/usr/bin:/bin"


@dataclass
class Result:
    rc: int
    out: str
    err: str
    calls: list[list[str]]

    def call(self, subcommand: str) -> list[str]:
        """The one logged call whose first argument is the subcommand."""
        found = [c for c in self.calls if c[1:2] == [subcommand]]
        assert len(found) == 1, f"expected one {subcommand!r} call, got {self.calls}"
        return found[0]

    def has(self, subcommand: str) -> bool:
        return any(c[1:2] == [subcommand] for c in self.calls)


class Launcher:
    def __init__(self, tmp_path: Path, engines: tuple[str, ...] = ("docker",)) -> None:
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        for name in engines:
            shutil.copy(FAKE_ENGINE, self.bin / name)
        self.log = tmp_path / "calls.log"
        self.inputs = tmp_path / "in"
        self.inputs.mkdir()
        self.outputs = tmp_path / "out"
        self.env = {
            "PATH": f"{self.bin}:{SYSTEM_PATH}",
            "HOME": str(tmp_path),
            "FAKE_LOG": str(self.log),
            "DSPICO_INPUTS": str(self.inputs),
            "DSPICO_OUTPUTS": str(self.outputs),
        }

    def fake_uname(self, system: str = "Linux", release: str = "6.1.0") -> None:
        script = self.bin / "uname"
        script.write_text(f'#!/bin/sh\ncase "$1" in -r) echo {release};; *) echo {system};; esac\n')
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def run(
        self, *args: str, interpreter: str = "sh", cwd: Path | None = None, **env: str
    ) -> Result:
        proc = subprocess.run(
            [interpreter, str(BUILD_SH), *args],
            env={**self.env, **env},
            cwd=cwd or self.tmp,
            capture_output=True,
            text=True,
            check=False,
        )
        calls: list[list[str]] = []
        if self.log.exists():
            for line in self.log.read_text().splitlines():
                if line.startswith("CALL "):
                    calls.append([line.removeprefix("CALL ")])
                else:
                    calls[-1].append(line)
        return Result(proc.returncode, proc.stdout, proc.stderr, calls)


@pytest.fixture
def launcher(tmp_path: Path) -> Launcher:
    return Launcher(tmp_path)


def test_no_engine_exits_2(tmp_path: Path) -> None:
    if any(shutil.which(e, path=SYSTEM_PATH) for e in ("docker", "podman")):
        pytest.skip("a real engine is on the system PATH")
    result = Launcher(tmp_path, engines=()).run("--", "verify-inputs")
    assert result.rc == 2
    assert "https://docs.docker.com/get-docker/" in result.err
    assert "https://podman.io/docs/installation" in result.err


def test_requested_engine_missing_exits_2(launcher: Launcher) -> None:
    result = launcher.run("--engine", "podman", "--", "verify-inputs")
    assert result.rc == 2
    assert "podman" in result.err


def test_prefers_docker(tmp_path: Path) -> None:
    both = Launcher(tmp_path, engines=("docker", "podman"))
    result = both.run("--", "verify-inputs")
    assert result.rc == 0
    assert {c[0] for c in result.calls} == {"docker"}


def test_falls_back_to_podman(tmp_path: Path) -> None:
    only = Launcher(tmp_path, engines=("podman",))
    result = only.run("--", "verify-inputs")
    assert {c[0] for c in result.calls} == {"podman"}


def test_engine_flag_overrides(tmp_path: Path) -> None:
    both = Launcher(tmp_path, engines=("docker", "podman"))
    result = both.run("--engine", "podman", "--", "verify-inputs")
    assert {c[0] for c in result.calls} == {"podman"}


def test_engine_env_overrides_default_and_flag_overrides_env(tmp_path: Path) -> None:
    both = Launcher(tmp_path, engines=("docker", "podman"))
    assert {c[0] for c in both.run("--", "x", DSPICO_ENGINE="podman").calls} == {"podman"}
    both.log.unlink()
    flagged = both.run("--engine", "docker", "--", "x", DSPICO_ENGINE="podman")
    assert {c[0] for c in flagged.calls} == {"docker"}


def test_docker_shim_that_is_podman_uses_keep_id(launcher: Launcher) -> None:
    result = launcher.run(
        "--", "verify-inputs", FAKE_VERSION="Emulate Docker CLI using podman.\npodman version 6.2.1"
    )
    run = result.call("run")
    assert "--userns=keep-id" in run
    assert "--user" not in run


def test_real_docker_on_linux_maps_user(launcher: Launcher) -> None:
    run = launcher.run("--", "verify-inputs").call("run")
    assert run[run.index("--user") + 1] == f"{os.getuid()}:{os.getgid()}"
    assert "--userns=keep-id" not in run


def test_podman_binary_uses_keep_id(tmp_path: Path) -> None:
    run = Launcher(tmp_path, engines=("podman",)).run("--", "verify-inputs").call("run")
    assert "--userns=keep-id" in run
    assert "--user" not in run


def test_macos_docker_sets_no_user_flag(launcher: Launcher) -> None:
    launcher.fake_uname("Darwin", "23.0.0")
    run = launcher.run("--", "verify-inputs").call("run")
    assert "--user" not in run
    assert "--userns=keep-id" not in run


def test_wsl_docker_desktop_sets_no_user_flag(launcher: Launcher) -> None:
    launcher.fake_uname("Linux", "5.15.90.1-microsoft-standard-WSL2")
    run = launcher.run("--", "verify-inputs", FAKE_INFO_OS="Docker Desktop").call("run")
    assert "--user" not in run


WSL_KERNEL = "5.15.90.1-microsoft-standard-WSL2"
ROOTLESS = "[name=seccomp,profile=builtin name=rootless]"


def _user_flag(run: list[str]) -> str | None:
    return run[run.index("--user") + 1] if "--user" in run else None


def test_wsl_native_docker_ce_maps_user(launcher: Launcher) -> None:
    launcher.fake_uname("Linux", WSL_KERNEL)
    run = launcher.run("--", "verify-inputs", FAKE_INFO_OS="Ubuntu 22.04.4 LTS").call("run")
    assert _user_flag(run) == f"{os.getuid()}:{os.getgid()}"


@pytest.mark.parametrize("kernel", ["6.1.0", WSL_KERNEL])
def test_docker_desktop_engine_sets_no_user_flag(launcher: Launcher, kernel: str) -> None:
    launcher.fake_uname("Linux", kernel)
    run = launcher.run("--", "verify-inputs", FAKE_INFO_OS="Docker Desktop").call("run")
    assert "--user" not in run


@pytest.mark.parametrize("kernel", ["6.1.0", WSL_KERNEL])
def test_rootless_docker_sets_no_user_flag(launcher: Launcher, kernel: str) -> None:
    launcher.fake_uname("Linux", kernel)
    run = launcher.run("--", "verify-inputs", FAKE_INFO_SEC=ROOTLESS).call("run")
    assert "--user" not in run


def test_engine_is_asked_for_its_os_and_security_options(launcher: Launcher) -> None:
    result = launcher.run("--", "verify-inputs")
    asked = [" ".join(c[1:]) for c in result.calls if c[1:2] == ["info"]]
    assert any("{{.OperatingSystem}}" in a for a in asked)
    assert any("{{.SecurityOptions}}" in a for a in asked)


def test_info_failure_falls_back_to_the_kernel_rule(launcher: Launcher) -> None:
    launcher.fake_uname("Linux", "6.1.0")
    run = launcher.run("--", "verify-inputs", FAKE_INFO_RC="1").call("run")
    assert _user_flag(run) == f"{os.getuid()}:{os.getgid()}"
    wsl_dir = launcher.tmp / "wsl-case"
    wsl_dir.mkdir()
    wsl = Launcher(wsl_dir)
    wsl.fake_uname("Linux", WSL_KERNEL)
    assert "--user" not in wsl.run("--", "verify-inputs", FAKE_INFO_RC="1").call("run")


def test_macos_ignores_engine_info(launcher: Launcher) -> None:
    launcher.fake_uname("Darwin", "23.0.0")
    result = launcher.run("--", "verify-inputs", FAKE_INFO_OS="Ubuntu")
    assert "--user" not in result.call("run")


def test_run_uses_init_so_sigterm_reaches_the_pipeline(launcher: Launcher) -> None:
    assert "--init" in launcher.run("--", "build").call("run")


def test_podman_run_uses_init_too(tmp_path: Path) -> None:
    assert "--init" in Launcher(tmp_path, engines=("podman",)).run("--", "build").call("run")


def test_test_subcommand_has_no_init(launcher: Launcher) -> None:
    assert "--init" not in launcher.run("test").call("run")


def test_wsl_podman_still_uses_keep_id(tmp_path: Path) -> None:
    wsl = Launcher(tmp_path, engines=("podman",))
    wsl.fake_uname("Linux", "5.15.90.1-Microsoft-standard-WSL2")
    assert "--userns=keep-id" in wsl.run("--", "verify-inputs").call("run")


def test_selinux_relabel_only_for_podman(tmp_path: Path) -> None:
    selinux = tmp_path / "selinux"
    selinux.mkdir()
    pod_dir = tmp_path / "pod"
    pod_dir.mkdir()
    pod = Launcher(pod_dir, engines=("podman",))
    run = pod.run("--", "x", DSPICO_SELINUX_PATH=str(selinux)).call("run")
    assert f"{pod.inputs}:/inputs:ro,Z" in run
    assert f"{pod.outputs}:/outputs:Z" in run
    assert "dspico-cache:/cache" in run  # named volume: never relabelled
    assert f"{REPO}/components.lock.json:/opt/dspico/components.lock.json:ro,z" in run

    dock_dir = tmp_path / "dock"
    dock_dir.mkdir()
    dock = Launcher(dock_dir)
    run = dock.run("--", "x", DSPICO_SELINUX_PATH=str(selinux)).call("run")
    assert not any(a.endswith(("Z", "z")) for a in run)

    nosel = pod.run("--", "x", DSPICO_SELINUX_PATH=str(tmp_path / "absent")).calls[-1]
    assert f"{pod.inputs}:/inputs:ro" in nosel
    assert not any(a.endswith(("Z", "z")) for a in nosel)


def test_builds_on_every_run_quietly_before_running(launcher: Launcher) -> None:
    result = launcher.run("--", "verify-inputs")
    build = result.call("build")
    assert build[build.index("-t") + 1] == IMAGE
    assert build[-1] == str(REPO)
    assert "-q" in build
    assert "--no-cache" not in build
    assert not result.has("image")
    assert result.calls.index(build) < result.calls.index(result.call("run"))


def test_rebuild_flag_adds_no_cache_and_full_output(launcher: Launcher) -> None:
    build = launcher.run("--rebuild", "--", "verify-inputs").call("build")
    assert "--no-cache" in build
    assert "-q" not in build


def test_build_failure_aborts_with_its_code_and_never_runs(launcher: Launcher) -> None:
    result = launcher.run("--", "verify-inputs", FAKE_BUILD_RC="9")
    assert result.rc == 9
    assert result.has("build")
    assert not result.has("run")


def test_literal_glob_arg_arrives_unexpanded(launcher: Launcher) -> None:
    (launcher.tmp / "somefile").write_text("")
    run = launcher.run("--", "build", "*", cwd=launcher.tmp).call("run")
    assert run[-2:] == ["build", "*"]


def test_mounts_quoted_with_spaces(tmp_path: Path) -> None:
    spaced = Launcher(tmp_path)
    spaced.inputs = tmp_path / "my inputs"
    spaced.inputs.mkdir()
    spaced.outputs = tmp_path / "my outputs"
    run = spaced.run(
        "--", "verify-inputs", DSPICO_INPUTS=str(spaced.inputs), DSPICO_OUTPUTS=str(spaced.outputs)
    ).call("run")
    assert f"{spaced.inputs}:/inputs:ro" in run
    assert f"{spaced.outputs}:/outputs" in run
    assert spaced.outputs.is_dir()


def test_relative_paths_become_absolute(launcher: Launcher) -> None:
    (launcher.tmp / "rel-in").mkdir()
    run = launcher.run("--", "x", DSPICO_INPUTS="rel-in", DSPICO_OUTPUTS="rel-out").call("run")
    assert f"{launcher.tmp / 'rel-in'}:/inputs:ro" in run
    assert f"{launcher.tmp / 'rel-out'}:/outputs" in run


def test_missing_inputs_dir_fails_loudly(launcher: Launcher) -> None:
    result = launcher.run("--", "x", DSPICO_INPUTS=str(launcher.tmp / "nope"))
    assert result.rc != 0
    assert "nope" in result.err
    assert not result.has("run")


def test_cache_volume_and_container_flags(launcher: Launcher) -> None:
    run = launcher.run("--", "verify-inputs").call("run")
    assert "--rm" in run
    assert "dspico-cache:/cache" in run
    assert run.index(IMAGE) < run.index("verify-inputs")


def test_env_flags_forwarded(launcher: Launcher) -> None:
    run = launcher.run("--", "build", ENABLE_WRFUXXED="1", ENABLE_NTRBOOT="1").call("run")
    assert "ENABLE_WRFUXXED=1" in run
    assert "ENABLE_NTRBOOT=1" in run
    assert run.index("ENABLE_NTRBOOT=1") < run.index(IMAGE)


def test_env_flags_not_forwarded_when_unset(launcher: Launcher) -> None:
    run = launcher.run("--", "build").call("run")
    assert not any(a.startswith("ENABLE_") for a in run)


def test_exit_code_propagated(launcher: Launcher) -> None:
    assert launcher.run("--", "build", FAKE_RC="7").rc == 7


def test_args_passed_through_after_image(launcher: Launcher) -> None:
    run = launcher.run("--", "verify-inputs").call("run")
    assert run[-2:] == [IMAGE, "verify-inputs"]


def test_args_with_spaces_and_options_pass_through_intact(launcher: Launcher) -> None:
    run = launcher.run("build", "--ntrboot", "a b", "--engine").call("run")
    assert run[-4:] == ["build", "--ntrboot", "a b", "--engine"]


def test_lock_mounted_read_only_by_default(launcher: Launcher) -> None:
    run = launcher.run("--", "build").call("run")
    assert f"{REPO}/components.lock.json:/opt/dspico/components.lock.json:ro" in run


def test_lock_mounted_read_write_for_update_lock(launcher: Launcher) -> None:
    run = launcher.run("--", "update-lock").call("run")
    assert f"{REPO}/components.lock.json:/opt/dspico/components.lock.json:rw" in run


def test_works_from_another_cwd(launcher: Launcher) -> None:
    elsewhere = launcher.tmp / "elsewhere"
    elsewhere.mkdir()
    result = launcher.run("--rebuild", "--", "build", cwd=elsewhere)
    assert result.rc == 0
    assert result.call("build")[-1] == str(REPO)


def test_test_subcommand_builds_test_target_and_passes_pytest_args(launcher: Launcher) -> None:
    result = launcher.run("test", "-q", "tests/test_lock.py")
    build = result.call("build")
    assert build[build.index("--target") + 1] == "test"
    assert build[build.index("-t") + 1] == "dspico-test"
    assert build[-1] == str(REPO)
    run = result.call("run")
    assert run[run.index("dspico-test") :] == [
        "dspico-test",
        "python3",
        "-m",
        "pytest",
        "-q",
        "tests/test_lock.py",
    ]
    assert not any(a.endswith(":/inputs:ro") for a in run)


def test_test_subcommand_propagates_exit_code(launcher: Launcher) -> None:
    assert launcher.run("test", FAKE_RC="3").rc == 3


@pytest.mark.skipif(shutil.which("dash") is None, reason="dash not installed")
def test_runs_under_dash(launcher: Launcher) -> None:
    assert launcher.run("--", "verify-inputs", interpreter="dash").rc == 0


def test_shellcheck_clean() -> None:
    shellcheck = shutil.which("shellcheck")
    assert shellcheck is not None, "shellcheck must be installed in the test image"
    proc = subprocess.run(
        [shellcheck, "-s", "sh", str(BUILD_SH), str(FAKE_ENGINE)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout
