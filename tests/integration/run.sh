#!/bin/sh
# Integration cases: the REAL ./build.sh against the built app image, stub inputs only.
# Host-side POSIX sh. Needs a container engine; the last case also needs network and takes minutes
# (real upstream clones plus the DLDI and bootloader builds). Never reads the repo's inputs/.
# Usage: tests/integration/run.sh      (prints PASS/FAIL per case, exits 1 on any FAIL)
set -u

# A host with these set would turn the stub builds into variant builds.
unset ENABLE_NTRBOOT ENABLE_WRFUXXED

repo=$(cd "$(dirname "$0")/../.." && pwd)
tmp=$(mktemp -d) || exit 1
if [ -z "$tmp" ] || [ ! -d "$tmp" ]; then
	echo "mktemp -d returned no directory" >&2
	exit 1
fi
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM
failures=0

fail() {
	echo "FAIL $1: $2"
	failures=$((failures + 1))
}
pass() { echo "PASS $1"; }

# fresh_dirs NAME: new empty inputs/outputs under $tmp, stub blowfish tables in inputs.
fresh_dirs() {
	export DSPICO_INPUTS="$tmp/$1/inputs" DSPICO_OUTPUTS="$tmp/$1/outputs"
	mkdir -p "$DSPICO_INPUTS/blowfish" "$DSPICO_OUTPUTS"
	head -c 16384 /dev/zero >"$DSPICO_INPUTS/blowfish/biosnds7.rom"
	head -c 65536 /dev/zero >"$DSPICO_INPUTS/blowfish/biosdsi7.rom"
	log="$tmp/$1/log"
}

# run_build ARGS...: runs build.sh, output in $log, exit status in $status.
run_build() {
	status=0
	"$repo/build.sh" "$@" >"$log" 2>&1 || status=$?
}

has() { grep -q -- "$1" "$log"; }

test_verify_inputs_warns_on_stub_hashes() {
	name=test_verify_inputs_warns_on_stub_hashes
	fresh_dirs verify
	run_build verify-inputs
	if [ "$status" -ne 0 ]; then
		fail "$name" "exit $status, expected 0"
	elif ! has "warning  blowfish/biosnds7.rom: SHA-1" || ! has "warning  blowfish/biosdsi7.rom: SHA-1"; then
		fail "$name" "expected a SHA-1 warning for both stub tables"
	else
		pass "$name"
	fi
}

test_wrong_size_bios_fails_loudly() {
	name=test_wrong_size_bios_fails_loudly
	fresh_dirs size
	head -c 100 /dev/zero >"$DSPICO_INPUTS/blowfish/biosnds7.rom"
	run_build build
	if [ "$status" -ne 1 ]; then
		fail "$name" "exit $status, expected 1"
	elif ! has "ERROR: blowfish/biosnds7.rom: expected 16384 bytes, found 100"; then
		fail "$name" "message does not name the file and sizes"
	elif has "\[1/8\]"; then
		fail "$name" "a build step started despite the bad input"
	else
		pass "$name"
	fi
}

test_required_ntrboot_without_inputs_fails() {
	name=test_required_ntrboot_without_inputs_fails
	fresh_dirs ntrboot
	run_build build --ntrboot
	if [ "$status" -ne 1 ]; then
		fail "$name" "exit $status, expected 1"
	elif ! has "ERROR: --ntrboot requires"; then
		fail "$name" "message does not explain the missing ntrboot inputs"
	else
		pass "$name"
	fi
}

# A full build from upstream with stub keys: the only end-to-end evidence for steps 4-8 on the
# pinned toolchain. NOTE: every artifact is built from zero-filled stub Blowfish tables, so
# NONE of them is bootable; this proves the pipeline runs and lays out the SD card, nothing more.
test_build_completes_with_stubs() {
	name=test_build_completes_with_stubs
	fresh_dirs full
	run_build build
	if [ "$status" -ne 0 ]; then
		fail "$name" "exit $status, expected 0; see the tail below"
		tail -n 25 "$log"
		return
	fi
	for step in "1/8] dldi" "2/8] bootloader" "3/8] encrypt" "8/8] sd_card"; do
		if ! has "\\[$step"; then
			fail "$name" "log lacks step [$step"
			return
		fi
	done
	out="$DSPICO_OUTPUTS/dspico"
	for rel in sd_card/_picoboot.nds sd_card/_pico/picoLoader7.bin sd_card/_pico/picoLoader9.bin \
		sd_card/_pico/aplist.bin sd_card/_pico/savelist.bin sd_card/_pico/patchlist.bin \
		firmware/DSpico.uf2 BUILD_INFO.json; do
		if [ ! -s "$out/$rel" ]; then
			fail "$name" "missing or empty output: $rel"
			return
		fi
	done
	if ! grep -q '"toolchain": "blocksds v1.20.0' "$out/BUILD_INFO.json"; then
		fail "$name" "BUILD_INFO.json does not name blocksds v1.20.0"
		return
	fi
	pass "$name"
}

# The feature paths on the real pinned upstream: WRFUxxed plus a gcd-only ntrboot set. Zero-filled
# stand-ins again, so nothing here boots; this proves the variant steps run, the firmware slots are
# filled as documented and BUILD_INFO.json says so.
test_build_with_wrfuxxed_and_ntrboot_gcd() {
	name=test_build_with_wrfuxxed_and_ntrboot_gcd
	fresh_dirs variants
	mkdir -p "$DSPICO_INPUTS/wrfuxxed" "$DSPICO_INPUTS/ntrboot"
	head -c 65536 /dev/zero >"$DSPICO_INPUTS/wrfuxxed/dsimode.nds"
	head -c 65536 /dev/zero >"$DSPICO_INPUTS/ntrboot/default.gcd"
	run_build -- build --wrfuxxed --ntrboot
	if [ "$status" -ne 0 ]; then
		fail "$name" "exit $status, expected 0; see the tail below"
		tail -n 25 "$log"
		return
	fi
	if ! has "\\[8/8\\] sd_card"; then
		fail "$name" "log lacks step [8/8] sd_card"
		return
	fi
	out="$DSPICO_OUTPUTS/dspico"
	info="$out/BUILD_INFO.json"
	for rel in wrfuxxed/uartBufv060.bin firmware/DSpico.uf2 sd_card/_picoboot.nds; do
		if [ ! -s "$out/$rel" ]; then
			fail "$name" "missing or empty output: $rel"
			return
		fi
	done
	for want in '"wrfuxxed": true' '"ntrboot_3ds": false' '"ntrboot_dsi": true' \
		'partial ntrboot set: default.gcd without boot9strap_ntr.firm' \
		'"roms/ntrboot.nds": "ntrboot/default.gcd"' \
		'"roms/dsimode.nds": "wrfuxxed/dsimode.nds"' \
		'"data/uartBufv060.bin": "built WRFUxxed payload"'; do
		if ! grep -q -F -- "$want" "$info"; then
			fail "$name" "BUILD_INFO.json lacks: $want"
			return
		fi
	done
	pass "$name"
}

# Both ntrboot inputs: firm_to_nds accepts a zero-filled stand-in for the firm (checked against the
# pinned upstream), so the converted slot and the DSi slot can both be asserted.
test_build_with_ntrboot_firm_and_gcd() {
	name=test_build_with_ntrboot_firm_and_gcd
	fresh_dirs ntrboot_both
	mkdir -p "$DSPICO_INPUTS/ntrboot"
	head -c 4096 /dev/zero >"$DSPICO_INPUTS/ntrboot/boot9strap_ntr.firm"
	head -c 65536 /dev/zero >"$DSPICO_INPUTS/ntrboot/default.gcd"
	run_build -- build --ntrboot
	if [ "$status" -ne 0 ]; then
		fail "$name" "exit $status, expected 0; see the tail below"
		tail -n 25 "$log"
		return
	fi
	if ! has "\\[8/8\\] sd_card"; then
		fail "$name" "log lacks step [8/8] sd_card"
		return
	fi
	info="$DSPICO_OUTPUTS/dspico/BUILD_INFO.json"
	for want in '"ntrboot_3ds": true' '"ntrboot_dsi": true' '"wrfuxxed": false' \
		'"roms/ntrboot.nds": "ntrboot/boot9strap_ntr.firm (converted)"' \
		'"roms/ntrbootdsi.nds": "ntrboot/default.gcd"'; do
		if ! grep -q -F -- "$want" "$info"; then
			fail "$name" "BUILD_INFO.json lacks: $want"
			return
		fi
	done
	if grep -q -F 'partial ntrboot set' "$info"; then
		fail "$name" "a complete ntrboot set produced a partial-set warning"
		return
	fi
	pass "$name"
}

# A failed run must leave the previous outputs alone.
test_failed_build_keeps_previous_outputs() {
	name=test_failed_build_keeps_previous_outputs
	fresh_dirs keep
	mkdir -p "$DSPICO_OUTPUTS/dspico"
	echo previous >"$DSPICO_OUTPUTS/dspico/SENTINEL"
	head -c 100 /dev/zero >"$DSPICO_INPUTS/blowfish/biosnds7.rom"
	run_build build
	if [ "$status" -ne 1 ]; then
		fail "$name" "exit $status, expected 1"
	elif [ "$(cat "$DSPICO_OUTPUTS/dspico/SENTINEL" 2>/dev/null)" != previous ]; then
		fail "$name" "previous outputs were not left untouched"
	else
		pass "$name"
	fi
}

test_verify_inputs_warns_on_stub_hashes
test_wrong_size_bios_fails_loudly
test_required_ntrboot_without_inputs_fails
test_failed_build_keeps_previous_outputs
test_build_completes_with_stubs
test_build_with_wrfuxxed_and_ntrboot_gcd
test_build_with_ntrboot_firm_and_gcd

if [ "$failures" -ne 0 ]; then
	echo "$failures integration case(s) failed" >&2
	exit 1
fi
