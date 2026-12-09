#!/bin/sh
# Quality gates. Host-side POSIX sh: builds the test image and runs each gate inside it.
# Usage: scripts/gate.sh unit|mutation|integration|pwsh|all
# Engine: DSPICO_ENGINE, else podman, else docker. `mutation` and `integration` are long: the
# caller wraps them in a memory cgroup (see AGENTS.md), e.g.
#   systemd-run --user --scope --quiet -p MemoryHigh=5G -p MemoryMax=6G -p MemorySwapMax=0 \
#     -- scripts/gate.sh mutation
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"

engine=${DSPICO_ENGINE:-}
if [ -z "$engine" ]; then
	if command -v podman >/dev/null 2>&1; then
		engine=podman
	else
		engine=docker
	fi
fi

test_image=dspico-test
min_coverage=80
core_floor=90
mutation_floor=60

build_test_image() {
	"$engine" build -q --target test -t "$test_image" "$repo" >/dev/null
}

# The image holds a copy of the repo at /src (COPY . /src), so gates need no bind mount.
in_image() {
	"$engine" run --rm "$test_image" "$@"
}

gate_unit() {
	build_test_image
	in_image sh -eu -c '
		export RUFF_CACHE_DIR=/tmp/ruff MYPY_CACHE_DIR=/tmp/mypy COVERAGE_FILE=/tmp/.coverage
		shellcheck -s sh build.sh scripts/gate.sh tests/integration/run.sh tests/launchers/run_pwsh.sh
		ruff check .
		ruff format --check .
		mypy --strict dspico_build tests
		python3 -m pytest -q --cov --cov-fail-under='"$min_coverage"'
		coverage json -q -o /tmp/coverage.json
		python3 scripts/coverage_floor.py /tmp/coverage.json '"$core_floor"'
	'
}

gate_mutation() {
	build_test_image
	# --max-children caps mutmut; the container is capped too (verify the cgroup once, see the report).
	# shellcheck disable=SC2016  # the script is for the container's shell, $rc expands there
	"$engine" run --rm --memory 5g --cpus 4 "$test_image" sh -eu -c '
		mutmut run --max-children 4 || { rc=$?; echo "mutmut run failed with exit code $rc" >&2; exit $rc; }
		mutmut results --all true > /tmp/results.txt
		python3 scripts/mutation_score.py /tmp/results.txt '"$mutation_floor"'
	'
}

gate_integration() {
	build_test_image
	# Contract with Docker Hub: every pinned base digest is a multi-arch index (needs network).
	in_image python3 -m pytest -q -p no:cacheprovider -m network tests/test_image_digests.py
	sh tests/integration/run.sh
}

gate_pwsh() {
	sh tests/launchers/run_pwsh.sh
}

case "${1:-}" in
unit) gate_unit ;;
mutation) gate_mutation ;;
integration) gate_integration ;;
pwsh) gate_pwsh ;;
all)
	gate_unit
	gate_pwsh
	gate_integration
	gate_mutation
	;;
*)
	echo "usage: scripts/gate.sh unit|mutation|integration|pwsh|all" >&2
	exit 2
	;;
esac
