# Contributing

The [README](../README.md) is for people who want to build and use the DSpico files. This page is for
people who change this repository. Agents (Codex, Claude Code) also follow [AGENTS.md](../AGENTS.md).

## How the build works

- `build.sh` (POSIX sh: Linux, macOS, WSL) and `build.ps1` (Windows PowerShell 5.1 and pwsh 7) are thin
  launchers. They find the engine, build the image (always; the layer cache makes it fast), mount
  `inputs/` read-only, `outputs/` and the `dspico-cache` volume, and run the pipeline in the container.
- The pipeline is `dspico_build/`, a standard-library-only Python package baked into the image
  (`python3 -m dspico_build build|verify-inputs|update-lock|clean`). Each build stage is a step in
  `dspico_build/steps/`; `dspico_build/pipeline.py` lists them in order.
- Output is built in a staging folder and swapped into `outputs/dspico/` only when every step succeeded.
- Constants (component pins, input hashes, container paths) are in [FACTS.md](FACTS.md); the reasons behind
  non-obvious choices are in [FINDINGS.md](FINDINGS.md).

## Component versions

Every component is pinned to an exact commit in `components.lock.json`, so a build is reproducible.
To move every pin to its branch head and print what changed:

| Linux, macOS, WSL | Windows (PowerShell) |
| --- | --- |
| `./build.sh -- update-lock` | `.\build.ps1 -- update-lock` |

Review the diff, run the gates below, and commit the lock file in its own change.

### Why BlocksDS is pinned

The image takes BlocksDS 1.20.0 from the author's official image (`skylyrac/blocksds:slim-v1.20.0`, pinned
by digest) instead of the rolling `wf-pacman` package: BlocksDS 2.0.2 breaks the pinned bootloader's link
with `undefined reference to __sp_irq_user`, and the upstream CIs build with those same images. Evidence
in [FINDINGS.md](FINDINGS.md).

## Tests and quality gates

Everything runs in containers; install nothing on the host but the engine.

| Command | What it does |
| --- | --- |
| `./build.sh test [pytest args]` (Windows: `.\build.ps1 test`) | Quick loop: unit tests in the test image |
| `scripts/gate.sh unit` | shellcheck, ruff, mypy --strict, pytest with coverage floors |
| `scripts/gate.sh pwsh` | `build.ps1` tests and PSScriptAnalyzer in a pinned PowerShell image |
| `scripts/gate.sh integration` | the real `./build.sh` with stand-in inputs (needs network, several minutes) |
| `scripts/gate.sh mutation` | mutation testing of the core modules (long) |
| `scripts/gate.sh all` | all of the above |

`scripts/gate.sh` is POSIX sh, so on Windows run it from WSL or Git Bash. Details, floors and conventions:
[agents/testing.md](agents/testing.md).

Builds with stand-in inputs finish but do **not** boot. A change is only proven on hardware: see
[HARDWARE-CHECKLIST.md](HARDWARE-CHECKLIST.md).

## Pull requests

Every PR includes a "How to test manually" section (exact command, inputs needed, expected result, edge
cases). The rules are in [AGENTS.md](../AGENTS.md) and [agents/pr-verification.md](agents/pr-verification.md).
Never commit BIOS dumps, Blowfish tables or other copyrighted inputs.
