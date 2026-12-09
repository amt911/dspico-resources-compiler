# DSpico Resources Compiler — Agent Guide

## Start here

Run `/graphify` before each session. The persistent graph at `graphify-out/graph.json` summarizes architecture, dependencies, and cross-cutting concepts without re-reading the repo each time.

This repo is a **container-based build orchestrator**, not an application. It clones the pinned DSpico components (DLDI driver, bootloader, ROM encryptor, firmware, loader, launcher), compiles them inside a reproducible container and assembles a ready-to-copy SD card layout in `outputs/dspico/`. The logic is a stdlib-only Python package (`dspico_build/`) that runs inside the image; the host only runs two thin launchers, `build.sh` and `build.ps1`, and needs nothing but Docker or Podman.

## Agent compatibility — Codex and Claude Code

This file is `AGENTS.md`: the **one** instruction file for every coding agent in this repo. Codex reads it directly; Claude Code reads `CLAUDE.md`, which only imports this file (`@AGENTS.md`) and holds what applies to Claude alone. **Edit rules here, never in `CLAUDE.md`** — two copies of a rule drift apart on the first edit, and each agent then obeys a different one.

| Concern | Claude Code | Codex |
| --- | --- | --- |
| Instruction file | `CLAUDE.md` → imports `AGENTS.md` | `AGENTS.md` (root down to the working directory) |
| Invoke a skill | `Skill` tool, or `/<skill>` | mention it (`$<skill>`), or let it trigger from its description |
| Skills on disk | `~/.claude/skills` (links into `~/.agents/skills`) | `.agents/skills`, then `~/.agents/skills` |
| superpowers | `superpowers@claude-plugins-official` (`/plugin install`) | `superpowers@openai-curated` (install from `/plugins`; that id is its key in `~/.codex/config.toml`) |
| MCP servers | `claude mcp add -s user <name> -- <cmd>` | `codex mcp add <name> -- <cmd>` (`~/.codex/config.toml`) |
| File size | imports load whole | `project_doc_max_bytes`, **32 KiB by default** — raise it when this file is bigger, or the tail is silently dropped |

- **Install shared skills once, for both agents:** `npx skills add <owner/repo> -g --skill <name>` writes to `~/.agents/skills` and links it for Claude Code, so both run the same version.
- **Names in this file are capabilities, not one agent's syntax.** "Invoke the `X` skill" means the `Skill` tool in Claude Code and a skill mention in Codex. An MCP server named here is used when it is registered for the agent you are running in; its absence never blocks ordinary work.
- **Modes, model caps and Git rules bind both agents.** "lite mode", "normal mode" and "modo desatendido" mean the same in Codex; a cap written as "no model above Sonnet" means "no model above the mid tier" there.
- **Claude-only commands** (`/graphify` and other slash commands that are not skills) are skipped by Codex unless the same capability is installed as a skill in `~/.agents/skills`.

## ⚡ graphify — use every session

```
/graphify            # first run (builds graph from scratch)
/graphify --update   # incremental update (only re-extracts changed files)
/graphify query "<question>"    # architecture questions instead of opening multiple files
/graphify explain "<name>"      # locate a concept or symbol
/graphify path "A" "B"          # dependency path between two modules
```

Outputs in `graphify-out/`: `graph.json` (source of truth), `GRAPH_REPORT.md` (god nodes, communities, surprising connections), `graph.html` (interactive view).

Run `/graphify --update` at end of session if you touched docs or images (code changes rebuild via hook if installed).

## ⚡ superpowers — use whenever applicable

Always prefer **superpowers** skills over ad-hoc approaches. If there's even a small chance a skill applies to the task, invoke it via the `Skill` tool before acting (including before clarifying questions).

- **Process skills first** — `brainstorming` before creative/feature work, `systematic-debugging` before fixing bugs, `test-driven-development` before writing implementation.
- **Then implementation skills** — domain-specific skills guide execution.
- **Verify before claiming done** — `verification-before-completion` / `requesting-code-review` before merging.

User instructions always take precedence over skills; skills override default behavior.

### Mode switch

- **"lite mode"** — fully disables superpowers: no skill is invoked, not even the applicability check, until **"normal mode"** is said.
- **"normal mode"** (default) — standard superpowers behavior, plus: when delegating coding work, dispatch at most 1 agent at a time, and never use a model above Sonnet (no Opus).
- **"modo desatendido"** (unattended mode) — the user is away and delegates autonomy: work without waiting for confirmations and make reasonable decisions yourself instead of asking. In this mode you MAY **`git push` the feature branches you create** and **open PRs via `gh`** on your own, so the work is ready for review when the user returns. The hard limits still hold and are NOT lifted: **never merge anything** (no `git merge`, no fast-forward integration, no `gh pr merge`), **never push to `main`** or any protected/default branch directly, and **never** `git push --force` / `--force-with-lease`. Deliver everything as pushed branches + PRs for the user to merge. Reverts to defaults on **"normal mode"**.

Confirm the switch briefly when it happens.

## Rules by topic — what always binds, and where the detail lives

This file fits in the 32 KiB Codex reads by default (`wc -c AGENTS.md` <= 32768; when it grows, move
detail to `docs/agents/`, never raise the limit). **The lines below bind even if you never open the
document; open it before working on that topic.** A rule is edited in its document, not here and there
at once, except for its one-line summary in this list.

- **Tests** -> [docs/agents/testing.md](docs/agents/testing.md): the gates (`scripts/gate.sh`), the memory
  cgroup convention, TDD, stub inputs only.
- **Real-environment verification** ->
  [docs/agents/real-environment-verification.md](docs/agents/real-environment-verification.md). What no
  green build proves: boot. A stub-key build is non-bootable; the verdict is
  [docs/HARDWARE-CHECKLIST.md](docs/HARDWARE-CHECKLIST.md), run by a human with hardware and real inputs.
- **Agentic PR verification (mandatory)** -> [docs/agents/pr-verification.md](docs/agents/pr-verification.md).
  Every PR gets a verdict comment from a pass that runs `scripts/gate.sh` and a stub-input build; it never merges.
- **Facts and findings** -> [docs/FACTS.md](docs/FACTS.md) (pins, hashes, slots, paths) and
  [docs/FINDINGS.md](docs/FINDINGS.md) (why: BlocksDS pin, podman shim, edo CMake rule). Check them before
  changing a pin, a slot or the toolchain.

## Stack

- **Python 3 (stdlib only)** — `dspico_build/`, run in the container as `python3 -m dspico_build`. Test tools (pytest, ruff, mypy, mutmut, shellcheck) exist only in the Dockerfile's `test` stage.
- **POSIX sh / PowerShell** — `build.sh` and `build.ps1`: build the image, mount inputs (read-only), outputs, the `dspico-cache` volume and `components.lock.json`, run the container. They call nothing but the engine.
- **Docker or Podman** — Debian bookworm-slim (pinned by digest). Podman is detected, including the `docker` shim, and gets `--userns=keep-id`; SELinux hosts get `:Z`.
- **Toolchain** — BlocksDS 1.20.0 (official image, pinned by digest; see FINDINGS), .NET SDK 9 (SHA-512 checked) for `DSRomEncryptor`, `gcc-arm-none-eabi` + CMake + Pico SDK for the firmware.
- **Components** — cloned at build time and pinned by commit in `components.lock.json` (`update-lock` moves them on purpose).

Layout: `dspico_build/{cli,pipeline,inputs,lock,outputs,sources,runner,context,errors}.py`, one module per
build stage in `dspico_build/steps/` (dldi, bootloader, encrypt, wrfuxxed, firmware, loader, launcher,
sd_card), tests under `tests/`, gates in `scripts/`, docs in `docs/`.

## Commands

```bash
./build.sh                          # build everything (Windows: .\build.ps1)
./build.sh --rebuild                # same, image rebuilt with --no-cache
./build.sh -- build --ntrboot       # pipeline args come after "--" (launcher options before it)
./build.sh -- verify-inputs         # check inputs (sizes, SHA-1); no build
./build.sh -- update-lock           # move every pin to its branch head (lock mounted rw)
./build.sh clean                    # empty the clone cache  (also: ./build.sh -- clean)
./build.sh test [pytest args]       # unit tests in the test image
scripts/gate.sh unit|mutation|integration|pwsh|all
```

Launcher options: `--engine docker|podman`, `--rebuild`. Env: `DSPICO_ENGINE`, `DSPICO_INPUTS`,
`DSPICO_OUTPUTS`, `ENABLE_NTRBOOT=1`, `ENABLE_WRFUXXED=1`. The launcher always rebuilds the image quietly
(layer cache makes it fast). **Feature rule:** ntrboot / wrfuxxed turn on when their inputs are present;
`--ntrboot` / `--wrfuxxed` (or the env flags) make them required, so a missing input is an error.

## 🧠 Heavy jobs run inside a memory cgroup (MANDATORY)

Image builds, `scripts/gate.sh mutation|integration|all` and any parallel job run as
`systemd-run --user --scope --quiet -p MemoryHigh=5G -p MemoryMax=6G -p MemorySwapMax=0 -- <cmd>`.
Timing-dependent runs also respect the shared CPU lock in the user's global instructions.

## Legal & data hygiene (non-negotiable)

- **Nothing copyrighted enters git, an image layer, a log or a fixture**: no BIOS dumps (`biosnds7.rom`,
  `biosdsi7.rom`), Blowfish tables, `boot9strap_ntr.firm`, `default.gcd`, WRFU ROM, no encrypted or
  converted ROMs, no screenshots of them. The user supplies them in `inputs/` (git-ignored except
  `.gitkeep`; `outputs/` is git-ignored too — keep it that way); `.dockerignore` keeps `inputs/` and `outputs/` out of the build context. Fixtures are
  synthetic bytes.
- **Inputs are verified by hash, not by name**: size is enforced where it is fixed, SHA-1 against the
  known dumps ([FACTS](docs/FACTS.md)); an unknown hash is a loud warning, a wrong size an error. Logs name
  files and SHA-1, never contents. Derived ROMs live in the per-run `/work` and are deleted; only the
  artifacts (`.uf2`, `.nds`, `.dldi`, `.bin`) reach `outputs/`.
- **Never read or list the contents of `inputs/`** as an agent; test with `mktemp -d` stub dirs.
- **Pinned toolchain and sources**: a new `git clone` source, apt package or base image is a supply-chain
  change: ask first, record the digest or commit, verify the upstream URL.
- **Publishing** (pushing a public repo, posting artifacts) is the user's call, every time.

## Tests and quality

Details: [testing.md](docs/agents/testing.md). The binding lines:

- **Static analysis and types first**: `ruff`, `ruff format`, `mypy --strict`, `shellcheck`, PSScriptAnalyzer.
- **TDD for `dspico_build/`**: the failing test first, seen failing; synthetic fixtures; side effects through the `Runner` seam; launchers tested with a fake engine.
- **Gates**: `scripts/gate.sh unit` (coverage >= 80 %, >= 90 % per file on inputs/lock/outputs/sd_card),
  `mutation` (floor 60 %; see the last run for the score), `integration` (5 stub cases, full build to `[8/8]`), `pwsh`. Run `unit` before every commit.
- **Keep failures loud**: every failure is a `BuildError` (exit 1) naming the missing or bad thing; no `|| true`, no bare `except`; no engine or bad launcher option exit 2, a missing inputs directory exit 1. Every guard has a test that makes it fire.
- **Claim exactly what you verified**: gates green, stub build reaches `[8/8]` and guards fire is a real
  result and it is not "it boots". A stub-key build is non-bootable; hand the user
  [HARDWARE-CHECKLIST](docs/HARDWARE-CHECKLIST.md) and let them report. Never claim a Windows run: `build.ps1`
  has only been exercised by tests and CI.
- **Outputs**: `outputs/dspico/` is swapped in atomically at the end of a successful run (a failed run
  keeps the previous one); `BUILD_INFO.json` records commits, input hashes, features and toolchain.

### When changing the pipeline

1. **Read the whole step module** — steps share state through `ctx.artifacts` / `ctx.need(...)` and run in the fixed order of `pipeline.STEPS`; reordering or removing one breaks a later `need`.
2. **Guard optional features** behind `ctx.features`; a new step or output means updating `STEPS`, the README output tree and the SD assertion if it reaches the card.
3. **Firmware slots** are a contract with edo's CMake ([FINDINGS](docs/FINDINGS.md)): never write `ntrbootdsi.nds` without `ntrboot.nds`.

## Agentic PR verification (MANDATORY on every PR)

Every PR gets a verdict comment (`gh pr comment`) from a headless pass that runs `scripts/gate.sh unit`
and `integration` and a stub-input build, and checks the guards still fire. It never merges; it is
advisory, the deterministic gates are the hard merge gate. Full rule:
[pr-verification.md](docs/agents/pr-verification.md).

## Design principles — SOLID, applied with judgement

SOLID is a list of **symptoms to look for**, not a pattern to apply: the question is *how many files does
the next plausible change touch, and how many must you understand first?* Bounded by YAGNI and **Reuse
before you write**.

- **S**: a step module or helper that needs "and" to describe it gets split by reason to change (IO, decision, presentation).
- **O**: a new variant is a new entry in a table (`KNOWN_INPUTS`, `STEPS`, the slot mapping), not another `if` in several places; introduce the table at the second real case.
- **L / I**: pass the fields a function uses, not the whole context bag; a fake implements only what the test calls.
- **D**: policy does not import mechanism: steps call `ctx.runner`, never `subprocess`, `git` or the network directly; the adapter is wired at the edge (`cli.py`).
- **Where it stops**: no new function or wrapper without a second real caller, an IO boundary or a guard that cannot be written without it. Speculative abstraction is a review finding. Refactor toward SOLID in the PR that felt the pain, not as a drive-by.

## Working rules

- **Use superpowers skills whenever they apply** — invoke via `Skill` before acting; process skills before implementation skills.
- **Reuse before you write** — grep before adding a function. The primitives exist (`BuildError`, `find_one`, `checkout`, `ctx.need`, `staged_output`); a new step composes them. At the third copy of a guard, extract it next to the others and migrate the callers in the same change.
- **New packages or cloned repos: ask first, then add** — an apt package, a new base image, a new `git clone` source or a new dependency changes the supply-chain surface; ask (what, why) and wait for the go-ahead.
- **Lint before committing** — `scripts/gate.sh unit`; `scripts/gate.sh pwsh` when `build.ps1` changes; `docker build` of the app image when the `Dockerfile` or `dspico_build/` changes.
- **No stacked PRs; no silent "last one wins"** — a name collision or a duplicate input is an error, as in the SD assembly.
- **README is for users, on every OS** — every command a user runs appears for both shells (`./build.sh` and `.\build.ps1`, POSIX `VAR=x` and PowerShell `$env:VAR`), jargon is in its glossary, and contributor material (gates, pins, internals) goes in `docs/CONTRIBUTING.md`. Keep `.gitattributes` forcing LF (`tests/test_line_endings.py`).
- **Don't edit `CLAUDE.md`** — it only imports this file.

## Git & GitHub

- **Commits and branches OK** — create commits and new branches whenever it makes sense, without asking first.
- **Never push** *(default)* — no `git push` under any circumstance, and absolutely never `git push --force` / `--force-with-lease`. Leave pushing to the user. **Exception:** when **"modo desatendido"** is active, you may push the feature branches you create (never `main`/protected branches, never force) so PRs are ready for review.
- **Never merge — no permission** — you do NOT have permission to merge anything into any branch, nor to merge any pull request. No `git merge`, no fast-forward integration, no `gh pr merge`. Leave every merge (branches and PRs alike) to the user. This holds in every mode, **including "modo desatendido"**.
- **GitHub via `gh`** — if the `gh` CLI is available, you may open pull requests, issues, and similar (comments, labels, etc.). These don't require pushing on your part beyond what `gh` itself does for an already-pushed branch.
- **Every PR must include a manual test plan** — when opening a PR, add a **How to test manually** section with the exact steps. For this repo: put your own inputs in `inputs/` (one NTR Blowfish source, `blowfish/biosnds7.rom` or `ntrBlowfish.bin`, is required; `wrfuxxed/` and `ntrboot/` are optional); run `./build.sh` (Windows: `.\build.ps1`), adding `-- build --ntrboot` / `-- build --wrfuxxed` to require a variant. Expected result: the log reaches `[8/8] sd_card` with exit 0 and `outputs/dspico/sd_card/` contains `_picoboot.nds` and `_pico/`. Edge cases to list: a wrong-size or missing BIOS (`./build.sh -- verify-inputs` errors), `--ntrboot` with no ntrboot input (exit 1), and a failed run leaving the previous `outputs/dspico` intact.
