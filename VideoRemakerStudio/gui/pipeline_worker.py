# -*- coding: utf-8 -*-
"""
Module Tiến trình ngầm (Pipeline Worker).
Phiên bản RE-UP STUDIO V1.0: 
- Luồng 4 bước đồng bộ: Audio -> Whisper -> Trộn Video Nền -> Đắp Canva & Sub.
- Lược bỏ hoàn toàn bot Gemini, Playwright và TTS.
"""

import os
import json
import time
import re
import traceback
import shutil
from pathlib import Path
from PySide6.QtCore import QThread, Signal

# --- IMPORT CÁC TRỤ CỘT CỦA HỆ THỐNG MỚI ---
# (Lưu ý: Bác sẽ cần tạo các file này trong thư mục core/ ở bước tiếp theo)
from core.audio_processor import AudioProcessor
from core.whisper_transcriber import WhisperTranscriber
from core.video_mixer import VideoMixer, _json_load, _json_save, cache_key, file_sig
from core.whisper_transcriber import SUB_MAX_CHARS, write_srt
from core.video_mixer import bg_zoom_from_config


# Mẫu mặc định (ghi mỗi lần "Đồng bộ TẤT CẢ"): dùng cho video chưa có template riêng. Lưu trong thư mục tool.
DEFAULT_TEMPLATE_NAME = "_template_mac_dinh.json"
DEFAULT_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / DEFAULT_TEMPLATE_NAME
# File tạm dùng lại được giữa các video -> không xóa khi dọn rác sau mỗi video
KEEP_TEMP_PREFIXES = ("cta_badge_", "vignette_layer")
PIPELINE_CACHE_VERSION = 1


def sanitize_title(text: str) -> str:
    """Tên an toàn dùng chung cho Template Editor và Pipeline (phải khớp nhau tuyệt đối)."""
    clean_name = re.sub(r'[\\/*?:"<>|.,;:!@#$%^&()\[\]{}…“”‘’\'~`+=：]', "", text)
    return clean_name.replace(" ", "_")[:35].strip("_")


def story_title(source_path) -> str:
    """Tên truyện: tên file mp3, trừ khi tên file chung chung (Audio.mp3, Audio_da_cat.mp3, Voice.mp3...)
    -> lấy tên thư mục chứa nó (mỗi truyện 1 thư mục)."""
    src = Path(source_path)
    if re.match(r"^(audio|voice)([\W_]|$)", src.stem, re.I) and src.parent.name:
        return src.parent.name
    return src.stem


def template_path_for(source_path) -> Path:
    """Template của 1 truyện nằm NGAY cạnh file mp3 gốc (cùng thư mục với video xuất ra)"""
    src = Path(source_path)
    return src.parent / f"template_{sanitize_title(src.stem)}.json"

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
# Câu chào mở đầu kênh (VD: "Xin kính chào quý cô bác ... quay trở lại với kênh Chuyện Nhà Chưa Kể.",
# "Chào quý vị khán giả trên kênh Nhật ký xứ cờ hoa.")
GREETING_MARKERS = [["xin", "kính", "chào"], ["kính", "chào"], ["xin", "chào"], ["chào", "mừng"],
                    ["chào", "quý"], ["chào", "khán"]]
# Phiên bản luật dò cắt đầu (đổi luật -> tăng số để cache dò cũ không bị dùng lại)
TRIM_RULES_VERSION = 2
GREETING_MAX_START_MS = 8000    # Câu chào phải nằm ngay đầu audio
GREETING_MAX_LEN_MS = 15000     # Câu chào dài tối đa (quá dài -> không phải câu chào, không cắt bừa)
CUT_PAD_MS = 300                # Lùi lại 300ms để không mất âm gió của từ đầu tiên


def _norm(word: str) -> str:
    return _PUNCT.sub("", word).strip().lower()


def _find_seq(tokens, seq, start=0):
    for i in range(start, len(tokens) - len(seq) + 1):
        if tokens[i:i + len(seq)] == seq:
            return i
    return -1


def find_story_start(timings, custom_phrase: str = ""):
    """Tìm mốc (ms) bắt đầu nội dung truyện trong bản nghe nháp đầu audio.
    Trả về (cut_ms, lý_do, đoạn_bị_cắt) hoặc (0, None, "") nếu không cần cắt.
    Thứ tự: câu người dùng nhập -> hết câu chào kênh. Không cắt theo cụm 'câu chuyện'
    (luật cũ đó cắt nhầm đoạn mở đầu của truyện bắt đầu bằng lời kể, VD "Có những câu chuyện...")."""
    words = []
    for seg in timings:
        seg_words = [dict(w) for w in seg.get("words") or [] if _norm(w["word"])]
        if not seg_words:  # JSON cũ không có từng từ -> coi cả đoạn là 1 "từ"
            seg_words = [{"start_ms": seg["start_ms"], "end_ms": seg["end_ms"], "word": seg["text"]}]
        seg_words[-1]["_seg_last"] = True  # Whisper ngắt đoạn ở đây
        words.extend(seg_words)
    tokens = [_norm(w["word"]) for w in words]
    # Mỗi phần tử có thể chứa nhiều từ (JSON cũ) -> tách lại để so khớp theo từ
    flat, owner = [], []
    for idx, t in enumerate(tokens):
        for part in t.split():
            flat.append(part); owner.append(idx)

    def text_before(idx):
        return " ".join(w["word"].strip() for w in words[:idx]).strip()

    def cut_before(idx, reason):
        cut = max(0, words[idx]["start_ms"] - CUT_PAD_MS)
        if idx > 0:  # không lùi vào giữa từ trước đó
            cut = max(cut, words[idx - 1]["end_ms"])
        return cut, reason, text_before(idx)

    # 1) Câu BẮT ĐẦU người dùng tự nhập trong Canva
    if custom_phrase.strip():
        seq = [_norm(p) for p in custom_phrase.split() if _norm(p)]
        pos = _find_seq(flat, seq)
        if pos > 0 or (pos == 0 and words[owner[0]]["start_ms"] > 0):
            return cut_before(owner[pos], f"câu bắt đầu '{custom_phrase.strip()}'")

    # 2) Câu chào kênh ở đầu: cắt ngay sau dấu chấm kết thúc câu chào
    for marker in GREETING_MARKERS:
        pos = _find_seq(flat, marker)
        if pos < 0 or words[owner[pos]]["start_ms"] > GREETING_MAX_START_MS:
            continue
        g_start = words[owner[pos]]["start_ms"]
        span = [j for j in range(owner[pos], len(words)) if words[j]["end_ms"] - g_start <= GREETING_MAX_LEN_MS]
        # Ưu tiên dấu chấm kết thúc câu chào
        end_idx = next((j for j in span if words[j]["word"].strip().endswith((".", "!", "?", "…"))), None)
        if end_idx is None:
            # Không có dấu chấm: qua chữ "kênh" + ít nhất 2 chữ tên kênh, rồi lấy chỗ Whisper ngắt đoạn hoặc ngắt hơi (>=0.35s)
            # (Whisper hay ngắt đoạn ngay sau "kênh" -> cắt ở đó sẽ sót lại tên kênh)
            k = next((j for j in span if "kênh" in tokens[j].split()), None)
            if k is not None:
                end_idx = next((j for j in span if j >= k + 2 and j + 1 < len(words)
                                and (words[j].get("_seg_last") or words[j + 1]["start_ms"] - words[j]["end_ms"] >= 350)), None)
        if end_idx is not None and end_idx + 1 < len(words):
            return cut_before(end_idx + 1, "hết câu chào kênh")
    return 0, None, ""


class PipelineWorker(QThread):
    # Các tín hiệu (Signals) kết nối với Giao diện (main_window.py)
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    status_update_signal = Signal(int, str, str)  
    row_progress_signal = Signal(int, str)        
    finished_signal = Signal()

    def __init__(self, queue_data, config):
        super().__init__()
        self.queue_data = queue_data
        self.config = config
        self._is_running = True
        
        # Khởi tạo thư mục Temp và Output
        self.base_temp_dir = Path("_work_temp")
        self.base_temp_dir.mkdir(parents=True, exist_ok=True)
        # Thư mục xuất cũ (bản trước): chỉ còn dùng để tìm template đã lưu ở đó
        legacy_out = self.config.get("output_dir", "")
        self.legacy_output_dir = Path(legacy_out) if legacy_out and os.path.isdir(legacy_out) else None
        
        # Khởi tạo các Động cơ lõi
        # Các Động cơ lõi khác (Whisper sẽ được nạp khi chạy video để phù hợp model)
        self.audio_processor = AudioProcessor(temp_dir=str(self.base_temp_dir), logger=self._log)
        self.whisper = None
        self.current_whisper_model = None
        self.current_whisper_device = None
        self.video_mixer = VideoMixer(
            background_dir=self.config.get("background_videos_dir", ""),
            temp_dir=str(self.base_temp_dir),
            logger=self._log,
            progress_cb=self._on_render_progress,
            should_stop=lambda: not self._is_running,
            bg_random_segments=bool(self.config.get("bg_random_segments", True)),
            output_4k=bool(self.config.get("output_4k", False)),   # chỉ có tác dụng khi tắt băm nhỏ
            export_quality=self.config.get("export_quality", "standard"),
            **bg_zoom_from_config(self.config)   # zoom & căn chỉnh khung video nền
        )
        self._render_row = -1

    def _log(self, message: str):
        self.log_signal.emit(message)

    def _on_render_progress(self, pct: float, text: str):
        """Bước render cuối chiếm đoạn 75% -> 99% của thanh tiến độ"""
        self.progress_signal.emit(75 + int(pct * 0.24), f"B4: {text}")
        # Cột Trạng thái (kèm lưu queue_data.json) chỉ cập nhật khi % đổi, không phải mỗi giây
        if self._render_row >= 0 and int(pct) != getattr(self, "_last_row_pct", None):
            self._last_row_pct = int(pct)
            self.row_progress_signal.emit(self._render_row, f"Render {int(pct)}%")

    def _release_whisper(self):
        """Giải phóng model Whisper cũ khỏi VRAM trước khi nạp model khác"""
        if self.whisper is not None:
            self.whisper.pipeline = None
            self.whisper.model = None
            self.whisper = None
            import gc
            gc.collect()
        self.current_whisper_model = None
        self.current_whisper_device = None

    def stop(self):
        self._is_running = False

    def _sanitize(self, text: str) -> str:
        return sanitize_title(text)

    def run(self):
        try:
            total_items = len(self.queue_data)
            for item_idx, item in enumerate(self.queue_data):
                if not self._is_running: break
                
                row_idx = item["row_index"]
                source_video_path = item["video_path"]  # Đường dẫn file video gốc
                
                # Tên truyện (tên file, hoặc tên thư mục nếu file tên chung chung kiểu Audio.mp3)
                video_name = story_title(source_video_path)
                safe_title = self._sanitize(video_name)
                
                self.status_update_signal.emit(row_idx, "Đang chạy", "blue")
                self._log(f"\n" + "★"*50)
                self._log(f"★ BẮT ĐẦU RE-UP: [{video_name}] ({item_idx+1}/{total_items})")
                
                success = self._process_single_video(source_video_path, safe_title, row_idx)
                
                if success:
                    # Phải đặt "Đã xong" SAU CÙNG: row_progress ghi đè thành "Đang chạy (...)"
                    # khiến lần Render sau app tưởng chưa xong và render lại toàn bộ
                    self.status_update_signal.emit(row_idx, "Đã xong", "green")
                    self._log(f"✅ Hoàn tất chu trình Render cho: {video_name}")
                elif not self._is_running:
                    # Người dùng bấm Dừng: không phải lỗi; lần Bắt đầu sau sẽ làm lại video này
                    self.status_update_signal.emit(row_idx, "Đã dừng", "orange")
                    self._log(f"⏹️ Đã dừng video [{video_name}] theo yêu cầu.")
                else:
                    self.status_update_signal.emit(row_idx, "Lỗi", "red")
                    self._log(f"❌ Video [{video_name}] bị dừng lại do lỗi hệ thống.")
                time.sleep(1)
                
        except Exception as e:
            self._log(f"\n❌ [LỖI CRASH TRỌNG YẾU TẠI WORKER CHÍNH] {str(e)}")
            self._log(traceback.format_exc())
        finally:
            self.finished_signal.emit()

    def _process_single_video(self, source_path: str, safe_title: str, row_idx: int) -> bool:
        # Tạo thư mục xuất xưởng cho riêng video này
        # Video + file text lưu NGAY trong thư mục chứa file mp3 gốc
        out_dir = Path(source_path).parent
        if not out_dir.is_dir() or not os.access(out_dir, os.W_OK):
            self._log(f"❌ Không ghi được vào thư mục của file gốc: {out_dir}")
            return False
        
        final_video_path = out_dir / f"{safe_title}_reup.mp4"
        pitch, speed = self.config.get("pitch_shift", 0), self.config.get("speed_factor", 1.0)
        volume = int(self.config.get("audio_volume", 100))
        audio_key = cache_key({"v": PIPELINE_CACHE_VERSION, "src": file_sig(source_path), "pitch": pitch, "speed": speed, "vol": volume})
        # Cache riêng cho video này: bước nào xong được lưu lại -> máy sập / bấm Dừng thì lần sau làm tiếp.
        # Chỉ xóa khi video đã xuất xong (tự dọn rác). Kèm mã đường dẫn: nhiều truyện cùng tên file (Audio.mp3) không dùng chung cache
        cache_dir = self.base_temp_dir / f"cache_{safe_title}_{cache_key(str(Path(source_path).resolve()))[:8]}"
        legacy_cache = self.base_temp_dir / f"cache_{self._sanitize(Path(source_path).stem)}"   # tên cache của bản cũ
        if not cache_dir.exists() and legacy_cache.is_dir()                 and (_json_load(legacy_cache / "pipeline.json") or {}).get("audio_key") == audio_key:
            try:
                legacy_cache.rename(cache_dir)
                self._log("♻️ Tìm thấy phần đã làm dở của truyện này (cache bản cũ) → làm tiếp.")
            except OSError:
                pass
        cache_dir.mkdir(parents=True, exist_ok=True)
        state_path = cache_dir / "pipeline.json"
        state = _json_load(state_path) or {}
        success = False

        try:
            # ========================================================
            # BƯỚC 1: XỬ LÝ ÂM THANH (TÁCH GỐC -> ÉP PITCH -> CHỈNH SPEED)
            # ========================================================
            self.progress_signal.emit(10, "B1: Đang trích xuất và biến đổi Âm thanh...")
            self.row_progress_signal.emit(row_idx, "Đang xử lý Audio")
            master_audio = cache_dir / "master.wav"
            if state.get("audio_key") == audio_key and master_audio.exists():
                self._log("♻️ Dùng lại âm thanh đã xử lý ở lần chạy trước.")
            else:
                tmp_audio = cache_dir / "master.part.wav"
                audio_success = self.audio_processor.process(
                    source_video=source_path,
                    output_wav=str(tmp_audio),
                    pitch_shift=pitch,
                    speed_factor=speed,
                    volume_pct=volume
                )
                if not audio_success or not self._is_running:
                    return False
                os.replace(tmp_audio, master_audio)
                state = {"audio_key": audio_key}  # âm thanh đổi -> các bước sau làm lại
                _json_save(state_path, state)
            processed_audio_path = master_audio

            # Đọc template Canva trước để lấy cấu hình Whisper
            # Thứ tự tìm: cạnh file mp3 -> thư mục xuất cũ (bản trước) -> Mẫu mặc định (thư mục tool) -> Mẫu mặc định cũ
            root_template = template_path_for(source_path)
            if not root_template.exists() and self.legacy_output_dir:
                legacy_title = re.sub(r'[\\/*?:"<>|.,;:!@#$%^&()\[\]{}…“”‘’\'~`+=]', "", Path(source_path).stem).replace(" ", "_")[:35].strip("_")
                for cand in (self.legacy_output_dir / f"template_{safe_title}.json", self.legacy_output_dir / f"template_{legacy_title}.json"):
                    if cand.exists():
                        root_template = cand
                        break
            if not root_template.exists():
                for cand in (DEFAULT_TEMPLATE_PATH, (self.legacy_output_dir / DEFAULT_TEMPLATE_NAME) if self.legacy_output_dir else None):
                    if cand and cand.exists():
                        self._log(f"🎨 Video chưa có Template riêng → dùng Mẫu mặc định ({cand})")
                        root_template = cand
                        break
            if root_template.exists():
                self._log(f"🎨 Tìm thấy Template: {root_template.name}")
            else:
                self._log(f"⚠️ KHÔNG tìm thấy Template ({root_template.name}) → video sẽ render KHÔNG có sóng/chữ/ảnh/hiệu ứng.")
            target_template = root_template  # dùng thẳng, không chép ra file khác
            template_data = {}
            if root_template.exists():
                try:
                    with open(root_template, "r", encoding="utf-8") as f:
                        template_data = json.load(f)
                except Exception: pass

            # Nút "Bật tạo Phụ đề cho tất cả Video" ở màn hình chính phải thắng template:
            # template/preset cũ lưu run_whisper=false (mặc định của Editor) từng âm thầm tắt Sub + file text
            global_whisper = bool(self.config.get("run_whisper", True))
            template_whisper = bool(template_data.get("run_whisper", False))
            run_whisper = global_whisper or template_whisper
            if run_whisper:
                self._log(f"💬 Phụ đề: BẬT ({'cài đặt chung' if global_whisper else 'template'})")
            else:
                self._log("⚠️ Phụ đề: TẮT (cả cài đặt chung lẫn template đều tắt) → video sẽ KHÔNG có Subtitle và file text.")
            whisper_model = template_data.get("whisper_model", self.config.get("whisper_model", "large-v3-turbo"))
            whisper_device = template_data.get("whisper_device", self.config.get("whisper_device", "cuda"))

            # ========================================================
            # BƯỚC 2: NGHE CHÉP TẢ (WHISPER S2T)
            # ========================================================
            auto_trim_phrase = template_data.get("auto_trim_phrase", "").strip()

            # Whisper sẽ được khởi tạo tự động khi cần (lúc Trim hoặc lúc Full Transcribe)

            # ========================================================
            # BƯỚC 2: AUTO TRIM LOGIC (Cắt bỏ đoạn trước câu bắt đầu)
            # ========================================================
            # Mặc định luôn trim: câu người dùng nhập -> câu chào kênh
            self.progress_signal.emit(40, "B2: Đang nghe nháp 20s đầu để dò tìm câu bắt đầu...")
            self.row_progress_signal.emit(row_idx, "Đang dò cắt câu đầu")

            import subprocess
            trim_key = cache_key({"audio": audio_key, "phrase": auto_trim_phrase, "rules": TRIM_RULES_VERSION})
            trimmed_audio_path = cache_dir / "trimmed.wav"
            trim_cached = (state.get("trim_key") == trim_key and "cut_ms" in state
                           and (state["cut_ms"] <= 200 or trimmed_audio_path.exists()))

            preview_audio = self.base_temp_dir / f"preview_20s_{safe_title}.wav"
            preview_sub = self.base_temp_dir / f"preview_20s_{safe_title}.json"
            
            cut_start_ms = 0
            if trim_cached:
                cut_start_ms = state["cut_ms"]
                self._log(f"♻️ Dùng lại kết quả dò cắt đầu ở lần chạy trước (cắt {cut_start_ms / 1000.0:.2f}s).")
            else:
                cmd_prev = ["ffmpeg", "-y", "-i", str(processed_audio_path), "-t", "20", "-c:a", "pcm_s16le", str(preview_audio)]
                subprocess.run(cmd_prev, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if not trim_cached and preview_audio.exists():
                preview_model = "large-v3-turbo"
                if self.whisper is None or self.current_whisper_model != preview_model or self.current_whisper_device != whisper_device:
                    self._release_whisper()
                    self._log(f"🧠 Đang nạp mô hình Whisper ({preview_model} siêu chuẩn trên {whisper_device}) để dò 20s đầu...")
                    self.whisper = WhisperTranscriber(model_size=preview_model, device=whisper_device, compute_type="float16", logger=self._log,
                                                      should_stop=lambda: not self._is_running)
                    self.current_whisper_model = preview_model
                    self.current_whisper_device = whisper_device
                
                # include_words: cắt theo TỪNG TỪ — Whisper hay gộp câu chào + nội dung truyện thành
                # 1 đoạn dài bắt đầu từ 0s, cắt theo đoạn như trước thì không bao giờ cắt được
                self.whisper.transcribe(str(preview_audio), str(preview_sub), include_words=True)

                if preview_sub.exists():
                    with open(preview_sub, "r", encoding="utf-8") as f:
                        timings_to_check = json.load(f)
                    cut_start_ms, reason, cut_text = find_story_start(timings_to_check, auto_trim_phrase)
                    if reason:
                        self._log(f"✂️ Cắt đầu theo {reason}: bỏ {cut_start_ms/1000.0:.2f}s đầu → \"{cut_text}\"")
                    else:
                        self._log("ℹ️ Không có câu chào kênh trong 20s đầu → giữ nguyên đoạn đầu. "
                                  "(Muốn cắt tới 1 câu cụ thể: nhập 'BẮT ĐẦU từ câu' trong Canva)")
                else:
                    self._log("⚠️ Nghe nháp 20s đầu thất bại → không cắt được đoạn đầu.")

            if not self._is_running:
                return False
            # Dò lại (VD: đổi luật dò) mà điểm cắt y hệt lần trước -> giữ audio đã cắt, phụ đề, render đã làm
            same_cut = (not trim_cached and state.get("audio_key") == audio_key and state.get("cut_ms") == cut_start_ms
                        and (cut_start_ms <= 200 or trimmed_audio_path.exists()))
            if cut_start_ms > 200 and not trim_cached and not same_cut:
                cut_sec = cut_start_ms / 1000.0  # đã lùi sẵn CUT_PAD_MS trong find_story_start
                tmp_trim = cache_dir / "trimmed.part.wav"
                cmd_trim = [
                    "ffmpeg", "-y", "-i", str(processed_audio_path),
                    "-ss", str(cut_sec),
                    "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    str(tmp_trim)
                ]
                subprocess.run(cmd_trim, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if tmp_trim.exists():
                    os.replace(tmp_trim, trimmed_audio_path)
                else:
                    cut_start_ms = 0  # cắt lỗi -> dùng nguyên audio
            if not trim_cached:
                if same_cut:
                    state["trim_key"] = trim_key
                else:
                    state = {"audio_key": audio_key, "trim_key": trim_key, "cut_ms": cut_start_ms}  # các bước sau làm lại
                _json_save(state_path, state)
            if cut_start_ms > 200 and trimmed_audio_path.exists():
                processed_audio_path = trimmed_audio_path

            # ========================================================
            # BƯỚC 2.5: NGHE CHÉP TẢ TẠO SUBTITLE (NẾU BẬT)
            # ========================================================
            sub_timings_path = cache_dir / "subs.json"
            subs_key = cache_key({"trim": trim_key, "cut": cut_start_ms, "model": whisper_model, "max_chars": SUB_MAX_CHARS})
            if same_cut and state.get("subs_key") and sub_timings_path.exists():
                state["subs_key"] = subs_key   # phụ đề làm từ đúng audio đã cắt y hệt -> chỉ đổi khóa
                _json_save(state_path, state)
            if run_whisper and state.get("subs_key") == subs_key and sub_timings_path.exists():
                self._log("♻️ Dùng lại phụ đề đã nghe xong ở lần chạy trước.")
            elif run_whisper:
                self.progress_signal.emit(40, "B2: AI Whisper đang nghe chép tả tạo Subtitle...")
                self.row_progress_signal.emit(row_idx, "Đang dịch Sub")
                # Nạp lại nếu model đang giữ (vd: model nghe nháp) khác model đã chọn cho Sub
                if self.whisper is None or self.current_whisper_model != whisper_model or self.current_whisper_device != whisper_device:
                    self._release_whisper()
                    self._log(f"🧠 Đang nạp mô hình Whisper ({whisper_model} trên {whisper_device})...")
                    self.whisper = WhisperTranscriber(model_size=whisper_model, device=whisper_device, compute_type="float16", logger=self._log,
                                                      should_stop=lambda: not self._is_running)
                    self.current_whisper_model = whisper_model
                    self.current_whisper_device = whisper_device
                    
                tmp_subs = cache_dir / "subs.part.json"
                transcribe_success = self.whisper.transcribe(
                    audio_path=str(processed_audio_path),
                    output_json_path=str(tmp_subs),
                    progress_path=str(cache_dir / "subs.progress.json"),   # Dừng giữa chừng -> lần sau nghe tiếp
                    resume_key=subs_key
                )
                if not transcribe_success or not self._is_running:
                    return False
                os.replace(tmp_subs, sub_timings_path)
                state["subs_key"] = subs_key
                _json_save(state_path, state)
            else:
                self.progress_signal.emit(40, "B2: Bỏ qua tạo Subtitle (Tắt Whisper toàn bộ video)...")
                if sub_timings_path.exists():
                    try: sub_timings_path.unlink()
                    except: pass

            # ========================================================
            # BƯỚC 2.6: XUẤT FILE TEXT LÀM TIÊU ĐỀ & THUMBNAIL
            # ========================================================
            if sub_timings_path.exists():
                try:
                    with open(sub_timings_path, "r", encoding="utf-8") as f:
                        timings_data = json.load(f)
                    
                    full_text = " ".join([t.get("text", "").strip() for t in timings_data if t.get("text")])
                    
                    if full_text:
                        txt_export_path = out_dir / f"{safe_title}_text.txt"
                        with open(txt_export_path, "w", encoding="utf-8") as f:
                            f.write(full_text)
                        self._log(f"📄 Đã xuất file text tiêu đề: {txt_export_path.name}")
                except Exception as e:
                    self._log(f"⚠️ Lỗi khi xuất file text: {e}")
                # File SRT cùng tên video -> trình phát tự nạp, tải thẳng lên YouTube làm phụ đề
                try:
                    srt_path = final_video_path.with_suffix(".srt")
                    n_lines = write_srt(timings_data, srt_path)
                    if n_lines:
                        self._log(f"💬 Đã xuất file phụ đề SRT ({n_lines} câu): {srt_path.name}")
                    else:
                        srt_path.unlink(missing_ok=True)
                except Exception as e:
                    self._log(f"⚠️ Lỗi khi xuất file SRT: {e}")


            # ========================================================
            # BƯỚC 4: RENDER TỔNG HỢP (GHÉP NỀN + ĐẮP CANVA + ĐẮP SUB)
            # ========================================================
            self.progress_signal.emit(70, "B3: Đang tìm Video Nền & Ép khung Full HD 1080p...")
            self.row_progress_signal.emit(row_idx, "Đang Mix Video")
            
            # Truyền tên file sub_timings để video_mixer tự động đọc và xuất ra .ass
            self._render_row = row_idx
            self.video_mixer.last_output_path = None
            mix_success = self.video_mixer.mix_video(
                audio_path=str(processed_audio_path),
                output_path=str(final_video_path),
                sub_timings_json=str(sub_timings_path) if run_whisper else None,
                template_json_path=str(target_template) if target_template.exists() else None,
                cache_dir=str(cache_dir)
            )
            
            if not self._is_running:
                self._log("⏹️ Đã dừng render theo yêu cầu (phần đã làm xong được giữ lại, lần sau sẽ làm tiếp).")
                return False
            if mix_success and self.video_mixer.last_output_path:
                final_video_path = Path(self.video_mixer.last_output_path)   # bản cũ đang bị mở -> đã lưu sang tên_2
            if not mix_success or not final_video_path.exists() or final_video_path.stat().st_size == 0:
                self._log("❌ Lỗi FFmpeg khi đóng gói Video cuối cùng!")
                return False

            self.progress_signal.emit(100, "✅ Hoàn tất xuất xưởng Video!")
            self._log(f"🎉 Siêu phẩm đã ra lò: {final_video_path.name}")
            success = True
            return True

        finally:
            # ========================================================
            # BƯỚC 5: DỌN RÁC THÔNG MINH
            # Xóa các file trung gian (.wav, .json, .ass, video temp)
            # ========================================================
            self._log(f"🧹 Đang tự dọn rác tạm cho video '{safe_title}'...")
            try:
                if success:
                    shutil.rmtree(cache_dir, ignore_errors=True)
                else:
                    self._log("💾 Video chưa xong → giữ lại phần đã làm (cache) để lần sau chạy tiếp.")
                # Giữ lại file nhỏ dùng chung nhiều video (Nút Like lật, vignette); video chưa xong thì giữ cả các clip nền
                # đã chuẩn hóa (chế độ ghép nguyên clip) để lần sau làm tiếp. Xong video thì xóa (mỗi clip nặng cả GB)
                keep = KEEP_TEMP_PREFIXES if success else KEEP_TEMP_PREFIXES + ("fixed_",)
                for file in self.base_temp_dir.iterdir():
                    if file.is_file() and not file.name.startswith(keep):
                        try:
                            file.unlink()
                        except Exception:
                            pass
                    elif file.is_dir() and file.name.startswith("bgseg_"):  # thư mục tạm của bản cũ
                        shutil.rmtree(file, ignore_errors=True)
            except Exception:
                pass