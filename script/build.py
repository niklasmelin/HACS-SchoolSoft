"""Build a reproducible installation ZIP containing only integration runtime files."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "schoolsoft"


def build():
    version = json.loads((INTEGRATION / "manifest.json").read_text())["version"]
    destination = ROOT / "dist" / f"schoolsoft-{version}.zip"
    destination.parent.mkdir(exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(INTEGRATION.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix not in {".py", ".json", ".yaml", ".png"} and path.name != "LICENSE":
                continue
            if "__pycache__" in path.parts or path.is_symlink():
                continue
            info = ZipInfo(path.relative_to(ROOT).as_posix(), date_time=(2026, 12, 8, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    return destination


if __name__ == "__main__":
    print(build())
