# -*- coding: utf-8 -*-
"""
Hộp thoại Zoom & Căn chỉnh video nền
- Chỉnh % zoom + dịch khung ngang/dọc, xem trước ngay 1 khung hình đã xử lý y hệt lúc Render.
- Video nền luôn bị bỏ hoàn toàn âm thanh (chỉ lấy hình).
"""

import random
import subprocess
import threading
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QComboBox, QPushButton, QDialogButtonBox, QCheckBox, QSpinBox
)
from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor

from core.video_mixer import (
    VideoMixer, FFMPEG_CREATIONFLAGS, bg_zoom_from_config, BG_ZOOM_MIN, BG_ZOOM_MAX, BG_OFFSET_MAX, BG_SPEED_MIN, BG_SPEED_MAX
)

VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv")
PREVIEW_W, PREVIEW_H = 960, 540


class _PreviewSignals(QObject):
    ready = Signal(int, str)  # (số thứ tự yêu cầu, đường dẫn ảnh — rỗng nếu lỗi)


class BgZoomDialog(QDialog):
    def __init__(self, parent, config: dict, background_dir: str, temp_dir: Path):
        super().__init__(parent)
        self.setWindowTitle("Zoom & Căn chỉnh video nền")
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._req = 0
        self._signals = _PreviewSignals()
        self._signals.ready.connect(self._on_preview_ready)
        z = bg_zoom_from_config(config)

        layout = QVBoxLayout(self)
        h_clip = QHBoxLayout()
        h_clip.addWidget(QLabel("Clip xem thử:"))
        self.cb_clip = QComboBox()
        self.cb_clip.setMinimumWidth(500)
        if background_dir and Path(background_dir).is_dir():
            for p in sorted(Path(background_dir).rglob("*")):
                if p.is_file() and p.suffix.lower() in VIDEO_EXTS:
                    self.cb_clip.addItem(p.name, str(p))
        self.cb_clip.currentIndexChanged.connect(self._schedule)
        h_clip.addWidget(self.cb_clip, stretch=1)
        btn_rand = QPushButton("🎲 Clip khác")
        btn_rand.clicked.connect(self._random_clip)
        h_clip.addWidget(btn_rand)
        layout.addLayout(h_clip)

        self.lbl_img = QLabel("Đang dựng khung xem trước...")
        self.lbl_img.setFixedSize(PREVIEW_W, PREVIEW_H)
        self.lbl_img.setAlignment(Qt.AlignCenter)
        self.lbl_img.setStyleSheet("background-color: #1e1e1e; color: #ccc;")
        layout.addWidget(self.lbl_img)

        # Mỗi mục có thêm dòng "🎲 Ngẫu nhiên mỗi cảnh, từ … đến …" (bật thì thanh trượt cố định của mục đó không dùng nữa)
        self.rand = {}   # tên -> (ô tích, ô từ, ô đến, thanh trượt cố định)
        self.sl_zoom = self._slider(layout, "Zoom:", BG_ZOOM_MIN, BG_ZOOM_MAX, z["bg_zoom"], "%")
        self._rand_row(layout, "zoom", z, self.sl_zoom, " %", 5)
        self.sl_x = self._slider(layout, "Dịch ngang:", -BG_OFFSET_MAX, BG_OFFSET_MAX, z["bg_offset_x"], "", "← trái · phải →")
        self._rand_row(layout, "offx", z, self.sl_x, "", 10)
        self.sl_y = self._slider(layout, "Dịch dọc:", -BG_OFFSET_MAX, BG_OFFSET_MAX, z["bg_offset_y"], "", "↑ trên · dưới ↓")
        self._rand_row(layout, "offy", z, self.sl_y, "", 10)

        # Tốc độ video nền: không có thanh cố định (tắt = 100% gốc), bật = mỗi cảnh nhanh/chậm ngẫu nhiên
        h_sp = QHBoxLayout()
        lbl_sp = QLabel("Tốc độ:")
        lbl_sp.setFixedWidth(80)
        h_sp.addWidget(lbl_sp)
        self.chk_speed = QCheckBox("🎲 Ngẫu nhiên mỗi cảnh, từ")
        self.chk_speed.setChecked(z["bg_speed_random"])
        h_sp.addWidget(self.chk_speed)
        self.sp_speed_min, self.sp_speed_max = QSpinBox(), QSpinBox()
        for sp, v in ((self.sp_speed_min, z["bg_speed_rand_min"]), (self.sp_speed_max, z["bg_speed_rand_max"])):
            sp.setRange(BG_SPEED_MIN, BG_SPEED_MAX)
            sp.setSuffix(" %")
            sp.setSingleStep(5)
            sp.setValue(v)
        h_sp.addWidget(self.sp_speed_min)
        h_sp.addWidget(QLabel("đến"))
        h_sp.addWidget(self.sp_speed_max)
        hint_sp = QLabel("(100% = gốc · <100 chậm · >100 nhanh)")
        hint_sp.setStyleSheet("color: #6c757d;")
        h_sp.addWidget(hint_sp)
        h_sp.addStretch()
        layout.addLayout(h_sp)
        self.chk_speed.toggled.connect(self._on_speed_toggled)
        self._on_speed_toggled(self.chk_speed.isChecked())

        self.lbl_rand = QLabel()
        self.lbl_rand.setStyleSheet("color: #fd7e14;")
        layout.addWidget(self.lbl_rand)

        self._on_rand_changed()
        note = QLabel("Ngẫu nhiên: mỗi cảnh nền lấy 1 giá trị khác nhau trong khoảng đã chọn (mục không tích dùng giá trị cố định ở thanh trượt). "
                      "Dịch ngang/dọc chỉ có tác dụng khi Zoom > 100% (hoặc clip khác tỉ lệ 16:9). "
                      "Âm thanh của video nền luôn bị bỏ hoàn toàn — thành phẩm chỉ có giọng đọc + nhạc nền.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #6c757d; font-style: italic;")
        layout.addWidget(note)

        h_btn = QHBoxLayout()
        btn_reset = QPushButton("↺ Mặc định (100%, giữa)")
        btn_reset.clicked.connect(self._reset)
        h_btn.addWidget(btn_reset)
        h_btn.addStretch()
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Lưu")
        box.button(QDialogButtonBox.Cancel).setText("Hủy")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        h_btn.addWidget(box)
        layout.addLayout(h_btn)

        # Kéo thanh trượt liên tục -> chỉ dựng lại khung sau khi dừng tay 300ms
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._render_preview)
        if self.cb_clip.count() == 0:
            self.lbl_img.setText("Chưa có video nền (chọn thư mục video nền ở tab Không gian làm việc).")
        else:
            self._schedule()

    def _slider(self, layout, text, lo, hi, val, unit, hint=""):
        h = QHBoxLayout()
        lbl = QLabel(text)
        lbl.setFixedWidth(80)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(lo, hi)
        sl.setValue(val)
        val_lbl = QLabel(f"{val}{unit}")
        val_lbl.setFixedWidth(50)
        val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sl.valueChanged.connect(lambda v: val_lbl.setText(f"{v}{unit}"))
        sl.valueChanged.connect(self._schedule)
        h.addWidget(lbl); h.addWidget(sl, stretch=1); h.addWidget(val_lbl)
        if hint:
            hl = QLabel(hint)
            hl.setStyleSheet("color: #6c757d;")
            h.addWidget(hl)
        layout.addLayout(h)
        return sl

    def _rand_row(self, layout, name, z, slider, suffix, step):
        lo, hi = slider.minimum(), slider.maximum()
        h = QHBoxLayout()
        h.addSpacing(84)
        chk = QCheckBox("🎲 Ngẫu nhiên mỗi cảnh, từ")
        chk.setChecked(z[f"bg_{name}_random"])
        h.addWidget(chk)
        sp_min, sp_max = QSpinBox(), QSpinBox()
        for sp, v in ((sp_min, z[f"bg_{name}_rand_min"]), (sp_max, z[f"bg_{name}_rand_max"])):
            sp.setRange(lo, hi)
            sp.setSuffix(suffix)
            sp.setSingleStep(step)
            sp.setValue(v)
            sp.valueChanged.connect(self._on_rand_changed)
        h.addWidget(sp_min)
        h.addWidget(QLabel("đến"))
        h.addWidget(sp_max)
        h.addStretch()
        layout.addLayout(h)
        chk.toggled.connect(self._on_rand_changed)
        self.rand[name] = (chk, sp_min, sp_max, slider)

    def values(self) -> dict:
        out = {"bg_zoom": self.sl_zoom.value(), "bg_offset_x": self.sl_x.value(), "bg_offset_y": self.sl_y.value()}
        for name, (chk, sp_min, sp_max, _) in self.rand.items():
            lo, hi = sorted((sp_min.value(), sp_max.value()))
            out.update({f"bg_{name}_random": chk.isChecked(), f"bg_{name}_rand_min": lo, f"bg_{name}_rand_max": hi})
        lo, hi = sorted((self.sp_speed_min.value(), self.sp_speed_max.value()))
        out.update({"bg_speed_random": self.chk_speed.isChecked(), "bg_speed_rand_min": lo, "bg_speed_rand_max": hi})
        return out

    def _on_speed_toggled(self, on):
        self.sp_speed_min.setEnabled(on); self.sp_speed_max.setEnabled(on)

    def _on_rand_changed(self, *_):
        for chk, sp_min, sp_max, slider in self.rand.values():
            on = chk.isChecked()
            slider.setEnabled(not on)      # bật ngẫu nhiên -> giá trị cố định của mục này không dùng nữa
            sp_min.setEnabled(on); sp_max.setEnabled(on)
        if not any(r[0].isChecked() for r in self.rand.values()):
            self.lbl_rand.setText("")
        self._schedule()

    def _reset(self):
        self.sl_zoom.setValue(100); self.sl_x.setValue(0); self.sl_y.setValue(0)
        for r in self.rand.values():
            r[0].setChecked(False)
        self.chk_speed.setChecked(False)

    def _random_clip(self):
        if self.cb_clip.count() > 1:
            self.cb_clip.setCurrentIndex(random.choice([i for i in range(self.cb_clip.count()) if i != self.cb_clip.currentIndex()]))

    def _schedule(self, *_):
        if self.cb_clip.count() and hasattr(self, "_timer"):
            self._timer.start()

    def _render_preview(self):
        src = self.cb_clip.currentData()
        if not src:
            return
        self._req += 1
        req, vals = self._req, self.values()
        # Mục bật ngẫu nhiên: xem thử 1 giá trị bất kỳ trong khoảng (bấm "🎲 Clip khác" / đổi số để xem giá trị khác)
        shown = []
        for name, attr, fmt in (("zoom", "bg_zoom", "zoom {}%"), ("offx", "bg_offset_x", "ngang {:+d}"), ("offy", "bg_offset_y", "dọc {:+d}")):
            if vals.pop(f"bg_{name}_random"):
                vals[attr] = random.randint(vals[f"bg_{name}_rand_min"], vals[f"bg_{name}_rand_max"])
                shown.append(fmt.format(vals[attr]))
        if shown:
            self.lbl_rand.setText(f"🎲 Đang xem thử: {' · '.join(shown)}")
        out = self.temp_dir / f"bgzoom_preview_{req % 4}.jpg"
        threading.Thread(target=self._build, args=(req, src, vals, out), daemon=True).start()

    def _build(self, req, src, vals, out: Path):
        """1 khung hình ở ~20% clip, qua đúng bộ lọc nền lúc Render (không lấy âm thanh)"""
        try:
            mixer = VideoMixer("", str(self.temp_dir), logger=lambda m: None, **vals)
            vf, _ = mixer.background_filter(src)
            dur = mixer._get_media_duration(src)
            out.unlink(missing_ok=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * 0.2:.2f}", "-an", "-i", str(src),
                            "-vf", f"{vf},scale={PREVIEW_W}:{PREVIEW_H}", "-frames:v", "1", "-q:v", "3", str(out)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, creationflags=FFMPEG_CREATIONFLAGS)
            self._signals.ready.emit(req, str(out) if out.exists() else "")
        except Exception:
            self._signals.ready.emit(req, "")

    def _on_preview_ready(self, req, path):
        if req != self._req:
            return   # đã có yêu cầu mới hơn (đang kéo thanh trượt)
        pix = QPixmap(path) if path else QPixmap()
        if pix.isNull():
            self.lbl_img.setText("Không dựng được khung xem trước cho clip này.")
            return
        # Lưới 1/3 giúp căn chủ thể
        p = QPainter(pix)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.DashLine))
        for i in (1, 2):
            p.drawLine(pix.width() * i // 3, 0, pix.width() * i // 3, pix.height())
            p.drawLine(0, pix.height() * i // 3, pix.width(), pix.height() * i // 3)
        p.end()
        self.lbl_img.setPixmap(pix)
