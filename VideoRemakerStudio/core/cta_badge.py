# -*- coding: utf-8 -*-
"""
Hiệu ứng Nút Kêu Gọi (CTA Badge): SUBSCRIBE -> LIKE -> FOLLOW -> SHARE lật như khối hộp 3D.
Dùng chung cho Editor (xem trước) và VideoMixer (xuất clip nền trong suốt rồi lặp vô hạn).
"""

import math
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPolygonF, QTransform

# Kích thước 1 mặt nhãn (pixel khung 1920x1080) và khoảng chừa cho phối cảnh khi lật
FACE_W, FACE_H = 250, 54
PAD_X, PAD_Y = 16, 26
CANVAS_W, CANVAS_H = FACE_W + PAD_X * 2, FACE_H + PAD_Y * 2

# Vị trí mặc định: góc trên bên phải giống video mẫu CapCut
DEFAULT_X = 1920 - 36 - FACE_W - PAD_X
DEFAULT_Y = 87 - PAD_Y

HOLD_SEC = 0.55          # Đứng yên mỗi nhãn
FLIP_SEC = 0.30          # Thời gian lật sang nhãn kế
FPS = 30
CAMERA_DIST = 4.0 * FACE_H   # Càng nhỏ phối cảnh càng mạnh

RED, BLUE = QColor(240, 18, 18), QColor(18, 128, 245)
FACES = [("SUBSCRIBE", RED, None), ("LIKE", BLUE, "like"), ("FOLLOW", RED, None), ("SHARE", BLUE, "share")]
STEP_SEC = HOLD_SEC + FLIP_SEC
CYCLE_SEC = STEP_SEC * len(FACES)
RENDER_VERSION = 1   # Tăng khi đổi kiểu vẽ để bỏ cache clip cũ


def _icon_like(p: QPainter, x: float, cy: float, s: float):
    """Ngón cái giơ lên (s = chiều cao icon)"""
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, cy - s * 0.12, s * 0.22, s * 0.6), s * 0.04, s * 0.04)  # cổ tay
    hand = QPainterPath()
    hx = x + s * 0.28
    hand.moveTo(hx, cy - s * 0.1)
    hand.lineTo(hx + s * 0.2, cy - s * 0.38)
    hand.lineTo(hx + s * 0.26, cy - s * 0.5)
    hand.quadTo(hx + s * 0.4, cy - s * 0.52, hx + s * 0.38, cy - s * 0.32)
    hand.lineTo(hx + s * 0.34, cy - s * 0.14)
    hand.lineTo(hx + s * 0.66, cy - s * 0.14)
    hand.quadTo(hx + s * 0.78, cy - s * 0.12, hx + s * 0.74, cy)
    hand.lineTo(hx + s * 0.66, cy + s * 0.4)
    hand.quadTo(hx + s * 0.63, cy + s * 0.48, hx + s * 0.55, cy + s * 0.48)
    hand.lineTo(hx, cy + s * 0.48)
    hand.closeSubpath()
    p.fillPath(path, Qt.white)
    p.fillPath(hand, Qt.white)


def _icon_share(p: QPainter, x: float, cy: float, s: float):
    """Mũi tên cong chia sẻ"""
    path = QPainterPath()
    path.moveTo(x, cy + s * 0.42)
    path.quadTo(x + s * 0.1, cy - s * 0.18, x + s * 0.62, cy - s * 0.16)
    path.lineTo(x + s * 0.62, cy - s * 0.42)
    path.lineTo(x + s * 1.05, cy)
    path.lineTo(x + s * 0.62, cy + s * 0.42)
    path.lineTo(x + s * 0.62, cy + s * 0.14)
    path.quadTo(x + s * 0.2, cy + s * 0.1, x, cy + s * 0.42)
    path.closeSubpath()
    p.fillPath(path, Qt.white)


def _render_face(text: str, color: QColor, icon) -> QImage:
    img = QImage(FACE_W * 2, FACE_H * 2, QImage.Format_ARGB32_Premultiplied)  # vẽ x2 cho nét mịn khi biến dạng
    img.fill(color)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(2, 2)
    font = QFont("Segoe UI")
    font.setPixelSize(int(FACE_H * 0.6))
    font.setWeight(QFont.Black)
    p.setFont(font)
    fm = p.fontMetrics()
    icon_w = FACE_H * 0.62 if icon else 0
    gap = FACE_H * 0.08 if icon else 0
    total = fm.horizontalAdvance(text) + gap + icon_w
    x0 = (FACE_W - total) / 2
    base = (FACE_H + fm.capHeight()) / 2
    p.setPen(Qt.white)
    p.drawText(QPointF(x0, base), text)
    ix, cy, s = x0 + fm.horizontalAdvance(text) + gap, FACE_H / 2 - FACE_H * 0.02, FACE_H * 0.52
    if icon == "like":
        _icon_like(p, ix, cy, s * 1.05)
    elif icon == "share":
        _icon_share(p, ix, cy, s)
    p.end()
    return img


_face_cache = None


def _faces():
    global _face_cache
    if _face_cache is None:
        _face_cache = [_render_face(*f) for f in FACES]
    return _face_cache


def _ease(x: float) -> float:
    """Lật nhanh rồi hơi nảy quá đà khi dừng (giống CapCut)"""
    c1 = 1.4
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def _project(y: float, z: float, x: float):
    """Chiếu phối cảnh: mặt trước (z = FACE_H/2) giữ đúng kích thước gốc"""
    k = (CAMERA_DIST - FACE_H / 2) / (CAMERA_DIST - z)
    return QPointF(CANVAS_W / 2 + x * k, CANVAS_H / 2 + y * k)


def _face_quad(theta: float, offset: float):
    """4 góc (TL, TR, BR, BL) của 1 mặt hộp sau khi xoay quanh trục ngang (theta rad).
    offset = 0 là mặt đang ở phía trước, offset = 90° là mặt nằm dưới đáy (sắp lật lên)."""
    a = theta - offset
    h2, w2 = FACE_H / 2, FACE_W / 2
    pts = []
    for (u, v) in [(-w2, -h2), (w2, -h2), (w2, h2), (-w2, h2)]:
        # Mặt phẳng trước: y = v, z = h2 -> xoay quanh trục X: mặt cũ đi lên, mặt mới từ dưới lên
        y = v * math.cos(a) - h2 * math.sin(a)
        z = v * math.sin(a) + h2 * math.cos(a)
        pts.append(_project(y, z, u))
    facing = math.cos(a) > 0.02
    return pts, facing


def render_frame(t: float, k: float = 1.0) -> QImage:
    """Khung hình tại thời điểm t (giây), nền trong suốt, kích thước CANVAS_W x CANVAS_H (x k khi xuất 4K: vẽ to, không phóng ảnh nhỏ)"""
    faces = _faces()
    step = int(t // STEP_SEC)
    local = t - step * STEP_SEC
    cur = step % len(FACES)
    nxt = (cur + 1) % len(FACES)
    prog = 0.0 if local < HOLD_SEC else _ease(min(1.0, (local - HOLD_SEC) / FLIP_SEC))
    theta = prog * math.pi / 2

    img = QImage(round(CANVAS_W * k), round(CANVAS_H * k), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    base = QTransform.fromScale(k, k)

    draws = []
    for idx, offset in ((cur, 0.0), (nxt, math.pi / 2)):
        quad, facing = _face_quad(theta, offset)
        if facing:
            depth = math.cos(theta - offset)
            draws.append((depth, idx, quad))
    for depth, idx, quad in sorted(draws):   # mặt xa vẽ trước
        src = faces[idx]
        tr = QTransform()
        if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(src.width(), 0), QPointF(src.width(), src.height()), QPointF(0, src.height())]),
                                 QPolygonF(quad), tr):
            p.setTransform(tr * base)
            p.drawImage(0, 0, src)
            # Mặt nghiêng tối đi một chút cho có khối
            shade = int((1 - depth) * 90)
            if shade > 0:
                p.fillRect(QRectF(0, 0, src.width(), src.height()), QColor(0, 0, 0, shade))
            p.resetTransform()
    p.end()
    return img


def build_badge_clip(out_path: Path, ffmpeg: str = "ffmpeg", k: float = 1.0) -> bool:
    """Xuất 1 vòng lặp hoàn chỉnh ra .mov nền trong suốt (qtrle). Có cache theo RENDER_VERSION. k: hệ số phóng (4K = 2)."""
    out_path = Path(out_path)
    if out_path.exists():
        return True
    frame_dir = out_path.with_suffix("")
    frame_dir.mkdir(parents=True, exist_ok=True)
    n = round(CYCLE_SEC * FPS)
    for i in range(n):
        render_frame(i / FPS, k).save(str(frame_dir / f"f_{i:04d}.png"))
    tmp_path = out_path.with_name(out_path.stem + "_tmp" + out_path.suffix)
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(frame_dir / "f_%04d.png"),
           "-c:v", "qtrle", "-pix_fmt", "argb", str(tmp_path)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for f in frame_dir.glob("f_*.png"):
        try: f.unlink()
        except OSError: pass
    try: frame_dir.rmdir()
    except OSError: pass
    if tmp_path.exists() and tmp_path.stat().st_size > 0:
        tmp_path.replace(out_path)
    return out_path.exists()
