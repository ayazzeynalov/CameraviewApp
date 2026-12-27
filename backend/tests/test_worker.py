import os
import subprocess
import sys


def test_worker_module_imports_on_its_own():
    # A new interpreter on purpose: here, other tests have already imported the app,
    # which would hide circular imports.
    result = subprocess.run(
        [sys.executable, "-c", "import app.worker"],
        capture_output=True,
        text=True,
        env=os.environ,
    )

    assert result.returncode == 0, result.stderr
