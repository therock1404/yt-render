"""Ghép thumbnail 1280x720: xóa logo Gemini, cột chữ bên trái (hoặc bên phải).

Bố cục chữ (bo_cuc) có dạng:
  {"G": {"col": 427, "dark": 150, "pal": "do-den-vang", "bg": "co", "font": "roboto", "side": "left"},
   "lines": [{"text", "cx", "cy", "size", "w", "h", "pal", "seed",
              "font"?, "bg"?, "fg"?, "bgc"?}, ...]}
cx, cy là tâm của dòng chữ trên khung 1280x720, kéo thả trong tool sẽ đổi 2 số này.
line.rot: độ nghiêng của dòng (độ, dương = nghiêng lên bên phải), kéo nút xoay trên khung sẽ đổi số này.
G.align / line.align: "trai" = chữ ở đầu nền, "giua" = giữa nền, "phai" = cuối nền.
G.bg / line.bg: "co" = nền nét cọ, "khoi" = nền khối vuông, "bo" = khối bo góc, "vien" = bo tròn hai đầu, "khong" = không nền (chỉ viền chữ).
G.font / line.font: "roboto" = font mặc định, hoặc "đường_dẫn_file|số_thứ_tự" của font trong máy.
line.fg / line.bgc / line.sc: màu chữ / màu nền / màu viền riêng [r, g, b], không có thì theo bảng màu (viền đen).
line.no_sc: true = chữ không có viền.
"""
import os, re, json, random, math, unicodedata
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance, ImageChops
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
FP = [os.path.join(HERE, 'fonts', f'roboto-condensed-{s}-900-normal.ttf') for s in ('latin', 'latin-ext', 'vietnamese')]
_CMAPS = [set(TTFont(p).getBestCmap()) for p in FP]
W, H = 1280, 720

PALETTES = {
    # (màu chữ, màu nền) lặp theo từng dòng
    'do-den-vang': [((255, 232, 20), (205, 22, 22)), ((255, 255, 255), (14, 10, 10)),
                    ((225, 20, 20), (255, 214, 0)), ((255, 232, 20), (14, 10, 10))],
    'xanh-trang-cam': [((255, 255, 255), (16, 70, 140)), ((215, 30, 30), (250, 250, 250)),
                       ((255, 255, 255), (232, 110, 20)), ((255, 214, 60), (16, 40, 90))],
    'tim-trang-vang': [((255, 255, 255), (91, 30, 140)), ((58, 15, 92), (250, 250, 250)),
                       ((58, 15, 92), (255, 210, 31)), ((255, 210, 31), (26, 10, 40))],
    'xanhla-trang-do': [((255, 255, 255), (15, 107, 58)), ((11, 61, 34), (250, 250, 250)),
                        ((255, 255, 255), (208, 31, 31)), ((255, 225, 77), (11, 61, 34))],
    'den-trang-do': [((255, 255, 255), (16, 16, 16)), ((16, 16, 16), (255, 255, 255)),
                     ((255, 255, 255), (214, 27, 27)), ((255, 212, 0), (16, 16, 16))],
}
BG_STYLES = {'co': 'Nét cọ', 'khoi': 'Khối vuông', 'bo': 'Khối bo góc', 'vien': 'Bo tròn (viên thuốc)',
             'khong': 'Không nền (chỉ viền chữ)'}
ALIGNS = {'trai': 'Đầu nền (trái)', 'giua': 'Giữa nền', 'phai': 'Cuối nền (phải)'}


def _cfg_align():
    """Căn chữ mặc định lấy từ config.json ("can_chu": "trai" | "giua" | "phai")."""
    try:
        v = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8')).get('can_chu')
        return v if v in ALIGNS else 'giua'
    except Exception:
        return 'giua'


def text_align(G, l=None):
    """Vị trí chữ trong nền: dòng riêng → cả khung → config.json → giữa."""
    if l and l.get('align') in ALIGNS:
        return l['align']
    if G.get('align') in ALIGNS:
        return G['align']
    return _cfg_align()


# ---------------- font ----------------
DEFAULT_FONT = 'Roboto Condensed Black (mặc định)'
VN_TEST = 'aAzZăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĂÂĐÊÔƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ'
_FONT_CACHE_FILE = os.path.join(HERE, 'font_cache.json')
_CM_CACHE = {}


def font_dirs():
    out = [os.path.join(HERE, 'fonts')]
    if os.name == 'nt':
        out.append(os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'))
        la = os.environ.get('LOCALAPPDATA')
        if la:
            out.append(os.path.join(la, 'Microsoft', 'Windows', 'Fonts'))   # font cài riêng cho người dùng
    else:
        out += ['/usr/share/fonts', os.path.expanduser('~/.fonts')]
    return [d for d in out if os.path.isdir(d)]


def _split_key(key):
    path, _, idx = (key or '').rpartition('|')
    return (path, int(idx or 0)) if path else (key, 0)


def _is_default(key):
    return not key or key == 'roboto'


def _font_cmap(key):
    if key not in _CM_CACHE:
        path, idx = _split_key(key)
        _CM_CACHE[key] = set(TTFont(path, fontNumber=idx, lazy=True).getBestCmap() or {})
    return _CM_CACHE[key]


def _scan_file(path):
    """Trả về [[tên font, số thứ tự, có đủ tiếng Việt]] cho một file font."""
    out = []
    n = 1
    if path.lower().endswith('.ttc'):
        try:
            from fontTools.ttLib.ttCollection import TTCollection
            n = len(TTCollection(path, lazy=True).fonts)
        except Exception:
            return out
    for i in range(n):
        try:
            f = TTFont(path, fontNumber=i, lazy=True)
            cm = f.getBestCmap() or {}
            nm = f['name']
            name = nm.getDebugName(4) or ' '.join(x for x in (nm.getDebugName(1), nm.getDebugName(2)) if x)
            ok = all(ord(c) in cm for c in VN_TEST)
            out.append([name or os.path.basename(path), i, ok])
        except Exception:
            continue
    return out


def list_fonts():
    """Các font trong máy viết đủ tiếng Việt: {tên hiển thị: khóa}. Có lưu tạm để lần sau mở nhanh."""
    try:
        cache = json.load(open(_FONT_CACHE_FILE, encoding='utf-8'))
    except Exception:
        cache = {}
    new_cache, found = {}, []
    for d in font_dirs():
        for root, _, files in os.walk(d):
            for fn in files:
                if not fn.lower().endswith(('.ttf', '.otf', '.ttc')):
                    continue
                p = os.path.join(root, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                sig = f'{st.st_size}-{int(st.st_mtime)}'
                ent = cache.get(p)
                if not ent or ent.get('sig') != sig:
                    ent = {'sig': sig, 'fonts': _scan_file(p)}
                new_cache[p] = ent
                for name, idx, ok in ent['fonts']:
                    if ok:
                        found.append((name, f'{p}|{idx}'))
    try:
        json.dump(new_cache, open(_FONT_CACHE_FILE, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception:
        pass
    out = {DEFAULT_FONT: 'roboto'}
    for name, key in sorted(found, key=lambda x: x[0].lower()):
        n, k = name, 2
        while n in out:
            n = f'{name} ({k})'; k += 1
        out[n] = key
    return out


def font_label(key):
    if _is_default(key):
        return DEFAULT_FONT
    return os.path.splitext(os.path.basename(_split_key(key)[0]))[0]


class MF:
    """Font nhiều lớp: font bạn chọn trước, thiếu chữ nào thì lấy Roboto Condensed bù vào."""
    _cache = {}

    def __new__(cls, size, font='roboto'):
        size = int(size)
        font = font or 'roboto'
        k = (size, font)
        if k not in cls._cache:
            o = super().__new__(cls)
            o.f = []
            if not _is_default(font):
                try:
                    path, idx = _split_key(font)
                    o.f.append((_font_cmap(font), ImageFont.truetype(path, size, index=idx)))
                except Exception:
                    pass                                   # font hỏng hoặc đã gỡ → dùng font mặc định
            o.f += [(cm, ImageFont.truetype(p, size)) for cm, p in zip(_CMAPS, FP)]
            o.size = size
            if len(cls._cache) > 400:
                cls._cache.clear()
            cls._cache[k] = o
        return cls._cache[k]

    def pick(s, c):
        for cm, f in s.f:
            if ord(c) in cm:
                return f
        return s.f[0][1]

    def width(s, t, bold=0):
        return sum(s.pick(c).getlength(c) for c in t) + bold * len(t)

    def draw(s, d, xy, t, fill, sw, sf, bold=0):
        """bold > 0: chữ đậm thêm (tô dày nét bằng chính màu chữ, giãn chữ ra cho khỏi dính nhau)."""
        if sw:
            passes = [(sf, sw + bold, sf), (fill, bold, fill)] if bold else [(sf, sw, sf), (fill, 0, None)]
        else:
            passes = [(fill, bold, fill)] if bold else [(fill, 0, None)]
        for fl, w, sfl in passes:
            x, y = xy
            for c in t:
                f = s.pick(c)
                d.text((x + bold / 2, y), c, font=f, fill=fl, stroke_width=int(w), stroke_fill=sfl)
                x += f.getlength(c) + bold


def bg_style(G, l=None):
    if l and l.get('bg') in BG_STYLES:
        return l['bg']
    if G.get('bg') in BG_STYLES:
        return G['bg']
    return 'co' if G.get('brush', True) else 'khoi'


def line_font(G, l=None):
    return (l or {}).get('font') or G.get('font') or 'roboto'


def disp(l):
    """Chữ hiển thị: bật IN HOA thì viết hoa (chữ gốc vẫn giữ nguyên)."""
    t = l.get('text') or ' '
    return t.upper() if l.get('caps') else t


def _inner(style, bh, l):
    """Khoảng chừa từ mép nền tới chữ (mép cọ / góc bo). _s = hệ số phóng khi xuất ảnh độ phân giải cao."""
    k = float(l.get('_s', 1) or 1)
    return max(_pad(style) * k, {'co': 34 * k, 'vien': int(bh * 0.45), 'bo': int(bh * 0.22)}.get(style, 18 * k))


def band_geom(l, G, tw):
    """(bề ngang nền thật, độ lệch tâm nền so với cx). Bật 'nền ôm chữ' thì nền co theo chữ, giữ mép theo vị trí chữ."""
    bw = max(20, int(l['w']))
    style = bg_style(G, l)
    if not l.get('hug') or style == 'khong':
        return bw, 0
    bh = max(20, int(l['h']))
    inner = _inner(style, bh, l)
    hb = int(min(bw, tw + 2 * inner))
    a = text_align(G, l)
    off = -(bw - hb) / 2 if a == 'trai' else ((bw - hb) / 2 if a == 'phai' else 0)
    return hb, off


def line_runs(l, t):
    """Chia dòng thành các đoạn có màu / cỡ riêng: [(chữ, màu hoặc None, hệ số cỡ)]. None nếu dòng không tô riêng."""
    spans = [x for x in (l.get('spans') or []) if isinstance(x, dict)]
    if not spans or not t:
        return None
    n = len(t)
    fg, k = [None] * n, [1.0] * n
    for sp in spans:
        a, b = max(0, int(sp.get('a', 0))), min(n, int(sp.get('b', 0)))
        for i in range(a, b):
            if sp.get('fg') is not None:
                fg[i] = tuple(int(v) for v in sp['fg'][:3])
            if sp.get('k'):
                k[i] = max(0.4, min(2.5, float(sp['k'])))
    runs, cur = [], None
    for i, c in enumerate(t):
        key = (fg[i], k[i])
        if cur and cur[1:] == key:
            cur[0] += c
        else:
            cur = [c, fg[i], k[i]]; runs.append(cur)
    runs = [tuple(r) for r in runs]
    return None if len(runs) == 1 and runs[0][1] is None and runs[0][2] == 1.0 else runs


def char_styles(l, n):
    """Màu / hệ số cỡ của từng ký tự (theo spans)."""
    fg, k = [None] * n, [1.0] * n
    for sp in (l.get('spans') or []):
        a, b = max(0, int(sp.get('a', 0))), min(n, int(sp.get('b', 0)))
        for i in range(a, b):
            if sp.get('fg') is not None: fg[i] = tuple(int(v) for v in sp['fg'][:3])
            if sp.get('k'): k[i] = float(sp['k'])
    return fg, k


def spans_from_chars(fg, k):
    """Gộp lại thành danh sách đoạn gọn: [{a, b, fg?, k?}]."""
    out, i, n = [], 0, len(fg)
    while i < n:
        j = i
        while j < n and fg[j] == fg[i] and k[j] == k[i]:
            j += 1
        if fg[i] is not None or abs(k[i] - 1.0) > 1e-3:
            sp = {'a': i, 'b': j}
            if fg[i] is not None: sp['fg'] = list(fg[i])
            if abs(k[i] - 1.0) > 1e-3: sp['k'] = round(k[i], 3)
            out.append(sp)
        i = j
    return out


def style_range(l, a, b, fg=None, k_mul=None, clear=False):
    """Tô màu / đổi cỡ đoạn chữ [a, b) của dòng l (sửa l['spans'])."""
    n = len(l.get('text') or '')
    a, b = max(0, min(a, b)), min(n, max(a, b))
    cf, ck = char_styles(l, n)
    for i in range(a, b):
        if clear:
            cf[i], ck[i] = None, 1.0
        if fg is not None:
            cf[i] = tuple(fg)
        if k_mul:
            ck[i] = round(max(0.4, min(2.5, ck[i] * k_mul)), 3)
    sp = spans_from_chars(cf, ck)
    if sp: l['spans'] = sp
    else: l.pop('spans', None)


def shift_spans(old, new, spans):
    """Sửa chữ của dòng: giữ màu / cỡ riêng đúng chỗ (dời theo phần chữ thêm / bớt)."""
    if not spans or old == new:
        return spans
    p = 0
    while p < min(len(old), len(new)) and old[p] == new[p]:
        p += 1
    q = 0
    while q < min(len(old), len(new)) - p and old[len(old) - 1 - q] == new[len(new) - 1 - q]:
        q += 1
    d = len(new) - len(old)
    out = []
    for sp in spans:
        a, b = int(sp['a']), int(sp['b'])
        if a >= len(old) - q: a += d
        elif a > p: a = p
        if b >= len(old) - q: b += d
        elif b > p: b = max(p, min(b, len(new) - q))
        a, b = max(0, min(a, len(new))), max(0, min(b, len(new)))
        if b > a:
            out.append(dict(sp, a=a, b=b))
    return out


def _run_fonts(l, runs, z, font):
    """Mỗi đoạn: (chữ, màu, hệ số, font, độ lệch dọc để cùng chân chữ, độ đậm)."""
    main = MF(z, font)
    asc = main.pick('H').getmetrics()[0]
    out = []
    for txt, fgc, k in runs:
        zz = max(8, int(round(z * k)))
        fo = MF(zz, font)
        out.append((txt, fgc, k, fo, asc - fo.pick('H').getmetrics()[0], bold_px(dict(l, size=zz))))
    return out


def line_width(l, G, z=None):
    """Bề ngang chữ của dòng (tính cả đoạn tô cỡ khác)."""
    z = int(z or l['size'])
    font, t = line_font(G, l), disp(l)
    runs = line_runs(l, t)
    if not runs:
        return MF(z, font).width(t, bold_px(dict(l, size=z)))
    return sum(fo.width(txt, bz) for txt, _, _, fo, _, bz in _run_fonts(l, runs, z, font))


def bold_px(l):
    """Độ dày thêm khi bật In đậm (theo cỡ chữ)."""
    return max(1, int(l['size']) // 22) if l.get('b') else 0


ITALIC_SHEAR = 0.21                                 # độ xiên khi bật In nghiêng (~12°)


def _shear(im, k, cy):
    """Xiên ảnh sang phải quanh đường ngang cy (chữ nghiêng)."""
    return im.transform(im.size, Image.AFFINE, (1, k, -k * cy, 0, 1, 0), resample=Image.BICUBIC)


def col_center(G):
    c = G.get('col', 427)
    return W - 8 - c / 2 if G.get('side') == 'right' else 8 + c / 2


SPARKLE_MIN = 0.55          # độ giống logo tối thiểu (0-1). Tăng nếu tool xóa nhầm, giảm nếu tool bỏ sót logo


def _star(size):
    """Mặt nạ hình ngôi sao 4 cánh lõm (kiểu logo Gemini) cạnh = size."""
    c = (np.arange(size) + 0.5) / size * 2 - 1
    x, y = np.abs(c)[None, :], np.abs(c)[:, None]
    return (np.sqrt(x) + np.sqrt(y) <= 1.0).astype(np.uint8)


def remove_sparkle(bgr, near=None, force=False):
    """Xóa logo ngôi sao mờ ở góc dưới phải (Gemini). Không thấy thì giữ nguyên.
    Gemini đặt logo theo cỡ ảnh: ảnh lớn (cả hai cạnh > 1024) logo 96px cách mép 64px, ảnh nhỏ logo 48px cách mép 32px.
    Tool dò quanh các vị trí đó (và cỡ đã bị phóng to / thu nhỏ theo ảnh), chỗ nào giống logo nhất thì xóa.
    near=(x, y): bạn bấm vào chỗ có logo, tool dò quanh điểm đó với mọi cỡ. force=True: không đòi điểm giống tối thiểu."""
    h, w = bgr.shape[:2]
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    best = (0.0, None, 0, None)
    sizes = sorted({48, 96, int(round(48 * min(h, w) / 768)), int(round(96 * min(h, w) / 1536))})
    if near:                                             # bấm tay: thêm các cỡ lân cận phòng ảnh đã bị co giãn
        sizes = sorted({int(s * k) for s in sizes for k in (0.8, 0.9, 1.0, 1.1, 1.25)})
    for size in [s for s in sizes if 16 <= s <= 260 and s * 2 < min(h, w)]:
        if near:                                         # vùng dò quanh điểm bạn bấm
            nx, ny = int(near[0]), int(near[1])
            X0, Y0 = max(0, nx - 2 * size), max(0, ny - 2 * size)
            X1, Y1 = min(w, nx + 2 * size), min(h, ny + 2 * size)
            step = max(1, size // 12)
            cands = [(nx - size // 2 + dx, ny - size // 2 + dy)
                     for dx in range(-size // 2, size // 2 + 1, step) for dy in range(-size // 2, size // 2 + 1, step)]
        else:                                            # góc dưới phải đủ chứa logo + lề
            R = min(h, w, size * 4)
            X0, Y0, X1, Y1 = w - R, h - R, w, h
            step = max(1, size // 24)
            cands = [(w - m - size + dx, h - m - size + dy)
                     for m in sorted({size // 2, size * 2 // 3, size, size * 4 // 3})
                     for dx in range(-6 * step, 6 * step + 1, step) for dy in range(-6 * step, 6 * step + 1, step)]
        area = g[Y0:Y1, X0:X1]
        if area.shape[0] < size or area.shape[1] < size:
            continue
        bg = cv2.medianBlur(area, min(size * 2 + 1, 255) | 1).astype(np.float32)
        diff = area.astype(np.float32) - bg
        st = _star(size).astype(bool)
        tpl = cv2.GaussianBlur(st.astype(np.float32), (0, 0), max(0.6, size / 60))
        tpl -= tpl.mean(); tn = float(np.sqrt((tpl ** 2).sum()))
        for ax, ay in cands:
            x0, y0 = ax - X0, ay - Y0
            if x0 < 0 or y0 < 0 or x0 + size > diff.shape[1] or y0 + size > diff.shape[0]:
                continue
            d = diff[y0:y0 + size, x0:x0 + size]
            dz = d - d.mean()
            ncc = float((dz * tpl).sum() / (tn * np.sqrt((dz ** 2).sum()) + 1e-6))   # giống hình ngôi sao bao nhiêu
            if ncc > best[0]:
                best = (ncc, (ax, ay), size, d.copy())
    ncc, pos, size, d = best
    if near and force and ncc < 0.5:                     # logo lẫn vào nền khó dò: vá hình ngôi sao ngay chỗ bạn bấm
        size = 96 if min(h, w) > 1024 else 48
        x0, y0 = int(near[0]) - size // 2, int(near[1]) - size // 2
        full = np.zeros((h, w), np.uint8)
        mk = cv2.dilate(_star(size), np.ones((3, 3), np.uint8), iterations=max(2, size // 16)) * 255
        xa, ya = max(0, x0), max(0, y0)
        xb, yb = min(w, x0 + size), min(h, y0 + size)
        full[ya:yb, xa:xb] = mk[ya - y0:yb - y0, xa - x0:xb - x0]
        return cv2.inpaint(bgr, full, max(3, size // 8), cv2.INPAINT_TELEA)
    if pos is None or (ncc < SPARKLE_MIN and not force):   # không thấy logo → giữ nguyên ảnh
        return bgr
    st_b = _star(size).astype(bool)
    sc = float(d[st_b].mean() - d[~cv2.dilate(st_b.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)].mean())
    if sc < (1 if force else 3):
        return bgr
    x0, y0 = pos
    # Logo Gemini là ngôi sao TRẮNG phủ mờ lên ảnh: ảnh = nền*(1-a) + 255*a.
    # Gỡ ngược công thức đó thì giữ nguyên được vân da, vân vải bên dưới (không bị loang như vá).
    shape = cv2.GaussianBlur(_star(size).astype(np.float32), (0, 0), max(0.6, size / 60))
    shape /= max(1e-6, shape.max())
    gr = g[y0:y0 + size, x0:x0 + size].astype(np.float32)
    bgv = gr - d
    core = shape > 0.8
    a = float(np.clip(np.median((d[core]) / np.maximum(8.0, 255 - bgv[core])), 0.05, 0.85))
    A = (a * shape)[..., None]
    out = bgr.astype(np.float32)
    reg = out[y0:y0 + size, x0:x0 + size]
    out[y0:y0 + size, x0:x0 + size] = (reg - 255 * A) / np.maximum(0.15, 1 - A)
    out = np.clip(out, 0, 255).astype(np.uint8)
    # còn sót viền sáng (alpha thật không đều) thì vá nhẹ đúng mấy điểm đó
    g2 = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)[y0:y0 + size, x0:x0 + size].astype(np.float32)
    left = ((g2 - bgv) > max(6.0, sc * 0.35)) & (shape > 0.05)
    if force:                                            # bạn đã chỉ đúng chỗ: vá luôn cả hình ngôi sao cho sạch hẳn
        left = cv2.dilate((shape > 0.05).astype(np.uint8), np.ones((3, 3), np.uint8),
                          iterations=max(1, size // 32)).astype(bool)
    if left.mean() > 0.01:
        full = np.zeros((h, w), np.uint8)
        full[y0:y0 + size, x0:x0 + size] = cv2.dilate(left.astype(np.uint8) * 255, np.ones((3, 3), np.uint8))
        out = cv2.inpaint(out, full, max(3, size // 10), cv2.INPAINT_TELEA)
    return out


def preview_to_src(path, x, y):
    """Đổi tọa độ trên khung 1280x720 (ảnh đã cắt 16:9) về tọa độ trên file ảnh gốc."""
    h, w = _read_image(path).shape[:2]
    cw = int(h * 16 / 9)
    if cw <= w:
        ox, oy, sw, sh = (w - cw) // 2, 0, cw, h
    else:
        ch = int(w * 9 / 16)
        ox, oy, sw, sh = 0, (h - ch) // 2, w, ch
    return ox + x * sw / W, oy + y * sh / H


def clean_image_file(src, dst=None, near=None):
    """Xóa logo Gemini rồi ghi ra file (mặc định ghi đè). near=(x, y) để xóa đúng chỗ bạn bấm. Trả về True nếu có xóa."""
    img = _read_image(src)
    out = remove_sparkle(img, near=near, force=bool(near))
    changed = out is not img
    if changed:
        ext = (os.path.splitext(dst or src)[1] or '.png').lower()
        params = [cv2.IMWRITE_JPEG_QUALITY, 100] if ext in ('.jpg', '.jpeg') else \
                 ([cv2.IMWRITE_WEBP_QUALITY, 100] if ext == '.webp' else [])
        ok, buf = cv2.imencode(ext, out, params)         # ảnh đã ở sRGB nên lưu lại không lệch màu
        if ok:
            buf.tofile(dst or src)                       # ghi được đường dẫn có dấu tiếng Việt
    return changed


_BRUSH = {}


def _brush(w, h, color, seed, k=1.0):
    if k > 1.001:                                     # ảnh độ phân giải cao: phóng đúng hình nét cọ như bản xem trước
        return _brush(max(20, round(w / k)), max(20, round(h / k)), color, seed).resize((w, h), Image.LANCZOS)
    key = (w, h, color, seed)
    if key in _BRUSH:
        return _BRUSH[key]
    r = random.Random(seed)
    m = Image.new('L', (w, h), 0)
    d = ImageDraw.Draw(m)
    pts = []
    for x in range(0, w + 1, 12): pts.append((x, r.randint(0, 7) + 4 * math.sin(x / 70 + seed)))
    for y in range(0, h + 1, 6): pts.append((w - r.randint(0, 34), y))
    for x in range(w, -1, -12): pts.append((x, h - r.randint(0, 7) - 4 * math.sin(x / 60 + seed)))
    for y in range(h, -1, -6): pts.append((r.randint(0, 34), y))
    d.polygon(pts, 255)
    for _ in range(14):
        y = r.randint(4, h - 4); L = r.randint(30, 110); t = r.randint(2, 5)
        seg = [(w - 34 - L // 3, y), (w - 34 + L, y)] if r.random() < .5 else [(34 + L // 3, y), (34 - L, y)]
        d.line(seg, fill=255, width=t)
    m = m.filter(ImageFilter.GaussianBlur(0.8))
    tex = Image.effect_noise((w, h), 18).point(lambda v: min(255, 215 + v // 6))
    col = ImageChops.multiply(Image.new('RGB', (w, h), color), Image.merge('RGB', [tex] * 3)).convert('RGBA')
    col.putalpha(m)
    if len(_BRUSH) > 200:
        _BRUSH.clear()
    _BRUSH[key] = col
    return col


def _rounded(w, h, color, radius):
    """Nền chữ nhật bo góc, vẽ to gấp 4 rồi thu nhỏ cho mép mịn."""
    k = 4
    m = Image.new('L', (w * k, h * k), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=int(radius * k), fill=255)
    m = m.resize((w, h), Image.LANCZOS)
    im = Image.new('RGBA', (w, h), tuple(color) + (255,))
    im.putalpha(m)
    return im


def _read_rgb(path):
    """Đọc ảnh thành RGB chuẩn sRGB. Ảnh có hồ sơ màu riêng (vd Display P3) được đổi đúng màu,
    không thì máy sẽ hiểu sai và làm lệch màu (ngả vàng / nhạt)."""
    from PIL import ImageOps
    import io
    try:
        with open(path, 'rb') as f:                      # đọc được đường dẫn có dấu tiếng Việt
            im = Image.open(io.BytesIO(f.read()))
            im.load()
    except Exception as e:
        raise ValueError(f'Không đọc được ảnh: {path} ({e})')
    im = ImageOps.exif_transpose(im)
    icc = im.info.get('icc_profile')
    if im.mode not in ('RGB', 'RGBA', 'L', 'P'):
        im = im.convert('RGB')
    if im.mode in ('RGBA', 'P', 'L'):
        im = im.convert('RGB')
    if icc:
        try:
            from PIL import ImageCms
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            im = ImageCms.profileToProfile(im, src, ImageCms.createProfile('sRGB'),
                                           renderingIntent=ImageCms.Intent.PERCEPTUAL, outputMode='RGB')
        except Exception:
            pass                                          # hồ sơ màu hỏng → giữ nguyên số liệu màu
    return im


def _read_image(path):
    """Ảnh dạng BGR cho OpenCV (đã đổi về sRGB)."""
    return cv2.cvtColor(np.asarray(_read_rgb(path)), cv2.COLOR_RGB2BGR)


def _crop_169(im):
    bw, bh = im.size
    cw = int(bh * 16 / 9)
    if cw <= bw:
        return im.crop(((bw - cw) // 2, 0, (bw - cw) // 2 + cw, bh))
    ch = int(bw * 9 / 16)
    return im.crop((0, (bh - ch) // 2, bw, (bh - ch) // 2 + ch))


def sample_frame(path):
    """Ảnh mẫu đưa về đúng khung 1280x720 (không chỉnh màu) để so bố cục và gửi AI đọc."""
    im = Image.fromarray(cv2.cvtColor(_read_image(path), cv2.COLOR_BGR2RGB))
    return _crop_169(im).resize((W, H), Image.LANCZOS)


# ---------------- ảnh nền ----------------
def load_photo(src):
    """Ảnh nền đã xóa logo, cắt 16:9, giữ nguyên màu gốc. src=None → nền tạm để xem bố cục."""
    if not src:
        a = np.linspace(0, 1, W)[None, :, None] * 0.6 + np.linspace(0, 1, H)[:, None, None] * 0.4
        c0, c1 = np.array([42, 49, 56]), np.array([92, 90, 82])
        im = Image.fromarray((c0 + (c1 - c0) * a).astype(np.uint8), 'RGB')
        d = ImageDraw.Draw(im)
        d.ellipse((900, 180, 1140, 480), fill=(78, 82, 84))
        d.rectangle((870, 470, 1190, 720), fill=(78, 82, 84))
        try:                                            # dùng font nhiều lớp để không bị ô vuông
            for t, z, y, c in (('Ảnh nền sẽ hiện ở đây', 28, 80, (170, 170, 170)),
                               ('Nhân vật chính bên phải khung', 20, 118, (150, 150, 150))):
                f = MF(z)
                f.draw(d, (960 - f.width(t) / 2, y), t, c, 0, None)
        except Exception:
            pass
        return im.convert('RGBA')
    im = _read_rgb(src)                               # logo đã được xóa lúc nạp ảnh (clean_image_file)
    im = _crop_169(im).resize((W, H), Image.LANCZOS)  # chỉ cắt và thu nhỏ, GIỮ NGUYÊN màu ảnh gốc
    return im.convert('RGBA')


def add_shade(photo, colw=427, dark=150, side='left', mode=None):
    """Làm tối dần mép có cột chữ để chữ nổi. mode='duoi': tối dần phần dưới bên trái (chữ nằm ngang phía dưới)."""
    im = photo.copy()
    if dark > 0 and mode == 'duoi':
        y = np.arange(H, dtype=np.float32)[:, None]
        x = np.arange(W, dtype=np.float32)[None, :]
        vy = np.clip((y - H * 0.40) / (H * 0.45), 0, 1) ** 1.2              # từ 40% chiều cao trở xuống
        hx = np.clip(1 - (x - colw * 0.55) / (colw * 0.75), 0.25, 1)        # nhạt dần về phía mặt người bên phải
        if side == 'right':
            hx = hx[:, ::-1]
        a = (dark * vy * hx).clip(0, 255).astype(np.uint8)
        alpha = Image.fromarray(a, 'L')
        im.alpha_composite(Image.merge('RGBA', [Image.new('L', (W, H), 0)] * 3 + [alpha]))
        return im
    if dark > 0:
        x = np.arange(W, dtype=np.float32)
        a = (dark * np.clip(1 - x / (colw + 150), 0, None) ** 1.4).astype(np.uint8)
        if side == 'right':
            a = a[::-1].copy()
        alpha = Image.fromarray(np.repeat(a[None, :], H, axis=0), 'L')
        im.alpha_composite(Image.merge('RGBA', [Image.new('L', (W, H), 0)] * 3 + [alpha]))
    return im


# ---------------- bố cục chữ ----------------
def default_G(palette='do-den-vang'):
    return {'col': 427, 'dark': 150, 'pal': palette if palette in PALETTES else 'do-den-vang',
            'brush': True, 'bg': 'co', 'font': 'roboto', 'side': 'left'}


def _pad(style):
    return 10 if style == 'khong' else 26


def auto_layout(texts, colw=427, font='roboto', side='left', style='co'):
    texts = [t.strip() for t in texts if t and t.strip()] or ['Chữ thumbnail']
    colw = min(colw, SAFE[2] - SAFE[0])
    x0 = SAFE[2] - colw if side == 'right' else SAFE[0]
    top, bot, padx = SAFE[1], SAFE[3], _pad(style)
    slot = (bot - top) / len(texts)
    sizes = []
    for t in texts:
        z = int(slot * 1.05)
        while z > 12 and MF(z, font).width(t) > (colw - 2 * padx):
            z -= 1
        sizes.append(z)
    cap = int(min(sizes) * 1.35)
    sizes = [min(z, cap) for z in sizes]
    return [{'text': t, 'cx': x0 + colw / 2, 'cy': top + slot * i + slot / 2, 'size': z,
             'w': colw, 'h': int(slot + 12), 'pal': i % 4, 'seed': i * 7 + 3}
            for i, (t, z) in enumerate(zip(texts, sizes))]


def fit_size(l, G, start=None):
    """Cỡ chữ lớn nhất (không vượt start) để chữ nằm gọn trong bề ngang dòng."""
    z = int(start or l['size'])
    font, room = line_font(G, l), max(40, l['w'] - 2 * _pad(bg_style(G, l)))
    t = disp(l)
    while z > 12 and line_width(l, G, z) > room:
        z -= 1
    return z


def refit(layout):
    """Tính lại cỡ chữ cho cả khung (sau khi đổi font), giữ nguyên vị trí các dòng."""
    G, lines = layout['G'], layout['lines']
    if not lines:
        return
    sizes = [fit_size(l, G, start=int(l['h'] * 0.95)) for l in lines]
    cap = int(min(sizes) * 1.35)
    for l, z in zip(lines, sizes):
        l['size'] = min(z, cap)


_SPRITE = {}


def line_sprite(l, G):
    """Một dòng chữ (nền + chữ + bóng) thành ảnh nhỏ, trả về (ảnh, tâm_x, tâm_y)."""
    colors = PALETTES.get(G.get('pal'), PALETTES['do-den-vang'])
    fg, bg = colors[int(l.get('pal', 0)) % len(colors)]
    if l.get('fg'): fg = tuple(int(v) for v in l['fg'][:3])
    if l.get('bgc'): bg = tuple(int(v) for v in l['bgc'][:3])
    style, font = bg_style(G, l), line_font(G, l)
    t = disp(l)
    z, bw, bh, seed = int(l['size']), max(20, int(l['w'])), max(20, int(l['h'])), int(l.get('seed', 3))
    full_w = bw
    sc = tuple(int(v) for v in l['sc'][:3]) if l.get('sc') else (0, 0, 0)     # màu viền chữ
    nosc = bool(l.get('no_sc'))                                     # không viền chữ
    align = text_align(G, l)
    rot = round(float(l.get('rot', 0) or 0), 1)                     # độ nghiêng (độ), dương = nghiêng lên
    bold, ital, und = bold_px(l), bool(l.get('i')), bool(l.get('u'))
    runs = line_runs(l, t)
    ks = float(l.get('_s', 1) or 1)                                # hệ số phóng (xuất ảnh độ phân giải cao)
    key = (ks, t, z, bw, bh, seed, fg, bg, style, font, sc, nosc, align, rot, bold, ital, und, bool(l.get('hug')),
           tuple(runs) if runs else None)
    if key in _SPRITE:
        return _SPRITE[key]
    f = MF(z, font)
    rf = _run_fonts(l, runs, z, font) if runs else None
    tw = sum(fo.width(txt, bz) for txt, _, _, fo, _, bz in rf) if rf else f.width(t, bold)
    bw, boff = band_geom(l, G, tw)
    if rf:                                                          # khung chữ tính theo từng đoạn (cỡ khác nhau, cùng chân chữ)
        bbs = [(b[0], b[1] + db, b[2], b[3] + db) for txt, _, _, fo, db, _ in rf
               for b in [fo.pick(c).getbbox(c) for c in txt if c != ' ']] or [(0, 0, 0, z)]
    else:
        bbs = [f.pick(c).getbbox(c) for c in t if c != ' '] or [(0, 0, 0, z)]
    tp = min(b[1] for b in bbs)
    th = max(b[3] for b in bbs) - tp
    sw = 0 if nosc else (max(5, z // 8) if style == 'khong' else max(4, z // 11))   # không nền thì viền dày hơn
    sw_, sh_ = int(max(full_w, tw + 2 * sw + (th * ITALIC_SHEAR if ital else 0)) + 40), int(max(bh, th + 2 * sw) + 40 + (z * 0.3 if und else 0))
    sp = Image.new('RGBA', (sw_, sh_), (0, 0, 0, 0))
    ox, cy = sw_ / 2, sh_ / 2                     # ox = tâm dòng (cx), cx = tâm nền thật
    cx = ox + boff
    if style != 'khong':
        if style == 'co':
            band = _brush(bw, bh, bg, seed, ks)
        elif style in ('bo', 'vien'):
            gh = max(20, bh - int(16 * ks))                        # chừa khe giữa các dòng cho thấy rõ từng khối bo
            band = _rounded(bw, gh, bg, gh / 2 if style == 'vien' else min(gh / 2, max(10, gh * 0.28)))
        else:
            band = Image.new('RGBA', (bw, bh), bg + (255,))
        sp.alpha_composite(band, (int(cx - band.width / 2), int(cy - band.height / 2)))
    inner = _inner(style, bh, l)  # chừa mép cọ / góc bo
    if align == 'trai':
        tx = cx - bw / 2 + inner
    elif align == 'phai':
        tx = cx + bw / 2 - inner - tw
    else:
        tx = cx - tw / 2
    if tw + 2 * inner > bw:                                       # chữ dài hơn nền → về giữa cho khỏi lòi
        tx = cx - tw / 2
    mid = _core_mid(f, t, tp, th)                                   # căn giữa theo THÂN chữ (không tính dấu)
    if rf and max(k for _, _, k, _, _, _ in rf) > 1.0:              # có đoạn to hơn: lấy đỉnh chữ hoa của đoạn to nhất
        big = max(rf, key=lambda r: r[2])
        top_big = big[3].pick('H').getbbox('H')[1] + big[4]
        base = f.pick('H').getbbox('H')[3]
        mid = (top_big + base) / 2
    if style != 'khong':                                            # nhưng dấu phía trên không được lòi khỏi nền
        half = (max(20, bh - int(16 * ks)) if style in ('bo', 'vien') else bh) / 2
        mid = min(mid, tp + half - 3 * ks)
    ty = cy - mid
    if und:                                                         # chừa chỗ cho gạch chân: đẩy chữ lên chút
        ty -= max(3, z * 0.06)
    ul = None
    if und:
        ut = max(3, z // 13)                                        # độ dày gạch chân
        uy = ty + tp + th + max(3, z * 0.07)
        ul = (tx, uy, tx + tw, uy + ut)

    def paint(d, dx, dy, fill, stroke, sfill, main=False):
        if rf:
            for stroke_pass in ((True, False) if stroke else (False,)):   # viền mọi đoạn trước, rồi mới tô chữ
                x = tx + dx
                for txt, fgc, k, fo, db, bz in rf:
                    if stroke_pass:
                        fo.draw(d, (x, ty + dy + db), txt, sfill, max(1, int(round(stroke * k))), sfill, bz)
                    else:
                        fl = (fgc + (255,)) if (main and fgc) else fill
                        fo.draw(d, (x, ty + dy + db), txt, fl, 0, None, bz)
                    x += fo.width(txt, bz)
        else:
            f.draw(d, (tx + dx, ty + dy), t, fill, stroke, sfill, bold)
        if ul:
            x0, y0, x1, y1 = ul[0] + dx, ul[1] + dy, ul[2] + dx, ul[3] + dy
            if stroke:
                d.rectangle((x0 - stroke, y0 - stroke, x1 + stroke, y1 + stroke), fill=sfill)
            d.rectangle((x0, y0, x1, y1), fill=fill)

    shadow = Image.new('RGBA', sp.size, (0, 0, 0, 0))
    off = tuple(v * ks for v in ((4, 6) if style == 'khong' else (3, 4)))
    paint(ImageDraw.Draw(shadow), off[0], off[1], (0, 0, 0, 210), sw, (0, 0, 0, 210))
    lay = Image.new('RGBA', sp.size, (0, 0, 0, 0))
    paint(ImageDraw.Draw(lay), 0, 0, fg + (255,), sw, sc + (255,), main=True)
    if ital:                                                        # in nghiêng: xiên chữ (nền giữ nguyên)
        mid = cy
        shadow, lay = _shear(shadow, ITALIC_SHEAR, mid), _shear(lay, ITALIC_SHEAR, mid)
    if not (nosc and style != 'khong' and sum(bg) > 600):          # chữ không viền trên dải sáng: bỏ bóng cho sạch
        if nosc and style != 'khong':
            shadow.putalpha(shadow.getchannel('A').point(lambda v: v * 45 // 100))   # bóng nhẹ trên nền màu
        sp.alpha_composite(shadow.filter(ImageFilter.GaussianBlur((4 if style == 'khong' else 3) * ks)))
    sp.alpha_composite(lay)
    cx = ox                                                         # tâm sprite = tâm dòng
    if rot:                                                         # xoay cả nền lẫn chữ quanh tâm dòng
        sp = sp.rotate(rot, resample=Image.BICUBIC, expand=True)
        cx, cy = sp.width / 2, sp.height / 2
    if len(_SPRITE) > 300:
        _SPRITE.clear()
    _SPRITE[key] = (sp, cx, cy)
    return _SPRITE[key]


_ASC = set('bdfhklt') | set('đ')
_DOT_BELOW = set('ạặậẹệịọộợụựỵẠẶẬẸỆỊỌỘỢỤỰỴ')


def _core_mid(f, t, tp, th):
    """Tâm dọc của THÂN chữ để căn giữa trong nền: từ đỉnh chữ hoa (hoặc đỉnh chữ thường nếu cả dòng không có
    chữ hoa / chữ cao) tới chân chữ. Dấu mũ, dấu sắc, huyền... nằm phía trên KHÔNG tính, nên chữ có dấu không bị
    đẩy xuống thấp. Phần thò dưới (g, y, p, dấu nặng) chỉ tính một nửa cho cân mắt."""
    base_f = f.pick('H')
    cap_top, base = base_f.getbbox('H')[1], base_f.getbbox('H')[3]
    letters = [c for c in t if c.isalpha()]
    plain = [unicodedata.normalize('NFD', c)[0] for c in letters]
    if any(c.isupper() for c in letters) or any(c in _ASC for c in plain) or any(c.isdigit() for c in t):
        top = cap_top
    else:
        top = base_f.getbbox('x')[1]                              # cả dòng chữ thường thấp: dùng chiều cao chữ x
    bottom = base
    ink_bottom = tp + th
    if ink_bottom > base:                                         # có phần thò dưới chân chữ
        bottom = base + (ink_bottom - base) * 0.5
    return (top + bottom) / 2


def _paste(base, sp, x, y):
    """Dán ảnh sp vào base tại (x, y), cắt phần lòi ra ngoài khung."""
    x, y = int(round(x)), int(round(y))
    l, t = max(0, x), max(0, y)
    r, b = min(base.width, x + sp.width), min(base.height, y + sp.height)
    if r <= l or b <= t:
        return
    base.alpha_composite(sp.crop((l - x, t - y, r - x, b - y)), (l, t))


SAFE = (72, 72, 1208, 648)      # khung an toàn: chữ và nền chữ chỉ được nằm trong khung này (trái, trên, phải, dưới)


def fit_safe(l, G=None, box=SAFE):
    """Đẩy (và thu nhỏ nếu cần) một dòng chữ để cả nền lẫn chữ (kể cả khi xoay) nằm gọn trong khung an toàn."""
    x0, y0, x1, y1 = box
    G = G or default_G()
    for _ in range(4):
        a, t, r, b = _ink_extent(l, G)              # phần thật sự được vẽ (nền + chữ + dấu + viền + bóng, sau khi xoay)
        k = min(1.0, (x1 - x0) / max(r - a, 1), (y1 - y0) / max(b - t, 1))
        if k >= 0.999:
            break
        k *= 0.98                                   # to hơn khung: thu nhỏ cả nền lẫn chữ rồi đo lại
        l['w'] = max(20, int(l['w'] * k)); l['h'] = max(20, int(l['h'] * k))
        l['size'] = max(12, int(l['size'] * k))
    l['cx'] = min(max(l['cx'], x0 - a), x1 - r)
    l['cy'] = min(max(l['cy'], y0 - t), y1 - b)
    return l


_EXT = {}


def _ink_extent(l, G):
    """(trái, trên, phải, dưới) của phần nhìn thấy, tính từ tâm dòng."""
    sp, cx, cy = line_sprite(l, G)
    hit = _EXT.get(id(sp))
    if hit and hit[0] is sp:
        bb = hit[1]
    else:
        bb = sp.getchannel('A').point(lambda v: 255 if v > 40 else 0).getbbox() or (cx, cy, cx, cy)
        if len(_EXT) > 300: _EXT.clear()
        _EXT[id(sp)] = (sp, bb)
    return bb[0] - cx, bb[1] - cy, bb[2] - cx, bb[3] - cy


def fit_safe_layout(layout):
    G = layout.get('G') or default_G()
    for l in layout.get('lines', []):
        fit_safe(l, G)
    return layout


def compose(shaded, layout, safe=True):
    G = layout.get('G') or default_G()
    if safe:
        fit_safe_layout(layout)
    im = shaded.copy()
    for l in layout.get('lines', []):
        sp, cx, cy = line_sprite(l, G)
        _paste(im, sp, l['cx'] - cx, l['cy'] - cy)
    return im


def text_span(l, G):
    """Mép trái và mép phải của CHỮ (không tính nền) trên khung 1280x720, đúng như lúc vẽ."""
    style, font = bg_style(G, l), line_font(G, l)
    z, bh = int(l['size']), max(20, int(l['h']))
    t = disp(l)
    tw = line_width(l, G)
    bw, boff = band_geom(l, G, tw)
    inner = _inner(style, bh, l)
    align = text_align(G, l)
    if align == 'trai':
        off = -bw / 2 + inner
    elif align == 'phai':
        off = bw / 2 - inner - tw
    else:
        off = -tw / 2
    if tw + 2 * inner > bw:
        off = -tw / 2
    return l['cx'] + boff + off, l['cx'] + boff + off + tw


def line_box(l):
    """Khung bấm chọn của một dòng (để kéo thả)."""
    return (l['cx'] - l['w'] / 2, l['cy'] - l['h'] / 2, l['cx'] + l['w'] / 2, l['cy'] + l['h'] / 2)


# ---------------- xoay nghiêng chữ bằng kéo khung ----------------
ROT_HANDLE_GAP = 26          # nút xoay nằm phía trên khung dòng chữ, cách mép trên bấy nhiêu px


def line_corners(l):
    """4 góc của khung dòng chữ sau khi xoay (để vẽ khung chọn nghiêng theo chữ)."""
    a = math.radians(-float(l.get('rot', 0) or 0))
    ca, sa = math.cos(a), math.sin(a)
    hw, hh = l['w'] / 2, l['h'] / 2
    return [(l['cx'] + x * ca - y * sa, l['cy'] + x * sa + y * ca) for x, y in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]


def handle_below(l):
    """Dòng sát mép trên khung thì nút xoay chuyển xuống dưới cho bấm được."""
    return l['cy'] - l['h'] / 2 - ROT_HANDLE_GAP < 14


def rot_handle(l, below=None):
    """Vị trí nút xoay (tròn nhỏ) giữa cạnh trên (hoặc dưới) của khung, xoay theo chữ."""
    a = math.radians(-float(l.get('rot', 0) or 0))
    d = l['h'] / 2 + ROT_HANDLE_GAP
    if below is None:
        below = handle_below(dict(l, rot=0))
    if below:
        d = -d
    return (l['cx'] + d * math.sin(a), l['cy'] - d * math.cos(a))


def hit_rot_handle(l, x, y, r=12):
    hx, hy = rot_handle(l)
    return (x - hx) ** 2 + (y - hy) ** 2 <= r * r


def angle_from_drag(l, x, y, snap=True, below=False):
    """Kéo nút xoay tới (x, y) → độ nghiêng mới. Gần 0/±5/±10/±15/±90 độ thì tự hít vào cho thẳng hàng."""
    ang = -math.degrees(math.atan2(x - l['cx'], -(y - l['cy'])))
    if below:
        ang += 180
    ang = (ang + 180) % 360 - 180
    if snap:
        for s in (0, 5, -5, 10, -10, 15, -15, 90, -90):
            if abs(ang - s) < 1.5:
                return float(s)
    return round(ang, 1)


def hit_line(l, x, y):
    """Bấm (x, y) có trúng khung dòng chữ đã xoay không."""
    a = math.radians(float(l.get('rot', 0) or 0))
    dx, dy = x - l['cx'], y - l['cy']
    rx = dx * math.cos(a) - dy * math.sin(a)
    ry = dx * math.sin(a) + dy * math.cos(a)
    return abs(rx) <= l['w'] / 2 and abs(ry) <= l['h'] / 2


MAX_OUT_W = 3840                 # xuất thumbnail tối đa 4K (3840x2160); ảnh gốc nhỏ hơn thì giữ đúng cỡ ảnh gốc


def render(src, layout, out=None, max_w=MAX_OUT_W):
    """Ghép chữ lên ảnh ở ĐỘ PHÂN GIẢI GỐC (chỉ cắt 16:9, không thu nhỏ xuống 1280) để ảnh không bị mờ.
    Bố cục vẫn tính trên khung 1280x720 rồi phóng theo ảnh, nên trông y như bản xem trước."""
    G = layout.get('G') or default_G()
    fit_safe_layout(layout)
    if not src:
        im = compose(add_shade(load_photo(src), G['col'], G['dark'], G.get('side', 'left'), G.get('shade')), layout).convert('RGB')
    else:
        photo = _crop_169(_read_rgb(src))
        tw = max(W, min(int(max_w or W), photo.width))
        th = round(tw * H / W)
        if photo.size != (tw, th):
            photo = photo.resize((tw, th), Image.LANCZOS)
        k = tw / W
        shade = add_shade(Image.new('RGBA', (W, H), (0, 0, 0, 0)), G['col'], G['dark'], G.get('side', 'left'), G.get('shade'))
        a = shade.getchannel('A')
        if a.getbbox():
            black = Image.new('RGBA', (tw, th), (0, 0, 0, 0)); black.putalpha(a.resize((tw, th), Image.BILINEAR))
            base = photo.convert('RGBA'); base.alpha_composite(black)
        else:
            base = photo.convert('RGBA')
        big = []
        for l in layout.get('lines', []):
            b = dict(l, cx=l['cx'] * k, cy=l['cy'] * k, w=max(20, int(round(l['w'] * k))), h=max(20, int(round(l['h'] * k))),
                     size=max(8, int(round(l['size'] * k))), _s=k)
            big.append(b)
        im = compose(base, {'G': G, 'lines': big}, safe=False).convert('RGB')
    if out:
        im = save_jpg_limit(im, out)
    return im


MAX_BYTES = 2 * 1024 * 1024 - 16 * 1024          # YouTube nhận thumbnail tối đa 2MB


def save_jpg_limit(im, out, limit=MAX_BYTES):
    """Lưu JPG nét nhất có thể mà vẫn dưới 2MB: hạ chất lượng nén từng chút; vẫn nặng thì mới thu cỡ ảnh."""
    import io
    cur = im
    while True:
        for q in (95, 93, 91, 89, 87):
            buf = io.BytesIO()
            cur.save(buf, 'JPEG', quality=q, subsampling=0, optimize=True)
            if buf.tell() <= limit or (cur.width <= W and q == 87):
                with open(out, 'wb') as f:
                    f.write(buf.getvalue())
                return cur
        nw = max(W, int(cur.width * 0.85))
        cur = im.resize((nw, round(nw * H / W)), Image.LANCZOS)


def make_thumbnail(src, out, lines, palette='do-den-vang', colw=427, layout=None):
    if layout is None:
        lines = [t.strip() for t in lines if t and t.strip()]
        if not lines:
            raise ValueError('Chưa có chữ thumbnail')
        G = default_G(palette); G['col'] = colw
        layout = {'G': G, 'lines': auto_layout(lines, colw)}
    render(src, layout, out)
    return out


# ---------------- mẫu bố cục ----------------
TPL_DIR = os.path.join(HERE, 'mau_bo_cuc')
_GEOM = ('cx', 'cy', 'size', 'w', 'h', 'pal', 'seed', 'font', 'bg', 'fg', 'bgc', 'sc', 'no_sc', 'align', 'rot', 'b', 'i', 'u', 'caps', 'hug', 'spans')


def _slug(s):
    s = unicodedata.normalize('NFD', s.replace('đ', 'd').replace('Đ', 'D'))
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-zA-Z0-9]+', '-', s).strip('-').lower()[:50] or 'mau'


def _tpl_files():
    if not os.path.isdir(TPL_DIR):
        return {}
    out = {}
    for fn in sorted(os.listdir(TPL_DIR)):
        if fn.endswith('.json'):
            p = os.path.join(TPL_DIR, fn)
            try:
                out[json.load(open(p, encoding='utf-8')).get('name') or fn[:-5]] = p
            except Exception:
                continue
    return out


# ---------- khuôn có sẵn trong tool ----------
_RED, _YEL, _DRED, _WHI, _BLK = [215, 25, 32], [255, 230, 0], [181, 18, 27], [255, 255, 255], [0, 0, 0]
BUILTIN_TEMPLATES = {
    'khuon-4-dong-nhan-do': {
        'name': 'Khuôn 4 dòng · nhãn đỏ + chữ vàng (mặt người bên phải)',
        'co_dinh': True,
        'G': {'col': 1067, 'dark': 165, 'pal': 'do-den-vang', 'bg': 'khong', 'font': 'roboto', 'side': 'left',
              'shade': 'duoi', 'align': 'trai', 'guides': [59, 1067], 'guides_y': [640], 'co_dinh': True},
        'lines': [
            # dòng 1: nhãn chữ trắng trên hộp đỏ bo góc, hộp ôm theo chữ
            {'cx': 255, 'cy': 392, 'w': 447, 'h': 75, 'size': 42, 'bg': 'bo', 'bgc': _RED, 'fg': _WHI,
             'no_sc': True, 'caps': True, 'hug': True, 'align': 'trai', 'pal': 0, 'seed': 3},
            # dòng 2: chữ VÀNG IN HOA viền đen, 1 hàng, rộng tối đa 83% khung
            {'cx': 554, 'cy': 467, 'w': 1026, 'h': 52, 'size': 44, 'bg': 'khong', 'fg': _YEL, 'sc': _BLK,
             'caps': True, 'align': 'trai', 'pal': 1, 'seed': 10},
            # dòng 3: chữ ĐỎ ĐẬM IN HOA trên dải trắng
            {'cx': 542, 'cy': 545, 'w': 1021, 'h': 62, 'size': 41, 'bg': 'khoi', 'bgc': _WHI, 'fg': _DRED,
             'no_sc': True, 'caps': True, 'align': 'trai', 'pal': 2, 'seed': 17},
            # dòng 4: câu chữ trắng viền đen, nhỏ hơn
            {'cx': 404, 'cy': 610, 'w': 726, 'h': 44, 'size': 36, 'bg': 'khong', 'fg': _WHI, 'sc': _BLK,
             'align': 'trai', 'pal': 3, 'seed': 24},
        ],
        'anh_mo_ta': ('Composition for a 4-line text overlay: the main characters\' FACES are on the RIGHT side '
                      '(right 40% of the frame, upper two thirds). The lower-left 60% of the frame is calm and slightly '
                      'darker (floor, table, wall, blurred background) with no faces and no important objects, because '
                      'four lines of text will sit there from 50% to 88% of the height. Keep the bottom 12% simple.'),
    },
    'khuon-5-hang-giua-trai': {
        'name': 'Khuôn tin thời sự · 5 hàng giữa trái (mặt người bên phải)',
        'co_dinh': True, 'tach_dong': 1,          # 4 dòng chữ → dòng 2 tự tách làm 2 hàng (2a / 2b)
        'G': {'col': 640, 'dark': 120, 'pal': 'do-den-vang', 'bg': 'khong', 'font': 'roboto', 'side': 'left',
              'align': 'trai', 'guides': [46, 640], 'guides_y': [238, 598], 'co_dinh': True, 'tach_dong': 1},
        'lines': [
            # nhãn: chữ trắng IN HOA trên hộp đỏ bo góc, hộp ôm chữ (34%–42% chiều cao)
            {'cx': 330, 'cy': 274, 'w': 620, 'h': 74, 'size': 41, 'bg': 'bo', 'bgc': [215, 20, 26], 'fg': _WHI,
             'no_sc': True, 'caps': True, 'hug': True, 'align': 'trai', 'pal': 0, 'seed': 3},
            # dòng chính hàng 1 và hàng 2: chữ vàng viền đen, to nhất (44%–64.5%)
            {'cx': 334, 'cy': 351, 'w': 612, 'h': 68, 'size': 57, 'bg': 'khong', 'fg': _YEL, 'sc': _BLK,
             'align': 'trai', 'pal': 1, 'seed': 10},
            {'cx': 334, 'cy': 428, 'w': 612, 'h': 68, 'size': 57, 'bg': 'khong', 'fg': _YEL, 'sc': _BLK,
             'align': 'trai', 'pal': 1, 'seed': 11},
            # dòng sự việc: chữ đỏ đậm trên dải trắng ôm chữ (67%–75.5%)
            {'cx': 330, 'cy': 513, 'w': 620, 'h': 62, 'size': 44, 'bg': 'khoi', 'bgc': _WHI, 'fg': _DRED,
             'no_sc': True, 'hug': True, 'align': 'trai', 'pal': 2, 'seed': 17},
            # câu trích: chữ trắng viền đen, nhỏ hơn (78%–83%)
            {'cx': 334, 'cy': 580, 'w': 612, 'h': 40, 'size': 34, 'bg': 'khong', 'fg': _WHI, 'sc': _BLK,
             'align': 'trai', 'pal': 3, 'seed': 24},
        ],
        'anh_mo_ta': ('News-thumbnail composition: the LEFT half of the frame (0%-52% of the width, 33%-85% of the height) '
                      'is calm street / wall / car side with no faces, kept for five lines of text. The main action is '
                      'center-right (about 58%-84% of the width) with faces at about 15%-35% of the height; a second '
                      'group may stand on the far right (86%-98%). The top third above the text and the bottom 15% stay photo only.'),
    },
}


def _split_half(t):
    """Tách 1 câu thành 2 hàng gần bằng nhau theo khoảng trắng."""
    w = t.split()
    if len(w) < 2:
        return [t]
    best = min(range(1, len(w)), key=lambda k: abs(len(' '.join(w[:k])) - len(' '.join(w[k:]))))
    return [' '.join(w[:best]), ' '.join(w[best:])]


def install_builtin_templates():
    """Chép các khuôn có sẵn vào thư mục mau_bo_cuc (chỉ khi chưa có, không ghi đè bản bạn đã sửa)."""
    os.makedirs(TPL_DIR, exist_ok=True)
    for slug, tpl in BUILTIN_TEMPLATES.items():
        p = os.path.join(TPL_DIR, slug + '.json')
        if os.path.exists(p):
            continue
        t = json.loads(json.dumps(tpl))
        if os.path.exists(os.path.join(TPL_DIR, slug + '.jpg')):
            t['anh'] = slug + '.jpg'
        json.dump(t, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def list_templates():
    try:
        install_builtin_templates()
    except Exception:
        pass
    return list(_tpl_files())


def load_template(name):
    p = _tpl_files().get(name)
    if not p:
        raise FileNotFoundError(f'Không thấy mẫu "{name}".')
    tpl = json.load(open(p, encoding='utf-8'))
    if tpl.get('anh'):
        tpl['anh'] = os.path.join(TPL_DIR, tpl['anh'])
    return tpl


def save_template(name, layout, sample=None, desc=''):
    os.makedirs(TPL_DIR, exist_ok=True)
    old = _tpl_files().get(name)
    base = os.path.splitext(old)[0] if old else os.path.join(TPL_DIR, _slug(name))
    tpl = {'name': name, 'G': dict(layout['G']),
           'lines': [{k: l[k] for k in _GEOM if k in l} for l in layout['lines']], 'anh_mo_ta': desc or ''}
    if sample and os.path.exists(sample):
        dst = base + '.jpg'
        if os.path.abspath(sample) != os.path.abspath(dst):
            sample_frame(sample).save(dst, quality=90)
        tpl['anh'] = os.path.basename(dst)
    json.dump(tpl, open(base + '.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return base + '.json'


def delete_template(name):
    p = _tpl_files().get(name)
    if not p:
        return
    os.remove(p)
    j = os.path.splitext(p)[0] + '.jpg'
    if os.path.exists(j):
        os.remove(j)


def apply_template(tpl, texts):
    """Đặt chữ của truyện này vào khung của mẫu. Số dòng khác mẫu thì tự chia lại."""
    G = dict(default_G(), **(tpl.get('G') or {}))
    texts = [t.strip() for t in texts if t and t.strip()] or ['Chữ thumbnail']
    slots = sorted([dict(s) for s in tpl.get('lines', [])], key=lambda s: s['cy'])
    fixed = tpl.get('co_dinh') or (tpl.get('G') or {}).get('co_dinh')
    sp = tpl.get('tach_dong', (tpl.get('G') or {}).get('tach_dong'))
    if fixed and slots and sp is not None and len(texts) == len(slots) - 1 and len(texts) > sp:
        parts = _split_half(texts[sp])                  # dòng chính dài → tách làm 2 hàng của khuôn
        if len(parts) == 2:
            texts = texts[:sp] + parts + texts[sp + 1:]
    if fixed and slots:                    # khuôn cố định: giữ đúng số dòng, kiểu từng dòng
        m = len(slots)
        if len(texts) > m:                              # dư chữ: dồn phần còn lại vào dòng cuối
            texts = texts[:m - 1] + [' '.join(texts[m - 1:])]
        slots = slots[:len(texts)]
    if not slots:
        return {'G': G, 'lines': auto_layout(texts, G['col'], G['font'], G['side'], bg_style(G))}
    n, m = len(texts), len(slots)
    if n == m or fixed:
        geo = slots
    else:                                               # số dòng khác mẫu: chia đều lại trong vùng chữ của mẫu
        top = slots[0]['cy'] - slots[0]['h'] / 2
        bot = slots[-1]['cy'] + slots[-1]['h'] / 2
        step = (bot - top) / n
        geo = []
        for i in range(n):
            a = (i + 0.5) / n * (m - 1)
            lo = int(math.floor(a)); hi = min(m - 1, lo + 1)
            src = dict(slots[round(a)])
            src['cx'] = slots[lo]['cx'] + (slots[hi]['cx'] - slots[lo]['cx']) * (a - lo)
            src['cy'] = top + step * i + step / 2
            k = step / max(1, src['h'])
            src['h'] = int(step + 4)
            src['size'] = int(src['size'] * min(1.3, k))
            geo.append(src)
    lines = []
    for i, (t, g) in enumerate(zip(texts, geo)):
        l = {k: g[k] for k in _GEOM if k in g}
        l.setdefault('pal', i % 4); l.setdefault('seed', i * 7 + 3)
        l['text'] = t
        l['size'] = fit_size(l, G, start=l.get('size') or int(l['h'] * 0.9))
        lines.append(l)
    return {'G': G, 'lines': lines}


if __name__ == '__main__':
    import sys
    make_thumbnail(sys.argv[1], sys.argv[2], sys.argv[3].split('|'), sys.argv[4] if len(sys.argv) > 4 else 'do-den-vang')
    print('Đã lưu', sys.argv[2])
