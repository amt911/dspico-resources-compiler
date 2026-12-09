"""Pinned upstream components: load, validate and refresh `components.lock.json`."""

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from dspico_build.errors import BuildError
from dspico_build.runner import Runner

REQUIRED_COMPONENTS = frozenset(
    {
        "dldi",
        "bootloader",
        "wrfuxxed",
        "pico-loader",
        "pico-launcher",
        "encryptor",
        "firm-to-nds",
        "firmware",
    }
)
_FIELDS = ("name", "url", "branch", "commit")
_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Component:
    name: str
    url: str
    branch: str
    commit: str


def _parse(raw: object, path: Path) -> Component:
    if not isinstance(raw, dict):
        raise BuildError(f"{path}: component entry is not an object: {raw!r}")
    label = raw.get("name", "<unnamed>")
    for field in _FIELDS:
        value = raw.get(field)
        if not isinstance(value, str) or not value:
            raise BuildError(f"{path}: component {label}: missing field {field}")
    comp = Component(raw["name"], raw["url"], raw["branch"], raw["commit"])
    if not comp.url.startswith("https://"):
        raise BuildError(f"{path}: component {comp.name}: url must be https://, got {comp.url}")
    if not _SHA.fullmatch(comp.commit):
        raise BuildError(
            f"{path}: component {comp.name}: commit must be 40 lowercase hex, got {comp.commit}"
        )
    return comp


def load_lock(path: Path) -> dict[str, Component]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read lock file {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise BuildError(f"{path}: unsupported lock version (expected 1)")
    entries = data.get("components")
    if not isinstance(entries, list):
        raise BuildError(f"{path}: missing components list")
    lock: dict[str, Component] = {}
    for raw in entries:
        comp = _parse(raw, path)
        if comp.name in lock:
            raise BuildError(f"{path}: duplicate component {comp.name}")
        lock[comp.name] = comp
    missing = sorted(REQUIRED_COMPONENTS - lock.keys())
    if missing:
        raise BuildError(f"{path}: missing required components: {', '.join(missing)}")
    return lock


def update_lock(path: Path, runner: Runner) -> list[str]:
    """Move every pin to its branch head; return `name: old7 -> new7` lines."""
    lock = load_lock(path)
    changes: list[str] = []
    updated: list[Component] = []
    for comp in lock.values():
        ref = f"refs/heads/{comp.branch}"
        lines = runner.run(["git", "ls-remote", comp.url, ref]).stdout.splitlines()
        if not lines:
            raise BuildError(f"{comp.name}: {comp.url} has no branch {comp.branch}")
        if len(lines) > 1:
            raise BuildError(
                f"{comp.name}: ls-remote returned {len(lines)} refs for {ref} at {comp.url}"
            )
        fields = lines[0].split("\t")
        new = fields[0]
        if len(fields) != 2 or fields[1] != ref or not _SHA.fullmatch(new):
            raise BuildError(f"unexpected ls-remote output for {comp.url}: {lines[0]}")
        if new != comp.commit:
            changes.append(f"{comp.name}: {comp.commit[:7]} -> {new[:7]}")
            comp = replace(comp, commit=new)
        updated.append(comp)
    if changes:
        doc = {
            "version": 1,
            "components": [{f: getattr(c, f) for f in _FIELDS} for c in updated],
        }
        path.write_text(json.dumps(doc, indent=2) + "\n")
    return changes
