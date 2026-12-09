# Task 12 report: build.sh launcher

## Implemented
- `build.sh` (POSIX sh; shellcheck -s sh clean; runs under dash). Options `--engine`, `--rebuild`, `--`; rest passed to the
  container intact (option prefix is built after the args and rotated in front, so no word splitting/quoting loss).
- Engine: flag > DSPICO_ENGINE > docker > podman; missing -> exit 2 with docs.docker.com / podman.io links.
  `--version` containing "podman" (case-insensitive) => podman behaviour (`--userns=keep-id`).
- Linux+docker: `--user uid:gid`; Darwin or `uname -r` containing microsoft (docker) => no user flag.
- Mounts: inputs `:ro`, outputs, `dspico-cache:/cache`, repo `components.lock.json` over
  `/opt/dspico/components.lock.json` `:ro` (`:rw` when first pipeline arg is `update-lock`).
- `:Z` only for podman when `${DSPICO_SELINUX_PATH:-/sys/fs/selinux}` exists; only on inputs/outputs/lock, never the cache volume.
- Image tag from `dspico_build/__init__.py`; built when missing or `--rebuild`; context = dir of build.sh (works from any cwd).
- `ENABLE_WRFUXXED`/`ENABLE_NTRBOOT` forwarded with `-e` only when set. Relative DSPICO_INPUTS/OUTPUTS made absolute;
  default paths are relative to the repo dir (not cwd). Missing inputs dir => loud error; outputs dir created.
- `test` subcommand: builds `--target test` as `dspico-test`, runs `python3 -m pytest "$@"`.
- Dockerfile test stage: `shellcheck` added to its apt list (dspico-test rebuilt in the memory cgroup).
- `tests/launchers/fake-engine` + `test_build_sh.py` (33 tests).

## TDD evidence
RED (before build.sh existed):
`podman run --rm -v "$PWD":/src:ro,Z -w /src -e COVERAGE_FILE=/tmp/.coverage dspico-test python3 -m pytest -q tests/launchers`
-> `33 failed in 0.25s`
GREEN (same command) -> `33 passed in 0.40s`; full suite `173 passed`. ruff check/format and mypy clean on tests/launchers.
Sabotage (restored afterwards): podman detection broken -> 4 failed; update-lock rw removed -> 1 failed;
unquoted inputs mount -> 22 failed (quoting, shellcheck, dash, cwd).

## Real smoke run (host; `docker` here is the podman shim; DSPICO_INPUTS = empty temp dir, never repo inputs/)
`./build.sh -- --help` -> rc=0, argparse usage listing build/verify-inputs/update-lock/clean and --inputs/--outputs/--cache/--work/--lock.
`./build.sh -- verify-inputs` -> rc=1:
  warning  no TWL Blowfish (...): DSi-mode features will be unavailable
  error    missing NTR Blowfish: provide blowfish/biosnds7.rom or blowfish/ntrBlowfish.bin
Output dir created owned by the host user (keep-id worked via the shim detection).

## Concerns
- Behaviour on a real macOS/WSL/SELinux host is only covered by fake uname / DSPICO_SELINUX_PATH tests.
- `-it` is added when stdin and stdout are ttys (not in the brief).

## Fix report (review: image built only when absent)
Changes: build.sh now ALWAYS runs `<engine> build -q -t <image> <repo>` (one status line; output discarded) before the
container; `--rebuild` runs `build --no-cache` with full output. Build failure aborts via set -e with the build's exit code
and the container never runs. Lock mount uses lowercase `:z` (inputs/outputs keep `:Z`). fake-engine: FAKE_HAS_IMAGE removed,
FAKE_BUILD_RC added. Tests: build on every run (quiet, before run, no `image inspect`), `--rebuild` => `--no-cache` and no `-q`,
failing build => rc 9 and no run, lock `:ro,z`, literal `*` arg arrives unexpanded.
RED (before the fix): 4 failed, 29 passed (selinux lock label, every-run build, rebuild no-cache, build failure) in tests/launchers.
GREEN: `podman run --rm -v "$PWD":/src:ro,Z -w /src -e COVERAGE_FILE=/tmp/.coverage dspico-test python3 -m pytest -q tests/launchers`
-> 33 passed; full suite 173 passed; ruff clean.
Smoke (real, empty inputs dir): `./build.sh -- --help` twice with warm cache: 3.0 s and 3.0 s (build step incl.), prints
"build.sh: updating image dspico-compiler:2.0.0 ..." then the usage text.
