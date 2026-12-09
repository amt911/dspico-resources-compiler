"""Pinned component checkouts from a bare-mirror cache."""

import shutil
from pathlib import Path

from dspico_build.errors import BuildError
from dspico_build.lock import Component
from dspico_build.runner import Runner


def _update_mirror(component: Component, mirror: Path, runner: Runner) -> None:
    if mirror.exists():
        # --git-dir (not -C) so a parent repository can never make a broken mirror look valid.
        intact = runner.run(
            ["git", "--git-dir", str(mirror), "rev-parse", "--git-dir"], check=False
        )
        if intact.returncode != 0:
            shutil.rmtree(mirror)
    if not mirror.exists():
        # Clone beside the mirror and rename on success: an interrupted clone never leaves a
        # half-created `<name>.git` behind.
        partial = mirror.with_name(f"{mirror.name}.tmp")
        if partial.exists():
            shutil.rmtree(partial)
        runner.run(["git", "clone", "--bare", component.url, str(partial)])
        partial.rename(mirror)
    git = ["git", "-C", str(mirror)]
    by_sha = runner.run([*git, "fetch", "origin", component.commit], check=False)
    if by_sha.returncode != 0:
        runner.run(
            [
                *git,
                "fetch",
                "origin",
                "+refs/heads/*:refs/heads/*",
                "+refs/tags/*:refs/tags/*",
            ]
        )
    present = runner.run([*git, "cat-file", "-e", f"{component.commit}^{{commit}}"], check=False)
    if present.returncode != 0:
        raise BuildError(
            f"{component.name}: pinned commit {component.commit} not found upstream "
            f"({component.url}) — run update-lock"
        )


def checkout(
    component: Component,
    cache: Path,
    work: Path,
    runner: Runner,
    *,
    submodules: bool = False,
) -> Path:
    """Check out `component.commit` into `work/<name>` (always fresh) via the cached mirror."""
    mirror = cache / f"{component.name}.git"
    cache.mkdir(parents=True, exist_ok=True)
    _update_mirror(component, mirror, runner)

    dest = work / component.name
    if dest.exists():
        shutil.rmtree(dest)
    work.mkdir(parents=True, exist_ok=True)
    git = ["git", "-C", str(dest)]
    runner.run(["git", "clone", "--no-checkout", str(mirror), str(dest)])
    runner.run([*git, "checkout", "--detach", component.commit])
    head = runner.run([*git, "rev-parse", "HEAD"]).stdout.strip()
    if head != component.commit:
        raise BuildError(
            f"{component.name}: checked-out HEAD {head} is not the pinned commit {component.commit}"
        )
    if submodules:
        runner.run([*git, "submodule", "update", "--init", "--recursive"])
    return dest
