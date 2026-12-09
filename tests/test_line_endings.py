"""Line endings: a Windows checkout must not turn the shell scripts into CRLF.

Git for Windows defaults to core.autocrlf=true; a CRLF `build.sh` dies in WSL or Git Bash
with `/bin/sh^M: bad interpreter`.
"""

from fnmatch import fnmatch
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "mutants", "graphify-out", "inputs", "outputs", ".superpowers"}


def lf_patterns(text: str) -> list[str]:
    """Patterns in a .gitattributes text that force LF in the working tree."""
    patterns = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 2 and not fields[0].startswith("#") and "eol=lf" in fields[1:]:
            patterns.append(fields[0])
    return patterns


def forced_lf(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch(path, p) or ("/" not in p and fnmatch(name, p)) for p in patterns)


def shebang_files() -> list[str]:
    found = []
    for path in REPO.rglob("*"):
        rel = path.relative_to(REPO)
        if rel.parts and rel.parts[0] in SKIP_DIRS or "__pycache__" in rel.parts:
            continue
        if path.is_file():
            with path.open("rb") as fh:
                if fh.read(2) == b"#!":
                    found.append(rel.as_posix())
    return found


def test_lf_pattern_parsing() -> None:
    text = "# comment eol=lf\n* text=auto eol=lf\n*.png binary\n"
    assert lf_patterns(text) == ["*"]
    assert forced_lf("tests/launchers/fake-engine", ["*"])
    assert forced_lf("scripts/gate.sh", ["*.sh"])
    assert not forced_lf("tests/launchers/fake-engine", ["*.sh"])


def test_every_script_is_checked_out_with_lf() -> None:
    attributes = REPO / ".gitattributes"
    assert attributes.is_file(), ".gitattributes is missing"
    patterns = lf_patterns(attributes.read_text())
    scripts = shebang_files()
    assert "build.sh" in scripts
    assert "tests/launchers/fake-engine" in scripts
    unprotected = [s for s in scripts if not forced_lf(s, patterns)]
    assert unprotected == [], f"not forced to LF by .gitattributes: {unprotected}"


TEXT_SUFFIXES = {".sh", ".ps1", ".py", ".json", ".md", ".yml", ".yaml", ".txt", ".toml", ".cfg"}
TEXT_NAMES = {"Dockerfile", ".gitattributes", ".gitignore", ".dockerignore"}


def text_files() -> list[str]:
    found = set(shebang_files())
    for path in REPO.rglob("*"):
        rel = path.relative_to(REPO)
        if rel.parts and rel.parts[0] in SKIP_DIRS or "__pycache__" in rel.parts:
            continue
        if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.name in TEXT_NAMES):
            found.add(rel.as_posix())
    return sorted(found)


def test_no_text_file_has_crlf() -> None:
    files = text_files()
    assert "build.ps1" in files and "Dockerfile" in files
    crlf = [f for f in files if b"\r\n" in (REPO / f).read_bytes()]
    assert crlf == []


def test_no_later_line_undoes_lf() -> None:
    """Git applies the last matching line: nothing may turn LF off again after the `*` rule."""
    lines = [ln.split() for ln in (REPO / ".gitattributes").read_text().splitlines()]
    rules = [f for f in lines if f and not f[0].startswith("#")]
    undo = [f for f in rules if any(a in ("-text", "eol=crlf", "text=false") for a in f[1:])]
    assert undo == []
