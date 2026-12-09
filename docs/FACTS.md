# Facts

Constants the code and the docs both rely on. When one changes, change it here and in the code in the
same PR; the code is the source of truth (`components.lock.json`, `dspico_build/inputs.py`,
`dspico_build/steps/sd_card.py`, `Dockerfile`). Why each was chosen: [FINDINGS](FINDINGS.md).

## Upstream components (`components.lock.json`, pinned 2026-12-09)

| name | url | branch | commit |
| --- | --- | --- | --- |
| dldi | https://github.com/LNH-team/dspico-dldi | develop | `8ba45f65690bc40d9279e663e1d89ca806451cc1` |
| bootloader | https://github.com/LNH-team/dspico-bootloader | develop | `29671d041fe2e497f8c39bae562e98d955afdbc5` |
| wrfuxxed | https://github.com/LNH-team/dspico-wrfuxxed | develop | `25e7d47f1854f367a902af6a15ed17edb262339f` |
| pico-loader | https://github.com/LNH-team/pico-loader | develop | `b9f923e59ddced0528e3bd4e2c4f7e00f69b4d60` |
| pico-launcher | https://github.com/LNH-team/pico-launcher | develop | `dc64a34cabe26a9ac12d5592ada2d729cdfc6328` |
| encryptor | https://github.com/Gericom/DSRomEncryptor | develop | `f44682e79a5657dec62682ef80649506f561f00e` |
| firm-to-nds | https://github.com/amt911/firm-to-nds | main | `375bb03812fcb7613ee94441cef475a95dcf5b4c` |
| firmware | https://github.com/edo9300/dspico-firmware | develop | `3818a427a3932f7345295cf022a2f606a4c40f33` |

`./build.sh -- update-lock` moves every pin to its branch head and prints the diff; the build itself never floats.

## Inputs (`dspico_build/inputs.py`)

| file under `inputs/` | size | SHA-1 |
| --- | --- | --- |
| `blowfish/biosnds7.rom` | 16384 B | `24f67bdea115a2c847c8813a262502ee1607b7df` |
| `blowfish/biosdsi7.rom` | 65536 B | `c7c7570bfe51c3c7c5da3b01331b94e7e7cb4f53` |
| `blowfish/ntrBlowfish.bin` | 4256 B | `84e467f2485078e401a17a5f231e3fe6e9686648` |
| `blowfish/twlBlowfish.bin` | 4096 B | `2dea11191f28c6cc1956dadb8941affd4b2b5102` |
| `wrfuxxed/dsimode.nds` | any | `2d65fb7a0c62a4f08954b98c95f42b804fccfd26` |
| `ntrboot/boot9strap_ntr.firm` | any | `26bf0b603ec1c72fa648b27c5d547de05d447748` |
| `ntrboot/default.gcd` | any | `eca89918bbff86090a43e67f2805d9743e2ac343` |

Wrong fixed size is an error; an unknown SHA-1 is a warning. NTR Blowfish (`biosnds7.rom` or
`ntrBlowfish.bin`) is required; TWL Blowfish missing is a warning.

## Features

ntrboot and WRFUxxed turn on when their inputs are present. `--ntrboot` / `--wrfuxxed` make the input
required (missing is an error); `ENABLE_NTRBOOT=1` / `ENABLE_WRFUXXED=1` mean the same flags. A partial
ntrboot set (firm only, or gcd only) warns, in the log and in `BUILD_INFO.json` `warnings`, and builds what it can.

## Firmware ROM slots (`dspico_build/steps/firmware.py`)

| slot in the firmware repo | source |
| --- | --- |
| `roms/default.nds` | the encrypted bootloader (always) |
| `roms/dsimode.nds`, `data/uartBufv060.bin` | `wrfuxxed/dsimode.nds`, the built WRFUxxed payload (WRFUxxed) |
| `roms/ntrboot.nds` | `boot9strap_ntr.firm` through firm-to-nds; or `default.gcd` when it is the only ntrboot input |
| `roms/ntrbootdsi.nds` | `default.gcd`, only together with `ntrboot.nds` |

## SD card (`REQUIRED_SD_PATHS`)

`_picoboot.nds`, `_pico/picoLoader7.bin`, `_pico/picoLoader9.bin`, `_pico/aplist.bin`,
`_pico/savelist.bin`, `_pico/patchlist.bin`. A missing one fails the build.

## Container

- Paths: `/inputs` (read-only), `/outputs`, `/cache` (named volume `dspico-cache`), `/work` (per run,
  deleted at the end). Output root `/outputs/dspico`, staging `/outputs/.dspico-staging-<run-id>`.
- `components.lock.json` is bind-mounted read-only at `/opt/dspico/components.lock.json` (read-write
  only for `update-lock`).
- Toolchain: BlocksDS 1.20.0 (`skylyrac/blocksds:slim-v1.20.0`, index digest in the `Dockerfile`),
  .NET SDK 9.0.321 (SHA-512 checked, per architecture). Only the base image (Debian bookworm-slim)
  is pinned by digest: `gcc-arm-none-eabi`, CMake and the other apt packages float within bookworm,
  so a rebuild later can pick up newer package versions. Versions of the run are written to
  `/etc/dspico-toolchain.txt` and into `BUILD_INFO.json`.
- Exit codes: 0 ok, 1 build/guard failure (`BuildError`, message names the missing or bad thing),
  2 launcher failure (no engine, bad option), 130 interrupted.
