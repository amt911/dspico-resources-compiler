# Agentic PR verification

> Part of `AGENTS.md`, kept in its own file so `AGENTS.md` fits the 32 KiB Codex reads by
> default. Its rules bind all the same: `AGENTS.md` lists the hard ones in *Rules by topic* and
> says when to read this file. Edit the rule here, not a copy of it.

## Agentic PR verification (MANDATORY on every PR)

**Every PR MUST be verified end-to-end before merge, and the verdict MUST be posted as a PR
comment** via `gh pr comment`. A headless agent (`claude -p`, local) drives the change and posts
the result; it **never merges** — it waits for you. Running the pass and posting the verdict
comment is **not optional**. It catches what the gates and a diff miss: a step that silently
skips, a stale artifact being copied forward, or an SD-card layout that's subtly wrong.

- **Engine.** No browser, no API to smoke-test: this is a build orchestrator. The agentic pass
  runs `scripts/gate.sh unit` and `scripts/gate.sh integration` (inside the memory cgroup, see
  [testing.md](testing.md)), then drives the changed area by hand against **stub inputs only**:
  `./build.sh test`, `./build.sh -- verify-inputs` and, when a step changed, a full `./build.sh` over
  a `mktemp -d` inputs dir holding same-size zero blobs (`DSPICO_INPUTS` / `DSPICO_OUTPUTS` point at it).
  It confirms the loud-failure guards still fire: wrong-size BIOS, `--ntrboot` with no ntrboot input,
  a failed build leaving the previous `outputs/dspico` intact. A change to `build.ps1` also runs
  `scripts/gate.sh pwsh`. **Never** use or read the user's real inputs: a full real run stays the
  user's own step, and boot is judged only by [HARDWARE-CHECKLIST](../HARDWARE-CHECKLIST.md).
- **Two layers.** Deterministic checks (`scripts/gate.sh unit` and `pwsh`, plus `integration` in CI) stay the hard merge
  gate; the agentic pass is advisory and never vetoes a merge on its own — but running it and
  posting the verdict comment is mandatory.
- **The verdict reads structure too.** Besides exercising the changed step(s), it names
  what the diff does to the design principles in `AGENTS.md`: a
  step growing a second reason to change, or a guard pasted instead of reused from the shared
  helpers (`steps/common.py`, `BuildError`). Findings, not a veto — like the rest of the pass.
- **Hard limits.** The verdict awaits your close; the agent never merges.

