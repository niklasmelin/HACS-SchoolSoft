"""Extract the install ZIP into a clean directory and run real HA loader tests there."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build import ROOT, build


def main():
    archive_path = build()
    with TemporaryDirectory(prefix="schoolsoft-install-") as temporary:
        install = Path(temporary)
        with ZipFile(archive_path) as archive:
            assert all(
                name.startswith("custom_components/schoolsoft/") for name in archive.namelist()
            )
            assert not any("demo.py" in name or ".storage" in name for name in archive.namelist())
            assert (
                archive.read("custom_components/schoolsoft/LICENSE")
                == (ROOT / "LICENSE").read_bytes()
            )
            archive.extractall(install)
        shutil.copytree(
            ROOT / "tests", install / "tests", ignore=shutil.ignore_patterns("__pycache__")
        )
        shutil.copy2(ROOT / "pyproject.toml", install / "pyproject.toml")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--tb=short",
                "--show-capture=no",
                "tests/test_integration.py",
            ],
            cwd=install,
            check=False,
        )
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
