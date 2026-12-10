# -*- coding: utf-8 -*-
"""
Điểm khởi đầu (Entry Point) của Video Remaker Studio.
Khởi chạy ứng dụng và giao diện người dùng PySide6.
"""

import os
import sys
import traceback

# Luôn chạy từ thư mục tool (config.json, _work_temp, fonts/ nằm cạnh tool) và ưu tiên ffmpeg.exe/ffprobe.exe
# đi kèm tool: trước đây Windows tìm thấy ffmpeg cài riêng trên máy (vd C:\ffmpeg\bin) trước -> mỗi máy chạy 1 kiểu
APP_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(APP_DIR)
os.environ["PATH"] = APP_DIR + os.pathsep + os.environ.get("PATH", "")
# Bản đóng gói: model Whisper để sẵn trong models/ cạnh tool -> không phải tải lại trên máy mới
if os.path.isdir(os.path.join(APP_DIR, "models")):
    os.environ.setdefault("HF_HUB_CACHE", os.path.join(APP_DIR, "models"))

# Giới hạn CPU cứng (Windows Job Object) cho tool + mọi ffmpeg con: máy tải nặng lâu dễ sập/khởi động lại.
# Mức % lấy từ config.json ("cpu_limit_percent", mặc định 40). Phải chạy TRƯỚC khi tạo tiến trình con nào.
from core.cpu_limit import apply_cpu_limit, DEFAULT_CPU_LIMIT_PERCENT
try:
    import json
    with open(os.path.join(APP_DIR, "config.json"), "r", encoding="utf-8") as _f:
        _cpu_pct = int(json.load(_f).get("cpu_limit_percent", DEFAULT_CPU_LIMIT_PERCENT))
except Exception:
    _cpu_pct = DEFAULT_CPU_LIMIT_PERCENT
CPU_LIMIT_OK, CPU_LIMIT_MSG = apply_cpu_limit(_cpu_pct)

from PySide6.QtWidgets import QApplication, QMessageBox

# Import Cửa sổ chính từ thư mục gui
from gui.main_window import MainWindow, append_log_file

def handle_exception(exc_type, exc_value, exc_traceback):
    """Bắt các lỗi văng ra ngoài hệ thống để tránh app bị crash im lặng"""
    error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    print(f"LỖI HỆ THỐNG CHƯA XỬ LÝ:\n{error_msg}")
    append_log_file(f"LỖI HỆ THỐNG CHƯA XỬ LÝ:\n{error_msg}")
    
    # Chỉ hiện popup nếu có một app instance đang chạy
    if QApplication.instance():
        msg_box = QMessageBox()
        msg_box.setIcon(QMessageBox.Critical)
        msg_box.setWindowTitle("Lỗi Hệ Thống (Crash)")
        msg_box.setText("Đã xảy ra lỗi không xác định. Vui lòng kiểm tra màn hình console/log.")
        msg_box.setDetailedText(error_msg)
        msg_box.exec()

def main():
    # 1. Đăng ký hàm bắt lỗi toàn cục
    sys.excepthook = handle_exception

    # 2. Khởi tạo Application
    app = QApplication(sys.argv)
    
    # 3. Cài đặt thông tin cơ bản
    app.setApplicationName("Video Remaker Studio")
    app.setApplicationVersion("1.0")
    
    # Tùy chỉnh màu nền tối (Dark Theme - Fusion) cơ bản cho app
    app.setStyle("Fusion")
    
    # 4. Mở Giao diện chính
    window = MainWindow()
    window.show()
    
    # 5. Kích hoạt vòng lặp sự kiện của hệ thống (Giữ app không bị tắt)
    sys.exit(app.exec())

if __name__ == "__main__":
    main()