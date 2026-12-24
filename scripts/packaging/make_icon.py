#!/usr/bin/env python3
"""Render gui/icons/app.svg into app.png and a multi-size app.ico."""

from __future__ import annotations

import os
from pathlib import Path
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QBuffer, QIODevice, QRectF
from PyQt6.QtGui import QGuiApplication, QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
ICONS_DIR = SCRIPTS_DIR / "gui" / "icons"
SVG_PATH = ICONS_DIR / "app.svg"
PNG_PATH = ICONS_DIR / "app.png"
ICO_PATH = ICONS_DIR / "app.ico"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(renderer: QSvgRenderer, size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0.0, 0.0, float(size), float(size)))
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("failed to encode PNG")
    data = bytes(buffer.data())
    buffer.close()
    return data


def dib_bytes(image: QImage) -> bytes:
    width, height = image.width(), image.height()
    header = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height * 2,
        1,
        32,
        0,
        width * height * 4,
        0,
        0,
        0,
        0,
    )
    pixels = bytearray()
    for y in range(height - 1, -1, -1):
        for x in range(width):
            color = image.pixelColor(x, y)
            pixels += bytes((color.blue(), color.green(),
                             color.red(), color.alpha()))
    mask_row = ((width + 31) // 32) * 4
    mask = bytes(mask_row * height)
    return header + bytes(pixels) + mask


def ico_bytes(renderer: QSvgRenderer) -> bytes:
    images: list[tuple[int, bytes]] = []
    for size in ICO_SIZES:
        image = render(renderer, size)
        data = png_bytes(image) if size >= 256 else dib_bytes(image)
        images.append((size, data))
    threshold = 6 + 16 * len(images)
    offset = threshold
    entries = bytearray()
    payload = bytearray()
    for size, data in images:
        width = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", width, width, 0, 0, 1, 32,
                               len(data), offset)
        payload += data
        offset += len(data)
    return struct.pack("<HHH", 0, 1, len(images)) + bytes(entries) + bytes(payload)


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    renderer = QSvgRenderer(str(SVG_PATH))
    if not renderer.isValid():
        print(f"Invalid SVG: {SVG_PATH}", file=sys.stderr)
        return 1
    PNG_PATH.write_bytes(png_bytes(render(renderer, 256)))
    ICO_PATH.write_bytes(ico_bytes(renderer))
    print(f"wrote {PNG_PATH}")
    print(f"wrote {ICO_PATH}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
