# Real-environment verification

> Part of `AGENTS.md`, kept in its own file so `AGENTS.md` fits the 32 KiB Codex reads by
> default. Its rules bind all the same: `AGENTS.md` lists the hard ones in *Rules by topic* and
> says when to read this file. Edit the rule here, not a copy of it.

## Real-hardware verification — what no green build can prove

[testing.md](testing.md) names the trap ("it ran on my machine") and the answer for the code
(ruff, mypy --strict, pytest, mutation, `BuildError` guards, SHA-1 at the boundary). This section names the trap one
level further out: **a pipeline that exits 0 and writes files is not a bootloader that boots.**

The image building, the gates being green and every `find_one` / `BuildError` guard passing tell you a file of
the right name exists at the right path. They tell you nothing about what is *in* it. The artifacts
here are firmware — a `.nds` bootloader, a `.dldi` driver, a `.uf2` for the Pico. Firmware is verified
by running it, and nothing in this repo can do that.

**The final gate is a human with hardware.** Write the steps down as a checklist, commit it, and name
it here. Because the real run needs the user's own copyrighted Blowfish tables and BIOS dumps, the run
is *handed over*, never claimed. The checklist is [HARDWARE-CHECKLIST](../HARDWARE-CHECKLIST.md). A build
over stub keys completes but produces **non-bootable** artifacts, so a green stub build says nothing about boot.

What "real environment" means here, concretely:

- **A real DS (or DSi/3DS) with the flashcart**, or an emulator that models the hardware — melonDS,
  no$gba, DeSmuME. An emulator proves the ROM header, the encrypted secure area and the entry point
  are sane; only the real cart proves DLDI, SD timing and the actual boot chain.
- **A real Pico**, flashed with the `.uf2`, enumerating over USB and talking to the DS side.
- **The ntrboot path on real hardware** if it was touched — the `firm-to-nds` conversion produces
  something the target's boot ROM either accepts or does not. There is no partial credit.
- **A clean build environment.** A warm layer cache is not a from-scratch build, and the toolchain
  install steps are exactly where a floating upstream breaks. Run `./build.sh --rebuild` (`--no-cache`)
  before believing a green build. The toolchain is pinned by digest (BlocksDS, Debian, .NET SHA-512),
  so a break there means a pin moved, not that upstream drifted.

### The names, so you can ask for them by name

| Name | What it means here |
| --- | --- |
| **E2E / on-hardware acceptance test** | Flash the produced artifacts and assert on observable behaviour — the DS boots to the launcher, `outputs/dspico/sd_card/` is actually read, the Pico enumerates — never on the build log. The log says a file was written; it says nothing about what is in it. |
| **Contract test** | Checks that assumptions about things you do not control still hold — and this pipeline is built almost entirely out of them. Component repos are pinned by commit in `components.lock.json`, so a bump (`update-lock`) is when the contract can break: `DSRomEncryptor` decides where the Blowfish tables and the secure area land; the firmware's `roms/` slot names and `CMakeLists.txt` macro line are read by our code; the BlocksDS, .NET and Pico SDK layouts change under the toolchain pins. `outputs/dspico/BUILD_INFO.json` (commits, input hashes, toolchain) **is** a contract artifact and the first thing to read when a build that used to work stops working. |
| **Mutation testing** | `scripts/gate.sh mutation` (mutmut, floor 60 %) automates it for `dspico_build/`. By hand, for what mutmut cannot reach (launchers, Dockerfile, CI): revert the fix, confirm the check goes red, restore. **A check that has never failed has not been tested**; a `BuildError` guard nobody has seen trigger is decoration. |
| **State-invariant test** | Asserts a relationship **between two things** no single check owns: the SD layout against the filenames the bootloader actually looks for (`_picoboot.nds` + `_pico/` must be where the boot chain expects them, not merely present); the `BUILD_INFO.json` commits against the artifacts sitting next to them (`REQUIRED_SD_PATHS` in `sd_card.py` against what the loader and launcher steps produce); the `ctx.artifacts` a step stores against what the later step `ctx.need`s. Each side can be individually fine while the pair is wrong. |
| **Test pollution / isolation leak** | State that outlives a run and quietly changes the next one: a warm Docker layer cache hiding a broken toolchain step; the `dspico-cache` volume holding a stale clone (`./build.sh clean`); stale artifacts left in `outputs/` (the build swaps `outputs/dspico` atomically, so a failed run keeps the previous one intact and a good run replaces it whole); and above all **the user's copyrighted inputs** — `/inputs` is untrusted, holds BIOS dumps and Blowfish tables, and must never end up in a commit, a log, an image layer or a CI artifact. |

### Rules that came out of real bugs, not theory

- **Prove every guard can fail before you trust it green.** Remove or corrupt an expected input and
  watch the `BuildError` fire (the integration gate does this for a wrong-size BIOS and `--ntrboot` without inputs), then restore. A pipeline exits 0 just as happily when a
  step was silently skipped as when it succeeded; the guards are the only difference, and an
  unexercised guard is not one.
- **Never assert on a count or a size you cannot predict.** "The `.nds` is about 4 MB", "there are 7
  files under `outputs/`" — both report success against a genuinely broken build as soon as an
  upstream default branch moves, because the magnitude depends on someone else's repository, not on
  your bug. Assert the **invariant**: the SD tree contains `_picoboot.nds` and `_pico/` at the paths
  the boot chain reads; every input matches its known-good SHA-1; a second run over identical inputs
  produces the same tree; every `BUILD_INFO.json` names a commit you can look up.
- **A build stamp must die with the artifacts it describes.** A stale `BUILD_INFO.json` beside
  regenerated binaries, or a reused `outputs/` from an earlier upstream revision, makes every later
  comparison meaningless — no error, no log, and the result looks plausible.
- **Never let a run leak the user's inputs.** No BIOS dump, Blowfish table or dumped ROM in a commit,
  a log, an image layer or a CI artifact. Keep the SHA-1 checks: they are how you assert on an input
  you must not store.
- **Claim exactly what you verified.** the gates green, the image builds, the stub build reaches `[8/8]`,
  guards fire on stub inputs — that is a real result, and it is *not* "the pipeline works". Hand the
  user a precise manual plan for the hardware run and let them report the verdict.

