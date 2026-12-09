import subprocess
from pathlib import Path

import pytest

from dspico_build.errors import BuildError
from dspico_build.lock import Component
from dspico_build.runner import SubprocessRunner
from dspico_build.sources import checkout
from tests.fakes import FakeRunner

SHA = "a" * 40


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.invalid")


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


@pytest.fixture
def upstream(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "upstream"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "f.txt").write_text("one")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "one")
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "f.txt").write_text("two")
    _git(repo, "commit", "-q", "-am", "two")
    return repo, first, _git(repo, "rev-parse", "HEAD")


def _component(repo: Path, commit: str) -> Component:
    return Component("comp", f"file://{repo}", "main", commit)


def test_checkout_pinned_commit(tmp_path: Path, upstream: tuple[Path, str, str]) -> None:
    repo, first, _ = upstream
    work = tmp_path / "work"
    work.mkdir()
    dest = checkout(_component(repo, first), tmp_path / "cache", work, SubprocessRunner())
    assert dest == work / "comp"
    assert (dest / "f.txt").read_text() == "one"
    assert _git(dest, "rev-parse", "HEAD") == first


def test_rerun_replaces_existing_worktree(tmp_path: Path, upstream: tuple[Path, str, str]) -> None:
    repo, first, _ = upstream
    work = tmp_path / "work"
    work.mkdir()
    comp = _component(repo, first)
    dest = checkout(comp, tmp_path / "cache", work, SubprocessRunner())
    (dest / "f.txt").write_text("dirty")
    (dest / "stray").write_text("x")
    dest = checkout(comp, tmp_path / "cache", work, SubprocessRunner())
    assert (dest / "f.txt").read_text() == "one"
    assert not (dest / "stray").exists()


def test_second_checkout_reuses_mirror(tmp_path: Path, upstream: tuple[Path, str, str]) -> None:
    repo, first, _ = upstream
    cache = tmp_path / "cache"
    work = tmp_path / "work"
    work.mkdir()
    comp = _component(repo, first)
    checkout(comp, cache, work, SubprocessRunner())
    inode = (cache / "comp.git").stat().st_ino
    checkout(comp, cache, work, SubprocessRunner())
    assert (cache / "comp.git").stat().st_ino == inode


def test_second_checkout_does_not_clone_bare_again(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    (cache / "comp.git").mkdir(parents=True)
    runner = FakeRunner()
    runner.on(("git", "-C", str(tmp_path / "work" / "comp"), "rev-parse"), stdout=SHA)
    checkout(Component("comp", "https://x/y", "main", SHA), cache, tmp_path / "work", runner)
    assert not any(c[0][:3] == ("git", "clone", "--bare") for c in runner.calls)


def test_missing_commit_errors_with_update_lock_hint(
    tmp_path: Path, upstream: tuple[Path, str, str]
) -> None:
    repo, _, _ = upstream
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(BuildError, match=r"pinned commit .* not found upstream.*update-lock"):
        checkout(_component(repo, "b" * 40), tmp_path / "cache", work, SubprocessRunner())


def test_fetch_by_sha_falls_back_to_full_fetch(tmp_path: Path) -> None:
    mirror = tmp_path / "cache" / "comp.git"
    mirror.mkdir(parents=True)
    work = tmp_path / "work"
    runner = FakeRunner()
    runner.on(("git", "-C", str(mirror), "fetch", "origin", SHA), returncode=1)
    runner.on(("git", "-C", str(work / "comp"), "rev-parse"), stdout=SHA + "\n")
    checkout(Component("comp", "https://x/y", "main", SHA), tmp_path / "cache", work, runner)
    cmds = [c[0] for c in runner.calls]
    assert (
        "git",
        "-C",
        str(mirror),
        "fetch",
        "origin",
        "+refs/heads/*:refs/heads/*",
        "+refs/tags/*:refs/tags/*",
    ) in cmds


def test_wrong_head_after_checkout_errors(tmp_path: Path) -> None:
    (tmp_path / "cache" / "comp.git").mkdir(parents=True)
    runner = FakeRunner()
    runner.on(("git", "-C", str(tmp_path / "work" / "comp"), "rev-parse"), stdout="c" * 40)
    with pytest.raises(BuildError, match="HEAD"):
        checkout(
            Component("comp", "https://x/y", "main", SHA),
            tmp_path / "cache",
            tmp_path / "work",
            runner,
        )


def test_submodules_flag_updates_submodules(tmp_path: Path) -> None:
    (tmp_path / "cache" / "comp.git").mkdir(parents=True)
    runner = FakeRunner()
    dest = tmp_path / "work" / "comp"
    runner.on(("git", "-C", str(dest), "rev-parse"), stdout=SHA)
    checkout(
        Component("comp", "https://x/y", "main", SHA),
        tmp_path / "cache",
        tmp_path / "work",
        runner,
        submodules=True,
    )
    assert ("git", "-C", str(dest), "submodule", "update", "--init", "--recursive") in [
        c[0] for c in runner.calls
    ]


def test_half_created_mirror_is_recloned(tmp_path: Path, upstream: tuple[Path, str, str]) -> None:
    repo, first, _ = upstream
    cache = tmp_path / "cache"
    (cache / "comp.git").mkdir(parents=True)
    dest = checkout(_component(repo, first), cache, tmp_path / "work", SubprocessRunner())
    assert (dest / "f.txt").read_text() == "one"


def test_stale_tmp_clone_is_removed_first(tmp_path: Path, upstream: tuple[Path, str, str]) -> None:
    repo, first, _ = upstream
    cache = tmp_path / "cache"
    stale = cache / "comp.git.tmp"
    stale.mkdir(parents=True)
    (stale / "junk").write_text("x")
    checkout(_component(repo, first), cache, tmp_path / "work", SubprocessRunner())
    assert not stale.exists()
    assert (cache / "comp.git").is_dir()
