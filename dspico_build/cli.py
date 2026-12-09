"""Command line: build, verify-inputs, update-lock and clean."""

import argparse
import os
import secrets
import shutil
import signal
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from dspico_build import pipeline
from dspico_build.context import BuildContext
from dspico_build.errors import BuildError
from dspico_build.inputs import flags_from_env, select_features, verify_inputs
from dspico_build.lock import load_lock, update_lock
from dspico_build.runner import SubprocessRunner

TOOLCHAIN_FILE = Path("/etc/dspico-toolchain.txt")
_DEFAULT_LOCK = Path(__file__).resolve().parent.parent / "components.lock.json"


def read_toolchain() -> str:
    try:
        return TOOLCHAIN_FILE.read_text().strip() or "unknown"
    except (OSError, UnicodeDecodeError):
        return "unknown"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dspico_build", description="DSpico resources compiler")
    parser.add_argument("--inputs", type=Path, default=Path("/inputs"))
    parser.add_argument("--outputs", type=Path, default=Path("/outputs"))
    parser.add_argument("--cache", type=Path, default=Path("/cache"))
    parser.add_argument("--work", type=Path, default=Path("/work"))
    parser.add_argument("--lock", type=Path, default=_DEFAULT_LOCK)
    sub = parser.add_subparsers(dest="command")
    build = sub.add_parser("build", help="build everything (default)")
    build.add_argument("--wrfuxxed", action="store_true", help="require the WRFUxxed variant")
    build.add_argument("--ntrboot", action="store_true", help="require the ntrboot variants")
    sub.add_parser("verify-inputs", help="check the user-supplied inputs")
    sub.add_parser("update-lock", help="move every pin to its branch head")
    sub.add_parser("clean", help="empty the cache")
    return parser


def _verify(args: argparse.Namespace) -> int:
    report = verify_inputs(args.inputs)
    for rel, sha in sorted(report.present.items()):
        print(f"ok       {rel}  {sha}")
    for warning in report.warnings:
        print(f"warning  {warning}")
    for error in report.errors:
        print(f"error    {error}")
    return 1 if report.errors else 0


def _build(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    report = verify_inputs(args.inputs)
    if report.errors:
        for error in report.errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    for warning in report.warnings:
        print(f"warning: {warning}")
    env_wrfu, env_ntr = flags_from_env(env)
    features = select_features(
        args.inputs,
        require_wrfuxxed=bool(getattr(args, "wrfuxxed", False)) or env_wrfu,
        require_ntrboot=bool(getattr(args, "ntrboot", False)) or env_ntr,
    )
    for note in features.notes:
        print(note)
    for warning in features.warnings:
        print(f"warning: {warning}")
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
    # everything that can fail comes before the work dir exists
    lock = load_lock(args.lock)
    toolchain = read_toolchain()
    work = args.work / run_id
    work.mkdir(parents=True)
    ctx = BuildContext(
        inputs=args.inputs,
        stage=work,
        work=work,
        cache=args.cache,
        lock=lock,
        features=features,
        runner=SubprocessRunner(),
    )
    pipeline.run_build(
        ctx,
        out_root=args.outputs / "dspico",
        report=report,
        toolchain=toolchain,
        run_id=run_id,
    )
    return 0


def _update_lock(args: argparse.Namespace) -> int:
    changes = update_lock(args.lock, SubprocessRunner())
    print("\n".join(changes) if changes else "lock is up to date")
    return 0


def _clean(args: argparse.Namespace) -> int:
    cache: Path = args.cache
    entries = sorted(cache.iterdir()) if cache.is_dir() else []
    if not entries:
        print("nothing to clean")
        return 0
    for entry in entries:
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        print(f"removed {entry}")
    return 0


def _interrupt_on_sigterm(signum: int, frame: object) -> None:
    """`docker stop` sends SIGTERM; take the KeyboardInterrupt path so staging is cleaned up."""
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    if env is None:
        env = os.environ
    args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv) or ["build"])
    signal.signal(signal.SIGTERM, _interrupt_on_sigterm)
    try:
        if args.command == "verify-inputs":
            return _verify(args)
        if args.command == "update-lock":
            return _update_lock(args)
        if args.command == "clean":
            return _clean(args)
        return _build(args, env)
    except (BuildError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
