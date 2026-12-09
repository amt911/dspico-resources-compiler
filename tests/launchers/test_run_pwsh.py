"""Static checks for the host-side PowerShell test runner."""

import shutil
import subprocess
from pathlib import Path

RUN_PWSH = Path(__file__).resolve().parent / "run_pwsh.sh"


def test_run_pwsh_shellcheck_clean() -> None:
    shellcheck = shutil.which("shellcheck")
    assert shellcheck is not None, "shellcheck must be installed in the test image"
    proc = subprocess.run(
        [shellcheck, "-s", "sh", str(RUN_PWSH)], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stdout
