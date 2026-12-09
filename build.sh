#!/bin/sh
# Host launcher: builds the DSpico build image if needed and runs the pipeline in it.
# POSIX sh only (Linux, macOS, WSL). Usage:
#   ./build.sh [--engine docker|podman] [--rebuild] [--] [pipeline args...]
#   ./build.sh test [pytest args...]
# Env: DSPICO_ENGINE, DSPICO_INPUTS (default ./inputs), DSPICO_OUTPUTS (default ./outputs),
#      ENABLE_WRFUXXED, ENABLE_NTRBOOT (forwarded when set), DSPICO_SELINUX_PATH (test hook).
set -eu

repo=$(cd "$(dirname "$0")" && pwd)
engine=${DSPICO_ENGINE:-}
rebuild=0

while [ $# -gt 0 ]; do
	case "$1" in
	--engine)
		[ $# -ge 2 ] || { echo "build.sh: --engine needs docker or podman" >&2; exit 2; }
		engine=$2
		shift 2
		;;
	--rebuild)
		rebuild=1
		shift
		;;
	--)
		shift
		break
		;;
	*) break ;;
	esac
done

have() { command -v "$1" >/dev/null 2>&1; }

if [ -n "$engine" ]; then
	have "$engine" || { echo "build.sh: requested engine '$engine' not found in PATH" >&2; exit 2; }
elif have docker; then
	engine=docker
elif have podman; then
	engine=podman
else
	cat >&2 <<'MSG'
build.sh: no container engine found. Install one of:
  Docker: https://docs.docker.com/get-docker/
  Podman: https://podman.io/docs/installation
MSG
	exit 2
fi

# A "docker" that is really the podman shim must get podman behaviour.
is_podman=0
case "$engine" in
*podman*) is_podman=1 ;;
*)
	case $("$engine" --version 2>&1 | tr '[:upper:]' '[:lower:]') in
	*podman*) is_podman=1 ;;
	esac
	;;
esac

version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$repo/dspico_build/__init__.py")
[ -n "$version" ] || { echo "build.sh: cannot read the version from dspico_build/__init__.py" >&2; exit 1; }
image="dspico-compiler:$version"

# Rotating the pipeline args behind an option prefix keeps every one of them a single word.
n=$#

if [ "${1:-}" = test ]; then
	shift
	"$engine" build --target test -t dspico-test "$repo"
	exec "$engine" run --rm dspico-test python3 -m pytest "$@"
fi

# Always build: the layer cache makes it a near no-op, and it keeps the baked-in code in step
# with the bind-mounted lock after a git pull. set -e aborts with the build's exit code.
if [ "$rebuild" = 1 ]; then
	"$engine" build --no-cache -t "$image" "$repo"
else
	echo "build.sh: updating image $image (use --rebuild for a full rebuild)" >&2
	"$engine" build -q -t "$image" "$repo" >/dev/null
fi

abs_dir() {
	mkdir -p "$1"
	(cd "$1" && pwd)
}

inputs=${DSPICO_INPUTS:-$repo/inputs}
[ -d "$inputs" ] || { echo "build.sh: inputs directory not found: $inputs" >&2; exit 1; }
inputs=$(cd "$inputs" && pwd)
outputs=$(abs_dir "${DSPICO_OUTPUTS:-$repo/outputs}")

selinux=${DSPICO_SELINUX_PATH:-/sys/fs/selinux}
relabel=
lock_relabel=
if [ "$is_podman" = 1 ] && [ -e "$selinux" ]; then
	relabel=Z # private label: only this container sees the user's inputs/outputs
	lock_relabel=z # shared label: the repo file is mounted by other containers too
fi

lock_mode=ro
[ "${1:-}" = update-lock ] && lock_mode=rw

host_os=$(uname -s)
# --init: tini is PID 1 and forwards SIGTERM (docker stop, Ctrl-C), so the pipeline cleans up.
set -- "$@" run --rm --init
if [ -t 0 ] && [ -t 1 ]; then
	set -- "$@" -it
fi
if [ "$is_podman" = 1 ]; then
	set -- "$@" --userns=keep-id
elif [ "$host_os" = Linux ]; then
	# Decide on the engine, not the kernel (WSL can run Docker Desktop or a native docker-ce).
	# Docker Desktop maps ownership itself and rootless docker's container root is the host user:
	# both get no --user. Any other engine on Linux/WSL runs as root unless told otherwise.
	engine_os=$("$engine" info --format '{{.OperatingSystem}}' 2>/dev/null) && info_os_ok=1 || info_os_ok=0
	engine_sec=$("$engine" info --format '{{.SecurityOptions}}' 2>/dev/null) && info_sec_ok=1 || info_sec_ok=0
	if [ "$info_os_ok" = 1 ] && [ "$info_sec_ok" = 1 ]; then
		case "$engine_os $engine_sec" in
		*"Docker Desktop"* | *rootless*) ;;
		*) set -- "$@" --user "$(id -u):$(id -g)" ;;
		esac
	else
		# "docker info" failed: fall back to the kernel rule (WSL is assumed to be Docker Desktop).
		case $(uname -r | tr '[:upper:]' '[:lower:]') in
		*microsoft*) ;;
		*) set -- "$@" --user "$(id -u):$(id -g)" ;;
		esac
	fi
fi
set -- "$@" -v "$inputs:/inputs:ro${relabel:+,$relabel}"
set -- "$@" -v "$outputs:/outputs${relabel:+:$relabel}"
set -- "$@" -v dspico-cache:/cache
set -- "$@" -v "$repo/components.lock.json:/opt/dspico/components.lock.json:$lock_mode${lock_relabel:+,$lock_relabel}"
[ -z "${ENABLE_WRFUXXED+x}" ] || set -- "$@" -e "ENABLE_WRFUXXED=$ENABLE_WRFUXXED"
[ -z "${ENABLE_NTRBOOT+x}" ] || set -- "$@" -e "ENABLE_NTRBOOT=$ENABLE_NTRBOOT"
set -- "$@" "$image"

# Move the options in front of the pipeline args they were appended after.
while [ "$n" -gt 0 ]; do
	set -- "$@" "$1"
	shift
	n=$((n - 1))
done
exec "$engine" "$@"
