# Testing

> Part of `AGENTS.md`, kept in its own file so `AGENTS.md` fits the 32 KiB Codex reads by
> default. Its rules bind all the same: `AGENTS.md` lists the hard ones in *Rules by topic* and
> says when to read this file. Edit the rule here, not a copy of it.

Everything runs in containers; the host needs only Docker or Podman. Never install test tools on the host.

## The gates (`scripts/gate.sh`)

| Gate | What it runs | Needs |
| --- | --- | --- |
| `unit` | `shellcheck` (build.sh, gate.sh, integration and pwsh runners), `ruff check`, `ruff format --check`, `mypy --strict dspico_build tests`, `pytest --cov` with total coverage >= 80 %, then `scripts/coverage_floor.py` (>= 90 % per file on `inputs.py`, `lock.py`, `outputs.py`, `steps/sd_card.py`) | engine |
| `mutation` | `mutmut` over `inputs.py`, `lock.py`, `outputs.py`, `sources.py`, `steps/`; score >= 60 % (see the last run for the score). Long | engine, 5 GiB |
| `integration` | `tests/test_image_digests.py` (every pinned `FROM` digest is a multi-arch index, asks Docker Hub), then `tests/integration/run.sh`: the real `./build.sh` against the app image, stub inputs only. 7 cases, including full stub builds to `[8/8]` (plain, WRFUxxed + ntrboot gcd-only, ntrboot firm + gcd) (about 5 minutes with a warm cache) | engine, network |
| `pwsh` | `build.ps1` tests and PSScriptAnalyzer in a pinned PowerShell image | engine, network |
| `all` | unit, pwsh, integration, mutation | everything |

`./build.sh test [pytest args]` is the quick loop: it builds the `test` image and runs pytest in it.
The unit tests include the launcher tests (`tests/launchers`: `build.sh` against a fake engine on `PATH`).
CI (`.github/workflows/ci.yml`) runs unit, pwsh, windows-smoke, image (amd64 and arm64) and integration on
every PR; mutation runs on pushes to `main` and is advisory until its baseline is confirmed on a runner.

## Heavy runs go inside the memory cgroup

Image builds, `mutation`, `integration` and anything parallel run inside the cgroup, so a runaway job
cannot take the machine down (rootless Podman has no daemon, so the scope reaches the build):

```
systemd-run --user --scope --quiet -p MemoryHigh=5G -p MemoryMax=6G -p MemorySwapMax=0 -- scripts/gate.sh integration
```

## Rules

- **TDD for `dspico_build/`**: the failing test first, seen failing for the right reason, then the code.
  Fixtures are synthetic bytes (`b"\x00" * size`, made-up content), never real dumps.
- **Side effects go through the `Runner` seam** (`dspico_build/runner.py`); tests substitute
  `tests/fakes.py`. No test touches the network, `git` or a real toolchain except `integration` and the
  tests marked `network` (deselected by default).
- **Every guard has a test that makes it fire** (`BuildError` with a message naming the file). Sabotage a
  guard once, watch its test go red, restore.
- **Launchers** (`build.sh`, `build.ps1`) are tested against a fake engine, never a real one; the real
  engine only appears in `integration`.
- **Assert invariants, not magnitudes** (see
  [real-environment verification](real-environment-verification.md)): the SD tree has the
  `REQUIRED_SD_PATHS`, a failed build leaves the previous `outputs/dspico` intact, an input matches its hash.
- **Stub builds are non-bootable.** A green integration run proves the steps chain; it never proves boot.
  That is [HARDWARE-CHECKLIST](../HARDWARE-CHECKLIST.md).
- **Never read or list the contents of the user's `inputs/`.** Use `mktemp -d` stub directories and point
  `DSPICO_INPUTS` / `DSPICO_OUTPUTS` at them.
