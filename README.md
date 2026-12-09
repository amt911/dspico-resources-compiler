# DSpico Resources Compiler

Builds every DSpico component (DLDI driver, bootloader, ROM encryptor, firmware, Pico Loader, Pico
Launcher) inside a container and assembles a ready-to-copy SD card in `outputs/dspico/`. Works on
Linux, macOS and Windows: the only thing you install is **Docker or Podman**. The build logic is a
standard-library Python package that runs inside the image; `build.sh` and `build.ps1` are thin launchers.

## Quick start

1. Install [Docker](https://docs.docker.com/get-docker/) or [Podman](https://podman.io/docs/installation).
2. Put your own input files in `inputs/` (see [Inputs](#inputs); the build needs at least one NTR Blowfish source).
3. Check them, then build:

| OS | Check inputs | Build |
| --- | --- | --- |
| Linux, macOS, WSL | `./build.sh -- verify-inputs` | `./build.sh` |
| Windows (PowerShell 5.1 or 7) | `.\build.ps1 -- verify-inputs` | `.\build.ps1` |

The first run builds the image (a few minutes) and clones the pinned components; later runs reuse the
layer cache and the clone cache. Result: `outputs/dspico/sd_card/` (copy to the SD card) and
`outputs/dspico/firmware/DSpico.uf2` (flash to the DSpico). Whether the artifacts actually boot is only
proven on hardware: see [docs/HARDWARE-CHECKLIST.md](docs/HARDWARE-CHECKLIST.md).

Engine choice: `docker` if found, else `podman`; override with `--engine podman` or `DSPICO_ENGINE=podman`.
On Apple Silicon and other arm64 hosts the image builds natively (no emulation). The Windows launcher has
been exercised by tests and CI, not yet on a real Windows machine by the maintainers.

## Inputs

You must own the console these come from; they are copyrighted and never belong in git (`inputs/` is
git-ignored). The build verifies each present file by size (where fixed) and SHA-1. A wrong size is an
error; a different SHA-1 is a warning, because a non-matching dump may still work.

| File | Needed | Size | SHA-1 |
| --- | --- | --- | --- |
| `inputs/blowfish/biosnds7.rom` (DS ARM7 BIOS) | one of this or `ntrBlowfish.bin` | 16384 B | `24f67bdea115a2c847c8813a262502ee1607b7df` |
| `inputs/blowfish/ntrBlowfish.bin` | one of this or `biosnds7.rom` | 4256 B | `84e467f2485078e401a17a5f231e3fe6e9686648` |
| `inputs/blowfish/biosdsi7.rom` (DSi ARM7 BIOS) | recommended (TWL keys) | 65536 B | `c7c7570bfe51c3c7c5da3b01331b94e7e7cb4f53` |
| `inputs/blowfish/twlBlowfish.bin` | alternative to `biosdsi7.rom` | 4096 B | `2dea11191f28c6cc1956dadb8941affd4b2b5102` |
| `inputs/wrfuxxed/dsimode.nds` (WRFU Tester v0.60) | for WRFUxxed | any | `2d65fb7a0c62a4f08954b98c95f42b804fccfd26` |
| `inputs/ntrboot/boot9strap_ntr.firm` (v1.3, NTR variant, unmodified) | for 3DS ntrboot | any | `26bf0b603ec1c72fa648b27c5d547de05d447748` |
| `inputs/ntrboot/default.gcd` (GCD-signed ROM) | for DSi ntrboot | any | `eca89918bbff86090a43e67f2805d9743e2ac343` |

Without the NTR Blowfish source the build stops with `missing NTR Blowfish`. Without a TWL source it warns
that DSi-mode features will be unavailable. Files in these folders that are not in the table (wrong case,
extra extension) are reported as `unrecognised file`.

Where to get them: the BIOS dumps from your own DS/DSi (or a 3DS you have hacked: GodMode9 can dump `boot9`;
see [3ds.hacks.guide](https://3ds.hacks.guide/)). `boot9strap_ntr.firm` is in `boot9strap_ntr.zip` of the
[boot9strap v1.3 release](https://github.com/SciresM/boot9strap/releases) (not v1.4). WRFU Tester v0.60 and
`default.gcd` come from the DSpico and DS(i) Mode Hacking communities.

## Features: WRFUxxed and ntrboot

Both are decided by which inputs are present:

- **Automatic.** `inputs/wrfuxxed/dsimode.nds` present enables WRFUxxed; `inputs/ntrboot/boot9strap_ntr.firm`
  and/or `default.gcd` present enables ntrboot. Nothing present, nothing built, no error.
- **Required.** `--wrfuxxed` / `--ntrboot` (or `ENABLE_WRFUXXED=1` / `ENABLE_NTRBOOT=1`) demand the input:
  `./build.sh -- build --ntrboot` fails with `--ntrboot requires ... neither is present` when it is missing.
- **Partial ntrboot set.** Only one of the two files builds what it can, prints a `warning: partial ntrboot set: ...` line (firm only: no DSi ntrboot; gcd only: served on DSi and 3DS) and records it in `BUILD_INFO.json` `warnings`.

**One firmware, not three.** The firmware (the edo9300 fork) has ROM slots, and the build fills them from
your inputs; `DSpico.uf2` then serves normal play and ntrboot. There is no separate ntrboot `.uf2` to
flash and flash back.

| Slot in the firmware | Filled from |
| --- | --- |
| `roms/default.nds` | the encrypted bootloader (always) |
| `roms/dsimode.nds` and `data/uartBufv060.bin` | `wrfuxxed/dsimode.nds` and the built WRFUxxed payload |
| `roms/ntrboot.nds` | `boot9strap_ntr.firm`, converted with [firm-to-nds](https://github.com/amt911/firm-to-nds); if only `default.gcd` is present, `default.gcd` goes here and is served on both DSi and 3DS |
| `roms/ntrbootdsi.nds` | `default.gcd`, when `boot9strap_ntr.firm` is present too |

`outputs/dspico/BUILD_INFO.json` records which features were enabled, the warnings and the `firmware_slots` (slot to source) used. DSi ntrboot needs the
DSpico powered over USB so the firmware is up before the DSi starts its ntrboot sequence.

## Commands

Options before `--` belong to the launcher, everything after it to the pipeline.

```
./build.sh [--engine docker|podman] [--rebuild] [-- <pipeline args>]
```

| Command | What it does |
| --- | --- |
| `./build.sh` | Build everything. The launcher always updates the image first (quiet, fast with the layer cache). |
| `./build.sh --rebuild` | The same with the image rebuilt from scratch (`--no-cache`). Windows: `-Rebuild`. |
| `./build.sh -- verify-inputs` | Check the inputs and print `ok` / `warning` / `error` per file; exit 1 on an error. No build. |
| `./build.sh -- build --ntrboot --wrfuxxed` | Build and require those variants. |
| `./build.sh -- update-lock` | Move every component pin in `components.lock.json` to its branch head and print what changed. |
| `./build.sh clean` | Empty the clone cache (the `dspico-cache` volume): the way to drop all cached clones. |
| `./build.sh test [pytest args]` | Build the test image and run the unit tests in it. |

Run one build at a time: concurrent runs share the `dspico-cache` volume (and the `outputs/`
directory) and can corrupt each other. A run killed half-way (`docker stop`, a lost terminal) is
cleaned up by the next one: it restores `outputs/dspico` if the kill hit the swap and deletes the
leftover `.dspico-staging-*` / `.dspico-old-*` directories.

`DSPICO_INPUTS` and `DSPICO_OUTPUTS` choose other directories (defaults `./inputs`, `./outputs`):

```
DSPICO_INPUTS=/path/to/inputs DSPICO_OUTPUTS=/path/to/outputs ./build.sh
```

Components are pinned by commit in `components.lock.json`, so a build is reproducible; `update-lock` is
the deliberate way to move them. Quality gates for contributors: `scripts/gate.sh unit|mutation|integration|pwsh|all`
([docs/agents/testing.md](docs/agents/testing.md)).

### Why BlocksDS is pinned

The image takes BlocksDS 1.20.0 from the author's official image (`skylyrac/blocksds:slim-v1.20.0`, pinned
by digest) instead of the rolling `wf-pacman` package: BlocksDS 2.0.2 breaks the pinned bootloader's link
with `undefined reference to __sp_irq_user`, and the upstream CIs build with those same images. Evidence
in [docs/FINDINGS.md](docs/FINDINGS.md).

## Output

```
outputs/dspico/
├── BUILD_INFO.json         # commits, input hashes, features, warnings, firmware slots, toolchain
├── dldi/                   # the built .dldi driver
├── bootloader/BOOTLOADER.nds
├── encryptor/default.nds   # encrypted bootloader
├── wrfuxxed/               # only when WRFUxxed is built
├── firmware/DSpico.uf2     # flash this to the DSpico
├── pico-loader/            # picoLoader7.bin, picoLoader9.bin, aplist.bin, savelist.bin, patchlist.bin
├── pico-launcher/          # LAUNCHER.nds and _pico/
└── sd_card/                # copy this to the SD card
    ├── _picoboot.nds
    └── _pico/
```

The tree is built in a staging directory and swapped into `outputs/dspico/` only when every step has
succeeded, so a failed run leaves the previous output untouched.

## Using the result

1. **Flash**: hold BOOTSEL while plugging the DSpico in, copy `outputs/dspico/firmware/DSpico.uf2` to the
   drive that appears.
2. **SD card**: format it FAT32 (32 KB clusters recommended; not with the Windows formatter, see
   [dsi.cfw.guide](https://dsi.cfw.guide/sd-card-setup.html)), copy the contents of `outputs/dspico/sd_card/`
   to its root and your ROMs to `roms/`.
3. **Boot**: SD card in the DSpico, DSpico in the console, power on. On DSi/3DS with WRFUxxed the launcher
   starts after the exploit runs. For DSiWare, pico-loader needs `_pico/biosnds7.rom` on the card; the build
   does not copy your BIOS dump, put it there yourself.
4. **ntrboot** (if built): DSpico powered over USB, then follow [3ds.hacks.guide](https://3ds.hacks.guide/ntrboot)
   or [dsi.cfw.guide](https://dsi.cfw.guide/).

## Troubleshooting

- **`docker` is really Podman** (a podman-docker shim): detected automatically from `docker --version`;
  the launcher uses `--userns=keep-id` so `outputs/` is owned by you. Force it with `--engine podman`.
- **SELinux (Fedora, RHEL)** with Podman: the launcher adds `:Z` to the inputs and outputs mounts itself
  (and `:z` for the lock file). If you still see permission denied, check `ls -Z` on your directories.
- **`COPY --chmod` fails** in `docker build`: Docker older than 23 uses the classic builder. Use
  `DOCKER_BUILDKIT=1`, a current Docker, or Podman.
- **`build.sh: no container engine found`** (exit 2): install Docker or Podman, or fix `PATH`.
- **`missing NTR Blowfish`**: provide `inputs/blowfish/biosnds7.rom` or `ntrBlowfish.bin`.
- **`expected 16384 bytes, found N`**: the file is the wrong dump or truncated.
- **A step fails after a pin or toolchain change**: `./build.sh --rebuild` then `./build.sh clean` rules out
  stale caches; `outputs/dspico/BUILD_INFO.json` of the last good build shows which commits it used.
- **Console: blue screen "Failed to mount SD card"**: re-format the card or try another one.
- **Console: red screen "Failed to open Pico Loader"**: check `_pico/picoLoader7.bin` and `picoLoader9.bin`
  are on the card.
- **ntrboot does not start on a DSi**: the DSpico must be powered over USB first.
- **ntrboot does not start on a 3DS**: `boot9strap_ntr.firm` must be the unmodified NTR variant of v1.3,
  SHA-1 `26bf0b603ec1c72fa648b27c5d547de05d447748`.

## Components

[dspico-dldi](https://github.com/LNH-team/dspico-dldi), [dspico-bootloader](https://github.com/LNH-team/dspico-bootloader),
[DSRomEncryptor](https://github.com/Gericom/DSRomEncryptor), [dspico-wrfuxxed](https://github.com/LNH-team/dspico-wrfuxxed),
[dspico-firmware](https://github.com/edo9300/dspico-firmware) (edo9300 fork), [pico-loader](https://github.com/LNH-team/pico-loader),
[pico-launcher](https://github.com/LNH-team/pico-launcher), [firm-to-nds](https://github.com/amt911/firm-to-nds).
Commits: [docs/FACTS.md](docs/FACTS.md).

## More

[docs/FACTS.md](docs/FACTS.md) · [docs/FINDINGS.md](docs/FINDINGS.md) · [docs/HARDWARE-CHECKLIST.md](docs/HARDWARE-CHECKLIST.md) · [AGENTS.md](AGENTS.md)

## License and credits

Each component has its own license; check the individual repositories. Thanks to LNH-team for DSpico,
Gericom for DSRomEncryptor and WRFUxxed, edo9300 for the firmware fork, and the BlocksDS team.
