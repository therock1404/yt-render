# -*- coding: utf-8 -*-
"""
Module Template Editor (Mini Canva) - Bản V12.2 MASTER UNLOCKED
- Tích hợp Live Preview Animation (60FPS).
- Tháo xích giới hạn kéo thả: Cho phép kéo ảnh tràn viền, giấu ngoài góc màn hình thoải mái.
- Đảo luồng Load Template: Sửa triệt để lỗi "nhảy" vị trí khi mở lại do va chạm viền.
- Đặt mặc định kích thước (Scale) 100%, Slider mở rộng 0% -> 300%.
- Thêm Module Nhạc nền (BGM) với thanh kéo âm lượng.
- Nút "Đồng bộ TẤT CẢ" (Apply to All) siêu tốc cho toàn bộ hàng đợi.
"""

import json
import os
import math
import random
import subprocess
import shutil
import re
import hashlib
import threading
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QGraphicsScene, 
    QGraphicsView, QGraphicsItem, QColorDialog, QFileDialog, 
    QMessageBox, QLabel, QSlider, QWidget, QListWidget, QListWidgetItem,
    QCheckBox, QFontComboBox, QGraphicsTextItem, QInputDialog,
    QGroupBox, QGraphicsPixmapItem, QComboBox, QLineEdit, QGraphicsRectItem,
    QTabWidget, QGridLayout
)
from PySide6.QtCore import Qt, QPointF, QRectF, QUrl, QTimer, QSizeF, QObject, Signal
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtGui import QFontDatabase, QRawFont, QTransform, QColor, QFont, QPixmap, QPen, QBrush, QPainter, QPainterPath, QFontMetrics, QFontMetricsF, QRadialGradient

from core.video_mixer import SUB_MARGIN_LR, SUB_BOX_PAD, TEXT_PAD, SUBTITLE_DEFAULTS, app_font_files
from core import cta_badge
from gui.pipeline_worker import DEFAULT_TEMPLATE_NAME, DEFAULT_TEMPLATE_PATH, sanitize_title, story_title, template_path_for

# ==========================================
# KHỐI LOGIC: CÁC ĐỐI TƯỢNG TRÊN CANVAS
# ==========================================

_app_fonts_registered = False

SUB_SAMPLE_VI = "Đây là subtitle mẫu, phụ đề hiển thị trên video. Nếu câu quá dài nó sẽ tự động rớt xuống dòng để không bị đâm toạc màn hình!"
SUB_SAMPLE_EN = "This is a sample subtitle shown on the video. If a line is too long it wraps to the next line automatically!"


def font_supports(font: QFont, text: str) -> bool:
    """Font có đủ ký tự (gồm cả dạng VIẾT HOA) hay không"""
    raw = QRawFont.fromFont(font)
    return all(raw.supportsCharacter(ord(c)) for c in set(text + text.upper()) if c.strip())

# Nút Phát/Tạm dừng (cùng cỡ chữ với nút IMPORT ở cửa sổ chính)
PLAY_BTN_STYLE = "background-color: #28a745; color: white; font-weight: bold; font-size: 13px;"
PAUSE_BTN_STYLE = "background-color: #ffc107; color: black; font-weight: bold; font-size: 13px;"


def register_app_fonts():
    """Nạp font trong thư mục fonts/ của tool vào Qt (để chọn được trong Editor, không cần cài vào Windows)"""
    global _app_fonts_registered
    if _app_fonts_registered:
        return
    for _, path in app_font_files():
        QFontDatabase.addApplicationFont(path)
    _app_fonts_registered = True


def make_font(family, px, bold=True):
    """Font theo PIXEL (giống FFmpeg) - cỡ point phụ thuộc DPI/scale màn hình nên canvas lệch video."""
    f = QFont(family)
    f.setPixelSize(max(1, int(round(px))))
    f.setBold(bold)
    return f

def ass_font(family, ass_size):
    """libass coi Fontsize = ascent + descent của font (không phải cỡ em) -> quy đổi để canvas khớp video."""
    m = QFontMetricsF(make_font(family, 1000))
    h = m.ascent() + m.descent()
    return make_font(family, ass_size * 1000.0 / h if h > 0 else ass_size)

def draw_selection(painter, rect):
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#00aaff"), 3, Qt.DashLine))
    painter.drawRect(rect)

class SubtitlePlaceholderItem(QGraphicsItem):
    def __init__(self, scene_width, scene_height):
        super().__init__()
        self.scene_width = scene_width
        self.scene_height = scene_height

        self.text = SUB_SAMPLE_VI
        D = SUBTITLE_DEFAULTS
        self.font_family = D["font_family"]
        self.font_size = D["font_size"]
        self.font = ass_font(self.font_family, self.font_size)
        self.margin_bottom = D["margin_bottom"]
        self.border_px = D["border_px"]
        self.uppercase = D["uppercase"]
        self.letter_spacing = D["letter_spacing"]  # px giãn chữ (= trường Spacing của ASS)
        self.font.setLetterSpacing(QFont.AbsoluteSpacing, self.letter_spacing)
        
        self.color_text = QColor(D["color_text"])
        self.color_border = QColor(D["color_border"])
        self.color_bg = QColor(D["color_bg"])
        self.bg_opacity_pct = D["bg_opacity"]
        self.bg_opacity = int(self.bg_opacity_pct * 255 / 100)
        self.bg_enabled = D["bg_enabled"]
        
        self.lines = []
        self.line_height = 0
        self.text_y = 0
        
        self.setZValue(9999)
        self.setPos(0, 0)
        # Bấm vào khung Sub trên canvas để chỉnh style Sub (không cho kéo: vị trí do Margin đáy quyết định)
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self._update_rect()

    def _update_rect(self):
        # Font không có chữ tiếng Việt (vd: Bebas Neue) -> câu mẫu tiếng Anh, tránh chữ có dấu bị lấy từ font khác
        self.text = SUB_SAMPLE_VI if font_supports(self.font, SUB_SAMPLE_VI) else SUB_SAMPLE_EN
        metrics = QFontMetrics(self.font)
        words = (self.text.upper() if self.uppercase else self.text).split()
        self.lines = []
        current_line = []
        max_width = self.scene_width - 2 * SUB_MARGIN_LR

        for word in words:
            test_line = " ".join(current_line + [word])
            if metrics.horizontalAdvance(test_line) > max_width and current_line:
                self.lines.append(" ".join(current_line))
                current_line = [word]
            else:
                current_line.append(word)
        if current_line: self.lines.append(" ".join(current_line))
            
        self.line_height = metrics.height()
        total_height = len(self.lines) * self.line_height
        self.text_y = self.scene_height - self.margin_bottom - total_height
        
        max_line_width = max([metrics.horizontalAdvance(l) for l in self.lines] + [0])
        pad = SUB_BOX_PAD
        self.box_rect = QRectF((self.scene_width - max_line_width)/2 - pad, self.text_y - pad, max_line_width + 2*pad, total_height + 2*pad)
        self.prepareGeometryChange()
        self.bounding_rect = self.box_rect.adjusted(-self.border_px - 4, -self.border_px - 4, self.border_px + 4, self.border_px + 4)

    def boundingRect(self): return self.bounding_rect

    def paint(self, painter, option, widget):
        painter.setRenderHint(QPainter.Antialiasing)
        if self.bg_enabled:
            bg_color = QColor(self.color_bg)
            bg_color.setAlpha(self.bg_opacity)
            painter.setBrush(QBrush(bg_color))
            painter.setPen(Qt.NoPen)
            # Nền vuông góc giống hệt hộp nền libass trên video
            painter.drawRect(self.box_rect)

        path = QPainterPath()
        metrics = QFontMetrics(self.font)
        y_offset = self.text_y + metrics.ascent()
        
        for line in self.lines:
            line_width = metrics.horizontalAdvance(line)
            x_offset = (self.scene_width - line_width) / 2
            path.addText(x_offset, y_offset, self.font, line)
            y_offset += self.line_height

        if self.border_px > 0:
            pen = QPen(self.color_border, self.border_px * 2)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

        painter.fillPath(path, QBrush(self.color_text))
        if self.isSelected():
            draw_selection(painter, self.box_rect)

    def set_letter_spacing(self, px):
        self.letter_spacing = px
        self.font.setLetterSpacing(QFont.AbsoluteSpacing, px)
        self._update_rect()
        self.update()

    def set_uppercase(self, on):
        self.uppercase = bool(on)
        self._update_rect()
        self.update()

    def update_style(self, font_name, size, border, margin, c_txt, c_brd, c_bg, bg_en, bg_op):
        self.font_family = font_name
        self.font_size = size
        self.font = ass_font(font_name, size)
        self.font.setLetterSpacing(QFont.AbsoluteSpacing, self.letter_spacing)
        self.border_px = border
        self.margin_bottom = margin
        if c_txt: self.color_text = c_txt
        if c_brd: self.color_border = c_brd
        if c_bg: self.color_bg = c_bg
        self.bg_enabled = bg_en
        self.bg_opacity_pct = bg_op
        self.bg_opacity = int(bg_op * 255 / 100)
        self._update_rect()
        self.update()

class VignetteItem(QGraphicsRectItem):
    def __init__(self, w, h, z_index):
        super().__init__(0, 0, w, h)
        grad = QRadialGradient(w/2, h/2, math.hypot(w/2, h/2))
        grad.setColorAt(0, QColor(0, 0, 0, 0))
        grad.setColorAt(0.85, QColor(0, 0, 0, 0))
        grad.setColorAt(1, QColor(0, 0, 0, 76))
        self.setBrush(QBrush(grad))
        self.setPen(QPen(Qt.NoPen))
        self.setZValue(z_index) 
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        
        self.media_type = "vignette"
        self.file_path = ""
        self.scale_pct = 100
        self.effect_type = "none"
        self.effect_intensity = 50
        self.base_x = 0
        self.base_y = 0
        self.blend_mode = "normal"
        self.chroma_key = "none"
        self.is_loop = False

    def update_scale(self, pct):
        self.scale_pct = pct
        self.setScale(pct / 100.0)
        self.setTransformOriginPoint(0, 0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            new_pos = value
            x = max(-2000.0, min(new_pos.x(), 4000.0))
            y = max(-2000.0, min(new_pos.y(), 3000.0))
            return QPointF(x, y)
        return super().itemChange(change, value)

class BadgeItem(QGraphicsRectItem):
    """Nút SUBSCRIBE/LIKE/FOLLOW/SHARE lật 3D (vẽ bằng core.cta_badge, giống hệt lúc Render)"""
    def __init__(self, z_index):
        super().__init__(0, 0, cta_badge.CANVAS_W, cta_badge.CANVAS_H)
        self.setZValue(z_index)
        self.setPen(QPen(Qt.NoPen))
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)

        self.media_type = "cta_badge"
        self.file_path = ""
        self.scale_pct = 100
        self.effect_type = "none"
        self.effect_intensity = 50
        self.base_x = cta_badge.DEFAULT_X
        self.base_y = cta_badge.DEFAULT_Y
        self.blend_mode = "normal"
        self.chroma_key = "none"
        self.is_loop = True
        self.t = 0.0

    def set_time(self, t):
        self.t = t
        self.update()

    def paint(self, painter, option, widget):
        painter.drawImage(0, 0, cta_badge.render_frame(self.t))
        if self.isSelected():
            painter.setPen(QPen(QColor(0, 200, 255), 2, Qt.DashLine))
            painter.drawRect(self.rect())

    def update_scale(self, pct):
        self.scale_pct = pct
        self.setScale(pct / 100.0)
        self.setTransformOriginPoint(0, 0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            new_pos = value
            x = max(-2000.0, min(new_pos.x(), 4000.0))
            y = max(-2000.0, min(new_pos.y(), 3000.0))
            return QPointF(x, y)
        return super().itemChange(change, value)

class WaveformItem(QGraphicsRectItem):
    def __init__(self, w, h, z_index):
        super().__init__(0, 0, 800, 150)
        self.setZValue(z_index)
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        
        self.media_type = "waveform"
        self.file_path = ""
        self.scale_pct = 100
        self.effect_type = "none"
        self.effect_intensity = 50
        self.base_x = 0
        self.base_y = 0
        self.blend_mode = "screen"
        self.chroma_key = "none"
        self.is_loop = False
        self.t = 0.0
        
    def set_time(self, t):
        self.t = t
        self.update()
        
    def paint(self, painter, option, widget):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 200), 3))
        
        for x in range(0, 800, 10):
            val1 = math.sin(x * 0.05 + self.t * 15)
            val2 = math.cos(x * 0.1 - self.t * 10)
            val3 = math.sin(x * 0.02 + self.t * 20)
            
            amp = abs(val1 * 0.5 + val2 * 0.3 + val3 * 0.2) * 130 + 15
            
            y1 = 75 - amp / 2
            y2 = 75 + amp / 2
            painter.drawLine(x, int(y1), x, int(y2))

    def update_scale(self, pct):
        self.scale_pct = pct
        self.setScale(pct / 100.0)
        self.setTransformOriginPoint(0, 0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            new_pos = value
            x = max(-2000.0, min(new_pos.x(), 4000.0))
            y = max(-2000.0, min(new_pos.y(), 3000.0))
            return QPointF(x, y)
        return super().itemChange(change, value)

class CustomTextItem(QGraphicsItem):
    def __init__(self, text, z_index):
        super().__init__()
        self.text = text
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(z_index)
        # Cỡ chữ lưu theo PIXEL = đúng tham số fontsize của FFmpeg drawtext
        self.font_family = "Arial"
        self.font_px = 50
        self.font_obj = make_font(self.font_family, self.font_px)
        self.color_text = QColor("white")
        self.on_text_edited = None  # Editor gắn callback để cập nhật tên trong danh sách layer

        self.effect_type = "none"
        self.effect_intensity = 50
        self.base_x = 0
        self.base_y = 0
        self.border_color = "#000000"
        self.border_px = 0
        self.bg_color = "#000000"
        self.bg_opacity = 0
        self._update_rect()

    def _update_rect(self):
        metrics = QFontMetrics(self.font_obj)
        self.prepareGeometryChange()
        self.box_rect = QRectF(0, 0, metrics.horizontalAdvance(self.text) + 2*TEXT_PAD, metrics.height() + 2*TEXT_PAD)
        # Viền chữ vẽ tràn ra ngoài khung -> nới bounding để không bị cắt/lem khi kéo
        b = self.border_px + 4
        self.bounding_rect = self.box_rect.adjusted(-b, -b, b, b)

    def boundingRect(self): return self.bounding_rect
    def font(self): return self.font_obj
    def defaultTextColor(self): return self.color_text
    def toPlainText(self): return self.text

    def set_style(self, family=None, px=None, color=None, border_color=None, border_px=None, bg_color=None, bg_opacity=None):
        if family is not None: self.font_family = family
        if px is not None: self.font_px = int(px)
        if color is not None: self.color_text = QColor(color)
        if border_color is not None: self.border_color = QColor(border_color).name()
        if border_px is not None: self.border_px = int(border_px)
        if bg_color is not None: self.bg_color = QColor(bg_color).name()
        if bg_opacity is not None: self.bg_opacity = int(bg_opacity)
        self.font_obj = make_font(self.font_family, self.font_px)
        self._update_rect()
        self.update()

    def set_text(self, text):
        self.text = text
        self._update_rect()
        self.update()

    def setDefaultTextColor(self, color):
        self.set_style(color=color)

    def paint(self, painter, option, widget):
        painter.setRenderHint(QPainter.Antialiasing)
        if self.bg_opacity > 0:
            bg = QColor(self.bg_color)
            bg.setAlpha(int(self.bg_opacity * 255 / 100))
            painter.setBrush(QBrush(bg))
            painter.setPen(Qt.NoPen)
            painter.drawRect(self.box_rect)  # drawtext box=1 là hình chữ nhật vuông góc

        path = QPainterPath()
        metrics = QFontMetrics(self.font_obj)
        path.addText(TEXT_PAD, metrics.ascent() + TEXT_PAD, self.font_obj, self.text)

        if self.border_px > 0:
            pen = QPen(QColor(self.border_color), self.border_px * 2)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

        painter.fillPath(path, QBrush(self.color_text))
        if self.isSelected():
            draw_selection(painter, self.box_rect)

    def mouseDoubleClickEvent(self, event):
        text, ok = QInputDialog.getText(None, "Sửa Chữ", "Nội dung chữ:", text=self.text)
        if ok and text:
            self.set_text(text)
            if self.on_text_edited: self.on_text_edited(self)
        event.accept()

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            new_pos = value
            x = max(-2000.0, min(new_pos.x(), 4000.0))
            y = max(-2000.0, min(new_pos.y(), 3000.0))
            return QPointF(x, y)
        return super().itemChange(change, value)

class MediaLayerItem(QGraphicsPixmapItem):
    def __init__(self, file_path, z_index, editor_window):
        super().__init__()
        self.file_path = file_path
        self.editor_window = editor_window 
        self.scale_pct = 100 
        self.media_type = "image"
        
        self.effect_type = "none"
        self.effect_intensity = 50
        self.base_x = 0
        self.base_y = 0
        self.blend_mode = "normal"
        self.chroma_key = "none"
        self.is_loop = False
        
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(z_index)
        self.setAcceptHoverEvents(True)

        if file_path.lower().endswith(('.mp4', '.mov', '.avi', '.mkv', '.gif')):
            if file_path.lower().endswith('.gif'):
                self.media_type = "image"
                temp_thumb = os.path.join(editor_window.temp_dir, f"thumb_{Path(file_path).stem}.png")
                if not os.path.exists(temp_thumb):
                    subprocess.run(['ffmpeg', '-y', '-i', file_path, '-vframes', '1', temp_thumb], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                pixmap = QPixmap(temp_thumb)
            else:
                self.media_type = "video"
                temp_thumb = os.path.join(editor_window.temp_dir, f"thumb_{Path(file_path).stem}.jpg")
                if not os.path.exists(temp_thumb):
                    subprocess.run(['ffmpeg', '-y', '-i', file_path, '-vframes', '1', '-q:v', '2', temp_thumb], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                pixmap = QPixmap(temp_thumb)
        else:
            pixmap = QPixmap(file_path)
            
        self.setPixmap(pixmap)
        self.update_scale(self.scale_pct)

    def update_scale(self, pct):
        self.prepareGeometryChange()  # ô kéo đổi cỡ theo scale -> báo Qt vẽ lại khung bao
        self.scale_pct = pct
        self.setScale(pct / 100.0)
        self.setTransformOriginPoint(0, 0)

    # --- KÉO GÓC / LĂN CHUỘT ĐỂ ĐỔI KÍCH THƯỚC (giống Canva) ---
    HANDLE_PX = 30  # cỡ ô kéo trên khung 1920x1080, không đổi theo scale ảnh

    def _set_scale_from_ui(self, pct):
        pct = int(max(5, min(500, pct)))
        # Đi qua thanh Scale để bảng điều khiển và ảnh luôn khớp nhau
        slider = getattr(self.editor_window, "sl_scale", None)
        if slider is not None and self.isSelected():
            slider.setValue(pct)
        else:
            self.update_scale(pct)

    def _handle_rects(self):
        r = QRectF(self.pixmap().rect())
        hs = self.HANDLE_PX / max(self.scale(), 0.01)
        return [QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs)
                for pt in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight())]

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.isSelected() and self.flags() & QGraphicsItem.ItemIsMovable:
            painter.setPen(QPen(QColor(0, 160, 255), 2 / max(self.scale(), 0.01)))
            painter.setBrush(QBrush(Qt.white))
            for rect in self._handle_rects():
                painter.drawRect(rect)

    def shape(self):
        # Ô kéo nhô ra ngoài mép ảnh vẫn bấm trúng được
        path = super().shape()
        if self.isSelected():
            for rect in self._handle_rects():
                path.addRect(rect)
        return path

    def boundingRect(self):
        r = super().boundingRect()
        hs = self.HANDLE_PX / max(self.scale(), 0.01)
        return r.adjusted(-hs, -hs, hs, hs) if self.isSelected() else r

    def mousePressEvent(self, event):
        self._resizing = None
        if self.isSelected() and self.flags() & QGraphicsItem.ItemIsMovable:
            for i, rect in enumerate(self._handle_rects()):
                if rect.contains(event.pos()):
                    pr = self.pixmap().rect()
                    corners = [pr.topLeft(), pr.topRight(), pr.bottomLeft(), pr.bottomRight()]
                    # Góc đối diện đứng yên làm điểm neo
                    anchor_local = QPointF(corners[3 - i])
                    anchor_scene = self.mapToScene(anchor_local)
                    d = event.scenePos() - anchor_scene
                    self._resizing = {
                        "anchor_local": anchor_local,
                        "anchor_scene": anchor_scene,
                        "start_dist": max(1.0, math.hypot(d.x(), d.y())),
                        "start_pct": self.scale_pct,
                    }
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        rs = getattr(self, "_resizing", None)
        if rs:
            d = event.scenePos() - rs["anchor_scene"]
            pct = rs["start_pct"] * math.hypot(d.x(), d.y()) / rs["start_dist"]
            self.prepareGeometryChange()
            self._set_scale_from_ui(pct)
            # Giữ góc đối diện đứng yên
            self.setPos(self.pos() + rs["anchor_scene"] - self.mapToScene(rs["anchor_local"]))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self, "_resizing", None):
            self._resizing = None
            self.base_x, self.base_y = self.x(), self.y()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def hoverMoveEvent(self, event):
        on_handle = self.isSelected() and any(r.contains(event.pos()) for r in self._handle_rects())
        self.setCursor(Qt.SizeFDiagCursor if on_handle else Qt.ArrowCursor)
        super().hoverMoveEvent(event)

    def wheelEvent(self, event):
        if self.isSelected() and self.flags() & QGraphicsItem.ItemIsMovable:
            self.prepareGeometryChange()
            self._set_scale_from_ui(self.scale_pct + (5 if event.delta() > 0 else -5))
            event.accept()
            return
        super().wheelEvent(event)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedChange:
            self.prepareGeometryChange()  # khung bao đổi khi hiện/ẩn ô kéo
        if change == QGraphicsItem.ItemPositionChange and self.scene():
            new_pos = value
            x = max(-2000.0, min(new_pos.x(), 4000.0))
            y = max(-2000.0, min(new_pos.y(), 3000.0))
            return QPointF(x, y)
        return super().itemChange(change, value)

class _BgPreviewSignals(QObject):
    ready = Signal(str, str)  # (đường dẫn clip, đường dẫn ảnh tĩnh)


BG_PREVIEW_SEC = 15


def _build_bg_preview(src: Path, temp_dir: Path, signals):
    """Cắt 15s video nền và xử lý y hệt lúc Render (video dọc -> 2 lớp nền mờ). Có cache."""
    clip, still = "", ""
    try:
        from core.video_mixer import VideoMixer, video_encode_args, FFMPEG_CREATIONFLAGS, bg_zoom_from_config
        try:   # nền demo khớp zoom & căn chỉnh đang chọn ở tab Trạm trộn
            with open("config.json", "r", encoding="utf-8") as f:
                zoom = bg_zoom_from_config(json.load(f))
            # Mục bật ngẫu nhiên mỗi cảnh -> demo dùng giá trị giữa khoảng
            for name, attr in (("zoom", "bg_zoom"), ("offx", "bg_offset_x"), ("offy", "bg_offset_y")):
                if zoom.pop(f"bg_{name}_random", False):
                    zoom[attr] = (zoom[f"bg_{name}_rand_min"] + zoom[f"bg_{name}_rand_max"]) // 2
        except (OSError, ValueError):
            zoom = {}
        mixer = VideoMixer("", str(temp_dir), logger=lambda m: None, **zoom)
        vf, _ = mixer.background_filter(src)
        key = hashlib.md5(f"{src}|{vf}".encode("utf-8")).hexdigest()[:12]
        clip_p, still_p = temp_dir / f"editor_bg_{key}.mp4", temp_dir / f"editor_bg_{key}.jpg"
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if not clip_p.exists():
            dur = mixer._get_media_duration(src)
            start = max(0.0, min(dur * 0.2, dur - BG_PREVIEW_SEC))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", str(BG_PREVIEW_SEC), "-i", str(src),
                            "-vf", vf, "-r", "30", *video_encode_args(final=False), "-an", str(clip_p)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FFMPEG_CREATIONFLAGS)
        if clip_p.exists() and not still_p.exists():
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(clip_p), "-frames:v", "1", "-q:v", "3", str(still_p)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=no_win)
        clip = str(clip_p.resolve()) if clip_p.exists() else ""
        still = str(still_p.resolve()) if still_p.exists() else ""
    except Exception:
        pass
    signals.ready.emit(clip, still)


# ==========================================
# CỬA SỔ GIAO DIỆN CHÍNH
# ==========================================
class TemplateEditor(QDialog):
    def __init__(self, parent=None, template_save_path="video_template.json", video_preview_path="", background_dir=""):
        super().__init__(parent)
        self.background_dir = background_dir

        self.template_save_path = template_save_path
        # Tên truyện (Audio.mp3 / Audio_da_cat.mp3 -> lấy tên thư mục truyện)
        story_name = story_title(video_preview_path) if video_preview_path else Path(template_save_path).stem.replace("template_", "")
        self.setWindowTitle(f"Studio Layer: {story_name} (Chuẩn YouTube 16:9)")
        self.resize(1450, 850) 
        
        self.canvas_width = 1920
        self.canvas_height = 1080
        
        self.temp_dir = Path("_work_temp")
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        
        self.layers_data = {}
        self.row_labels = {}
        self.layer_counter = 0
        self.current_z_index = 100 
        self.sample_video_path = video_preview_path
        
        # Tạo timer trước khi nạp template (_toggle_preview dùng tới nó)
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._animation_tick)

        register_app_fonts()
        self._setup_ui()
        self._load_initial_template()
        self._detect_sample_video()
        self._start_bg_preview()

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # --- LEFT: CANVAS ---
        canvas_container = QWidget()
        canvas_layout = QVBoxLayout(canvas_container)
        canvas_layout.setContentsMargins(8, 8, 0, 8)
        
        self.scene = QGraphicsScene(0, 0, self.canvas_width, self.canvas_height)
        
        bg_rect = self.scene.addRect(0, 0, self.canvas_width, self.canvas_height, QPen(Qt.NoPen), QBrush(QColor("#2d2d2d")))
        bg_rect.setZValue(-999)
        
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        
        self.video_item = QGraphicsVideoItem()
        self.video_item.setSize(QSizeF(self.canvas_width, self.canvas_height))
        self.video_item.setZValue(-990)
        self.scene.addItem(self.video_item)
        self.player.setVideoOutput(self.video_item)

        # Nền demo: 1 đoạn video nền đã xử lý giống lúc Render (ảnh tĩnh + phát lặp không tiếng khi Preview)
        self.bg_still_item = QGraphicsPixmapItem()
        self.bg_still_item.setZValue(-995)
        self.scene.addItem(self.bg_still_item)
        self.bg_player = QMediaPlayer(self)
        self.bg_player.setLoops(QMediaPlayer.Infinite)
        self.bg_video_item = QGraphicsVideoItem()
        self.bg_video_item.setSize(QSizeF(self.canvas_width, self.canvas_height))
        self.bg_video_item.setZValue(-993)
        self.bg_video_item.setVisible(False)
        self.scene.addItem(self.bg_video_item)
        self.bg_player.setVideoOutput(self.bg_video_item)
        self.bg_preview_path = None
        
        self.view = QGraphicsView(self.scene)
        self.view.setStyleSheet("border: 1px solid #b0b0b0; background-color: #1e1e1e;")
        self.view.setRenderHint(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        # Luôn thấy trọn khung 1920x1080 (trước đây chỉ fit 1 lần lúc khung chưa có kích thước -> bị cắt/thanh cuộn)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        canvas_layout.addWidget(self.view)
        
        h_timeline = QHBoxLayout()
        self.lbl_time_curr = QLabel("00:00")
        self.lbl_time_curr.setStyleSheet("font-family: Consolas;")
        
        self.slider_timeline = QSlider(Qt.Horizontal)
        
        self.lbl_time_total = QLabel("00:00")
        self.lbl_time_total.setStyleSheet("font-family: Consolas;")
        
        h_timeline.addWidget(self.lbl_time_curr)
        h_timeline.addWidget(self.slider_timeline)
        h_timeline.addWidget(self.lbl_time_total)
        canvas_layout.addLayout(h_timeline)
        
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.slider_timeline.sliderMoved.connect(self._set_position)
        
        self.btn_play_preview = QPushButton("▶️ PHÁT MẪU && XEM HIỆU ỨNG LIVE")
        self.btn_play_preview.setMinimumHeight(35)
        self.btn_play_preview.setStyleSheet(PLAY_BTN_STYLE)
        self.btn_play_preview.clicked.connect(self._toggle_preview)
        canvas_layout.addWidget(self.btn_play_preview)
        
        self.sub_item = SubtitlePlaceholderItem(self.canvas_width, self.canvas_height)
        self.scene.addItem(self.sub_item)
        
        # --- RIGHT: PANEL (giao diện sáng, cùng bộ màu với cửa sổ chính) ---
        control_panel = QWidget()
        control_panel.setFixedWidth(390)
        cp_layout = QVBoxLayout(control_panel)
        cp_layout.setContentsMargins(8, 8, 8, 8)
        cp_layout.setSpacing(6)

        self.tabs = QTabWidget()
        cp_layout.addWidget(self.tabs, stretch=1)
        D = SUBTITLE_DEFAULTS

        # ===== TAB 1: PHỤ ĐỀ =====
        tab_sub = QWidget()
        l_tab_sub = QVBoxLayout(tab_sub)
        l_tab_sub.setContentsMargins(6, 6, 6, 6)

        grp_sub = QGroupBox("💬 Style subtitle")
        self.grp_sub = grp_sub
        l_sub = QVBoxLayout(grp_sub)
        l_sub.setSpacing(4)

        h_font = QHBoxLayout()
        lbl_font = QLabel("Font:")
        lbl_font.setFixedWidth(85)
        h_font.addWidget(lbl_font)
        self.cb_font = QFontComboBox()
        self.cb_font.setCurrentFont(QFont(D["font_family"]))
        self.cb_font.currentFontChanged.connect(self._sync_subtitle)
        h_font.addWidget(self.cb_font, stretch=1)
        l_sub.addLayout(h_font)

        self.sl_size = self._make_slider(l_sub, "Cỡ chữ:", 20, 150, D["font_size"], "px")
        self.sl_border = self._make_slider(l_sub, "Viền:", 0, 15, D["border_px"], "px")
        self.sl_margin = self._make_slider(l_sub, "Cách đáy:", 10, 500, D["margin_bottom"], "px")

        h_color = QHBoxLayout()
        lbl_color = QLabel("Màu:")
        lbl_color.setFixedWidth(85)
        h_color.addWidget(lbl_color)
        self.btn_c_text = self._make_color_btn(h_color, "Chữ", D["color_text"])
        self.btn_c_border = self._make_color_btn(h_color, "Viền", D["color_border"])
        self.btn_c_bg = self._make_color_btn(h_color, "Nền", D["color_bg"])
        l_sub.addLayout(h_color)

        h_bg = QHBoxLayout()
        self.chk_upper = QCheckBox("VIẾT HOA")
        self.chk_upper.setChecked(D["uppercase"])
        self.chk_upper.stateChanged.connect(lambda st: self.sub_item.set_uppercase(bool(st)))
        h_bg.addWidget(self.chk_upper)
        self.chk_bg = QCheckBox("Hộp nền sau chữ")
        self.chk_bg.setChecked(D["bg_enabled"])
        self.chk_bg.stateChanged.connect(self._sync_subtitle)
        h_bg.addWidget(self.chk_bg)
        h_bg.addStretch()
        l_sub.addLayout(h_bg)
        self.sl_opacity = self._make_slider(l_sub, "Độ đậm nền:", 0, 100, D["bg_opacity"], "%")

        btn_demo_style = QPushButton("🎬 Áp kiểu phụ đề Demo (Bebas Neue vàng, viền đen)")
        btn_demo_style.setStyleSheet("background-color: #f39c12; color: white; font-weight: bold; padding: 5px;")
        btn_demo_style.clicked.connect(self._apply_demo_sub_style)
        l_sub.addWidget(btn_demo_style)
        l_tab_sub.addWidget(grp_sub)

        grp_whisper = QGroupBox("🤖 Nhận diện giọng nói (Whisper)")
        l_whisper = QVBoxLayout(grp_whisper)
        l_whisper.setSpacing(4)
        self.chk_run_whisper = QCheckBox("Bật tạo phụ đề tự động")
        self.chk_run_whisper.stateChanged.connect(lambda: self.sub_item.setVisible(self.chk_run_whisper.isChecked()))
        # Mặc định theo nút "Bật Phụ đề" ở màn hình chính (trước đây cứng False -> template mới tắt Sub)
        parent_cfg = getattr(self.parent(), "config", {}) or {}
        self.chk_run_whisper.setChecked(bool(parent_cfg.get("run_whisper", True)))
        # setChecked không phát tín hiệu nếu trạng thái không đổi -> đồng bộ tay để khung sub mẫu không hiện sai
        self.sub_item.setVisible(self.chk_run_whisper.isChecked())
        l_whisper.addWidget(self.chk_run_whisper)

        h_whisper = QHBoxLayout()
        lbl_model = QLabel("Model:")
        lbl_model.setFixedWidth(85)
        h_whisper.addWidget(lbl_model)
        self.cb_model = QComboBox()
        self.cb_model.addItems(["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"])
        self.cb_model.setCurrentText("large-v3-turbo")
        h_whisper.addWidget(self.cb_model, stretch=1)
        self.cb_device = QComboBox()
        self.cb_device.addItems(["cuda", "cpu"])
        self.cb_device.setCurrentText("cuda")
        h_whisper.addWidget(self.cb_device)
        l_whisper.addLayout(h_whisper)

        # Ô tự động cắt đoạn trước câu bắt đầu
        h_trim = QHBoxLayout()
        lbl_trim = QLabel("Bắt đầu từ câu:")
        lbl_trim.setFixedWidth(85)
        h_trim.addWidget(lbl_trim)
        self.inp_auto_trim = QLineEdit()
        self.inp_auto_trim.setPlaceholderText("VD: Câu chuyện hôm nay...")
        self.inp_auto_trim.setToolTip("Nhập câu BẮT ĐẦU video (AI sẽ cắt bỏ toàn bộ phần trước câu này). Cắt được kể cả khi tắt Whisper!")
        h_trim.addWidget(self.inp_auto_trim)
        l_whisper.addLayout(h_trim)
        l_tab_sub.addWidget(grp_whisper)
        l_tab_sub.addStretch()
        self.tabs.addTab(tab_sub, "💬 Phụ đề")

        # ===== TAB 2: LAYER =====
        tab_layer = QWidget()
        l_tab_layer = QVBoxLayout(tab_layer)
        l_tab_layer.setContentsMargins(6, 6, 6, 6)

        grp_add = QGroupBox("➕ Thêm layer")
        g_add = QGridLayout(grp_add)
        g_add.setSpacing(4)
        add_buttons = [
            ("🎞️ Ảnh / Video", self._add_media_layer),
            ("🔤 Chữ", self._add_text_layer),
            ("👍 Nút Like/Follow", self._add_badge_layer),
            ("🌊 Sóng âm", self._add_waveform_layer),
            ("⬛ Viền mờ (Vignette)", self._add_vignette_layer),
        ]
        for i, (text, slot) in enumerate(add_buttons):
            b = QPushButton(text)
            b.setMinimumHeight(28)
            b.clicked.connect(slot)
            g_add.addWidget(b, i // 2, i % 2)
        l_tab_layer.addWidget(grp_add)

        grp_list = QGroupBox("📚 Danh sách layer")
        l_list = QVBoxLayout(grp_list)
        hint = QLabel("Trên cùng đè lên dưới · Nháy đúp vào Chữ để sửa nội dung")
        hint.setStyleSheet("color: #6c757d; font-style: italic;")
        l_list.addWidget(hint)
        self.list_layers = QListWidget()
        self.list_layers.setMinimumHeight(130)
        self.list_layers.itemClicked.connect(self._on_list_item_clicked)
        l_list.addWidget(self.list_layers)
        l_tab_layer.addWidget(grp_list, stretch=1)

        # Thuộc tính layer đang chọn (mờ đi khi chưa chọn layer nào)
        self.grp_props = QGroupBox("⚙️ Layer đang chọn")
        l_layer = QVBoxLayout(self.grp_props)
        l_layer.setSpacing(4)
        self.sl_scale = self._make_slider(l_layer, "Kích thước:", 5, 500, 100, "%")
        self.sl_scale.valueChanged.connect(self._scale_selected_layer)

        h_effect = QHBoxLayout()
        lbl_eff = QLabel("Hiệu ứng:")
        lbl_eff.setFixedWidth(85)
        h_effect.addWidget(lbl_eff)
        self.cb_effect = QComboBox()
        self.cb_effect.addItems([
            "Không có",
            "Nhấp nhô (Float)",
            "Nhịp tim (Heartbeat)",
            "Lắc lư (Shake)",
            "Nảy lên (Bounce)",
            "Con lắc (Pendulum)",
            "Xoay vòng (Spin)",
            "Nhấp nháy (Blink)"
        ])
        self.cb_effect.currentTextChanged.connect(self._apply_effect)
        h_effect.addWidget(self.cb_effect, stretch=1)
        l_layer.addLayout(h_effect)

        self.sl_intensity = self._make_slider(l_layer, "Cường độ:", 0, 100, 50, "%")
        self.sl_intensity.valueChanged.connect(self._apply_intensity)

        # Chỉ hiện với layer Ảnh/Video/Sóng âm...
        self.w_media_props = QWidget()
        l_med = QHBoxLayout(self.w_media_props)
        l_med.setContentsMargins(0, 0, 0, 0)
        lbl_blend = QLabel("Hòa trộn:")
        lbl_blend.setFixedWidth(85)
        l_med.addWidget(lbl_blend)
        self.cb_blend = QComboBox()
        self.cb_blend.addItems(["normal", "screen", "multiply", "overlay", "addition", "difference", "darken", "lighten"])
        self.cb_blend.currentTextChanged.connect(self._apply_blend)
        l_med.addWidget(self.cb_blend, stretch=1)
        self.chk_loop = QCheckBox("Lặp lại")
        self.chk_loop.stateChanged.connect(self._apply_loop)
        l_med.addWidget(self.chk_loop)
        l_layer.addWidget(self.w_media_props)
        self.w_media_props.setVisible(False)
        self.lbl_text_hint = QLabel("Font, cỡ, màu của Chữ: chỉnh ở tab 💬 Phụ đề")
        self.lbl_text_hint.setStyleSheet("color: #6c757d; font-style: italic;")
        self.lbl_text_hint.setVisible(False)
        l_layer.addWidget(self.lbl_text_hint)
        self.grp_props.setEnabled(False)
        l_tab_layer.addWidget(self.grp_props)
        self.tabs.addTab(tab_layer, "🧩 Layer")

        # ===== TAB 3: NHẠC NỀN =====
        tab_bgm = QWidget()
        l_tab_bgm = QVBoxLayout(tab_bgm)
        l_tab_bgm.setContentsMargins(6, 6, 6, 6)
        grp_bgm = QGroupBox("🎵 Nhạc nền (BGM)")
        l_bgm = QVBoxLayout(grp_bgm)
        h_path = QHBoxLayout()
        self.inp_bgm_path = QLineEdit()
        self.inp_bgm_path.setPlaceholderText("Thư mục chứa nhạc nền (.mp3, .wav)")
        btn_browse_bgm = QPushButton("📂 Chọn")
        btn_browse_bgm.clicked.connect(self._browse_bgm)
        h_path.addWidget(self.inp_bgm_path)
        h_path.addWidget(btn_browse_bgm)
        l_bgm.addLayout(h_path)
        self.lbl_bgm_count = QLabel("Số lượng: 0 file")
        self.lbl_bgm_count.setStyleSheet("color: #6c757d;")
        l_bgm.addWidget(self.lbl_bgm_count)
        self.inp_bgm_path.textChanged.connect(self._update_bgm_count)
        self.sl_bgm_vol = self._make_slider(l_bgm, "Âm lượng:", 0, 100, 10, "%")
        l_tab_bgm.addWidget(grp_bgm)
        l_tab_bgm.addStretch()
        self.tabs.addTab(tab_bgm, "🎵 Nhạc nền")

        # ===== NÚT LƯU & ĐỒNG BỘ (luôn hiện) =====
        h_preset = QHBoxLayout()
        btn_load_preset = QPushButton("📂 Tải mẫu")
        btn_load_preset.setStyleSheet("background-color: #6c757d; color: white; font-weight: bold; padding: 6px;")
        btn_load_preset.clicked.connect(self._load_preset)
        btn_save_preset = QPushButton("💾 Lưu mẫu")
        btn_save_preset.setStyleSheet("background-color: #6c757d; color: white; font-weight: bold; padding: 6px;")
        btn_save_preset.clicked.connect(self._save_preset)
        h_preset.addWidget(btn_load_preset)
        h_preset.addWidget(btn_save_preset)
        cp_layout.addLayout(h_preset)

        h_bottom = QHBoxLayout()
        btn_cancel = QPushButton("Hủy")
        btn_cancel.setStyleSheet("padding: 8px;")
        btn_cancel.clicked.connect(self.reject)
        btn_sync_all = QPushButton("🔄 Đồng bộ TẤT CẢ")
        btn_sync_all.setStyleSheet("background-color: #28a745; color: white; font-weight: bold; padding: 8px;")
        btn_sync_all.clicked.connect(self._sync_all_templates)
        btn_save = QPushButton("✅ Lưu Áp Dụng")
        btn_save.setStyleSheet("background-color: #007bff; color: white; font-weight: bold; padding: 8px;")
        btn_save.clicked.connect(self._save_template)
        h_bottom.addWidget(btn_cancel)
        h_bottom.addWidget(btn_sync_all, stretch=1)
        h_bottom.addWidget(btn_save, stretch=1)
        cp_layout.addLayout(h_bottom)

        main_layout.addWidget(canvas_container, stretch=7)
        main_layout.addWidget(control_panel, stretch=3)

        self.scene.selectionChanged.connect(self._on_scene_selection_changed)
        self._sync_subtitle()

    def _make_slider(self, layout, label_text, v_min, v_max, v_default, unit=""):
        h = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setFixedWidth(85)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(v_min, v_max)
        sl.setValue(v_default)
        val_lbl = QLabel(f"{v_default}{unit}")
        val_lbl.setFixedWidth(45)
        val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sl.valueChanged.connect(lambda v: val_lbl.setText(f"{v}{unit}"))
        sl.valueChanged.connect(self._sync_subtitle)
        h.addWidget(lbl)
        h.addWidget(sl)
        h.addWidget(val_lbl)
        layout.addLayout(h)
        return sl

    def _make_color_btn(self, layout, text, hex_color):
        btn = QPushButton(text)
        btn.setStyleSheet(f"background-color: {hex_color}; color: {'white' if QColor(hex_color).lightness() < 128 else 'black'}; border: 1px solid #8a8a8a; border-radius: 4px; padding: 4px;")
        btn.setProperty("hex_color", hex_color)
        btn.clicked.connect(lambda: self._choose_color(btn))
        layout.addWidget(btn)
        return btn

    def _choose_color(self, btn):
        # Ghi nhớ mục tiêu TRƯỚC khi mở hộp màu (hộp thoại có thể làm đổi focus/selection)
        texts = self._selected_text_items()
        curr = QColor(btn.property("hex_color"))
        color = QColorDialog.getColor(curr, self, "Chọn màu")
        if not color.isValid():
            return
        self._loading_controls = True
        try:
            self._set_color_btn(btn, color.name())
            # Chọn màu Viền/Nền mà độ dày viền = 0 hoặc độ đậm nền = 0% thì màu không bao giờ hiện
            # -> tự bật lên mức hợp lý để thấy ngay trên canvas
            if btn is self.btn_c_border and self.sl_border.value() == 0:
                self.sl_border.setValue(3)
            if btn is self.btn_c_bg:
                if not texts and not self.chk_bg.isChecked():
                    self.chk_bg.setChecked(True)
                if self.sl_opacity.value() == 0:
                    self.sl_opacity.setValue(80 if texts else 100)
        finally:
            self._loading_controls = False
        self._apply_style(texts)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_canvas()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_canvas)

    def _fit_canvas(self):
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _selected_text_items(self):
        try:
            return [i for i in self.scene.selectedItems() if isinstance(i, CustomTextItem)]
        except RuntimeError:
            return []

    def _set_color_btn(self, btn, hex_color):
        btn.setProperty("hex_color", hex_color)
        btn.setStyleSheet(f"background-color: {hex_color}; color: {'white' if QColor(hex_color).lightness() < 128 else 'black'}; border: 1px solid #8a8a8a; border-radius: 4px; padding: 4px;")

    def _load_style_controls(self, font_family, size, border, c_txt, c_brd, c_bg, opacity):
        """Nạp style của đối tượng đang chọn lên bảng điều khiển mà KHÔNG đẩy ngược sang đối tượng khác."""
        self._loading_controls = True
        try:
            self.cb_font.setCurrentFont(QFont(font_family))
            self.sl_size.setValue(size)
            self.sl_border.setValue(border)
            self.sl_opacity.setValue(opacity)
            self._set_color_btn(self.btn_c_text, c_txt)
            self._set_color_btn(self.btn_c_border, c_brd)
            self._set_color_btn(self.btn_c_bg, c_bg)
        finally:
            self._loading_controls = False

    def _on_scene_selection_changed(self):
        # Bảng Style dùng chung cho Subtitle và layer Chữ: trước đây chọn Chữ xong, style Chữ
        # nằm lại trên bảng và bị lưu thành style Subtitle (vd: nền 0% -> Sub mất nền)
        try:
            texts = self._selected_text_items()
            if texts:
                t = texts[0]
                self._load_style_controls(t.font_family, t.font_px, t.border_px,
                                          t.color_text.name(), t.border_color, t.bg_color, t.bg_opacity)
                self.grp_sub.setTitle(f"🔤 Style CHỮ đang chọn: \"{t.text[:20]}\"")
            else:
                s = self.sub_item
                self._load_style_controls(s.font_family, s.font_size, s.border_px,
                                          s.color_text.name(), s.color_border.name(), s.color_bg.name(), s.bg_opacity_pct)
                self.grp_sub.setTitle("💬 Style SUBTITLE (bấm 1 layer Chữ để chỉnh Chữ)")
            # Margin đáy, bật nền & VIẾT HOA chỉ áp dụng cho Subtitle
            self.sl_margin.setEnabled(not texts)
            self.chk_bg.setEnabled(not texts)
            self.chk_upper.setEnabled(not texts)
            self._loading_controls = True
            try:
                self._refresh_layer_ui()
            finally:
                self._loading_controls = False
            self._highlight_list_row()
        except RuntimeError:
            pass  # Widget đã bị hủy khi đóng cửa sổ

    def _highlight_list_row(self):
        """Bấm chọn trên canvas thì danh sách layer cũng sáng dòng tương ứng."""
        selected = self.scene.selectedItems()
        self.list_layers.blockSignals(True)
        self.list_layers.clearSelection()
        for i in range(self.list_layers.count()):
            row = self.list_layers.item(i)
            if self.layers_data.get(row.data(Qt.UserRole)) in selected:
                row.setSelected(True)
        self.list_layers.blockSignals(False)

    def _sync_subtitle(self):
        if getattr(self, "_loading_controls", False):
            return
        self._apply_style(self._selected_text_items())

    def _apply_style(self, texts):
        """Đẩy bảng điều khiển sang đối tượng đang chỉnh: các layer Chữ đang chọn, hoặc Subtitle."""
        family = self.cb_font.currentFont().family()
        c_txt = self.btn_c_text.property("hex_color")
        c_brd = self.btn_c_border.property("hex_color")
        c_bg = self.btn_c_bg.property("hex_color")
        if texts:
            for t in texts:
                t.set_style(family=family, px=self.sl_size.value(), color=c_txt, border_color=c_brd,
                            border_px=self.sl_border.value(), bg_color=c_bg, bg_opacity=self.sl_opacity.value())
        else:
            self.sub_item.update_style(
                font_name=family, size=self.sl_size.value(), border=self.sl_border.value(),
                margin=self.sl_margin.value(), c_txt=QColor(c_txt), c_brd=QColor(c_brd), c_bg=QColor(c_bg),
                bg_en=self.chk_bg.isChecked(), bg_op=self.sl_opacity.value()
            )

    def _apply_demo_sub_style(self):
        """1 click: đưa Subtitle về kiểu video mẫu CapCut (SUBTITLE_DEFAULTS)"""
        D = SUBTITLE_DEFAULTS
        self.scene.clearSelection()  # áp cho Subtitle, không phải layer Chữ đang chọn
        self._load_style_controls(D["font_family"], D["font_size"], D["border_px"],
                                  D["color_text"], D["color_border"], D["color_bg"], D["bg_opacity"])
        self._loading_controls = True
        try:
            self.sl_margin.setValue(D["margin_bottom"])
            self.chk_bg.setChecked(D["bg_enabled"])
        finally:
            self._loading_controls = False
        self.chk_upper.setChecked(D["uppercase"])
        self.sub_item.set_letter_spacing(D["letter_spacing"])
        self._apply_style([])

    def _browse_bgm(self):
        dirpath = QFileDialog.getExistingDirectory(self, "Chọn Thư mục chứa Nhạc Nền")
        if dirpath:
            self.inp_bgm_path.setText(dirpath)
            
    def _update_bgm_count(self):
        dirpath = self.inp_bgm_path.text().strip()
        count = 0
        if dirpath and os.path.exists(dirpath) and os.path.isdir(dirpath):
            valid_exts = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
            count = sum(1 for f in os.listdir(dirpath) if os.path.splitext(f)[1].lower() in valid_exts)
        self.lbl_bgm_count.setText(f"Số lượng: {count} file nhạc hợp lệ")

    def _detect_sample_video(self):
        if self.sample_video_path and os.path.exists(self.sample_video_path):
            self.player.setSource(QUrl.fromLocalFile(self.sample_video_path))
            return
            
        if os.path.exists("config.json"):
            try:
                with open("config.json", "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    s_dir = cfg.get("background_videos_dir", cfg.get("source_video_dir", ""))
                    if s_dir and os.path.exists(s_dir):
                        vids = [os.path.join(s_dir, f) for f in os.listdir(s_dir) if f.lower().endswith(".mp4")]
                        if vids: 
                            self.sample_video_path = vids[0] 
                            self.player.setSource(QUrl.fromLocalFile(self.sample_video_path))
            except: pass

    def _start_bg_preview(self):
        """Dựng nền demo ở luồng phụ (không làm đơ cửa sổ khi mở Canva)"""
        bg_dir = self.background_dir
        if not bg_dir and os.path.exists("config.json"):
            try:
                with open("config.json", "r", encoding="utf-8") as f:
                    bg_dir = json.load(f).get("background_videos_dir", "")
            except Exception:
                bg_dir = ""
        if not bg_dir or not os.path.isdir(bg_dir):
            return
        vids = [p for p in Path(bg_dir).rglob("*") if p.suffix.lower() in (".mp4", ".mov", ".avi", ".mkv")]
        if not vids:
            return
        src = random.choice(vids)
        self._bg_signals = _BgPreviewSignals()
        self._bg_signals.ready.connect(self._on_bg_preview_ready)
        threading.Thread(target=_build_bg_preview, args=(src, self.temp_dir, self._bg_signals), daemon=True).start()

    def _on_bg_preview_ready(self, clip_path, still_path):
        try:
            self._apply_bg_preview(clip_path, still_path)
        except RuntimeError:
            pass  # Cửa sổ Canva đã đóng trước khi nền demo dựng xong

    def _apply_bg_preview(self, clip_path, still_path):
        if still_path and os.path.exists(still_path):
            self.bg_still_item.setPixmap(QPixmap(still_path))
        if clip_path and os.path.exists(clip_path):
            self.bg_preview_path = clip_path
            self.bg_player.setSource(QUrl.fromLocalFile(clip_path))
            if self.player.playbackState() == QMediaPlayer.PlayingState:
                self.bg_video_item.setVisible(True)
                self.bg_player.play()

    def _toggle_preview(self):
        if not self.sample_video_path or not os.path.exists(self.sample_video_path):
            QMessageBox.warning(self, "Không có video", "Hệ thống chưa tìm thấy tệp video để phát mẫu preview background.")
            return
            
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.bg_player.pause()
            self.anim_timer.stop()
            self.btn_play_preview.setText("▶️ PHÁT MẪU && XEM HIỆU ỨNG LIVE")
            self.btn_play_preview.setStyleSheet(PLAY_BTN_STYLE)
            
            for item in self.layers_data.values():
                item.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
                item.setPos(item.base_x, item.base_y)
                item.setRotation(0)
                item.setTransform(QTransform())
                item.setOpacity(1.0)
                if isinstance(item, MediaLayerItem): item.update_scale(item.scale_pct)
        else:
            for item in self.layers_data.values():
                item.base_x = item.x()
                item.base_y = item.y()
                item.setFlags(QGraphicsItem.ItemIsSelectable) 
                
            self.player.play()
            if self.bg_preview_path:
                self.bg_video_item.setVisible(True)
                self.bg_player.play()
            self.anim_timer.start(16)
            self.btn_play_preview.setText("⏸️ TẠM DỪNG (ĐỂ KÉO THẢ)")
            self.btn_play_preview.setStyleSheet(PAUSE_BTN_STYLE)

    def _on_position_changed(self, position):
        self.slider_timeline.blockSignals(True)
        self.slider_timeline.setValue(position)
        self.slider_timeline.blockSignals(False)
        s = (position // 1000) % 60
        m = (position // 60000) % 60
        self.lbl_time_curr.setText(f"{m:02}:{s:02}")

    def _on_duration_changed(self, duration):
        self.slider_timeline.setRange(0, duration)
        s = (duration // 1000) % 60
        m = (duration // 60000) % 60
        self.lbl_time_total.setText(f"{m:02}:{s:02}")

    def _set_position(self, position):
        self.player.setPosition(position)

    def _animation_tick(self):
        if self.player.playbackState() != QMediaPlayer.PlayingState:
            return
            
        t = self.player.position() / 1000.0
        
        for item in self.layers_data.values():
            if isinstance(item, (WaveformItem, BadgeItem)):
                item.set_time(t)
                
            eff = getattr(item, "effect_type", "none")
            if eff == "none": continue
            
            intensity = item.effect_intensity
            mag = intensity / 10.0 
            
            base_s = item.scale_pct / 100.0 if isinstance(item, MediaLayerItem) else 1.0
            dx, dy, d_rot, d_scale, d_op = 0, 0, 0, base_s, 1.0
            
            if eff == "float":
                dy = math.sin(t * 3) * mag * 2
            elif eff == "shake":
                dx = random.uniform(-mag, mag)
                dy = random.uniform(-mag, mag)
            elif eff == "pulse":
                d_scale = base_s * (1 + math.sin(t * 5) * (intensity / 300.0))
            elif eff == "spin":
                d_rot = (t * mag * 10) % 360
            elif eff == "pendulum":
                d_rot = math.sin(t * 3) * mag * 3
            elif eff == "bounce":
                dy = -abs(math.sin(t * 4)) * mag * 5
            elif eff == "blink":
                d_op = 1.0 if math.sin(t * 5) > 0 else 0.2
                
            if isinstance(item, MediaLayerItem): item.setScale(d_scale)
            if d_rot and not isinstance(item, CustomTextItem):
                c = item.boundingRect().center() if not isinstance(item, MediaLayerItem) else QRectF(item.pixmap().rect()).center()
                # Qt áp transform() SAU phép scale -> tâm xoay tính theo kích thước đã scale
                cx, cy = c.x() * item.scale(), c.y() * item.scale()
                item.setTransform(QTransform().translate(cx, cy).rotate(d_rot).translate(-cx, -cy))
            else:
                item.setTransform(QTransform())
            item.setOpacity(d_op)
            item.setPos(item.base_x + dx, item.base_y + dy)

    def reject(self):
        self.player.stop()
        self.bg_player.stop()
        self.anim_timer.stop()
        super().reject()

    def accept(self):
        self.player.stop()
        self.bg_player.stop()
        self.anim_timer.stop()
        super().accept()

    def _add_media_layer(self):
        filepath, _ = QFileDialog.getOpenFileName(self, "Chọn Ảnh/GIF/Video", "", "Media (*.png *.jpg *.jpeg *.gif *.mp4 *.mov *.avi *.mkv)")
        if not filepath: return
        self.layer_counter += 1
        self.current_z_index += 1 
        layer_id = f"img_{self.layer_counter}"
        item = MediaLayerItem(filepath, self.current_z_index, self)
        
        item.update_scale(100) 
        
        item.setPos(0, 0)
        self.scene.addItem(item)
        self.layers_data[layer_id] = item
        self._add_row_to_list(layer_id, f"🎞️ {Path(filepath).name}")

    def _add_waveform_layer(self):
        self.layer_counter += 1
        self.current_z_index += 1
        layer_id = f"wave_{self.layer_counter}"
        item = WaveformItem(self.canvas_width, self.canvas_height, self.current_z_index)
        self.scene.addItem(item)
        self.layers_data[layer_id] = item
        self._add_row_to_list(layer_id, "🌊 Sóng Âm")

    def _add_vignette_layer(self):
        self.layer_counter += 1
        self.current_z_index += 1
        layer_id = f"vig_{self.layer_counter}"
        item = VignetteItem(self.canvas_width, self.canvas_height, self.current_z_index)
        self.scene.addItem(item)
        self.layers_data[layer_id] = item
        self._add_row_to_list(layer_id, "⬛ Bóng Mờ (Vignette)")

    def _add_badge_layer(self):
        self.layer_counter += 1
        self.current_z_index += 1
        layer_id = f"badge_{self.layer_counter}"
        item = BadgeItem(self.current_z_index)
        item.setPos(cta_badge.DEFAULT_X, cta_badge.DEFAULT_Y)
        self.scene.addItem(item)
        self.layers_data[layer_id] = item
        self._add_row_to_list(layer_id, "👍 Nút Like/Follow lật")

    def _apply_blend(self, txt):
        for item in self.scene.selectedItems():
            if hasattr(item, "blend_mode"): item.blend_mode = txt
            

                
    def _apply_loop(self, state):
        for item in self.scene.selectedItems():
            if hasattr(item, "is_loop"): item.is_loop = bool(state)

    def _add_text_layer(self):
        text, ok = QInputDialog.getText(self, "Thêm Chữ", "Nhập nội dung chữ tĩnh:")
        if not ok or not text: return
        self.layer_counter += 1
        self.current_z_index += 1
        layer_id = f"txt_{self.layer_counter}"
        item = CustomTextItem(text, self.current_z_index)
        item.setPos(self.canvas_width/2 - 150, self.canvas_height/2)
        self._register_text_item(layer_id, item)
        # Chọn luôn chữ vừa thêm để chỉnh màu/cỡ ngay ở bảng bên phải
        self.scene.clearSelection()
        item.setSelected(True)

    def _text_row_name(self, item):
        return f"🔤 {item.text[:15]}{'...' if len(item.text) > 15 else ''}"

    def _register_text_item(self, layer_id, item):
        item.on_text_edited = lambda it, lid=layer_id: self._rename_row(lid, self._text_row_name(it))
        self.scene.addItem(item)
        self.layers_data[layer_id] = item
        self._add_row_to_list(layer_id, self._text_row_name(item))

    def _rename_row(self, layer_id, name):
        lbl = self.row_labels.get(layer_id)
        if lbl: lbl.setText(name)

    def _add_row_to_list(self, layer_id, name):
        list_item = QListWidgetItem()
        list_item.setData(Qt.UserRole, layer_id)
        row_widget = QWidget()
        row_widget.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(5, 2, 5, 2)
        lbl = QLabel(name)
        self.row_labels[layer_id] = lbl
        btn_del = QPushButton("X")
        btn_del.setFixedSize(24, 24)
        btn_del.setStyleSheet("background-color: #dc3545; color: white; border-radius: 3px; font-weight: bold;")
        btn_del.clicked.connect(lambda: self._remove_layer(layer_id, list_item))
        row_layout.addWidget(lbl)
        row_layout.addWidget(btn_del)
        list_item.setSizeHint(row_widget.sizeHint())
        self.list_layers.insertItem(0, list_item)
        self.list_layers.setItemWidget(list_item, row_widget)

    def _remove_layer(self, layer_id, list_item):
        item = self.layers_data.pop(layer_id, None)
        if item: self.scene.removeItem(item)
        row = self.list_layers.row(list_item)
        self.list_layers.takeItem(row)
        self._on_list_item_clicked(None)

    def _on_list_item_clicked(self, list_item):
        # Chỉ chọn item; bảng điều khiển được nạp ở _on_scene_selection_changed (dùng chung với click trên canvas)
        self.scene.clearSelection()
        if list_item:
            item = self.layers_data.get(list_item.data(Qt.UserRole))
            if item: item.setSelected(True)

    def _refresh_layer_ui(self):
        selected = [i for i in self.scene.selectedItems() if i in self.layers_data.values()]
        item = selected[0] if selected else None
        self.w_media_props.setVisible(bool(item) and hasattr(item, "blend_mode"))
        self.grp_props.setEnabled(bool(item))
        self.lbl_text_hint.setVisible(isinstance(item, CustomTextItem))
        if not item:
            self._update_effect_ui("none", 50)
            return
        self._update_effect_ui(item.effect_type, item.effect_intensity)
        if hasattr(item, "scale_pct"):
            self.sl_scale.setValue(item.scale_pct)
        if hasattr(item, "blend_mode"):
            self.cb_blend.blockSignals(True)
            self.cb_blend.setCurrentText(item.blend_mode)
            self.cb_blend.blockSignals(False)
            self.chk_loop.blockSignals(True)
            self.chk_loop.setChecked(item.is_loop)
            self.chk_loop.blockSignals(False)

    def _scale_selected_layer(self, val):
        for item in self.scene.selectedItems():
            if hasattr(item, "update_scale"): item.update_scale(val)

    def _apply_effect(self, effect_name):
        type_map = {
            "Không có": "none", "Nhấp nhô (Float)": "float", 
            "Nhịp tim (Heartbeat)": "pulse", "Lắc lư (Shake)": "shake",
            "Nảy lên (Bounce)": "bounce", "Con lắc (Pendulum)": "pendulum",
            "Xoay vòng (Spin)": "spin", "Nhấp nháy (Blink)": "blink"
        }
        for item in self.scene.selectedItems():
            if hasattr(item, "effect_type"): item.effect_type = type_map.get(effect_name, "none")

    def _apply_intensity(self, val):
        for item in self.scene.selectedItems():
            if hasattr(item, "effect_intensity"): item.effect_intensity = val

    def _update_effect_ui(self, eff_type, intensity):
        type_map = {
            "none": "Không có", "float": "Nhấp nhô (Float)", 
            "pulse": "Nhịp tim (Heartbeat)", "shake": "Lắc lư (Shake)",
            "bounce": "Nảy lên (Bounce)", "pendulum": "Con lắc (Pendulum)",
            "spin": "Xoay vòng (Spin)", "blink": "Nhấp nháy (Blink)"
        }
        self.cb_effect.blockSignals(True)
        self.cb_effect.setCurrentText(type_map.get(eff_type, "Không có"))
        self.cb_effect.blockSignals(False)
        self.sl_intensity.blockSignals(True)
        self.sl_intensity.setValue(intensity)
        self.sl_intensity.blockSignals(False)

    def _get_current_config(self):
        # Đang phát Live thì vị trí là vị trí đang nhún nhảy -> dừng lại để lưu đúng vị trí gốc
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self._toggle_preview()
        # Lấy style Sub từ chính khung Sub mẫu (không đọc bảng điều khiển: nó có thể đang hiện style của layer Chữ)
        s = self.sub_item
        config = {
            "resolution": [self.canvas_width, self.canvas_height],
            "bgm_path": self.inp_bgm_path.text().strip(),
            "bgm_volume": self.sl_bgm_vol.value(),
            "run_whisper": self.chk_run_whisper.isChecked(),
            "whisper_model": self.cb_model.currentText(),
            "whisper_device": self.cb_device.currentText(),
            "auto_trim_phrase": self.inp_auto_trim.text().strip(),
            "subtitle": {
                "font_family": s.font_family, "font_size": s.font_size,
                "border_px": s.border_px, "margin_bottom": s.margin_bottom,
                "color_text": s.color_text.name(), "color_border": s.color_border.name(),
                "color_bg": s.color_bg.name(), "bg_enabled": s.bg_enabled, "bg_opacity": s.bg_opacity_pct,
                "uppercase": s.uppercase, "letter_spacing": s.letter_spacing
            },
            "layers": []
        }
        
        for i in range(self.list_layers.count() - 1, -1, -1):
            list_item = self.list_layers.item(i)
            layer_id = list_item.data(Qt.UserRole)
            item = self.layers_data.get(layer_id)
            if not item: continue
            
            if isinstance(item, (MediaLayerItem, WaveformItem, VignetteItem, BadgeItem)):
                actual_x = int(item.scenePos().x())
                actual_y = int(item.scenePos().y())
                config["layers"].append({
                    "type": item.media_type, "path": getattr(item, "file_path", ""), "x": actual_x, "y": actual_y,
                    "scale": item.scale_pct, "effect_type": item.effect_type, "effect_intensity": item.effect_intensity,
                    "blend_mode": getattr(item, "blend_mode", "normal"),
                    "chroma_key": getattr(item, "chroma_key", "none"),
                    "is_loop": getattr(item, "is_loop", False)
                })
            elif isinstance(item, CustomTextItem):
                config["layers"].append({
                    "type": "text", "text": item.toPlainText(), "x": int(item.scenePos().x()), "y": int(item.scenePos().y()),
                    "font": item.font_family, "size": item.font_px, "color": item.color_text.name(),
                    "effect_type": item.effect_type, "effect_intensity": item.effect_intensity,
                    "border_color": item.border_color,
                    "border_px": item.border_px,
                    "bg_color": item.bg_color,
                    "bg_opacity": item.bg_opacity
                })
        return config

    def _write_config(self, path, config):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=4)

    def _layer_summary(self, config):
        n_txt = sum(1 for l in config["layers"] if l["type"] == "text")
        sub = "BẬT" if config["run_whisper"] else "TẮT"
        return f"{len(config['layers'])} layer ({n_txt} Chữ) · Phụ đề: {sub}"

    def _save_template(self):
        config = self._get_current_config()
        try:
            self._write_config(self.template_save_path, config)
        except Exception as e:
            return QMessageBox.warning(self, "Lỗi", f"Không thể lưu template: {e}")
        QMessageBox.information(self, "Đã Lưu Xong", f"Đã lưu cho video này: {self._layer_summary(config)}")
        self.accept()

    def _save_preset(self):
        filepath, _ = QFileDialog.getSaveFileName(self, "Lưu File Mẫu Template (Preset)", "", "JSON Files (*.json)")
        if not filepath: return
        config = self._get_current_config()
        try:
            self._write_config(filepath, config)
            QMessageBox.information(self, "Đã Lưu Xong", f"Đã lưu Mẫu: {self._layer_summary(config)}")
        except Exception as e:
            QMessageBox.warning(self, "Lỗi", f"Không thể lưu file: {str(e)}")

    def _load_preset(self):
        filepath, _ = QFileDialog.getOpenFileName(self, "Chọn File Mẫu Template (Preset)", "", "JSON Files (*.json)")
        if not filepath: return
        if self._load_existing_template(file_path=filepath, clear_existing=True):
            QMessageBox.information(self, "Đã Tải Mẫu", f"Đã nạp Mẫu: {self._layer_summary(self._get_current_config())}\n"
                                    "Bấm 'Lưu Áp Dụng' (video này) hoặc 'Đồng bộ TẤT CẢ' để dùng khi Render.")

    def _default_template_path(self):
        """Mẫu mặc định nằm trong thư mục tool (dùng cho mọi truyện chưa có template riêng)"""
        return str(DEFAULT_TEMPLATE_PATH)

    def _legacy_default_template_path(self):
        """Mẫu mặc định của bản cũ (trong 'Thư mục Xuất File' cũ) -> vẫn đọc được"""
        out = (getattr(self.parent(), "config", {}) or {}).get("output_dir", "")
        p = os.path.join(out, DEFAULT_TEMPLATE_NAME) if out else ""
        return p if p and os.path.exists(p) else ""

    def _load_initial_template(self):
        """Video chưa có template riêng -> nạp Mẫu mặc định (lưu lần Đồng bộ gần nhất)."""
        if Path(self.template_save_path).exists():
            self._load_existing_template()
        elif Path(self._default_template_path()).exists() or self._legacy_default_template_path():
            path = self._default_template_path() if Path(self._default_template_path()).exists() else self._legacy_default_template_path()
            self._load_existing_template(file_path=path)
            self.setWindowTitle(self.windowTitle() + " — đang dùng Mẫu mặc định (chưa lưu riêng)")

    def _load_existing_template(self, file_path=None, clear_existing=False):
        load_path = file_path if file_path else self.template_save_path
        if not Path(load_path).exists(): return False

        try:
            with open(load_path, "r", encoding="utf-8") as f: data = json.load(f)
        except Exception as e:
            QMessageBox.warning(self, "Lỗi", f"File mẫu bị hỏng, không đọc được:\n{load_path}\n{e}")
            return False

        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self._toggle_preview()
        self.scene.clearSelection()
        if clear_existing:
            while self.list_layers.count() > 0:
                list_item = self.list_layers.item(0)
                self._remove_layer(list_item.data(Qt.UserRole), list_item)

        self.inp_bgm_path.setText(data.get("bgm_path", ""))
        self.sl_bgm_vol.setValue(data.get("bgm_volume", 10))

        if data.get("enable_waveform", False): self._add_waveform_layer()
        if data.get("enable_vignette", False): self._add_vignette_layer()

        self.chk_run_whisper.setChecked(data.get("run_whisper", True))
        self.sub_item.setVisible(self.chk_run_whisper.isChecked())
        saved_model = data.get("whisper_model", "large-v3-turbo")
        self.cb_model.setCurrentText("large-v3" if saved_model == "large" else saved_model)
        self.cb_device.setCurrentText(data.get("whisper_device", "cuda"))
        self.inp_auto_trim.setText(data.get("auto_trim_phrase", ""))

        sub = data.get("subtitle", {})
        if sub:
            self.sub_item.update_style(
                font_name=sub.get("font_family", "Tahoma"), size=sub.get("font_size", 65), border=sub.get("border_px", 3),
                margin=sub.get("margin_bottom", 60), c_txt=QColor(sub.get("color_text", "#FFFF00")),
                c_brd=QColor(sub.get("color_border", "#000000")), c_bg=QColor(sub.get("color_bg", "#000000")),
                bg_en=sub.get("bg_enabled", True), bg_op=sub.get("bg_opacity", 100)
            )
            self._loading_controls = True
            try:
                self.sl_margin.setValue(self.sub_item.margin_bottom)
                self.chk_bg.setChecked(self.sub_item.bg_enabled)
            finally:
                self._loading_controls = False
            # Template cũ chưa có cờ này -> giữ nguyên chữ như trước (không viết hoa)
            self.chk_upper.setChecked(sub.get("uppercase", False))
            self.sub_item.set_letter_spacing(sub.get("letter_spacing", 0))

        missing = []
        for l in data.get("layers", []):
            self.layer_counter += 1
            self.current_z_index += 1
            l_type = l.get("type")
            # Reset mỗi vòng: ảnh bị thiếu file từng để lại item cũ (add trùng) hoặc NameError
            # -> lỗi bị nuốt, toàn bộ layer phía sau (kể cả Chữ) biến mất khỏi template
            item = None

            if l_type in ["image", "video"]:
                if not os.path.exists(l.get("path", "")):
                    missing.append(l.get("path", ""))
                    continue
                l_id = f"img_{self.layer_counter}"
                item = MediaLayerItem(l.get("path"), self.current_z_index, self)
            elif l_type == "waveform":
                l_id = f"wave_{self.layer_counter}"
                item = WaveformItem(self.canvas_width, self.canvas_height, self.current_z_index)
            elif l_type == "vignette":
                l_id = f"vig_{self.layer_counter}"
                item = VignetteItem(self.canvas_width, self.canvas_height, self.current_z_index)
            elif l_type == "cta_badge":
                l_id = f"badge_{self.layer_counter}"
                item = BadgeItem(self.current_z_index)

            if item is not None:
                item.update_scale(l.get("scale", 100))
                item.setPos(l.get("x", 0), l.get("y", 0))
                item.base_x = l.get("x", 0)
                item.base_y = l.get("y", 0)
                item.effect_type = l.get("effect_type", "none")
                item.effect_intensity = l.get("effect_intensity", 50)
                item.blend_mode = l.get("blend_mode", "normal")
                item.chroma_key = l.get("chroma_key", "none")
                item.is_loop = l.get("is_loop", False)
                self.scene.addItem(item)
                self.layers_data[l_id] = item
                names = {"waveform": "🌊 Sóng Âm", "vignette": "⬛ Bóng Mờ (Vignette)", "cta_badge": "👍 Nút Like/Follow lật"}
                self._add_row_to_list(l_id, names.get(l_type) or f"🎞️ {Path(l.get('path', '')).name}")

            elif l_type == "text":
                l_id = f"txt_{self.layer_counter}"
                item = CustomTextItem(l.get("text", ""), self.current_z_index)
                item.setPos(l.get("x", 0), l.get("y", 0))
                item.base_x = l.get("x", 0)
                item.base_y = l.get("y", 0)
                item.effect_type = l.get("effect_type", "none")
                item.effect_intensity = l.get("effect_intensity", 50)
                item.set_style(family=l.get("font", "Arial"), px=l.get("size", 50), color=l.get("color", "#FFFFFF"),
                               border_color=l.get("border_color", "#000000"), border_px=l.get("border_px", 0),
                               bg_color=l.get("bg_color", "#000000"), bg_opacity=l.get("bg_opacity", 0))
                self._register_text_item(l_id, item)

        self._on_scene_selection_changed()  # Bảng điều khiển hiện style Subtitle vừa nạp
        if missing:
            QMessageBox.warning(self, "Thiếu file", "Không tìm thấy các ảnh/video sau nên đã bỏ qua:\n" + "\n".join(missing))
        return True

    def _sync_all_templates(self):
        main_window = self.parent()
        if not main_window or not hasattr(main_window, 'table_queue'):
            return QMessageBox.warning(self, "Lỗi", "Không tìm thấy danh sách Hàng đợi từ màn hình chính!")

        config = self._get_current_config()
        try:
            self._write_config(self.template_save_path, config)
            # Mẫu mặc định: video import sau này (chưa có template riêng) cũng tự có Chữ/Sub khi Render
            self._write_config(self._default_template_path(), config)
        except Exception as e:
            return QMessageBox.warning(self, "Lỗi", f"Không thể lưu template: {e}")

        count, errors, done_rows = 0, [], 0
        for row in range(main_window.table_queue.rowCount()):
            title_item = main_window.table_queue.item(row, 0)
            if not title_item: continue
            target_path = str(template_path_for(title_item.text()))  # template nằm cạnh file mp3 của từng truyện
            if os.path.abspath(target_path) == os.path.abspath(self.template_save_path): continue
            try:
                self._write_config(target_path, config)
                count += 1
            except Exception as e:
                errors.append(f"{Path(title_item.text()).name}: {e}")
            status_item = main_window.table_queue.item(row, 2)
            if status_item and status_item.text() == "Đã xong":
                done_rows += 1

        msg = f"🎉 Đã áp dụng cho video này + {count} video khác trong Hàng đợi + Mẫu mặc định.\n{self._layer_summary(config)}"
        if done_rows:
            msg += f"\n\n⚠️ {done_rows} video đang 'Đã xong' sẽ KHÔNG render lại — bấm 'Reset dòng chọn' nếu muốn áp dụng."
        if errors:
            msg += "\n\nLỗi:\n" + "\n".join(errors)
        QMessageBox.information(self, "Hoàn tất", msg)
