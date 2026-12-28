import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("module", ["app.worker", "app.main", "app.schemas"])
def test_module_imports_on_its_own(module):
    # A new interpreter on purpose: here, other tests have already imported the app,
    # which would hide circular imports.
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        capture_output=True,
        text=True,
        env=os.environ,
    )

    assert result.returncode == 0, result.stderr
