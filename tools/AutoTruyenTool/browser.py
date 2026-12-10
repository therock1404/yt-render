"""Mở Chrome có sẵn của bạn (chế độ điều khiển) và nói chuyện với Claude / ChatGPT / Gemini trên web."""
import os, re, time, json, socket, subprocess, base64
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))


def load_json(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return json.load(f)


def save_json(name, data):
    with open(os.path.join(HERE, name), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# Trang tạo ảnh Google Flow: tool tự thêm, không cần sửa sites.json
FLOW_SITE = {
    'url': 'https://flow.google.com/',
    'input': ["div.ProseMirror[contenteditable='true']", "[role='textbox'][contenteditable='true']"],
    'send': ["button[aria-label='Bắt đầu tạo']", "button[aria-label*='Create']", "button[aria-label*='Generate']"],
    'stop': [], 'reply': [],
    'chat_url': r'/project/[0-9a-f-]{36}',
    'can_image': True, 'image_only': True,
}


def load_sites():
    """sites.json + các trang tool tự thêm (Flow)."""
    sites = load_json('sites.json')
    sites.setdefault('Flow', dict(FLOW_SITE))
    return sites


def text_sites(sites):
    return [k for k in sites if not k.startswith('_') and not sites[k].get('image_only')]


def _ps(path):
    return path.replace("'", "''")                 # để đường dẫn có dấu ' không làm hỏng lệnh PowerShell


def clean_exe(p):
    """Làm sạch đường dẫn người dùng nhập: bỏ dấu ngoặc kép (khi dán từ "Copy as path"), khoảng trắng thừa,
    chấp nhận chọn thư mục (tự thêm chrome.exe), đường dẫn tương đối tính theo thư mục tool."""
    p = (p or '').strip().strip('"').strip("'").strip()
    if not p:
        return ''
    p = os.path.expandvars(os.path.expanduser(p))
    if not os.path.isabs(p):
        p = os.path.join(HERE, p)
    if os.path.isdir(p):
        p = os.path.join(p, 'chrome.exe')
    return os.path.normpath(p)


def set_chrome_exe(cfg, exe):
    """Lưu đường dẫn Chrome: cả đường dẫn đầy đủ lẫn đường dẫn tương đối so với thư mục tool
    (chép cả tool + Chrome sang máy khác, đổi ổ đĩa vẫn tìm được)."""
    exe = clean_exe(exe)
    cfg['chrome_exe'] = exe
    try:
        rel = os.path.relpath(exe, HERE)
        cfg['chrome_exe_rel'] = rel if rel.count('..') <= 3 else ''
    except ValueError:                             # khác ổ đĩa
        cfg['chrome_exe_rel'] = ''
    return exe


_SKIP_DIRS = {'windows', 'program files', 'program files (x86)', 'programdata', '$recycle.bin',
              'system volume information', 'users', 'recovery', 'perflogs', 'msocache'}


def find_chrome():
    """Tìm các chrome.exe portable: quanh thư mục tool và trong 2 cấp thư mục đầu của mọi ổ đĩa.
    Bỏ qua Chrome cài sẵn trong Program Files (Chrome đó không mang theo tài khoản)."""
    found, seen = [], set()

    def add(p):
        k = os.path.normcase(os.path.normpath(p))
        if k not in seen and os.path.isfile(p):
            seen.add(k); found.append(os.path.normpath(p))

    def scan(root, depth):
        try:
            entries = list(os.scandir(root))
        except Exception:
            return
        for e in entries:
            try:
                if e.is_file() and e.name.lower() == 'chrome.exe':
                    add(e.path)
                elif depth > 0 and e.is_dir() and e.name.lower() not in _SKIP_DIRS and not e.name.startswith('.'):
                    scan(e.path, depth - 1)
            except Exception:
                pass

    up = HERE
    for _ in range(3):                              # thư mục tool và 2 cấp cha
        scan(up, 2)
        up = os.path.dirname(up)
    if os.name == 'nt':
        import string
        for L in string.ascii_uppercase:
            root = f'{L}:\\'
            if L not in 'AB' and os.path.exists(root):
                scan(root, 2)
    return found


class ChromeNotFound(FileNotFoundError):
    def __init__(self, wanted, candidates):
        self.wanted, self.candidates = wanted, candidates
        msg = f'Không thấy file chrome.exe: "{wanted}".'
        if candidates:
            msg += ' Tìm thấy: ' + '; '.join(candidates[:5])
        super().__init__(msg + ' Bấm "Chọn..." ở ô Chrome để chọn lại.')


def resolve_exe(cfg, log=print, save=True):
    """Đường dẫn chrome.exe dùng được: theo config → theo đường dẫn tương đối → tự tìm (chỉ 1 kết quả thì dùng luôn)."""
    wanted = clean_exe(cfg.get('chrome_exe', ''))
    for p in (wanted, clean_exe(cfg.get('chrome_exe_rel', ''))):
        if p and os.path.isfile(p):
            if os.path.normcase(p) != os.path.normcase(wanted) and save:
                log(f'Chrome đã đổi chỗ, dùng: {p}')
                set_chrome_exe(cfg, p); save_json('config.json', cfg)
            return p
    cands = find_chrome()
    if len(cands) == 1:
        log(f'Không thấy "{wanted}". Tìm thấy Chrome tại "{cands[0]}", dùng luôn.')
        if save:
            set_chrome_exe(cfg, cands[0]); save_json('config.json', cfg)
        return cands[0]
    raise ChromeNotFound(wanted, cands)


def port_owner(port):
    """Đường dẫn chương trình đang giữ cổng điều khiển (Windows). '' nếu không biết."""
    if os.name != 'nt':
        return ''
    ps = (f"$c = Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; "
          f"if ($c) {{ (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).Path }}")
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=20)
        return r.stdout.strip().splitlines()[0].strip() if r.stdout.strip() else ''
    except Exception:
        return ''


def chrome_running(exe):
    """Chrome portable này đang mở chưa? (so đúng đường dẫn file chrome.exe)"""
    if os.name != 'nt':
        return False
    ps = f"(Get-Process chrome -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -eq '{_ps(exe)}' }}).Count"
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True)
    return r.stdout.strip() not in ('', '0')


def close_chrome(exe):
    """Đóng các cửa sổ của đúng file chrome.exe này (không đụng Chrome khác)."""
    if os.name != 'nt':
        return
    q = _ps(exe)
    ps = f"Get-Process chrome -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -eq '{q}' }} | ForEach-Object {{ $_.CloseMainWindow() | Out-Null }}; Start-Sleep 3; " \
         f"Get-Process chrome -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -eq '{q}' }} | Stop-Process -Force"
    subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True)


CHATS_FILE = 'chats.json'                 # nơi nhớ link các đoạn chat theo từng việc
CHAT_LABELS = {'viet_chu': 'Viết chữ', 'doc_mau': 'Đọc ảnh mẫu', 'tao_anh': 'Tạo ảnh', 'de_xuat': 'Đề xuất khuôn', 'dich': 'Dịch cảnh ảnh'}
CHAT_MAX_TURNS = {'viet_chu': 3, 'doc_mau': 15, 'tao_anh': 8, 'de_xuat': 6, 'dich': 10}   # gửi bấy nhiêu lần thì mở chat mới


def _load_chats():
    try:
        return load_json(CHATS_FILE)
    except Exception:
        return {}


def _save_chats(data):
    save_json(CHATS_FILE, data)


def forget_chats():
    p = os.path.join(HERE, CHATS_FILE)
    if os.path.exists(p):
        os.remove(p)


EXTRA_SELECTORS = {
    'Gemini': {'send': ["button[aria-label*='Gửi']", "button.send-button"],
               # Gemini tiếng Việt bản mới: nút dừng tên "Ngừng tạo câu trả lời" (không còn chữ "Dừng")
               'stop': ["button[aria-label*='Ngừng']", "button[aria-label*='Dừng']", "button[aria-label*='Stop']"],
               'reply': ["model-response", "message-content"]},
    'Claude': {'send': ["button[aria-label*='Gửi']"], 'stop': ["button[aria-label*='Dừng']"]},
    'ChatGPT': {'send': ["button[aria-label*='Gửi']"], 'stop': ["button[aria-label*='Dừng']"]},
}


_DEEP_IMGS_JS = """(minW) => {
    const out = [], seen = new Set();
    const walk = (root) => {
        for (const e of root.querySelectorAll('*')) {
            if (e.tagName === 'IMG') {
                const src = e.currentSrc || e.src || '';
                const w = e.naturalWidth, h = e.naturalHeight;
                if (src && !seen.has(src) && e.complete && w >= minW && h >= minW * 0.5) {
                    seen.add(src);
                    const r = e.getBoundingClientRect();
                    out.push({src, w, h, shown: r.width * r.height});
                }
            }
            if (e.shadowRoot) walk(e.shadowRoot);
        }
    };
    walk(document);
    return out;
}"""

_FIND_IMG_JS = """(src) => {
    let found = null;
    const walk = (root) => {
        for (const e of root.querySelectorAll('*')) {
            if (found) return;
            if (e.tagName === 'IMG' && (e.currentSrc || e.src) === src) { found = e; return; }
            if (e.shadowRoot) walk(e.shadowRoot);
        }
    };
    walk(document);
    return found;
}"""


# Giữ trang chạy bình thường khi cửa sổ Chrome bị đẩy ra ngoài màn hình (ẩn): không cho Chrome "ngủ" tab
KEEP_AWAKE_FLAGS = ['--disable-background-timer-throttling', '--disable-renderer-backgrounding',
                    '--disable-backgrounding-occluded-windows']
HIDE_POS = (-3200, 0, 1600, 1000)               # left, top, width, height: nằm ngoài màn hình nhưng vẫn vẽ trang


def _set_window(ctx, page, hide):
    """Đẩy cửa sổ chứa page ra ngoài màn hình (hide=True) hoặc đưa về giữa màn hình, phóng to."""
    cdp = ctx.new_cdp_session(page)
    try:
        wid = cdp.send('Browser.getWindowForTarget')['windowId']
        cdp.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'windowState': 'normal'}})
        if hide:
            l, t, w, h = HIDE_POS
            cdp.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'left': l, 'top': t, 'width': w, 'height': h}})
        else:
            cdp.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'left': 40, 'top': 40, 'width': 1400, 'height': 900}})
            cdp.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'windowState': 'maximized'}})
        return wid
    finally:
        try:
            cdp.detach()
        except Exception:
            pass


def show_chrome(port=None, log=print):
    """Đưa cửa sổ Chrome của tool trở lại màn hình (khi cần đăng nhập, bấm xác nhận...)."""
    port = int(port or load_json('config.json').get('debug_port', 9333))
    if not _port_open(port):
        log('Chrome của tool chưa mở.'); return False
    pw = sync_playwright().start()
    try:
        b = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
        done = set()
        for ctx in b.contexts:
            for pg in ctx.pages:
                try:
                    wid = _set_window(ctx, pg, False)
                    if wid in done: continue
                    done.add(wid)
                except Exception:
                    pass
        log('Đã hiện cửa sổ Chrome.')
        return True
    finally:
        pw.stop()


class Cancelled(BaseException):
    """Bạn bấm Dừng chờ (vd đã dán câu trả lời của AI bằng tay)."""


def _check_cancel():
    if Browser.cancel:
        Browser.cancel = False
        raise Cancelled('Đã dừng chờ AI.')


_IMG_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.gif')


def _is_image(path):
    return path.lower().endswith(_IMG_EXT)


def _accepts(accept, path):
    """Ô <input type=file accept=...> có nhận tệp này không (accept rỗng = nhận mọi tệp)."""
    if not accept:
        return True
    p = path.lower()
    for a in (x.strip().lower() for x in accept.split(',')):
        if a in ('*', '*/*') or (a.startswith('.') and p.endswith(a)):
            return True
        if a.startswith('image/') and _is_image(p):
            return True
        if a.startswith('text/') and p.endswith(('.txt', '.md')):
            return True
    return False


class TooLong(Exception):
    """Trang chat báo tin nhắn quá dài (vd ChatGPT: "The message you submitted was too long")."""


LONG_FILE_NOTE = ('(TRUYỆN NẰM TRONG TỆP ĐÍNH KÈM "{name}". Mở và đọc HẾT tệp từ dòng đầu tới dòng cuối '
                  'trước khi làm, không bỏ đoạn nào.)')


def split_long_prompt(text, folder):
    """Prompt quá dài → (lời nhắn ngắn, [tệp .txt]). Ưu tiên chỉ đưa TRUYỆN vào tệp, giữ yêu cầu trong khung chat;
    không tách được thì đưa cả prompt vào tệp."""
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):                         # dọn tệp truyện tạm cũ hơn 2 ngày
        fp = os.path.join(folder, f)
        try:
            if f.endswith('.txt') and time.time() - os.path.getmtime(fp) > 2 * 86400:
                os.remove(fp)
        except Exception:
            pass
    stamp = time.strftime('%H%M%S')
    m = re.search(r'<<<\s*\n(.*?)\n\s*>>>', text, re.S)
    if m is not None and len(m.group(1)) > 2000:
        path = os.path.join(folder, f'truyen_{stamp}.txt')
        open(path, 'w', encoding='utf-8').write(m.group(1))
        return text[:m.start(1)] + LONG_FILE_NOTE.format(name=os.path.basename(path)) + text[m.end(1):], [path]
    i = text.rfind('TRUYỆN:')
    if i >= 0 and len(text) - i > 2000:
        path = os.path.join(folder, f'truyen_{stamp}.txt')
        open(path, 'w', encoding='utf-8').write(text[i + len('TRUYỆN:'):].strip())
        return text[:i] + 'TRUYỆN:\n' + LONG_FILE_NOTE.format(name=os.path.basename(path)), [path]
    path = os.path.join(folder, f'yeu_cau_{stamp}.txt')
    open(path, 'w', encoding='utf-8').write(text)
    return (f'Toàn bộ yêu cầu nằm trong tệp đính kèm "{os.path.basename(path)}". Mở và đọc HẾT tệp từ đầu tới cuối, '
            'rồi làm đúng mọi yêu cầu trong tệp (kể cả cách trả lời). Trả lời ngay trong khung chat.'), [path]


def split_story(text):
    """Tách prompt thành (đầu, truyện, đuôi); không tìm thấy truyện dài → None."""
    m = re.search(r'<<<\s*\n(.*?)\n\s*>>>', text, re.S)
    if m is not None and len(m.group(1)) > 2000:
        return text[:m.start(1)], m.group(1), text[m.end(1):]
    i = text.rfind('TRUYỆN:')
    if i >= 0 and len(text) - i > 2000:
        return text[:i] + 'TRUYỆN:\n', text[i + len('TRUYỆN:'):].strip(), ''
    return None


def chunk_text(story, size):
    """Chia truyện thành các đoạn ≤ size ký tự, cắt ở chỗ xuống dòng (không cắt giữa câu nếu được)."""
    out, cur = [], ''
    for line in story.split('\n'):
        while len(line) > size:                            # dòng quá dài (hiếm) → cắt cứng
            if cur:
                out.append(cur); cur = ''
            out.append(line[:size]); line = line[size:]
        if cur and len(cur) + 1 + len(line) > size:
            out.append(cur); cur = line
        else:
            cur = f'{cur}\n{line}' if cur else line
    if cur.strip():
        out.append(cur)
    return out


PARTS_NOTE = ('(TRUYỆN = TOÀN BỘ {n} PHẦN tôi đã gửi ở các tin nhắn trên, ghép theo thứ tự PHẦN 1 → PHẦN {n}. '
              'Dùng HẾT cả {n} phần, không bỏ phần nào.)')


_TOO_LONG_JS = r"""() => /message you submitted was too long|gửi quá dài.{0,40}chỉnh sửa/i
    .test((document.body && document.body.innerText || '').slice(-6000))"""


class ChromeBusy(Exception):
    pass


def _port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


class Browser:
    force_new = False                     # tool bật lên khi bạn chọn "mở đoạn chat mới"
    flow_fresh = set()                    # dự án Flow đã tạo mới trong lần chạy này (tool xóa khi bắt đầu lần chạy)
    cancel = False                        # bấm "Dừng chờ" trong tool → các vòng chờ AI dừng lại

    def __init__(self, log=print):
        self.cfg = load_json('config.json')
        self.sites = load_sites()
        for name, extra in EXTRA_SELECTORS.items():      # bổ sung nút tiếng Việt, giao diện mới
            if name in self.sites:
                for k, v in extra.items():
                    cur = self.sites[name].setdefault(k, [])
                    cur += [x for x in v if x not in cur]
        self.log = log
        self.pw = None
        self.ctx = None

    def start(self):
        port = int(self.cfg.get('debug_port', 9333))
        exe = resolve_exe(self.cfg, self.log)
        if _port_open(port):
            owner = port_owner(port)
            same = owner and (os.path.normcase(os.path.normpath(owner)) == os.path.normcase(exe) or
                              os.path.normcase(os.path.normpath(owner)).startswith(os.path.normcase(os.path.dirname(exe)) + os.sep))
            if owner and not same:
                if os.path.basename(owner).lower() == 'chrome.exe':
                    self.log(f'Cổng điều khiển {port} đang do Chrome khác giữ: {owner}')
                    raise ChromeBusy(owner)              # tool hỏi đóng Chrome cũ rồi mở đúng Chrome mới
                raise RuntimeError(f'Cổng {port} đang bị chương trình khác dùng ({owner}). '
                                   f'Sửa "debug_port" trong config.json sang số khác, ví dụ 9444.')
        if not _port_open(port):
            if chrome_running(exe):
                raise ChromeBusy(exe)
            self.log(f'Mở Chrome: {exe}')
            hide = bool(self.cfg.get('an_chrome'))
            pos = ([f'--window-position={HIDE_POS[0]},{HIDE_POS[1]}', f'--window-size={HIDE_POS[2]},{HIDE_POS[3]}']
                   if hide else ['--start-maximized'])
            subprocess.Popen([exe, f'--remote-debugging-port={port}', *pos, *KEEP_AWAKE_FLAGS,
                              '--no-first-run', '--no-default-browser-check'], cwd=os.path.dirname(exe))
            if hide:
                self.log('Chrome chạy ẩn (ngoài màn hình). Bấm "Hiện Chrome" ở tab Chạy nếu cần xem.')
            for _ in range(180):
                if _port_open(port):
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError('Chrome đã mở nhưng tool không điều khiển được. Đóng hết cửa sổ Chrome này rồi bấm Chạy lại. '
                                   'Nếu đây là Chrome cài bình thường (không phải bản portable), Chrome bản mới chặn điều khiển '
                                   'hồ sơ mặc định: hãy dùng bản Chrome portable có thư mục dữ liệu riêng.')
        self.pw = sync_playwright().start()
        b = self.pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
        self.ctx = b.contexts[0] if b.contexts else b.new_context()
        self.log('Đã kết nối Chrome.')
        self.hidden = bool(self.cfg.get('an_chrome'))
        if self.hidden:                                  # ẩn: đẩy cửa sổ Chrome ra ngoài màn hình
            for pg in list(self.ctx.pages)[:1]:
                self._hide_page(pg)

    def _new_page(self):
        pg = self.ctx.new_page()
        if getattr(self, 'hidden', False):
            self._hide_page(pg)                          # tab / cửa sổ mới cũng nằm ngoài màn hình
        self._close_tool_pages(keep=(pg,))               # tab tool mở lần trước đã lấy xong dữ liệu → đóng, khỏi chất đống
        self._opened = [pg]
        return pg

    def _close_tool_pages(self, keep=()):
        """Đóng các tab DO TOOL MỞ (không đụng tab bạn tự mở). Luôn chừa ít nhất 1 tab để Chrome không tự tắt."""
        for p in list(getattr(self, '_opened', [])):
            if p in keep:
                continue
            try:
                if not p.is_closed() and len([x for x in self.ctx.pages if not x.is_closed()]) > 1:
                    p.close()
            except Exception:
                pass
        self._opened = [p for p in getattr(self, '_opened', []) if p in keep]

    def _hide_page(self, page):
        try:
            _set_window(self.ctx, page, True)
        except Exception:
            pass

    def show(self):
        """Hiện lại Chrome giữa chừng (vd trang đòi đăng nhập)."""
        for pg in list(self.ctx.pages)[-1:]:
            try:
                _set_window(self.ctx, pg, False); pg.bring_to_front()
            except Exception:
                pass

    def stop(self, keep_tabs=False):
        """Xong việc: đóng tab tool vừa dùng (đã nhận xong dữ liệu). keep_tabs=True (có lỗi) thì để nguyên tab cho bạn xem."""
        if self.pw:
            if not keep_tabs and self.ctx is not None:
                self._close_tool_pages()
            self.pw.stop()           # chỉ ngắt kết nối, Chrome vẫn mở

    # ---------- tiện ích ----------
    @staticmethod
    def _first(page, selectors, timeout=0):
        end = time.time() + timeout
        while True:
            for s in selectors:
                loc = page.locator(s)
                try:
                    if loc.count() and loc.last.is_visible():
                        return loc.last
                except Exception:
                    pass
            if time.time() >= end:
                return None
            time.sleep(0.5)

    def _replies(self, page, site):
        for s in site['reply']:
            loc = page.locator(s)
            try:
                if loc.count():
                    return loc
            except Exception:
                pass
        return None

    # Dấu hiệu "AI còn đang viết" gắn ngay trên khung trả lời (Claude: data-is-streaming="true",
    # Gemini: aria-busy="true"). Gemini bản mới KHÔNG còn nút Dừng có nhãn để nhận ra.
    _STREAMING_JS = """() => {
        const q = '[data-is-streaming="true"], [aria-busy="true"]';
        const last = [...document.querySelectorAll('model-response, [data-testid="assistant-message"], [data-message-author-role="assistant"]')].pop();
        if (last && (last.matches(q) || last.querySelector(q))) return true;
        const turn = [...document.querySelectorAll('[data-talvt-turn-state]')].pop();   // ChatGPT bản mới
        if (turn && turn.getAttribute('data-talvt-turn-state') !== 'complete') return true;
        return !!document.querySelector('[data-is-streaming="true"]');
    }"""

    def _busy(self, page, site):
        if self._first(page, site['stop']) is not None:
            return True
        try:
            return bool(page.evaluate(self._STREAMING_JS))
        except Exception:
            return False

    # ---------- gửi và chờ ----------
    @staticmethod
    def _pick_file_input(loc, files):
        """Chọn đúng ô chọn tệp: trang có thể có nhiều ô ẩn (vd ChatGPT: 'Chụp ảnh' chỉ nhận ảnh, ô khác nhận mọi tệp).
        Bỏ ô chụp ảnh (capture), bỏ ô không nhận loại tệp cần gửi; ưu tiên ô cho chọn nhiều tệp."""
        best, best_score = None, -1
        for i in range(loc.count()):
            el = loc.nth(i)
            try:
                acc = (el.get_attribute('accept') or '').strip()
                cap = el.get_attribute('capture')
                multi = el.get_attribute('multiple') is not None
            except Exception:
                continue
            try:
                if el.is_disabled():                      # vd ChatGPT miễn phí hết lượt tải tệp → mọi ô bị khóa
                    continue
            except Exception:
                pass
            if cap is not None or not all(_accepts(acc, p) for p in files):
                continue
            score = (2 if multi or len(files) == 1 else 0) + (1 if acc else 0)
            if score > best_score:
                best, best_score = el, score
        return best

    def _can_attach_txt(self, page, site, wait=5):
        """Trang có ô đính kèm tệp .txt đang dùng được không (ChatGPT miễn phí hết lượt tải tệp → không)."""
        t0 = time.time()
        while True:
            for s in site.get('file_input', ["input[type='file']"]):
                try:
                    if self._pick_file_input(page.locator(s), ['truyen.txt']) is not None:
                        return True
                except Exception:
                    pass
            if time.time() - t0 > wait:
                return False
            time.sleep(1)

    def _ask_parts(self, page, site, site_name, parts, lim, want_image, files, chat, done, is_new):
        """Không đính kèm được tệp → gửi truyện thành nhiều tin nhắn (mỗi tin ≤ giới hạn của trang),
        AI chỉ xác nhận đã nhận; tin cuối là yêu cầu chính."""
        head, story, tail = parts
        size = max(4000, (lim or 30000) - 1500)
        chunks = chunk_text(story, size)
        n = len(chunks)
        self.log(f'{site_name} không đính kèm được tệp (có thể tài khoản hết lượt tải tệp) → '
                 f'chia truyện thành {n} tin nhắn, gửi lần lượt.')
        label = head.split('\n', 1)[0] + '\n' if head.startswith('[') else ''
        for i, c in enumerate(chunks, 1):
            msg = (f'{label if i == 1 else ""}TRUYỆN — PHẦN {i}/{n}. Đây chỉ là dữ liệu: ĐỌC và GHI NHỚ, CHƯA làm gì. '
                   f'Trả lời đúng một câu: "Đã nhận phần {i}/{n}".\n<<<\n{c}\n>>>')
            self.log(f'Gửi phần {i}/{n} ({len(c)} ký tự)...')
            self._ask_on(page, site, site_name, msg, False, None, chat, None, is_new and i == 1)
        final = head + PARTS_NOTE.format(n=n) + tail
        self.log(f'Đã gửi đủ {n} phần truyện, giờ gửi yêu cầu chính ({len(final)} ký tự).')
        return self._ask_on(page, site, site_name, final, want_image, files, chat, done, False)

    def _check_attached(self, page, site_name, files, wait=30):
        """Tệp chữ (.txt) phải hiện tên trên trang (thẻ tệp cạnh ô nhập) thì mới gửi; không thấy → dừng, không gửi thiếu."""
        names = [os.path.basename(p) for p in files if not _is_image(p)]
        if not names:
            return
        t0 = time.time()
        while time.time() - t0 < wait:
            try:
                ok = page.evaluate('''ns => { const t = document.body.innerText || '';
                    const h = [...document.querySelectorAll('[title],[aria-label]')]
                        .map(e => (e.getAttribute('title') || '') + ' ' + (e.getAttribute('aria-label') || '')).join(' ');
                    return ns.every(n => t.includes(n) || h.includes(n) || t.includes(n.replace(/\\.txt$/, ''))); }''', names)
            except Exception:
                ok = False
            if ok:
                self.log(f'Tệp {", ".join(names)} đã hiện trên {site_name}.')
                return
            time.sleep(1)
        raise RuntimeError(f'{site_name} chưa nhận tệp {", ".join(names)} (không thấy tên tệp trên trang) nên tool KHÔNG gửi. '
                           'Thử chạy lại, hoặc chọn AI khác (Claude / Gemini) cho bước này.')

    def _attach(self, page, site, box, files):
        """Đính kèm ảnh: thử ô chọn file ẩn của trang trước, không được thì dán ảnh vào ô nhập."""
        files = [os.path.abspath(p) for p in files]
        for s in site.get('file_input', ["input[type='file']"]):
            loc = page.locator(s)
            try:
                el = self._pick_file_input(loc, files)
                if el is not None:
                    el.set_input_files(files)
                    self.log(f'Đã đính kèm {len(files)} tệp.')
                    return
            except Exception:
                continue
        if not all(_is_image(p) for p in files):
            raise RuntimeError('Không tìm thấy chỗ đính kèm tệp .txt trên trang. Thử chọn AI khác (Claude / Gemini).')
        for p in files:
            mime = 'image/png' if p.lower().endswith('.png') else 'image/jpeg'
            b64 = base64.b64encode(open(p, 'rb').read()).decode()
            box.evaluate('''(el, a) => {
                const bin = atob(a.b64), u = new Uint8Array(bin.length);
                for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
                const dt = new DataTransfer(); dt.items.add(new File([u], a.name, {type: a.mime}));
                el.focus();
                el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
            }''', {'b64': b64, 'name': os.path.basename(p), 'mime': mime})
        self.log(f'Đã dán {len(files)} ảnh vào ô nhập.')

    # ---------- bấm gửi cho chắc ----------
    _NEAR_JS = """([a, b]) => {
        const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
        if (!rb.width || !rb.height) return 1e9;
        const ax = ra.right, ay = ra.top + ra.height / 2, bx = rb.left + rb.width / 2, by = rb.top + rb.height / 2;
        return Math.hypot(bx - ax, by - ay);
    }"""

    def _send_button(self, page, site, box, wait=5):
        """Nút Gửi GẦN Ô NHẬP nhất. Không lấy nhầm nút "Gửi phản hồi" / nút khác có chữ Gửi nằm ở các câu trả lời cũ
        (chuyện hay gặp khi gửi tiếp vào đoạn chat cũ của truyện đã làm)."""
        end = time.time() + wait
        while True:
            best = None
            try:
                bh = box.element_handle(timeout=2000)
            except Exception:
                bh = None
            for sel in site['send']:
                loc = page.locator(sel)
                try:
                    n = loc.count()
                except Exception:
                    continue
                for i in range(min(n, 30)):
                    el = loc.nth(i)
                    try:
                        if not el.is_visible():
                            continue
                        d = page.evaluate(self._NEAR_JS, [bh, el.element_handle(timeout=1000)]) if bh else 0
                    except Exception:
                        continue
                    if d < 260 and (best is None or d < best[0]):
                        best = (d, el)
            if best or time.time() >= end:
                return best[1] if best else None
            time.sleep(0.5)

    def _box_text(self, box):
        try:
            return (box.inner_text(timeout=1500) or '').strip()
        except Exception:
            try:
                return (box.input_value(timeout=1500) or '').strip()
            except Exception:
                return ''

    @staticmethod
    def _new_start(rep, n_now, before, old_last):
        """Vị trí khung trả lời mới đầu tiên (None = chưa có gì mới).
        Ưu tiên DẤU data-at-old gắn lên khung trả lời cũ cuối cùng trước khi gửi (không so chữ: khi tool nhắc
        "gửi lại cùng nội dung", AI hay trả lời Y HỆT câu trước)."""
        if not before:
            return 0
        idx = rep.evaluate_all("els => els.findIndex(e => e.hasAttribute('data-at-old'))")
        if idx >= 0:
            return idx + 1
        # trang vẽ lại, mất dấu → tìm khung có chữ y hệt câu trả lời cũ cuối cùng
        texts = [rep.nth(i).inner_text() for i in range(n_now)]
        if n_now > before and texts[before - 1] == old_last:   # trang không bỏ khung cũ nào → vị trí cũ vẫn đúng
            return before
        for i in range(n_now - 1, -1, -1):
            if old_last and texts[i] == old_last:
                return i + 1
        if n_now > before:                               # không thấy khung cũ: dùng cách đếm như trước
            return before
        return n_now - 1 if old_last and texts and texts[-1] != old_last else None

    def _sent_ok(self, page, site, box, before):
        if len(self._box_text(box)) < 15:               # ô nhập đã trống → đã gửi
            return True
        if self._busy(page, site):
            return True
        rep = self._replies(page, site)
        try:
            return bool(rep) and rep.count() > before
        except Exception:
            return False

    def _press_send(self, page, site, box, btn, before, site_name):
        """Bấm gửi rồi KIỂM TRA đã gửi thật chưa; chưa thì thử Enter, rồi bấm lại nút gửi."""
        tries = []
        if btn is not None:
            tries.append(('nút Gửi', lambda: btn.click(timeout=5000)))
        tries.append(('phím Enter', lambda: (box.click(timeout=3000), page.keyboard.press('Enter'))))
        tries.append(('nút Gửi (tìm lại)', lambda: (self._send_button(page, site, box, wait=3) or box).click(timeout=5000)))
        for i, (name, act) in enumerate(tries):
            try:
                act()
            except Exception:
                continue
            for _ in range(16):
                time.sleep(0.5)
                if self._sent_ok(page, site, box, before):
                    if i:
                        self.log(f'Đã gửi được bằng {name}.')
                    return True
            self.log(f'Bấm {name} nhưng {site_name} chưa nhận prompt, thử cách khác...')
        self._debug_dump(page, 'debug_gui_prompt')
        if getattr(self, 'hidden', False):
            self.show()
        raise RuntimeError(f'Không gửi được prompt lên {site_name} (đã dán chữ nhưng bấm gửi không ăn). '
                           'Xem cửa sổ Chrome: có thể đoạn chat cũ quá dài / bị khóa. Tick "Lần chạy tới mở đoạn chat mới" rồi chạy lại.')

    # ---------- nhớ đoạn chat theo từng việc ----------
    def _chat_slot(self, site_name, chat):
        chats = _load_chats()
        return chats, chats.setdefault(site_name, {}).setdefault(chat, {})

    def _wait_history(self, page, site):
        """Mở lại chat cũ: chờ các tin nhắn cũ hiện xong rồi mới đếm, để không lấy nhầm trả lời cũ."""
        last_n, same = -1, 0
        for _ in range(30):
            time.sleep(1)
            rep = self._replies(page, site)
            n = rep.count() if rep else 0
            same = same + 1 if n == last_n else 0
            last_n = n
            if same >= 3 and (n > 0 or _ > 10):
                break
        return last_n

    def _try_remember(self, page, site, site_name, chat):
        """Lưu link đoạn chat mới nếu trang đã có link riêng. True = đã lưu (hoặc trang không có link để lưu)."""
        pat = site.get('chat_url')
        if not pat:
            return True
        try:
            url = page.url
        except Exception:
            return False
        if not re.search(pat, url):
            return False
        chats, slot = self._chat_slot(site_name, chat)
        slot.update(url=url.split('?')[0], turns=1)
        _save_chats(chats)
        self.log(f'Đã lưu đoạn chat "{chat}" để lần sau gửi tiếp vào đây.')
        return True

    def _remember_url(self, page, site, site_name, chat, wait=10):
        # Gemini chỉ đổi sang link riêng của đoạn chat khi BẮT ĐẦU trả lời (truyện dài có khi > 1 phút),
        # nên ở đây chỉ chờ ngắn; vòng chờ trả lời sẽ thử lưu tiếp (trước đây chờ cứng 30 giây rồi bỏ,
        # làm lần "nhắc gửi lại JSON" rơi vào đoạn chat MỚI, AI không biết đang nói gì).
        end = time.time() + wait
        while True:
            if self._try_remember(page, site, site_name, chat):
                return True
            if time.time() >= end:
                return False
            time.sleep(1)

    def ask(self, site_name, text, want_image=False, files=None, chat=None, done=None, page=None, long_file=False):
        """chat: tên việc (vd "viet_chu|Người Xa Xứ"). Có tên thì gửi tiếp vào đúng đoạn chat cũ của việc đó,
        đầy số lượt thì tự mở đoạn chat mới. Không có tên thì mở chat mới như trước.
        page: tab vừa hỏi xong → gửi tiếp NGAY TRÊN TAB ĐÓ (dùng khi nhắc AI gửi lại JSON). Không mở lại link,
        vì Gemini khi tắt "Hoạt động trên các ứng dụng Gemini" mở lại link cũ sẽ ra đoạn chat trống, AI quên hết."""
        site = self.sites[site_name]
        if site_name == 'Flow':
            return self.ask_flow(text, chat=chat, refs=files)
        try:
            reuse = page is not None and not page.is_closed()
        except Exception:
            reuse = False
        if reuse:
            self.log(f'Gửi tiếp ngay trên tab {site_name} đang mở.')
            return self._ask_on(page, site, site_name, text, want_image, files, chat, done, is_new=False, long_file=long_file)
        page = self._new_page()
        url, is_new = site['url'], True
        if chat and not Browser.force_new:
            _, slot = self._chat_slot(site_name, chat)
            kind = chat.split('|')[0]
            limit = int(self.cfg.get('chat_max_turns', {}).get(kind, CHAT_MAX_TURNS.get(kind, 5)))
            if slot.get('url') and slot.get('turns', 0) < limit:
                url, is_new = slot['url'], False
            elif slot.get('url'):
                self.log(f'Đoạn chat "{chat}" đã gửi {slot["turns"]} lần, mở đoạn chat mới cho khỏi quá dài.')
        page.goto(url, wait_until='domcontentloaded')
        box = self._first(page, site['input'], timeout=60)
        if box is None:
            raise RuntimeError(f'Không thấy ô nhập của {site_name}. Bạn đăng nhập {site_name} trong cửa sổ Chrome vừa mở, rồi bấm Chạy lại.')
        if not is_new:
            pat = site.get('chat_url')
            if pat and not re.search(pat, page.url):       # chat cũ đã bị xóa → trang tự về chat mới
                self.log('Không mở được đoạn chat cũ (có thể đã bị xóa), mở đoạn chat mới.')
                is_new = True
            else:
                self.log(f'Gửi tiếp vào đoạn chat cũ "{chat}".')
                self._wait_history(page, site)
        if chat and is_new:
            kind, _, ch = chat.partition('|')
            label = ' · '.join(x for x in (ch, CHAT_LABELS.get(kind, kind)) if x)
            text = f'[{label}]\n' + text                    # dòng đầu để tên đoạn chat dễ nhận ra
            orig = text.split('\n', 1)[1]
        else:
            orig = text
        try:
            return self._ask_on(page, site, site_name, text, want_image, files, chat, done, is_new, long_file=long_file)
        except TooLong:
            if long_file:
                raise RuntimeError(f'{site_name} vẫn báo tin nhắn quá dài dù đã đưa truyện vào tệp đính kèm. '
                                   'Thử chọn AI khác (Claude / Gemini) cho bước này.')
            self.log(f'{site_name} báo tin nhắn quá dài → mở đoạn chat mới, đưa truyện vào tệp .txt đính kèm rồi gửi lại.')
            if chat:
                chats, slot = self._chat_slot(site_name, chat)
                slot.pop('url', None); slot['turns'] = 0; _save_chats(chats)
            return self.ask(site_name, orig, want_image, files, chat, done, None, long_file=True)

    def _ask_on(self, page, site, site_name, text, want_image, files, chat, done, is_new, long_file=False):
        """Dán text vào ô nhập của tab page, bấm gửi, chờ AI trả lời xong rồi trả về (chữ hoặc ảnh, page).
        Prompt dài quá mức trang cho phép (max_chars trong sites.json) → đưa truyện vào tệp .txt đính kèm."""
        lim = int(site.get('max_chars') or 0)
        box = self._first(page, site['input'], timeout=30)
        if box is None:
            raise RuntimeError(f'Không thấy ô nhập của {site_name}. Bạn xem cửa sổ Chrome, đăng nhập {site_name} rồi bấm Chạy lại.')
        if long_file or (lim and len(text) > lim):
            parts = split_story(text)
            if parts is not None and not self._can_attach_txt(page, site):
                return self._ask_parts(page, site, site_name, parts, lim, want_image, files, chat, done, is_new)
            text, extra = split_long_prompt(text, os.path.join(HERE, '_tai_len'))
            files = list(files or []) + extra
            self.log(f'Prompt dài: gửi kèm tệp {os.path.basename(extra[0])}, khung chat còn {len(text)} ký tự.')
        rep = self._replies(page, site)
        before = rep.count() if rep else 0
        old_imgs = {x['src'] for x in self._page_imgs(page, 200)} if want_image else set()
        old_last = rep.last.inner_text() if before else ''
        if before:                                       # đánh dấu khung trả lời cũ cuối cùng, để nhận ra đúng khung MỚI
            try:
                page.evaluate("() => document.querySelectorAll('[data-at-old]').forEach(e => e.removeAttribute('data-at-old'))")
                rep.last.evaluate("e => e.setAttribute('data-at-old', '1')")
            except Exception:
                pass
        box.click()
        if files:
            self._attach(page, site, box, files)
            time.sleep(int(self.cfg.get('wait_upload_seconds', 6)))     # chờ ảnh tải lên xong
            self._check_attached(page, site_name, files)
            box = self._first(page, site['input'], timeout=10) or box
            box.click()
        page.keyboard.insert_text(text)
        time.sleep(1.5)
        btn = self._send_button(page, site, box, wait=5)
        if files and btn is not None:                    # nút gửi bị khóa trong lúc ảnh còn đang tải lên
            for _ in range(40):
                try:
                    if btn.is_enabled():
                        break
                except Exception:
                    pass
                time.sleep(1)
        self._press_send(page, site, box, btn, before, site_name)
        self.log(f'Đã gửi tới {site_name}, đang chờ trả lời...')
        need_url = False                                  # đoạn chat mới mà chưa lưu được link → thử tiếp trong lúc chờ
        if chat:
            if is_new:
                need_url = not self._remember_url(page, site, site_name, chat)
            else:
                chats, slot = self._chat_slot(site_name, chat)
                slot['turns'] = slot.get('turns', 0) + 1
                _save_chats(chats)

        limit = self.cfg['wait_image_seconds' if want_image else 'wait_text_seconds']
        if want_image:
            src = self._wait_new_image(page, site, old_imgs, limit)
            if need_url:
                self._remember_url(page, site, site_name, chat, wait=5)
            return self._grab_image(page, src), page
        end = time.time() + limit
        last, stable, art_last = '', 0, None
        old_art = self._art_texts(page) if done else []   # khung artifact / code cũ trên trang, để không đọc nhầm
        while time.time() < end:
            time.sleep(2)
            _check_cancel()
            try:
                too_long = page.evaluate(_TOO_LONG_JS)
            except Exception:
                too_long = False
            if too_long:
                raise TooLong(f'{site_name} báo tin nhắn quá dài, cần gửi truyện bằng tệp đính kèm.')
            if need_url and self._try_remember(page, site, site_name, chat):
                need_url = False
            rep = self._replies(page, site)
            if not rep:
                continue
            # Khung trả lời MỚI = các khung nằm SAU khung cũ đã đánh dấu. KHÔNG dựa vào số khung tăng lên:
            # đoạn chat dài, Claude chỉ vẽ vài câu trả lời gần nhất → có trả lời mới thì 1 câu cũ bị bỏ khỏi trang,
            # tổng số khung giữ nguyên → đếm số thì tool chờ mãi dù AI đã trả lời xong.
            try:
                n_now = rep.count()
                start = self._new_start(rep, n_now, before, old_last)
                if start is None or n_now <= start:
                    continue
                if n_now - start > 1:                     # câu trả lời bị tách nhiều khối → gộp hết phần mới
                    cur = '\n'.join(rep.nth(i).inner_text() for i in range(start, n_now))
                else:
                    cur = rep.last.inner_text()
            except Exception:
                continue
            busy = self._busy(page, site)
            if done and cur.strip() and cur == last:
                try:
                    if done(cur):                         # đã đọc được đủ JSON và chữ ngừng chạy → xong
                        break
                except Exception:
                    pass
                # AI (nhất là Claude) hay đưa JSON dài vào khung ARTIFACT bên phải chứ không để trong khung chat
                alt = self._from_artifact(page, cur, done, old_art, sent=text)
                if alt:
                    self.log('Đã đọc JSON trong khung artifact / khối code của AI.')
                    last = alt
                    break
                art_now = len(''.join(self._art_texts(page)))
                if art_now != art_last:                    # artifact còn đang chạy chữ → chưa coi là xong
                    art_last = art_now
                    stable = 0
                    last = cur
                    continue
            if cur == last and cur.strip():
                stable += 1
                # AI còn báo đang viết (vd Claude đang chạy lệnh / đọc tệp, Gemini đang nghĩ) thì chờ tới ~90 giây chữ đứng yên
                if (not busy and stable >= 3) or stable >= 45:
                    if done:
                        alt = self._from_artifact(page, cur, done, old_art, copy=True, sent=text)
                        if alt:
                            self.log('Đã lấy JSON từ artifact bằng nút Sao chép.')
                            last = alt
                    break
            else:
                stable = 0
            last = cur
        else:
            if last.strip():
                self.log('Hết giờ chờ, lấy câu trả lời hiện có.')
                return last, page
            raise TimeoutError(f'{site_name} trả lời quá lâu. Bạn xem cửa sổ Chrome, có thể cần bấm Tiếp tục hoặc đăng nhập lại.')
        if need_url and not self._remember_url(page, site, site_name, chat, wait=5):
            self.log(f'Chú ý: chưa lưu được link đoạn chat {site_name} (link hiện tại: {page.url}).')
        if not want_image:
            return last, page
        return self._grab_image(page, rep.last), page


    # ---------- Canva: đọc bố cục chữ của 1 thiết kế ----------
    _CANVA_JS = r"""() => {
        const page = [...document.querySelectorAll('div[style*="transform: scale("]')]
            .find(d => /width:\s*[\d.]+px;\s*height:\s*[\d.]+px/.test(d.getAttribute('style') || '') && d.querySelector('div[role="presentation"] p'));
        if (!page) return null;
        const m = (page.getAttribute('style') || '').match(/width:\s*([\d.]+)px;\s*height:\s*([\d.]+)px/);
        const DW = +m[1], DH = +m[2], P = page.getBoundingClientRect();
        const box = r => ({x: (r.left - P.left) / P.width * 1280, y: (r.top - P.top) / P.height * 720,
                           w: r.width / P.width * 1280, h: r.height / P.height * 720});
        const ok = c => c && c !== 'none' && c !== 'transparent' && !/rgba\([^)]*,\s*0\)$/.test(c);
        const els = [...page.querySelectorAll('div[role="presentation"]')].filter(e => !e.parentElement.closest('div[role="presentation"]'));
        const texts = [], shapes = [];
        for (const e of els) {
            const op = +getComputedStyle(e).opacity;
            const fills = [...e.querySelectorAll('svg [fill], svg path, svg rect, svg ellipse')]
                .map(s => s.getAttribute('fill') || getComputedStyle(s).fill)
                .concat([...e.querySelectorAll('div')].map(x => getComputedStyle(x).backgroundColor)).filter(ok);
            const rnd = !!e.querySelector('svg rect[rx]:not([rx="0"])');
            const ps = [...e.querySelectorAll('p')].filter(p => (p.innerText || '').trim());
            if (!ps.length) {
                if (!e.querySelector('img, video') && fills.length) shapes.push(Object.assign(box(e.getBoundingClientRect()), {fill: fills[0], round: rnd, op}));
                continue;
            }
            const er = box(e.getBoundingClientRect());
            for (const p of ps) {
                const sp = p.querySelector('span') || p, cs = getComputedStyle(sp), pcs = getComputedStyle(p);
                // cỡ chữ thật trên màn hình = cỡ CSS × độ thu phóng của khối (Canva lồng nhiều lớp scale) → quy về khung 1280
                const pr = p.getBoundingClientRect(), k = p.offsetWidth ? pr.width / p.offsetWidth : 1;
                const fpx = parseFloat(cs.fontSize) * k / P.width * 1280;
                texts.push(Object.assign(box(pr), {
                    text: p.innerText.trim(), size: fpx, color: cs.color, weight: +cs.fontWeight || 400,
                    italic: cs.fontStyle === 'italic', caps: pcs.textTransform === 'uppercase' || cs.textTransform === 'uppercase',
                    align: pcs.textAlign, stroke: cs.webkitTextStrokeWidth && parseFloat(cs.webkitTextStrokeWidth) > 0 ? cs.webkitTextStrokeColor : '',
                    shadow: cs.textShadow !== 'none' ? cs.textShadow : '', own_fill: fills[0] || '', own_round: rnd, el: er, op}));
            }
        }
        return {dw: DW, dh: DH, texts, shapes, title: document.title};
    }"""

    def read_canva(self, url):
        """Mở thiết kế Canva (tài khoản Canva đã đăng nhập trong Chrome của tool), đọc vị trí / cỡ / màu từng dòng chữ
        và các khối màu nằm dưới chữ. Trả về (dữ liệu, ảnh chụp trang thiết kế dạng bytes)."""
        did = (re.search(r'/design/([\w-]+)', url or '') or [None, None])[1]
        page = next((p for p in self.ctx.pages if did and did in p.url), None)
        if page is None:
            page = self._new_page()
            page.goto(url, wait_until='domcontentloaded')
        page.bring_to_front()
        data, end = None, time.time() + 90
        while time.time() < end:
            _check_cancel()
            try:
                data = page.evaluate(self._CANVA_JS)
            except Exception:
                data = None
            if data and data.get('texts'):
                break
            if 'login' in page.url or 'signup' in page.url:
                raise RuntimeError('Canva đòi đăng nhập. Bạn đăng nhập Canva trong cửa sổ Chrome của tool rồi bấm lại.')
            time.sleep(2)
        if not data or not data.get('texts'):
            raise RuntimeError('Không đọc được chữ trong thiết kế Canva. Mở đúng link thiết kế (…/design/…/edit) và chờ trang hiện xong.')
        shot = None
        try:                                             # ảnh chụp trang thiết kế → làm "ảnh mẫu" để so (Hiện mờ ảnh mẫu)
            loc = page.locator('div[style*="transform: scale("]').filter(has=page.locator('div[role="presentation"] p')).first
            # ẩn tạm mọi thứ ngoài trang thiết kế (khung chọn, thanh "Hỏi Canva"...) để ảnh chụp sạch
            loc.evaluate("e => { document.body.style.visibility = 'hidden'; e.style.visibility = 'visible'; }")
            time.sleep(0.4)
            try:
                shot = loc.screenshot()
            finally:
                loc.evaluate("e => { document.body.style.visibility = ''; e.style.visibility = ''; }")
        except Exception:
            pass
        self.log(f'Canva: đọc được {len(data["texts"])} dòng chữ, {len(data["shapes"])} khối màu (khung {int(data["dw"])}×{int(data["dh"])}).')
        return data, shot

    # ---------- Google Flow (flow.google.com) ----------
    _FLOW_TILES_JS = """() => [...document.querySelectorAll('flow-image-tile img, flow-grid-tile-container img')]
        .filter(i => i.complete && i.naturalWidth >= 500)
        .map(i => ({src: i.currentSrc || i.src, key: (i.currentSrc || i.src).split('?')[0], w: i.naturalWidth, h: i.naturalHeight}))"""
    _FLOW_STATE_JS = """() => {
        const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const loading = [...document.querySelectorAll('.loading-percentage')].filter(vis).length;
        const errs = [...document.querySelectorAll('flow-grid-tile-container, flow-tile-container')]
            .filter(t => !t.querySelector('img'))
            .map(t => (t.innerText || '').trim()).filter(x => x && !/^\\d+%$/.test(x));
        const chip = document.querySelector("button.settings-trigger-button, button[aria-label*='cài đặt']");
        return {loading, errs, chip: chip ? chip.innerText : ''};
    }"""

    # Tải ảnh Flow chất lượng cao nhất tài khoản cho phép (4K → 2K → 1K) qua menu "Tải xuống" của Flow.
    # Tool bắt file ngay trong trang nên không lưu thêm vào thư mục Downloads.
    _FLOW_HQ_JS = r"""async ({key, wait}) => {
        const sleep = ms => new Promise(r => setTimeout(r, ms));
        if (!window.__atHooked) {
            const oc = URL.createObjectURL;
            URL.createObjectURL = function (o) {
                const u = oc.call(URL, o);
                if (window.__atWant && o instanceof Blob && /^image\//.test(o.type)) window.__atBlobs.push(o);
                return u;
            };
            const ac = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function () {
                if (window.__atWant && this.download && /\.(jpe?g|png|webp)$/i.test(this.download)) { window.__atName = this.download; window.__atHref = this.href; return; }
                return ac.call(this);
            };
            window.__atHooked = 1;
        }
        const tile = [...document.querySelectorAll('flow-grid-tile-container')]
            .find(t => [...t.querySelectorAll('img')].some(i => (i.currentSrc || i.src).split('?')[0] === key));
        if (!tile) return {err: 'không thấy ô ảnh'};
        const more = tile.querySelector("button[aria-label='Tuỳ chọn khác'], button[aria-label='Tùy chọn khác'], button[aria-label*='More']");
        if (!more) return {err: 'không thấy nút Tuỳ chọn khác'};
        more.click(); await sleep(900);
        const items = () => [...document.querySelectorAll('.cdk-overlay-container [role=menuitem]')];
        const dl = items().find(b => /Tải xuống|Download/i.test(b.innerText));
        if (!dl) return {err: 'không thấy mục Tải xuống'};
        dl.click(); await sleep(900);
        const ok = b => !b.classList.contains('mat-mdc-menu-item-disabled') && b.getAttribute('aria-disabled') !== 'true' && !b.disabled;
        const opts = items().filter(b => /^\s*[124]K/.test(b.innerText));
        const best = ['4K', '2K', '1K'].map(k => opts.find(b => b.innerText.trim().startsWith(k) && ok(b))).find(Boolean);
        if (!best) return {err: 'không có mục 1K/2K/4K'};
        const label = best.innerText.trim().slice(0, 2);
        if (label === '1K') { document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); return {label, only1k: true}; }
        window.__atBlobs = []; window.__atName = ''; window.__atHref = ''; window.__atWant = true;
        best.click();
        const t0 = Date.now();
        while (!window.__atBlobs.length && !window.__atHref && Date.now() - t0 < wait * 1000) await sleep(1000);
        window.__atWant = false;
        let blob = window.__atBlobs[0];
        if (!blob && window.__atHref) { await sleep(500); blob = window.__atBlobs[0] || await (await fetch(window.__atHref)).blob(); }
        if (!blob) return {err: 'Flow tăng độ phân giải quá lâu', label};
        const b64 = await new Promise(r => { const f = new FileReader(); f.onload = () => r(f.result.split(',')[1]); f.readAsDataURL(blob); });
        return {label, b64, name: window.__atName, size: blob.size};
    }"""

    def _flow_best(self, page, x):
        """Ảnh chất lượng cao nhất cho 1 ô; lỗi thì lấy ảnh gốc 1K đang hiện trên trang.
        self._flow_1k = True (ảnh nền thumbnail 1280×720): lấy luôn bản 1K, khỏi chờ Flow tăng độ phân giải."""
        if not getattr(self, '_flow_1k', False) and str(self.cfg.get('flow_chat_luong', 'cao_nhat')).upper() != '1K':
            try:
                r = page.evaluate(self._FLOW_HQ_JS, {'key': x['key'], 'wait': int(self.cfg.get('flow_wait_upscale_seconds', 120))})
                if r and r.get('only1k'):
                    self.log('Tài khoản chỉ có bản 1K, lấy ảnh gốc.')
                elif r and r.get('b64'):
                    data = base64.b64decode(r['b64'])
                    if self._is_image(data):
                        self.log(f"Đã tải bản {r['label']} ({len(data) // 1024} KB) từ Flow.")
                        return data
                if not (r or {}).get('only1k'):
                    self.log(f"Không tải được bản cao nhất ({(r or {}).get('err', '?')}), dùng ảnh gốc 1K.")
            except Exception as e:
                self.log(f'Không tải được bản cao nhất ({str(e)[:80]}), dùng ảnh gốc 1K.')
            try:
                page.keyboard.press('Escape'); page.keyboard.press('Escape')
            except Exception:
                pass
        return self._grab_image(page, x['src'])

    _FLOW_SET_JS = r"""async ({model, n}) => {
        const sleep = ms => new Promise(r => setTimeout(r, ms));
        const trig = document.querySelector('button.settings-trigger-button');
        if (!trig) return {err: 'không thấy nút cài đặt cạnh ô nhập'};
        const isOpen = () => !!document.querySelector('.cdk-overlay-container button[role=radio]');
        if (!isOpen()) { trig.click(); await sleep(900); }
        if (!isOpen()) return {err: 'không mở được bảng cài đặt'};
        const norm = s => (s || '').replace(/\s+/g, ' ').trim();
        const pick = (...names) => {
            const b = [...document.querySelectorAll('.cdk-overlay-container button[role=radio]')]
                .find(b => names.some(t => norm(b.innerText).endsWith(t)));
            if (!b) return 'không có';
            if (b.getAttribute('aria-checked') !== 'true') { b.click(); return 'đã chọn'; }
            return 'sẵn';
        };
        const r = {};
        r.loai = pick('Hình ảnh', 'Image'); await sleep(500);
        r.khung = pick('16:9'); await sleep(350);
        r.so_anh = pick('x' + n); await sleep(350);
        const mb = document.querySelector("button[aria-label='Chọn nhóm mô hình'], .cdk-overlay-container button[aria-label*='mô hình'], .cdk-overlay-container button[aria-label*='model']");
        if (mb && model && !norm(mb.innerText).includes(model)) {
            mb.click(); await sleep(900);
            const items = [...document.querySelectorAll('.cdk-overlay-container [role=menuitem], .cdk-overlay-container [role=option]')];
            const it = items.find(e => norm(e.innerText).includes(model));
            if (it) { it.click(); r.mo_hinh = 'đã chọn'; } else { r.mo_hinh = 'không có: ' + items.map(e => norm(e.innerText)).join(' / '); }
            await sleep(700);
        } else r.mo_hinh = mb ? 'sẵn' : 'không thấy ô chọn';
        if (isOpen()) { trig.click(); await sleep(600); }
        r.chip = norm(trig.innerText);
        return r;
    }"""

    def _flow_settings(self, page, n=None):
        """Đặt Flow: Hình ảnh · 16:9 · mô hình (mặc định Nano Banana 2.1) · số ảnh (mặc định 4; n: số ảnh riêng lần này)."""
        model = str(self.cfg.get('flow_model', 'Nano Banana 2.1')).strip()
        n = int(n or self.cfg.get('flow_so_anh', 4) or 4)
        n = max(1, min(4, n))
        try:
            r = page.evaluate(self._FLOW_SET_JS, {'model': model, 'n': n}) or {}
        except Exception as e:
            self.log(f'Không chỉnh được cài đặt Flow ({str(e)[:60]}), dùng cài đặt đang có.'); return
        if r.get('err'):
            self.log(f"Không chỉnh được cài đặt Flow ({r['err']}), dùng cài đặt đang có."); return
        chip = r.get('chip', '')
        ok = model in chip and f'x{n}' in chip and '16_9' in chip
        self.log(f"Flow: {model} · 16:9 · {n} ảnh" + ('' if ok else f" (Flow đang ghi: {chip}; mô hình: {r.get('mo_hinh')})"))

    def _flow_page(self, chat):
        """Mở dự án Flow đã lưu cho việc này (mỗi kênh 1 dự án), chưa có thì tạo dự án mới."""
        site = self.sites['Flow']
        page = self._new_page()
        url = None
        # "Mở đoạn chat mới": chỉ tạo dự án Flow mới 1 LẦN mỗi lần chạy. Các lần gọi sau trong cùng lần chạy
        # (vẽ nhân vật 1, 2, bối cảnh, rồi ghép) dùng chung dự án vừa tạo, không mỗi thứ một dự án.
        if chat and (not Browser.force_new or chat in Browser.flow_fresh):
            _, slot = self._chat_slot('Flow', chat)
            url = slot.get('url')
        if url:
            page.goto(url, wait_until='domcontentloaded')
            if self._first(page, site['input'], timeout=40) is not None and re.search(site['chat_url'], page.url):
                self.log('Mở lại dự án Flow của kênh này.')
                return page
            self.log('Không mở được dự án Flow cũ, tạo dự án mới.')
        page.goto(site['url'], wait_until='domcontentloaded')
        if self._first(page, site['input'], timeout=8) is None:
            btn = self._first(page, ["button:has-text('Dự án mới')", "button:has-text('New project')",
                                     "[role='button']:has-text('Dự án mới')", "text=Dự án mới", "text=New project"], timeout=40)
            if btn is None:
                raise RuntimeError('Không thấy nút "Dự án mới" trên Flow. Bạn đăng nhập flow.google.com trong Chrome rồi chạy lại.')
            btn.click()
        if self._first(page, site['input'], timeout=60) is None:
            raise RuntimeError('Không thấy ô nhập câu lệnh của Flow. Bạn mở flow.google.com trong Chrome xem đã đăng nhập chưa.')
        if chat:
            for _ in range(20):
                if re.search(site['chat_url'], page.url):
                    chats, slot = self._chat_slot('Flow', chat)
                    slot.update(url=page.url.split('?')[0], turns=0)
                    _save_chats(chats)
                    Browser.flow_fresh.add(chat)
                    self.log('Đã lưu dự án Flow để lần sau tạo tiếp trong dự án này.')
                    break
                time.sleep(1)
        return page

    _FLOW_ADD_BTN = "button[aria-label='Thêm thành phần vào ô nhập câu lệnh'], button[aria-label*='ingredient'], button[aria-label*='Add to prompt']"
    _FLOW_CHIPS = '.prompt-ingredient-bar flow-ingredient-chip'

    def _flow_clear_refs(self, page):
        """Bỏ các ảnh tham chiếu còn sót trong ô nhập (lần trước) để không lẫn vào ảnh mới."""
        try:
            if page.locator(self._FLOW_CHIPS).count():
                page.locator("button[aria-label='Xoá câu lệnh'], button[aria-label*='Clear prompt']").first.click()
                time.sleep(1.2)
        except Exception:
            pass

    def _flow_add_ref(self, page, path):
        """Tải 1 ảnh lên Flow rồi gắn vào ô nhập làm ảnh tham chiếu (thành phần)."""
        name = os.path.basename(path)
        before = page.locator(self._FLOW_CHIPS).count()
        ov = '.cdk-overlay-container'
        up_btn = page.locator(f"{ov} button:has-text('Tải nội dung'), {ov} button:has-text('Upload')").first
        # Bảng thành phần: dự án chưa có thành phần nào thì KHÔNG có danh sách (listbox), chỉ có chữ
        # "Không tìm thấy thành phần nào" + nút "Tải nội dung nghe nhìn lên" → chờ nút tải lên, không chờ danh sách.
        if not up_btn.count():
            page.locator(self._FLOW_ADD_BTN).first.click()
            try:
                up_btn.wait_for(timeout=20000)
            except Exception:
                raise RuntimeError('Bấm nút "+" cạnh ô nhập Flow nhưng không thấy bảng thành phần (nút "Tải nội dung nghe nhìn lên"). '
                                   'Có thể Flow đổi giao diện; bạn mở Flow xem bấm "+" có hiện bảng không.')
            time.sleep(1)
        with page.expect_file_chooser(timeout=20000) as fc:
            up_btn.click()
        fc.value.set_files(path)
        opt = page.locator(f'{ov} [role=option]').filter(has_text=name).first
        end = time.time() + 120
        while time.time() < end:                                 # chờ tải lên xong (hết chữ "Đang tải lên")
            _check_cancel()
            time.sleep(1.5)
            try:
                if opt.count() and not re.search(r'Đang tải|Uploading', opt.inner_text()):
                    break
            except Exception:
                pass
        else:
            raise RuntimeError(f'Flow tải ảnh {name} lên quá lâu.')
        opt.click()
        # Flow mới: bấm vào ảnh là gắn NGAY vào ô nhập và bảng tự đóng.
        # Flow cũ: bấm ảnh chỉ để chọn, phải bấm thêm nút "Thêm vào câu lệnh".
        add_btn = page.locator(f"{ov} button:has-text('Thêm vào câu lệnh'), {ov} button:has-text('Add to prompt')").first
        clicked = False
        for _ in range(30):
            time.sleep(0.7)
            if page.locator(self._FLOW_CHIPS).count() > before:
                return
            if not clicked and _ >= 2:
                try:
                    if add_btn.count() and add_btn.is_visible():
                        add_btn.click(); clicked = True
                except Exception:
                    pass
        raise RuntimeError(f'Không gắn được ảnh {name} vào ô nhập Flow.')

    def ask_flow(self, text, chat=None, refs=None, n=None, best=True):
        self._flow_1k = not best
        try:
            return self._ask_flow(text, chat, refs, n)
        finally:
            self._flow_1k = False

    def _ask_flow(self, text, chat=None, refs=None, n=None):
        """Gửi câu lệnh vào Flow, chờ ảnh xong, trả về (ảnh đầu, page). Mọi phương án lưu ở self.flow_variants.
        refs: các file ảnh gắn kèm làm ảnh tham chiếu (theo thứ tự ảnh 1, 2, 3...). n: số ảnh lần này."""
        site = self.sites['Flow']
        page = self._flow_page(chat)
        time.sleep(3)                                            # chờ lưới ảnh cũ hiện ra
        self._flow_settings(page, n)
        self._flow_clear_refs(page)
        for k, f in enumerate(refs or [], 1):
            self.log(f'Gắn ảnh tham chiếu {k}/{len(refs)} vào Flow: {os.path.basename(f)}')
            self._flow_add_ref(page, f)
        st = page.evaluate(self._FLOW_STATE_JS)
        if st.get('chip') and '16_9' not in st['chip'] and '16:9' not in st['chip']:
            self.log('Chú ý: khung ảnh Flow đang không phải 16:9. Bấm nút "Nano Banana…" cạnh ô nhập trong Flow, chọn 16:9.')
        if refs:
            time.sleep(3)                                        # ảnh vừa tải lên cũng hiện trong lưới → không tính là ảnh mới
        old = {x['key'] for x in page.evaluate(self._FLOW_TILES_JS)}
        if refs:
            old |= set(page.evaluate("""() => [...document.querySelectorAll('.prompt-ingredient-bar img')]
                .map(i => (i.currentSrc || i.src).split('?')[0])"""))
        old_errs = len(st.get('errs') or [])
        box = self._first(page, site['input'], timeout=20)
        box.click()
        page.keyboard.press('Control+A'); page.keyboard.press('Delete')
        one_line = re.sub(r'\s*\n\s*', ' ', text.strip())        # Enter trong ô Flow là gửi luôn → gộp 1 dòng
        page.keyboard.insert_text(one_line)
        time.sleep(1.5)
        btn = self._send_button(page, site, box, wait=5)
        self._press_send(page, site, box, btn, 0, 'Flow')
        self.log('Đã gửi tới Flow, đang chờ ảnh...')
        end = time.time() + int(self.cfg.get('wait_image_seconds', 240))
        seen, same, tick, started = None, 0, 0, False
        while time.time() < end:
            time.sleep(2); tick += 1
            _check_cancel()
            try:
                st = page.evaluate(self._FLOW_STATE_JS)
                new = [x for x in page.evaluate(self._FLOW_TILES_JS) if x['key'] not in old]
            except Exception:
                continue
            started = started or st['loading'] > 0 or bool(new)
            if not new and len(st['errs']) > old_errs and st['loading'] == 0:
                msg = st['errs'][0][:160]
                raise RuntimeError(f'Flow không tạo được ảnh: "{msg}". Sửa prompt (tab Ảnh · Ghép) rồi tạo lại.')
            if new and st['loading'] == 0:
                keys = tuple(x['key'] for x in new)
                same = same + 1 if keys == seen else 0
                seen = keys
                if same >= 1:
                    break
            elif tick % 10 == 0:
                self.log(f'Vẫn chờ Flow vẽ ảnh... ({tick * 2} giây)')
            if tick == 15 and not started:
                self.log('Flow chưa bắt đầu vẽ. Kiểm tra cửa sổ Chrome (có thể hết lượt tạo hoặc cần bấm đồng ý).')
        else:
            if not seen:
                self._debug_dump(page, 'debug_tao_anh')
                raise TimeoutError('Hết giờ chờ mà Flow chưa trả ảnh. Tool đã lưu debug_tao_anh.png trong thư mục tool.')
        self.log(f'Flow đã vẽ xong {len(new)} ảnh {new[0]["w"]}×{new[0]["h"]}.')
        if chat:
            chats, slot = self._chat_slot('Flow', chat)
            slot['turns'] = slot.get('turns', 0) + 1
            _save_chats(chats)
        self.flow_variants = []
        for i, x in enumerate(new, 1):
            if len(new) > 1:
                self.log(f'Tải ảnh {i}/{len(new)}' + (' (bản gốc).' if self._flow_1k else ' bản chất lượng cao nhất (Flow tăng độ phân giải ~15 giây)...'))
            try:
                self.flow_variants.append(self._flow_best(page, x))
            except Exception as e:
                self.log(f'Không tải được 1 phương án ảnh: {str(e)[:80]}')
        if not self.flow_variants:
            raise RuntimeError('Flow đã vẽ nhưng tool không tải được ảnh về.')
        return self.flow_variants[0], page

    # ---------- đọc chữ trong khung artifact / khối code ----------
    _ART_JS = r"""() => {
        const out = [];
        const sel = 'pre, code, .cm-content, [class*="artifact"], [data-testid*="artifact"], [class*="code-block"]';
        for (const e of document.querySelectorAll(sel)) {
            const t = e.innerText || e.textContent || '';
            if (t.length > 40 && t.includes('{')) out.push(t);
        }
        return out;
    }"""

    def _art_texts(self, page):
        out = []
        try:
            out += page.evaluate(self._ART_JS) or []
        except Exception:
            pass
        for fr in page.frames[1:]:                       # artifact có thể nằm trong khung (iframe)
            try:
                t = fr.evaluate("() => document.body ? document.body.innerText : ''") or ''
                if len(t) > 40 and '{' in t:
                    out.append(t)
            except Exception:
                pass
        return out

    @staticmethod
    def _is_mine(t, sent):
        """Chữ này nằm trong chính prompt tool vừa gửi? (prompt có sẵn khung JSON mẫu → không được lấy nhầm làm câu trả lời)"""
        if not sent or not t:
            return False
        a, s = ' '.join(t.split()), ' '.join(sent.split())
        return len(a) > 20 and (a[:300] in s or a[-300:] in s)

    def _from_artifact(self, page, cur, done, old=(), copy=False, sent=''):
        """Tìm JSON đủ khóa trong artifact / khối code MỚI (đọc từ dưới lên). copy=True: thử bấm nút Sao chép."""
        old = set(old or [])
        for t in reversed(self._art_texts(page)):
            if t in old or self._is_mine(t, sent):
                continue
            try:
                if done(t):
                    return t
                if done(cur + '\n' + t):
                    return cur + '\n' + t
            except Exception:
                pass
        if not copy:
            return None
        try:
            origin = re.match(r'https?://[^/]+', page.url).group(0)
            self.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=origin)
            btns = page.locator("button[aria-label*='Copy'], button[aria-label*='Sao chép'], "
                                "button:has-text('Copy'), button:has-text('Sao chép')")
            n = btns.count()
            for i in range(n - 1, max(-1, n - 6), -1):     # các nút Sao chép gần cuối trang trước
                b = btns.nth(i)
                try:
                    if not b.is_visible():
                        continue
                    b.click(timeout=3000)
                    time.sleep(0.8)
                    t = page.evaluate('() => navigator.clipboard.readText()') or ''
                    if self._is_mine(t, sent):            # nút Sao chép của tin nhắn mình gửi, không phải của AI
                        continue
                    if t and done(t):
                        return t
                except Exception:
                    continue
        except Exception:
            pass
        return None

    # ---------- ảnh ----------
    def _page_imgs(self, page, min_w=400):
        try:
            return page.evaluate(_DEEP_IMGS_JS, min_w) or []
        except Exception:
            return []

    def _wait_new_image(self, page, site, old_imgs, limit):
        """Chờ tới khi trên trang xuất hiện ảnh lớn MỚI (không có trước lúc gửi) và đã tải xong."""
        end, seen, same, tick = time.time() + limit, None, 0, 0
        while time.time() < end:
            time.sleep(2)
            _check_cancel()
            tick += 1
            new = [x for x in self._page_imgs(page, 400) if x['src'] not in old_imgs]
            if new:
                shown = [x for x in new if x['shown'] > 0]
                best = (shown or new)[-1]                         # ảnh mới nằm dưới cùng = ảnh vừa tạo
                same = same + 1 if best['src'] == seen else 0
                seen = best['src']
                if same >= 1 and (not self._busy(page, site) or same >= 3):
                    self.log(f"Thấy ảnh mới {best['w']}×{best['h']}.")
                    return seen
            elif tick % 10 == 0:
                self.log(f'Vẫn chờ ảnh... ({tick * 2} giây)')
        if seen:
            return seen
        self._debug_dump(page, 'debug_tao_anh')
        raise TimeoutError('Hết giờ chờ mà chưa thấy ảnh mới trên trang. Tool đã lưu debug_tao_anh.png '
                           'trong thư mục tool, gửi file đó để kiểm tra.')

    def _debug_dump(self, page, name):
        try:
            page.screenshot(path=os.path.join(HERE, name + '.png'), full_page=False)
            info = self._page_imgs(page, 50)
            with open(os.path.join(HERE, name + '.txt'), 'w', encoding='utf-8') as f:
                f.write(page.url + '\n' + json.dumps(info, ensure_ascii=False, indent=1))
        except Exception:
            pass

    def grab_existing_image(self, site_name='Gemini', chat=None):
        """Lấy ảnh mới nhất AI đã tạo: ưu tiên tab đang mở trên trang AI đó, không có thì mở lại đoạn chat đã lưu."""
        site = self.sites[site_name]
        host = re.match(r'https?://[^/]+', site['url']).group(0)
        for page in reversed([p for p in self.ctx.pages if p.url.startswith(host)]):
            imgs = self._page_imgs(page, 400)
            if imgs:
                self.log(f'Lấy ảnh từ tab {site_name} đang mở.')
                return self._grab_image(page, imgs[-1]['src'])      # ảnh nằm dưới cùng = mới nhất
        chats = _load_chats().get(site_name, {})
        url = (chats.get(chat) or {}).get('url') if chat else None
        url = url or next((v.get('url') for k, v in reversed(list(chats.items())) if k.startswith('tao_anh') and v.get('url')), None)
        if not url:
            raise RuntimeError(f'Không thấy ảnh nào trên {site_name}. Mở đoạn chat có ảnh trong Chrome rồi chạy lại.')
        page = self._new_page()
        page.goto(url, wait_until='domcontentloaded')
        self.log(f'Mở lại đoạn chat tạo ảnh đã lưu trên {site_name}...')
        for _ in range(20):
            time.sleep(2)
            imgs = self._page_imgs(page, 400)
            if imgs:
                return self._grab_image(page, imgs[-1]['src'])
        raise RuntimeError(f'Đoạn chat trên {site_name} chưa có ảnh nào.')

    @staticmethod
    def _is_image(data):
        return bool(data) and len(data) > 10000 and (data[:3] == b'\xff\xd8\xff' or data[:8] == b'\x89PNG\r\n\x1a\n'
                                                     or data[:4] == b'RIFF')

    def _grab_image(self, page, src):
        """Lấy ảnh theo thứ tự: tải bằng cookie Chrome (ảnh gốc) → nút Tải xuống của trang
        → đọc ngay trong trang → chụp lại ảnh đang hiển thị."""
        urls = []
        m = re.match(r'(https://[^?#]*googleusercontent\.com/[^=?#]+)=', src)
        if m:
            urls.append(m.group(1) + '=s0')                  # Gemini: bản gốc đủ kích thước
        urls.append(src)
        for u in urls:
            if u.startswith('data:'):
                try:
                    data = base64.b64decode(u.split(',', 1)[1])
                    if self._is_image(data):
                        return data
                except Exception:
                    pass
            elif u.startswith('http'):
                try:
                    r = self.ctx.request.get(u, timeout=60000, headers={'Referer': page.url})
                    if r.ok and self._is_image(r.body()):
                        self.log('Đã tải ảnh gốc.')
                        return r.body()
                except Exception:
                    pass
        data = self._from_chrome_cache(page, src)
        if data:
            return data
        data = self._download_button(page, src)
        if data:
            return data
        try:
            data = page.evaluate("""async (s) => {
                const e = (""" + _FIND_IMG_JS + """)(s);
                try { const r = await fetch(s); const b = await r.blob();
                      return await new Promise(ok => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.readAsDataURL(b); }); }
                catch (err) {}
                try { const c = document.createElement('canvas'); c.width = e.naturalWidth; c.height = e.naturalHeight;
                      c.getContext('2d').drawImage(e, 0, 0); return c.toDataURL('image/png'); }
                catch (err) { return null; } }""", src)
            if data and ',' in data:
                raw = base64.b64decode(data.split(',', 1)[1])
                if self._is_image(raw):
                    self.log('Đã đọc ảnh ngay trong trang.')
                    return raw
        except Exception:
            pass
        try:
            h = page.evaluate_handle(_FIND_IMG_JS, src).as_element()
            if h:
                h.scroll_into_view_if_needed()
                self.log('Không tải được ảnh gốc, chụp lại ảnh đang hiển thị (độ nét thấp hơn).')
                h.evaluate('''e => {
                    e.style.borderRadius = '0'; e.style.clipPath = 'none';
                    let p = e.parentElement;
                    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
                        p.style.borderRadius = '0'; p.style.overflow = 'visible';
                        p.querySelectorAll('button, [role=button]').forEach(b => b.style.visibility = 'hidden');
                    }
                }''')
                page.mouse.move(0, 0)                    # bỏ rê chuột để nút nổi tự ẩn
                time.sleep(0.5)
                return h.screenshot()
        except Exception:
            pass
        self._debug_dump(page, 'debug_lay_anh')
        raise RuntimeError('Thấy ảnh nhưng không lấy về được. Tool đã lưu debug_lay_anh.png trong thư mục tool.')

    def _from_chrome_cache(self, page, src):
        """Ảnh đã hiện trên trang thì Chrome đang giữ sẵn file gốc trong bộ nhớ: lấy thẳng ra
        (không bị chặn tải, không bo góc, không dính nút Chia sẻ / Tải xuống)."""
        try:
            cdp = self.ctx.new_cdp_session(page)
            cdp.send('Page.enable')
            tree = cdp.send('Page.getResourceTree')['frameTree']
            stack = [tree]
            while stack:
                fr = stack.pop()
                for res in fr.get('resources', []):
                    if res.get('url') == src:
                        r = cdp.send('Page.getResourceContent', {'frameId': fr['frame']['id'], 'url': src})
                        data = base64.b64decode(r['content']) if r.get('base64Encoded') else r['content'].encode('latin-1')
                        if self._is_image(data):
                            self.log('Đã lấy ảnh gốc từ bộ nhớ của Chrome.')
                            return data
                stack += fr.get('childFrames', [])
        except Exception:
            pass
        return None

    def _download_button(self, page, src):
        """Rê chuột lên ảnh rồi bấm nút Tải xuống (Gemini/ChatGPT có nút này), bắt file tải về."""
        try:
            h = page.evaluate_handle(_FIND_IMG_JS, src).as_element()
            if not h:
                return None
            h.scroll_into_view_if_needed()
            h.hover()
            time.sleep(1)
            sels = ["button[aria-label*='Tải'][aria-label*='xuống']", "button[aria-label*='tải'][aria-label*='xuống']",
                    "button[mattooltip*='Tải']", "button[aria-label*='Tải xuống']", "button[aria-label*='Download']",
                    "button[aria-label*='tải xuống']", "button[aria-label*='download']",
                    "[data-test-id='download-generated-image-button']", "a[download]"]
            box = h.bounding_box() or {}
            for sel in sels:
                loc = page.locator(sel)
                for i in range(loc.count()):
                    b = loc.nth(i)
                    try:
                        if not b.is_visible():
                            continue
                        bb = b.bounding_box()
                        if box and bb and not (box['x'] - 80 < bb['x'] < box['x'] + box['width'] + 80
                                               and box['y'] - 80 < bb['y'] < box['y'] + box['height'] + 80):
                            continue                          # nút nằm xa ảnh → không phải nút của ảnh này
                        with page.expect_download(timeout=60000) as dl:
                            b.click()
                        p = dl.value.path()
                        data = open(p, 'rb').read() if p else None
                        if self._is_image(data):
                            self.log('Đã tải ảnh bằng nút Tải xuống của trang.')
                            return data
                    except Exception:
                        continue
        except Exception:
            pass
        return None
