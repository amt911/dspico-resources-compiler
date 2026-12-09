# Hardware checklist

The final gate. A green build, green gates and a stub-input run say nothing about whether the artifacts
boot (see [real-environment verification](agents/real-environment-verification.md)). The person holding
the hardware and the real inputs runs this and reports each line.

Setup: your own dumps in `inputs/` (see the README table), a DSpico, a microSD card formatted as in the
README, a DS / DS Lite / DSi / 3DS as listed per line. Write the commit from
`outputs/dspico/BUILD_INFO.json` next to your result.

- [ ] **Inputs verify.** `./build.sh -- verify-inputs` prints `ok` for every file you supplied, no
  `error` lines. A `warning ... SHA-1 ... does not match` means your dump differs from the known one:
  note it, the build may still work.
- [ ] **Build completes from a clean image.** `./build.sh --rebuild` ends at `[8/8] sd_card` with exit
  code 0, and `outputs/dspico/sd_card/` contains `_picoboot.nds` and `_pico/` (with `picoLoader7.bin`,
  `picoLoader9.bin`, `aplist.bin`, `savelist.bin`, `patchlist.bin`).
- [ ] **Firmware flashes.** Hold BOOTSEL, plug the DSpico in, copy `outputs/dspico/firmware/DSpico.uf2`
  to the drive that appears. Expected: the drive disappears and the DSpico reboots.
- [ ] **Launcher boots on a DS or DS Lite.** SD card holding the copied `sd_card/` contents, DSpico in
  slot 1, power on. Expected: Pico Launcher appears and lists a ROM from `roms/`.
- [ ] **A game starts from the launcher.** Pick a `.nds` ROM. Expected: it boots (this exercises
  `_pico/picoLoader7.bin` and `picoLoader9.bin` and the DLDI driver reading the SD).
- [ ] **ntrboot path** *(only if `inputs/ntrboot/` holds `boot9strap_ntr.firm` and/or `default.gcd`)*.
  Build with `./build.sh -- build --ntrboot`. In `outputs/dspico/BUILD_INFO.json`, `features` says
  `ntrboot_3ds` / `ntrboot_dsi` as expected and `firmware_slots` names the ntrboot slot(s):
  `roms/ntrboot.nds` (from the converted `boot9strap_ntr.firm`, or from `default.gcd` when that is the
  only file) and `roms/ntrbootdsi.nds` (from `default.gcd`, when both files are present). Then DSpico
  powered by USB first and the console started with the ntrboot sequence. Expected: the 3DS (with
  `boot9strap_ntr.firm`) or the DSi (with `default.gcd`) runs the ntrboot payload as in
  [3ds.hacks.guide](https://3ds.hacks.guide/ntrboot) / [dsi.cfw.guide](https://dsi.cfw.guide/). If you
  supplied only `default.gcd`, the build warns (`partial ntrboot set`) and that ROM is served on both
  consoles: check both.
- [ ] **WRFUxxed path** *(only if `inputs/wrfuxxed/dsimode.nds` is present)*. Build with
  `./build.sh -- build --wrfuxxed`. `outputs/dspico/wrfuxxed/uartBufv060.bin` exists, and
  `firmware_slots` in `BUILD_INFO.json` lists `roms/dsimode.nds` and `data/uartBufv060.bin`. Then an
  unmodified DSi or 3DS, DSpico in slot 1. Expected: the exploit runs and Pico Launcher auto-boots.
- [ ] **Normal play still works after ntrboot.** The same `DSpico.uf2` serves play and ntrboot; check
  the launcher still boots after a ntrboot run.

Report: pass/fail per line, console model, the `BUILD_INFO.json` commits and toolchain line. A failed
line with the console's screen colour (blue = SD mount, red = Pico Loader, see README troubleshooting)
is enough to start from.
