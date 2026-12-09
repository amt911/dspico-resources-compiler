"""Static checks on the Dockerfile (nothing is built here)."""

import re
from pathlib import Path

DOCKERFILE = (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
X64_SHA512 = (
    "612bae8e90be6e69b65b904647b88a28d0d8c4d79ed4b208d9fdfa61ab34be57"
    "e6fd018ab46c3897dc08aad203380130e6af3e748f742a09aa11f8f189cab7e8"
)
ARM64_SHA512 = (
    "5b47e5f85c5841d1d189a264e133860d74307f48537232a03ac3bd39d2ba4141"
    "3a87bf27d7a74579e175d7456932c0841718103d69e1ebcf6539cf463c0f14ef"
)


def _stages() -> list[str]:
    return re.findall(r"^FROM\s+\S+\s+AS\s+(\S+)", DOCKERFILE, re.MULTILINE | re.IGNORECASE)


def test_dockerfile_has_no_sudo() -> None:
    assert not re.search(r"\bsudo\b", DOCKERFILE)


def test_base_pinned_by_digest() -> None:
    first = re.search(r"^FROM\s+(\S+)\s+AS\s+base\b", DOCKERFILE, re.MULTILINE)
    assert first is not None
    assert re.fullmatch(r"debian:bookworm-slim@sha256:[0-9a-f]{64}", first.group(1))


def test_stage_graph_and_last_stage_is_app() -> None:
    assert _stages() == ["base", "test", "toolchain", "app"]
    assert re.search(r"^FROM\s+toolchain\s+AS\s+app", DOCKERFILE, re.MULTILINE)


def test_dotnet_hashes_match_constraints() -> None:
    assert re.search(rf"amd64\)[^\n]*{X64_SHA512}", DOCKERFILE)
    assert re.search(rf"arm64\)[^\n]*{ARM64_SHA512}", DOCKERFILE)
    assert "sha512sum -c" in DOCKERFILE


def test_dotnet_hashes_are_not_overridable() -> None:
    assert not re.search(r"^ARG\s+\w*SHA512", DOCKERFILE, re.MULTILINE)


def test_layer_hygiene_no_recursive_chmod_or_chown_layers() -> None:
    runs = re.findall(r"^RUN\s+((?:.*\\\n)*.*)$", DOCKERFILE, re.MULTILINE)
    offenders = [r for r in runs if re.search(r"\b(chmod|chown)\s+-R\b", r) and "useradd" not in r]
    assert offenders == []


def test_pacman_cache_cleared_in_install_layer() -> None:
    install = [
        line
        for line in DOCKERFILE.splitlines()
        if "blocksds-toolchain toolchain-llvm-teak-llvm" in line
    ]
    assert len(install) == 1
    assert "pacman/cache" in install[0] or "-Scc" in install[0]
    assert "find /opt/wonderful ! -perm -o+r" in install[0]


def test_app_entrypoint_and_env() -> None:
    assert 'ENTRYPOINT ["python3", "-m", "dspico_build"]' in DOCKERFILE
    assert "PYTHONPATH=/opt/dspico" in DOCKERFILE
    assert "HOME=/tmp/home" in DOCKERFILE
