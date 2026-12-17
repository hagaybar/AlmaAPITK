"""The package ships a PEP 561 ``py.typed`` marker (#300).

Without the marker, editors and type checkers ignore the library's inline type
hints. These tests check that the marker exists in the source tree and that the
built wheel contains it.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

import almaapitk

REPO_ROOT = Path(__file__).resolve().parents[2]
MARKER_IN_WHEEL = "almaapitk/py.typed"


def test_py_typed_marker_exists_next_to_package() -> None:
    marker = Path(almaapitk.__file__).parent / "py.typed"
    assert marker.is_file(), "src/almaapitk/py.typed is missing"


@pytest.mark.skipif(shutil.which("poetry") is None, reason="poetry not on PATH")
def test_built_wheel_contains_py_typed(tmp_path: Path) -> None:
    result = subprocess.run(  # noqa: S603 - fixed argv, no user input
        ["poetry", "build", "--format", "wheel", "--output", str(tmp_path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout

    wheels = list(tmp_path.glob("almaapitk-*.whl"))
    assert len(wheels) == 1, f"expected one wheel, found {wheels}"
    with zipfile.ZipFile(wheels[0]) as wheel:
        assert MARKER_IN_WHEEL in wheel.namelist()
