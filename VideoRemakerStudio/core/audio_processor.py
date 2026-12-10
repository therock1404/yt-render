# -*- coding: utf-8 -*-
"""
Module Trạm Xử Lý Âm Thanh (Audio Processor)
Phiên bản RE-UP STUDIO V1.0
- Sử dụng FFmpeg Audio Filters (asetrate, atempo) để ép Pitch và Speed.
- Xử lý luồng Stream trực tiếp từ Video gốc, chống tràn RAM (Out of Memory).
"""

import os
import subprocess
import traceback
from pathlib import Path

class AudioProcessor:
    def __init__(self, temp_dir: str, logger=None):
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._logger = logger

    def log(self, message: str):
        if self._logger:
            self._logger(message)

    def process(self, source_video: str, output_wav: str, pitch_shift: int = 0, speed_factor: float = 1.0, duration_limit: int = 0, volume_pct: int = 100) -> bool:
        """
        Trích xuất và biến đổi âm thanh.
        - pitch_shift: -50 đến 50 (Âm/Trầm đến Cao/Chói)
        - speed_factor: 0.5 đến 2.0 (Chậm đến Nhanh)
        - duration_limit: Số giây cắt ra (Dùng cho chức năng Preview Nghe thử)
        """
        self.log("🎵 [AUDIO CORE] Kích hoạt Trạm trích xuất và mông má âm thanh...")
        
        if not os.path.exists(source_video):
            self.log(f"❌ [LỖI AUDIO] Không tìm thấy video gốc: {source_video}")
            return False

        try:
            # =========================================================
            # TOÁN HỌC FFmpeg: BÙ TRỪ PITCH VÀ TỐC ĐỘ
            # =========================================================
            # 1. Ép Pitch bằng cách thay đổi Sample Rate (Tần số lấy mẫu)
            # 100% tương đương 1 Octave (Quãng tám)
            octaves = pitch_shift / 100.0
            rate_multiplier = 2.0 ** octaves
            new_sample_rate = int(44100 * rate_multiplier)

            # LƯU Ý: Lệnh 'asetrate' đổi Pitch nhưng cũng làm thay đổi luôn Tốc độ.
            # Do đó, cần dùng lệnh 'atempo' để hãm hoặc đẩy tốc độ về đúng ý người dùng.
            # Công thức bù trừ: Tốc độ mục tiêu / Tốc độ bị thay đổi do Pitch
            tempo_adjustment = speed_factor / rate_multiplier

            # Bộ lọc 'atempo' của FFmpeg chỉ chấp nhận giá trị từ 0.5 đến 100.0.
            # Nếu giá trị < 0.5, phải xâu chuỗi nhiều lệnh atempo lại với nhau.
            atempo_filters = []
            temp_adj = tempo_adjustment
            
            while temp_adj < 0.5:
                atempo_filters.append("atempo=0.5")
                temp_adj /= 0.5
            while temp_adj > 2.0:
                atempo_filters.append("atempo=2.0")
                temp_adj /= 2.0
                
            atempo_filters.append(f"atempo={temp_adj}")
            atempo_str = ",".join(atempo_filters)

            # Ghép chuỗi bộ lọc âm thanh hoàn chỉnh
            # aresample=44100 trước: công thức asetrate ở trên giả định nguồn 44.1kHz.
            # Nguồn 48kHz (mp3 YouTube) mà không chuẩn hóa sẽ bị trầm ~2 nửa cung và CHẬM lại thay vì nhanh lên.
            af_str = f"aresample=44100,asetrate={new_sample_rate},{atempo_str},aresample=44100"
            if volume_pct != 100:
                # Thanh trượt "Âm lượng gốc" (%) + chặn đỉnh để không bị rè khi tăng to
                af_str += f",volume={volume_pct / 100.0},alimiter=limit=0.9:level=disabled"

            # =========================================================
            # KÍCH HOẠT ĐỘNG CƠ FFMPEG
            # =========================================================
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(source_video)
            ]

            # Nếu gọi từ Nút "Nghe thử Demo 10s", ta sẽ cắt ngọn video
            if duration_limit > 0:
                cmd.extend(["-t", str(duration_limit)])

            # Chỉ xuất Audio (-vn), ép bộ lọc (-af), xuất chuẩn WAV
            cmd.extend([
                "-vn", 
                "-af", af_str,
                "-c:a", "pcm_s16le", 
                "-ar", "44100",      
                "-ac", "2",          
                str(output_wav)
            ])

            _NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            log_file_path = self.temp_dir / f"audio_ffmpeg_log_{Path(source_video).stem}.txt"
            with open(log_file_path, "w", encoding="utf-8") as log_file:
                process = subprocess.run(
                    cmd, 
                    stdout=subprocess.DEVNULL,
                    stderr=log_file,
                    creationflags=_NO_WINDOW
                )

            if process.returncode != 0:
                err_msg = "Lỗi Audio FFmpeg"
                try:
                    with open(log_file_path, "r", encoding="utf-8") as lf:
                        err_msg = lf.read()
                except: pass
                self.log(f"❌ [LỖI FFMPEG]: {err_msg[-1000:]}")
                return False

            if not os.path.exists(output_wav) or os.path.getsize(output_wav) == 0:
                self.log("❌ [LỖI AUDIO] File xuất ra bị rỗng, có thể video gốc không có luồng âm thanh!")
                return False

            if duration_limit > 0:
                self.log(f"✅ [AUDIO CORE] Trích xuất {duration_limit}s Demo thành công!")
            else:
                self.log("✅ [AUDIO CORE] Đã tách giọng và xử lý Audio Master thành công!")
                
            return True

        except Exception as e:
            self.log(f"❌ [LỖI CRASH AUDIO CORE] {str(e)}")
            self.log(traceback.format_exc())
            return False