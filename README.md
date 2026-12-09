# DSpico Resources Compiler

Builds everything a DSpico needs from source, inside a container, and leaves you two things:

- `outputs/dspico/firmware/DSpico.uf2`: the firmware to flash to the DSpico.
- `outputs/dspico/sd_card/`: the files to copy to the SD card.

The same steps work on **Linux, macOS and Windows**. The only program you install is **Docker** or
**Podman**; every compiler and tool lives inside the container.

## Words used here

| Word | Meaning |
| --- | --- |
| NTR | The original Nintendo DS. "NTR keys" are the keys a DS uses to talk to cartridges. |
| TWL | The Nintendo DSi. "TWL keys" are the DSi version of those keys. |
| Blowfish tables | Those keys, taken from a BIOS dump of your own console. The build needs them to encrypt the DSpico bootloader. |
| BIOS dump | A copy of a console's internal ROM, made on your own console. |
| WRFUxxed | An exploit that starts the Pico Launcher on a DSi or 3DS in DSi mode. Optional. |
| ntrboot | Booting custom firmware from the cartridge slot at power-on: boot9strap on a 3DS, a GCD-signed ROM on a DSi. Optional. |
| Container engine | Docker or Podman. It runs the build in an isolated Linux box (a *container*, made from an *image*), so nothing else gets installed on your computer. |
| Build script | `build.sh` (Linux, macOS, WSL) or `build.ps1` (Windows): the one command you run. Not to be confused with the *Pico Launcher*, the menu you see on the console. |
| SHA-1 | A fingerprint of a file. Two files with the same SHA-1 are the same file. |
| UF2, BOOTSEL | `.uf2` is the firmware file format of the Raspberry Pi Pico inside the DSpico. Holding its BOOTSEL button while plugging it in makes it appear as a USB drive you can copy the `.uf2` to. |
| GodMode9, boot9strap | 3DS homebrew tools: GodMode9 can dump BIOS files; boot9strap is the 3DS custom firmware that ntrboot starts. |
| WSL | Windows Subsystem for Linux: a Linux terminal inside Windows. Docker Desktop uses it. |

## 1. Install a container engine

| Your computer | Install |
| --- | --- |
| Windows 10/11 | [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) or [Podman Desktop](https://podman-desktop.io/) |
| macOS (Intel or Apple Silicon) | [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) or [Podman Desktop](https://podman-desktop.io/) |
| Linux | Docker Engine (`docker.io` or `docker-ce` package) or Podman (`podman` package) |

Start the engine before you build: open Docker Desktop, or run `podman machine start` on macOS and Windows.
On Windows, Docker Desktop must use Linux containers with the WSL 2 backend (its default).

You also need an internet connection for the first build and several GB of free disk space (the build
image alone is roughly 4 to 5 GB).

## 2. Get this repository

```
git clone https://github.com/amt911/dspico-resources-compiler.git
cd dspico-resources-compiler
```

Downloading the ZIP from GitHub works too. On Windows, see [Windows: scripts are blocked](#windows-scripts-are-blocked).

## 3. Put your files in `inputs/`

These files come from **your own console**. They are copyrighted, so this repository does not contain
them and never will (`inputs/` is ignored by git).

| File | Needed? | Size | SHA-1 |
| --- | --- | --- | --- |
| `inputs/blowfish/biosnds7.rom` (DS ARM7 BIOS) | **yes**: this one or `ntrBlowfish.bin` | 16384 B | `24f67bdea115a2c847c8813a262502ee1607b7df` |
| `inputs/blowfish/ntrBlowfish.bin` | **yes**: this one or `biosnds7.rom` | 4256 B | `84e467f2485078e401a17a5f231e3fe6e9686648` |
| `inputs/blowfish/biosdsi7.rom` (DSi ARM7 BIOS) | recommended (DSi-mode features) | 65536 B | `c7c7570bfe51c3c7c5da3b01331b94e7e7cb4f53` |
| `inputs/blowfish/twlBlowfish.bin` | alternative to `biosdsi7.rom` | 4096 B | `2dea11191f28c6cc1956dadb8941affd4b2b5102` |
| `inputs/wrfuxxed/dsimode.nds` (WRFU Tester v0.60) | only for WRFUxxed | any | `2d65fb7a0c62a4f08954b98c95f42b804fccfd26` |
| `inputs/ntrboot/boot9strap_ntr.firm` (v1.3, NTR variant, unmodified) | only for 3DS ntrboot | any | `26bf0b603ec1c72fa648b27c5d547de05d447748` |
| `inputs/ntrboot/default.gcd` (GCD-signed ROM) | only for DSi ntrboot | any | `eca89918bbff86090a43e67f2805d9743e2ac343` |

The build checks every file it finds. A wrong **size** stops the build: the dump is wrong or truncated.
A different **SHA-1** is only a warning, because a different dump can still work. File names must match
exactly, including upper and lower case; a file with another name is reported as `unrecognised file`.

Where to get them:

- BIOS dumps: from your own DS or DSi, or from a hacked 3DS with GodMode9 (see [3ds.hacks.guide](https://3ds.hacks.guide/)).
- `boot9strap_ntr.firm`: inside `boot9strap_ntr.zip` of the [boot9strap v1.3 release](https://github.com/SciresM/boot9strap/releases) (not v1.4).
- WRFU Tester v0.60 and `default.gcd`: from the DSpico and DS(i) mode hacking communities.

## 4. Check the files, then build

Run these in the repository folder. Use the column for your system:

| Step | Linux, macOS, WSL (terminal) | Windows (PowerShell) |
| --- | --- | --- |
| Check the inputs | `./build.sh -- verify-inputs` | `.\build.ps1 -- verify-inputs` |
| Build | `./build.sh` | `.\build.ps1` |

The very first command, even `verify-inputs`, prepares the container image first: expect several
minutes with little output. Later runs reuse it and start in seconds.

`verify-inputs` then prints `ok`, `warning` or `error` for each file and builds nothing. Fix every
`error` before you build.

The first build also downloads the components, so it takes a while too. Later builds reuse them and are
much faster. Each step prints a line such as `[3/8] encrypt`; a finished build ends
with `[8/8] sd_card`.

If a build fails, your previous `outputs/dspico/` stays as it was.

## 5. Use the result

1. **Flash the firmware.** Hold the BOOTSEL button while you plug the DSpico into the computer. A drive
   appears. Copy `outputs/dspico/firmware/DSpico.uf2` to it.
2. **Prepare the SD card.** Format it as FAT32 (32 KB clusters recommended; the Windows formatter can
   fail on big cards, see [dsi.cfw.guide](https://dsi.cfw.guide/sd-card-setup.html)). Copy everything
   **inside** `outputs/dspico/sd_card/` to the root of the card, and your games to `roms/`.
3. **Boot.** SD card in the DSpico, DSpico in the console, power on. You should see the Pico Launcher.
   On a DSi or 3DS with WRFUxxed, the launcher appears after the exploit has run.
4. **DSiWare** needs `_pico/biosnds7.rom` on the SD card. The build does not copy your BIOS dump there;
   copy it yourself if you want DSiWare.
5. **ntrboot** (only if you built it): power the DSpico over USB first, then follow
   [3ds.hacks.guide](https://3ds.hacks.guide/ntrboot) or [dsi.cfw.guide](https://dsi.cfw.guide/).

A full checklist of what to test on the console is in [docs/HARDWARE-CHECKLIST.md](docs/HARDWARE-CHECKLIST.md).

## Optional: WRFUxxed and ntrboot

You do not need a switch for these. The build turns them on when their files are in `inputs/`:

- `inputs/wrfuxxed/dsimode.nds` present: WRFUxxed is built.
- `inputs/ntrboot/boot9strap_ntr.firm` and/or `inputs/ntrboot/default.gcd` present: ntrboot is built.
- Neither present: they are skipped, with no error.

If you want the build to **fail** when a file is missing, so you never flash a firmware without it,
ask for the feature explicitly:

| Linux, macOS, WSL | Windows (PowerShell) |
| --- | --- |
| `./build.sh -- build --wrfuxxed --ntrboot` | `.\build.ps1 -- build --wrfuxxed --ntrboot` |

With only one of the two ntrboot files the build still finishes, but prints
`warning: partial ntrboot set: ...`. With only the `.firm` there is no DSi ntrboot; with only the `.gcd`
it is used on both DSi and 3DS.

**One firmware does everything.** `DSpico.uf2` holds normal play and ntrboot together (the
[edo9300 firmware fork](https://github.com/edo9300/dspico-firmware)), so there is no second firmware to
flash and flash back. The firmware has ROM slots, filled like this:

| Slot in the firmware | Filled from |
| --- | --- |
| `roms/default.nds` | the encrypted bootloader (always) |
| `roms/dsimode.nds` and `data/uartBufv060.bin` | `wrfuxxed/dsimode.nds` and the built WRFUxxed payload |
| `roms/ntrboot.nds` | `boot9strap_ntr.firm`, converted with [firm-to-nds](https://github.com/amt911/firm-to-nds); or `default.gcd` when it is the only ntrboot file |
| `roms/ntrbootdsi.nds` | `default.gcd`, when `boot9strap_ntr.firm` is present too |

`outputs/dspico/BUILD_INFO.json` records which features were built, the warnings, and which file went
into each slot.

## Everyday commands

Build-script options (like `--rebuild`) go first. Everything after `--` goes to the build itself.

| What | Linux, macOS, WSL | Windows (PowerShell) |
| --- | --- | --- |
| Build | `./build.sh` | `.\build.ps1` |
| Check inputs only | `./build.sh -- verify-inputs` | `.\build.ps1 -- verify-inputs` |
| Require WRFUxxed and ntrboot | `./build.sh -- build --wrfuxxed --ntrboot` | `.\build.ps1 -- build --wrfuxxed --ntrboot` |
| Rebuild the container image from scratch | `./build.sh --rebuild` | `.\build.ps1 -Rebuild` |
| Delete the downloaded components | `./build.sh clean` | `.\build.ps1 clean` |
| Use Podman when both engines are installed | `./build.sh --engine podman` | `.\build.ps1 -Engine podman` |

Run one build at a time: two builds at once share the same download cache and output folder.
If a build is stopped half-way (Ctrl-C, closed window), the next build cleans up after it.

### Other folders and settings

These environment variables change the defaults. The syntax depends on the shell:

| Variable | Default | Linux, macOS, WSL | Windows (PowerShell) |
| --- | --- | --- | --- |
| `DSPICO_INPUTS` | `./inputs` | `DSPICO_INPUTS=/path/to/inputs ./build.sh` | `$env:DSPICO_INPUTS = 'D:\dspico\inputs'; .\build.ps1` |
| `DSPICO_OUTPUTS` | `./outputs` | `DSPICO_OUTPUTS=/path/to/outputs ./build.sh` | `$env:DSPICO_OUTPUTS = 'D:\dspico\outputs'; .\build.ps1` |
| `DSPICO_ENGINE` | `docker`, else `podman` | `DSPICO_ENGINE=podman ./build.sh` | `$env:DSPICO_ENGINE = 'podman'; .\build.ps1` |
| `ENABLE_WRFUXXED`, `ENABLE_NTRBOOT` | unset | `ENABLE_NTRBOOT=1 ./build.sh` | `$env:ENABLE_NTRBOOT = '1'; .\build.ps1` |

`ENABLE_WRFUXXED=1` and `ENABLE_NTRBOOT=1` mean the same as `--wrfuxxed` and `--ntrboot`. In PowerShell,
an `$env:` value stays set until you close the window; remove it earlier with `Remove-Item Env:DSPICO_INPUTS`.

## Output folder

```
outputs/dspico/
├── BUILD_INFO.json         # component versions, input hashes, features, warnings, firmware slots
├── firmware/DSpico.uf2     # flash this to the DSpico
├── sd_card/                # copy the contents of this folder to the SD card
│   ├── _picoboot.nds
│   └── _pico/
├── dldi/                   # the DLDI driver
├── bootloader/BOOTLOADER.nds
├── encryptor/default.nds   # the encrypted bootloader
├── wrfuxxed/               # only when WRFUxxed is built
├── pico-loader/            # picoLoader7.bin, picoLoader9.bin, aplist.bin, savelist.bin, patchlist.bin
└── pico-launcher/          # LAUNCHER.nds and _pico/
```

Only `firmware/DSpico.uf2` and the contents of `sd_card/` go on the device. The other folders hold the
separate pieces, kept for reference.

## Troubleshooting

### Windows: scripts are blocked

`.\build.ps1 : File ... cannot be loaded because running scripts is disabled on this system.`

Windows blocks PowerShell scripts by default. Allow local scripts for your user, once:

```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

or, if you prefer not to change that setting, allow them only in the current PowerShell window:

```
Set-ExecutionPolicy -Scope Process Bypass
```

If you downloaded the ZIP instead of using `git clone`, Windows also marks the script as downloaded from
the internet. Unblock it once, in the repository folder: `Unblock-File .\build.ps1`.

### Windows: `/bin/sh^M: bad interpreter` in WSL or Git Bash

The scripts were checked out with Windows line endings, by a clone made before the repository had a
`.gitattributes` file. Clone the repository again, or fix the existing clone (commit or copy away any local edits first: the last command discards them):

```
git pull
git rm --cached -r .
git reset --hard
```

`git pull` brings in `.gitattributes`; the other two commands check every file out again with it.

### Engine problems

- **`no container engine found`** (exit code 2): install Docker or Podman, start it, and open a new terminal.
- **The engine is not running**: Linux shows `Cannot connect to the Docker daemon`, Docker Desktop on Windows shows an `error during connect` message, Podman shows a connection error. Open Docker Desktop, or run `podman machine start` (Linux: `sudo systemctl start docker`).
- **`docker` is really Podman** (the `podman-docker` package on Linux): detected automatically, and your output files stay owned by you. To skip the detection, use `--engine podman`.
- **Permission denied on Fedora or RHEL with Podman** (SELinux): the build script already relabels the folders it mounts. If it persists, check `ls -Z` on your `inputs/` and `outputs/` folders.
- **`COPY --chmod` fails while the image builds**: your Docker is older than version 23. Update it, set `DOCKER_BUILDKIT=1`, or use Podman.

### Input problems

- **`missing NTR Blowfish`**: put `biosnds7.rom` or `ntrBlowfish.bin` in `inputs/blowfish/`.
- **`expected 16384 bytes, found N`** (or another size): the file is the wrong dump or is truncated.
- **`unrecognised file`**: the name does not match the table exactly. Check upper and lower case and the extension.

### Build problems

- **A step fails after you update the repository**: rebuild the image (`./build.sh --rebuild`, Windows `.\build.ps1 -Rebuild`) and build again. If it still fails, run `clean` and build again.
- **Something that worked before fails now**: `outputs/dspico/BUILD_INFO.json` from the last good build lists the exact component versions it used.

### Console problems

- **Blue screen "Failed to mount SD card"**: re-format the card or try another card.
- **Red screen "Failed to open Pico Loader"**: check that `_pico/picoLoader7.bin` and `_pico/picoLoader9.bin` are on the card.
- **ntrboot does not start on a DSi**: power the DSpico over USB before you switch the DSi on.
- **ntrboot does not start on a 3DS**: `boot9strap_ntr.firm` must be the unmodified NTR variant of v1.3, SHA-1 `26bf0b603ec1c72fa648b27c5d547de05d447748`.

## Status

What has been tried, and what has not:

- **Linux**: the full build runs end to end (with stand-in inputs), with Podman.
- **macOS and Windows**: the build scripts are covered by automated tests run on Linux. A CI workflow
  with a Windows smoke test is set up but has not run yet, and neither system has been tried on a real
  Mac or Windows computer by the maintainers. Reports are welcome.
- **arm64** (Apple Silicon, ARM Linux): the image is meant to build natively; the CI arm64 build is set up but has not run yet.
- **Real consoles**: whether the result boots is only proven on a console. Please report what
  [docs/HARDWARE-CHECKLIST.md](docs/HARDWARE-CHECKLIST.md) shows.

## Components

[dspico-dldi](https://github.com/LNH-team/dspico-dldi), [dspico-bootloader](https://github.com/LNH-team/dspico-bootloader),
[DSRomEncryptor](https://github.com/Gericom/DSRomEncryptor), [dspico-wrfuxxed](https://github.com/LNH-team/dspico-wrfuxxed),
[dspico-firmware](https://github.com/edo9300/dspico-firmware) (edo9300 fork), [pico-loader](https://github.com/LNH-team/pico-loader),
[pico-launcher](https://github.com/LNH-team/pico-launcher), [firm-to-nds](https://github.com/amt911/firm-to-nds).
Each is pinned to an exact commit, so the same inputs give the same build. The list is in [docs/FACTS.md](docs/FACTS.md).

## Contributing

How the build works inside, the quality gates, updating component versions, and why BlocksDS is pinned:
[docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## License and credits

Each component has its own license; check the individual repositories. Thanks to LNH-team for DSpico,
Gericom for DSRomEncryptor and WRFUxxed, edo9300 for the firmware fork, and the BlocksDS team.
