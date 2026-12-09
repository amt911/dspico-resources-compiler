# Findings

Things learned the hard way while building the cross-platform pipeline. Each has its evidence, so a
later reader can tell what was measured from what was assumed. Constants live in [FACTS](FACTS.md);
this file is the story behind them.

## BlocksDS is pinned to 1.20.0 (wf-pacman's rolling 2.0.2 breaks the bootloader link)

- **Symptom.** With BlocksDS installed from `wf-pacman` (rolling, 2.0.2 on 2026-12-09) the pinned
  bootloader (`dspico-bootloader@29671d04`) fails to link: `undefined reference to __sp_irq_user`.
- **Decision (user).** Take BlocksDS 1.20.0 from its author's official image,
  `docker.io/skylyrac/blocksds:slim-v1.20.0`, pinned by **index digest** (covers amd64 and arm64):
  `COPY --from=blocksds /opt/wonderful /opt/wonderful` in the `Dockerfile`.
- **Why 1.20.0.** The upstream CIs of the DSpico components build with the same author's images
  (tags 1.13.1, 1.16.0 and 1.20.0 in use), so that is the toolchain the code is known to link against.
- **Consequence.** A newer BlocksDS needs a deliberate bump: change the digest, rebuild with
  `--rebuild`, run `scripts/gate.sh integration`, and read the bootloader link step.

## `docker` on the maintainer's machine is the podman-docker shim

`docker` resolves to Podman (it prints `Emulate Docker CLI using podman`). Docker's `--user UID:GID`
gives the wrong ownership under rootless Podman; Podman needs `--userns=keep-id`. The launchers detect
the shim by looking for `podman` in `<engine> --version` (not just in the binary name) and switch to
the Podman behaviour. Covered by `tests/launchers/test_build_sh.py`.

## edo9300's firmware CMake: `ntrbootdsi.nds` alone is a FATAL_ERROR

Read from `edo9300/dspico-firmware@3818a427` on 2026-12-09. The CMake only checks file presence:
`roms/ntrbootdsi.nds` without `roms/ntrboot.nds` aborts the configure step; with only `ntrboot.nds`
that ROM is served on both 3DS and DSi. `place_roms` therefore never writes `ntrbootdsi.nds` on its own:
`default.gcd` alone goes to the `ntrboot.nds` slot.

## firm-to-nds output already carries the 3DS ntrboot Blowfish data

Reported in the PR #8 thread of the original repo: the NDS that `firm-to-nds` produces from
`boot9strap_ntr.firm` already has the Blowfish material the 3DS ntrboot needs, so it is placed as
`roms/ntrboot.nds` as is, with no further encryption step. This was taken from that thread, not
re-derived here; the hardware run in [HARDWARE-CHECKLIST](HARDWARE-CHECKLIST.md) is what confirms it.

## pico-loader needs `_pico/biosnds7.rom` for DSiWare (not copied by us)

pico-loader reads `_pico/biosnds7.rom` from the SD card to run DSiWare. The build deliberately does
not copy the user's BIOS dump into `outputs/`: a copyrighted dump stays out of everything the pipeline
writes. Users who want DSiWare copy `biosnds7.rom` to `_pico/` on the SD card themselves.

## Stub-key builds complete but are not bootable

The integration gate runs the whole pipeline to `[8/8]` over zero-filled stand-ins for the BIOS dumps.
It proves the steps chain, the guards hold and the SD layout assertion passes. The encrypted bootloader
is built from wrong keys, so those artifacts cannot boot. Only a build from the user's own dumps, run
through [HARDWARE-CHECKLIST](HARDWARE-CHECKLIST.md), says anything about boot.

## Windows launcher: no real-Windows run by us

`build.ps1` is covered by the tests under `pwsh` 7 in a pinned PowerShell image and by a smoke script
run under PowerShell 5.1 and `pwsh` 7 in CI (`windows-smoke`, with a fake `docker.cmd`). Nobody on the
team has run it on a real Windows machine; the first CI run of `windows-smoke` is its first proof.
Passthrough arguments are escaped for the legacy native-argument rules of 5.1 and `pwsh` before 7.3.

## `COPY --chmod` needs BuildKit

The `app` stage uses `COPY --chmod=a+rX`. Docker before 23 defaults to the classic builder, which
rejects the flag. Fix: `DOCKER_BUILDKIT=1` or a current Docker. Podman and Docker 23+ are unaffected.

## `firm_to_nds` accepts a zero-filled stub firm

Checked 2026-12-09 against the pinned `firm-to-nds` on a full `--wrfuxxed --ntrboot` run: a 4096-byte
zero file as `ntrboot/boot9strap_ntr.firm` converts without error and fills `roms/ntrboot.nds`; the
build exits 0 with every slot named in `BUILD_INFO.json`. So the integration gate covers the firm path
with a stand-in (`test_build_with_ntrboot_firm_and_gcd`), and also means a build succeeding says nothing
about the firm being genuine: only its SHA-1 warning and the hardware run do.

## Line endings on Windows checkouts

Git for Windows installs with `core.autocrlf=true`, so without a `.gitattributes` every text file is
checked out with CRLF. `build.sh`, `scripts/gate.sh`, `tests/integration/run.sh` and the extensionless
`tests/launchers/fake-engine` then fail in WSL or Git Bash with `/bin/sh^M: bad interpreter`.
`.gitattributes` forces LF for every text file on every OS (`* text=auto eol=lf`; PowerShell 5.1 and 7
read LF scripts fine). `tests/test_line_endings.py` fails if a script with a shebang is not covered or
contains CRLF.

## The Debian base was pinned to the amd64 manifest, not the index

The first CI run (2026-12-09) failed only on arm64 with `exec /bin/sh: exec format error` in the first
`RUN`: the `FROM debian:bookworm-slim@sha256:311f7a...` digest was the amd64 image manifest, so an arm64
builder got amd64 binaries. Fixed by pinning the multi-arch index digest (`sha256:e67eeead...`, whose
amd64 entry is the same image as before). `tests/test_image_digests.py` (network, run by
`scripts/gate.sh integration`) now asks Docker Hub that every pinned `FROM` digest is an index listing
amd64 and arm64. This machine has no arm64 emulation, so only CI proves the arm64 build itself.
