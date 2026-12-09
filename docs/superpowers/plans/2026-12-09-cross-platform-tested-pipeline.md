# Cross-platform, tested DSpico pipeline — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Linux-only bash pipeline with a tested, stdlib-only Python pipeline that runs inside a multi-arch image, launched by thin `build.sh` / `build.ps1` scripts on any OS with Docker or Podman.

**Architecture:** All logic lives in the `dspico_build` package inside the image; every side effect goes through one `Runner` seam so steps are unit-tested with a fake. Upstream repos are pinned in `components.lock.json`; output is built in a staging dir and swapped in atomically. The host only runs a launcher that picks an engine and mounts `inputs/`, `outputs/` and a cache volume.

**Tech Stack:** Python 3.11 (Debian bookworm, stdlib only at runtime) · pytest 9.2.0, pytest-cov 7.1.0, mutmut 3.10.0, ruff 0.17.6, mypy 2.4.1 (test stage only) · POSIX sh + PowerShell 5.1/7 · Docker/Podman, buildx multi-arch · wonderful/BlocksDS, .NET SDK 9.0.321, ARM GCC + Pico SDK.

**Spec:** `docs/superpowers/specs/2026-12-09-cross-platform-tested-pipeline-design.md`

## Global Constraints

- Host needs only Docker or Podman. Nothing in the launchers may call python, git, make or dotnet on the host.
- Runtime package (`dspico_build`) imports the standard library only. Test tools exist only in the `test` stage.
- No copyrighted bytes in git, image layers, logs, fixtures or CI artifacts. Fixtures are synthetic (`b"\x00" * size`, made-up bytes). `.dockerignore` excludes `inputs/`, `outputs/`, `.git`, caches.
- Every failure raises `BuildError` → exit code 1 with a message naming the missing/bad thing. Launcher-level failures (no engine) exit 2. Never `|| true`, never a bare `except`.
- Upstream sources, pinned (resolved 2026-12-09):

  | name | url | branch | commit |
  | --- | --- | --- | --- |
  | dldi | https://github.com/LNH-team/dspico-dldi | develop | 8ba45f65690bc40d9279e663e1d89ca806451cc1 |
  | bootloader | https://github.com/LNH-team/dspico-bootloader | develop | 29671d041fe2e497f8c39bae562e98d955afdbc5 |
  | wrfuxxed | https://github.com/LNH-team/dspico-wrfuxxed | develop | 25e7d47f1854f367a902af6a15ed17edb262339f |
  | pico-loader | https://github.com/LNH-team/pico-loader | develop | b9f923e59ddced0528e3bd4e2c4f7e00f69b4d60 |
  | pico-launcher | https://github.com/LNH-team/pico-launcher | develop | dc64a34cabe26a9ac12d5592ada2d729cdfc6328 |
  | encryptor | https://github.com/Gericom/DSRomEncryptor | develop | f44682e79a5657dec62682ef80649506f561f00e |
  | firm-to-nds | https://github.com/amt911/firm-to-nds | main | 375bb03812fcb7613ee94441cef475a95dcf5b4c |
  | firmware | https://github.com/edo9300/dspico-firmware | develop | 3818a427a3932f7345295cf022a2f606a4c40f33 |

- Known inputs (from README): `blowfish/biosnds7.rom` 16384 B `24f67bdea115a2c847c8813a262502ee1607b7df`; `blowfish/biosdsi7.rom` 65536 B `c7c7570bfe51c3c7c5da3b01331b94e7e7cb4f53`; `blowfish/ntrBlowfish.bin` 4256 B `84e467f2485078e401a17a5f231e3fe6e9686648`; `blowfish/twlBlowfish.bin` 4096 B `2dea11191f28c6cc1956dadb8941affd4b2b5102`; `wrfuxxed/dsimode.nds` (no fixed size) `2d65fb7a0c62a4f08954b98c95f42b804fccfd26`; `ntrboot/boot9strap_ntr.firm` (no fixed size) `26bf0b603ec1c72fa648b27c5d547de05d447748`; `ntrboot/default.gcd` (no fixed size) `eca89918bbff86090a43e67f2805d9743e2ac343`. Wrong fixed size → error; unknown SHA-1 → warning.
- Container paths: `/inputs` (ro), `/outputs`, `/cache` (named volume `dspico-cache`), `/work` (per-run, deleted at end). Output root `/outputs/dspico`, staging `/outputs/.dspico-staging-<run-id>`.
- Feature rule (user, 2026-12-09): ntrboot/wrfuxxed auto-enable when inputs present; `--ntrboot`/`--wrfuxxed` = required (missing → error); `ENABLE_NTRBOOT=1`/`ENABLE_WRFUXXED=1` = those flags; partial ntrboot set warns and builds what it can.
- Heavy jobs on the user's machine (image builds, mutation runs) go inside `systemd-run --user --scope --quiet -p MemoryHigh=5G -p MemoryMax=6G -p MemorySwapMax=0 -- …`. Rootless Podman has no daemon, so the scope reaches the build.
- Commits in English, Conventional Commits, ending with the attribution lines. ShellCheck clean.

**Shorthand used below.** Build the test image once per dependency change:
`podman build --target test -t dspico-test .` — then run tests against the live tree with
`T="podman run --rm -v $PWD:/src:ro,Z -w /src -e COVERAGE_FILE=/tmp/.coverage dspico-test"` and
`$T python3 -m pytest …`. (On this machine `docker` is the podman-docker shim; either works.)

## Review Focus

1. **`docker` that is really Podman** (podman-docker shim, as on the user's machine): launcher must detect it (`docker --version` contains `podman`) and use `--userns=keep-id`, not `--user`. Test in Task 12.
2. **Paths with spaces / Windows drive letters** for `inputs/`/`outputs/` (e.g. `C:\Users\Ana María\dspico`): mounts must be quoted and work. Tests in Tasks 12 and 13.
3. **Inputs dir exists but files have wrong case or extension** (`BIOSNDS7.ROM`, `boot9strap_ntr.firm.zip`): a user expects to be told. `verify-inputs` lists unrecognised files under each known subdir as warnings. Test in Task 4.
4. **Interrupted/failed run after a previous good one**: old `outputs/dspico` must survive and the staging dir must be removed. Test in Task 5.
5. **Upstream produces several `picoLoader9*.bin` or none named exactly**: pick by exact name `picoLoader9.bin`, else exactly one glob match, else error listing the candidates — never "first one wins". Test in Task 9.

---

### Task 1: Clean slate, package skeleton and test image

**Files:**
- Delete (untracked): `dspico/`, `tests/`, `mutants/`, `.venv/`, `dspico_resources_compiler.egg-info/`, `.hypothesis/`, `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/`
- Create: `pyproject.toml` (tool config only: pytest, coverage, ruff, mypy, mutmut — no runtime deps), `requirements-test.txt`, `dspico_build/__init__.py`, `tests/test_package.py`, `tests/__init__.py`
- Modify: `Dockerfile` (add `base` and `test` stages at the top; leave the existing toolchain stages below until Task 10), `.dockerignore`, `.gitignore`

**Interfaces:**
- Produces: `dspico_build.__version__: str = "2.0.0"`; image target `test` whose default `CMD` is `python3 -m pytest`.

- [ ] **Step 1:** Delete the untracked leftovers listed above (`git status --short` afterwards shows none of them).
- [ ] **Step 2: Write the failing test** `tests/test_package.py::test_version_is_semver` — `assert re.fullmatch(r"\d+\.\d+\.\d+", dspico_build.__version__)`; and `test_runtime_imports_stdlib_only` — walk `dspico_build/**/*.py` with `ast`, collect top-level imported module names, assert each is in `sys.stdlib_module_names` or starts with `dspico_build`.
- [ ] **Step 3:** Add Dockerfile stages: `FROM debian:bookworm-slim@sha256:<digest> AS base` (digest from `podman pull docker.io/library/debian:bookworm-slim && podman image inspect --format '{{.Digest}}' debian:bookworm-slim`), install `python3 python3-venv ca-certificates git`; `FROM base AS test`: venv at `/opt/venv`, `pip install --no-cache-dir -r requirements-test.txt` (exact `==` pins from Tech Stack), `PATH=/opt/venv/bin:$PATH`, `COPY . /src`, `WORKDIR /src`, `CMD ["python3","-m","pytest"]`. `pyproject.toml`: `[tool.pytest.ini_options] addopts = "-p no:cacheprovider --strict-markers"`, marker `network`, `-m "not network"` by default; coverage `fail_under = 80`, source `dspico_build`. `.dockerignore`: `inputs`, `outputs`, `.git`, `**/__pycache__`, `.venv`, `mutants`, `graphify-out`.
- [ ] **Step 4:** Build and run: `podman build --target test -t dspico-test . && $T python3 -m pytest -q` → FAIL (no package), then create `dspico_build/__init__.py` with `__version__ = "2.0.0"` → `2 passed`.
- [ ] **Step 5: Commit** `chore: package skeleton and containerised test stage`.

### Task 2: Errors and the Runner seam

**Files:** Create `dspico_build/errors.py`, `dspico_build/runner.py`, `tests/fakes.py`, `tests/test_runner.py`

**Interfaces:**
- Produces:
  - `class BuildError(Exception)`.
  - `@dataclass(frozen=True) class CommandResult: returncode: int; stdout: str`
  - `class Runner(Protocol): def run(self, cmd: Sequence[str], *, cwd: Path | None = None, env: Mapping[str, str] | None = None, check: bool = True) -> CommandResult`
  - `class SubprocessRunner` — streams output to the log while capturing stdout; with `check=True`, non-zero → `BuildError(f"command failed ({rc}): {shlex.join(cmd)}")`.
  - `tests/fakes.py: class FakeRunner` — records `calls: list[tuple[tuple[str, ...], Path | None]]`; `on(prefix: Sequence[str], *, returncode=0, stdout="", effect: Callable[[Path | None], None] | None = None)` registers a scripted response (effect lets a test create the artifact a real build would write); unregistered commands succeed with empty stdout; honours `check`.

- [ ] **Step 1: Tests:** `test_subprocess_runner_returns_stdout` (`["python3","-c","print('hi')"]` → `stdout == "hi\n"`); `test_subprocess_runner_raises_with_command_in_message` (`["python3","-c","import sys; sys.exit(3)"]` → `BuildError` whose message contains `"(3)"` and `"sys.exit(3)"`); `test_check_false_returns_code` (returncode 3, no raise); `test_fake_runner_records_and_runs_effect`.
- [ ] **Step 2:** Run `$T python3 -m pytest tests/test_runner.py -q` → FAIL (import error).
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run → all pass.
- [ ] **Step 5: Commit** `feat(runner): subprocess seam and BuildError`.

### Task 3: Component lock

**Files:** Create `components.lock.json`, `dspico_build/lock.py`, `tests/test_lock.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Component: name: str; url: str; branch: str; commit: str`
  - `def load_lock(path: Path) -> dict[str, Component]` — JSON `{"version": 1, "components": [{name,url,branch,commit}, …]}`; errors (`BuildError`) on: unknown version, duplicate name, commit not 40 lowercase hex, missing field, URL not `https://`.
  - `REQUIRED_COMPONENTS: frozenset[str]` = the eight names in Global Constraints; `load_lock` errors if one is missing.
  - `def update_lock(path: Path, runner: Runner) -> list[str]` — for each component runs `git ls-remote <url> refs/heads/<branch>`, writes new SHAs, returns human-readable diff lines `"<name>: <old7> -> <new7>"`; empty ls-remote output → `BuildError` naming the repo and branch.

- [ ] **Step 1: Tests:** `test_load_lock_reads_committed_file` (the real `components.lock.json` loads; `firmware.url == "https://github.com/edo9300/dspico-firmware"` and commit `3818a427a3932f7345295cf022a2f606a4c40f33`); one test per error case above (`tmp_path` JSON), each asserting the message names the offending component; `test_update_lock_reports_changes` (FakeRunner returns `"<sha>\trefs/heads/develop\n"`); `test_update_lock_missing_branch_errors`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Write `components.lock.json` with the table values and implement. **Step 4:** Run → pass.
- [ ] **Step 5: Commit** `feat(lock): pin upstream components (firmware from edo9300 fork)`.

### Task 4: Input verification and feature selection

**Files:** Create `dspico_build/inputs.py`, `tests/test_inputs.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class KnownInput: relpath: str; size: int | None; sha1: str`; `KNOWN_INPUTS: tuple[KnownInput, ...]` (values in Global Constraints).
  - `@dataclass class InputReport: present: dict[str, str]  # relpath -> sha1`; `warnings: list[str]`; `errors: list[str]`
  - `def verify_inputs(root: Path) -> InputReport` — size mismatch on a fixed-size input → error; unknown SHA-1 → warning `"<relpath>: SHA-1 <x> does not match the known dump <y>; it may still work"`; NTR Blowfish (neither `biosnds7.rom` nor `ntrBlowfish.bin`) → error; TWL missing → warning; files in `blowfish/`, `wrfuxxed/`, `ntrboot/` that are not known (ignoring `.gitkeep`) → warning `"unrecognised file <relpath> (expected one of …)"`.
  - `@dataclass(frozen=True) class Features: wrfuxxed: bool; ntrboot_3ds: bool; ntrboot_dsi: bool; notes: tuple[str, ...]`
  - `def select_features(root: Path, *, require_wrfuxxed: bool, require_ntrboot: bool) -> Features` — auto-enable from presence; required + absent → `BuildError`; only `default.gcd` → `ntrboot_3ds=False, ntrboot_dsi=True` with note `"only default.gcd present: served on DSi and 3DS"`.
  - `def flags_from_env(env: Mapping[str, str]) -> tuple[bool, bool]` → `(require_wrfuxxed, require_ntrboot)` from `ENABLE_WRFUXXED`/`ENABLE_NTRBOOT == "1"`.

- [ ] **Step 1: Tests** (synthetic bytes only): `test_matching_size_unknown_hash_warns`; `test_wrong_size_errors` (`biosnds7.rom` of 100 bytes); `test_missing_ntr_blowfish_errors`; `test_ntrblowfish_bin_satisfies_ntr`; `test_missing_twl_warns`; `test_unrecognised_file_warns` (`blowfish/BIOSNDS7.ROM`, `ntrboot/boot9strap_ntr.firm.zip`); `test_gitkeep_ignored`; `test_known_hash_no_warning` (monkeypatch `KNOWN_INPUTS` to a fixture whose sha1 is that of `b"abc"`); feature tests: auto on/off for each, required+absent errors naming the missing file, gcd-only case, `flags_from_env`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (`hashlib.sha1`, read in chunks). **Step 4:** Run → pass.
- [ ] **Step 5: Commit** `feat(inputs): verify inputs by size and SHA-1, auto-select features`.

### Task 5: Build context, staging and BUILD_INFO

**Files:** Create `dspico_build/context.py`, `dspico_build/outputs.py`, `tests/test_outputs.py`

**Interfaces:**
- Produces:
  - `@dataclass class BuildContext: inputs: Path; stage: Path; work: Path; cache: Path; lock: dict[str, Component]; features: Features; runner: Runner; artifacts: dict[str, Path] = field(default_factory=dict); info: dict[str, object] = field(default_factory=dict)` — steps read earlier artifacts by key (`"dldi"`, `"bootloader_nds"`, `"encrypted_nds"`, `"wrfuxxed_bin"`, `"firmware_uf2"`, …) via `def need(self, key: str) -> Path` that raises `BuildError(f"artifact '{key}' missing — did its step run?")`.
  - `@contextmanager def staged_output(out_root: Path, run_id: str) -> Iterator[Path]` — creates `out_root.parent / f".dspico-staging-{run_id}"`; on normal exit renames old `out_root` to `.dspico-old-{run_id}`, renames staging to `out_root`, deletes old; on exception deletes staging and leaves `out_root` untouched, re-raises.
  - `def write_build_info(stage: Path, ctx: BuildContext, report: InputReport, toolchain: str) -> Path` → `stage/"BUILD_INFO.json"` with keys `version`, `components` (name → url/branch/commit), `features` (+notes), `inputs` (relpath → sha1), `warnings`, `toolchain`.

- [ ] **Step 1: Tests:** `test_need_missing_artifact_names_key`; `test_staged_output_swaps_on_success` (old file gone, new file present, no `.dspico-*` dirs left); `test_staged_output_keeps_old_on_failure` (raise inside → old `out_root` content intact, staging removed — Review Focus 4); `test_build_info_has_commits_and_input_hashes` (exact values from a hand-built ctx).
- [ ] **Step 2–4:** Run → FAIL, implement, run → pass.
- [ ] **Step 5: Commit** `feat(outputs): staged atomic output and BUILD_INFO.json`.

### Task 6: Pinned sources with cache

**Files:** Create `dspico_build/sources.py`, `tests/test_sources.py`

**Interfaces:**
- Consumes: `Component`, `Runner`.
- Produces: `def checkout(component: Component, cache: Path, work: Path, runner: Runner, *, submodules: bool = False) -> Path`
  - Mirror at `cache / f"{component.name}.git"`: `git clone --bare` if absent; then `git -C <mirror> fetch origin <commit>`; if that fails (`check=False`, rc≠0) → `git -C <mirror> fetch origin '+refs/heads/*:refs/heads/*'`; then `git -C <mirror> cat-file -e <commit>^{commit}` rc≠0 → `BuildError("<name>: pinned commit <commit> not found upstream (<url>) — run update-lock")`.
  - Worktree at `work / component.name`: `git clone --no-checkout <mirror> <dir>`, `git -C <dir> checkout --detach <commit>`, `git -C <dir> rev-parse HEAD` must equal `commit` else `BuildError`; `submodules=True` → `git -C <dir> submodule update --init --recursive`.

- [ ] **Step 1: Tests** with a real local git repo built in `tmp_path` (git exists in the image; use `SubprocessRunner`, `url=file://…` — monkeypatch the `https://` check by constructing `Component` directly): `test_checkout_pinned_commit` (repo with two commits, pin the first, worktree file content equals first commit's); `test_second_checkout_reuses_mirror` (mirror mtime/inode unchanged, FakeRunner variant asserts no second `clone --bare`); `test_missing_commit_errors_with_update_lock_hint`; FakeRunner test `test_fetch_by_sha_falls_back_to_full_fetch`.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(sources): pinned checkouts from a mirror cache`.

### Task 7: Steps — DLDI, bootloader, encryptor

**Files:** Create `dspico_build/steps/__init__.py`, `dspico_build/steps/common.py`, `dspico_build/steps/dldi.py`, `dspico_build/steps/bootloader.py`, `dspico_build/steps/encrypt.py`, `tests/steps/test_dldi_bootloader_encrypt.py`

**Interfaces:**
- Produces:
  - `common.py`: `def make(ctx: BuildContext, repo: Path, *args: str) -> None` (runs `male` if `shutil.which("male")` else `make -j<os.cpu_count()>`, cwd repo); `def find_one(root: Path, pattern: str, *, max_depth: int = 2) -> Path` (exactly one match else `BuildError` listing candidates or saying none); `def dldi_patch(ctx, target: Path) -> None` (runs `$DLDITOOL <ctx.need("dldi")> <target>`; `DLDITOOL` env default `/opt/wonderful/thirdparty/blocksds/core/tools/dlditool/dlditool`; not executable → `BuildError`).
  - Each step: `def run(ctx: BuildContext) -> None`, copies its outputs into `ctx.stage/<component>/` and sets artifacts: dldi → `"dldi"` (`*.dldi`); bootloader → `"bootloader_nds"` (`BOOTLOADER.nds`, DLDI-patched, submodules); encrypt → builds `dotnet build -c Release`, copies Blowfish inputs present (`biosnds7.rom`, `biosdsi7.rom`, `ntrBlowfish.bin`, `twlBlowfish.bin`) into the bin dir, pads ROMs < 32768 B to 32768 in `ctx.work` (copy, never in place), runs `dotnet <bin>/DSRomEncryptor.dll <in> <out>`, sets `"encryptor_dll"` and `"encrypted_nds"` (`default.nds`).
  - `encrypt.py`: `def encrypt_rom(ctx: BuildContext, rom: Path, out: Path) -> Path` (reused by nothing else yet — keep in the step module).

- [ ] **Step 1: Tests** (FakeRunner effects create the files a real build writes): `test_dldi_artifact_copied_and_registered`; `test_dldi_no_artifact_errors`; `test_bootloader_patched_with_dldi` (asserts the dlditool call args); `test_bootloader_without_dldi_errors` (`need` message); `test_find_one_multiple_matches_lists_candidates`; `test_encrypt_pads_small_rom_in_work_not_in_place` (input 1000 B unchanged; padded copy 32768 B); `test_encrypt_copies_only_present_blowfish`; `test_encrypt_no_output_errors`.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(steps): dldi, bootloader and encryption steps`.

### Task 8: Steps — WRFUxxed and firmware (edo fork, ntrboot slots)

**Files:** Create `dspico_build/steps/wrfuxxed.py`, `dspico_build/steps/firmware.py`, `tests/steps/test_firmware.py`

**Interfaces:**
- Consumes: `ctx.need("encrypted_nds")`, `ctx.need("dldi")`, `ctx.features`.
- Produces:
  - wrfuxxed: skipped (logged) unless `features.wrfuxxed`; builds, `find_one(repo, "uartBufv060.bin")`, DLDI-patch, artifact `"wrfuxxed_bin"`.
  - `def enable_wrfuxxed_macro(cmakelists: Path) -> None` — regex `^(\s*)#\s*(DSPICO_ENABLE_WRFUXXED)` must match exactly once (multiline); 0 or >1 → `BuildError("CMakeLists.txt: expected one commented DSPICO_ENABLE_WRFUXXED line, found N")`.
  - `def place_roms(ctx: BuildContext, repo: Path) -> dict[str, str]` — `roms/default.nds` ← encrypted bootloader; wrfuxxed: `roms/dsimode.nds` ← `ctx.inputs/"wrfuxxed/dsimode.nds"`, `data/uartBufv060.bin` ← artifact; ntrboot_3ds: run `python3 <firm-to-nds>/firm_to_nds.py <ctx.inputs>/ntrboot/boot9strap_ntr.firm <repo>/roms/ntrboot.nds` (firm-to-nds checked out via `checkout`); ntrboot_dsi: `default.gcd` → `roms/ntrbootdsi.nds` if 3DS also present, else → `roms/ntrboot.nds`. Returns slot → source description for BUILD_INFO. Never writes `ntrbootdsi.nds` without `ntrboot.nds`.
  - firmware: checkout with submodules, `place_roms`, `./compile.sh` (cwd repo), `find_one(repo/"build", "*.uf2")` → `ctx.stage/firmware/DSpico.uf2`, artifact `"firmware_uf2"`. The repo lives under `ctx.work` (deleted at end).

- [ ] **Step 1: Tests:** `test_macro_uncommented_once` (input `"  #DSPICO_ENABLE_WRFUXXED # c\n"` → `"  DSPICO_ENABLE_WRFUXXED # c\n"`); `test_macro_missing_errors`; `test_macro_twice_errors`; `test_place_roms_plain` (only default.nds); `test_place_roms_both_ntrboot` (firm-to-nds command recorded with exact args; gcd at `ntrbootdsi.nds`); `test_place_roms_gcd_only_goes_to_ntrboot_slot`; `test_place_roms_firm_only`; `test_wrfuxxed_skipped_when_feature_off` (no runner calls); `test_firmware_uf2_renamed_and_registered`.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(steps): firmware from edo9300 fork with ntrboot slots`.

### Task 9: Steps — loader, launcher, SD card

**Files:** Create `dspico_build/steps/loader.py`, `dspico_build/steps/launcher.py`, `dspico_build/steps/sd_card.py`, `tests/steps/test_sd_card.py`

**Interfaces:**
- Produces:
  - loader: checkout with submodules, `make`, copies `picoLoader7.bin`, the picoLoader9 binary (exact `picoLoader9.bin`, else exactly one `picoLoader9*.bin`, else `BuildError` listing candidates — Review Focus 5) saved as `picoLoader9.bin`, and `data/aplist.bin`, `data/savelist.bin`, `data/patchlist.bin` (all **required**: pico-loader's README lists them as needed on the SD) into `ctx.stage/pico-loader/`; artifact `"loader_dir"`.
  - launcher: checkout with submodules, `make`, requires `LAUNCHER.nds` and `_pico/`; artifact `"launcher_dir"`.
  - `def assemble(ctx) -> Path` → `ctx.stage/"sd_card"`: `_pico/` ← launcher `_pico/` + the five loader files; `_picoboot.nds` ← `LAUNCHER.nds`.
  - `REQUIRED_SD_PATHS = ("_picoboot.nds", "_pico/picoLoader7.bin", "_pico/picoLoader9.bin", "_pico/aplist.bin", "_pico/savelist.bin", "_pico/patchlist.bin")`; `def check_sd(sd: Path) -> None` raises listing every missing path.

- [ ] **Step 1: Tests:** `test_loader_prefers_exact_picoloader9`; `test_loader_single_variant_renamed`; `test_loader_two_variants_errors`; `test_loader_missing_aplist_errors`; `test_assemble_layout` (exact set of relative paths under `sd_card`); `test_check_sd_lists_all_missing`.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(steps): loader, launcher and SD card with layout invariant`.

### Task 10: CLI and pipeline orchestration

**Files:** Create `dspico_build/cli.py`, `dspico_build/__main__.py`, `dspico_build/pipeline.py`, `tests/test_cli.py`, `tests/test_pipeline.py`

**Interfaces:**
- Produces:
  - `pipeline.STEPS: tuple[tuple[str, Callable[[BuildContext], None]], ...]` in order: dldi, bootloader, encrypt, wrfuxxed, firmware, loader, launcher, sd_card. `def run_build(ctx, *, out_root: Path, report: InputReport, toolchain: str) -> None` — wraps everything in `staged_output`, logs `[i/N] name`, writes BUILD_INFO, deletes `ctx.work` in `finally`.
  - `cli.main(argv: Sequence[str] | None = None, env: Mapping[str,str] | None = None) -> int` with subcommands `build [--wrfuxxed] [--ntrboot]` (default when none), `verify-inputs`, `update-lock`, `clean` (empties `/cache`). Paths overridable by `--inputs/--outputs/--cache/--work/--lock` (defaults the container paths). `BuildError` → prints `ERROR: <msg>` to stderr, returns 1. `verify-inputs` prints a table and returns 1 if any error. Toolchain string read from `/etc/dspico-toolchain.txt` if present else `"unknown"`.

- [ ] **Step 1: Tests:** `test_steps_order`; `test_failing_step_keeps_previous_output_and_removes_work` (monkeypatched step raises); `test_build_info_written_on_success` (all steps monkeypatched to no-ops that register artifacts); `test_cli_verify_inputs_exit_codes` (0 with warnings, 1 with an error); `test_cli_env_flags_map_to_required`; `test_cli_build_error_exit_1_and_message`; `test_cli_update_lock_prints_diff`.
- [ ] **Step 2–4:** FAIL → implement → pass. Coverage: `$T python3 -m pytest --cov --cov-report=term-missing` ≥ 80 % total (the 90 % per-file floor is enforced by `scripts/gate.sh unit` in Task 14).
- [ ] **Step 5: Commit** `feat(cli): build, verify-inputs, update-lock and clean commands`.

### Task 11: Multi-arch runtime image

**Files:** Modify `Dockerfile`; Create `tests/test_dockerfile.py`

**Interfaces:**
- Produces: stages `base` → `toolchain` → `app` (default target, last stage) and `test` (from `base`). `app` has `ENTRYPOINT ["python3","-m","dspico_build"]`, `PYTHONPATH=/opt/dspico`, package copied to `/opt/dspico/dspico_build`, `components.lock.json` to `/opt/dspico/`, `HOME=/tmp/home` (created `1777`), `DOTNET_CLI_TELEMETRY_OPTOUT=1`, `/etc/dspico-toolchain.txt` (output of `wf-pacman -Q` + `dotnet --version` + `arm-none-eabi-gcc --version | head -1`).
- toolchain: apt `cmake gcc-arm-none-eabi libnewlib-arm-none-eabi libstdc++-arm-none-eabi-newlib build-essential curl` (no `sudo`); `ARG TARGETARCH`; map `amd64→x86_64`, `arm64→aarch64` for `wf-bootstrap-<arch>.tar.gz`; same `wf-pacman` sequence as today (wf-tools, enable blocksds, `blocksds-toolchain toolchain-llvm-teak-llvm`) as a `builder` user that owns `/opt/wonderful`, then `chmod -R a+rX /opt/wonderful`; .NET 9.0.321 tarball per arch with `sha512sum -c` against the hashes in Global Constraints notes below, extracted to `/usr/share/dotnet`, linked to `/usr/local/bin/dotnet`.
  - x64 sha512 `612bae8e90be6e69b65b904647b88a28d0d8c4d79ed4b208d9fdfa61ab34be57e6fd018ab46c3897dc08aad203380130e6af3e748f742a09aa11f8f189cab7e8`
  - arm64 sha512 `5b47e5f85c5841d1d189a264e133860d74307f48537232a03ac3bd39d2ba41413a87bf27d7a74579e175d7456932c0841718103d69e1ebcf6539cf463c0f14ef`

- [ ] **Step 1: Tests** (static, run in test stage): `test_dockerfile_has_no_sudo`; `test_base_pinned_by_digest`; `test_last_stage_is_app`; `test_dotnet_hashes_match_constraints`.
- [ ] **Step 2–4:** FAIL → rewrite Dockerfile → pass. Then `systemd-run … -- podman build --no-cache -t dspico-compiler:2.0.0 .` succeeds; `podman run --rm dspico-compiler:2.0.0 --help` prints usage; `podman run --rm --entrypoint sh dspico-compiler:2.0.0 -c 'dotnet --version; male --help >/dev/null || make --version; test -x "$DLDITOOL"'` exits 0. Record build time and image size in `docs/FACTS.md` (Task 15).
- [ ] **Step 5: Commit** `build(docker): multi-arch image with pinned .NET and Python entrypoint`.

### Task 12: `build.sh` launcher

**Files:** Create `build.sh`, `tests/launchers/fake-engine` (sh script that appends `$0 $*` to `$FAKE_LOG`, answers `--version` from `$FAKE_VERSION`, `image inspect` from `$FAKE_HAS_IMAGE`, exits `$FAKE_RC`), `tests/launchers/test_build_sh.py`

**Interfaces:**
- Produces: `build.sh [--engine docker|podman] [--rebuild] [--] [pipeline args…]`; special first arg `test` → builds `--target test` image and runs it (passing the rest to pytest). Env: `DSPICO_ENGINE`, `DSPICO_INPUTS` (default `./inputs`), `DSPICO_OUTPUTS` (default `./outputs`), `ENABLE_WRFUXXED`, `ENABLE_NTRBOOT` passed with `-e`. Image tag `dspico-compiler:2.0.0` (read from `dspico_build/__init__.py` with `sed`). Engine detection: flag › env › `docker` › `podman`; `docker --version` containing `podman` ⇒ treat as podman. Linux + docker ⇒ `--user "$(id -u):$(id -g)"`; podman ⇒ `--userns=keep-id`; macOS/WSL docker desktop (`uname` ≠ Linux or `docker info` OS ≠ Linux host) ⇒ no user flag. Mounts: `-v "<abs inputs>:/inputs:ro"`, `-v "<abs outputs>:/outputs"`, `-v dspico-cache:/cache`; `:Z` suffix for podman on SELinux (`/sys/fs/selinux` present). Creates outputs dir. No engine ⇒ message with install links, exit 2. Container exit code propagated.

- [ ] **Step 1: Tests** (pytest runs `sh build.sh` with `PATH` = fake dir first; also under `dash` if present): `test_no_engine_exits_2`; `test_prefers_docker`; `test_docker_shim_that_is_podman_uses_keep_id` (Review Focus 1); `test_engine_flag_overrides`; `test_builds_image_when_missing`; `test_rebuild_flag`; `test_mounts_quoted_with_spaces` (inputs dir `"my inputs"` — Review Focus 2); `test_env_flags_forwarded`; `test_exit_code_propagated` (`FAKE_RC=7` → 7); `test_args_passed_through` (`-- verify-inputs`). ShellCheck: add `test_shellcheck_clean` that runs `shellcheck build.sh` (add `shellcheck` to the test stage's apt list).
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(launcher): POSIX build.sh for Linux, macOS and WSL`.

### Task 13: `build.ps1` launcher

**Files:** Create `build.ps1`, `tests/launchers/test_build_ps1.ps1`, `tests/launchers/run_pwsh.sh` (reuses the sh `fake-engine` from Task 12 as `docker`/`podman` on `PATH` inside the pwsh container); PSScriptAnalyzer installed in that container at a pinned `-RequiredVersion` (latest at implementation time, recorded in `run_pwsh.sh`).

**Interfaces:**
- Produces: `build.ps1 [-Engine docker|podman] [-Rebuild] [args…]`, same contract as Task 12 (Windows: no user flag; Linux pwsh: same user rules as build.sh so the test can assert them). Paths via `Resolve-Path`/`[IO.Path]::GetFullPath`, passed as single arguments (no string concatenation into a command line) so `C:\Users\Ana María\…` survives. Compatible with Windows PowerShell 5.1 (no `??`, no ternary, no `-Parallel`).
- Test runner: tests are a plain PowerShell script `tests/launchers/test_build_ps1.ps1` (no Pester: each case is a function that throws on failure; the script prints `PASS/FAIL <name>` and exits non-zero on any failure). `tests/launchers/run_pwsh.sh` (host-side) runs `<engine> run --rm -v "$PWD":/src:ro,Z -w /src mcr.microsoft.com/powershell@sha256:<digest> pwsh -File tests/launchers/test_build_ps1.ps1` (digest pinned at implementation time via `podman pull … && podman image inspect --format '{{.Digest}}'`). Invoked by `scripts/gate.sh pwsh` (Task 14) and CI.

- [ ] **Step 1: Tests:** mirror Task 12's list (no-engine exit 2, preference, shim detection, flag override, image build, rebuild, spaces in path, env forwarding, exit code, passthrough) plus `test_ps51_syntax` (no `??`/`?:` tokens via a regex scan) and PSScriptAnalyzer `Invoke-ScriptAnalyzer -Severity Warning,Error` returns nothing.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(launcher): build.ps1 for Windows`.

### Task 14: Integration run, sabotage, gates and CI

**Files:** Create `tests/integration/test_image.py`, `scripts/gate.sh`, `.github/workflows/ci.yml` (replace), modify `pyproject.toml` (mutmut config)

**Interfaces:**
- `tests/integration/run.sh` (POSIX sh, runs on the host; drives the real `build.sh` against the built `app` image, so it also exercises the launcher end to end; each case prints `PASS <name>`/`FAIL <name>` and the script exits non-zero on any FAIL; invoked by `scripts/gate.sh integration`): stub inputs in a `mktemp -d` dir (`blowfish/biosnds7.rom` = 16384 zero bytes, `biosdsi7.rom` = 65536 zero bytes): `test_verify_inputs_warns_on_stub_hashes` (exit 0, both warnings); `test_wrong_size_bios_fails_loudly` (100-byte file → exit 1, message names the file); `test_required_ntrboot_without_inputs_fails` (`--ntrboot` → exit 1); `test_build_reaches_encryption_with_stubs` (exit ≠ 0 is allowed only at the encrypt step or later: log contains `[3/8] encrypt` and DLDI + bootloader artifacts were produced; previous `outputs/dspico` sentinel file untouched).
- `scripts/gate.sh` (host-side POSIX sh; builds the test image and runs each gate inside it, except `integration`, which runs `tests/integration/run.sh` on the host) subcommands: `unit` (ruff, mypy --strict on `dspico_build`, pytest with coverage 80 % + the 90 % per-file floor for `inputs.py lock.py outputs.py steps/sd_card.py` parsed from `coverage json`), `mutation` (`mutmut run` over `dspico_build/{inputs,lock,outputs,sources}.py` + `steps/`, then fail if score < 60 %), `integration`, `pwsh` (runs `tests/launchers/run_pwsh.sh`), `all`. `mutation` and `integration` wrapped in the memory cgroup by the caller.
- CI jobs: `unit` (build test stage, `gate.sh unit`), `launchers` (`build.sh` tests + pwsh tests on ubuntu runner, `build.ps1` smoke on `windows-latest` with a fake `docker.cmd`), `image` matrix `ubuntu-latest` (amd64) / `ubuntu-24.04-arm` (arm64) building `app` and running `--help`, `integration` (amd64, network), `mutation` (main only, advisory → then blocking once baseline ≥ 60 %).

- [ ] **Step 1:** Write the integration tests; run `scripts/gate.sh integration` against the image from Task 11 → pass.
- [ ] **Step 2: Sabotage** each guard once and watch it go red, then restore: (a) comment out the size check in `verify_inputs` → `test_wrong_size_bios_fails_loudly` red; (b) make `check_sd` a no-op → `test_check_sd_lists_all_missing` red; (c) make `staged_output` swap on failure → Task 5 test red; (d) remove the `podman` shim detection from `build.sh` → Task 12 test red. Record the four in the PR body.
- [ ] **Step 3:** `systemd-run --user --scope --quiet -p MemoryHigh=5G -p MemoryMax=6G -p MemorySwapMax=0 -- scripts/gate.sh mutation` → score ≥ 60 %; if below, add tests for surviving mutants (never exclude core files).
- [ ] **Step 4:** Remove `build_resources.sh`, `compile_resources.sh`; `scripts/gate.sh all` green.
- [ ] **Step 5: Commit** `test: integration run, gates and CI for the new pipeline`.

### Task 15: Docs and agent guide

**Files:** Rewrite `README.md`; rewrite `AGENTS.md` (≤ 32 KiB, `wc -c`), keep `CLAUDE.md` as the `@AGENTS.md` shim; create `docs/agents/testing.md`, `docs/agents/real-environment-verification.md` (moved from AGENTS.md), `docs/agents/pr-verification.md`, `docs/FINDINGS.md`, `docs/FACTS.md`, `docs/HARDWARE-CHECKLIST.md`

- README: quick start per OS (Linux/macOS/Windows; Docker or Podman; `./build.sh`, `.\build.ps1`), inputs table with sizes + SHA-1 (Global Constraints), features rule, one-firmware ntrboot explanation (which input → which slot, from Task 8), `verify-inputs`, `update-lock`, `clean`, outputs tree, troubleshooting (podman-docker shim, SELinux `:Z`, Apple Silicon native). Remove references to the non-existent `verify_blowfish.sh`/`extract_blowfish.sh`/`find_blowfish.sh`.
- AGENTS.md from `~/repos/claude-md/docs/starter-kit/AGENTS.template.md` structure: governance kept verbatim; stack/commands/tests replaced with this repo's (Python in-container, gates via `scripts/gate.sh`, TDD for `dspico_build/`, launchers tested with fake engine); legal & data hygiene section (adapted from gran-turismo-decomp: inputs verified by hash, never committed, never in layers/logs/fixtures); Git & GitHub rules unchanged.
- FINDINGS: podman-docker shim on the user's machine; edo CMake FATAL on `ntrbootdsi.nds` alone; firm-to-nds header already carries 3DS ntrboot Blowfish (from PR #8 thread); pico-loader needs `_pico/biosnds7.rom` for DSiWare (not copied by us — user's choice).
- HARDWARE-CHECKLIST: real inputs in place → `./build.sh` → flash `DSpico.uf2` → retail cart boots launcher on DS → DSi/3DS ntrboot detection (if built) → WRFUxxed (if built); each line a checkbox with expected observation.

- [ ] **Step 1:** Write docs; `wc -c AGENTS.md` ≤ 32768; every command in README run once and its output matches what README says (`./build.sh -- verify-inputs` with stub inputs, `./build.sh test`).
- [ ] **Step 2: Commit** `docs: cross-platform usage, agent guide and hardware checklist`.
