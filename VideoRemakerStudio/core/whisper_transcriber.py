# -*- coding: utf-8 -*-
"""
Module Động cơ Nghe Chép Tả (Whisper Transcriber).
Phiên bản RE-UP STUDIO V2.0 - CHỐNG SẬP (ANTI-CRASH)
- Cơ chế Băm Audio 5 phút: Nghe đến đâu xả RAM đến đó, cam kết không văng tool.
- Tự động bù trừ mốc thời gian (Offset) cho từng khúc.
"""

import os
import gc
import json
import traceback
import subprocess
from pathlib import Path
import sys

# Nạp DLL CUDA (cuBLAS/cuDNN) cài qua pip (nvidia-cublas-cu12, nvidia-cudnn-cu12) để ctranslate2 tìm thấy
if os.name == "nt":
    _nvidia_root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for _bin in _nvidia_root.glob("*/bin"):
        try:
            os.add_dll_directory(str(_bin))
        except (OSError, AttributeError):
            pass
        os.environ["PATH"] = str(_bin) + os.pathsep + os.environ.get("PATH", "")

try:
    from faster_whisper import WhisperModel, BatchedInferencePipeline
except ImportError:
    WhisperModel = None
    BatchedInferencePipeline = None

# Ngưỡng tách dòng phụ đề (Batched trả về đoạn dài ~30s nên phải tự cắt theo từng từ)
SUB_MAX_CHARS = 32       # Dòng dài hơn -> chia đều thành nhiều dòng (~5-7 từ, cỡ chữ 55 rộng tối đa ~570px, gọn trong lớp giữa)
SUB_MAX_GAP_MS = 700     # Ngừng nói lâu -> tách
_SENTENCE_END = (".", "?", "!", "…", "。")
_SOFT_BREAK = (",", ";", ":")


def _text_of(words):
    return "".join(w["word"] for w in words).strip()


def _balance_split(words: list) -> list:
    """Chia 1 câu quá dài thành các phần gần bằng nhau, ưu tiên tách ở dấu phẩy"""
    total = len(_text_of(words))
    if total <= SUB_MAX_CHARS or len(words) < 2:
        return [words]
    parts = -(-total // SUB_MAX_CHARS)  # làm tròn lên
    target = total / parts
    # Vị trí ký tự kết thúc của từng từ -> chọn điểm cắt gần mốc target nhất (dấu phẩy được cộng điểm)
    best_i, best_score, pos = 1, None, 0
    for i in range(len(words) - 1):
        pos += len(words[i]["word"])
        score = abs(pos - target) - (target * 0.35 if words[i]["word"].strip().endswith(_SOFT_BREAK) else 0)
        if pos <= SUB_MAX_CHARS and (best_score is None or score < best_score):
            best_i, best_score = i + 1, score
    return _balance_split(words[:best_i]) + _balance_split(words[best_i:])


def split_into_lines(words: list) -> list:
    """Gom danh sách từ {start_ms, end_ms, word} thành các dòng phụ đề ngắn"""
    sentences, cur = [], []
    for w in words:
        if cur and w["start_ms"] - cur[-1]["end_ms"] >= SUB_MAX_GAP_MS:
            sentences.append(cur)
            cur = []
        cur.append(w)
        if w["word"].strip().endswith(_SENTENCE_END):
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)

    lines = []
    for sent in sentences:
        for part in _balance_split(sent):
            text = _text_of(part)
            if text:
                lines.append({"start_ms": part[0]["start_ms"], "end_ms": part[-1]["end_ms"], "text": text, "words": part})
    return lines


def _srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(timings: list, srt_path) -> int:
    """Ghi phụ đề SRT (cùng mốc thời gian với phụ đề đắp trong video) -> trả về số câu đã ghi"""
    n = 0
    with open(srt_path, "w", encoding="utf-8-sig") as f:  # có BOM để YouTube/Premiere/CapCut đọc đúng tiếng Việt
        for t in timings:
            text = str(t.get("text", "")).strip()
            if not text:
                continue
            n += 1
            f.write(f"{n}\n{_srt_time(t['start_ms'])} --> {_srt_time(t['end_ms'])}\n{text}\n\n")
    return n


class WhisperTranscriber:
    def __init__(self, model_size="large-v3-turbo", device="cuda", compute_type="float16", logger=None, language=None, batch_size=16,
                 should_stop=None):
        self.logger = logger or print
        self.should_stop = should_stop  # should_stop() -> True khi người dùng bấm Dừng (kiểm tra giữa các khúc)
        self.model_size = model_size
        self.language = language  # None = Whisper tự nhận diện ngôn ngữ
        self.device = device
        self.compute_type = compute_type
        # Nghe song song nhiều đoạn 1 lúc trên GPU (BatchedInferencePipeline). CPU chạy tuần tự.
        self.batch_size = batch_size if device == "cuda" else 0
        self.model = None
        self.pipeline = None

    def log(self, msg: str):
        if self.logger:
            self.logger(msg)

    def _get_audio_duration_ms(self, filepath: str) -> int:
        try:
            import wave
            with wave.open(str(filepath), 'r') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                dur_sec = frames / float(rate)
                return int(dur_sec * 1000)
        except Exception as e:
            self.log(f"⚠️ Không đo được độ dài Audio bằng wave module: {e}")
            return 0

    def transcribe(self, audio_path: str, output_json_path: str, include_words: bool = False,
                   progress_path: str = None, resume_key: str = "") -> bool:
        """
        Nghe Audio theo từng Block 5 phút và xuất file JSON Phụ đề.
        include_words: kèm mốc thời gian TỪNG TỪ (dùng để dò cắt intro chính xác kể cả khi
        Whisper gộp câu chào với nội dung truyện thành 1 đoạn dài).
        progress_path: lưu tiến độ sau MỖI khúc nghe xong -> bấm Dừng / máy sập thì lần sau nghe tiếp
        từ khúc kế tiếp thay vì từ đầu (resume_key đổi = audio/model đổi -> bỏ tiến độ cũ).
        """
        if WhisperModel is None:
            self.log("❌ Chưa cài đặt thư viện 'faster-whisper'. Bác hãy gõ: pip install faster-whisper")
            return False

        if not os.path.exists(audio_path):
            self.log(f"❌ Không tìm thấy file Audio Master để nghe chép tả: {audio_path}")
            return False

        model = None
        temp_chunk_prefix = f"{audio_path}_temp_chunk_"

        try:
            self.log("🎧 [Whisper S2T] Đang đo độ dài Audio để băm nhỏ (Chống sập RAM bằng FFmpeg)...")
            
            # Sử dụng FFprobe thay vì nạp toàn bộ Audio vào RAM
            total_duration_ms = self._get_audio_duration_ms(audio_path)
            if total_duration_ms == 0:
                self.log("❌ Lỗi: Không thể đo độ dài Audio bằng FFmpeg.")
                return False
                
            chunk_length_ms = 5 * 60 * 1000  # Cố định băm 5 phút (300,000 ms)
            
            total_chunks = (total_duration_ms // chunk_length_ms) + (1 if total_duration_ms % chunk_length_ms else 0)
            
            self.log(f"🎧 [Whisper S2T] Đã chia Audio thành {total_chunks} khúc.")
            
            if self.model is None:
                self.log(f"🎧 [Whisper S2T] Bắt đầu nạp AI lên {self.device.upper()} (Chỉ nạp 1 lần để tránh sập VRAM)...")
                try:
                    self.model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
                except Exception as e:
                    if self.device != "cuda":
                        raise
                    # Máy không có card NVIDIA / driver lỗi -> nghe bằng CPU (chậm hơn nhưng vẫn chạy)
                    self.log(f"⚠️ Không dùng được GPU NVIDIA cho Whisper ({str(e)[:120]}) → chuyển sang CPU (chậm hơn).")
                    self.device, self.compute_type, self.batch_size = "cpu", "int8", 0
                    self.model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
                if self.batch_size > 1 and BatchedInferencePipeline is not None:
                    self.pipeline = BatchedInferencePipeline(self.model)

            timings = []
            lang = self.language
            done_chunks = 0

            # Tiến độ lần trước (đúng audio, đúng cấu hình) -> bỏ qua các khúc đã nghe xong
            prog_key = f"{resume_key}|{total_duration_ms}|{chunk_length_ms}|{int(include_words)}"
            if progress_path and os.path.exists(progress_path):
                try:
                    with open(progress_path, "r", encoding="utf-8") as f:
                        prog = json.load(f)
                    if prog.get("key") == prog_key and 0 < int(prog.get("done_chunks", 0)) < total_chunks:
                        done_chunks = int(prog["done_chunks"])
                        timings = list(prog.get("timings", []))
                        lang = prog.get("lang") or lang
                        self.log(f"♻️ [Whisper S2T] Đã nghe xong {done_chunks}/{total_chunks} khúc ở lần trước "
                                 f"→ nghe tiếp từ khúc {done_chunks + 1}.")
                except Exception:
                    done_chunks, timings = 0, []

            def save_progress(n):
                if not progress_path:
                    return
                tmp = f"{progress_path}.tmp"
                try:
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump({"key": prog_key, "done_chunks": n, "lang": lang, "timings": timings}, f, ensure_ascii=False)
                    os.replace(tmp, progress_path)
                except Exception:
                    pass

            # =========================================================
            # VÒNG LẶP CHỐNG SẬP: NGHE ĐẾN ĐÂU - XẢ RÁC ĐẾN ĐÓ
            # =========================================================
            for i in range(done_chunks * chunk_length_ms, total_duration_ms, chunk_length_ms):
                if self.should_stop and self.should_stop():
                    self.log("⏹️ [Whisper S2T] Đã dừng theo yêu cầu (phần đã nghe được giữ lại để chạy tiếp).")
                    return False
                chunk_num = (i // chunk_length_ms) + 1
                self.log(f"  -> 🎧 Đang nghe Khúc {chunk_num}/{total_chunks}...")
                
                # 1. Cắt lấy khúc 5 phút và lưu ra ổ cứng bằng FFmpeg
                start_sec = i / 1000.0
                dur_sec = chunk_length_ms / 1000.0
                
                temp_chunk_path = f"{temp_chunk_prefix}{chunk_num}.wav"
                
                cmd_cut = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-ss", str(start_sec), "-i", str(audio_path),
                    "-t", str(dur_sec),
                    "-c:a", "copy", temp_chunk_path
                ]
                _NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(cmd_cut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
                
                # 2. Tính toán độ trễ thời gian (Offset) để cộng bù vào phụ đề
                offset_seconds = start_sec 
                
                # 3. Cho AI nghe riêng khúc 5 phút này
                extra = {"batch_size": self.batch_size} if self.pipeline else {}
                segments, info = (self.pipeline or self.model).transcribe(
                    temp_chunk_path,
                    **extra,
                    beam_size=5,
                    word_timestamps=True,
                    language=lang,
                    vad_filter=True,
                    vad_parameters=dict(min_silence_duration_ms=500)
                )

                if chunk_num == 1 or lang is None:
                    self.log(f"  -> Nhận diện ngôn ngữ: {info.language} (Độ tin cậy: {info.language_probability:.2f})")
                    lang = info.language  # Khóa ngôn ngữ cho các khúc sau

                # 4. Trích xuất text và cộng bù thời gian
                chunk_timings = []
                for segment in segments:
                    # Kiểm tra cờ Dừng giữa các đoạn -> bấm Dừng chỉ chờ vài giây thay vì hết cả khúc 5 phút
                    if self.should_stop and self.should_stop():
                        self.log("⏹️ [Whisper S2T] Đã dừng theo yêu cầu (phần đã nghe được giữ lại để chạy tiếp).")
                        return False
                    text = segment.text.strip()
                    if not text:
                        continue
                        
                    # --- KHÔNG LỌC HARDCODE Ở ĐÂY NỮA ---
                    if not segment.words:
                        chunk_timings.append({
                            "start_ms": int((segment.start + offset_seconds) * 1000),
                            "end_ms": int((segment.end + offset_seconds) * 1000),
                            "text": text
                        })
                        continue

                    words = [
                        {"start_ms": int((w.start + offset_seconds) * 1000), "end_ms": int((w.end + offset_seconds) * 1000), "word": w.word}
                        for w in segment.words
                    ]
                    for line in split_into_lines(words):
                        if not include_words:
                            del line["words"]
                        chunk_timings.append(line)

                # Khúc nghe trọn vẹn mới được ghi vào tiến độ (khúc dừng giữa chừng sẽ nghe lại)
                timings.extend(chunk_timings)
                save_progress(chunk_num)

                # 5. XÓA FILE TẠM VÀ ÉP XẢ RAM NGAY LẬP TỨC
                try:
                    os.remove(temp_chunk_path)
                except:
                    pass
                gc.collect()

            final_timings = timings

            # Ghi toàn bộ dữ liệu ra JSON
            with open(output_json_path, "w", encoding="utf-8") as f:
                json.dump(final_timings, f, ensure_ascii=False, indent=4)
            if progress_path:
                try: os.remove(progress_path)
                except OSError: pass

            self.log(f"✅ [Whisper S2T] Đã xuất xưởng file Timing Phụ đề với {len(final_timings)} câu!")
            return True
            
        except Exception as e:
            self.log(f"❌ [LỖI WHISPER] Không thể hoàn thành chép tả: {str(e)}")
            self.log(traceback.format_exc())
            return False
            
        finally:
            # QUÉT DỌN CUỐI CÙNG: Dọn dẹp tất cả các chunk còn sót lại
            try:
                # File khúc nằm cạnh file audio (_work_temp), không phải thư mục đang chạy
                for f in Path(audio_path).parent.glob(f"{Path(temp_chunk_prefix).name}*.wav"):
                    try: f.unlink()
                    except: pass
            except:
                pass