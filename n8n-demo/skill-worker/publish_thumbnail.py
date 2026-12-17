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
    left = design['photo_side'] == 'left'
    photo_x, text_x = (0, 650) if left else (660, 60)
    zoom = max(1, min(3, design['zoom']))
    scale = min(image.width() / 620, image.height() / 720) / zoom
    w, h = round(620 * scale), round(720 * scale)
    x = max(0, min(image.width() - w, round(image.width() * design['focus_x'] / 100 - w / 2)))
    y = max(0, min(image.height() - h, round(image.height() * design['focus_y'] / 100 - h / 2)))
    canvas = QImage(1280, 720, QImage.Format.Format_RGB32)
    canvas.fill(QColor(bg))
    painter = QPainter(canvas)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRect(photo_x, 0, 620, 720), image, QRect(x, y, w, h))
        edge = 620 if left else 660
        fade = QLinearGradient(edge, 0, edge + (-145 if left else 145), 0)
        fade.setColorAt(0, QColor(bg))
        fade.setColorAt(1, QColor('transparent'))
        painter.fillRect(QRect(475 if left else 660, 0, 145, 720), fade)
        lines = [line.strip().upper() for line in design['hook_lines']]
        top = 360 - 81 * len(lines)
        painter.fillRect(text_x, top - 22, 96, 8, QColor(accent))
        for index, line in enumerate(lines):
            font = QFont('Segoe UI')
            font.setWeight(QFont.Weight.Black)
            for size in range(112, 29, -2):
                font.setPixelSize(size)
                metrics = QFontMetrics(font)
                if metrics.horizontalAdvance(line) <= 560 and metrics.height() <= 154:
                    break
            else:
                raise ValueError('Chữ thumbnail quá dài')
            painter.setFont(font)
            painter.setPen(QColor(accent if index == len(lines) - 1 else '#fffaf3'))
            painter.drawText(QRect(text_x, top + index * 162, 570, 162),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
    finally:
        painter.end()
    if not canvas.save(output, 'JPEG', 93) or QImage(output).size() != canvas.size():
        raise ValueError('Không xuất được thumbnail 1280x720')


if __name__ == '__main__':
    app = QGuiApplication([])
    draw(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')), sys.argv[3])
