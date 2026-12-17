"""Typeset the visual layout returned by Codex using the existing Studio Qt runtime."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QLinearGradient, QPainter

COLORS = {'amber': ('#211810', '#ffd062'), 'mint': ('#092923', '#88f4cd'),
          'rose': ('#2f1222', '#ffa3b2'), 'sky': ('#101e34', '#86d9ff')}


def draw(source, design, output):
    image = QImage(source)
    if image.isNull():
        raise ValueError('Không đọc được ảnh gốc')
    bg, accent = COLORS[design['palette']]
    scale = min(image.width() / 620, image.height() / 720)
    w, h = round(620 * scale), round(720 * scale)
    x, y = (image.width() - w) // 2, (image.height() - h) // 2
    canvas = QImage(3840, 2160, QImage.Format.Format_RGB32)
    canvas.fill(QColor(bg))
    painter = QPainter(canvas)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRect(1980, 0, 1860, 2160), image, QRect(x, y, w, h))
        fade = QLinearGradient(1980, 0, 2415, 0)
        fade.setColorAt(0, QColor(bg))
        fade.setColorAt(1, QColor('transparent'))
        painter.fillRect(QRect(1980, 0, 435, 2160), fade)
        lines = [line.strip().upper() for line in design['hook_lines']]
        height = min(486, 1740 // len(lines))
        top = (2160 - height * len(lines)) // 2
        painter.fillRect(180, top - 66, 288, 24, QColor(accent))
        for index, line in enumerate(lines):
            font = QFont('Segoe UI')
            font.setWeight(QFont.Weight.Black)
            for size in range(336, 89, -6):
                font.setPixelSize(size)
                metrics = QFontMetrics(font)
                if metrics.horizontalAdvance(line) <= 1680 and metrics.height() <= height - 24:
                    break
            else:
                raise ValueError('Chữ thumbnail quá dài')
            painter.setFont(font)
            painter.setPen(QColor(accent if index == len(lines) - 1 else '#fffaf3'))
            painter.drawText(QRect(180, top + index * height, 1710, height),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
    finally:
        painter.end()
    if not canvas.save(output, 'JPEG', 93) or QImage(output).size() != canvas.size():
        raise ValueError('Không xuất được thumbnail 3840x2160')


if __name__ == '__main__':
    app = QGuiApplication([])
    draw(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')), sys.argv[3])
