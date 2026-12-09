"""Package-level invariants."""

import ast
import re
import sys
from pathlib import Path

import dspico_build

PACKAGE_DIR = Path(dspico_build.__file__).parent


def test_version_is_semver() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", dspico_build.__version__)


def test_runtime_imports_stdlib_only() -> None:
    offenders: list[str] = []
    for source in PACKAGE_DIR.rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            offenders += [
                f"{source.name}: {n}"
                for n in names
                if n not in sys.stdlib_module_names and not n.startswith("dspico_build")
            ]
    assert not offenders, f"non-stdlib imports: {offenders}"
