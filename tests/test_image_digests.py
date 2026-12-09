"""Contract: every pinned base image digest is a multi-arch index (amd64 and arm64).

A digest copied from `docker pull` output on one machine is often that architecture's own
manifest. It builds there and fails on the other with `exec /bin/sh: exec format error`
(seen on the first arm64 CI run). Asks Docker Hub, so it needs network:
`scripts/gate.sh integration` runs it.
"""

import json
import re
import urllib.request
from pathlib import Path

import pytest

DOCKERFILE = (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
INDEX_TYPES = {
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
}
REQUIRED_ARCHES = {"amd64", "arm64"}


def pinned_images(dockerfile: str) -> list[tuple[str, str]]:
    """(Docker Hub repository, digest) for every `FROM image@sha256:...` line."""
    pins = []
    for ref in re.findall(r"^FROM\s+(\S+@sha256:[0-9a-f]{64})", dockerfile, re.MULTILINE):
        name, digest = ref.split("@")
        repo = name.split(":")[0].removeprefix("docker.io/")
        if "/" not in repo:
            repo = f"library/{repo}"
        pins.append((repo, digest))
    return pins


def test_pinned_images_parsing() -> None:
    text = "FROM debian:bookworm-slim@sha256:" + "a" * 64 + " AS base\nFROM base AS x\n"
    text += "FROM docker.io/skylyrac/blocksds:slim-v1.20.0@sha256:" + "b" * 64 + " AS b\n"
    assert pinned_images(text) == [
        ("library/debian", "sha256:" + "a" * 64),
        ("skylyrac/blocksds", "sha256:" + "b" * 64),
    ]


def test_every_from_line_is_pinned() -> None:
    external = re.findall(r"^FROM\s+(\S+)", DOCKERFILE, re.MULTILINE)
    stages = set(re.findall(r"\bAS\s+(\S+)", DOCKERFILE))
    unpinned = [ref for ref in external if ref not in stages and "@sha256:" not in ref]
    assert unpinned == []
    assert len(pinned_images(DOCKERFILE)) >= 2


def _manifest(repo: str, digest: str) -> tuple[str, dict[str, object]]:
    token_url = (
        f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    )
    with urllib.request.urlopen(token_url, timeout=30) as resp:  # noqa: S310 - fixed https URL
        token = json.load(resp)["token"]
    req = urllib.request.Request(
        f"https://registry-1.docker.io/v2/{repo}/manifests/{digest}",
        headers={"Authorization": f"Bearer {token}", "Accept": ", ".join(sorted(INDEX_TYPES))},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https URL
        return resp.headers.get("Content-Type", ""), json.load(resp)


@pytest.mark.network
@pytest.mark.parametrize(("repo", "digest"), pinned_images(DOCKERFILE))
def test_pinned_digest_is_a_multiarch_index(repo: str, digest: str) -> None:
    media_type, body = _manifest(repo, digest)
    assert media_type in INDEX_TYPES, f"{repo}@{digest} is a single-arch manifest ({media_type})"
    manifests = body.get("manifests", [])
    assert isinstance(manifests, list)
    arches = {m.get("platform", {}).get("architecture") for m in manifests}
    assert REQUIRED_ARCHES <= arches, f"{repo}@{digest} lacks {REQUIRED_ARCHES - arches}"
