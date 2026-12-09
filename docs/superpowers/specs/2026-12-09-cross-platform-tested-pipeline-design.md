# Cross-platform, tested DSpico build pipeline — design

Status: **approved by the user 2026-12-09** · approach **A**.

## Intent — why

The user builds DSpico resources (DLDI, bootloader, encrypted bootloader, firmware `.uf2`, Pico
Loader, Pico Launcher, SD card layout) and wants to keep doing it **inside a container (Docker or
Podman) with nothing else installed on their machine**. Today the tool:

- runs only on Linux: a POSIX `sh` launcher hard-wired to `docker`, an image that downloads the
  `x86_64` toolchain only, a fixed UID 1000;
- has no tests at all: ~480 lines of bash whose only checks are `find`/`error_exit` guards nobody
  has seen fire;
- is not reproducible: every component floats to its default branch, the image is rebuilt and every
  repo re-cloned on every run, and stale files in `outputs/` survive between runs;
- builds ntrboot with a workaround (one separate firmware per ntrboot variant), while the firmware
  the user actually wants is **edo9300's fork** (LNH-team/dspico-firmware#8): one `.uf2` that plays
  carts normally **and** serves ntrboot on 3DS and DSi by auto-detecting the console. That PR is
  17 commits ahead / 0 behind upstream `develop`, so it already carries every upstream fix.

Success: on Linux, macOS (Intel or Apple Silicon) and Windows, with only Docker or Podman
installed, one command produces `outputs/dspico/` with the SD card tree and the firmware; the build
logic is covered by tests written first (TDD) and run in the container; a run with the same lock
file and inputs produces the same tree.

## Goals

1. **OS-independent host side.** Two thin launchers, `build.sh` (POSIX sh: Linux, macOS, WSL, Git
   Bash) and `build.ps1` (Windows PowerShell 5.1 and PowerShell 7). Their only job: find an engine,
   build the image if needed, run the container with the right mounts and user, pass arguments
   through. No logic beyond that, so there is nothing OS-specific to drift.
2. **Docker or Podman**, auto-detected (`docker` first, then `podman`), overridable with
   `DSPICO_ENGINE=podman` (or `--engine`).
3. **Multi-arch image**: `linux/amd64` and `linux/arm64`, native on each (no emulation): the
   wonderful bootstrap is picked from `TARGETARCH` (`wf-bootstrap-x86_64` / `wf-bootstrap-aarch64`,
   both verified to exist on 2026-12-09), .NET installed per arch.
4. **Pipeline in Python, stdlib only, inside the image.** Replaces `compile_resources.sh`. Steps are
   functions with explicit inputs and outputs (a `BuildContext` object), not shared globals. All side
   effects (subprocess, git, network, filesystem writes outside a staging dir) go through one
   `Runner` seam so tests replace them with a fake.
5. **TDD with real gates**, run inside the container: unit tests for every step and guard, coverage
   gate 80 % (90 % for input validation, lock handling and SD assembly), mutation gate 60 % over the
   core logic, launchers tested against a fake engine on `PATH`. Every guard has a test that makes
   it fire.
6. **Reproducible components.** `components.lock.json` pins each upstream repo to a commit SHA
   (firmware → `edo9300/dspico-firmware@3818a427…`, firm-to-nds →
   `amt911/firm-to-nds@375bb038…`, the rest at the current HEADs of their default branches). A
   `update-lock` command refreshes it deliberately; the build never floats.
7. **One firmware for play + ntrboot** using edo's fork: inputs go to `roms/ntrboot.nds` (3DS,
   converted from `boot9strap_ntr.firm` with firm-to-nds) and `roms/ntrbootdsi.nds` (DSi,
   `default.gcd`); the fork's CMake enables the detection by file presence. The two separate
   `DSpico_ntrboot_*.uf2` builds go away.
8. **Clean, traceable outputs.** Everything is built into a staging dir
   (`/outputs/.dspico-staging-<run>`, same filesystem as the target so the swap is a real rename) and swapped into
   `outputs/dspico/` only at the end of a successful run — a failed run leaves the previous output
   intact and never a half-written mix. `outputs/dspico/BUILD_INFO.json` records, per component, repo
   URL, commit, the lock entry, plus input SHA-1s and image/toolchain versions.
9. **Clone cache.** Clones are kept in a named volume (`dspico-cache`) keyed by repo; a run fetches
   the pinned commit (fetch by SHA, falling back to a full fetch when the host refuses), checks it
   out detached and verifies `HEAD` equals the lock. A commit that no longer exists upstream is an
   error naming the repo — never a silent move to a newer one. `clean` drops it
   (amended 2026-12-09: no `--no-cache` source flag; `clean` covers it).
   Initial lock SHAs are resolved now from GitHub and committed; `update-lock` re-resolves them on
   request and prints the diff. *Builder-check call.*

## Non-goals

- No GUI; no host-side install step; no runtime other than the container engine on the host.
- Not merging or upstreaming anything to LNH-team or edo9300.
- No vendoring of upstream sources; they are still cloned at build time, now pinned.
- No proof that the artifacts boot: that stays the user's hardware check (see *Verification*).

## Anti-goals (a failure even if it "works")

- Anything that requires Python, bash, make, git, .NET… on the host.
- Copyrighted bytes (BIOS dumps, Blowfish tables, `boot9strap_ntr.firm`, `default.gcd`, WRFU ROM)
  in git, in an image layer, in a log, in a test fixture or in CI artifacts. Inputs only arrive via
  the read-only `/inputs` mount; `.dockerignore` excludes `inputs/` and `outputs/`.
- A step that silently skips, or an exit 0 with a missing or stale artifact.
- Root-owned files in the user's `outputs/` on Linux.

## Constraints

- Upstream sources: LNH-team `dspico-dldi`, `dspico-bootloader`, `dspico-wrfuxxed`, `pico-loader`,
  `pico-launcher`; `Gericom/DSRomEncryptor`; `amt911/firm-to-nds`; **new**: `edo9300/dspico-firmware`
  (approved by the user 2026-12-09) replacing `LNH-team/dspico-firmware`.
- edo's CMake: `roms/ntrbootdsi.nds` without `roms/ntrboot.nds` is a FATAL_ERROR; with only
  `ntrboot.nds` that ROM is served on both 3DS and DSi.
- Toolchain is intentional and stays: wonderful + BlocksDS, .NET 9, ARM GCC + Pico SDK.
- Real inputs are never available to the agent; verification uses synthetic same-size stubs.

## Approaches considered

| | Approach | Trade-off | Verdict |
| --- | --- | --- | --- |
| **A** | Logic in the image (Python stdlib), thin `build.sh` + `build.ps1` launchers, tests in the container | Rewrite of the pipeline; two tiny launchers to keep in step | **Chosen** — only option that gives real TDD/mutation testing without adding anything to the host |
| B | Keep bash in the container, test with bats, same thin launchers | Smallest diff; TDD and mutation testing in bash are clumsy and weak | Rejected |
| C | Python launcher on the host | Needs Python on Windows/macOS hosts | Rejected — breaks "no host deps" (it is what the abandoned untracked rewrite did) |

## Design

### Layout

```
build.sh / build.ps1          thin launchers (host)
Dockerfile                    stages: toolchain → app (pipeline) → test (pytest, coverage, mutmut)
components.lock.json          pinned upstream commits
dspico_build/                 pipeline package (stdlib only)
  cli.py                      argparse: build | verify-inputs | update-lock | clean
  context.py                  BuildContext: paths, options, artifacts produced so far
  runner.py                   Runner (real subprocess) — the only side-effect seam
  lock.py                     load/validate/update components.lock.json
  inputs.py                   input discovery, size + SHA-1 checks, report
  sources.py                  clone/fetch pinned commit into the cache
  steps/                      one module per step (dldi, bootloader, encrypt, wrfuxxed,
                              firmware, loader, launcher, sd_card)
  outputs.py                  staging dir, atomic swap, BUILD_INFO.json
tests/                        pytest, synthetic fixtures only
tests/launchers/              launcher tests with a fake engine on PATH (sh + pwsh)
```

### Launcher contract (both scripts, same behaviour)

`build.(sh|ps1) [--engine docker|podman] [--rebuild] [--] <pipeline args>`

1. Pick engine: `--engine` › `DSPICO_ENGINE` › `docker` › `podman`; none found → clear error with
   install links, exit 2.
2. Build image `dspico-compiler:<version>`: always built; the layer cache keeps it fast (Ruling 7);
   `--rebuild` adds `--no-cache`.
3. Run with `-v inputs:/inputs:ro`, `-v outputs:/outputs`, `-v dspico-cache:/cache`, args passed
   through. User mapping: Docker on Linux → `--user $(id -u):$(id -g)`; Podman rootless →
   `--userns=keep-id`; Docker Desktop (macOS/Windows) → none needed. `HOME` inside points to a
   writable dir so .NET/git work as any UID.
4. Exit code of the container is the exit code of the launcher.

### Pipeline

Order and data flow are unchanged from today (DLDI → bootloader + DLDI patch → DSRomEncryptor +
encrypt → wrfuxxed (opt) → firmware → loader → launcher → SD card), with ntrboot folded into the
firmware step. Each step receives the context, returns the artifacts it produced, and raises
`BuildError` (exit 1, message naming the missing thing) instead of `error_exit`.

- **Inputs** (`verify-inputs` runs alone or as the first step): table of known inputs with size and
  SHA-1, all from today's README: `biosnds7.rom` (16 KiB), `biosdsi7.rom` (64 KiB), `ntrBlowfish.bin`
  (4256 B), `twlBlowfish.bin` (4096 B), `dsimode.nds` (WRFU v0.60), `boot9strap_ntr.firm`,
  `default.gcd`. Size is checked only where it is fixed (the four Blowfish/BIOS files). Wrong size → error. Right size, unknown SHA-1 →
  loud warning recorded in `BUILD_INFO.json` (README says non-matching dumps may still work). NTR
  Blowfish (`biosnds7.rom` or `ntrBlowfish.bin`) missing → error; TWL missing → warning.
- **Options**: see *Decided with the user* §1.
- **Firmware ROM slots** (edo's fork): `roms/default.nds` = the encrypted bootloader built earlier
  (as today); `roms/ntrboot.nds` = firm-to-nds output of `boot9strap_ntr.firm`; `roms/ntrbootdsi.nds`
  = `default.gcd`. DSi-only ntrboot (gcd without firm) goes to `roms/ntrboot.nds`, which the fork
  then serves on both consoles — never `ntrbootdsi.nds` alone (FATAL_ERROR in the fork's CMake). The
  fork's CMake only checks file presence (read on 2026-12-09). *Builder-check call.*
- **Where user-derived bytes live**: the firmware checkout with `roms/*.nds` and the converted
  `ntrboot.nds` live in a per-run work dir inside the container (`/work`, not the cache volume, not
  an image layer) and are deleted at the end; only the `.uf2` reaches `outputs/`. Log lines name
  these files and their SHA-1, never their contents. *Builder-check call.*
- **WRFUxxed in the firmware**: enabling `DSPICO_ENABLE_WRFUXXED` in `CMakeLists.txt` is an edit that
  must match exactly once, or the build fails (today's `sed … || true` silently does nothing if the
  line moves).
- **SD card** assembly ends with an invariant check: `_picoboot.nds`, `_pico/picoLoader7.bin`,
  `_pico/picoLoader9.bin` present at the paths the boot chain reads.

### Image

- `debian:bookworm-slim` pinned by digest; apt packages as today minus `sudo`.
- wonderful bootstrap per `TARGETARCH`; `wf-pacman` installs as today; the installed package versions
  are written to `/etc/dspico-toolchain.txt` and copied into `BUILD_INFO.json`.
- .NET 9 SDK from Microsoft's official per-arch tarball with its published SHA-512 checked (today's
  Dockerfile installs the Debian 13 feed on a Debian 12 base).
- `test` stage adds pinned `pytest`, `pytest-cov`, `mutmut` (dev only, never in the `app` stage).
  Approved (see *Decided with the user* §2).

### Tests and gates

- Unit tests with a fake `Runner`: each step's commands, artifacts and every failure path (missing
  artifact, failed command, wrong input size, unknown SHA-1, lock entry missing, the WRFUxxed
  edit not matching, SD invariant broken, ntrbootdsi without ntrboot handled).
- Integration test inside the real image with stub inputs: runs `verify-inputs` and the steps up to
  the point where real Blowfish data is needed; asserts the guard fires on a missing/wrong input.
- The integration test needs network (real clones); it is marked `network` and runs in CI and on
  request, not in the fast unit gate. *Builder-check call.*
- Launcher tests: a fake `docker`/`podman` on `PATH` records its arguments; assert engine choice,
  mounts, user mapping and exit-code propagation, for `build.sh` (sh/dash) and `build.ps1` (pwsh).
- Gates: ShellCheck on `build.sh`, PSScriptAnalyzer on `build.ps1`, ruff + mypy on the package,
  coverage ≥ 80 %, mutation ≥ 60 %, all run via `./build.sh test` in the container. Heavy runs
  (mutation, full image build) inside the user's memory cgroup.
- CI: the same test stage, plus image build for amd64 and arm64 (`ubuntu-24.04-arm` runner).

### Docs and repo hygiene

- `AGENTS.md` rewritten for the new stack following `claude-md`'s template (≤ 32 KiB, *Rules by
  topic*, detail in `docs/agents/`), plus `docs/FINDINGS.md` and `docs/FACTS.md`.
- README: per-OS quick start (Linux/macOS/Windows, Docker/Podman), inputs table with SHA-1s, new
  ntrboot section (one firmware, which file goes where).
- Remove `build_resources.sh` and `compile_resources.sh` once the new path is tested.
- README currently points at `verify_blowfish.sh`, `extract_blowfish.sh`, `find_blowfish.sh` which
  do not exist; the rewrite drops them (`verify-inputs` replaces the first).
- Delete (not move) the untracked leftovers before the first commit; the new `tests/` replaces the
  old one (`dspico/`, `tests/` (pycache only), `mutants/`, `.venv`,
  `*.egg-info`, `.hypothesis`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`) — approved by the user.

## Verification — what is claimed and what is handed over

Agent can verify: tests and gates green in the container; image builds from scratch (no cache) on
amd64 and, via CI, arm64; Docker **and** Podman runs on Linux reach the steps that need no
copyrighted data; every guard seen firing on stub inputs. Agent cannot verify: Windows/macOS hosts
(CI covers the launcher logic only), and anything about booting. Handed to the user as a checklist
in the PR: full run with real inputs on their machine, flash the `.uf2`, retail cart play, DS boot
to launcher, 3DS ntrboot and DSi ntrboot detection.

## Decided with the user (2026-12-09)

1. **Optional features are automatic** when their input files are present; `--ntrboot` /
   `--wrfuxxed` mean "required": missing input → build fails. A partial set warns (log +
   `BUILD_INFO.json`) and builds what it can (e.g. only `default.gcd` → served on DSi and 3DS).
   `ENABLE_NTRBOOT=1` / `ENABLE_WRFUXXED=1` map to those flags for one release.
2. **Test-only packages approved**: pinned `pytest`, `pytest-cov`, `mutmut`, `ruff`, `mypy` in the
   `test` stage; `mcr.microsoft.com/powershell` (pinned by digest) to test `build.ps1` on Linux.
3. **New source approved**: `edo9300/dspico-firmware` replaces `LNH-team/dspico-firmware`.

## Left to the builder

Module boundaries inside `dspico_build/`, test fixture shapes, exact CLI help text, how the clone
cache stores repos, CI job layout.
