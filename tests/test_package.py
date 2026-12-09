"""Package-level invariants."""

import ast
import re
import sys
from pathlib import Path

import dspico_build

PACKAGE_DIR = Path(dspico_build.__file__).parent


def test_version_is_semver() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", dspico_build.__version__)


def third_party_imports(source: str, filename: str = "<src>") -> list[str]:
    """Top-level modules imported by `source` that are neither stdlib nor dspico_build."""
    offenders: list[str] = []
    for node in ast.walk(ast.parse(source, filename=filename)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module.split(".")[0]]
        offenders += [n for n in names if n not in sys.stdlib_module_names and n != "dspico_build"]
    return offenders


def test_runtime_imports_stdlib_only() -> None:
    offenders = [
        f"{source.name}: {name}"
        for source in PACKAGE_DIR.rglob("*.py")
        for name in third_party_imports(source.read_text(encoding="utf-8"), str(source))
    ]
    assert not offenders, f"non-stdlib imports: {offenders}"


def test_stdlib_check_rejects_third_party() -> None:
    assert third_party_imports("import requests") == ["requests"]
    assert third_party_imports("from dspico_buildx import y") == ["dspico_buildx"]
    assert third_party_imports("import os\nfrom dspico_build.errors import BuildError") == []
