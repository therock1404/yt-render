# -*- coding: utf-8 -*-
"""
Module Giao diện người dùng (UI) chính.
Phiên bản RE-UP STUDIO V1.1
- Bổ sung Nút Dọn Rác (Clear Cache) và Nút Reset dòng chọn.
- 3 Tab chuẩn mực: Workspace (Hàng đợi), Audio Studio, Sub/Whisper.
- Quản lý đường dẫn động (Dynamic Paths).
- Tích hợp phát Demo âm thanh trực tiếp.
"""

import os
import json
import subprocess
import shutil
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QLineEdit, QTextEdit, QFileDialog, QTableWidget,
    QTableWidgetItem, QHeaderView, QTabWidget, QProgressBar,
    QMessageBox, QGroupBox, QSpinBox, QComboBox, QCheckBox, 
    QColorDialog, QSlider, QFontComboBox, QApplication, QSplitter
)
from PySide6.QtCore import Qt, Slot, QTimer, QObject, Signal
from PySide6.QtGui import QColor, QFont

# Import Worker chạy nền
from gui.pipeline_worker import PipelineWorker


class _BgTotalSignals(QObject):
    done = Signal(int, int, float, int)  # (lượt tính, số video, tổng giây, số file lỗi)

CONFIG_FILE = "config.json"
LOG_FILE = "_nhat_ky.log"          # Nhật ký hệ thống ghi ra file (app chạy bằng pythonw không có cửa sổ console)
LOG_FILE_MAX_BYTES = 5 * 1024 * 1024


def append_log_file(msg: str):
    """Ghi thêm 1 dòng nhật ký kèm giờ. Quá 5MB thì đổi bản cũ thành _nhat_ky.old.log rồi ghi file mới."""
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > LOG_FILE_MAX_BYTES:
            os.replace(LOG_FILE, LOG_FILE.replace(".log", ".old.log"))
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except OSError:
        pass
QUEUE_FILE = "queue_data.json"

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Remaker Studio V1.1 - Hệ thống Re-up & Vietsub Tự Động")
        self.resize(1200, 850)
        
        # Thư mục tạm
        self.temp_dir = Path("_work_temp")
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        
        # Cấu hình mặc định
        self.config = {
            "background_videos_dir": "", 
            "output_dir": "", 
            "pitch_shift": 0,
            "speed_factor": 1.0,
            "audio_volume": 100,
            "bgm_path": "",
            "bgm_volume": 10,
            "run_whisper": True,  # Mặc định luôn có Sub
            "bg_random_segments": True,  # Mặc định băm nhỏ video nền + hiệu ứng (tab Trạm trộn âm thanh)
            "output_4k": False,          # Xuất 4K (chỉ khi tắt băm nhỏ: video ngang tự quay giữ nguyên cảnh)
            "export_quality": "standard",
            "bg_zoom": 100, "bg_offset_x": 0, "bg_offset_y": 0,
            # Ngẫu nhiên mỗi cảnh nền (zoom / dịch ngang / dịch dọc), lấy giá trị trong khoảng từ–đến
            "bg_zoom_random": False, "bg_zoom_rand_min": 100, "bg_zoom_rand_max": 130,
            "bg_offx_random": False, "bg_offx_rand_min": -50, "bg_offx_rand_max": 50,
            "bg_offy_random": False, "bg_offy_rand_min": -50, "bg_offy_rand_max": 50,
            "bg_speed_random": False, "bg_speed_rand_min": 85, "bg_speed_rand_max": 115,  # Tốc độ video nền ngẫu nhiên mỗi cảnh (%)  # Zoom % & căn chỉnh khung video nền  # Chất lượng xuất: low / standard / high / max (core.video_mixer.EXPORT_QUALITIES)
            "cpu_limit_percent": 40  # Giới hạn CPU cứng cho tool + ffmpeg (đổi trong config.json, khởi động lại tool)
        }
        
        self.worker = None
        self._load_config()
        self._setup_ui()
        self._load_queue() 
        from core import cpu_limit
        if cpu_limit.active_limit:
            self.log_message(f"🛡️ Đã giới hạn CPU tối đa {cpu_limit.active_limit}% cho tool + FFmpeg (an toàn cho máy, render chậm hơn 1 chút). "
                             f"Đổi mức trong config.json → cpu_limit_percent.")
        else:
            self.log_message("⚠️ Chưa áp dụng được giới hạn CPU (chạy tool bằng run_windows.bat / main.py để bật).")

    def _setup_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)
        
        self.tabs = QTabWidget()
        self.tab_workspace = QWidget()
        self.tab_audio = QWidget()
        
        self.tabs.addTab(self.tab_workspace, "🎬 Quản lý Hàng Đợi (Workspace)")
        self.tabs.addTab(self.tab_audio, "🎧 Trạm Trộn Âm Thanh")
        
        self._build_tab_workspace()
        self._build_tab_audio()
        
        # Khung Nhật ký hệ thống
        log_group = QGroupBox("Nhật ký hệ thống")
        log_layout = QVBoxLayout(log_group)
        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setStyleSheet("background-color: #1e1e1e; color: #00ff00; font-family: Consolas; font-size: 13px;")
        log_layout.addWidget(self.log_console)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        log_layout.addWidget(self.progress_bar)
        
        # Khung chia kéo được: phần lớn chiều cao cho Hàng đợi, Nhật ký thấp lại (kéo thanh ngăn để đổi)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.tabs)
        self.splitter.addWidget(log_group)
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        log_group.setMinimumHeight(110)
        self.splitter.setSizes([640, 170])
        main_layout.addWidget(self.splitter)

    # ==========================================
    # TAB 1: WORKSPACE (HÀNG ĐỢI & ĐƯỜNG DẪN)
    # ==========================================
    def _build_tab_workspace(self):
        layout = QVBoxLayout(self.tab_workspace)
        
        # 1. Quản lý thư mục (Đường dẫn động)
        grp_dir = QGroupBox("1. Thiết lập Thư mục Gốc")
        form_dir = QVBoxLayout(grp_dir)
        
        h1 = QHBoxLayout()
        self.inp_bg_dir = QLineEdit(self.config.get("background_videos_dir", ""))
        self.inp_bg_dir.setPlaceholderText("Chọn thư mục chứa các video phong cảnh... (Để trống tự tạo Nền Đen)")
        self.lbl_bg_count = QLabel("(0 video)")
        self.lbl_bg_count.setStyleSheet("color: #00ff00; font-weight: bold;")
        self.lbl_bg_count.setToolTip("Số video nền · tổng độ dài khi ghép hết tất cả video lại")
        btn_bg = QPushButton("📂 Kho Video Nền")
        btn_bg.clicked.connect(lambda: self._browse_dir(self.inp_bg_dir, "background_videos_dir"))
        h1.addWidget(QLabel("Thư mục Video Nền:")); h1.addWidget(self.inp_bg_dir); h1.addWidget(self.lbl_bg_count); h1.addWidget(btn_bg)
        form_dir.addLayout(h1)
        
        note_out = QLabel("📁 Video, file text và template của mỗi truyện được lưu ngay trong thư mục chứa file mp3 gốc.")
        note_out.setStyleSheet("color: #6c757d; font-style: italic;")
        form_dir.addWidget(note_out)
        layout.addWidget(grp_dir)
        
        # Tự động lưu cache ngay khi gõ hoặc đổi text
        self.inp_bg_dir.textChanged.connect(self._on_bg_dir_changed)
        
        # Cập nhật số lượng ban đầu
        self._on_bg_dir_changed(self.inp_bg_dir.text())

        # 2. Hàng đợi Video
        queue_group = QGroupBox("2. Hàng đợi Media Gốc (Cần Re-up/Vietsub)")
        queue_layout = QVBoxLayout(queue_group)
        
        btn_import = QPushButton("➕ IMPORT MEDIA (VIDEO/AUDIO) GỐC")
        self.btn_import = btn_import
        btn_import.setMinimumHeight(35)
        btn_import.setStyleSheet("background-color: #28a745; color: white; font-weight: bold; font-size: 13px;")
        btn_import.clicked.connect(self._import_source_videos)
        queue_layout.addWidget(btn_import)
        
        self.table_queue = QTableWidget(0, 4)
        self.table_queue.setHorizontalHeaderLabels(["Đường dẫn File", "Thời lượng", "Trạng thái", "Hành động (Canva)"])
        self.table_queue.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table_queue.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        queue_layout.addWidget(self.table_queue)
        
        # Nút Điều khiển
        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("🚀 BẮT ĐẦU RENDER TẤT CẢ")
        self.btn_start.setMinimumHeight(40)
        self.btn_start.setStyleSheet("background-color: #007bff; color: white; font-weight: bold; font-size: 14px;")
        self.btn_start.clicked.connect(self._start_pipeline)
        
        self.btn_stop = QPushButton("🛑 DỪNG LẠI")
        self.btn_stop.setMinimumHeight(40)
        self.btn_stop.setStyleSheet("background-color: #dc3545; color: white; font-weight: bold; font-size: 14px;")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop_pipeline)

        # CÁC NÚT MỚI THÊM
        self.btn_clear_cache = QPushButton("🧹 DỌN RÁC TẠM")
        self.btn_clear_cache.setStyleSheet("background-color: #6c757d; color: white; font-weight: bold;")
        self.btn_clear_cache.clicked.connect(self._clear_all_cache)
        
        self.btn_reset_row = QPushButton("🔄 Reset dòng chọn")
        self.btn_reset_row.clicked.connect(self._reset_selected_rows)
        
        self.btn_del_row = QPushButton("🗑️ Xóa dòng chọn")
        self.btn_del_row.clicked.connect(self._delete_selected_rows)

        self.btn_del_all = QPushButton("🧨 Xóa tất cả")
        self.btn_del_all.setStyleSheet("background-color: #dc3545; color: white;")
        self.btn_del_all.clicked.connect(self._delete_all_rows)

        btn_layout.addWidget(self.btn_start, stretch=3)
        btn_layout.addWidget(self.btn_stop, stretch=1)
        btn_layout.addWidget(self.btn_clear_cache, stretch=1)
        btn_layout.addWidget(self.btn_reset_row, stretch=1)
        btn_layout.addWidget(self.btn_del_row, stretch=1)
        btn_layout.addWidget(self.btn_del_all, stretch=1)
        
        queue_layout.addLayout(btn_layout)
        layout.addWidget(queue_group, stretch=1)  # hàng đợi chiếm hết chiều cao còn lại

    # ==========================================
    # TAB 2: TRẠM TRỘN ÂM THANH
    # ==========================================
    def _build_tab_audio(self):
        layout = QVBoxLayout(self.tab_audio)
        
        grp_voice = QGroupBox("1. Xử lý Giọng đọc gốc (Voice Morphing)")
        l_voice = QVBoxLayout(grp_voice)
        
        self.sl_pitch = self._make_slider(l_voice, "Đổi Tone (Pitch):", -50, 50, self.config.get("pitch_shift", 0), " (Âm)")
        self.sl_speed = self._make_slider(l_voice, "Tốc độ (Speed):", 50, 200, int(self.config.get("speed_factor", 1.0)*100), "%")
        self.sl_vol = self._make_slider(l_voice, "Âm lượng gốc:", 0, 300, self.config.get("audio_volume", 100), "%")
        layout.addWidget(grp_voice)

        # 2. Video nền: băm nhỏ + hiệu ứng (mặc định) hoặc ghép nguyên clip gốc
        grp_bg = QGroupBox("2. Video nền")
        l_bg = QVBoxLayout(grp_bg)
        self.chk_bg_random = QCheckBox("Băm nhỏ video nền + thêm hiệu ứng (lật ngang, zoom/lia chậm, chỉnh màu nhẹ)")
        self.chk_bg_random.setChecked(self.config.get("bg_random_segments", True))
        self.chk_bg_random.stateChanged.connect(self._on_bg_random_changed)
        l_bg.addWidget(self.chk_bg_random)
        self.lbl_bg_random = QLabel()
        self.lbl_bg_random.setWordWrap(True)
        self.lbl_bg_random.setStyleSheet("color: #6c757d; font-style: italic;")
        l_bg.addWidget(self.lbl_bg_random)
        self.chk_4k = QCheckBox("Xuất video 4K (3840x2160, HEVC) — dùng cho thư mục video ngang 4K tự quay")
        self.chk_4k.setChecked(self.config.get("output_4k", False))
        self.chk_4k.setStyleSheet("margin-left: 18px;")
        self.chk_4k.stateChanged.connect(lambda: self._update_config_cache("output_4k", self.chk_4k.isChecked()))
        l_bg.addWidget(self.chk_4k)
        self._on_bg_random_changed(save=False)
        h_quality = QHBoxLayout()
        h_quality.addWidget(QLabel("Chất lượng xuất video:"))
        self.cb_quality = QComboBox()
        from core.video_mixer import EXPORT_QUALITIES
        for key, (label, _) in EXPORT_QUALITIES.items():
            self.cb_quality.addItem(label, key)
        idx = self.cb_quality.findData(self.config.get("export_quality", "standard"))
        self.cb_quality.setCurrentIndex(max(0, idx))
        self.cb_quality.currentIndexChanged.connect(
            lambda: self._update_config_cache("export_quality", self.cb_quality.currentData()))
        h_quality.addWidget(self.cb_quality)
        h_quality.addStretch()
        l_bg.addLayout(h_quality)
        h_zoom = QHBoxLayout()
        self.btn_bg_zoom = QPushButton("🔍 Zoom & căn chỉnh video nền...")
        self.btn_bg_zoom.clicked.connect(self._open_bg_zoom)
        h_zoom.addWidget(self.btn_bg_zoom)
        self.lbl_bg_zoom = QLabel()
        self.lbl_bg_zoom.setStyleSheet("color: #6c757d;")
        h_zoom.addWidget(self.lbl_bg_zoom)
        h_zoom.addStretch()
        l_bg.addLayout(h_zoom)
        self._update_bg_zoom_label()
        layout.addWidget(grp_bg)

        # 3. Phụ đề (Whisper S2T)
        grp_sub = QGroupBox("3. Phụ đề tự động (Whisper S2T)")
        l_sub = QVBoxLayout(grp_sub)
        self.chk_global_whisper = QCheckBox("Bật tạo Phụ đề cho tất cả Video (Nếu tắt, chỉ cắt Intro rồi ghép luôn)")
        self.chk_global_whisper.setChecked(self.config.get("run_whisper", True))
        self.chk_global_whisper.stateChanged.connect(lambda: self._update_config_cache("run_whisper", self.chk_global_whisper.isChecked()))
        l_sub.addWidget(self.chk_global_whisper)
        layout.addWidget(grp_sub)

        btn_preview = QPushButton("🎧 NGHE THỬ DEMO 10 GIÂY")
        btn_preview.setMinimumHeight(40)
        btn_preview.setStyleSheet("background-color: #f39c12; color: white; font-weight: bold; font-size: 13px;")
        btn_preview.clicked.connect(self._preview_audio)
        layout.addWidget(btn_preview)
        layout.addStretch()

    # ==========================================
    # CÁC HÀM TIỆN ÍCH & LOGIC GIAO DIỆN
    # ==========================================
    def _make_slider(self, layout, label_text, v_min, v_max, v_default, unit=""):
        h = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setFixedWidth(100)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(v_min, v_max)
        sl.setValue(v_default)
        val_lbl = QLabel(f"{v_default}{unit}")
        val_lbl.setFixedWidth(50)
        val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sl.valueChanged.connect(lambda v: val_lbl.setText(f"{v}{unit}"))
        h.addWidget(lbl); h.addWidget(sl); h.addWidget(val_lbl)
        layout.addLayout(h)
        return sl

    def _make_color_btn(self, layout, text, hex_color):
        btn = QPushButton(text)
        btn.setStyleSheet(f"background-color: {hex_color}; color: {'white' if hex_color=='#000000' else 'black'}; border-radius: 4px; padding: 4px;")
        btn.setProperty("hex_color", hex_color)
        btn.clicked.connect(lambda: self._choose_color(btn))
        layout.addWidget(btn)
        return btn

    def _choose_color(self, btn):
        curr = QColor(btn.property("hex_color"))
        color = QColorDialog.getColor(curr, self, "Chọn màu")
        if color.isValid():
            hex_c = color.name()
            btn.setProperty("hex_color", hex_c)
            btn.setStyleSheet(f"background-color: {hex_c}; color: {'white' if color.lightness() < 128 else 'black'}; border-radius: 4px; padding: 4px;")

    def _browse_dir(self, line_edit, config_key):
        dir_path = QFileDialog.getExistingDirectory(self, "Chọn Thư Mục", options=QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog)
        if dir_path: 
            line_edit.setText(dir_path)
            
    def _on_bg_random_changed(self, *_, save=True):
        on = self.chk_bg_random.isChecked()
        self.lbl_bg_random.setText(
            "Bật: cắt ngẫu nhiên các đoạn 2-4 phút từ nhiều clip, mỗi đoạn lật/zoom/lia/chỉnh màu khác nhau (chống trùng lặp)."
            if on else
            "Tắt: giữ nguyên cảnh gốc, không hiệu ứng — video ngang đọc thẳng file gốc, ưu tiên cảnh lâu chưa dùng và mỗi video "
            "bắt đầu cảnh ở điểm khác nhau (chống trùng); video dọc giữ như cũ (dựng 2 lớp, chạy từ đầu).")
        self.chk_4k.setEnabled(not on and not self._is_running())   # 4K chỉ áp dụng khi tắt băm nhỏ
        if save:
            self._update_config_cache("bg_random_segments", on)

    def _update_bg_zoom_label(self):
        from core.video_mixer import bg_zoom_label
        self.lbl_bg_zoom.setText(bg_zoom_label(self.config))

    def _open_bg_zoom(self):
        from gui.bg_zoom_dialog import BgZoomDialog
        dlg = BgZoomDialog(self, self.config, self.inp_bg_dir.text().strip(), self.temp_dir)
        if dlg.exec():
            self.config.update(dlg.values())
            self._save_config_to_file()
            self._update_bg_zoom_label()
            self.log_message(f"🔍 Đã lưu zoom & căn chỉnh video nền: {self.lbl_bg_zoom.text()}")

    def _update_config_cache(self, key, value):
        self.config[key] = value
        self._save_config_to_file()
        
    def _on_bg_dir_changed(self, text):
        self._update_config_cache("background_videos_dir", text)
        self._update_bg_video_count()
        
    def _update_bg_video_count(self):
        bg_dir = self.inp_bg_dir.text().strip()
        files = []
        if bg_dir and os.path.exists(bg_dir):
            try:
                valid_ext = [".mp4", ".mov", ".avi", ".mkv"]
                for p in Path(bg_dir).rglob('*'):
                    if p.is_file() and p.suffix.lower() in valid_ext:
                        files.append(p)
            except: pass
        count = len(files)
        self._bg_total_gen = getattr(self, "_bg_total_gen", 0) + 1
        if not files:
            self.lbl_bg_count.setText(f"({count} video)")
            return
        self.lbl_bg_count.setText(f"({count} video · đang tính tổng độ dài...)")
        # Đọc thời lượng từng file chạy nền (hàng trăm file mất vài giây) -> giao diện không bị đứng
        if not hasattr(self, "_bg_total_signals"):
            self._bg_total_signals = _BgTotalSignals()
            self._bg_total_signals.done.connect(self._on_bg_total_done)
            self._bg_dur_cache = {}
        gen = self._bg_total_gen
        threading.Thread(target=self._calc_bg_total, args=(gen, files), daemon=True).start()

    def _calc_bg_total(self, gen, files):
        """Tổng thời lượng mọi video nền (giây) + số file không đọc được. Nhớ kết quả theo (đường dẫn, dung lượng, ngày sửa)."""
        def probe(p):
            try:
                st = p.stat()
                key = (str(p), st.st_size, st.st_mtime)
            except OSError:
                return None
            if key in self._bg_dur_cache:
                return self._bg_dur_cache[key]
            try:
                out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                               '-of', 'default=noprint_wrappers=1:nokey=1', str(p)],
                                              stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
                dur = float(out.decode('utf-8').strip())
            except Exception:
                return None
            self._bg_dur_cache[key] = dur
            return dur
        with ThreadPoolExecutor(max_workers=4) as ex:
            durs = list(ex.map(probe, files))
        ok = [d for d in durs if d]
        self._bg_total_signals.done.emit(gen, len(files), sum(ok), len(files) - len(ok))

    def _on_bg_total_done(self, gen, count, total, n_bad):
        if gen != self._bg_total_gen:
            return   # thư mục đã đổi trong lúc đang tính
        h, rem = divmod(int(round(total)), 3600)
        m, s = divmod(rem, 60)
        bad = f" · {n_bad} file lỗi" if n_bad else ""
        self.lbl_bg_count.setText(f"({count} video · tổng {h:d}:{m:02d}:{s:02d}{bad})")

    def _get_media_duration_str(self, filepath):
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(filepath)]
            dur = float(subprocess.check_output(cmd, creationflags=subprocess.CREATE_NO_WINDOW).decode('utf-8').strip())
            m, s = divmod(int(dur), 60)
            return f"{m:02d}:{s:02d}"
        except: return "00:00"

    def log_message(self, msg):
        self.log_console.append(msg)
        self.log_console.verticalScrollBar().setValue(self.log_console.verticalScrollBar().maximum())
        append_log_file(msg)

    # ==========================================
    def _import_source_videos(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn File Gốc", "", "Media Files (*.mp4 *.mov *.avi *.mkv *.mp3 *.wav)")
        if not files: return
        
        for file in files:
            row = self.table_queue.rowCount()
            self.table_queue.insertRow(row)
            
            item_path = QTableWidgetItem(file)
            item_dur = QTableWidgetItem("Đang tải...")
            item_dur.setTextAlignment(Qt.AlignCenter)
            
            item_status = QTableWidgetItem("Chờ xử lý")
            item_status.setForeground(QColor("orange"))
            item_status.setTextAlignment(Qt.AlignCenter)
            
            self.table_queue.setItem(row, 0, item_path)
            self.table_queue.setItem(row, 1, item_dur)
            self.table_queue.setItem(row, 2, item_status)
            
            self._add_canva_button_to_row(row, file)
            
            if not hasattr(self, 'duration_queue'):
                self.duration_queue = []
                self.duration_timer = QTimer(self)
                self.duration_timer.timeout.connect(self._process_next_duration)
            self.duration_queue.append((item_dur, file))
            
        if hasattr(self, 'duration_timer') and not self.duration_timer.isActive():
            self.duration_timer.start(50)
            
        self._save_queue()

    def _process_next_duration(self):
        if not hasattr(self, 'duration_queue') or not self.duration_queue:
            self.duration_timer.stop()
            self._save_queue()
            return
            
        item_dur, file = self.duration_queue.pop(0)
        try:
            if item_dur.tableWidget() is not None:
                item_dur.setText(self._get_media_duration_str(file))
        except: pass

    def _add_canva_button_to_row(self, row_index, video_path):
        action_widget = QWidget()
        action_layout = QHBoxLayout(action_widget)
        action_layout.setContentsMargins(0, 0, 0, 0)
        
        btn_canva = QPushButton("🎨 Edit Canva")
        btn_canva.setStyleSheet("background-color: #e83e8c; color: white;")
        btn_canva.clicked.connect(lambda checked=False, p=video_path: self._open_template_editor_per_video(p))
        
        action_layout.addWidget(btn_canva)

        # Nút "Tiếp tục" riêng cho từng video đang làm dở (Đã dừng / Lỗi / máy sập giữa chừng):
        # chỉ chạy đúng video này, các bước đã xong (âm thanh, phụ đề, các phần đã render) được dùng lại
        btn_resume = QPushButton("▶ Tiếp tục")
        btn_resume.setStyleSheet("background-color: #fd7e14; color: white; font-weight: bold;")
        btn_resume.setToolTip("Chạy tiếp riêng video này từ chỗ đã dừng (không làm lại từ đầu)")
        btn_resume.clicked.connect(lambda checked=False, w=action_widget: self._resume_row_of(w))
        action_layout.addWidget(btn_resume)
        action_widget.btn_resume = btn_resume
        self.table_queue.setCellWidget(row_index, 3, action_widget)
        self._refresh_resume_button(row_index)

    @staticmethod
    def _is_resumable(status_text: str) -> bool:
        """Video đã bắt đầu nhưng chưa xong: bị Dừng, Lỗi, hoặc tắt tool / máy sập lúc 'Đang chạy (...)'"""
        return status_text.startswith(("Đã dừng", "Lỗi", "Đang "))

    def _refresh_resume_button(self, row_index):
        w = self.table_queue.cellWidget(row_index, 3)
        item = self.table_queue.item(row_index, 2)
        if w is None or not hasattr(w, "btn_resume"):
            return
        running = self._is_running()
        status = item.text() if item else ""
        w.btn_resume.setVisible(self._is_resumable(status) and not running)

    def _refresh_all_resume_buttons(self):
        for r in range(self.table_queue.rowCount()):
            self._refresh_resume_button(r)

    def _resume_row_of(self, action_widget):
        # Tìm số dòng hiện tại của nút (dòng có thể đã xê dịch sau khi xóa dòng khác)
        for r in range(self.table_queue.rowCount()):
            if self.table_queue.cellWidget(r, 3) is action_widget:
                self._start_pipeline(only_rows=[r])
                return

    def _open_template_editor_per_video(self, video_path):
        try:
            from gui.template_editor import TemplateEditor
            from gui.pipeline_worker import template_path_for
            # Template lưu ngay cạnh file mp3 của truyện
            template_path = str(template_path_for(video_path))
            
            dialog = TemplateEditor(self, template_save_path=template_path, video_preview_path=video_path,
                                    background_dir=self.inp_bg_dir.text().strip())
            dialog.exec()
            # Trước đây mỗi lần mở Canva tạo 1 cửa sổ (kèm 2 trình phát video) gắn vào cửa sổ chính, không bao giờ giải phóng
            dialog.deleteLater()
        except ImportError:
            QMessageBox.warning(self, "Lỗi", "Chưa tìm thấy file gui/template_editor.py.")

    def _delete_selected_rows(self):
        for row in sorted(set(index.row() for index in self.table_queue.selectedIndexes()), reverse=True):
            self.table_queue.removeRow(row)
        self._save_queue() 

    def _delete_all_rows(self):
        if QMessageBox.question(self, "Xác nhận", "Bác có chắc muốn xóa TẤT CẢ video trong hàng đợi không?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.table_queue.setRowCount(0)
            self._save_queue()

    def _reset_selected_rows(self):
        selected_rows = sorted(set(index.row() for index in self.table_queue.selectedIndexes()))
        if not selected_rows:
            return QMessageBox.warning(self, "Chưa chọn", "Bác hãy click bôi đen vào các dòng muốn chạy lại nhé!")
            
        for row in selected_rows:
            item_status = self.table_queue.item(row, 2)
            if item_status:
                item_status.setText("Chờ xử lý")
                item_status.setForeground(QColor("orange"))
                
        self._save_queue()
        self.log_message(f"🔄 Đã Reset {len(selected_rows)} video về trạng thái 'Chờ xử lý'.")

    def _clear_all_cache(self):
        reply = QMessageBox.question(self, 'Xác nhận Dọn Rác', 'Bác có chắc chắn muốn xóa toàn bộ file tạm (Audio, Sub...) không?\n(Không ảnh hưởng đến Video thành phẩm.)\n\n'
                                     '⚠️ Video đang làm dở (bị Dừng / máy sập) sẽ mất phần đã làm, lần sau phải chạy lại từ đầu.\n'
                                     'Tool đã TỰ dọn rác sau mỗi video xong, thường không cần bấm nút này.', QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            deleted_count = 0
            if self.temp_dir.exists():
                for item in self.temp_dir.iterdir():
                    try:
                        if item.is_file(): 
                            item.unlink()
                        elif item.is_dir(): 
                            shutil.rmtree(item)
                        deleted_count += 1
                    except Exception: 
                        pass
            QMessageBox.information(self, "Hoàn tất", f"Đã dọn dẹp sạch sẽ {deleted_count} file rác trong Cache!")
            self.log_message(f"🧹 Đã dọn {deleted_count} file rác trong thư mục _work_temp.")

    def _save_queue(self):
        queue_data = []
        for row in range(self.table_queue.rowCount()):
            queue_data.append({
                "video_path": self.table_queue.item(row, 0).text(),
                "duration": self.table_queue.item(row, 1).text(),
                "status": self.table_queue.item(row, 2).text()
            })
        try:
            with open(QUEUE_FILE, "w", encoding="utf-8") as f: json.dump(queue_data, f, ensure_ascii=False, indent=4)
        except: pass

    def _load_queue(self):
        if os.path.exists(QUEUE_FILE):
            try:
                with open(QUEUE_FILE, "r", encoding="utf-8") as f:
                    queue_data = json.load(f)
                    for item in queue_data:
                        row = self.table_queue.rowCount()
                        self.table_queue.insertRow(row)
                        
                        v_path = item.get("video_path", "")
                        self.table_queue.setItem(row, 0, QTableWidgetItem(v_path))
                        
                        item_dur = QTableWidgetItem(item.get("duration", "00:00"))
                        item_dur.setTextAlignment(Qt.AlignCenter)
                        self.table_queue.setItem(row, 1, item_dur)
                        
                        item_status = QTableWidgetItem(item.get("status", "Chờ xử lý"))
                        item_status.setTextAlignment(Qt.AlignCenter)
                        self.table_queue.setItem(row, 2, item_status)
                        
                        self._add_canva_button_to_row(row, v_path)
            except: pass

    # ==========================================
    # CẤU HÌNH (CONFIG)
    # ==========================================
    def _load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f: self.config.update(json.load(f))
            except: pass

    def _save_config_to_file(self):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f: json.dump(self.config, f, ensure_ascii=False, indent=4)

    def _save_config_from_ui(self, show_msg=True):
        self.config["background_videos_dir"] = self.inp_bg_dir.text()
        
        self.config["pitch_shift"] = self.sl_pitch.value()
        self.config["speed_factor"] = self.sl_speed.value() / 100.0
        self.config["audio_volume"] = self.sl_vol.value()
        
        self._save_config_to_file()
        if show_msg: QMessageBox.information(self, "Thành công", "Đã lưu toàn bộ cấu hình hệ thống!")

    # ==========================================
    # LUỒNG RENDER VÀ NGHE THỬ
    # ==========================================
    def _preview_audio(self):
        selected_rows = [index.row() for index in self.table_queue.selectedIndexes()]
        if not selected_rows:
            return QMessageBox.warning(self, "Chú ý", "Hãy click chọn 1 Video trong danh sách Hàng Đợi (Tab 1) để lấy âm thanh nghe thử!")
            
        video_path = self.table_queue.item(selected_rows[0], 0).text()
        if not os.path.exists(video_path):
            return QMessageBox.warning(self, "Lỗi", "Không tìm thấy file Video gốc trên ổ cứng.")
            
        self._save_config_from_ui(show_msg=False)
        self.log_message(f"🎧 Đang trích xuất 10 giây Demo từ video: {Path(video_path).name}...")
        
        try:
            from core.audio_processor import AudioProcessor
            processor = AudioProcessor(str(self.temp_dir), self.log_message)
            temp_out = os.path.join(self.temp_dir, "demo_preview.wav")
            
            success = processor.process(
                source_video=video_path,
                output_wav=temp_out,
                pitch_shift=self.config["pitch_shift"],
                speed_factor=self.config["speed_factor"],
                duration_limit=10,
                volume_pct=self.config.get("audio_volume", 100)
            )
            
            if success and os.path.exists(temp_out):
                os.startfile(temp_out)
                self.log_message("✅ Đã mở trình phát nhạc. Bác nghe thử nhé!")
            else:
                self.log_message("❌ Lỗi khi xuất file Demo.")
        except ImportError:
            QMessageBox.warning(self, "Lỗi", "Chưa tìm thấy lõi core/audio_processor.py.")

    def _set_running_ui(self, running: bool):
        """Đang render: khóa Bắt đầu / Dọn rác / Xóa dòng / Import (xóa dòng làm lệch số hàng worker đang cập nhật,
        Dọn rác xóa luôn file audio đang xử lý)."""
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        for b in (self.btn_clear_cache, self.btn_del_row, self.btn_del_all, self.btn_reset_row, self.btn_import,
                  self.chk_bg_random, self.cb_quality, self.btn_bg_zoom):  # công tắc nền / chất lượng chỉ có tác dụng từ lần bấm Bắt đầu sau -> khóa khi đang chạy cho rõ
            b.setEnabled(not running)
        self.chk_4k.setEnabled(not running and not self.chk_bg_random.isChecked())
        self._running_ui = running
        self._refresh_all_resume_buttons()

    def _is_running(self) -> bool:
        # _running_ui: đã bấm Bắt đầu nhưng luồng chưa kịp chạy / đang chờ dừng -> vẫn coi là đang chạy
        return getattr(self, "_running_ui", False) or (self.worker is not None and self.worker.isRunning())

    def _start_pipeline(self, only_rows=None):
        if self._is_running():
            return
        if self.table_queue.rowCount() == 0:
            return QMessageBox.warning(self, "Lỗi", "Hàng đợi đang trống!")

        self._save_config_from_ui(show_msg=False)
        self._set_running_ui(True)

        queue_data = []
        rows = only_rows if only_rows else range(self.table_queue.rowCount())
        if only_rows:
            self.log_message(f"▶ Tiếp tục video: {Path(self.table_queue.item(only_rows[0], 0).text()).name}")
        for row in rows:
            status_text = self.table_queue.item(row, 2).text()
            if status_text != "Đã xong":
                queue_data.append({
                    "row_index": row, 
                    "video_path": self.table_queue.item(row, 0).text()
                })
        
        if not queue_data:
            self.log_message("⚠️ Tất cả Video trong danh sách đều đã báo 'Đã xong'.")
            self._on_pipeline_finished()
            return
            
        try:
            self.worker = PipelineWorker(queue_data, self.config)
            self.worker.log_signal.connect(self.log_message)
            self.worker.progress_signal.connect(self._update_progress)
            self.worker.status_update_signal.connect(self._update_table_status)
            self.worker.row_progress_signal.connect(self._update_row_progress)
            self.worker.finished_signal.connect(self._on_pipeline_finished)
            
            self.log_message("\n" + "="*50)
            self.log_message("🚀 HỆ THỐNG VIDEO REMAKER BẮT ĐẦU KÍCH HOẠT")
            self.worker.start()
        except Exception as e:
            self.log_message(f"❌ [LỖI KHỞI TẠO LUỒNG] {e}")
            self._on_pipeline_finished()

    def _stop_pipeline(self):
        if self.worker:
            self.log_message("🛑 Nhận lệnh Dừng. Đang dừng bước hiện tại (FFmpeg/Whisper) — chờ vài giây...")
            self.worker.stop()
            # Chỉ bật lại nút Bắt đầu khi luồng cũ thật sự kết thúc (_on_pipeline_finished),
            # tránh 2 luồng render chạy song song xóa file tạm của nhau
            self.btn_stop.setEnabled(False)

    def closeEvent(self, event):
        if self._is_running():
            reply = QMessageBox.question(self, "Đang render",
                                         "Tool đang render video. Thoát bây giờ sẽ DỪNG render (video đang làm dở bị bỏ).\n\nBạn có chắc muốn thoát?",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                event.ignore()
                return
            self.log_message("🛑 Đang dừng render để thoát tool...")
            self.worker.stop()
            # FFmpeg/Whisper kiểm tra cờ Dừng mỗi giây / mỗi khúc -> chờ tối đa 2 phút
            self.worker.wait(120000)
            QApplication.processEvents()  # nhận nốt tín hiệu "Đã dừng" để lưu đúng trạng thái hàng đợi
        super().closeEvent(event)

    @Slot(int, str)
    def _update_progress(self, percent, text):
        self.progress_bar.setValue(percent)
        self.progress_bar.setFormat(f"{text} - %p%")

    @Slot(int, str, str)
    def _update_table_status(self, row_index, status_text, color_name):
        item = self.table_queue.item(row_index, 2)
        if item:
            item.setText(status_text)
            item.setForeground(QColor(color_name))
        self._refresh_resume_button(row_index)
        self._save_queue()

    @Slot(int, str)
    def _update_row_progress(self, row_index, progress_text):
        item = self.table_queue.item(row_index, 2)
        if item: 
            item.setText(f"Đang chạy ({progress_text})")
        self._save_queue() 

    @Slot()
    def _on_pipeline_finished(self):
        self._set_running_ui(False)
        self.progress_bar.setValue(100)
        self.progress_bar.setFormat("Hoàn tất mọi nhiệm vụ!")
        self._update_bg_video_count()