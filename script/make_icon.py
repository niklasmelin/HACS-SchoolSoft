"""Export the generated master at Home Assistant's standard brand icon sizes."""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets/schoolsoft-icon-source.png"
DESTINATION = ROOT / "custom_components/schoolsoft/brand"
SIZES = {"icon.png": 256, "icon@2x.png": 512}


def main():
    with Image.open(SOURCE) as artwork:
        if artwork.format != "PNG" or artwork.width != artwork.height:
            raise SystemExit("The icon master must be a square PNG")
        if artwork.mode != "RGBA" or artwork.getchannel("A").getextrema() != (0, 255):
            raise SystemExit("The icon master must preserve its transparent RGBA background")
        DESTINATION.mkdir(exist_ok=True)
        for name, size in SIZES.items():
            artwork.resize((size, size), Image.Resampling.LANCZOS).save(
                DESTINATION / name, optimize=True
            )


if __name__ == "__main__":
    main()
