# -*- coding: utf-8 -*-
"""
TOOL CẮT VIDEO HÀNG LOẠT
- Cắt toàn bộ video trong 1 thư mục theo thời gian đặt sẵn (bắt đầu + thời lượng)
- Video ngắn hơn thời lượng cần cắt -> vẫn được copy sang thư mục mới (giữ nguyên)
- Cho chọn thư mục nguồn và nơi lưu
Yêu cầu: Python 3 + FFmpeg (ffmpeg, ffprobe có trong PATH hoặc để cạnh file này)
"""
import os
import sys
import re
import json
import tempfile
from datetime import datetime, timedelta
import shutil
import subprocess
import threading
import time
import queue
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".webm", ".m4v", ".ts", ".3gp"}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # ẩn cửa sổ cmd trên Windows


def find_tool(name):
    here = os.path.dirname(os.path.abspath(sys.argv[0]))
    for cand in (os.path.join(here, name + ".exe"), os.path.join(here, name)):
        if os.path.isfile(cand):
            return cand
    return shutil.which(name)


FFMPEG = find_tool("ffmpeg")
FFPROBE = find_tool("ffprobe")
FFPLAY = find_tool("ffplay")


def parse_time(text):
    """Nhận '90', '1:30', '00:01:30', '1:30.5' -> số giây (float)."""
    text = text.strip().replace(",", ".")
    if not text:
        return 0.0
    parts = text.split(":")
    sec = 0.0
    for p in parts:
        sec = sec * 60 + float(p)
    return sec


def get_duration(path):
    """Lấy thời lượng (giây). Thử nhiều cách vì video ghi livestream hay thiếu thông tin."""
    for entry in ("format=duration", "stream=duration"):
        r = subprocess.run(
            [FFPROBE, "-v", "error", "-show_entries", entry,
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, creationflags=NO_WINDOW)
        vals = []
        for line in r.stdout.split():
            try:
                vals.append(float(line))
            except ValueError:
                pass
        if vals and max(vals) > 0:
            return max(vals)
    return None


def fmt_hms(sec):
    sec = int(round(sec))
    return f"{sec // 3600:02d}h{sec % 3600 // 60:02d}m{sec % 60:02d}s"


DUR_RE = re.compile(r"\d{2}h\d{2}m\d{2}s")


TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}")


def out_name(name, new_len, offset=None, part=None):
    """Đặt tên file mới:
    - đổi phần thời lượng (vd _02h36m50s) thành thời lượng mới
    - nếu tên có giờ ghi (vd 2026-10-23_18-50-07) thì cộng thêm thời điểm bắt đầu của đoạn
    - nếu không có giờ ghi mà đang chia nhiều đoạn thì thêm _p001, _p002..."""
    base, ext = os.path.splitext(name)
    new = fmt_hms(new_len)
    has_ts = False
    if offset is not None:
        m = TS_RE.search(base)
        if m:
            try:
                t = datetime.strptime(m.group(), "%Y-%m-%d_%H-%M-%S") + timedelta(seconds=round(offset))
                base = base[:m.start()] + t.strftime("%Y-%m-%d_%H-%M-%S") + base[m.end():]
                has_ts = True
            except ValueError:
                pass
    if DUR_RE.search(base):
        base = DUR_RE.sub(new, base)
    else:
        base = f"{base}_{new}"
    if part is not None and not has_ts:
        base = f"{base}_p{part:03d}"
    return base + ext


def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while os.path.exists(f"{base}_{i}{ext}"):
        i += 1
    return f"{base}_{i}{ext}"


def cut_segment(src, dst, ss, t, fast_mode):
    """Cắt 1 đoạn [ss, ss+t] từ src ra dst. Trả về (trạng thái, ghi chú)."""
    if fast_mode:  # cắt nhanh, không encode lại (có thể lệch ~1-2s theo keyframe)
        cmd = [FFMPEG, "-y", "-ss", str(ss), "-i", src, "-t", str(t),
               "-map", "0:v?", "-map", "0:a?", "-c", "copy",
               "-avoid_negative_ts", "make_zero", dst]
    else:          # cắt chính xác từng khung hình (encode lại)
        cmd = [FFMPEG, "-y", "-ss", str(ss), "-i", src, "-t", str(t),
               "-map", "0:v?", "-map", "0:a?",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
               "-c:a", "aac", "-b:a", "192k", dst]
        if os.path.splitext(dst)[1].lower() in (".mp4", ".mov", ".m4v"):
            cmd[-1:-1] = ["-movflags", "+faststart"]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="ignore", creationflags=NO_WINDOW)
    if r.returncode != 0 or not os.path.isfile(dst):
        return "LỖI", (r.stderr.strip().splitlines() or ["ffmpeg lỗi"])[-1]
    return "CẮT", f"đoạn {fmt_hms(ss)} -> {fmt_hms(ss + t)} ({fmt_hms(get_duration(dst) or 0)})"


def process_one(src, out_dir, start, length, fast_mode, split_mode, min_last, log):
    """Xử lý 1 video. log(trạng thái, file đích, ghi chú) được gọi cho từng file tạo ra."""
    dur = get_duration(src)
    name = os.path.basename(src)

    # Video ngắn hơn (hoặc bằng) đoạn cần cắt -> copy nguyên
    if dur is not None and dur <= start + length:
        dst = unique_path(os.path.join(out_dir, name))
        shutil.copy2(src, dst)
        log("COPY", dst, f"video {fmt_hms(dur)} ngắn hơn {fmt_hms(start + length)} -> giữ nguyên")
        return

    if not split_mode or dur is None:
        dst = unique_path(os.path.join(out_dir, out_name(name, length)))
        st, note = cut_segment(src, dst, start, length, fast_mode)
        log(st, dst, note)
        return

    # Chia thành nhiều đoạn
    ss, part = start, 1
    while ss < dur - 0.5:
        t = min(length, dur - ss)
        if t < length and t < min_last:
            log("BỎ", "", f"đoạn cuối chỉ {fmt_hms(t)} (< {fmt_hms(min_last)}) -> bỏ qua")
            break
        dst = unique_path(os.path.join(out_dir, out_name(name, t, offset=ss, part=part)))
        st, note = cut_segment(src, dst, ss, t, fast_mode)
        log(st, dst, f"[{part}] " + note)
        ss += length
        part += 1



# ======================= CẮT & GHÉP (chọn đoạn thủ công) =======================
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma", ".opus"}


def fmt_clock(sec):
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def probe_media(path):
    """Trả về dict: dur, has_v, has_a, w, h, fps."""
    info = {"dur": get_duration(path), "has_v": False, "has_a": False, "w": 0, "h": 0, "fps": 30.0}
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries",
         "stream=codec_type,width,height,avg_frame_rate,r_frame_rate:stream_disposition=attached_pic",
         "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", errors="ignore", creationflags=NO_WINDOW)
    try:
        streams = json.loads(r.stdout).get("streams", [])
    except Exception:
        streams = []
    for st in streams:
        if st.get("codec_type") == "audio":
            info["has_a"] = True
        elif st.get("codec_type") == "video" and not st.get("disposition", {}).get("attached_pic") \
                and not info["has_v"]:
            info["has_v"] = True
            info["w"], info["h"] = int(st.get("width") or 0), int(st.get("height") or 0)
            for key in ("avg_frame_rate", "r_frame_rate"):
                try:
                    a, b = st.get(key, "0/1").split("/")
                    f = float(a) / float(b)
                    if 1 <= f <= 120:
                        info["fps"] = f
                        break
                except Exception:
                    pass
    return info


def run_ff(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="ignore", creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip().splitlines() or ["ffmpeg lỗi"])[-1])


def seg_cmd(seg, dst, mode, W=0, H=0, fps=30.0, for_merge=False):
    """Lệnh ffmpeg cắt 1 đoạn. mode = 'mp4' hoặc 'mp3'."""
    path, a, b, info = seg["file"], seg["start"], seg["end"], seg["info"]
    cmd = [FFMPEG, "-y", "-ss", str(a), "-i", path, "-t", str(b - a)]
    if mode == "mp3":
        cmd += ["-map", "0:a:0", "-vn", "-ar", "44100", "-ac", "2"]
        cmd += ["-c:a", "pcm_s16le"] if for_merge else ["-c:a", "libmp3lame", "-b:a", "192k"]
        return cmd + [dst]
    if not info["has_a"]:  # video không có tiếng -> thêm tiếng im lặng để ghép không lỗi
        cmd += ["-f", "lavfi", "-t", str(b - a), "-i", "anullsrc=r=44100:cl=stereo"]
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    if for_merge:  # đưa mọi đoạn về cùng khung hình / fps để ghép
        cmd += ["-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                       f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.3f}"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart", dst]
    return cmd


def keep_remaining(segs, min_piece=0.05):
    """Chế độ XÓA: trả về các phần còn lại của từng file sau khi bỏ các đoạn đã cắt.
    File xếp theo thứ tự xuất hiện trong danh sách, phần còn lại xếp theo thời gian."""
    order, by_file = [], {}
    for sg in segs:
        if sg["file"] not in by_file:
            order.append(sg["file"])
            by_file[sg["file"]] = {"info": sg["info"], "cuts": []}
        by_file[sg["file"]]["cuts"].append((sg["start"], sg["end"]))
    out = []
    for f in order:
        info, cuts = by_file[f]["info"], sorted(by_file[f]["cuts"])
        dur = info["dur"] or max(b for _, b in cuts)
        t = 0.0
        for a, b in cuts:
            if a - t >= min_piece:
                out.append({"file": f, "start": t, "end": a, "info": info})
            t = max(t, b)
        if dur - t >= min_piece:
            out.append({"file": f, "start": t, "end": dur, "info": info})
    return out


def merge_segments(segs, dst, mode, log, fast=False):
    """Cắt từng đoạn rồi ghép thành 1 file dst."""
    tmp = tempfile.mkdtemp(prefix="catghep_")
    try:
        W = H = 0
        fps = 30.0
        if mode == "mp4":
            first = segs[0]["info"]
            W, H, fps = first["w"] // 2 * 2 or 1280, first["h"] // 2 * 2 or 720, first["fps"]
            log(f"Khung hình chung: {W}x{H}, {fps:.2f} fps (lấy theo đoạn đầu tiên)")
        parts = []
        if fast and mode == "mp4":
            log("Chế độ ghép nhanh: không encode lại (điểm cắt có thể lệch theo keyframe)")
        for i, sg in enumerate(segs, 1):
            part = os.path.join(tmp, f"p{i:04d}." + ("wav" if mode == "mp3" else "mp4"))
            log(f"  Cắt đoạn {i}/{len(segs)}: {os.path.basename(sg['file'])} "
                f"[{fmt_clock(sg['start'])} → {fmt_clock(sg['end'])}]")
            if fast and mode == "mp4":
                run_ff([FFMPEG, "-y", "-ss", str(sg["start"]), "-i", sg["file"], "-t", str(sg["end"] - sg["start"]),
                        "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-avoid_negative_ts", "make_zero", part])
            else:
                run_ff(seg_cmd(sg, part, mode, W, H, fps, for_merge=True))
            parts.append(part)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for pp in parts:
                f.write("file '" + pp.replace("\\", "/").replace("'", "'\\''") + "'\n")
        log("  Đang ghép...")
        cmd = [FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst]
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"] if mode == "mp3" else ["-c", "copy", "-movflags", "+faststart"]
        run_ff(cmd + [dst])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)



def fmt_t(sec):
    """Giờ:phút:giây.phần mười  (vd 0:01:30.5)"""
    sec = max(0.0, sec)
    d = int(round(sec * 10))
    s, t = divmod(d, 10)
    out = f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return out + (f".{t}" if t else "")


def load_peaks(path, cb, stop):
    """Đọc sóng âm: 100 điểm / giây. Gọi cb(list) khi xong (None nếu không có tiếng)."""
    try:
        pr = subprocess.Popen([FFMPEG, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "2000",
                               "-f", "u8", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=NO_WINDOW)
        peaks, rest = [], b""
        while True:
            if stop():
                pr.kill(); return
            buf = pr.stdout.read(20 * 8000)
            if not buf:
                break
            buf = rest + buf
            n = len(buf) // 20 * 20
            rest = buf[n:]
            mv = memoryview(buf)
            for i in range(0, n, 20):
                ch = mv[i:i + 20]
                peaks.append(max(max(ch) - 128, 128 - min(ch)))
        pr.wait()
        if not peaks:
            return cb(None)
        m = max(peaks) or 1
        cb([v / m for v in peaks])
    except Exception:
        cb(None)


PV_W, PV_H = 352, 198
PLAY_FPS = 20
PV_VF = (f"scale={PV_W}:{PV_H}:force_original_aspect_ratio=decrease,"
         f"pad={PV_W}:{PV_H}:(ow-iw)/2:(oh-ih)/2")


class Timeline(ttk.Frame):
    """Thanh timeline: kéo kim đỏ để xem, kéo cờ xanh/cam để chọn điểm đầu/cuối, lăn chuột để phóng to."""
    H = 104
    RULER = 20

    def __init__(self, master, on_sel=None, on_ph=None, on_press=None, on_release=None):
        super().__init__(master)
        self.on_sel, self.on_ph = on_sel, on_ph
        self.on_press_cb, self.on_release_cb = on_press, on_release
        self.cut_a = None      # điểm bắt đầu của lần CUT đang dở
        self._last_full = 0.0
        self.cv = tk.Canvas(self, height=self.H, bg="#1e1e24", highlightthickness=1,
                            highlightbackground="#555", cursor="hand2")
        self.cv.pack(fill="x")
        self.sb = ttk.Scrollbar(self, orient="horizontal", command=self.scroll)
        self.sb.pack(fill="x")
        self.dur = 0.0
        self.vs, self.vl = 0.0, 1.0
        self.ph = 0.0
        self.sel = [0.0, 0.0]
        self.peaks = None
        self.peaks_sec = None
        self.msg = "Chọn file để hiện timeline"
        self.marks = []
        self.mark_color = "#2f5d3a"
        self.drag = None
        self.token = 0
        cv = self.cv
        cv.bind("<Configure>", lambda e: self.redraw())
        cv.bind("<Button-1>", self.press)
        cv.bind("<B1-Motion>", self.motion)
        cv.bind("<ButtonRelease-1>", self.release)
        cv.bind("<MouseWheel>", lambda e: self.zoom(0.8 if e.delta > 0 else 1.25, e.x))
        cv.bind("<Button-4>", lambda e: self.zoom(0.8, e.x))
        cv.bind("<Button-5>", lambda e: self.zoom(1.25, e.x))
        cv.bind("<Motion>", self.hover)

    # ----- dữ liệu -----
    def load(self, path, dur):
        self.token += 1
        tok = self.token
        self.dur = dur or 0.0
        self.vs, self.vl = 0.0, max(self.dur, 1.0)
        self.ph = 0.0
        self.sel = [0.0, self.dur]
        self.peaks = self.peaks_sec = None
        self.msg = "Đang đọc sóng âm..."
        self.redraw()

        def done(pk):
            def apply():
                if tok != self.token:
                    return
                self.peaks = pk
                if pk:
                    self.peaks_sec = [max(pk[i:i + 100]) for i in range(0, len(pk), 100)]
                self.msg = "" if pk else "(file không có tiếng)"
                self.redraw()
            self.after(0, apply)
        threading.Thread(target=load_peaks, args=(path, done, lambda: tok != self.token), daemon=True).start()

    def set_sel(self, a, b, notify=False):
        a = min(max(0.0, a), self.dur)
        b = min(max(0.0, b), self.dur)
        if b < a:
            a, b = b, a
        self.sel = [a, b]
        self.redraw()
        if notify and self.on_sel:
            self.on_sel(a, b)

    def set_ph(self, t, notify=True):
        self.ph = min(max(0.0, t), self.dur)
        if self.ph < self.vs or self.ph > self.vs + self.vl:  # kim chạy ra ngoài -> cuộn theo
            self.vs = min(max(0.0, self.ph - self.vl / 2), max(0.0, self.dur - self.vl))
        self.redraw()
        if notify and self.on_ph:
            self.on_ph(self.ph)

    # ----- toạ độ -----
    def W(self):
        return max(10, self.cv.winfo_width() - 2)

    def x2t(self, x):
        return min(max(0.0, self.vs + x / self.W() * self.vl), self.dur)

    def t2x(self, t):
        return (t - self.vs) / self.vl * self.W()

    # ----- chuột -----
    def press(self, e):
        self.cv.focus_set()
        if self.dur <= 0:
            return
        if self.on_press_cb:
            self.on_press_cb()
        xa, xb = self.t2x(self.sel[0]), self.t2x(self.sel[1])
        if abs(e.x - xa) <= 7 and abs(e.x - xa) <= abs(e.x - xb):
            self.drag = "a"
        elif abs(e.x - xb) <= 7:
            self.drag = "b"
        else:
            self.drag = "ph"
            self.set_ph(self.x2t(e.x), notify=False)

    def motion(self, e):
        if not self.drag or self.dur <= 0:
            return
        if e.x < 0 or e.x > self.W():  # kéo ra mép -> tự cuộn
            self.vs = min(max(0.0, self.vs + (self.vl * 0.03) * (1 if e.x > 0 else -1)), max(0.0, self.dur - self.vl))
        t = self.x2t(min(max(0, e.x), self.W()))
        if self.drag == "a":
            self.sel[0] = min(t, self.sel[1] - 0.1)
            self.ph = self.sel[0]
        elif self.drag == "b":
            self.sel[1] = max(t, self.sel[0] + 0.1)
            self.ph = self.sel[1]
        else:
            self.ph = t
        self.redraw()
        if self.drag in ("a", "b") and self.on_sel:
            self.on_sel(*self.sel)
        if self.on_ph:
            self.on_ph(self.ph)

    def release(self, e):
        if self.drag and self.on_ph:
            self.on_ph(self.ph)
        was = self.drag
        self.drag = None
        if was and self.on_release_cb:
            self.on_release_cb()

    def follow(self, t):
        """Dùng khi đang phát: di kim nhanh, timeline tự lật trang theo kim."""
        self.ph = min(max(0.0, t), self.dur)
        W = self.W()
        if self.ph < self.vs or self.ph > self.vs + self.vl * 0.97:
            self.vs = min(max(0.0, self.ph - self.vl * 0.05), max(0.0, self.dur - self.vl))
            self.redraw()
            return
        now = time.time()
        if self.cut_a is not None and now - self._last_full > 0.15:
            self.redraw()
            return
        xp = self.t2x(self.ph)
        self.cv.coords("phl", xp, 0, xp, self.H)
        self.cv.coords("phh", xp - 6, 0, xp + 6, 0, xp, 8)

    def hover(self, e):
        if self.dur <= 0:
            return
        xa, xb = self.t2x(self.sel[0]), self.t2x(self.sel[1])
        self.cv.config(cursor="sb_h_double_arrow" if min(abs(e.x - xa), abs(e.x - xb)) <= 7 else "hand2")

    # ----- zoom / cuộn -----
    def zoom(self, f, x=None):
        if self.dur <= 0:
            return
        x = self.W() / 2 if x is None else x
        t = self.x2t(x)
        self.vl = min(max(self.vl * f, min(5.0, self.dur)), self.dur)
        self.vs = min(max(0.0, t - x / self.W() * self.vl), max(0.0, self.dur - self.vl))
        self.redraw()

    def zoom_sel(self):
        if self.dur <= 0:
            return
        a, b = self.sel
        span = max(b - a, 5.0)
        self.vl = min(span * 1.2, self.dur)
        self.vs = min(max(0.0, a - span * 0.1), max(0.0, self.dur - self.vl))
        self.redraw()

    def zoom_all(self):
        self.vs, self.vl = 0.0, max(self.dur, 1.0)
        self.redraw()

    def scroll(self, *args):
        if self.dur <= 0:
            return
        if args[0] == "moveto":
            self.vs = float(args[1]) * self.dur
        elif args[0] == "scroll":
            step = self.vl * (0.9 if args[2] == "pages" else 0.1)
            self.vs += int(args[1]) * step
        self.vs = min(max(0.0, self.vs), max(0.0, self.dur - self.vl))
        self.redraw()

    # ----- vẽ -----
    def redraw(self):
        cv = self.cv
        self._last_full = time.time()
        cv.delete("all")
        W, H, R = self.W(), self.H, self.RULER
        if self.dur <= 0:
            cv.create_text(W / 2, H / 2, text=self.msg, fill="#aaa")
            self.sb.set(0, 1)
            return
        self.sb.set(self.vs / self.dur, (self.vs + self.vl) / self.dur)
        cv.create_rectangle(0, 0, W + 2, R, fill="#2b2b33", outline="")
        # vạch thời gian
        step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200)
                     if s / self.vl * W >= 75), 7200)
        t = (self.vs // step) * step
        while t <= self.vs + self.vl:
            x = self.t2x(t)
            if x >= 0:
                cv.create_line(x, R - 6, x, R, fill="#888")
                cv.create_text(x + 3, 2, text=fmt_t(t), anchor="nw", fill="#ccc", font=("Segoe UI", 8))
            t += step
        # đoạn đã thêm của file này
        for a, b in self.marks:
            xa, xb = self.t2x(a), self.t2x(b)
            if xb >= 0 and xa <= W:
                cv.create_rectangle(xa, R, xb, H, fill=self.mark_color, outline="",
                                    stipple="gray50" if self.mark_color != "#2f5d3a" else "")
        # vùng chọn
        xa, xb = self.t2x(self.sel[0]), self.t2x(self.sel[1])
        cv.create_rectangle(xa, R, xb, H, fill="#2d5f8a", outline="")
        # sóng âm
        mid, amp = (R + H) / 2, (H - R) / 2 - 3
        pk = self.peaks
        if pk:
            spp = self.vl / W  # giây / pixel
            src, rate = (self.peaks_sec, 1) if spp > 1.0 and self.peaks_sec else (pk, 100)
            n = len(src)
            for x in range(0, W, 1):
                i0 = int((self.vs + x * spp) * rate)
                i1 = max(i0 + 1, int((self.vs + (x + 1) * spp) * rate))
                if i0 >= n:
                    break
                v = max(src[i0:min(i1, n)])
                h = max(1, v * amp)
                cv.create_line(x, mid - h, x, mid + h, fill="#9fd3ff")
        else:
            cv.create_line(0, mid, W, mid, fill="#555")
            if self.msg:
                cv.create_text(W / 2, mid, text=self.msg, fill="#aaa")
        # đoạn CUT đang dở (từ lần bấm CUT thứ nhất đến kim)
        if self.cut_a is not None:
            xc, xp2 = self.t2x(self.cut_a), self.t2x(self.ph)
            cv.create_rectangle(min(xc, xp2), R, max(xc, xp2), H, fill="#ff4d4d", outline="", stipple="gray50")
            if -10 <= xc <= W + 10:
                cv.create_line(xc, R, xc, H, fill="#ff4d4d", width=3)
                cv.create_rectangle(xc - 14, R, xc + 14, R + 13, fill="#ff4d4d", outline="")
                cv.create_text(xc, R + 7, text="✂", fill="white", font=("Segoe UI", 8, "bold"))
        # cờ điểm đầu / cuối
        flags = () if self.cut_a is not None else ((xa, "#3ddc84", "ĐẦU"), (xb, "#ff9f1a", "CUỐI"))
        for x, col, txt in flags:
            if -10 <= x <= W + 10:
                cv.create_line(x, R, x, H, fill=col, width=3)
                cv.create_rectangle(x - 16, R, x + 16, R + 13, fill=col, outline="")
                cv.create_text(x, R + 7, text=txt, fill="black", font=("Segoe UI", 7, "bold"))
        # kim phát
        xp = self.t2x(self.ph)
        cv.create_line(xp, 0, xp, H, fill="#ff3b3b", width=2, tags="phl")
        cv.create_polygon(xp - 6, 0, xp + 6, 0, xp, 8, fill="#ff3b3b", tags="phh")


class MergeTab(ttk.Frame):
    """Tab: chọn từng file video/mp3, chọn nhiều đoạn, xuất riêng hoặc ghép lại."""

    def __init__(self, master):
        super().__init__(master)
        self.segs = []
        self.cur_info = None
        self.file = tk.StringVar()
        self.a = tk.StringVar(value="0:00:00")
        self.b = tk.StringVar()
        self.dur_lbl = tk.StringVar(value="")
        self.merge = tk.BooleanVar(value=True)
        self.keep = tk.StringVar(value="keep")
        self.fast_merge = tk.BooleanVar(value=False)
        self.mode = tk.StringVar(value="mp4")
        self.out_dir = tk.StringVar()
        self.out_name = tk.StringVar(value="video_ghep")
        self.running = False
        self.player = None
        self.pv_job = None
        self.pv_tok = 0
        self.pv_img = None
        self.pv_dir = tempfile.mkdtemp(prefix="catghep_pv_")
        self.playing = False
        self.play_gen = 0
        self.procs = []
        self.speed = tk.StringVar(value="1x")
        self.cut_msg = tk.StringVar(value="")
        self._was_playing = False
        self._warned_audio = False
        self._build()
        self.refresh()
        self.winfo_toplevel().bind("<KeyPress>", self.on_key, add="+")

    def _build(self):
        pad = {"padx": 8, "pady": 4}
        f = ttk.LabelFrame(self, text="1. Chọn file, kéo timeline để chọn đoạn cần cắt")
        f.pack(fill="x", **pad)
        top = ttk.Frame(f); top.pack(fill="x", padx=6, pady=(4, 0))
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="File video / mp3:").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.file).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(top, text="Chọn file...", command=self.pick_file).grid(row=0, column=2, padx=2)
        ttk.Button(top, text="Mở bằng trình phát", command=self.preview).grid(row=0, column=3, padx=2)
        ttk.Label(top, textvariable=self.dur_lbl, foreground="#0a6").grid(row=1, column=1, columnspan=3, sticky="w", padx=4)

        body = ttk.Frame(f); body.pack(fill="x", padx=6, pady=4)
        # khung xem hình tại vị trí kim đỏ
        self.pv_blank = tk.PhotoImage(width=PV_W, height=PV_H)
        self.pv = tk.Label(body, image=self.pv_blank, compound="center", bg="black", fg="#888",
                           text="Màn hình xem video", font=("Segoe UI", 11))
        self.pv.pack(side="left", padx=(0, 8), anchor="n")
        right = ttk.Frame(body); right.pack(side="left", fill="both", expand=True)
        self.tl = Timeline(right, on_sel=self.tl_sel, on_ph=self.tl_ph,
                           on_press=self.tl_press, on_release=self.tl_release)
        self.tl.pack(fill="x")
        self.ph_lbl = tk.StringVar(value="Vị trí: 0:00:00")

        c1 = ttk.Frame(right); c1.pack(fill="x", pady=(4, 0))
        for txt, d in (("◀◀ 10s", -10), ("◀ 1s", -1), ("◀ 0.1s", -0.1)):
            ttk.Button(c1, text=txt, width=7, command=lambda d=d: self.step(d)).pack(side="left", padx=1)
        ttk.Label(c1, textvariable=self.ph_lbl, width=17, anchor="center",
                  font=("Segoe UI", 10, "bold"), foreground="#d22").pack(side="left", padx=4)
        for txt, d in (("0.1s ▶", 0.1), ("1s ▶", 1), ("10s ▶▶", 10)):
            ttk.Button(c1, text=txt, width=7, command=lambda d=d: self.step(d)).pack(side="left", padx=1)
        ttk.Button(c1, text="🔍+", width=4, command=lambda: self.tl.zoom(0.5)).pack(side="right", padx=1)
        ttk.Button(c1, text="🔍−", width=4, command=lambda: self.tl.zoom(2)).pack(side="right", padx=1)
        ttk.Button(c1, text="Xem cả file", command=self.tl.zoom_all).pack(side="right", padx=1)
        ttk.Button(c1, text="Phóng vùng chọn", command=self.tl.zoom_sel).pack(side="right", padx=1)

        st = ttk.Style()
        st.configure("Cut.TButton", font=("Segoe UI", 11, "bold"), foreground="#c00")
        st.configure("Play.TButton", font=("Segoe UI", 10, "bold"))
        c2 = ttk.Frame(right); c2.pack(fill="x", pady=4)
        self.play_btn = ttk.Button(c2, text="▶ PHÁT (Space)", style="Play.TButton", width=17,
                                   command=self.toggle_play)
        self.play_btn.pack(side="left", padx=1)
        self.cut_btn = ttk.Button(c2, text="✂ CUT (C)", style="Cut.TButton", width=21, command=self.cut)
        self.cut_btn.pack(side="left", padx=6)
        ttk.Button(c2, text="Hủy cắt dở (Esc)", command=self.cancel_cut).pack(side="left", padx=1)
        ttk.Button(c2, text="↶ Bỏ đoạn vừa cắt", command=self.undo_seg).pack(side="left", padx=1)
        ttk.Label(right, textvariable=self.cut_msg, foreground="#c00",
                  font=("Segoe UI", 9, "bold")).pack(fill="x")

        c3 = ttk.Frame(right); c3.pack(fill="x")
        ttk.Label(c3, text="Từ:").pack(side="left")
        ea = ttk.Entry(c3, textvariable=self.a, width=11); ea.pack(side="left", padx=4)
        ttk.Label(c3, text="Đến:").pack(side="left", padx=(6, 0))
        eb = ttk.Entry(c3, textvariable=self.b, width=11); eb.pack(side="left", padx=4)
        self.len_lbl = ttk.Label(c3, text=""); self.len_lbl.pack(side="left", padx=6)
        for e in (ea, eb):
            e.bind("<Return>", lambda ev: self.entries_to_tl())
            e.bind("<FocusOut>", lambda ev: self.entries_to_tl())
        ttk.Button(c3, text="➕  THÊM ĐOẠN NÀY", command=self.add_seg).pack(side="right")
        sp = ttk.Combobox(c3, textvariable=self.speed, values=("0.5x", "1x", "1.5x", "2x"),
                          width=5, state="readonly")
        sp.pack(side="right", padx=(0, 16))
        ttk.Label(c3, text="Tốc độ phát:").pack(side="right")
        sp.bind("<<ComboboxSelected>>", lambda e: self.start_play(self.tl.ph) if self.playing else None)
        ttk.Label(right, foreground="#666", wraplength=680, text="Cách cắt: bấm PHÁT → tới chỗ cần lấy bấm CUT → tới chỗ kết thúc bấm CUT lần nữa = đoạn được cắt vào danh sách. "
                  "Click/kéo timeline để tua • lăn chuột để phóng to/thu nhỏ • ←/→ tua 1s (Shift 10s) • "
                  "kéo cờ ĐẦU/CUỐI rồi bấm THÊM để chỉnh tay").pack(fill="x", pady=(2, 0))

        lf = ttk.LabelFrame(self, text="2. Danh sách đoạn (ghép theo thứ tự từ trên xuống)")
        lf.pack(fill="both", expand=True, **pad)
        cols = ("stt", "file", "tu", "den", "dai")
        self.tree = ttk.Treeview(lf, columns=cols, show="headings", height=4, selectmode="extended")
        for c, t, w in zip(cols, ("#", "File", "Từ", "Đến", "Dài"), (36, 330, 80, 80, 80)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c == "file" else "center", stretch=(c == "file"))
        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y", pady=6)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Double-1>", self.open_seg)
        bf = ttk.Frame(lf); bf.pack(side="left", fill="y", padx=6, pady=6)
        for txt, cmd in (("▲ Lên", lambda: self.move(-1)), ("▼ Xuống", lambda: self.move(1)),
                         ("✖ Xóa đoạn", self.del_seg), ("Xóa hết", self.clear)):
            ttk.Button(bf, text=txt, command=cmd, width=11).pack(pady=2)
        self.total_lbl = ttk.Label(bf, text="Tổng: 0:00:00"); self.total_lbl.pack(pady=(10, 0))

        of = ttk.LabelFrame(self, text="3. Xuất file")
        of.pack(fill="x", **pad)
        of.columnconfigure(1, weight=1)
        rk = ttk.Frame(of); rk.grid(row=0, column=0, columnspan=3, sticky="w", padx=6, pady=(4, 0))
        ttk.Label(rk, text="Các đoạn đã cắt sẽ:", font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Radiobutton(rk, text="GIỮ LẠI (ghép các đoạn đã cắt)", variable=self.keep, value="keep",
                        command=self.refresh).pack(side="left", padx=8)
        ttk.Radiobutton(rk, text="XÓA BỎ (ghép phần còn lại)", variable=self.keep, value="remove",
                        command=self.refresh).pack(side="left", padx=4)
        r0 = ttk.Frame(of); r0.grid(row=3, column=0, columnspan=3, sticky="w", padx=6, pady=4)
        ttk.Radiobutton(r0, text="Ghép tất cả thành 1 file", variable=self.merge, value=True).pack(side="left")
        ttk.Radiobutton(r0, text="Xuất từng đoạn riêng", variable=self.merge, value=False).pack(side="left", padx=12)
        ttk.Label(r0, text="   |   Định dạng:").pack(side="left")
        ttk.Radiobutton(r0, text="Video (mp4)", variable=self.mode, value="mp4").pack(side="left", padx=6)
        ttk.Radiobutton(r0, text="Âm thanh (mp3)", variable=self.mode, value="mp3").pack(side="left")
        ttk.Checkbutton(r0, text="Ghép nhanh (không encode lại, có thể lệch 1-2s)",
                        variable=self.fast_merge).pack(side="left", padx=(16, 0))
        self.keep_lbl = ttk.Label(of, text="", foreground="#06c")
        self.keep_lbl.grid(row=1, column=0, columnspan=3, sticky="w", padx=6)
        ttk.Label(of, text="Nơi lưu:").grid(row=4, column=0, sticky="w", padx=6)
        ttk.Entry(of, textvariable=self.out_dir).grid(row=4, column=1, sticky="ew", padx=4)
        ttk.Button(of, text="Chọn...", command=self.pick_out).grid(row=4, column=2, padx=6)
        ttk.Label(of, text="Tên file ghép:").grid(row=5, column=0, sticky="w", padx=6, pady=4)
        ttk.Entry(of, textvariable=self.out_name).grid(row=5, column=1, sticky="ew", padx=4)

        b = ttk.Frame(self); b.pack(fill="x", **pad)
        self.btn = ttk.Button(b, text="▶  CẮT & GHÉP", command=self.start_job)
        self.btn.pack(side="left")
        ttk.Button(b, text="Mở thư mục lưu", command=self.open_out).pack(side="left", padx=8)
        self.bar = ttk.Progressbar(b, mode="indeterminate", length=200); self.bar.pack(side="right")
        self.log = tk.Text(self, height=4, wrap="word"); self.log.pack(fill="both", **pad)

    # ---------- helpers ----------
    def write(self, msg):
        self.log.insert("end", msg + "\n"); self.log.see("end")

    def pick_file(self):
        exts = " ".join("*" + e for e in sorted(VIDEO_EXT | AUDIO_EXT))
        p = filedialog.askopenfilename(title="Chọn file video hoặc mp3",
                                       filetypes=[("Video / Âm thanh", exts), ("Tất cả", "*.*")])
        if not p:
            return
        self.file.set(p)
        self.load_info()
        if not self.out_dir.get():
            self.out_dir.set(os.path.join(os.path.dirname(p), "da_cat_ghep"))
        if not self.segs:
            self.mode.set("mp4" if self.cur_info and self.cur_info["has_v"] else "mp3")
            self.out_name.set(os.path.splitext(os.path.basename(p))[0] + "_ghep")

    def load_info(self):
        p = self.file.get().strip()
        if not os.path.isfile(p):
            self.cur_info = None
            self.dur_lbl.set("")
            return None
        self.cur_info = probe_media(p)
        i = self.cur_info
        kind = "video" if i["has_v"] else ("âm thanh" if i["has_a"] else "không rõ")
        extra = f", {i['w']}x{i['h']}" if i["has_v"] else ""
        self.dur_lbl.set(f"Thời lượng: {fmt_clock(i['dur']) if i['dur'] else '?'}  ({kind}{extra})")
        self.pause()
        self.cancel_cut()
        self.cur_path = p
        self.tl.load(p, i["dur"])
        self.update_marks()
        self.tl_sel(0, i["dur"] or 0)
        self.tl_ph(0)
        return i

    def preview(self):
        p = self.file.get().strip()
        if os.path.isfile(p):
            if os.name == "nt":
                os.startfile(p)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])

    def pick_out(self):
        d = filedialog.askdirectory(title="Chọn nơi lưu")
        if d:
            self.out_dir.set(d)

    def open_out(self):
        p = self.out_dir.get()
        if p and os.path.isdir(p):
            if os.name == "nt":
                os.startfile(p)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])

    def add_seg(self):
        p = self.file.get().strip()
        if not os.path.isfile(p):
            return messagebox.showerror("Lỗi", "Hãy chọn file trước.")
        if self.cur_info is None or getattr(self, "cur_path", None) != p:
            self.load_info()
        info = self.cur_info
        if not info or not (info["has_v"] or info["has_a"]):
            return messagebox.showerror("Lỗi", "Không đọc được file này.")
        try:
            a = parse_time(self.a.get() or "0")
            b = parse_time(self.b.get()) if self.b.get().strip() else info["dur"]
        except Exception:
            return messagebox.showerror("Lỗi", "Thời gian nhập không đúng. Ví dụ: 1:30 hoặc 0:01:30")
        if b is None:
            return messagebox.showerror("Lỗi", "Không biết thời lượng file, hãy nhập ô 'Đến'.")
        if info["dur"]:
            b = min(b, info["dur"])
        if a < 0 or b - a < 0.1:
            return messagebox.showerror("Lỗi", "'Đến' phải lớn hơn 'Từ' (và nằm trong thời lượng file).")
        self.add_range(a, b)
        # gợi ý đoạn tiếp theo bắt đầu từ chỗ vừa kết thúc
        if info["dur"]:
            self.tl.set_sel(b, info["dur"], notify=True)

    def add_range(self, a, b):
        p, info = self.cur_path, self.cur_info
        self.segs.append({"file": p, "start": a, "end": b, "info": info})
        self.refresh()
        self.tree.see(str(len(self.segs) - 1))
        self.write(f"✂ Đã cắt đoạn {len(self.segs)}: {os.path.basename(p)} [{fmt_t(a)} → {fmt_t(b)}]  ({fmt_t(b - a)})")


    # ---------- timeline ----------
    def update_marks(self):
        cur = getattr(self, "cur_path", None)
        self.tl.marks = [(s["start"], s["end"]) for s in self.segs if s["file"] == cur]
        self.tl.redraw()

    def tl_sel(self, a, b):
        self.a.set(fmt_t(a)); self.b.set(fmt_t(b))
        self.len_lbl.config(text=f"Dài: {fmt_t(b - a)}")

    def entries_to_tl(self):
        if self.tl.dur <= 0:
            return
        try:
            a = parse_time(self.a.get() or "0")
            b = parse_time(self.b.get()) if self.b.get().strip() else self.tl.dur
        except Exception:
            return
        self.tl.set_sel(a, b, notify=True)
        self.tl.set_ph(self.tl.sel[0])

    def step(self, d):
        if self.tl.dur <= 0:
            return
        if self.playing:
            self.start_play(min(max(0.0, self.tl.ph + d), self.tl.dur))
        else:
            self.tl.set_ph(self.tl.ph + d)

    def set_a_here(self):
        if self.tl.dur > 0:
            self.tl.set_sel(min(self.tl.ph, self.tl.sel[1] - 0.1), self.tl.sel[1], notify=True)

    def set_b_here(self):
        if self.tl.dur > 0:
            self.tl.set_sel(self.tl.sel[0], max(self.tl.ph, self.tl.sel[0] + 0.1), notify=True)

    def tl_ph(self, t):
        self.ph_lbl.set("Vị trí: " + fmt_t(t))
        if self.playing:
            return
        if self.pv_job:
            self.after_cancel(self.pv_job)
        self.pv_job = self.after(120, lambda: self.load_frame(t))

    def tl_press(self):
        self._was_playing = self.playing
        if self.playing:
            self.pause(show_frame=False)

    def tl_release(self):
        if self._was_playing:
            self._was_playing = False
            self.start_play(self.tl.ph)

    def load_frame(self, t):
        """Lấy 1 khung hình tại thời điểm t để xem trước."""
        self.pv_job = None
        info, path = self.cur_info, getattr(self, "cur_path", None)
        if not info or not path:
            return
        if not info["has_v"]:
            self.pv.config(image=self.pv_blank, text="♪  File âm thanh")
            return
        self.pv_tok += 1
        tok = self.pv_tok

        def job():
            r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                                "-vf", PV_VF, "-f", "image2pipe", "-vcodec", "ppm", "-"],
                               capture_output=True, creationflags=NO_WINDOW)

            def show():
                if tok != self.pv_tok or self.playing or not r.stdout:
                    return
                self.show_ppm(r.stdout)
            self.after(0, show)
        threading.Thread(target=job, daemon=True).start()

    def show_ppm(self, data):
        try:
            self.pv_img = tk.PhotoImage(data=data, format="PPM")
            self.pv.config(image=self.pv_img, text="")
        except Exception:
            pass

    # ---------- trình phát trong tool ----------
    def toggle_play(self):
        if self.playing:
            self.pause()
        else:
            self.start_play(self.tl.ph)

    def start_play(self, pos):
        path, info = getattr(self, "cur_path", None), self.cur_info
        if not path or not info or self.tl.dur <= 0:
            return
        self.pause(show_frame=False)
        if pos >= self.tl.dur - 0.2:
            pos = 0.0
        try:
            sp = float(self.speed.get().rstrip("x"))
        except ValueError:
            sp = 1.0
        self.play_gen += 1
        gen = self.play_gen
        self.playing = True
        self.play_pos0, self.play_sp = pos, sp
        self.play_btn.config(text="⏸ TẠM DỪNG (Space)")
        self.frames = queue.Queue(maxsize=30)
        self.frame_n = 0
        self.procs = []
        if info["has_v"]:
            vp = subprocess.Popen([FFMPEG, "-v", "error", "-ss", f"{pos:.2f}", "-i", path, "-an", "-sn",
                                   "-vf", f"setpts=PTS/{sp},fps={PLAY_FPS}," + PV_VF,
                                   "-f", "image2pipe", "-vcodec", "ppm", "-"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            self.procs.append(vp)
            threading.Thread(target=self._reader, args=(vp, gen), daemon=True).start()
        else:
            self.pv.config(image=self.pv_blank, text="♪  Đang phát âm thanh...")
        if info["has_a"]:
            if FFPLAY:
                af = ["-af", f"atempo={sp}"] if sp != 1 else []
                ap = subprocess.Popen([FFPLAY, "-v", "quiet", "-nodisp", "-autoexit", "-ss", f"{pos:.2f}"] + af + [path],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
                self.procs.append(ap)
            elif not self._warned_audio:
                self._warned_audio = True
                self.write("⚠ Không có ffplay.exe nên phát KHÔNG có tiếng. Chép ffplay.exe (trong gói FFmpeg) "
                           "để cạnh tool để nghe được tiếng.")
        self.play_t0 = time.time() + 0.25  # bù thời gian khởi động
        self.after(30, self._tick, gen)

    def _reader(self, proc, gen):
        fs = len(f"P6\n{PV_W} {PV_H}\n255\n".encode()) + PV_W * PV_H * 3
        while gen == self.play_gen:
            d = proc.stdout.read(fs)
            if len(d) < fs:
                break
            while gen == self.play_gen:
                try:
                    self.frames.put(d, timeout=0.2)
                    break
                except queue.Full:
                    continue

    def _tick(self, gen):
        if gen != self.play_gen or not self.playing:
            return
        el = max(0.0, time.time() - self.play_t0)
        pos = self.play_pos0 + el * self.play_sp
        if pos >= self.tl.dur:
            self.tl.follow(self.tl.dur)
            self.pause()
            return
        img = None
        while self.frame_n / PLAY_FPS <= el:
            try:
                img = self.frames.get_nowait()
            except queue.Empty:
                break
            self.frame_n += 1
        if img:
            self.show_ppm(img)
        self.tl.follow(pos)
        self.ph_lbl.set("Vị trí: " + fmt_t(pos))
        if self.tl.cut_a is not None:
            self.cut_msg.set(f"✂ Đang cắt từ {fmt_t(self.tl.cut_a)} … {fmt_t(pos)}  "
                             f"({fmt_t(abs(pos - self.tl.cut_a))}) — bấm CUT lần nữa để chốt đoạn")
        self.after(30, self._tick, gen)

    def pause(self, show_frame=True):
        was = self.playing
        self.play_gen += 1
        self.playing = False
        for pr in self.procs:
            try:
                if pr.poll() is None:
                    pr.kill()
            except Exception:
                pass
        self.procs = []
        if hasattr(self, "play_btn"):
            self.play_btn.config(text="▶ PHÁT (Space)")
        if was:
            self.tl.redraw()
            if show_frame:
                self.tl_ph(self.tl.ph)

    # ---------- CUT ----------
    def cut(self):
        if self.tl.dur <= 0 or not getattr(self, "cur_path", None):
            return messagebox.showinfo("Thông báo", "Hãy chọn file trước.")
        t = self.tl.ph
        if self.tl.cut_a is None:
            self.tl.cut_a = t
            self.cut_btn.config(text="✂ CUT lần 2 = CHỐT (C)")
            self.cut_msg.set(f"✂ Đang cắt từ {fmt_t(t)} — tới chỗ kết thúc bấm CUT lần nữa")
            self.tl.redraw()
            return
        a, b = sorted((self.tl.cut_a, t))
        self.cancel_cut()
        if b - a < 0.1:
            self.cut_msg.set("Đoạn quá ngắn, bỏ qua.")
            return
        self.tl.sel = [a, b]
        self.tl_sel(a, b)
        self.add_range(a, b)
        self.cut_msg.set(f"✔ Đã cắt đoạn {len(self.segs)}: {fmt_t(a)} → {fmt_t(b)}. Bấm CUT để cắt đoạn tiếp.")

    def cancel_cut(self):
        if hasattr(self, "tl"):
            self.tl.cut_a = None
            self.tl.redraw()
        if hasattr(self, "cut_btn"):
            self.cut_btn.config(text="✂ CUT (C)")
        self.cut_msg.set("")

    def undo_seg(self):
        if self.segs:
            sg = self.segs.pop()
            self.refresh()
            self.write(f"↶ Đã bỏ đoạn [{fmt_t(sg['start'])} → {fmt_t(sg['end'])}]")

    def on_key(self, e):
        if not self.winfo_ismapped():
            return
        w = self.focus_get()
        if isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox)):
            return
        k = e.keysym.lower()
        shift = e.state & 0x1
        if k == "space":
            self.toggle_play(); return "break"
        if k == "c":
            self.cut(); return "break"
        if k == "escape":
            self.cancel_cut(); return "break"
        if k == "left":
            self.step(-10 if shift else -1); return "break"
        if k == "right":
            self.step(10 if shift else 1); return "break"
        if k == "i":
            self.set_a_here()
        if k == "o":
            self.set_b_here()

    def open_seg(self, e):
        sel = self.selected()
        if not sel:
            return
        sg = self.segs[sel[0]]
        self.pause()
        if getattr(self, "cur_path", None) != sg["file"]:
            self.file.set(sg["file"])
            self.load_info()
        self.tl.set_sel(sg["start"], sg["end"], notify=True)
        self.tl.zoom_sel()
        self.tl.set_ph(sg["start"])

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, sg in enumerate(self.segs, 1):
            self.tree.insert("", "end", iid=str(i - 1), values=(
                i, os.path.basename(sg["file"]), fmt_t(sg["start"]), fmt_t(sg["end"]),
                fmt_t(sg["end"] - sg["start"])))
        remove = self.keep.get() == "remove"
        self.tl.mark_color = "#c0392b" if remove else "#2f5d3a"
        self.update_marks()
        cut_total = sum(s["end"] - s["start"] for s in self.segs)
        if remove:
            rest = keep_remaining(self.segs) if self.segs else []
            rest_total = sum(s["end"] - s["start"] for s in rest)
            self.total_lbl.config(text=f"Bỏ: {fmt_clock(cut_total)}\nCòn: {fmt_clock(rest_total)}")
            self.keep_lbl.config(text=f"→ Các đoạn trong danh sách (màu ĐỎ trên timeline) sẽ bị XÓA. "
                                      f"Còn lại {len(rest)} phần, dài {fmt_clock(rest_total)} sẽ được ghép.")
            self.btn.config(text="▶  XÓA ĐOẠN & GHÉP PHẦN CÒN LẠI")
        else:
            self.total_lbl.config(text="Tổng: " + fmt_clock(cut_total))
            self.keep_lbl.config(text="→ Các đoạn trong danh sách (màu XANH trên timeline) sẽ được giữ lại và ghép.")
            self.btn.config(text="▶  CẮT & GHÉP")

    def selected(self):
        return sorted(int(x) for x in self.tree.selection())

    def move(self, d):
        sel = self.selected()
        if len(sel) != 1:
            return
        i, j = sel[0], sel[0] + d
        if 0 <= j < len(self.segs):
            self.segs[i], self.segs[j] = self.segs[j], self.segs[i]
            self.refresh()
            self.tree.selection_set(str(j))

    def del_seg(self):
        for i in reversed(self.selected()):
            del self.segs[i]
        self.refresh()

    def clear(self):
        self.segs.clear()
        self.refresh()

    # ---------- chạy ----------
    def start_job(self):
        if self.running:
            return
        if not FFMPEG or not FFPROBE:
            return messagebox.showerror("Thiếu FFmpeg", "Chưa có ffmpeg/ffprobe.")
        if not self.segs:
            return messagebox.showerror("Lỗi", "Chưa có đoạn nào. Chọn file, nhập Từ/Đến rồi bấm 'Thêm đoạn'.")
        segs = list(self.segs)
        if self.keep.get() == "remove":
            segs = keep_remaining(segs)
            if not segs:
                return messagebox.showerror("Lỗi", "Các đoạn đã cắt phủ hết cả file, không còn gì để ghép.")
        mode = self.mode.get()
        if mode == "mp4":
            bad = [os.path.basename(s["file"]) for s in segs if not s["info"]["has_v"]]
            if bad:
                return messagebox.showerror(
                    "Lỗi", "Các file sau chỉ có âm thanh, không xuất video được:\n" + "\n".join(sorted(set(bad))) +
                    "\n\nHãy chọn định dạng 'Âm thanh (mp3)'.")
        else:
            bad = [os.path.basename(s["file"]) for s in segs if not s["info"]["has_a"]]
            if bad:
                return messagebox.showerror("Lỗi", "Các file sau không có âm thanh:\n" + "\n".join(sorted(set(bad))))
        out = self.out_dir.get().strip()
        if not out:
            return messagebox.showerror("Lỗi", "Hãy chọn nơi lưu.")
        os.makedirs(out, exist_ok=True)
        name = re.sub(r'[\\/:*?"<>|]', "_", self.out_name.get().strip() or "video_ghep")
        self.running = True
        self.btn.config(state="disabled")
        self.bar.start(12)
        self.log.delete("1.0", "end")
        if self.keep.get() == "remove":
            self.write(f"Chế độ XÓA: bỏ {len(self.segs)} đoạn, giữ lại {len(segs)} phần:")
            for i, sg in enumerate(segs, 1):
                self.write(f"   {i}. {os.path.basename(sg['file'])} [{fmt_t(sg['start'])} → {fmt_t(sg['end'])}]")
        threading.Thread(target=self.worker, args=(segs, out, name, mode, self.merge.get(), self.fast_merge.get()),
                         daemon=True).start()

    def worker(self, segs, out, name, mode, merge, fast=False):
        log = lambda m: self.after(0, self.write, m)
        try:
            if merge:
                dst = unique_path(os.path.join(out, f"{name}.{mode}"))
                log(f"Ghép {len(segs)} đoạn → {os.path.basename(dst)}")
                merge_segments(segs, dst, mode, log, fast=fast)
                log(f"\nXONG! Thời lượng file ghép: {fmt_clock(get_duration(dst) or 0)}\nLưu tại: {dst}")
            else:
                for i, sg in enumerate(segs, 1):
                    base = os.path.splitext(os.path.basename(sg["file"]))[0]
                    tag = f"{fmt_clock(sg['start'])}-{fmt_clock(sg['end'])}".replace(":", "")
                    dst = unique_path(os.path.join(out, f"{base}_doan{i:02d}_{tag}.{mode}"))
                    log(f"Đoạn {i}/{len(segs)} → {os.path.basename(dst)}")
                    run_ff(seg_cmd(sg, dst, mode))
                log(f"\nXONG! Đã xuất {len(segs)} đoạn.\nLưu tại: {out}")
        except Exception as e:
            log(f"\n❌ LỖI: {e}")
        finally:
            self.after(0, self.bar.stop)
            self.after(0, self.btn.config, {"state": "normal"})
            self.running = False


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Tool cắt & ghép video / mp3")
        self.geometry("1100x900")
        self.minsize(900, 760)
        self.src = tk.StringVar()
        self.out = tk.StringVar()
        self.start_m = tk.StringVar(value="0"); self.start_s = tk.StringVar(value="0")
        self.len_m = tk.StringVar(value="3"); self.len_s = tk.StringVar(value="0")
        self.fast = tk.BooleanVar(value=False)
        self.split = tk.BooleanVar(value=True)
        self.min_last = tk.StringVar(value="0")
        self.sub = tk.BooleanVar(value=False)
        self.running = False
        self._build()

    def _build(self):
        pad = {"padx": 8, "pady": 4}
        nb = ttk.Notebook(self); nb.pack(fill="both", expand=True)
        P = ttk.Frame(nb)
        nb.add(P, text="  Cắt hàng loạt (cả thư mục)  ")
        self.mt = MergeTab(nb)
        nb.add(self.mt, text="  Cắt & ghép từng file (video / mp3)  ")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        f = ttk.Frame(P); f.pack(fill="x", **pad)
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text="Thư mục video:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.src).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(f, text="Chọn...", command=self.pick_src).grid(row=0, column=2)

        ttk.Label(f, text="Nơi lưu:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.out).grid(row=1, column=1, sticky="ew", padx=4)
        ttk.Button(f, text="Chọn...", command=self.pick_out).grid(row=1, column=2)

        md = ttk.LabelFrame(P, text="Kiểu cắt")
        md.pack(fill="x", **pad)
        ttk.Radiobutton(md, text="Chia video dài thành NHIỀU đoạn", variable=self.split,
                        value=True).pack(side="left", padx=6, pady=4)
        ttk.Radiobutton(md, text="Chỉ lấy 1 đoạn", variable=self.split,
                        value=False).pack(side="left", padx=16)

        t = ttk.LabelFrame(P, text="Thời gian cắt")
        t.pack(fill="x", **pad)
        ttk.Label(t, text="Thời lượng mỗi đoạn:").grid(row=0, column=0, padx=6, pady=6, sticky="w")
        ttk.Entry(t, textvariable=self.len_m, width=6).grid(row=0, column=1)
        ttk.Label(t, text="phút").grid(row=0, column=2, padx=(2, 8))
        ttk.Entry(t, textvariable=self.len_s, width=6).grid(row=0, column=3)
        ttk.Label(t, text="giây").grid(row=0, column=4, padx=2)
        ttk.Label(t, text="Bắt đầu từ:").grid(row=1, column=0, padx=6, pady=6, sticky="w")
        ttk.Entry(t, textvariable=self.start_m, width=6).grid(row=1, column=1)
        ttk.Label(t, text="phút").grid(row=1, column=2, padx=(2, 8))
        ttk.Entry(t, textvariable=self.start_s, width=6).grid(row=1, column=3)
        ttk.Label(t, text="giây   (để 0 = cắt từ đầu video)").grid(row=1, column=4, padx=2, sticky="w")
        ttk.Label(t, text="Bỏ đoạn cuối nếu ngắn hơn:").grid(row=2, column=0, padx=6, pady=6, sticky="w")
        ttk.Entry(t, textvariable=self.min_last, width=6).grid(row=2, column=1)
        ttk.Label(t, text="giây   (để 0 = giữ lại mọi đoạn cuối)").grid(row=2, column=4, padx=2, sticky="w")

        o = ttk.Frame(P); o.pack(fill="x", **pad)
        ttk.Checkbutton(o, text="Cắt nhanh (không encode lại, có thể lệch 1-2s)",
                        variable=self.fast).pack(side="left")
        ttk.Checkbutton(o, text="Gồm cả thư mục con", variable=self.sub).pack(side="left", padx=16)

        b = ttk.Frame(P); b.pack(fill="x", **pad)
        self.btn = ttk.Button(b, text="▶  BẮT ĐẦU CẮT", command=self.start_job)
        self.btn.pack(side="left")
        ttk.Button(b, text="Mở thư mục lưu", command=self.open_out).pack(side="left", padx=8)
        self.lbl = ttk.Label(b, text="Sẵn sàng"); self.lbl.pack(side="right")

        self.bar = ttk.Progressbar(P, mode="determinate"); self.bar.pack(fill="x", **pad)
        self.log = tk.Text(P, height=14, wrap="word"); self.log.pack(fill="both", expand=True, **pad)

        if not FFMPEG or not FFPROBE:
            self.write("⚠ Không tìm thấy ffmpeg/ffprobe. Tải tại https://www.gyan.dev/ffmpeg/builds/ "
                       "rồi chép ffmpeg.exe + ffprobe.exe để cạnh file tool này.\n")

    def write(self, msg):
        self.log.insert("end", msg + "\n"); self.log.see("end")

    def on_close(self):
        try:
            self.mt.pause(show_frame=False)
        except Exception:
            pass
        self.destroy()

    def pick_src(self):
        d = filedialog.askdirectory(title="Chọn thư mục chứa video")
        if d:
            self.src.set(d)
            if not self.out.get():
                self.out.set(os.path.join(os.path.dirname(d), os.path.basename(d) + "_da_cat"))

    def pick_out(self):
        d = filedialog.askdirectory(title="Chọn nơi lưu video sau khi cắt")
        if d:
            self.out.set(d)

    def open_out(self):
        p = self.out.get()
        if p and os.path.isdir(p):
            if os.name == "nt":
                os.startfile(p)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])

    def list_videos(self, root):
        res = []
        if self.sub.get():
            for dp, _, files in os.walk(root):
                if os.path.abspath(dp).startswith(os.path.abspath(self.out.get())):
                    continue
                res += [os.path.join(dp, f) for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXT]
        else:
            res = [os.path.join(root, f) for f in os.listdir(root)
                   if os.path.splitext(f)[1].lower() in VIDEO_EXT and os.path.isfile(os.path.join(root, f))]
        return sorted(res)

    def start_job(self):
        if self.running:
            return
        if not FFMPEG or not FFPROBE:
            return messagebox.showerror("Thiếu FFmpeg", "Chưa có ffmpeg/ffprobe.")
        src, out = self.src.get().strip(), self.out.get().strip()
        if not os.path.isdir(src):
            return messagebox.showerror("Lỗi", "Thư mục video không hợp lệ.")
        if not out:
            return messagebox.showerror("Lỗi", "Hãy chọn nơi lưu.")
        if os.path.abspath(src) == os.path.abspath(out):
            return messagebox.showerror("Lỗi", "Nơi lưu phải khác thư mục gốc.")
        try:
            start = parse_time(self.start_m.get() or "0") * 60 + parse_time(self.start_s.get() or "0")
            length = parse_time(self.len_m.get() or "0") * 60 + parse_time(self.len_s.get() or "0")
            min_last = parse_time(self.min_last.get() or "0")
            assert start >= 0 and length > 0 and min_last >= 0
        except Exception:
            return messagebox.showerror("Lỗi", "Thời gian nhập không đúng.")
        os.makedirs(out, exist_ok=True)
        videos = self.list_videos(src)
        if not videos:
            return messagebox.showinfo("Thông báo", "Không có video nào trong thư mục.")
        self.running = True
        self.btn.config(state="disabled")
        self.bar.config(maximum=len(videos), value=0)
        self.log.delete("1.0", "end")
        kieu = "chia nhiều đoạn" if self.split.get() else "lấy 1 đoạn"
        self.write(f"Kiểu: {kieu}, mỗi đoạn {fmt_hms(length)}, bắt đầu từ {fmt_hms(start)} — {len(videos)} video")
        threading.Thread(target=self.worker, args=(videos, src, out, start, length, self.fast.get(), self.split.get(), min_last),
                         daemon=True).start()

    def worker(self, videos, src, out, start, length, fast, split, min_last):
        stats = {"CẮT": 0, "COPY": 0, "LỖI": 0, "BỎ": 0}
        logf = open(os.path.join(out, "_nhat_ky_cat.txt"), "a", encoding="utf-8")
        for i, v in enumerate(videos, 1):
            rel = os.path.relpath(v, src)
            out_dir = os.path.join(out, os.path.dirname(rel))
            os.makedirs(out_dir, exist_ok=True)
            self.after(0, self.lbl.config, {"text": f"{i}/{len(videos)}: {os.path.basename(v)}"})
            self.after(0, self.write, f"\n▶ {rel}")
            logf.write(f"\n▶ {rel}\n")

            def log(st, dst, note):
                stats[st] += 1
                line = f"   [{st}] {os.path.basename(dst)}  —  {note}"
                logf.write(line + "\n"); logf.flush()
                self.after(0, self.write, line)

            try:
                process_one(v, out_dir, start, length, fast, split, min_last, log)
            except Exception as e:
                log("LỖI", "", str(e))
            self.after(0, self.bar.config, {"value": i})
        logf.close()
        summary = (f"XONG: tạo {stats['CẮT']} đoạn, copy nguyên {stats['COPY']} video, "
                   f"{stats['LỖI']} lỗi")
        self.after(0, self.write, "\n" + summary + f"\nLưu tại: {out}")
        self.after(0, self.lbl.config, {"text": summary})
        self.after(0, self.btn.config, {"state": "normal"})
        self.running = False


if __name__ == "__main__":
    App().mainloop()
