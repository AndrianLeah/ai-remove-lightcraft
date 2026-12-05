# AI Remove icon

AI Remove uses a frontal portrait of a raccoon. Its dark mask recalls the photo masks the plug-in works with. The natural-history engraving uses ink `#0b0b0c`, ivory `#efe9dc` and yellow `#f5c518`.

| Size | Artwork |
| --- | --- |
| 16–22 px | [Compact](airemove-compact.svg) · broad shapes and the main fur markings |
| 24–96 px | [Intermediate](airemove-intermediate.svg) · more open engraving in the cheeks and chest |
| 128–1024 px | [Detailed](airemove.svg) · the full engraving |

[VectorCraft source](airemove.vectorcraft) with an artboard for each version. The SVGs use a 512 × 512 viewBox with 112-unit rounded corners. The macOS export adds a transparent margin around the tile. Windows and Linux use the full-size tile.

## The `.airemove` project icon

The document icon sets the raccoon tile on an ivory sheet with a folded corner shaded `#d6ccb6`. Its [VectorCraft source](airemove-project.vectorcraft) contains three artboards. The [compact design](airemove-project-small.svg) has a larger tile and a heavier page outline for 16–32 px. The [intermediate design](airemove-project-intermediate.svg) is used at 48–128 px. The [detailed design](airemove-project.svg) is used at 256 px and up.

## Export the icons

After updating the app SVGs, regenerate the project SVGs and the platform icons from this directory. The exporter requires `resvg-py` and Pillow.

```bash
python source/project_icon.py airemove.svg airemove-project.svg
python source/project_icon.py airemove-intermediate.svg airemove-project-intermediate.svg
python source/project_icon.py airemove-compact.svg airemove-project-small.svg small
python build_icons.py
```

The build writes the app and project ICOs for Windows, ICNS files for macOS and the `hicolor` icons for Linux. It also writes `airemove-256.png` for the application window. Pass `app` or `project` to `build_icons.py` to build one icon family.

## Marketing artwork

The seated raccoon uses the same head paths as the detailed icon, with the coat engraving joined in VectorCraft. The artwork has a transparent background and uses the ink and ivory from the icon. [VectorCraft source](../marketing/raccoon.vectorcraft) · [SVG](../marketing/raccoon.svg) · [Lossless WebP](../marketing/raccoon.webp)
