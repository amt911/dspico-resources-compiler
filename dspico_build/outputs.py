"""Atomic output staging and the BUILD_INFO.json build stamp."""

import json
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import dspico_build
from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import InputReport

_STAGING = ".dspico-staging-"
_OLD = ".dspico-old-"


def _recover(out_root: Path) -> None:
    """Undo what a killed earlier run left next to `out_root`.

    Between the two renames of a swap the only good output sits in `.dspico-old-*`; restore it,
    drop leftover staging dirs and, once `out_root` exists, leftover old dirs.
    """
    parent = out_root.parent
    if not parent.is_dir():
        return
    for stale in parent.glob(f"{_STAGING}*"):
        shutil.rmtree(stale, ignore_errors=True)
    olds = sorted(parent.glob(f"{_OLD}*"))
    if out_root.exists():
        for stale in olds:
            shutil.rmtree(stale, ignore_errors=True)
    elif len(olds) == 1:
        olds[0].rename(out_root)
        print(f"restored {out_root} from {olds[0].name} (an earlier run was killed mid-swap)")
    elif olds:
        names = ", ".join(p.name for p in olds)
        raise BuildError(
            f"{out_root} is missing and several earlier outputs remain: {names}; "
            "move the right one back to its name by hand"
        )


@contextmanager
def staged_output(out_root: Path, run_id: str) -> Iterator[Path]:
    """Yield a staging dir; swap it into `out_root` only if the body succeeds."""
    _recover(out_root)
    staging = out_root.parent / f"{_STAGING}{run_id}"
    old = out_root.parent / f"{_OLD}{run_id}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        yield staging
        if out_root.exists():
            out_root.rename(old)
        staging.rename(out_root)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        if old.exists() and not out_root.exists():
            old.rename(out_root)
        raise
    shutil.rmtree(old, ignore_errors=True)


def write_build_info(stage: Path, ctx: BuildContext, report: InputReport, toolchain: str) -> Path:
    feats = ctx.features
    doc = {
        "version": dspico_build.__version__,
        "components": {
            name: {"url": c.url, "branch": c.branch, "commit": c.commit}
            for name, c in ctx.lock.items()
        },
        "features": {
            "wrfuxxed": feats.wrfuxxed,
            "ntrboot_3ds": feats.ntrboot_3ds,
            "ntrboot_dsi": feats.ntrboot_dsi,
            "notes": list(feats.notes),
        },
        "inputs": dict(report.present),
        "warnings": [*report.warnings, *feats.warnings],
        "firmware_slots": ctx.info.get("firmware_slots", {}),
        "toolchain": toolchain,
    }
    path = stage / "BUILD_INFO.json"
    path.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n")
    return path
