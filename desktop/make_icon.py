"""
WHAT THIS FILE DOES:
Turns the lemur icon drawing (icon/lemur-icon.svg) into the PNG and .icns files
macOS uses for app icons. make_app.sh runs it; you only need to run it again if
you change the drawing.

  icon/lemur-1024.png  - a big transparent PNG (also used for the Dock icon at runtime)
  icon/Lemur.icns      - the Mac icon file (contains every size Finder and the Dock need)

It uses macOS's own image system (AppKit), which understands SVG drawings.
"""

import shutil
import subprocess
from pathlib import Path

from AppKit import NSBitmapImageRep, NSCalibratedRGBColorSpace, NSGraphicsContext, NSImage, NSPNGFileType
from Foundation import NSMakeRect

HERE = Path(__file__).resolve().parent / "icon"
SVG = HERE / "lemur-icon.svg"
PNG = HERE / "lemur-1024.png"
ICNS = HERE / "Lemur.icns"


def render(size: int, out: Path):
    """Draw the SVG onto a transparent square image of `size` pixels and save it as PNG."""
    image = NSImage.alloc().initWithContentsOfFile_(str(SVG))
    if image is None:
        raise SystemExit("macOS couldn't read the SVG drawing.")
    bitmap = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, NSCalibratedRGBColorSpace, 0, 0
    )
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap))
    image.drawInRect_(NSMakeRect(0, 0, size, size))
    NSGraphicsContext.restoreGraphicsState()
    out.write_bytes(bytes(bitmap.representationUsingType_properties_(NSPNGFileType, {})))


def main():
    render(1024, PNG)
    # An .iconset folder holds every size macOS wants; `iconutil` packs it into one .icns file.
    iconset = HERE / "Lemur.iconset"
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir()
    for size in (16, 32, 128, 256, 512):
        render(size, iconset / f"icon_{size}x{size}.png")
        render(size * 2, iconset / f"icon_{size}x{size}@2x.png")
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ICNS)], check=True)
    shutil.rmtree(iconset)
    print(f"Made {PNG.name} and {ICNS.name}")


if __name__ == "__main__":
    main()
