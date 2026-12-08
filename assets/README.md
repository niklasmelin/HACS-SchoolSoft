# SchoolSoft icon artwork

The playful schoolhouse mascot combines school, homework, and lunch. It was
created with the built-in image generation tool on 8 December 2026. No SchoolSoft
or Home Assistant logo was used as an input.

- `schoolsoft-icon-source.png`: the full-resolution generated RGBA master.
- `schoolsoft-icon-placeholder.png`: the previous neutral book icon, retained.
- `../custom_components/schoolsoft/brand/icon.png`: 256 × 256 HA export.
- `../custom_components/schoolsoft/brand/icon@2x.png`: 512 × 512 HA export.

The master keeps the generated transparency. The exports only resize it with
Lanczos resampling; they do not crop, recolor, or redraw the artwork. Both work
on light and dark HA themes. The master and this documentation stay outside the
installed integration. Artwork is distributed with the project's GPL-3.0-only
license.

To reproduce the HA exports, use Pillow (included in the project's HA development
environment):

```bash
.venv-ha/bin/python script/make_icon.py
```

## Generation prompt

```text
Use case: logo-brand.
Asset type: original square app icon for a Home Assistant school integration.
Primary request: combine school, homework, and lunch in one fun, welcoming image.
Subject: a cheerful little schoolhouse mascot with a pitched roof, a small clock, a doorway and a couple of broad windows. The schoolhouse has a warm playful smile. It holds an open homework notebook with a chunky pencil and a simple school lunch tray with a sandwich and an apple. These three main elements form ONE compact, balanced, unified icon, with each theme immediately recognizable.
Style: polished flat cartoon illustration, smooth bold outlines, rounded shapes, bright friendly colors, minimal shading, generous simple color areas. Playful and charming, with a clear silhouette that remains legible at 48 and 64 pixels.
Composition: centered square icon, all elements fully visible, about 8 percent clear padding around the artwork, no crop.
Background: genuinely transparent RGBA, no backdrop or tile, no cast shadow outside the silhouette.
Constraints: no letters, words, numbers, watermark, signature, brand logo, interface mockup, surrounding scenery, or tiny decorative details. Deliver one finished icon, not a grid of concepts.
```
