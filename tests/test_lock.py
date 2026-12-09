import json
from pathlib import Path

import pytest

from dspico_build.errors import BuildError
from dspico_build.lock import REQUIRED_COMPONENTS, load_lock, update_lock
from tests.fakes import FakeRunner

REPO_LOCK = Path(__file__).resolve().parent.parent / "components.lock.json"
SHA = "a" * 40


def _entry(name: str, **over: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "name": name,
        "url": f"https://example.com/{name}",
        "branch": "develop",
        "commit": SHA,
    }
    entry.update(over)
    return entry


def _write(tmp_path: Path, entries: list[dict[str, object]], version: int = 1) -> Path:
    path = tmp_path / "lock.json"
    path.write_text(json.dumps({"version": version, "components": entries}))
    return path


def _all(**over_for: dict[str, object]) -> list[dict[str, object]]:
    return [_entry(n, **over_for.get(n, {})) for n in sorted(REQUIRED_COMPONENTS)]


def test_load_lock_reads_committed_file() -> None:
    lock = load_lock(REPO_LOCK)
    assert set(lock) == REQUIRED_COMPONENTS
    assert lock["firmware"].url == "https://github.com/edo9300/dspico-firmware"
    assert lock["firmware"].commit == "3818a427a3932f7345295cf022a2f606a4c40f33"


def test_load_lock_unknown_version(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="version"):
        load_lock(_write(tmp_path, _all(), version=2))


def test_load_lock_duplicate_name(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="dldi"):
        load_lock(_write(tmp_path, [*_all(), _entry("dldi")]))


def test_load_lock_bad_commit(tmp_path: Path) -> None:
    for bad in ("A" * 40, "abc123", "g" * 40):
        with pytest.raises(BuildError, match="firmware"):
            load_lock(_write(tmp_path, _all(firmware={"commit": bad})))


def test_load_lock_missing_field(tmp_path: Path) -> None:
    entries = _all()
    for e in entries:
        if e["name"] == "dldi":
            del e["branch"]
    with pytest.raises(BuildError, match="dldi.*branch"):
        load_lock(_write(tmp_path, entries))


def test_load_lock_non_https_url(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="encryptor"):
        load_lock(_write(tmp_path, _all(encryptor={"url": "http://x/y"})))


def test_load_lock_missing_required_component(tmp_path: Path) -> None:
    entries = [e for e in _all() if e["name"] != "bootloader"]
    with pytest.raises(BuildError, match="bootloader"):
        load_lock(_write(tmp_path, entries))


def test_update_lock_reports_changes(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    new = "b" * 40
    runner = FakeRunner()
    runner.on(
        ["git", "ls-remote", "https://example.com/dldi", "refs/heads/develop"],
        stdout=f"{new}\trefs/heads/develop\n",
    )
    for name in REQUIRED_COMPONENTS - {"dldi"}:
        runner.on(
            ["git", "ls-remote", f"https://example.com/{name}", "refs/heads/develop"],
            stdout=f"{SHA}\trefs/heads/develop\n",
        )
    assert update_lock(path, runner) == ["dldi: aaaaaaa -> bbbbbbb"]
    assert load_lock(path)["dldi"].commit == new
    text = path.read_text()
    assert text.endswith("\n") and '\n  "version": 1' in text


def test_update_lock_unchanged_leaves_file(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    runner = FakeRunner()
    for name in REQUIRED_COMPONENTS:
        runner.on(
            ["git", "ls-remote", f"https://example.com/{name}", "refs/heads/develop"],
            stdout=f"{SHA}\trefs/heads/develop\n",
        )
    before = path.read_text()
    assert update_lock(path, runner) == []
    assert path.read_text() == before


def test_update_lock_missing_branch_errors(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    with pytest.raises(BuildError, match=r"example.com/.*develop"):
        update_lock(path, FakeRunner())


def test_update_lock_queries_exact_branch_ref(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    runner = FakeRunner()
    update_lock_calls = []
    for name in REQUIRED_COMPONENTS:
        runner.on(
            ["git", "ls-remote", f"https://example.com/{name}"],
            stdout=f"{SHA}\trefs/heads/develop\n",
        )
    update_lock(path, runner)
    update_lock_calls = [argv for argv, _ in runner.calls]
    assert update_lock_calls
    assert all(argv[-1] == "refs/heads/develop" for argv in update_lock_calls)


def test_update_lock_more_than_one_ref_errors(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    runner = FakeRunner()
    for name in REQUIRED_COMPONENTS:
        runner.on(
            ["git", "ls-remote", f"https://example.com/{name}"],
            stdout=f"{SHA}\trefs/heads/develop\n{'b' * 40}\trefs/heads/other/develop\n",
        )
    with pytest.raises(BuildError, match=r"2 refs"):
        update_lock(path, runner)
    assert load_lock(path)["dldi"].commit == SHA


def test_update_lock_malformed_output_errors(tmp_path: Path) -> None:
    path = _write(tmp_path, _all())
    runner = FakeRunner()
    for name in REQUIRED_COMPONENTS:
        runner.on(["git", "ls-remote", f"https://example.com/{name}"], stdout="garbage\n")
    with pytest.raises(BuildError, match="unexpected ls-remote output"):
        update_lock(path, runner)
