#!/usr/bin/env python3
"""Render a branded 1280x720 thumbnail from a clean episode still."""
from __future__ import annotations

import argparse
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("background", type=Path, help="Clean 16:9 image without burned subtitles")
    parser.add_argument("output", type=Path)
    parser.add_argument("--brand", default="NHÀ MÌNH HAI NƠI")
    parser.add_argument("--line1", default="15 NĂM LÀM DÂU")
    parser.add_argument("--line2", default="Ở MỸ")
    parser.add_argument("--line3", default="BÀ CHỌN RỜI ĐI")
    parser.add_argument("--subline", default="TRỞ VỀ QUÊ, BẮT ĐẦU LẠI")
    args = parser.parse_args()

    if not args.background.is_file():
        parser.error(f"Background not found: {args.background}")
    if args.output.exists():
        parser.error(f"Output already exists; choose another path: {args.output}")

    app = QGuiApplication.instance() or QGuiApplication([])
    src = QImage(str(args.background))
    if src.isNull():
        parser.error(f"Could not read image: {args.background}")

    width, height = 1280, 720
    scaled = src.scaled(QSize(width, height), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
    crop_x = max(0, (scaled.width() - width) // 2)
    crop_y = max(0, (scaled.height() - height) // 2)
    image = scaled.copy(crop_x, crop_y, width, height).convertToFormat(QImage.Format.Format_ARGB32)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    # Darken only the text side and lower edge so the landscape remains visible.
    gradient = QLinearGradient(0, 0, 930, 0)
    gradient.setColorAt(0.0, QColor(7, 20, 34, 242))
    gradient.setColorAt(0.62, QColor(7, 20, 34, 205))
    gradient.setColorAt(1.0, QColor(7, 20, 34, 0))
    painter.fillRect(QRectF(0, 0, width, height), QBrush(gradient))

    bottom = QLinearGradient(0, 500, 0, height)
    bottom.setColorAt(0.0, QColor(7, 20, 34, 0))
    bottom.setColorAt(1.0, QColor(7, 20, 34, 115))
    painter.fillRect(QRectF(0, 500, width, 220), QBrush(bottom))

    gold = QColor("#E7BE70")
    cream = QColor("#FFF8E9")
    navy = QColor("#102236")

    # Brand capsule
    painter.setPen(QPen(gold, 2))
    painter.setBrush(QColor(7, 20, 34, 220))
    painter.drawRoundedRect(QRectF(62, 54, 315, 55), 16, 16)
    brand_font = QFont("Arial", QFont.Weight.Bold)
    brand_font.setPixelSize(23)
    painter.setFont(brand_font)
    painter.setPen(gold)
    painter.drawText(QRectF(78, 56, 285, 52), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, args.brand)

    def draw_line(text: str, x: int, baseline: int, size: int, color: QColor) -> None:
        font = QFont("Arial", QFont.Weight.Bold)
        font.setPixelSize(size)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        painter.setFont(font)
        painter.setPen(QPen(QColor(0, 0, 0, 145), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawText(x + 3, baseline + 4, text)
        painter.setPen(color)
        painter.drawText(x, baseline, text)

    draw_line(args.line1, 65, 258, 60, cream)
    draw_line(args.line2, 65, 378, 112, gold)
    painter.setPen(QPen(gold, 6))
    painter.drawLine(68, 415, 505, 415)
    draw_line(args.line3, 65, 523, 64, cream)

    sub_font = QFont("Arial", QFont.Weight.DemiBold)
    sub_font.setPixelSize(26)
    painter.setFont(sub_font)
    painter.setPen(cream)
    painter.drawText(QRectF(68, 570, 720, 50), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, args.subline)

    painter.setPen(QPen(QColor(255, 248, 233, 80), 1))
    painter.drawLine(64, 652, 500, 652)
    footer_font = QFont("Arial", QFont.Weight.Medium)
    footer_font.setPixelSize(16)
    painter.setFont(footer_font)
    painter.setPen(QColor(255, 248, 233, 205))
    painter.drawText(66, 682, "CHUYỆN NGƯỜI VIỆT XA XỨ")
    painter.end()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(args.output), "PNG"):
        parser.error(f"Could not write thumbnail: {args.output}")
    print(f"Created {args.output} ({width}x{height})")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
