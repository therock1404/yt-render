# -*- coding: utf-8 -*-
"""
Module Trạm Trộn Video (Video Mixer)
Phiên bản RE-UP STUDIO V1.0
- Auto Resizer: Tự động ép video nền về chuẩn Full HD 1080p (Crop & Scale không méo hình).
- Random Concat: Tự bốc video nền ngẫu nhiên nối lại cho vừa độ dài Audio.
- Tích hợp đắp Canva Layers, nhúng Phụ đề (ASS) và Mix nhạc nền (BGM).
"""

import os
import json
import random
import subprocess
import hashlib
import shutil
import threading
import time
from functools import lru_cache
from pathlib import Path

# Thông số bố cục dùng chung với Template Editor để canvas hiển thị KHỚP video thật
SUB_MARGIN_LR = 560  # Lề trái/phải phụ đề: chữ rộng tối đa 800px, nằm gọn trong lớp giữa (rộng 790px), quá dài thì tự xuống dòng
SUB_BOX_PAD = 20     # Nền phụ đề nhô ra quanh chữ
TEXT_PAD = 10        # Khoảng đệm quanh layer Chữ (Editor vẽ chữ lùi vào 10px)

# ==========================================
# MÃ HÓA BẰNG GPU (NVENC) + GIỚI HẠN CPU
# ==========================================
# Encode libx264 ăn 100% toàn bộ nhân CPU trong hàng giờ -> máy quá nhiệt / sập nguồn tự khởi động lại.
# -> Ưu tiên NVENC (card NVIDIA), CPU chỉ còn giải mã + ghép layer/phụ đề, và bị giới hạn số luồng.
FFMPEG_CPU_THREADS = max(2, (os.cpu_count() or 8) // 4)
# Hạ ưu tiên ffmpeg để Windows/giao diện luôn còn tài nguyên
FFMPEG_CREATIONFLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


@lru_cache(maxsize=1)
def nvenc_available() -> bool:
    """Thử encode 1 khung bằng h264_nvenc (cần card NVIDIA + driver)"""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                            "-c:v", "h264_nvenc", "-f", "null", "-"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:
        return False


# Chất lượng xuất thành phẩm: độ lệch CQ/CRF so với mức Tiêu chuẩn (số càng nhỏ càng nét, file càng nặng).
# "standard" giữ y nguyên tham số cũ -> không làm mất cache render của các video đang làm dở.
EXPORT_QUALITIES = {
    "low": ("Nhẹ (file nhỏ, tải lên nhanh)", 5),
    "standard": ("Tiêu chuẩn (khuyên dùng)", 0),
    "high": ("Cao (nét hơn, file ~1.5x)", -3),
    "max": ("Tối đa (gần như gốc, file ~2-3x)", -6),
}
DEFAULT_EXPORT_QUALITY = "standard"


def video_encode_args(final: bool = False, use_gpu: bool = None, uhd: bool = False, quality: str = DEFAULT_EXPORT_QUALITY) -> list:
    """Tham số encode H.264. final=True: chất lượng thành phẩm; False: clip trung gian (ưu tiên nhanh).
    uhd=True (thành phẩm 4K): HEVC/H.265 -> file nhỏ hơn H.264 ~2 lần cùng chất lượng, trần ~60 Mbps (YouTube 4K: 35-45 Mbps).
    quality (chỉ áp dụng cho thành phẩm): low / standard / high / max — xem EXPORT_QUALITIES."""
    if use_gpu is None:
        use_gpu = nvenc_available()
    off = EXPORT_QUALITIES.get(quality, EXPORT_QUALITIES[DEFAULT_EXPORT_QUALITY])[1] if final else 0
    if uhd and final:
        if use_gpu:
            maxrate = ["-maxrate", "90M", "-bufsize", "180M"] if off < 0 else ["-maxrate", "60M", "-bufsize", "120M"]
            return ["-c:v", "hevc_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(23 + off), "-b:v", "0",
                    *maxrate, "-spatial-aq", "1", "-pix_fmt", "yuv420p", "-tag:v", "hvc1"]
        return ["-c:v", "libx264", "-preset", "fast", "-crf", str(20 + off), "-pix_fmt", "yuv420p", "-threads", str(FFMPEG_CPU_THREADS)]
    if use_gpu:
        if final:
            return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(21 + off), "-b:v", "0",
                    "-spatial-aq", "1", "-pix_fmt", "yuv420p"]
        return ["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-pix_fmt", "yuv420p"]
    # libx264 mặc định crf 23 -> chỉ ghi -crf khi khác Tiêu chuẩn (giữ nguyên tham số/cache cũ)
    preset = (["-preset", "fast", *(["-crf", str(23 + off)] if off else [])] if final
              else ["-preset", "ultrafast", "-crf", "23"])
    return ["-c:v", "libx264", *preset, "-pix_fmt", "yuv420p", "-threads", str(FFMPEG_CPU_THREADS)]


def cpu_limit_args() -> list:
    """Tùy chọn toàn cục giới hạn số luồng filter (đặt trước các -i)"""
    n = str(FFMPEG_CPU_THREADS)
    return ["-filter_threads", n, "-filter_complex_threads", n]


# Font đi kèm tool (không cần cài vào Windows): Editor nạp vào Qt, Render chỉ libass tới thư mục này
APP_FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Kiểu phụ đề mặc định = giống video mẫu CapCut: Bebas Neue VIẾT HOA, chữ vàng viền đen dày, không hộp nền
SUBTITLE_DEFAULTS = {
    "font_family": "Bebas Neue", "font_size": 70, "border_px": 5, "margin_bottom": 70, "letter_spacing": 2,
    "color_text": "#FFFF00", "color_border": "#000000", "color_bg": "#000000",
    "bg_enabled": False, "bg_opacity": 100, "uppercase": True,
}


def _ttf_family_name(path) -> str:
    """Đọc tên Family (nameID 1) trong bảng 'name' của file TTF/OTF"""
    import struct
    try:
        with open(path, "rb") as f:
            data = f.read()
        num_tables = struct.unpack(">H", data[4:6])[0]
        for i in range(num_tables):
            tag, _, offset, _ = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
            if tag != b"name":
                continue
            _, count, str_off = struct.unpack(">HHH", data[offset:offset + 6])
            fallback = ""
            for j in range(count):
                pid, eid, lang, nid, length, off = struct.unpack(">HHHHHH", data[offset + 6 + 12 * j: offset + 18 + 12 * j])
                if nid != 1:
                    continue
                raw = data[offset + str_off + off: offset + str_off + off + length]
                if pid == 3:
                    return raw.decode("utf-16-be", errors="ignore").strip()
                fallback = fallback or raw.decode("latin-1", errors="ignore").strip()
            return fallback
    except Exception:
        pass
    return ""


@lru_cache(maxsize=1)
def app_font_files() -> tuple:
    """(tên family viết thường, đường dẫn) của các font trong thư mục fonts/ của tool"""
    if not APP_FONTS_DIR.is_dir():
        return ()
    out = []
    for p in sorted(APP_FONTS_DIR.iterdir()):
        if p.suffix.lower() in (".ttf", ".otf"):
            fam = _ttf_family_name(p)
            if fam:
                out.append((fam.lower(), str(p)))
    return tuple(out)


@lru_cache(maxsize=64)
def find_font_file(family: str, bold: bool = True) -> str:
    """Tìm file font thật theo tên (kể cả bản Đậm, font cài riêng cho user) qua Registry của Windows.
    Trước đây đoán 'C:/Windows/Fonts/<ten>.ttf' -> font nhiều chữ (Times New Roman...) hoặc bản Bold
    luôn rơi về arial.ttf thường, khác hẳn Editor."""
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    # Font đi kèm tool được ưu tiên trước font của Windows
    entries = list(app_font_files())
    try:
        import winreg
        key_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, key_path) as k:
                    for i in range(winreg.QueryInfoKey(k)[1]):
                        name, value, _ = winreg.EnumValue(k, i)
                        path = value if os.path.isabs(value) else os.path.join(fonts_dir, value)
                        if path.lower().endswith((".ttf", ".otf", ".ttc")) and os.path.exists(path):
                            clean = name.split(" (")[0].strip().lower()
                            for part in clean.split(" & "):
                                entries.append((part.strip(), path))
            except OSError:
                pass
    except ImportError:
        pass

    fam = family.strip().lower()
    wanted = [f"{fam} bold", fam] if bold else [fam, f"{fam} regular"]
    for w in wanted:
        for name, path in entries:
            if name == w:
                return path
    for name, path in entries:
        if name.startswith(fam) and "italic" not in name and "oblique" not in name:
            return path
    return os.path.join(fonts_dir, "arialbd.ttf" if bold else "arial.ttf")


# Video nền DỌC/vuông: dựng 2 lớp thay vì cắt giữa (tránh mất hình) hoặc để 2 viền đen
PORTRAIT_MAX_RATIO = 1.0   # Rộng/cao <= mức này (dọc, vuông) -> dựng 2 lớp. Video NGANG giữ nguyên khung gốc
PORTRAIT_FG_ZOOM = 1.30    # Lớp giữa: 130% so với khi vừa khít chiều cao khung
PORTRAIT_BG_ZOOM = 5.50    # Lớp nền: 550% rồi làm mờ
PORTRAIT_BG_BLUR = 7       # Độ mờ lớp nền (boxblur tính trên ảnh nhỏ 480x270)
# Cắt bỏ 5% mỗi mép video DỌC gốc TRƯỚC khi dựng 2 lớp: loại dải xám/đường dọc ở mép do quay màn hình bị lệch
SOURCE_EDGE_CROP = 0.05
# Zoom & căn chỉnh khung video nền (người dùng chỉnh trong tab Trạm trộn, lưu ở config.json)
BG_ZOOM_MIN, BG_ZOOM_MAX = 100, 300   # % so với khung vừa khít
BG_OFFSET_MAX = 100                   # -100 = sát mép trái/trên, 0 = giữa, 100 = sát mép phải/dưới


def bg_zoom_from_config(cfg: dict) -> dict:
    """Đọc bg_zoom / bg_offset_x / bg_offset_y từ config -> kwargs cho VideoMixer (đã chặn trong giới hạn)"""
    def num(k, lo, hi, d):
        try:
            return max(lo, min(hi, int(cfg.get(k, d))))
        except (TypeError, ValueError):
            return d
    out = {"bg_zoom": num("bg_zoom", BG_ZOOM_MIN, BG_ZOOM_MAX, 100),
           "bg_offset_x": num("bg_offset_x", -BG_OFFSET_MAX, BG_OFFSET_MAX, 0),
           "bg_offset_y": num("bg_offset_y", -BG_OFFSET_MAX, BG_OFFSET_MAX, 0)}
    # Ngẫu nhiên: mỗi cảnh nền lấy 1 giá trị bất kỳ trong khoảng [min, max] (zoom / dịch ngang / dịch dọc)
    for name, lo, hi, dmin, dmax in BG_RANDOM_PARAMS:
        a, b = num(f"bg_{name}_rand_min", lo, hi, dmin), num(f"bg_{name}_rand_max", lo, hi, dmax)
        out[f"bg_{name}_random"] = bool(cfg.get(f"bg_{name}_random", False))
        out[f"bg_{name}_rand_min"], out[f"bg_{name}_rand_max"] = min(a, b), max(a, b)
    # Tốc độ video nền: tắt = 100% (giữ nguyên); bật = mỗi cảnh chạy nhanh/chậm ngẫu nhiên trong khoảng [min, max] %
    a, b = num("bg_speed_rand_min", BG_SPEED_MIN, BG_SPEED_MAX, 85), num("bg_speed_rand_max", BG_SPEED_MIN, BG_SPEED_MAX, 115)
    out["bg_speed_random"] = bool(cfg.get("bg_speed_random", False))
    out["bg_speed_rand_min"], out["bg_speed_rand_max"] = min(a, b), max(a, b)
    return out


BG_SPEED_MIN, BG_SPEED_MAX = 50, 200   # % tốc độ video nền (100 = gốc)


# (tên, giới hạn dưới, giới hạn trên, khoảng mặc định từ, đến) — thuộc tính tương ứng trên VideoMixer
BG_RANDOM_PARAMS = (("zoom", BG_ZOOM_MIN, BG_ZOOM_MAX, 100, 130),
                    ("offx", -BG_OFFSET_MAX, BG_OFFSET_MAX, -50, 50),
                    ("offy", -BG_OFFSET_MAX, BG_OFFSET_MAX, -50, 50))
_RANDOM_ATTR = {"zoom": "bg_zoom", "offx": "bg_offset_x", "offy": "bg_offset_y"}


def bg_zoom_label(cfg: dict) -> str:
    """Mô tả ngắn cài đặt zoom nền (hiện trên màn hình chính / nhật ký)"""
    z = bg_zoom_from_config(cfg)
    def part(name, text, fixed, unit="", sign=False):
        if z[f"bg_{name}_random"]:
            a, b = z[f"bg_{name}_rand_min"], z[f"bg_{name}_rand_max"]
            return f"{text} 🎲{a:+d}…{b:+d}" if sign else f"{text} 🎲{a}–{b}{unit}"
        return f"{text} {fixed:+d}" if sign else f"{text} {fixed}{unit}"
    speed = f" · tốc độ 🎲{z['bg_speed_rand_min']}–{z['bg_speed_rand_max']}%" if z["bg_speed_random"] else ""
    return (f"{part('zoom', 'Zoom', z['bg_zoom'], '%')} · {part('offx', 'ngang', z['bg_offset_x'], sign=True)} · "
            f"{part('offy', 'dọc', z['bg_offset_y'], sign=True)}"
            f"{' (ngẫu nhiên mỗi cảnh)' if any(z[f'bg_{n}_random'] for n, *_ in BG_RANDOM_PARAMS) else ''}"
            f"{speed} · nền không tiếng")


# Nhãn màu SDR chuẩn cho mọi đoạn nền -> video thành phẩm luôn là BT.709 (không bị nhận nhầm là HDR)
BT709_TAGS = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"


# ==========================================
# NỀN NGẪU NHIÊN: CẮT ĐOẠN 2-4 PHÚT + BIẾN ĐỔI (chống trùng lặp giữa các video)
# ==========================================
BG_RANDOM_SEGMENTS = True      # Mặc định (công tắc "Băm nhỏ video nền + hiệu ứng" ở tab Trạm trộn). False = ghép nguyên clip gốc
BG_SEG_MIN_SEC = 120           # Độ dài mỗi đoạn cắt: 2 phút ...
BG_SEG_MAX_SEC = 240           # ... đến 4 phút
BG_PARALLEL = 1               # Số đoạn nền dựng cùng lúc (workflow n8n có thể tăng)
BG_FLIP_CHANCE = 0.5           # Xác suất lật ngang
BG_ZOOM_PCT = 0.08             # Zoom chậm tối đa 8% trong cả đoạn
BG_PAN_PCT = 0.10              # Lia chậm: phóng 110% rồi trượt hết phần dư
BG_MOTIONS = ["still", "zoom_in", "zoom_out", "pan_left", "pan_right"]


def motion_filter(motion: str, seg_sec: float, W: int, H: int, fps: int = 30) -> str:
    """Filter chuyển động chậm cho 1 khung W x H, GIỮ NGUYÊN kích thước khung (rỗng nếu đứng yên)."""
    D = max(seg_sec, 1.0)
    if motion in ("zoom_in", "zoom_out"):
        # zoompan (zoom quanh TÂM khung, mỗi khung vào ra đúng 1 khung). KHÔNG dùng scale eval=frame + crop:
        # crop không theo kịp khung đổi cỡ -> zoom lệch về góc trên trái, zoom ra thì FFmpeg crash 0xC0000005
        n = max(1, int(D * fps))
        z = f"1+{BG_ZOOM_PCT}*min(on/{n},1)" if motion == "zoom_in" else f"1+{BG_ZOOM_PCT}*max(1-on/{n},0)"
        return f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={fps}"
    if motion in ("pan_left", "pan_right"):
        pw, ph = _even(W * (1 + BG_PAN_PCT)), _even(H * (1 + BG_PAN_PCT))
        x = f"(iw-ow)*t/{D:.3f}" if motion == "pan_right" else f"(iw-ow)*(1-t/{D:.3f})"
        return f"scale={pw}:{ph},crop={W}:{H}:x='{x}':y=(ih-oh)/2"
    return ""


MOTION_DESC = {"still": "đứng yên", "zoom_in": "zoom vào", "zoom_out": "zoom ra", "pan_left": "lia trái", "pan_right": "lia phải"}


def pick_variation(rng: random.Random):
    """Bốc ngẫu nhiên: (lật ngang?, kiểu chuyển động, filter màu, mô tả)"""
    flip = rng.random() < BG_FLIP_CHANCE
    motion = rng.choice(BG_MOTIONS)
    # Chỉnh màu nhẹ: sáng/tương phản/bão hòa/tông màu lệch rất ít
    br, ct, sat, hue = rng.uniform(-0.03, 0.03), rng.uniform(0.95, 1.07), rng.uniform(0.9, 1.12), rng.uniform(-6, 6)
    color = f"eq=brightness={br:.3f}:contrast={ct:.3f}:saturation={sat:.3f},hue=h={hue:.1f}"
    desc = (["lật ngang"] if flip else []) + [MOTION_DESC[motion], "màu " + ("ấm" if hue > 1.5 else "lạnh" if hue < -1.5 else "gốc")]
    return flip, motion, color, ", ".join(desc)


def random_variation(seg_sec: float, rng: random.Random, W: int = 1920, H: int = 1080, fps: int = 30):
    """Biến đổi ngẫu nhiên áp lên CẢ khung W x H (dùng cho video nền ngang) + mô tả để ghi log"""
    flip, motion, color, desc = pick_variation(rng)
    parts = (["hflip"] if flip else []) + [f for f in (motion_filter(motion, seg_sec, W, H, fps),) if f] + [color]
    return ",".join(parts), desc


def plan_background_segments(clips: list, durations: dict, total_sec: float, rng: random.Random) -> list:
    """Lên danh sách (clip, giây bắt đầu, độ dài) đủ phủ total_sec:
    ưu tiên clip ít được dùng nhất, không lấy 2 đoạn liền nhau cùng clip, tránh cắt trùng đoạn đã lấy."""
    usable = [c for c in clips if durations.get(c, 0) >= 10]
    if not usable:
        return []
    used_sec = {c: 0.0 for c in usable}
    used_ranges = {c: [] for c in usable}
    plan, covered, prev = [], 0.0, None
    while covered < total_sec:
        cands = [c for c in usable if c != prev] or usable
        least = min(used_sec[c] for c in cands)
        pool = [c for c in cands if used_sec[c] <= least + BG_SEG_MAX_SEC]  # nhóm ít dùng nhất
        clip = rng.choice(pool)
        dur = durations[clip]
        seg = min(rng.uniform(BG_SEG_MIN_SEC, BG_SEG_MAX_SEC), dur)
        # Thử vài vị trí, chọn chỗ ít chồng lên đoạn đã dùng nhất
        best_start, best_overlap = 0.0, None
        for _ in range(12):
            st = rng.uniform(0, max(0.0, dur - seg))
            ov = sum(max(0.0, min(st + seg, b) - max(st, a)) for a, b in used_ranges[clip])
            if best_overlap is None or ov < best_overlap:
                best_start, best_overlap = st, ov
            if ov == 0:
                break
        plan.append((clip, best_start, seg))
        used_ranges[clip].append((best_start, best_start + seg))
        used_sec[clip] += seg
        covered += seg
        prev = clip
    return plan


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def ffmpeg_filter_path(path) -> str:
    return str(Path(path).resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


RENDER_LOG_STEP_PCT = 5        # Ghi log mỗi khi tiến thêm 5%
RENDER_LOG_MAX_GAP_SEC = 120   # ...và ít nhất 2 phút 1 lần
RENDER_STALL_SEC = 180         # 3 phút không tiến thêm -> cảnh báo treo

# ==========================================
# CACHE / LÀM TIẾP SAU KHI MÁY SẬP
# ==========================================
# Render cuối chia thành từng phần ~5 phút, phần nào xong được lưu ngay -> máy sập chỉ mất phần đang làm dở.
# 299.2s = 88 vòng Nút Like lật (3.4s): mỗi phần bắt đầu đúng đầu vòng -> nút lật liền mạch qua chỗ nối.
RENDER_CHUNK_SEC = 299.2
CACHE_VERSION = 1

# Công tắc băm nhỏ TẮT: video nền = "dòng thời gian" nguyên cảnh. Clip NGANG đọc thẳng file gốc khi render (không mã hóa
# trung gian), mỗi video bắt đầu cảnh ở điểm khác nhau theo lịch sử dùng (chống trùng giữa các video). Clip DỌC giữ như cũ.
TIMELINE_VERSION = 3   # 3: tự xoay hình theo cờ xoay của clip (iPhone quay ngược) + không chép cờ xoay sang file ra
BG_HISTORY_FILE = Path(__file__).resolve().parent.parent / "_lich_su_nen.json"
BG_HISTORY_KEEP = 40           # Giữ 40 lần dùng gần nhất của mỗi clip
UHD_SIZE = (3840, 2160)
RENDER_PARALLEL_UHD = 2     # Số phần 4K render cùng lúc (3 phần không nhanh hơn khi giới hạn CPU 40%)


def _json_load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _json_save(path, data):
    """Ghi JSON an toàn: ghi ra file tạm rồi đổi tên -> mất điện giữa chừng không làm hỏng file cũ"""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def cache_key(obj) -> str:
    """Mã nhận diện cấu hình: đổi bất kỳ thông số nào -> mã đổi -> phần cache tương ứng làm lại"""
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def file_sig(path) -> list:
    """Dấu nhận diện 1 file: đường dẫn + dung lượng + thời điểm sửa"""
    try:
        st = os.stat(path)
        return [str(path), st.st_size, int(st.st_mtime)]
    except OSError:
        return [str(path), 0, 0]


def _concat_list(path, files_with_dur):
    """Danh sách ghép cho concat demuxer, ghi rõ độ dài từng phần (không có dòng duration
    thì mỗi chỗ nối lệch 1 khung -> hình/phụ đề trễ dần so với tiếng)"""
    with open(path, "w", encoding="utf-8") as f:
        for p, dur in files_with_dur:
            esc = str(Path(p).resolve()).replace(chr(92), "/").replace("'", "'\\''")
            f.write(f"file '{esc}'\n")
            if dur:
                f.write(f"duration {dur:.6f}\n")


def _fmt_hms(sec: float) -> str:
    sec = max(0, int(sec))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class VideoMixer:
    def __init__(self, background_dir: str, temp_dir: str, logger=None, progress_cb=None, should_stop=None,
                 bg_random_segments: bool = BG_RANDOM_SEGMENTS, output_4k: bool = False,
                 export_quality: str = DEFAULT_EXPORT_QUALITY, bg_zoom: int = 100, bg_offset_x: int = 0, bg_offset_y: int = 0,
                 **bg_random):
        """bg_random: bg_{zoom|offx|offy}_random / _rand_min / _rand_max (xem bg_zoom_from_config)"""
        self.background_dir = Path(background_dir) if background_dir else None
        z = bg_zoom_from_config({"bg_zoom": bg_zoom, "bg_offset_x": bg_offset_x, "bg_offset_y": bg_offset_y, **bg_random})
        self.bg_zoom, self.bg_offset_x, self.bg_offset_y = z["bg_zoom"], z["bg_offset_x"], z["bg_offset_y"]
        # {"zoom": (từ, đến), ...} chỉ chứa các mục đang BẬT ngẫu nhiên
        self.bg_random = {n: (z[f"bg_{n}_rand_min"], z[f"bg_{n}_rand_max"]) for n, *_ in BG_RANDOM_PARAMS if z[f"bg_{n}_random"]}
        self._bg_base = (self.bg_zoom, self.bg_offset_x, self.bg_offset_y)   # giá trị cố định gốc (cảnh ngẫu nhiên đổi tạm 3 thuộc tính trên)
        # (từ %, đến %) khi bật tốc độ ngẫu nhiên mỗi cảnh, None = giữ tốc độ gốc
        self.bg_speed_range = (z["bg_speed_rand_min"], z["bg_speed_rand_max"]) if z["bg_speed_random"] else None
        self.export_quality = export_quality if export_quality in EXPORT_QUALITIES else DEFAULT_EXPORT_QUALITY
        self.bg_random_segments = bg_random_segments  # True: băm đoạn 2-4 phút + lật/zoom/lia/màu. False: ghép nguyên clip gốc
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger or print
        self.progress_cb = progress_cb      # progress_cb(phần trăm 0-100, chữ mô tả)
        self.should_stop = should_stop      # should_stop() -> True khi người dùng bấm Dừng
        self.last_output_path = None        # file thành phẩm thật (có thể là tên_2.mp4 nếu bản cũ đang bị mở)
        
        # Chuẩn Video Đồng Bộ (YouTube 16:9). 4K chỉ dùng khi TẮT băm nhỏ (video ngang tự quay giữ nguyên cảnh)
        self.uhd = bool(output_4k) and not bg_random_segments
        self.target_width, self.target_height = UHD_SIZE if self.uhd else (1920, 1080)
        self.target_fps = 30
        self.k = self.target_width / 1920  # Template Canva thiết kế trên khung 1920x1080 -> nhân k khi xuất 4K

    def _log(self, msg: str):
        if self.logger:
            self.logger(msg)

    # --- HÀM HỖ TRỢ ĐO THÔNG SỐ MEDIA ---
    def _get_media_duration(self, filepath) -> float:
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(filepath)]
            return float(subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW).decode('utf-8').strip())
        except:
            return 0.0

    def _check_video_properties(self, filepath):
        try:
            cmd = [
                'ffprobe', '-v', 'error', '-select_streams', 'v:0',
                '-show_entries', 'stream=codec_name,pix_fmt,width,height,r_frame_rate',
                '-of', 'csv=p=0', str(filepath)
            ]
            # ffprobe trả về các trường theo thứ tự của nó (có thể kèm dấu phẩy thừa ở cuối) -> tách theo tên trường
            output = [x for x in subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW).decode('utf-8').strip().split(',') if x]
            if len(output) == 5:
                codec, w, h, pix_fmt, fps_str = output
                # Chỉ cho ghép thẳng (stream copy) clip H.264 8-bit; codec khác (HEVC, 10-bit...) phải encode lại
                if codec != "h264" or pix_fmt != "yuv420p":
                    return 0, 0, 0
                fps_parts = fps_str.split('/')
                fps = float(fps_parts[0]) / float(fps_parts[1]) if len(fps_parts) == 2 else float(fps_str)
                return int(w), int(h), round(fps)
        except:
            pass
        return 0, 0, 0

    def _rotation_filter(self, filepath) -> str:
        """Bộ lọc xoay hình theo cờ xoay của clip (iPhone hay lưu cờ xoay 180°/90°). Dùng kèm -noautorotate:
        ffmpeg tự xoay KHÔNG nhất quán khi 1 lệnh nối nhiều clip -> có đoạn bị lộn ngược"""
        try:
            cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream_side_data=rotation:stream_tags=rotate',
                   '-of', 'json', str(filepath)]
            st = json.loads(subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW))["streams"][0]
        except Exception:
            return ""
        theta = int(float(st.get("tags", {}).get("rotate", 0))) % 360          # thẻ cũ: số độ xoay theo chiều kim đồng hồ
        for sd in st.get("side_data_list", []):
            if "rotation" in sd:
                theta = int(round(-float(sd["rotation"]))) % 360               # ma trận hiển thị: ngược dấu
        return {90: "transpose=clock,", 180: "hflip,vflip,", 270: "transpose=cclock,"}.get(theta, "")

    def _get_display_size(self, filepath):
        """Kích thước hiển thị thật (đã tính xoay dọc của video quay điện thoại), mọi codec"""
        try:
            cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                   '-show_entries', 'stream=width,height:stream_side_data=rotation:stream_tags=rotate',
                   '-of', 'json', str(filepath)]
            st = json.loads(subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW))["streams"][0]
            w, h = int(st["width"]), int(st["height"])
            rot = st.get("tags", {}).get("rotate")
            for sd in st.get("side_data_list", []):
                rot = sd.get("rotation", rot)
            if rot is not None and abs(int(float(rot))) % 180 == 90:
                w, h = h, w
            return w, h
        except Exception:
            return 0, 0

    def _portrait_filter(self, w: int, h: int, fg_motion=None) -> str:
        """Lớp nền = video zoom 550% + mờ, lớp giữa = video zoom 130% đặt chính giữa.
        fg_motion(fg_w, fg_h) -> filter chuyển động áp BÊN TRONG lớp giữa (khung lớp giữa giữ nguyên chỗ, 2 lề không lệch)."""
        W, H = self.target_width, self.target_height
        fit = H / h  # hệ số để video vừa khít chiều cao khung

        # Lớp nền: cắt vùng giữa của video gốc tương ứng khung 1920x1080 sau khi zoom
        bg_k = fit * PORTRAIT_BG_ZOOM
        bg_cw, bg_ch = min(w, _even(W / bg_k)), min(h, _even(H / bg_k))
        # Lớp giữa: zoom 130% rồi cắt bớt trên/dưới cho vừa chiều cao 1080
        fg_k = fit * PORTRAIT_FG_ZOOM
        fg_cw, fg_ch = min(w, _even(W / fg_k)), min(h, _even(H / fg_k))
        fg_w, fg_h = _even(fg_cw * fg_k), _even(fg_ch * fg_k)

        return (
            f"split[a][b];"
            f"[a]crop={bg_cw}:{bg_ch}:(iw-{bg_cw})/2:(ih-{bg_ch})/2,scale=480:270,"
            f"boxblur={PORTRAIT_BG_BLUR}:2,scale={W}:{H},setsar=1[bg];"
            f"[b]crop={fg_cw}:{fg_ch}:(iw-{fg_cw})/2:(ih-{fg_ch})/2,scale={fg_w}:{fg_h}"
            f"{(',' + fg_motion(fg_w, fg_h)) if fg_motion and fg_motion(fg_w, fg_h) else ''},setsar=1[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
        )

    def _run_ffmpeg_progress(self, cmd: list, total_sec: float, log_file, label: str = "Render",
                             offset: float = 0.0, overall: float = None) -> int:
        """Chạy FFmpeg kèm -progress: ghi log %/tốc độ/thời gian còn lại, cảnh báo nếu treo, dừng được giữa chừng."""
        cmd = [cmd[0], "-nostats", "-progress", "pipe:1", *cmd[1:]]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log_file, stdin=subprocess.DEVNULL,
                                creationflags=FFMPEG_CREATIONFLAGS, text=True, encoding="utf-8", errors="replace")
        state = {"out_sec": 0.0}

        def reader():
            for line in proc.stdout:
                key, _, val = line.strip().partition("=")
                if key in ("out_time_us", "out_time_ms") and val.lstrip("-").isdigit():
                    state["out_sec"] = max(state["out_sec"], int(val) / 1_000_000)  # out_time_ms thực chất cũng là micro giây

        threading.Thread(target=reader, daemon=True).start()
        t0 = time.time()
        last_out, last_move = 0.0, t0
        last_log_pct, last_log_t = -RENDER_LOG_STEP_PCT, t0
        stall_warned_at = 0.0
        total_sec = max(total_sec, 0.001)
        overall = max(overall or total_sec, 0.001)  # tổng thời lượng cả video (khi chỉ render 1 phần từ giây offset)

        while proc.poll() is None:
            time.sleep(1)
            now, out = time.time(), state["out_sec"]
            if self.should_stop and self.should_stop():
                self._log(f"⏹️ Đã dừng {label} theo yêu cầu.")
                proc.terminate()
                try: proc.wait(timeout=10)
                except subprocess.TimeoutExpired: proc.kill()
                return -1

            if out > last_out:
                if stall_warned_at:
                    self._log(f"▶️ {label} đã chạy tiếp sau {_fmt_hms(now - last_move)} đứng yên.")
                last_out, last_move, stall_warned_at = out, now, 0.0
            elif now - last_move >= RENDER_STALL_SEC and now - stall_warned_at >= RENDER_STALL_SEC:
                self._log(f"⚠️ {label} KHÔNG tiến triển {_fmt_hms(now - last_move)} (đứng ở {_fmt_hms(out)}). "
                          f"Có thể bị treo — xem log: {Path(log_file.name).name}")
                stall_warned_at = now

            pos = min(overall, offset + out)
            pct = min(100.0, pos / overall * 100)
            elapsed = now - t0
            speed = out / elapsed if elapsed > 0 else 0
            eta = (overall - pos) / speed if speed > 0 else 0
            msg = f"{label} {pct:.0f}% ({_fmt_hms(pos)}/{_fmt_hms(overall)}) · {speed:.1f}x · còn ~{_fmt_hms(eta)}"
            if self.progress_cb:
                self.progress_cb(pct, msg)
            if out > 0 and (pct - last_log_pct >= RENDER_LOG_STEP_PCT or now - last_log_t >= RENDER_LOG_MAX_GAP_SEC):
                self._log(f"⏳ {msg}")
                last_log_pct, last_log_t = pct, now

        if proc.returncode == 0:
            self._log(f"✅ {label} xong sau {_fmt_hms(time.time() - t0)}.")
            if self.progress_cb:
                done_pct = min(100.0, (offset + total_sec) / overall * 100)
                self.progress_cb(done_pct, f"{label} {done_pct:.0f}%")
        return proc.returncode

    def _finalize_output(self, tmp_out: Path, out_p: Path, retries: int = 5, wait_sec: float = 3.0):
        """Đổi tên file .part thành thành phẩm. File cũ cùng tên đang mở (trình phát video, xem trước của Explorer)
        -> Windows không cho ghi đè: thử lại vài lần, vẫn không được thì lưu thành tên_2, tên_3... (không bỏ file vừa render)."""
        for i in range(retries):
            try:
                os.replace(tmp_out, out_p)
                return out_p
            except PermissionError:
                if i == 0:
                    self._log(f"⏳ File cũ {out_p.name} đang bị chương trình khác mở (trình phát video?) → chờ để ghi đè...")
                time.sleep(wait_sec)
        for n in range(2, 100):
            alt = out_p.with_name(f"{out_p.stem}_{n}{out_p.suffix}")
            if alt.exists():
                continue
            try:
                os.replace(tmp_out, alt)
            except OSError as e:
                self._log(f"❌ Không đổi tên được file thành phẩm ({e}). Video đã render xong nằm ở: {tmp_out}")
                return None
            srt = out_p.with_suffix(".srt")
            if srt.exists():   # phụ đề SRT đi kèm phải cùng tên video để trình phát / YouTube tự nhận
                try: shutil.copyfile(srt, alt.with_suffix(".srt"))
                except OSError: pass
            self._log(f"⚠️ Không ghi đè được {out_p.name} (đang bị mở) → đã lưu thành phẩm thành {alt.name}. "
                      f"Đóng trình phát rồi tự xóa/đổi tên bản cũ nếu cần.")
            return alt
        self._log(f"❌ Không tìm được tên trống để lưu. Video đã render xong nằm ở: {tmp_out}")
        return None

    def _run_stoppable(self, cmd: list, log_file) -> int:
        """Chạy FFmpeg, kiểm tra nút Dừng mỗi 0.5s (trước đây phải chờ hết cả đoạn 20-40s mới dừng được). Trả -1 nếu bị dừng."""
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log_file, stdin=subprocess.DEVNULL, creationflags=FFMPEG_CREATIONFLAGS)
        while True:
            try:
                return proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                if self.should_stop and self.should_stop():
                    proc.terminate()
                    try: proc.wait(timeout=10)
                    except subprocess.TimeoutExpired: proc.kill()
                    return -1

    def _build_random_background(self, all_videos, total_sec, base_vid_path, cache: Path) -> bool:
        """Cắt đoạn 2-4 phút ngẫu nhiên từ nhiều clip, mỗi đoạn biến đổi khác nhau, rồi ghép lại.
        Kế hoạch + từng đoạn xong được lưu vào cache -> máy sập thì lần sau làm tiếp từ đoạn dở."""
        state_path = cache / "bg.json"
        seg_dir = cache / "bgseg"
        seg_dir.mkdir(parents=True, exist_ok=True)
        def bg_key(ratio):
            return cache_key({"v": CACHE_VERSION, "clips": [file_sig(v) for v in all_videos], "total": round(total_sec, 1),
                              "seg": [BG_SEG_MIN_SEC, BG_SEG_MAX_SEC, BG_FLIP_CHANCE, BG_ZOOM_PCT, BG_PAN_PCT, BG_MOTIONS],
                              "portrait": [ratio, PORTRAIT_FG_ZOOM, PORTRAIT_BG_ZOOM, PORTRAIT_BG_BLUR, SOURCE_EDGE_CROP],
                              "enc": video_encode_args(final=False),
                              **({"zoom": self._zoom_key()} if self._zoom_key() != [100, 0, 0] else {})})
        key = bg_key(PORTRAIT_MAX_RATIO)
        state = _json_load(state_path) or {}
        if state.get("key") == bg_key(1.5):
            # Kế hoạch lập bằng bản cũ (ngưỡng ngang/dọc 1.5): bộ lọc từng đoạn đã lưu sẵn trong kế hoạch -> làm tiếp, không dựng lại
            state["key"] = key
        if state.get("key") == key and state.get("base_done") and base_vid_path.exists():
            self._log("♻️ Dùng lại video nền đã dựng xong ở lần chạy trước.")
            return True

        rng = random.Random(getattr(self, 'background_seed', None))
        durations = {str(v): self._get_media_duration(v) for v in all_videos}
        if state.get("key") != key or not state.get("plan"):
            plan = plan_background_segments([str(v) for v in all_videos], durations, total_sec + 2, rng)
            if not plan:
                self._log("❌ Không đọc được thời lượng video nền nào.")
                return False
            entries = []
            for clip, start, seg in plan:
                e = {"clip": clip, "start": start, "seg": seg, "done": False, "real": 0.0}
                self._apply_segment_filter(e, durations, rng)
                entries.append(e)
            for old in seg_dir.glob("seg_*"):
                try: old.unlink()
                except OSError: pass
            state = {"key": key, "plan": entries, "base_done": False}
            _json_save(state_path, state)
            n_clips = len({e["clip"] for e in entries})
            self._log(f"🎲 Nền ngẫu nhiên: {len(entries)} đoạn {BG_SEG_MIN_SEC // 60}-{BG_SEG_MAX_SEC // 60} phút từ {n_clips}/{len(all_videos)} clip "
                      f"(lật ngang, zoom/lia chậm, chỉnh màu nhẹ)")
        else:
            n_done = sum(1 for e in state["plan"] if e["done"])
            self._log(f"♻️ Làm tiếp video nền: đã xong {n_done}/{len(state['plan'])} đoạn ở lần chạy trước.")
        plan = state["plan"]
        t0 = time.time()

        def render_segment(idx, e, attempt):
            """Dựng 1 đoạn nền -> (thành công, độ dài thật, lỗi). Ghi ra file tạm, xong mới đổi tên."""
            out = seg_dir / f"seg_{idx:03d}.mp4"
            tmp = seg_dir / f"seg_{idx:03d}.part.mp4"
            # Tốc độ ngẫu nhiên: đọc seg × tốc độ giây gốc -> sau khi tua nhanh/chậm vẫn ra đúng seg giây
            src_sec = e["seg"] * e.get("speed", 1.0)
            cmd = ["ffmpeg", "-y", "-loglevel", "warning", *cpu_limit_args(), "-ss", f"{e['start']:.2f}", "-t", f"{src_sec:.2f}",
                   "-threads", str(FFMPEG_CPU_THREADS), "-an", "-i", str(e["clip"]), "-vf", e["vf"], *video_encode_args(final=False), "-an", str(tmp)]
            log_path = seg_dir / f"seg_{idx:03d}_try{attempt}.log"
            with open(log_path, "w", encoding="utf-8") as lf:
                rc = self._run_stoppable(cmd, lf)
            if rc == -1:
                return False, 0.0, "đã dừng"
            real = self._get_media_duration(tmp) if tmp.exists() else 0.0
            if rc != 0 or real < 1.0:
                try: err = log_path.read_text(encoding="utf-8").strip()[-300:]
                except Exception: err = ""
                return False, 0.0, f"mã lỗi {rc}, {real:.1f}s" + (f": {err}" if err else "")
            os.replace(tmp, out)
            return True, real, ""

        state_lock = threading.Lock()

        def build_segment(i, e):
            """Dựng, thử lại / thay clip và ghi trạng thái 1 đoạn; trả False khi được yêu cầu dừng."""
            if self.should_stop and self.should_stop():
                self._log("⏹️ Đã dừng dựng nền theo yêu cầu (các đoạn đã xong vẫn được giữ lại).")
                return False
            ok, real, err = render_segment(i, e, 1)
            if self.should_stop and self.should_stop():
                self._log("⏹️ Đã dừng dựng nền theo yêu cầu (các đoạn đã xong vẫn được giữ lại).")
                return False
            if not ok:
                self._log(f"  -> ⚠️ Đoạn {i} ({Path(e['clip']).name}) lỗi ({err}) → thử lại...")
                ok, real, err = render_segment(i, e, 2)
            if not ok:
                # Vẫn lỗi -> lấy đoạn thay thế từ clip khác
                others = [c for c in durations if c != e["clip"] and durations.get(c, 0) >= 10] or [e["clip"]]
                alt = rng.choice(others)
                alt_seg = min(e["seg"], durations.get(alt, e["seg"]))
                alt_start = rng.uniform(0, max(0.0, durations.get(alt, alt_seg) - alt_seg))
                self._log(f"  -> ⚠️ Đoạn {i} vẫn lỗi ({err}) → thay bằng {Path(alt).name}")
                with state_lock:   # luồng khác có thể đang ghi trạng thái ra đĩa
                    e.update({"clip": alt, "start": alt_start, "seg": alt_seg})
                    self._apply_segment_filter(e, durations, rng)
                ok, real, err = render_segment(i, e, 3)
            with state_lock:
                if not ok:
                    self._log(f"  -> ❌ Đoạn {i} không dựng được ({err}), bỏ qua — nền sẽ được lặp lại cho đủ độ dài.")
                    e["skip"] = True
                else:
                    e["done"], e["real"] = True, real
                _json_save(state_path, state)  # lưu ngay: máy sập vẫn giữ được đoạn này
                if ok:
                    elapsed = time.time() - t0
                    left = sum(1 for x in plan if not x["done"] and not x.get("skip"))
                    done_now = max(1, sum(1 for x in plan[:i] if x["done"]))
                    eta = elapsed / done_now * left if left else 0
                    self._log(f"  -> 🎞️ [{i}/{len(plan)}] {Path(e['clip']).name} @ {_fmt_hms(e['start'])} ({_fmt_hms(real)}) · {e['desc']} · còn ~{_fmt_hms(eta)}")
            return True

        todo = [(i, e) for i, e in enumerate(plan, 1) if not (e["done"] and (seg_dir / f"seg_{i:03d}.mp4").exists())]
        if BG_PARALLEL > 1 and len(todo) > 1:
            from concurrent.futures import ThreadPoolExecutor
            self._log(f"⚡ Dựng {BG_PARALLEL} đoạn nền cùng lúc.")
            with ThreadPoolExecutor(max_workers=BG_PARALLEL) as ex:
                if not all(list(ex.map(lambda a: build_segment(*a), todo))):
                    return False
        else:
            for i, e in todo:
                if not build_segment(i, e):
                    return False

        done = [(seg_dir / f"seg_{i:03d}.mp4", e["real"]) for i, e in enumerate(plan, 1)
                if e["done"] and (seg_dir / f"seg_{i:03d}.mp4").exists()]
        if not done:
            self._log("❌ Không dựng được đoạn nền nào.")
            return False
        covered = sum(r for _, r in done)
        if covered + 1 < total_sec:
            self._log(f"⚠️ Nền dựng được {_fmt_hms(covered)} < audio {_fmt_hms(total_sec)} → lặp lại các đoạn cho đủ độ dài.")
        # Lặp các đoạn (nếu thiếu) cho tới khi dài hơn audio -> bước render chỉ cần tua, không cần lặp nền
        seq, acc = [], 0.0
        while acc < total_sec + 1:
            for item in done:
                seq.append(item)
                acc += item[1]
                if acc >= total_sec + 1:
                    break
        concat_file = cache / "bg_concat.txt"
        _concat_list(concat_file, seq)
        self._log(f"🧩 Đang ráp {len(seq)} đoạn nền lại với nhau...")
        tmp_base = base_vid_path.with_name(base_vid_path.stem + ".part.mp4")
        cmd_concat = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                      "-c:v", "copy", "-an", str(tmp_base)]
        with open(cache / "bg_concat.log", "w", encoding="utf-8") as lf:
            rc = self._run_stoppable(cmd_concat, lf)
        if rc != 0 or not tmp_base.exists() or self._get_media_duration(tmp_base) < total_sec:
            self._log(f"❌ Lỗi ráp nền, xem log: {cache / 'bg_concat.log'}")
            return False
        os.replace(tmp_base, base_vid_path)
        state["base_done"] = True
        _json_save(state_path, state)
        # Đã có nền hoàn chỉnh -> xóa các đoạn lẻ cho nhẹ ổ đĩa
        for p in seg_dir.glob("seg_*"):
            try: p.unlink()
            except OSError: pass
        self._log(f"✅ Dựng nền xong sau {_fmt_hms(time.time() - t0)}.")
        return True

    def _blend_region(self, layer_type, el, eff, scale_val, x, y):
        """Khung (x, y, w, h) chẵn, nằm trong khung hình, bao trọn layer đứng yên -> blend riêng vùng này.
        None nếu layer chuyển động / không rõ kích thước / tràn ra ngoài khung (dùng cách blend toàn khung)."""
        if eff != "none" or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return None
        lw, lh = self._layer_size(layer_type, el)
        if not lw or not lh:
            return None
        pad = 4  # dư vài điểm ảnh cho phần làm tròn kích thước khi scale
        x0, y0 = int(x) - pad, int(y) - pad
        x1, y1 = int(x + lw * scale_val) + pad, int(y + lh * scale_val) + pad
        if x0 < 0 or y0 < 0 or x1 > self.target_width or y1 > self.target_height:
            return None
        x0, y0 = x0 // 2 * 2, y0 // 2 * 2
        w, h = (x1 - x0 + 1) // 2 * 2, (y1 - y0 + 1) // 2 * 2
        return x0, y0, min(w, self.target_width - x0), min(h, self.target_height - y0)

    def _layer_size(self, layer_type, el):
        """Kích thước gốc (chưa scale) của layer ảnh/video/sóng âm/vignette/nút Like"""
        if layer_type == "cta_badge":
            from core import cta_badge
            return round(cta_badge.CANVAS_W * self.k), round(cta_badge.CANVAS_H * self.k)
        if layer_type == "waveform":
            return round(800 * self.k), round(150 * self.k)
        if layer_type == "vignette":
            return self.target_width, self.target_height
        try:
            cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height',
                   '-of', 'csv=p=0', str(el.get("path", ""))]
            w, h = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW).decode().strip().split(",")[:2]
            return int(w), int(h)
        except Exception:
            return 0, 0

    def _warn_missing_glyphs(self, font_file, font_name, timings, uppercase):
        """Cảnh báo khi phụ đề có ký tự font không hỗ trợ (vd: tiếng Việt có dấu với Bebas Neue)"""
        try:
            from PySide6.QtGui import QGuiApplication, QRawFont
            if QGuiApplication.instance() is None:
                return
            raw = QRawFont(str(font_file), 50)
            text = "".join(str(t.get("text", "")) for t in timings)
            chars = set(text.upper() if uppercase else text)
            missing = sorted(c for c in chars if c.strip() and not raw.supportsCharacter(ord(c)))
            if missing:
                self._log(f"⚠️ Font '{font_name}' thiếu {len(missing)} ký tự trong phụ đề ({' '.join(missing[:15])}"
                          f"{' …' if len(missing) > 15 else ''}) → các chữ này sẽ bị lấy từ font khác, nhìn lệch cỡ/độ dày. "
                          f"Nên đổi sang font có hỗ trợ tiếng Việt.")
        except Exception:
            pass

    @staticmethod
    def _is_portrait(dw: int, dh: int) -> bool:
        """Video dọc/vuông -> dựng 2 lớp nền mờ; video ngang -> giữ nguyên khung gốc"""
        return dw > 0 and dh > 0 and dw / dh <= PORTRAIT_MAX_RATIO

    def _zoom_key(self):
        """Khóa cache theo cài đặt GỐC (không theo giá trị đã bốc ngẫu nhiên cho cảnh trước)"""
        base = list(self._bg_base)
        if self.bg_random:
            base = ["rand", base, sorted([n, *r] for n, r in self.bg_random.items())]
        if self.bg_speed_range:
            base = [base, "speed", list(self.bg_speed_range)]   # đổi khoảng tốc độ -> dựng lại nền
        return base

    def _pick_speed(self, rng: random.Random) -> float:
        """Hệ số tốc độ cho cảnh sắp dựng (1.0 = gốc, 1.2 = nhanh 20%, 0.85 = chậm 15%)"""
        if not self.bg_speed_range:
            return 1.0
        return round(rng.randint(*self.bg_speed_range) / 100, 2)

    @staticmethod
    def _speed_vf(speed: float) -> str:
        """Đổi tốc độ hình (đặt ĐẦU chuỗi filter, trước fps -> fps chèn/bỏ khung cho đều 30fps). Rỗng nếu 1.0"""
        return "" if abs(speed - 1.0) < 1e-6 else f"setpts=PTS/{speed:.4f},"

    def _set_scene_values(self, vals: dict):
        for n, attr in _RANDOM_ATTR.items():
            setattr(self, attr, vals[n])

    def _pick_scene_zoom(self, rng: random.Random, reuse: dict = None):
        """Ngẫu nhiên BẬT: bốc zoom / dịch ngang / dịch dọc cho cảnh sắp dựng (lưu luôn trong bộ lọc của kế hoạch ->
        chạy tiếp vẫn đúng giá trị cũ). Mục không bật ngẫu nhiên giữ giá trị cố định.
        Trả về (giá trị đã dùng, mô tả ngắn cho nhật ký — rỗng nếu không bật ngẫu nhiên mục nào)."""
        base = dict(zip(("zoom", "offx", "offy"), self._bg_base))
        if not self.bg_random:
            self._set_scene_values(base)
            return base, ""
        vals = dict(reuse) if reuse else {n: (rng.randint(*self.bg_random[n]) if n in self.bg_random else base[n]) for n in base}
        self._set_scene_values(vals)
        desc = [f"zoom {vals['zoom']}%" if "zoom" in self.bg_random else "",
                f"ngang {vals['offx']:+d}" if "offx" in self.bg_random else "",
                f"dọc {vals['offy']:+d}" if "offy" in self.bg_random else ""]
        return vals, " ".join(d for d in desc if d)

    def _zoom_crop_xy(self, W: int, H: int) -> str:
        """Vị trí cắt khung W×H trong ảnh đã phóng to, theo độ lệch ngang/dọc người dùng chọn"""
        fx, fy = 0.5 + self.bg_offset_x / (2 * BG_OFFSET_MAX), 0.5 + self.bg_offset_y / (2 * BG_OFFSET_MAX)
        return f"crop={W}:{H}:(iw-{W})*{fx:.4f}:(ih-{H})*{fy:.4f}"

    def _zoom_post(self) -> str:
        """Zoom thêm khung đã dựng xong (video dọc 2 lớp): phóng to rồi cắt lại đúng khung xuất. Rỗng nếu zoom 100%"""
        if self.bg_zoom <= 100:
            return ""
        W, H = self.target_width, self.target_height
        z = self.bg_zoom / 100
        return f",scale={_even(W * z)}:{_even(H * z)},{self._zoom_crop_xy(W, H)}"

    def _source_crop(self, w: int, h: int):
        """Cắt SOURCE_EDGE_CROP mỗi mép video gốc -> (filter cắt, rộng mới, cao mới)"""
        if SOURCE_EDGE_CROP <= 0:
            return "", w, h
        cw, ch = _even(w * (1 - 2 * SOURCE_EDGE_CROP)), _even(h * (1 - 2 * SOURCE_EDGE_CROP))
        return f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2,", cw, ch

    def _sdr_filter(self, clip) -> str:
        """Clip HDR (iPhone quay HLG / HDR10) -> màu BT.709 SDR, đặt ĐẦU chuỗi filter. Rỗng nếu clip đã là SDR.
        Không chuyển thì video thành phẩm mang nhãn HLG/BT.2020 -> YouTube coi là HDR, màu bản SDR bị lệch."""
        try:
            trc = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer',
                                           '-of', 'csv=p=0', str(clip)], stderr=subprocess.DEVNULL,
                                          creationflags=subprocess.CREATE_NO_WINDOW).decode().strip().strip(",")
        except Exception:
            return ""
        if trc == "arib-std-b67":
            # HLG xem thẳng trên màn SDR đã đúng độ sáng -> giữ đường cong, chỉ đổi gam màu/ma trận BT.2020 -> BT.709
            return "zscale=tin=bt709:min=bt2020nc:pin=bt2020:t=bt709:m=bt709:p=bt709:r=tv,format=yuv420p,"
        if trc == "smpte2084":
            return ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,")
        return ""

    def _apply_segment_filter(self, e: dict, durations: dict, rng: random.Random):
        """Gắn bộ lọc + tốc độ cho 1 đoạn nền trong kế hoạch (lưu luôn vào kế hoạch -> chạy tiếp vẫn đúng tốc độ cũ).
        Tốc độ > 100% cần đọc nhiều giây gốc hơn -> lùi điểm bắt đầu nếu tràn quá cuối clip."""
        speed = self._pick_speed(rng)
        dur = durations.get(e["clip"], 0)
        if speed != 1.0 and dur > 0:
            speed = min(speed, max(1.0, dur / e["seg"]))  # clip quá ngắn để tua nhanh cả đoạn -> giảm bớt
            e["start"] = max(0.0, min(e["start"], dur - e["seg"] * speed))
        vf, desc = self.segment_filter(e["clip"], e["seg"], rng)
        if speed != 1.0:
            vf, desc = self._speed_vf(speed) + vf, f"{desc}, tốc độ {speed * 100:.0f}%"
        e.update({"vf": vf, "desc": desc, "speed": speed})

    def segment_filter(self, clip, seg_sec: float, rng: random.Random):
        """Filter đầy đủ cho 1 đoạn nền ngẫu nhiên -> (vf, mô tả).
        Video dọc: zoom/lia BÊN TRONG lớp giữa (2 lề cố định). Video ngang: zoom/lia cả khung."""
        W, H, fps = self.target_width, self.target_height, self.target_fps
        flip, motion, color, desc = getattr(self, 'background_variation', pick_variation)(rng)
        _, zdesc = self._pick_scene_zoom(rng)
        if zdesc:
            desc = f"{desc}, {zdesc}"
        dw, dh = self._get_display_size(clip)
        if self._is_portrait(dw, dh):
            # fps=30 đầu chuỗi: t/on của zoom/lia chạy đều; -ss trước -i = tua nhanh, t bắt đầu từ 0
            crop, cw, ch = self._source_crop(dw, dh)
            vf = (f"{self._sdr_filter(clip)}fps={fps},{crop}" + self._portrait_filter(cw, ch, fg_motion=lambda w, h: motion_filter(motion, seg_sec, w, h, fps))
                  + self._zoom_post())
        else:
            mf = motion_filter(motion, seg_sec, W, H, fps)
            vf = f"{self.background_filter(clip)[0]},fps={fps}" + (f",{mf}" if mf else "")
        # Lật ngang cả khung: lớp giữa nằm chính giữa nên lật không làm lệch lề
        vf += ("," + "hflip" if flip else "") + f",{color},format=yuv420p,{BT709_TAGS}"
        return vf, desc

    def background_filter(self, vid_path):
        """Bộ lọc đưa 1 clip nền về khung 1920x1080: (vf, is_portrait). Dùng chung cho Render và Editor."""
        dw, dh = self._get_display_size(vid_path)
        sdr = self._sdr_filter(vid_path)
        if self._is_portrait(dw, dh):
            crop, cw, ch = self._source_crop(dw, dh)
            return sdr + crop + self._portrait_filter(cw, ch) + self._zoom_post() + f",{BT709_TAGS}", True
        # Video ngang: giữ nguyên khung gốc (không cắt mép, không dựng 2 lớp), chỉ phóng vừa khung xuất (khác 16:9 thì cắt)
        W, H = self.target_width, self.target_height
        if (dw, dh) == (W, H) and self.bg_zoom <= 100:
            return f"{sdr}{BT709_TAGS}", False   # đúng khung xuất (VD clip 4K khi xuất 4K) -> khỏi scale/crop
        # Zoom & căn chỉnh gộp luôn vào 1 lần scale (không phóng 2 lần -> giữ nét)
        z = self.bg_zoom / 100
        return (f'{sdr}scale={_even(W * z)}:{_even(H * z)}:force_original_aspect_ratio=increase,'
                f'{self._zoom_crop_xy(W, H)},{BT709_TAGS}'), False

    # --- HÀM HỖ TRỢ PHỤ ĐỀ ASS ---
    def _format_ass_time(self, ms: int) -> str:
        seconds = ms / 1000.0
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds * 100) % 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def _hex_to_ass_color(self, hex_str: str) -> str:
        """Chuyển đổi mã #RRGGBB sang định dạng BGR của file ASS"""
        hex_str = str(hex_str).lstrip('#')
        if len(hex_str) == 6:
            r, g, b = hex_str[0:2], hex_str[2:4], hex_str[4:6]
            return f"&H00{b}{g}{r}&"
        return "&H00FFFFFF&" 

    # --- CHUẨN BỊ VIDEO NỀN (có cache) ---
    def _ensure_background(self, all_videos, total_sec, cache: Path, story: str = ""):
        """Trả về video nền đủ dài (>= audio), dùng lại nếu đã dựng xong ở lần chạy trước.
        Băm nhỏ BẬT: file base.mp4. TẮT: dòng thời gian nguyên cảnh timeline.json (render đọc thẳng clip gốc)."""
        if all_videos and self.bg_random_segments:
            base = cache / "base.mp4"
            return base if self._build_random_background(all_videos, total_sec, base, cache) else None
        if all_videos:
            return self._build_clip_timeline(all_videos, total_sec, cache, story)
        # Không có video nền -> nền đen
        base = cache / "base_black.mp4"
        key = cache_key({"v": CACHE_VERSION, "black": round(total_sec, 1)})
        st = _json_load(cache / "bg_black.json") or {}
        if st.get("key") == key and base.exists():
            return base
        self._log("⚠️ Không tìm thấy thư mục/video nền hợp lệ. Tự động sinh video Nền Đen (Black Background)...")
        cmd_black = ['ffmpeg', '-y', '-f', 'lavfi', '-i',
                     f'color=c=black:s={self.target_width}x{self.target_height}:d={total_sec + 1:.3f}:r={self.target_fps}',
                     *video_encode_args(final=False), str(base)]
        subprocess.run(cmd_black, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=FFMPEG_CREATIONFLAGS)
        if not base.exists():
            return None
        _json_save(cache / "bg_black.json", {"key": key})
        return base

    # --- CÔNG TẮC BĂM NHỎ TẮT: DÒNG THỜI GIAN NGUYÊN CẢNH ---
    @staticmethod
    def _clip_id(path) -> str:
        """Nhận diện 1 clip trong lịch sử theo tên + dung lượng (đổi thư mục / ổ đĩa vẫn nhận ra)"""
        try:
            return f"{Path(path).name}|{os.path.getsize(path)}"
        except OSError:
            return Path(path).name

    def _pick_start(self, dur: float, prev_starts: list, rng: random.Random) -> float:
        """Điểm bắt đầu cảnh: chưa dùng -> ngẫu nhiên; đã dùng -> điểm cách xa nhất các điểm bắt đầu cũ.
        Chừa lại phía sau ít nhất 5 phút (hoặc nửa cảnh nếu cảnh ngắn) để đoạn dùng không quá ngắn."""
        max_start = max(0.0, dur - min(300.0, dur * 0.5))
        if max_start <= 0:
            return 0.0
        cands = [rng.uniform(0, max_start) for _ in range(24)] + [0.0]
        if not prev_starts:
            return rng.choice(cands)
        return max(cands, key=lambda c: min(abs(c - p) for p in prev_starts))

    def _normalize_clip(self, vid_path: Path, cache: Path):
        """Clip DỌC (giữ như cũ): chuẩn hóa cả clip về khung xuất (2 lớp nền mờ). Trả về file, None nếu lỗi, -1 nếu bấm Dừng"""
        vf, _ = self.background_filter(vid_path)
        vf = f"{vf},fps={self.target_fps},format=yuv420p"
        enc_tag = "nv" if nvenc_available() else "x264"
        # Tên bản chuẩn hóa gắn với clip + đúng bộ lọc đang dùng -> đổi cách xử lý thì tự làm lại, không dùng nhầm bản cũ
        safe_hash = hashlib.md5(f"{file_sig(vid_path)}|{vf}|{video_encode_args(final=False)}".encode('utf-8')).hexdigest()[:16]
        fixed_path = self.temp_dir / f"fixed_{safe_hash}_{enc_tag}.mp4"
        if fixed_path.exists():
            return fixed_path
        self._log(f"  -> 📐 Đang chuẩn hóa video nền dọc: {vid_path.name}")
        tmp = fixed_path.with_name(fixed_path.stem + ".part.mp4")
        cmd_fix = ['ffmpeg', '-y', *cpu_limit_args(), '-threads', str(FFMPEG_CPU_THREADS), '-an', '-i', str(vid_path),
                   '-vf', vf, *video_encode_args(final=False), '-an', str(tmp)]
        with open(cache / f"fix_log_{safe_hash}.txt", "w", encoding="utf-8") as flog:
            rc = self._run_stoppable(cmd_fix, flog)
        if rc == -1:
            return -1
        if rc != 0 or not tmp.exists():
            return None
        os.replace(tmp, fixed_path)
        return fixed_path

    def _build_clip_timeline(self, all_videos, total_sec, cache: Path, story: str = ""):
        """Công tắc băm nhỏ TẮT: ghép NGUYÊN cảnh (không lật/zoom/lia/chỉnh màu) cho tới khi đủ dài audio.
        - Clip NGANG: không mã hóa trung gian; render đọc thẳng file gốc. Chọn cảnh lâu chưa dùng nhất, bắt đầu ở điểm
          khác các lần trước (lịch sử _lich_su_nen.json) rồi chạy liền tới hết cảnh.
        - Clip DỌC: như cũ (chuẩn hóa cả clip, dựng 2 lớp, chạy từ đầu).
        Trả về đường dẫn timeline.json (có cache: máy sập / bấm Dừng thì dùng lại đúng kế hoạch cũ)."""
        tl_path = cache / "timeline.json"
        W, H, fps = self.target_width, self.target_height, self.target_fps
        key = cache_key({"v": CACHE_VERSION, "tl": TIMELINE_VERSION, "clips": [file_sig(v) for v in all_videos],
                         "total": round(total_sec, 1), "res": [W, H], "enc": video_encode_args(final=False),
                         **({"zoom": self._zoom_key()} if self._zoom_key() != [100, 0, 0] else {})})
        st = _json_load(tl_path) or {}
        if st.get("key") == key and st.get("pieces") and all(os.path.exists(p["file"]) for p in st["pieces"]):
            self._log(f"♻️ Dùng lại dòng thời gian video nền đã lập ở lần chạy trước ({len(st['pieces'])} cảnh).")
            return tl_path

        self._log(f"🔍 Ghép nguyên cảnh video nền (không băm nhỏ, không hiệu ứng) · khung {W}x{H}...")
        rng = random.Random()
        hist = _json_load(BG_HISTORY_FILE) or {}
        clips = []
        for v in all_videos:
            dur = self._get_media_duration(v)
            if dur < 10:
                continue
            dw, dh = self._get_display_size(v)
            uses = hist.get(self._clip_id(v), {}).get("uses", [])
            clips.append({"path": Path(v), "dur": dur, "portrait": self._is_portrait(dw, dh), "size": (dw, dh),
                          "last": max((u.get("ts", 0) for u in uses), default=0), "starts": [u.get("start", 0) for u in uses]})
        if not clips:
            self._log("❌ Không đọc được thời lượng video nền nào.")
            return None
        if self.uhd:
            low = [c["path"].name for c in clips if c["portrait"] or c["size"][0] < W * 0.9]
            if low:
                self._log(f"⚠️ Xuất 4K nhưng {len(low)} clip nền là video dọc / dưới 4K → sẽ bị phóng to, kém nét "
                          f"({', '.join(low[:4])}{' …' if len(low) > 4 else ''}). Nên để riêng thư mục toàn video ngang 4K.")
        # Thứ tự: clip ngang lâu chưa dùng nhất lên trước (chống trùng giữa các video); clip dọc xen ngẫu nhiên như cũ
        order = sorted((c for c in clips if not c["portrait"]), key=lambda c: (c["last"], rng.random()))
        portraits = [c for c in clips if c["portrait"]]
        rng.shuffle(portraits)
        for c in portraits:
            order.insert(rng.randint(0, len(order)), c)

        pieces, t, idx, bad, prev = [], 0.0, 0, set(), None
        need = total_sec + 1
        while t < need:
            if len(bad) >= len(order):
                self._log("❌ Không dùng được clip video nền nào.")
                return None
            c = order[idx % len(order)]
            idx += 1
            if str(c["path"]) in bad or (c is prev and len(order) - len(bad) > 1):
                continue
            # Clip dọc được chuẩn hóa nguyên clip -> giữ 1 bộ zoom/dịch cho mỗi clip (khỏi chuẩn hóa lại mỗi lần dùng)
            c["zp"], zdesc = self._pick_scene_zoom(rng, reuse=c.get("zp") if c["portrait"] else None)
            speed = self._pick_speed(rng)   # mỗi lần dùng cảnh 1 tốc độ (giây trên dòng thời gian = giây gốc / tốc độ)
            if speed != 1.0:
                zdesc = f"{zdesc} tốc độ {speed * 100:.0f}%".strip()
            if c["portrait"]:
                fixed = self._normalize_clip(c["path"], cache)
                if fixed == -1:
                    return None   # người dùng bấm Dừng
                if fixed is None:
                    self._log(f"  -> ⚠️ Không chuẩn hóa được {c['path'].name} → bỏ qua clip này.")
                    bad.add(str(c["path"]))
                    continue
                start, file, avail = 0.0, fixed, self._get_media_duration(fixed) / speed
                vf = f"{self._speed_vf(speed)}fps={fps},format=yuv420p,setsar=1"
            else:
                start = self._pick_start(c["dur"], c["starts"], rng)
                # Cảnh này chạy hết mà chỉ còn thiếu < 30s -> lùi điểm bắt đầu để phủ luôn tới cuối (khỏi chèn mẩu cảnh 1-2s)
                short = need - t - (c["dur"] - start) / speed
                if 0 < short < 30:
                    start = max(0.0, start - (short + 0.5) * speed)
                c["starts"].append(start)   # cảnh lặp lại trong cùng video (truyện dài hơn tổng các cảnh) -> điểm khác
                file, avail = c["path"], (c["dur"] - start) / speed
                vf = (f"{self._speed_vf(speed)}{self._rotation_filter(c['path'])}{self.background_filter(c['path'])[0]},"
                      f"fps={fps},format=yuv420p,setsar=1")
            d = min(avail, need - t)
            if d < 1:
                bad.add(str(c["path"]))
                continue
            pieces.append({"t0": round(t, 6), "dur": round(d, 6), "start": round(start, 6), "file": str(file),
                           "clip": str(c["path"]), "vf": vf, "kind": "dọc" if c["portrait"] else "ngang", "speed": speed})
            self._log(f"  -> 🎞️ [{len(pieces)}] {c['path'].name} ({'dọc' if c['portrait'] else 'ngang'} "
                      f"{c['size'][0]}x{c['size'][1]}) từ {_fmt_hms(start)} · dùng {_fmt_hms(d)}"
                      f"{f' · {zdesc}' if zdesc else ''}")
            t += d
            prev = c
        _json_save(tl_path, {"key": key, "pieces": pieces, "total": need})

        # Ghi lịch sử dùng cảnh (để video sau chọn cảnh / điểm bắt đầu khác)
        now = time.time()
        for pc in pieces:
            rec = hist.setdefault(self._clip_id(pc["clip"]), {"uses": []})
            rec["name"] = Path(pc["clip"]).name
            rec["uses"] = (rec["uses"] + [{"ts": now, "date": time.strftime("%Y-%m-%d %H:%M"), "story": story,
                                           "start": pc["start"], "end": round(pc["start"] + pc["dur"] * pc.get("speed", 1.0), 3)}])[-BG_HISTORY_KEEP:]
        try:
            _json_save(BG_HISTORY_FILE, hist)
        except OSError as e:
            self._log(f"⚠️ Không ghi được lịch sử dùng video nền: {e}")
        used_now = {p["clip"] for p in pieces}
        n_new = sum(1 for c in clips if not c["portrait"] and not c["last"] and str(c["path"]) not in used_now)
        self._log(f"✅ Dòng thời gian nền: {len(pieces)} cảnh từ {len({p['clip'] for p in pieces})}/{len(clips)} clip"
                  f"{f' · còn {n_new} cảnh ngang chưa từng dùng' if n_new else ''}.")
        return tl_path

    def _timeline_inputs(self, tl_path, S: float, span: float, sh: str):
        """Đầu vào FFmpeg cho đoạn [S, S+span] của dòng thời gian: tua thẳng vào từng clip gốc rồi nối lại -> [base0]"""
        pieces = (_json_load(tl_path) or {}).get("pieces", [])
        sel = [p for p in pieces if p["t0"] < S + span and p["t0"] + p["dur"] > S]
        inputs, chains = [], []
        for j, p in enumerate(sel):
            a, b = max(S, p["t0"]), min(S + span, p["t0"] + p["dur"])
            sp = p.get("speed", 1.0)   # giây trên dòng thời gian × tốc độ = giây trong clip gốc
            # -display_rotation 0: đã tự xoay bằng bộ lọc -> không để cờ xoay của clip gốc bị chép sang file ra
            # (cờ đó áp lên CẢ video khi ghép các phần -> cảnh khác bị lộn ngược)
            inputs += ["-reinit_filter", "0", "-display_rotation", "0", "-noautorotate", "-threads", str(FFMPEG_CPU_THREADS),
                       "-ss", f"{p['start'] + (a - p['t0']) * sp:.6f}", "-t", f"{(b - a) * sp:.6f}", "-an", "-i", p["file"]]
            chains.append(f"[{j}:v]{p['vf']},setpts=PTS-STARTPTS[tl{j}]")
        if len(sel) == 1:
            chains.append(f"[tl0]{sh}[base0]")
        else:
            # concat đổi time base sang 1/1000000 -> phần này lệch time base với các phần khác, ghép (-c copy) hỏng mốc thời gian
            chains.append("".join(f"[tl{j}]" for j in range(len(sel))) +
                          f"concat=n={len(sel)}:v=1:a=0,settb=1/{self.target_fps},{sh}[base0]")
        return inputs, chains

    # --- ÂM THANH THÀNH PHẨM (làm 1 lần cho cả video, có cache) ---
    def _ensure_audio_track(self, audio_path, total_sec, template_data, cache: Path):
        bgm_path = template_data.get("bgm_path", "")
        bgm_vol = template_data.get("bgm_volume", 10) / 100.0
        bgm_sig = None
        if bgm_path and os.path.exists(bgm_path):
            bgm_sig = [file_sig(p) for p in sorted(Path(bgm_path).rglob('*'))] if os.path.isdir(bgm_path) else file_sig(bgm_path)
        key = cache_key({"v": CACHE_VERSION, "audio": file_sig(audio_path), "bgm": bgm_sig, "vol": bgm_vol})
        track = cache / "audio_track.m4a"
        st = _json_load(cache / "audio_track.json") or {}
        if st.get("key") == key and track.exists():
            self._log("♻️ Dùng lại âm thanh thành phẩm đã làm ở lần chạy trước.")
            return track

        inputs = ["-i", str(audio_path)]
        chains = None
        if bgm_sig is not None:
            if os.path.isdir(bgm_path):
                valid_exts = [".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"]
                all_bgms = [f for f in Path(bgm_path).rglob('*') if f.suffix.lower() in valid_exts]
                selected = []
                if all_bgms:
                    self._log("🎵 Đang trộn ngẫu nhiên Nhạc Nền từ thư mục...")
                    random.shuffle(all_bgms)
                    pool, cur, guard = all_bgms.copy(), 0.0, 0
                    while cur < total_sec and guard < 200:
                        guard += 1
                        if not pool:
                            pool = all_bgms.copy(); random.shuffle(pool)
                        b = pool.pop()
                        d = self._get_media_duration(b)
                        if d > 0:
                            selected.append((b, d)); cur += d
                    if not selected:
                        self._log(f"⚠️ Không đọc được file nhạc nền nào trong thư mục → bỏ qua nhạc nền: {bgm_path}")
                else:
                    self._log(f"⚠️ Thư mục nhạc nền không có file nhạc hợp lệ → bỏ qua nhạc nền: {bgm_path}")
                if selected:
                    concat_bgm = cache / "bgm_concat.txt"
                    _concat_list(concat_bgm, [(p, 0) for p, _ in selected])
                    inputs += ["-f", "concat", "-safe", "0", "-i", str(concat_bgm)]
                    self._log(f"🎵 Kích hoạt chuỗi {len(selected)} file Nhạc nền ngẫu nhiên (Âm lượng: {int(bgm_vol*100)}%)")
                    chains = True
            else:
                inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
                self._log(f"🎵 Kích hoạt Nhạc nền BGM: {Path(bgm_path).name} (Âm lượng: {int(bgm_vol*100)}%)")
                chains = True
        tmp = cache / "audio_track.part.m4a"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs]
        if chains:
            # normalize=0: giọng giữ nguyên 100% (mặc định amix chia đôi -> giọng nhỏ đi 6dB)
            cmd += ["-filter_complex", f"[0:a:0]volume=1.0[a_tts];[1:a:0]volume={bgm_vol}[a_bgm];"
                                       f"[a_tts][a_bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.9:level=disabled[a_out]",
                    "-map", "[a_out]"]
        else:
            cmd += ["-map", "0:a:0"]
        cmd += ["-c:a", "aac", "-b:a", "192k", "-t", f"{total_sec:.3f}", str(tmp)]
        with open(cache / "audio_track.log", "w", encoding="utf-8") as lf:
            rc = self._run_stoppable(cmd, lf)
        if rc != 0 or not tmp.exists():
            if rc != -1:
                self._log(f"❌ Lỗi làm âm thanh thành phẩm, xem log: {cache / 'audio_track.log'}")
            return None
        os.replace(tmp, track)
        _json_save(cache / "audio_track.json", {"key": key})
        return track

    # --- KHUNG HÌNH: ĐẮP LAYER + PHỤ ĐỀ CHO 1 PHẦN [S, S+L) ---
    def _build_video_graph(self, S, L, audio_path, base_path, template_data, ass_file, fonts_dir_opt, cache: Path, safe_story_name):
        """Lệnh FFmpeg (đầu vào + filter) dựng 1 phần video từ giây S, dài L.
        Mọi luồng hình được dời mốc thời gian về đúng giây thật (setpts +S) -> hiệu ứng theo t, phụ đề, nút lật
        chạy liền mạch như render 1 lần. Trả về (inputs, chains, nhãn_cuối) hoặc None nếu không có gì để đắp."""
        sh = f"setpts=PTS-STARTPTS+{S:.6f}/TB"
        # Ảnh tĩnh -> luồng khung hình theo nhu cầu (pull). Không dùng "-loop 1": đầu vào đó đẩy khung hình nhanh
        # hơn tốc độ ghép -> FFmpeg xếp hàng hàng nghìn khung 1080p, RAM tăng tới hơn 10 GB mỗi phần
        still_loop = f"loop=loop=-1:size=1:start=0,setpts=N/({self.target_fps}*TB),"
        timeline = str(base_path).lower().endswith(".json")
        if timeline:
            # Nền = dòng thời gian nguyên cảnh: đọc thẳng các clip gốc phủ đoạn [S, S+L+1] rồi nối lại
            inputs, chains = self._timeline_inputs(base_path, S, L + 1, sh)
        else:
            inputs = ["-reinit_filter", "0", "-threads", str(FFMPEG_CPU_THREADS), "-ss", f"{S:.6f}", "-t", f"{L + 1:.6f}", "-i", str(base_path)]
            chains = [f"[0:v]{sh}[base0]"]
        inputs += ["-ss", f"{S:.6f}", "-t", f"{L + 1:.6f}", "-i", str(audio_path)]
        input_idx = inputs.count("-i")
        current_v_stream = "base0"
        has_layer = False
        k = self.k
        rgba_main = False   # nền đã thành RGBA (sau blend toàn khung) -> layer tĩnh giữ RGBA, không đổi trước sang yuva420p
        px = (lambda v: v * k) if k != 1 else (lambda v: v)   # toạ độ / cỡ chữ theo khung xuất (1080p giữ nguyên số cũ)

        for i, el in enumerate(template_data.get("layers", [])):
            next_v_stream = f"v{i}"
            eff = el.get("effect_type", "none")
            intensity = el.get("effect_intensity", 50)
            mag = intensity / 10.0
            mag_px = px(mag)   # biên độ dao động tính bằng điểm ảnh (góc xoay spin/pendulum vẫn dùng mag)
            base_x, base_y = px(el.get("x", 0)), px(el.get("y", 0))
            expr_x, expr_y = str(base_x), str(base_y)
            if eff == "float":
                expr_y = f"{base_y}+sin(t*3)*{mag_px}*2"
            elif eff == "bounce":
                expr_y = f"{base_y}-abs(sin(t*4))*{mag_px}*5"
            elif eff == "shake":
                expr_x = f"{base_x}+sin(t*30)*{mag_px}"
                expr_y = f"{base_y}+cos(t*35)*{mag_px}"

            layer_type = str(el.get("type", "image")).lower()
            scale_val = el.get("scale", 100) / 100.0
            if layer_type in ("image", "video"):
                scale_val = px(scale_val)   # ảnh/video gốc phóng theo khung xuất; nút Like/sóng âm/vignette vẽ sẵn theo k
            blend_mode = el.get("blend_mode", "normal")
            chroma_key = "none" if layer_type == "waveform" else el.get("chroma_key", "none")
            is_loop = el.get("is_loop", False)

            if layer_type in ["image", "video", "waveform", "vignette", "cta_badge"]:
                if eff == "pulse" and layer_type in ("image", "video"):
                    # Nhịp tim = phóng to/thu nhỏ quanh góc trên trái, đúng như Canva
                    vf_img = (f"{sh},format=rgba,scale=w='trunc(iw*{scale_val}*(1+sin(t*5)*{intensity / 300.0:.4f})/2)*2'"
                              f":h=-2:eval=frame")
                else:
                    vf_img = f"{sh},format=rgba,scale='iw*{scale_val}':-2"
                if eff in ("spin", "pendulum"):
                    angle = f"t*{mag}*10*PI/180" if eff == "spin" else f"sin(t*3)*{mag}*3*PI/180"
                    # Khung xoay = đường chéo ảnh -> không mất 4 góc; dịch ngược nửa phần nới thêm -> xoay quanh TÂM ảnh như Canva
                    vf_img += f",rotate='{angle}':ow='hypot(iw,ih)':oh=ow:c=black@0"
                    lw, lh = self._layer_size(layer_type, el)
                    if lw and lh:
                        expr_x = f"{expr_x}+({lw * scale_val:.1f}-overlay_w)/2"
                        expr_y = f"{expr_y}+({lh * scale_val:.1f}-overlay_h)/2"
                if chroma_key != "none":
                    vf_img += f",colorkey={chroma_key}:0.1:0.2"
                # Layer TĨNH (ảnh/vignette/nút Like không nhịp/xoay/nhấp nháy, hòa trộn thường, nền đang là YUV): scale + đổi
                # sang yuva420p 1 LẦN rồi mới lặp khung. Trước đây overlay đổi rgba->yuva420p ở MỌI khung (vignette 4K = 8 triệu điểm/khung)
                # Chỉ bật khi xuất 4K: ở 1080p lợi ít, mà làm tròn màu ở mép chữ khác bản cũ chút xíu (giữ 1080p y như trước)
                static_pre = self.uhd and eff not in ("pulse", "spin", "pendulum", "blink") and blend_mode == "normal" and not rgba_main
                pre = vf_img[len(sh) + 1:] + ",format=yuva420p"

                if layer_type in ["image", "video"]:
                    img_path = str(el.get("path", "")).replace("\\", "/")
                    if not os.path.exists(img_path):
                        continue
                    ext = img_path.lower()
                    if ext.endswith(".gif"):
                        inputs += ["-ignore_loop", "0", "-i", img_path]
                        chains.append(f"[{input_idx}:v]{vf_img}[scaled_img_{i}]")
                    elif ext.endswith(('.mp4', '.mov', '.avi', '.mkv')):
                        if is_loop:
                            inputs += ["-stream_loop", "-1", "-i", img_path]
                        else:
                            inputs += ["-ss", f"{S:.6f}", "-i", img_path]  # video chạy 1 lần: phần sau tua tới đúng chỗ
                        chains.append(f"[{input_idx}:v]{vf_img}[scaled_img_{i}]")
                    else:
                        # Ảnh tĩnh: đọc 1 khung, filter loop tự nhân bản khi cần -> không dồn khung hình vào RAM
                        inputs += ["-i", img_path]
                        chains.append(f"[{input_idx}:v]{pre},{still_loop}{sh}[scaled_img_{i}]" if static_pre
                                      else f"[{input_idx}:v]{still_loop}{vf_img}[scaled_img_{i}]")
                    input_idx += 1
                elif layer_type == "waveform":
                    wave_color = el.get("color", el.get("text_color", "white"))
                    inputs += ["-ss", f"{S:.6f}", "-t", f"{L + 1:.6f}", "-i", str(audio_path)]  # mỗi sóng âm 1 đầu vào riêng
                    chains.append(f"[{input_idx}:a:0]showwaves=s={round(800 * k)}x{round(150 * k)}:mode=cline:colors={wave_color}:draw=full:rate={self.target_fps}[wave_base_{i}];"
                                  f"[wave_base_{i}]{vf_img}[scaled_img_{i}]")
                    input_idx += 1
                elif layer_type == "vignette":
                    W, H = self.target_width, self.target_height
                    vig_path = self.temp_dir / ("vignette_layer.png" if k == 1 else f"vignette_layer_{W}x{H}.png")
                    if not vig_path.exists():
                        import math
                        from PySide6.QtGui import QImage, QPainter, QRadialGradient, QColor
                        from PySide6.QtCore import Qt
                        img_vig = QImage(W, H, QImage.Format_ARGB32)
                        img_vig.fill(Qt.transparent)
                        painter = QPainter(img_vig)
                        grad = QRadialGradient(W / 2, H / 2, math.hypot(W / 2, H / 2))
                        grad.setColorAt(0, QColor(0, 0, 0, 0))
                        grad.setColorAt(0.85, QColor(0, 0, 0, 0))
                        grad.setColorAt(1, QColor(0, 0, 0, 76))
                        painter.fillRect(0, 0, W, H, grad)
                        painter.end()
                        img_vig.save(str(vig_path))
                    inputs += ["-i", str(vig_path)]
                    chains.append(f"[{input_idx}:v]{pre},{still_loop}{sh}[scaled_img_{i}]" if static_pre
                                  else f"[{input_idx}:v]{still_loop}{vf_img}[scaled_img_{i}]")
                    input_idx += 1
                elif layer_type == "cta_badge":
                    from core import cta_badge
                    badge_path = self.temp_dir / (f"cta_badge_v{cta_badge.RENDER_VERSION}.mov" if k == 1
                                                  else f"cta_badge_v{cta_badge.RENDER_VERSION}_x{k:g}.mov")
                    if not cta_badge.build_badge_clip(badge_path, k=k):
                        self._log("⚠️ Không dựng được Nút Like/Follow lật → bỏ qua layer này.")
                        continue
                    # Đọc 1 vòng (102 khung) rồi filter loop lặp trong RAM nhỏ. Mỗi phần dài đúng bội số 1 vòng -> liền mạch
                    inputs += ["-i", str(badge_path)]
                    n_badge = round(cta_badge.CYCLE_SEC * self.target_fps)
                    badge_loop = f"loop=loop=-1:size={n_badge}:start=0,setpts=N/({self.target_fps}*TB)"
                    chains.append(f"[{input_idx}:v]{pre},{badge_loop},{sh}[scaled_img_{i}]" if static_pre
                                  else f"[{input_idx}:v]{badge_loop},{vf_img}[scaled_img_{i}]")
                    input_idx += 1

                region = self._blend_region(layer_type, el, eff, scale_val, base_x, base_y) if blend_mode != "normal" else None
                if region:
                    # Layer đứng yên: chỉ blend trong khung nhỏ bao quanh layer rồi dán lại (cùng phép tính như blend
                    # toàn khung, nhưng ít điểm ảnh hơn hàng chục lần -> sóng âm "screen" không còn kéo chậm cả bản render)
                    rx, ry, rw, rh = region
                    chains.append(
                        f"color=black@0.0:size={rw}x{rh}:rate={self.target_fps},{sh},format=rgba[pad_bg_{i}];"
                        f"[pad_bg_{i}][scaled_img_{i}]overlay=x={base_x - rx}:y={base_y - ry}:shortest=1:format=rgb,format=rgba[padded_layer_{i}];"
                        f"[padded_layer_{i}]split[pad_blend_{i}][pad_alpha_{i}];"
                        f"[pad_alpha_{i}]alphaextract[alpha_mask_{i}]")
                    chains.append(
                        f"[{current_v_stream}]split[bg_main_{i}][bg_cut_{i}];"
                        f"[bg_cut_{i}]crop={rw}:{rh}:{rx}:{ry},format=rgba,split[bg_blend_{i}][bg_merge_{i}];"
                        f"[bg_blend_{i}][pad_blend_{i}]blend=all_mode={blend_mode}:shortest=0[blended_{i}];"
                        f"[blended_{i}][alpha_mask_{i}]alphamerge[blended_a_{i}];"
                        f"[bg_merge_{i}][blended_a_{i}]overlay=eof_action=pass:format=auto[patch_{i}];"
                        f"[bg_main_{i}][patch_{i}]overlay=x={rx}:y={ry}:eof_action=pass:format=auto[{next_v_stream}]")
                elif blend_mode != "normal":
                    chains.append(
                        f"color=black@0.0:size={self.target_width}x{self.target_height}:rate={self.target_fps},{sh},format=rgba[pad_bg_{i}];"
                        f"[pad_bg_{i}][scaled_img_{i}]overlay=x='{expr_x}':y='{expr_y}':eval=frame:shortest=1:format=rgb,format=rgba[padded_layer_{i}];"
                        f"[padded_layer_{i}]split[pad_blend_{i}][pad_alpha_{i}];"
                        f"[pad_alpha_{i}]alphaextract[alpha_mask_{i}]")
                    # Blend toàn khung -> gắn lại alpha của layer -> overlay lên nền
                    rgba_main = True
                    chains.append(
                        f"[{current_v_stream}]format=rgba,split[bg_blend_{i}][bg_merge_{i}];"
                        f"[bg_blend_{i}][pad_blend_{i}]blend=all_mode={blend_mode}:shortest=0[blended_{i}];"
                        f"[blended_{i}][alpha_mask_{i}]alphamerge[blended_a_{i}];"
                        f"[bg_merge_{i}][blended_a_{i}]overlay=eof_action=pass:format=auto[{next_v_stream}]")
                elif eff == "blink":
                    on, off = "gt(sin(t*5),0)", "lte(sin(t*5),0)"
                    chains.append(f"[scaled_img_{i}]split[bk_a_{i}][bk_b_{i}];[bk_b_{i}]colorchannelmixer=aa=0.2[bk_c_{i}]")
                    chains.append(
                        f"[{current_v_stream}][bk_a_{i}]overlay=x='{expr_x}':y='{expr_y}':eval=frame:shortest=0:eof_action=pass:format=auto:enable='{on}'[bk_t_{i}];"
                        f"[bk_t_{i}][bk_c_{i}]overlay=x='{expr_x}':y='{expr_y}':eval=frame:shortest=0:eof_action=pass:format=auto:enable='{off}'[{next_v_stream}]")
                else:
                    chains.append(f"[{current_v_stream}][scaled_img_{i}]overlay=x='{expr_x}':y='{expr_y}':eval=frame:shortest=0:eof_action=pass:format=auto[{next_v_stream}]")
                has_layer = True

            elif layer_type == "text":
                txt_file = cache / f"txt_layer_{i}.txt"
                with open(txt_file, "w", encoding="utf-8") as tf:
                    tf.write(el.get("text", ""))
                safe_txt_file = str(txt_file.resolve()).replace("\\", "/").replace(":", "\\:")
                alpha_str = ":alpha='if(gt(sin(t*5),0),1.0,0.2)'" if eff == "blink" else ""
                font_path = ffmpeg_filter_path(find_font_file(el.get('font', 'Arial'), bold=True))  # Editor vẽ chữ ĐẬM
                border_w = el.get('border_px', 0)
                border_str = f":bordercolor='{el.get('border_color', '#000000')}':borderw={round(px(border_w))}" if border_w > 0 else ""
                bg_op = el.get('bg_opacity', 0)
                bg_c = el.get('bg_color', el.get('background_color', '#000000'))
                pad = round(px(TEXT_PAD))
                box_str = f":box=1:boxcolor='{bg_c}@{bg_op/100.0}':boxborderw={pad}" if bg_op > 0 else ""
                text_color = el.get('color', el.get('text_color', 'white'))
                # y_align=font: căn theo ascent giống Qt; expansion=none: chữ có % không bị hiểu thành biểu thức
                chains.append(f"[{current_v_stream}]drawtext=fontfile='{font_path}':textfile='{safe_txt_file}':expansion=none"
                              f":x='{expr_x}+{pad}':y='{expr_y}+{pad}':y_align=font"
                              f":fontsize={round(px(el.get('size', 50)))}:fontcolor='{text_color}'{border_str}{box_str}{alpha_str}[{next_v_stream}]")
                has_layer = True
            else:
                continue
            current_v_stream = next_v_stream

        if ass_file:
            chains.append(f"[{current_v_stream}]ass=filename='{ffmpeg_filter_path(ass_file)}'{fonts_dir_opt}[v_sub]")
            current_v_stream = "v_sub"
            has_layer = True
        if not has_layer and not timeline:
            return None   # nền là 1 file video sẵn -> ghép thẳng, khỏi mã hóa lại
        chains.append(f"[{current_v_stream}]setpts=PTS-STARTPTS[vout]")
        return inputs, chains, "vout"

    def _write_ass(self, sub_timings_json, template_data, cache: Path):
        """Tạo file phụ đề ASS -> (đường dẫn, tham số fontsdir) hoặc (None, "")"""
        if not (sub_timings_json and os.path.exists(sub_timings_json)):
            return None, ""
        with open(sub_timings_json, "r", encoding="utf-8") as tf:
            timings = json.load(tf)
        if not timings:
            return None, ""
        sub_config = template_data.get("subtitle", {})
        D = SUBTITLE_DEFAULTS  # Template chưa lưu style Sub -> kiểu mặc định giống video mẫu
        font_size = sub_config.get("size", sub_config.get("font_size", D["font_size"]))
        font_name = sub_config.get("font", sub_config.get("font_family", D["font_family"]))
        margin_v = sub_config.get("margin_bottom", sub_config.get("margin", D["margin_bottom"]))
        border_px = sub_config.get("border_px", sub_config.get("border", D["border_px"]))
        uppercase = sub_config.get("uppercase", False if sub_config else D["uppercase"])
        letter_spacing = sub_config.get("letter_spacing", 0 if sub_config else D["letter_spacing"])
        color_text = sub_config.get("color_text", sub_config.get("text_color", sub_config.get("color", D["color_text"])))
        color_border = sub_config.get("color_border", sub_config.get("border_color", D["color_border"]))
        color_bg = sub_config.get("color_bg", sub_config.get("bg_color", sub_config.get("background_color", D["color_bg"])))
        c_text, c_border = self._hex_to_ass_color(color_text), self._hex_to_ass_color(color_border)
        bg_enabled = sub_config.get("bg_enabled", True if sub_config else D["bg_enabled"])
        bg_alpha = int(255 - (sub_config.get("bg_opacity", D["bg_opacity"]) * 255 / 100))
        c_bg_hex = color_bg.lstrip('#')
        c_bg = f"&H{bg_alpha:02X}{c_bg_hex[4:6]}{c_bg_hex[2:4]}{c_bg_hex[0:2]}&" if len(c_bg_hex) == 6 else f"&H{bg_alpha:02X}000000&"
        # BorderStyle 4 (libass): hộp nền màu BackColour + vẫn giữ viền chữ
        border_style, shadow = (4, SUB_BOX_PAD) if bg_enabled else (1, 0)

        ass_file = cache / "subtitles.ass"
        with open(ass_file, "w", encoding="utf-8") as af:
            af.write("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 0\n\n[V4+ Styles]\n")
            af.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
            af.write(f"Style: Default,{font_name},{font_size},{c_text},&H000000FF,{c_border},{c_bg},-1,0,0,0,100,100,{letter_spacing},0,{border_style},{border_px},{shadow},2,{SUB_MARGIN_LR},{SUB_MARGIN_LR},{margin_v},1\n\n")
            af.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
            for t in timings:
                # Ngoặc nhọn là thẻ lệnh của ASS -> đổi sang ngoặc thường để không nuốt mất chữ
                text = str(t['text']).upper() if uppercase else str(t['text'])
                safe_text = text.replace('{', '(').replace('}', ')').replace(chr(10), '\\N').strip()
                af.write(f"Dialogue: 0,{self._format_ass_time(t['start_ms'])},{self._format_ass_time(t['end_ms'])},Default,,0,0,0,,{safe_text}\n")

        # Font cài riêng / font đi kèm tool (không nằm trong C:\Windows\Fonts): chỉ libass tới thư mục chứa font
        fonts_dir_opt = ""
        sub_font_file = find_font_file(font_name, bold=True)
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts").lower()
        if not os.path.dirname(sub_font_file).lower().startswith(win_fonts):
            fonts_dir_opt = f":fontsdir='{ffmpeg_filter_path(os.path.dirname(sub_font_file))}'"
        self._log(f"💬 Đã ráp xong Phụ đề ASS ({font_size}px, {font_name}).")
        self._warn_missing_glyphs(sub_font_file, font_name, timings, uppercase)
        return ass_file, fonts_dir_opt

    # --- HÀM RENDER CHÍNH ---
    def mix_video(self, audio_path: str, output_path: str, sub_timings_json: str = None, template_json_path: str = None,
                  cache_dir: str = None) -> bool:
        """Ghép video thành phẩm. cache_dir: thư mục lưu phần đã làm xong (nền, âm thanh, từng phần 5 phút)
        -> bị dừng / máy sập thì gọi lại với cùng cache_dir sẽ làm tiếp. Tự dùng cache riêng nếu không truyền."""
        try:
            audio_duration = self._get_media_duration(audio_path)
            if audio_duration <= 0:
                self._log("❌ Lỗi: Không thể đo thời lượng Audio Master.")
                return False
            out_p = Path(output_path)
            safe_story_name = out_p.stem.replace(" ", "_")
            own_cache = cache_dir is None
            cache = Path(cache_dir) if cache_dir else self.temp_dir / f"cache_{safe_story_name}"
            cache.mkdir(parents=True, exist_ok=True)

            all_videos = []
            if self.background_dir and self.background_dir.exists():
                valid_ext = [".mp4", ".mov", ".avi", ".mkv"]
                all_videos = sorted(f.resolve() for f in self.background_dir.rglob('*') if f.suffix.lower() in valid_ext)
            self._log(f"🎬 Bắt đầu Mix Video (Độ dài Audio: {audio_duration:.2f}s"
                      f"{', xuất 4K 3840x2160 HEVC' if self.uhd else ''})")

            # BƯỚC 1: VIDEO NỀN
            base_vid_path = self._ensure_background(all_videos, audio_duration, cache, safe_story_name)
            if base_vid_path is None:
                return False

            # BƯỚC 2: BẢN THIẾT KẾ CANVA
            template_data, template_text = {}, ""
            if template_json_path and os.path.exists(template_json_path):
                self._log("🎨 Phát hiện Bản Thiết Kế. Đang biên dịch Hệ phương trình Toán học (Animation)...")
                try:
                    with open(template_json_path, "r", encoding="utf-8") as f:
                        template_text = f.read()
                    template_data = json.loads(template_text)
                except Exception as e:
                    self._log(f"⚠️ Lỗi đọc file JSON Canva: {e}")

            # BƯỚC 3: ÂM THANH THÀNH PHẨM (giọng + nhạc nền) - làm 1 lần cho cả video
            audio_track = self._ensure_audio_track(audio_path, audio_duration, template_data, cache)
            if audio_track is None:
                return False

            # BƯỚC 4: KHUNG HÌNH (layer + phụ đề), render theo từng phần ~5 phút
            ass_file, fonts_dir_opt = self._write_ass(sub_timings_json, template_data, cache)
            graph0 = self._build_video_graph(0.0, min(RENDER_CHUNK_SEC, audio_duration), audio_path, base_vid_path,
                                             template_data, ass_file, fonts_dir_opt, cache, safe_story_name)
            if graph0 is None:
                # Không có layer/phụ đề: dùng thẳng video nền (không mã hóa lại)
                self._log("⚡ Không có thiết kế/phụ đề → ghép thẳng video nền với âm thanh (siêu tốc).")
                video_full = base_vid_path
            else:
                video_full = self._render_chunks(audio_path, audio_duration, base_vid_path, template_data, template_text,
                                                 ass_file, fonts_dir_opt, sub_timings_json, cache, safe_story_name)
                if video_full is None:
                    return False

            # BƯỚC 5: GHÉP HÌNH + TIẾNG -> THÀNH PHẨM
            tmp_out = out_p.with_name(out_p.stem + ".part" + out_p.suffix)
            cmd_mux = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video_full), "-i", str(audio_track),
                       "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", *(["-tag:v", "hvc1"] if self.uhd else []),
                       "-t", f"{audio_duration:.3f}", str(tmp_out)]
            with open(cache / "mux.log", "w", encoding="utf-8") as lf:
                rc = self._run_stoppable(cmd_mux, lf)
            if rc != 0 or not tmp_out.exists():
                try: tmp_out.unlink()
                except Exception: pass
                if rc != -1:
                    self._log(f"❌ Lỗi ghép hình + tiếng, xem log: {cache / 'mux.log'}")
                return False
            out_dur = self._get_media_duration(tmp_out)
            if out_dur < audio_duration - 1.0:
                self._log(f"❌ Video xuất ra chỉ dài {_fmt_hms(out_dur)}, ngắn hơn audio {_fmt_hms(audio_duration)} → coi là LỖI.")
                try: tmp_out.unlink()
                except Exception: pass
                return False
            self._log(f"🔎 Kiểm tra: video {_fmt_hms(out_dur)} = audio {_fmt_hms(audio_duration)} ✔")
            final = self._finalize_output(tmp_out, out_p)
            if final is None:
                return False
            self.last_output_path = final
            if own_cache:
                shutil.rmtree(cache, ignore_errors=True)
            return True

        except Exception as e:
            self._log(f"❌ [LỖI RENDER VIDEO MIXER] {str(e)}")
            return False

    def _render_chunks(self, audio_path, total, base_vid_path, template_data, template_text, ass_file, fonts_dir_opt,
                       sub_timings_json, cache: Path, safe_story_name):
        """Render từng phần RENDER_CHUNK_SEC giây, phần nào xong lưu ngay; ghép lại thành 1 video (chưa có tiếng)."""
        from core import cta_badge
        chunk_dir = cache / "chunks"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        use_gpu = nvenc_available()
        key = cache_key({"v": CACHE_VERSION, "template": template_text, "subs": file_sig(sub_timings_json) if sub_timings_json else None,
                         "base": file_sig(base_vid_path), "audio": file_sig(audio_path), "total": round(total, 3),
                         "sub_defaults": SUBTITLE_DEFAULTS, "margin": SUB_MARGIN_LR, "badge": cta_badge.RENDER_VERSION,
                         "chunk": RENDER_CHUNK_SEC, "enc": video_encode_args(final=True, use_gpu=use_gpu, uhd=self.uhd, quality=self.export_quality),
                         **({"res": [self.target_width, self.target_height]} if self.uhd else {})})
        state_path = cache / "render.json"
        state = _json_load(state_path) or {}
        if state.get("key") != key:
            for old in chunk_dir.glob("chunk_*"):
                try: old.unlink()
                except OSError: pass
            state = {"key": key, "done": {}}
            _json_save(state_path, state)

        n = max(1, int(-(-total // RENDER_CHUNK_SEC)))
        parts = []
        for k in range(n):
            S = k * RENDER_CHUNK_SEC
            L = min(RENDER_CHUNK_SEC, total - S)
            if L <= 0.01:
                break
            parts.append((k, S, L))
        n = len(parts)
        n_done = sum(1 for k, _, _ in parts if str(k) in state["done"] and (chunk_dir / f"chunk_{k:03d}.mp4").exists())
        self._log(f"🖥️ Mã hóa video {'4K HEVC ' if self.uhd else ''}bằng {'GPU (NVIDIA NVENC)' if use_gpu else f'CPU (giới hạn {FFMPEG_CPU_THREADS} luồng)'} · "
                  f"chất lượng: {EXPORT_QUALITIES[self.export_quality][0]} · chia {n} phần ~{RENDER_CHUNK_SEC / 60:.0f} phút")
        if n_done:
            self._log(f"♻️ Làm tiếp: đã render xong {n_done}/{n} phần ở lần chạy trước.")
        self._log("🚀 Kích hoạt Động cơ Pixel (Có ghép Thiết Kế/Phụ đề)...")

        t0 = time.time()
        lock = threading.Lock()
        abort = threading.Event()

        def render_one(k, S, L):
            """Render 1 phần -> "ok" / "stop" / "err" (phần xong được lưu ngay: máy sập vẫn giữ)"""
            if abort.is_set() or (self.should_stop and self.should_stop()):
                abort.set()
                return "stop"   # đã bấm Dừng / phần khác lỗi -> phần chưa bắt đầu thì khỏi chạy
            out = chunk_dir / f"chunk_{k:03d}.mp4"
            inputs, chains, vout = self._build_video_graph(S, L, audio_path, base_vid_path, template_data, ass_file, fonts_dir_opt,
                                                           cache, safe_story_name)
            tmp = chunk_dir / f"chunk_{k:03d}.part.mp4"
            # -bf 0: không dùng khung B -> mốc thời gian mỗi phần bắt đầu đúng 0, ghép không chồng/lệch khung
            cmd = ["ffmpeg", "-y", "-loglevel", "error", *cpu_limit_args(), *inputs,
                   "-filter_complex", ";".join(chains), "-map", f"[{vout}]", "-t", f"{L:.6f}",
                   *video_encode_args(final=True, use_gpu=use_gpu, uhd=self.uhd, quality=self.export_quality), "-bf", "0", "-an", str(tmp)]
            log_path = cache / f"render_chunk_{k:03d}.log"
            with open(log_path, "w", encoding="utf-8") as lf:
                rc = self._run_ffmpeg_progress(cmd, L, lf, label=f"Render (phần {k + 1}/{n})", offset=S, overall=total)
            if rc == -1:
                try: tmp.unlink()
                except Exception: pass
                abort.set()
                return "stop"
            real = self._get_media_duration(tmp) if tmp.exists() else 0.0
            if rc != 0 or real < L - 0.5:
                try: err = log_path.read_text(encoding="utf-8")[-800:]
                except Exception: err = ""
                self._log(f"❌ Lỗi render phần {k + 1}/{n} (mã {rc}, {real:.1f}s/{L:.1f}s): {err}")
                abort.set()
                return "err"
            os.replace(tmp, out)
            with lock:
                state["done"][str(k)] = L
                _json_save(state_path, state)  # lưu ngay: máy sập vẫn giữ phần này
            return "ok"

        todo = [(k, S, L) for k, S, L in parts if not (str(k) in state["done"] and (chunk_dir / f"chunk_{k:03d}.mp4").exists())]
        # 4K: mỗi khung 4K đi qua chuỗi layer tuần tự trong 1 luồng -> render 2 phần cùng lúc (NVENC chạy được nhiều luồng),
        # đo dưới giới hạn CPU 40%: nhanh hơn ~55%. 1080p giữ 1 phần/lần như cũ.
        workers = RENDER_PARALLEL_UHD if self.uhd else 1
        if workers > 1 and len(todo) > 1:
            from concurrent.futures import ThreadPoolExecutor
            self._log(f"⚡ Render song song {workers} phần cùng lúc.")
            with ThreadPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(lambda a: render_one(*a), todo))
        else:
            results = []
            for a in todo:
                results.append(render_one(*a))
                if results[-1] != "ok":
                    break
        if "err" in results:
            return None
        if "stop" in results:
            self._log(f"⏹️ Đã dừng — {len(state['done'])}/{n} phần đã xong được giữ lại, lần sau sẽ làm tiếp.")
            return None

        video_full = cache / "video_full.mp4"
        concat_file = cache / "chunks_concat.txt"
        _concat_list(concat_file, [(chunk_dir / f"chunk_{k:03d}.mp4", L) for k, _, L in parts])
        tmp_full = cache / "video_full.part.mp4"
        with open(cache / "chunks_concat.log", "w", encoding="utf-8") as lf:
            rc = self._run_stoppable(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                                      "-c", "copy", *(["-tag:v", "hvc1"] if self.uhd else []), str(tmp_full)], lf)
        if rc != 0 or not tmp_full.exists():
            if rc != -1:
                self._log(f"❌ Lỗi ghép các phần video, xem log: {cache / 'chunks_concat.log'}")
            return None
        os.replace(tmp_full, video_full)
        self._log(f"✅ Render xong {n} phần ({_fmt_hms(time.time() - t0)} ở lần chạy này).")
        return video_full
