"""Cửa sổ điều khiển, bố cục giống bản web:
Chạy · Tiêu đề · Mô tả·Tag · Bố cục chữ · Ảnh·Ghép · Kênh.
Mọi kết quả hiện ngay trong tool, có nút Copy, kéo thả chữ thumbnail, duyệt xong mới tạo ảnh."""
import os, re, sys, json, threading, traceback, subprocess, copy, math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipeline as P
import browser as B
import thumb as T
from PIL import Image, ImageTk

FIELDS = [('Tên kênh', 'name'), ('Mã viết tắt (vd NXX)', 'code'), ('Handle (vd @NguoiXaXu)', 'handle'),
          ('3 hashtag chính', 'hashtags'), ('Playlist (cách nhau dấu ;)', 'playlists'),
          ('Tag đầu (cách nhau dấu ,)', 'tag_dau'), ('Chủ đề kênh', 'chu_de'),
          ('Độ tuổi khán giả (vd 45-75)', 'do_tuoi')]
PAL_NAMES = {'do-den-vang': 'Đỏ · Đen · Vàng', 'xanh-trang-cam': 'Xanh · Trắng · Cam', 'tim-trang-vang': 'Tím · Trắng · Vàng',
             'xanhla-trang-do': 'Xanh lá · Trắng · Đỏ', 'den-trang-do': 'Đen · Trắng · Đỏ'}
RED, GOLD, OK, WARN, BAD, MUTED, SEL_BG = '#c8231d', '#f2c200', '#1d7a46', '#b26a00', '#b3261e', '#5b6673', '#fff6d6'
PW, PH = 896, 504                    # khung xem trước (tỉ lệ 0.7 của 1280x720)
SC = T.W / PW
HS = 5                               # nửa cạnh ô nắm kéo giãn (pixel trên khung xem trước)
if os.name == 'nt':
    CURSORS = {'nw': 'size_nw_se', 'se': 'size_nw_se', 'ne': 'size_ne_sw', 'sw': 'size_ne_sw',
               'e': 'size_we', 'w': 'size_we', 'n': 'size_ns', 's': 'size_ns'}
else:
    CURSORS = {'nw': 'top_left_corner', 'se': 'bottom_right_corner', 'ne': 'top_right_corner', 'sw': 'bottom_left_corner',
               'e': 'sb_h_double_arrow', 'w': 'sb_h_double_arrow', 'n': 'sb_v_double_arrow', 's': 'sb_v_double_arrow'}
UI = 'Segoe UI' if os.name == 'nt' else 'DejaVu Sans'
INHERIT = '(theo cả khung)'
BG_NAMES = T.BG_STYLES


def hexc(rgb):
    return '#%02x%02x%02x' % tuple(rgb)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Tool Truyện → Gói Video YouTube')
        self.geometry('1320x900')
        self.minsize(1100, 760)
        self.cfg = B.load_json('config.json')
        self.channels = B.load_json('channels.json')
        self.sites = B.load_sites()
        self.out_folder = None
        # gói đang mở
        self.d = None; self.ch_name = None; self.img = None
        self.layout = None; self.sel = 0
        self._photo_cache = {}; self._save_job = None; self._render_job = None
        self.busy = False
        self.fonts = {T.DEFAULT_FONT: 'roboto'}
        self.style()

        top = tk.Frame(self, bg='#17202b'); top.pack(fill='x')
        self.hdr = tk.Label(top, text='Chưa mở gói video nào — chọn truyện ở tab Chạy rồi bấm Viết chữ, hoặc bấm "Mở gói đã làm…"',
                            bg='#17202b', fg='white', font=(UI, 11, 'bold'), anchor='w', padx=12, pady=8)
        self.hdr.pack(side='left', fill='x', expand=True)
        tk.Button(top, text='Mở gói đã làm…', command=self.open_package, relief='flat', bg='#2d3742', fg='white',
                  activebackground='#3a4654', activeforeground='white', padx=10).pack(side='right', padx=8, pady=6)

        self.nb = ttk.Notebook(self); self.nb.pack(fill='both', expand=True)
        self.tabs = {}
        for key, text in [('run', ' 1 · Chạy '), ('titles', ' 2 · Tiêu đề '), ('desc', ' 3 · Mô tả · Tag '),
                          ('image', ' 4 · Ảnh · Ghép '), ('layout', ' 5 · Bố cục chữ '), ('ch', ' Kênh ')]:
            f = ttk.Frame(self.nb); self.nb.add(f, text=text); self.tabs[key] = f
        self.build_run(); self.build_titles(); self.build_desc(); self.build_layout(); self.build_image(); self.build_channels()
        self.nb.bind('<<NotebookTabChanged>>', self.on_tab)
        self.bind_all('<Control-v>', self.on_ctrl_v, add='+')
        self.refresh_all()
        threading.Thread(target=self._scan_fonts, daemon=True).start()
        last = self.cfg.get('last_pkg')
        if last and os.path.exists(os.path.join(last, 'goi_video.json')):
            self.after(300, lambda: (self.load_folder(last), self.log(f'Đã mở lại gói làm lần trước: {last}')))

    def _scan_fonts(self):
        try:
            fonts = T.list_fonts()
        except Exception as e:
            self.log(f'Không dò được font trong máy: {e}'); return
        def done():
            self.fonts = fonts
            names = list(fonts)
            self.cb_font['values'] = names
            self.cb_lfont['values'] = [INHERIT] + names
            if self.layout: self.sync_side()
            self.log(f'Đã nạp {len(fonts) - 1} font có đủ dấu tiếng Việt trong máy.')
        self.after(0, done)

    def font_name(self, key):
        key = key or 'roboto'
        for n, k in self.fonts.items():
            if k == key: return n
        return T.font_label(key)

    def font_key(self, name):
        return self.fonts.get(name, 'roboto')

    @staticmethod
    def bg_key(name):
        return next((k for k, v in BG_NAMES.items() if v == name), '')

    def style(self):
        s = ttk.Style(self)
        try:
            s.theme_use('vista' if os.name == 'nt' else 'clam')
        except tk.TclError:
            pass
        s.configure('TNotebook.Tab', font=(UI, 10, 'bold'), padding=(10, 6))
        s.configure('H.TLabel', font=(UI, 13, 'bold'))
        s.configure('Muted.TLabel', foreground=MUTED)
        s.configure('Accent.TButton', font=(UI, 10, 'bold'))

    def goto(self, key):
        self.nb.select(self.tabs[key])

    def on_tab(self, _=None):
        self.flush_boxes()                                     # rời tab Mô tả mà chưa bấm Lưu thì tự lưu
        cur = self.nb.select()
        if cur == str(self.tabs['layout']):
            self.draw_layout()
        elif cur == str(self.tabs['image']):
            self.refresh_final()

    # ---------------- tiện ích ----------------
    def log(self, msg):
        self.after(0, lambda: (self.logbox.insert('end', msg + '\n'), self.logbox.see('end')))

    def copy(self, text, btn=None):
        self.clipboard_clear(); self.clipboard_append(text); self.update()
        if btn is not None:
            old = btn.cget('text'); btn.config(text='Đã copy ✓')
            self.after(1300, lambda: btn.config(text=old))

    def copy_btn(self, parent, getter, text='Copy'):
        b = ttk.Button(parent, text=text)
        b.config(command=lambda: self.copy(getter(), b))
        return b

    @staticmethod
    def set_text(w, s):
        st = w.cget('state'); w.config(state='normal'); w.delete('1.0', 'end'); w.insert('1.0', s or ''); w.config(state=st)

    def ch(self):
        return self.channels.get(self.ch_name) or next(iter(self.channels.values()), {'code': 'KENH', 'handle': '', 'hashtags': '', 'playlists': [], 'tag_dau': '', 'chu_de': ''})

    def first_tag(self):
        return (self.ch().get('hashtags') or '').split()[0] if self.ch().get('hashtags') else ''

    def need_pkg(self):
        if not self.d:
            messagebox.showinfo('Chưa có gói', 'Bấm Viết chữ ở tab Chạy, hoặc "Mở gói đã làm…" trước đã.')
            return False
        return True

    def save_pkg(self, rewrite=False):
        if not self.d or not self.out_folder:
            return
        if rewrite:
            P.write_package(self.d, self.ch_name, self.ch(), self.out_folder)
        else:
            P.save_json(self.d, self.out_folder)

    # ================= TAB CHẠY =================
    def build_run(self):
        t, pad = self.tabs['run'], {'padx': 10, 'pady': 4}
        text_ais = B.text_sites(self.sites)
        self.img_ais = [k for k in self.sites if not k.startswith('_') and self.sites[k].get('can_image')]
        cfrm = ttk.LabelFrame(t, text='Chrome portable (đã đăng nhập sẵn)'); cfrm.pack(fill='x', **pad)
        self.v_exe = tk.StringVar(value=self.cfg.get('chrome_exe', r'D:\Chrome\chrome.exe'))
        ttk.Entry(cfrm, textvariable=self.v_exe, width=70).pack(side='left', padx=4, pady=4, fill='x', expand=True)
        ttk.Button(cfrm, text='Chọn...', command=self.pick_chrome_exe).pack(side='left', padx=2)
        ttk.Button(cfrm, text='Tự tìm', command=self.auto_find_chrome).pack(side='left', padx=2)
        ttk.Button(cfrm, text='Mở thử', command=self.test_chrome).pack(side='left', padx=2)
        self.exe_info = ttk.Label(t, text='', style='Muted.TLabel'); self.exe_info.pack(anchor='w', padx=14)
        hrow = ttk.Frame(t); hrow.pack(fill='x', padx=14, pady=(0, 2))
        self.v_hide = tk.BooleanVar(value=bool(self.cfg.get('an_chrome')))
        ttk.Checkbutton(hrow, text='Ẩn Chrome khi chạy (cửa sổ nằm ngoài màn hình, tool vẫn tự gửi prompt và lấy kết quả)',
                        variable=self.v_hide, command=self.toggle_hide).pack(side='left')
        ttk.Button(hrow, text='Hiện Chrome', command=self.show_chrome).pack(side='left', padx=8)
        ttk.Button(hrow, text='Ẩn ngay', command=self.hide_chrome_now).pack(side='left')
        self.v_exe.trace_add('write', lambda *a: self.show_exe_state())
        self.after(400, self.check_chrome_on_start)
        frm = ttk.Frame(t); frm.pack(fill='x', **pad)
        self.story = tk.StringVar()
        ttk.Label(frm, text='File truyện (.txt / .srt):').grid(row=0, column=0, sticky='w', pady=2)
        ttk.Entry(frm, textvariable=self.story, width=80).grid(row=0, column=1, sticky='we')
        ttk.Button(frm, text='Chọn...', command=self.pick_story).grid(row=0, column=2, padx=4)
        self.channel = tk.StringVar(value=next(iter(self.channels), ''))
        ttk.Label(frm, text='Kênh:').grid(row=1, column=0, sticky='w', pady=2)
        self.ch_combo = ttk.Combobox(frm, textvariable=self.channel, values=list(self.channels), state='readonly', width=30)
        self.ch_combo.grid(row=1, column=1, sticky='w')
        self.text_ai = tk.StringVar(value='Claude' if 'Claude' in text_ais else text_ais[0])
        ttk.Label(frm, text='AI viết chữ:').grid(row=2, column=0, sticky='w', pady=2)
        ttk.Combobox(frm, textvariable=self.text_ai, values=text_ais, state='readonly').grid(row=2, column=1, sticky='w')
        self.image_ai = tk.StringVar(value='Gemini' if 'Gemini' in self.img_ais else (self.img_ais or [''])[0])
        ttk.Label(frm, text='AI tạo ảnh:').grid(row=3, column=0, sticky='w', pady=2)
        ttk.Combobox(frm, textvariable=self.image_ai, values=self.img_ais, state='readonly').grid(row=3, column=1, sticky='w')
        frm.columnconfigure(1, weight=1)

        rec = ttk.LabelFrame(t, text='Mở lại gói đã làm (không phải chạy lại)'); rec.pack(fill='x', **pad)
        self.v_recent = tk.StringVar()
        self.cb_recent = ttk.Combobox(rec, textvariable=self.v_recent, state='readonly', width=110, height=20)
        self.cb_recent.pack(side='left', padx=6, pady=6, fill='x', expand=True)
        self.cb_recent.bind('<<ComboboxSelected>>', lambda e: self.open_recent())
        ttk.Button(rec, text='Mở', command=self.open_recent).pack(side='left', padx=2)
        ttk.Button(rec, text='Tìm trong thư mục…', command=self.open_package).pack(side='left', padx=(2, 6))
        self.refresh_recent()

        mode = ttk.LabelFrame(t, text='Cách chạy'); mode.pack(fill='x', **pad)
        self.auto_all = tk.BooleanVar(value=False)
        ttk.Radiobutton(mode, text='Viết chữ xong thì DỪNG để tôi duyệt tiêu đề, chỉnh bố cục chữ, rồi mới bấm Tạo ảnh (khuyên dùng)',
                        variable=self.auto_all, value=False).pack(anchor='w', padx=6, pady=2)
        ttk.Radiobutton(mode, text='Chạy một mạch: viết chữ → tạo ảnh → ghép thumbnail, không chờ duyệt',
                        variable=self.auto_all, value=True).pack(anchor='w', padx=6, pady=2)

        bar = ttk.Frame(t); bar.pack(fill='x', **pad)
        self.run_btn = ttk.Button(bar, text='▶  Viết chữ', style='Accent.TButton', command=self.start)
        self.run_btn.pack(side='left')
        self.open_btn = ttk.Button(bar, text='Mở thư mục kết quả', command=self.open_folder, state='disabled')
        self.open_btn.pack(side='left', padx=8)
        ttk.Label(bar, text='Xong bước viết chữ, tool tự chuyển sang tab Tiêu đề.', style='Muted.TLabel').pack(side='left', padx=8)
        chat = ttk.LabelFrame(t, text='Đoạn chat trên trang AI'); chat.pack(fill='x', **pad)
        ttk.Label(chat, text='Mỗi việc gửi chung vào một đoạn chat riêng: viết chữ (theo từng kênh), đọc ảnh mẫu, tạo ảnh (theo từng kênh). '
                             'Gửi đủ số lần thì tool tự mở đoạn chat mới cho khỏi quá dài.', style='Muted.TLabel', wraplength=1200
                  ).pack(anchor='w', padx=6, pady=(4, 0))
        row = ttk.Frame(chat); row.pack(fill='x', padx=6, pady=4)
        self.v_newchat = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text='Lần chạy tới mở đoạn chat mới', variable=self.v_newchat).pack(side='left')
        ttk.Button(row, text='Quên hết các đoạn chat đã lưu', command=self.forget_chats).pack(side='left', padx=10)
        prow = ttk.Frame(t); prow.pack(fill='x', padx=10, pady=(2, 0))
        ttk.Button(prow, text='📋 Dán câu trả lời AI…', style='Accent.TButton', command=self.paste_ai).pack(side='left')
        ttk.Button(prow, text='⏹ Dừng chờ AI', command=self.cancel_wait).pack(side='left', padx=6)
        ttk.Label(prow, text='Dùng khi AI đã trả lời xong trên Chrome mà tool không nhận: copy câu trả lời rồi dán vào tool.',
                  style='Muted.TLabel').pack(side='left', padx=6)
        self.logbox = tk.Text(t, height=18, wrap='word', font=('Consolas', 10)); self.logbox.pack(fill='both', expand=True, **pad)

    def cancel_wait(self):
        if not self.busy:
            self.log('Tool đang không chờ AI.'); return
        B.Browser.cancel = True
        self.log('Đang dừng chờ AI… (vài giây)')

    def paste_ai(self, kind=None):
        """Hộp dán câu trả lời của AI bằng tay (khi tool không tự nhận được)."""
        win = tk.Toplevel(self); win.title('Dán câu trả lời của AI'); win.geometry('900x640'); win.transient(self)
        ttk.Label(win, text='1. Trên Chrome, ở câu trả lời của AI bấm nút Copy / Sao chép (có artifact thì bấm Copy trong khung artifact),\n'
                            '   hoặc bôi đen cả khối JSON rồi Ctrl+C.\n'
                            '2. Bấm "Dán từ clipboard" (hoặc bấm vào ô dưới rồi Ctrl+V).   3. Bấm "Dùng câu trả lời này".',
                  justify='left').pack(anchor='w', padx=10, pady=(8, 4))
        r = ttk.Frame(win); r.pack(fill='x', padx=10)
        ttk.Label(r, text='Đây là câu trả lời của bước:').pack(side='left')
        labels = ['Tự nhận biết'] + list(P.PASTE_KINDS.values())
        v_kind = tk.StringVar(value=P.PASTE_KINDS.get(kind, 'Tự nhận biết'))
        ttk.Combobox(r, textvariable=v_kind, values=labels, state='readonly', width=44).pack(side='left', padx=6)
        box = tk.Text(win, wrap='word', font=('Consolas', 10), undo=True); box.pack(fill='both', expand=True, padx=10, pady=6)
        info = ttk.Label(win, text='', style='Muted.TLabel'); info.pack(anchor='w', padx=10)

        def check(_=None):
            t = box.get('1.0', 'end').strip()
            if not t:
                info.config(text='Chưa có nội dung.', foreground=MUTED); return None, None
            k, dct = P.detect_paste(t)
            if k:
                info.config(text=f'Nhận ra: {P.PASTE_KINDS[k]} ✔', foreground=OK)
            else:
                info.config(text=dct, foreground=WARN)
            return k, dct
        box.bind('<KeyRelease>', check); box.bind('<<Paste>>', lambda e: win.after(50, check))

        def from_clip():
            try:
                t = self.clipboard_get()
            except tk.TclError:
                messagebox.showinfo('Clipboard trống', 'Chưa copy gì. Copy câu trả lời của AI trên Chrome trước.', parent=win); return
            box.delete('1.0', 'end'); box.insert('1.0', t); check()

        def use():
            k, dct = check()
            want = next((kk for kk, vv in P.PASTE_KINDS.items() if vv == v_kind.get()), None)
            if want and k != want:
                try:
                    dct = P.parse_json(box.get('1.0', 'end'), {'text': P.TEXT_KEYS, 'suggest': P.SUGGEST_KEYS,
                                                               'sample': P.SAMPLE_KEYS}[want]); k = want
                except Exception as e:
                    messagebox.showwarning('Chưa đúng', f'Nội dung không khớp bước "{v_kind.get()}": {e}', parent=win); return
            if not k:
                messagebox.showwarning('Chưa đọc được', info.cget('text') or 'Chưa có JSON.', parent=win); return
            if self.busy:
                B.Browser.cancel = True                        # tool đang chờ AI → dừng chờ, dùng bản dán tay
            try:
                ok = self.apply_pasted(k, dct, box.get('1.0', 'end'))
            except Exception as e:
                messagebox.showerror('Lỗi', str(e), parent=win); return
            if ok: win.destroy()

        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        ttk.Button(bar, text='Dán từ clipboard', command=from_clip).pack(side='left')
        ttk.Button(bar, text='Dùng câu trả lời này', style='Accent.TButton', command=use).pack(side='left', padx=8)
        ttk.Button(bar, text='Đóng', command=win.destroy).pack(side='left')
        try:                                                   # clipboard đang có JSON thì dán sẵn
            t = self.clipboard_get()
            if '{' in t and len(t) > 30:
                box.insert('1.0', t); check()
        except tk.TclError:
            pass
        box.focus_set()

    def story_folder(self):
        """Thư mục gói của file truyện + kênh đang chọn ở tab Chạy (như lúc bấm Viết chữ)."""
        st, ch_name = self.story.get(), self.channel.get()
        if not os.path.isfile(st) or not ch_name: return None
        ch = self.channels.get(ch_name, {})
        base = os.path.splitext(os.path.basename(st))[0]
        return os.path.join(os.path.dirname(st), f"{ch.get('code', 'KENH')}_{P.slug(base)}"), ch_name

    def paste_target(self):
        """Câu trả lời Viết chữ dán tay thuộc truyện nào: ưu tiên truyện vừa bấm Viết chữ, rồi truyện đang chọn,
        cuối cùng mới là gói đang mở. Gói đang mở khác truyện đang chọn thì hỏi lại cho chắc."""
        job = getattr(self, 'job_folder', None)
        sf = self.story_folder()
        cand = job or sf
        opened = (self.out_folder, self.ch_name or self.channel.get()) if self.d and self.out_folder else None
        if cand and opened and os.path.normcase(os.path.abspath(cand[0])) != os.path.normcase(os.path.abspath(opened[0])):
            ans = messagebox.askyesnocancel('Lưu vào gói nào?',
                f'Câu trả lời này lưu vào truyện đang chạy:\n  {os.path.basename(cand[0])}\n\n'
                f'(Gói đang mở là: {os.path.basename(opened[0])})\n\n'
                'Có = lưu vào truyện đang chạy  ·  Không = lưu vào gói đang mở  ·  Hủy')
            if ans is None: return None
            return cand if ans else opened
        return cand or opened

    def apply_pasted(self, kind, dct, raw):
        if kind == 'text':
            target = self.paste_target()
            if not target:
                messagebox.showwarning('Thiếu truyện', 'Chọn file truyện và kênh ở tab Chạy trước (để tool biết lưu gói vào đâu).'); return False
            folder, ch_name = target
            os.makedirs(folder, exist_ok=True)                    # thư mục gói chưa có / đã bị xóa → tạo lại
            open(os.path.join(folder, 'tra_loi_ai_dan_tay.txt'), 'w', encoding='utf-8').write(raw)
            ch = self.channels.get(ch_name) or self.ch()
            dct.setdefault('kenh', ch_name)
            P.finish_text(dct, ch_name, ch, folder, self.log)
            self.load_folder(folder); self.goto('titles')
            self.log(f'Đã dùng câu trả lời Viết chữ dán tay → {folder}')
            return True
        if not self.need_pkg(): return False
        if kind == 'suggest':
            out = P.suggest_from_json(dct, copy.deepcopy(self.layout['G']), self.log, ai='Dán tay'); P.mark_similar(out, self.log)
            P.save_suggest_round(self.out_folder, 'Dán tay', out)
            open(os.path.join(self.out_folder, 'tra_loi_de_xuat_dan_tay.txt'), 'w', encoding='utf-8').write(raw)
            self.goto('layout')
            self.show_suggestions(out, rounds=P.load_suggest_history(self.out_folder))
            return True
        if kind == 'sample':
            tpl = P.tpl_from_ai(dct, copy.deepcopy(self.layout['G']))
            self.apply_tpl(tpl); self.goto('layout')
            self.log('Đã xếp chữ theo bố cục ảnh mẫu (dán tay).')
            return True
        return False

    def forget_chats(self):
        if messagebox.askyesno('Quên đoạn chat', 'Tool sẽ quên link các đoạn chat đã lưu (chat trên trang AI vẫn còn). '
                               'Lần sau mỗi việc sẽ mở một đoạn chat mới. Đồng ý?'):
            B.forget_chats(); self.log('Đã quên các đoạn chat đã lưu.')

    def pick_story(self):
        p = filedialog.askopenfilename(filetypes=[('Truyện', '*.txt *.srt'), ('Tất cả', '*.*')])
        if not p: return
        self.story.set(p)
        found = self.existing_packages(p)
        if found:
            ch_name, folder, when = found[0]
            others = f' (và {len(found) - 1} kênh khác)' if len(found) > 1 else ''
            if messagebox.askyesno('Truyện này đã làm rồi',
                                   f'Đã có gói video của kênh "{ch_name}"{others}, làm lúc {when}.\n\n'
                                   'Mở lại gói cũ để xem / sửa tiếp (không chạy lại AI)?'):
                if ch_name in self.channels: self.channel.set(ch_name)
                self.open_pkg_folder(folder)

    def existing_packages(self, story):
        """Các gói đã làm cho file truyện này (mọi kênh), mới nhất trước: [(kênh, thư mục, thời gian)]."""
        import time as _t
        base = P.slug(os.path.splitext(os.path.basename(story))[0])
        root = os.path.dirname(story); out = []
        for name, c in self.channels.items():
            f = os.path.join(root, f"{c.get('code', '')}_{base}")
            j = os.path.join(f, 'goi_video.json')
            if os.path.exists(j):
                m = os.path.getmtime(j)
                out.append((name, f, _t.strftime('%H:%M %d/%m/%Y', _t.localtime(m)), m))
        out.sort(key=lambda x: -x[3])
        return [x[:3] for x in out]

    # ---------------- gói gần đây ----------------
    def recent_list(self):
        return [p for p in self.cfg.get('recent_pkgs', []) if os.path.exists(os.path.join(p, 'goi_video.json'))]

    def remember_pkg(self, folder):
        lst = [folder] + [p for p in self.cfg.get('recent_pkgs', []) if os.path.normcase(p) != os.path.normcase(folder)]
        self.cfg['recent_pkgs'] = lst[:30]
        self.cfg['last_pkg'] = folder
        try:
            cfg = B.load_json('config.json'); cfg.update(recent_pkgs=self.cfg['recent_pkgs'], last_pkg=folder)
            B.save_json('config.json', cfg)
        except Exception:
            pass
        self.refresh_recent()

    def refresh_recent(self):
        if not hasattr(self, 'cb_recent'): return
        self._recent = self.recent_list()
        self.cb_recent['values'] = [f'{os.path.basename(p)}    —    {os.path.dirname(p)}' for p in self._recent] or ['(chưa có gói nào)']
        self.cb_recent.current(0)

    def open_recent(self):
        i = self.cb_recent.current()
        if 0 <= i < len(getattr(self, '_recent', [])):
            self.open_pkg_folder(self._recent[i])

    def open_pkg_folder(self, folder):
        self.load_folder(folder)
        if self.d:
            has_thumb = os.path.exists(P.thumb_path(folder, self.ch()))
            self.goto('image' if has_thumb else 'titles')
            self.log(f'Đã mở lại gói cũ: {folder}')

    def open_folder(self):
        if self.out_folder:
            os.startfile(self.out_folder) if os.name == 'nt' else subprocess.Popen(['xdg-open', self.out_folder])

    def ask_close_chrome(self, exe):
        ev, ans = threading.Event(), {}
        def ask():
            other = os.path.normcase(B.clean_exe(exe)) != os.path.normcase(B.clean_exe(self.v_exe.get()))
            head = (f'Một Chrome KHÁC đang giữ cổng điều khiển:\n{exe}\n\nCần đóng Chrome này để tool mở đúng Chrome\n'
                    f'{B.clean_exe(self.v_exe.get())}\n\n') if other else ''
            ans['ok'] = messagebox.askyesno('Chrome đang mở', head +
                'Chrome portable của bạn đang mở. Để tool điều khiển được, cần đóng Chrome rồi tool mở lại '
                '(các tab sẽ được Chrome khôi phục nếu bạn bật "Tiếp tục từ nơi bạn đã dừng").\n\nĐóng Chrome ngay bây giờ?')
            ev.set()
        self.after(0, ask); ev.wait()
        if ans.get('ok'):
            B.close_chrome(exe)
            return True
        return False

    def with_chrome(self, job, done=None, buttons=()):
        """Chạy job(browser_factory) trong luồng riêng, tự hỏi đóng Chrome nếu đang mở."""
        if self.busy:
            messagebox.showinfo('Đang chạy', 'Tool đang làm việc, đợi xong đã.'); return
        self.busy = True
        for b in buttons: b.config(state='disabled')
        B.Browser.force_new = self.v_newchat.get()
        B.Browser.flow_fresh = set()
        B.Browser.cancel = False

        def go():
            res = None
            try:
                for attempt in range(2):
                    try:
                        res = job(lambda: B.Browser(self.log)); break
                    except B.ChromeNotFound as e:
                        ev, box = threading.Event(), {}
                        def ask():
                            box['v'] = self.pick_from_candidates(e.candidates); ev.set()
                        self.after(0, ask); ev.wait()
                        if attempt == 0 and box.get('v'):
                            self.cfg['chrome_exe'] = box['v']
                            B.set_chrome_exe(self.cfg, box['v']); self.save_cfg()
                            self.after(0, self.sync_exe_from_config)
                            self.log(f'Dùng Chrome: {box["v"]}'); continue
                        raise
                    except B.ChromeBusy as e:
                        if attempt == 0 and self.ask_close_chrome(str(e)):
                            self.log('Đã đóng Chrome, đang mở lại ở chế độ điều khiển...'); continue
                        self.log('Dừng: Chrome đang mở. Đóng Chrome rồi bấm lại.'); break
            except B.Cancelled:
                self.log('Đã dừng chờ AI.')
            except Exception as e:
                self.log(f'LỖI: {e}'); self.log(traceback.format_exc(limit=2))
                if self.cfg.get('an_chrome'):                   # đang ẩn mà có lỗi → hiện Chrome để bạn xem
                    try:
                        B.show_chrome(self.cfg.get('debug_port'), self.log)
                    except Exception:
                        pass
                self.after(0, lambda: messagebox.showerror('Có lỗi', str(e)))
            finally:
                def fin():
                    self.busy = False
                    self.sync_exe_from_config()
                    if B.Browser.force_new:
                        B.Browser.force_new = False; self.v_newchat.set(False)
                    for b in buttons: b.config(state='normal')
                    if done and res is not None: done(res)
                self.after(0, fin)
        threading.Thread(target=go, daemon=True).start()

    def start(self):
        if not os.path.isfile(self.story.get()):
            messagebox.showwarning('Thiếu file', 'Bạn chọn file truyện .txt hoặc .srt trước.'); return
        if not self.channel.get():
            messagebox.showwarning('Thiếu kênh', 'Vào tab Kênh để thêm kênh trước.'); return
        ch = self.channels.get(self.channel.get(), {})
        old = os.path.join(os.path.dirname(self.story.get()),
                           f"{ch.get('code', '')}_{P.slug(os.path.splitext(os.path.basename(self.story.get()))[0])}")
        rerun = False
        if os.path.exists(os.path.join(old, 'goi_video.json')):
            ans = self.ask_rerun(self.channel.get())
            if ans is None: return
            if ans == 'open':
                self.open_pkg_folder(old); return
            rerun = True
        self.save_chrome()
        auto = self.auto_all.get()
        opts = dict(story=self.story.get(), channel=self.channel.get(), text_ai=self.text_ai.get(),
                    image_ai=self.image_ai.get(), image_file='', do_text=True, do_image=auto, do_thumb=auto)

        def job(factory):
            if auto:
                return P.run(opts, self.log, factory)
            ch, story, folder = P.prepare(opts, self.log)
            get, close = P.make_browser(factory)
            try:
                P.step_text(opts, ch, story, folder, get, self.log)
            finally:
                close()
            self.log('Xong bước viết chữ. Mời bạn duyệt ở tab Tiêu đề → Mô tả · Tag → Ảnh · Ghép → Bố cục chữ.')
            return folder

        def done(folder):
            self.load_folder(folder)
            self.goto('image' if auto else 'titles')
        self.job_folder = (old, self.channel.get())     # để nút Dán biết câu trả lời thuộc truyện nào
        if rerun:                                        # chạy lại truyện cũ: mở đoạn chat MỚI cho chắc AI nhận prompt
            self.v_newchat.set(True)
            self.log('Chạy lại truyện đã làm: mở đoạn chat mới trên AI.')
        self.with_chrome(job, done, buttons=[self.run_btn])

    def ask_rerun(self, ch_name):
        """Hộp hỏi rõ ràng khi truyện đã có gói: 'run' / 'open' / None."""
        win = tk.Toplevel(self); win.title('Truyện này đã làm rồi'); win.transient(self); win.grab_set(); win.resizable(False, False)
        ttk.Label(win, text=f'Kênh "{ch_name}" đã có gói video cho truyện này.', font=(UI, 11, 'bold')).pack(anchor='w', padx=16, pady=(14, 4))
        ttk.Label(win, text='Bạn muốn làm gì?', style='Muted.TLabel').pack(anchor='w', padx=16)
        res = {'v': None}
        bar = ttk.Frame(win); bar.pack(fill='x', padx=16, pady=14)
        def pick(v): res['v'] = v; win.destroy()
        b1 = ttk.Button(bar, text='▶ Chạy lại AI (gửi prompt, viết chữ mới)', style='Accent.TButton', command=lambda: pick('run'))
        b1.pack(fill='x')
        ttk.Button(bar, text='📂 Mở gói cũ (không gửi AI)', command=lambda: pick('open')).pack(fill='x', pady=6)
        ttk.Button(bar, text='Hủy', command=lambda: pick(None)).pack(fill='x')
        win.bind('<Escape>', lambda e: pick(None)); b1.focus_set()
        self.wait_window(win)
        return res['v']

    # ---------------- mở / nạp gói ----------------
    def open_package(self):
        start = os.path.dirname(self.story.get()) if self.story.get() else None
        p = filedialog.askdirectory(title='Chọn thư mục gói video (có file goi_video.json)', initialdir=start)
        if not p: return
        if not os.path.exists(os.path.join(p, 'goi_video.json')):
            subs = []
            for root, dirs, files in os.walk(p):
                if 'goi_video.json' in files:
                    subs.append(root)
                if root.count(os.sep) - p.count(os.sep) >= 2:
                    dirs[:] = []
            if not subs:
                messagebox.showwarning('Không có gói video', 'Không thấy goi_video.json trong thư mục này (và 2 cấp thư mục con).'); return
            subs.sort(key=lambda f: -os.path.getmtime(os.path.join(f, 'goi_video.json')))
            p = subs[0] if len(subs) == 1 else self.choose_from(subs, 'Chọn gói video muốn mở')
            if not p: return
        self.open_pkg_folder(p)

    def choose_from(self, items, title):
        """Hộp chọn một mục trong danh sách (mới nhất ở trên)."""
        win = tk.Toplevel(self); win.title(title); win.geometry('820x420'); win.transient(self); win.grab_set()
        lb = tk.Listbox(win, font=(UI, 10)); lb.pack(fill='both', expand=True, padx=8, pady=8)
        for it in items: lb.insert('end', it)
        lb.selection_set(0); res = {}
        def ok(_=None):
            if lb.curselection(): res['v'] = items[lb.curselection()[0]]
            win.destroy()
        lb.bind('<Double-Button-1>', ok)
        ttk.Button(win, text='Mở', command=ok).pack(pady=(0, 8))
        self.wait_window(win)
        return res.get('v')

    def load_folder(self, folder):
        try:
            self.channels = B.load_json('channels.json')
            d, ch_name = P.load_package(folder, self.channels, self.channel.get())
        except Exception as e:
            messagebox.showerror('Không mở được gói', str(e)); return
        self.d, self.ch_name, self.out_folder = d, ch_name, folder
        self.remember_pkg(folder)
        self.layout = P.get_layout(d, self.ch())
        self.img = P.image_path(d, folder)
        self.ensure_clean()
        self.sel = 0
        self.save_pkg()
        self.open_btn.config(state='normal')
        self.refresh_all()
        self.update_pick_btn()

    def refresh_all(self):
        if self.d:
            name = os.path.basename(self.out_folder or '')
            self.hdr.config(text=f'Đang mở:  {self.ch_name}  ·  {name}')
        self.render_titles(); self.render_desc(); self.render_prompt()
        self.draw_layout(); self.refresh_final()

    # ================= TAB TIÊU ĐỀ =================
    def build_titles(self):
        t = self.tabs['titles']
        head = ttk.Frame(t); head.pack(fill='x', padx=12, pady=(10, 4))
        ttk.Label(head, text='10 tiêu đề xếp từ mạnh tới yếu', style='H.TLabel').pack(side='left')
        self.no_tag = tk.BooleanVar(value=False)
        self.no_tag_cb = ttk.Checkbutton(head, text='Copy không kèm hashtag kênh', variable=self.no_tag, command=self.render_desc)
        self.no_tag_cb.pack(side='right')
        ttk.Label(t, text='Bấm chọn một tiêu đề: tiêu đề đó được ghi vào tieu_de.txt và phần Copy tất cả. '
                          'Chip xanh: 55–62 ký tự và không có chữ cấm.', style='Muted.TLabel').pack(anchor='w', padx=12)
        wrap = ttk.Frame(t); wrap.pack(fill='both', expand=True, padx=12, pady=6)
        cv = tk.Canvas(wrap, highlightthickness=0, bg='white')
        sb = ttk.Scrollbar(wrap, orient='vertical', command=cv.yview)
        self.t_rows = tk.Frame(cv, bg='white')
        self.t_rows.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        win = cv.create_window((0, 0), window=self.t_rows, anchor='nw')
        cv.bind('<Configure>', lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        cv.bind('<Enter>', lambda e: cv.bind_all('<MouseWheel>', lambda ev: cv.yview_scroll(int(-ev.delta / 120), 'units')))
        cv.bind('<Leave>', lambda e: cv.unbind_all('<MouseWheel>'))
        self.v_title = tk.IntVar(value=0)

        own = ttk.LabelFrame(t, text='Tự viết tiêu đề, tool kiểm tra liền'); own.pack(fill='x', padx=12, pady=(0, 10))
        self.v_own = tk.StringVar()
        ttk.Entry(own, textvariable=self.v_own, font=(UI, 11)).pack(side='left', fill='x', expand=True, padx=6, pady=6)
        self.own_chk = tk.Label(own, text='', font=(UI, 9, 'bold')); self.own_chk.pack(side='left', padx=6)
        ttk.Button(own, text='Dùng tiêu đề này', command=self.use_own).pack(side='left', padx=6)
        self.v_own.trace_add('write', lambda *a: self.check_own())

    def title_meta(self, t):
        n = P.vn_len(t); hits = P.ban_hits(t)
        ok_len = 55 <= n <= 62
        parts = [(f'{n} ký tự', OK if ok_len else (WARN if 50 <= n <= 66 else BAD)),
                 ('Có chữ cấm: ' + ', '.join(hits) if hits else 'Không vi phạm', BAD if hits else OK)]
        ft = self.first_tag()
        if ft:
            parts.append((f'Có {ft}' if t.rstrip().endswith(ft) else f'Thiếu {ft}', OK if t.rstrip().endswith(ft) else WARN))
        return parts

    def render_titles(self):
        for w in self.t_rows.winfo_children(): w.destroy()
        self.no_tag_cb.config(text=f'Copy không kèm {self.first_tag() or "hashtag kênh"}')
        if not self.d:
            tk.Label(self.t_rows, text='Chưa có tiêu đề. Bấm Viết chữ ở tab Chạy.', bg='white', fg=MUTED,
                     font=(UI, 11)).pack(pady=30)
            return
        pick = int(self.d.get('tieu_de_chon', 0) or 0)
        self.v_title.set(pick)
        for i, x in enumerate(self.d['tieu_de']):
            bg = SEL_BG if i == pick else 'white'
            row = tk.Frame(self.t_rows, bg=bg, highlightthickness=1, highlightbackground=GOLD if i == pick else '#d5dbe2')
            row.pack(fill='x', pady=3)
            tk.Label(row, text=str(i + 1), bg=bg, fg=RED if i == 0 else MUTED, font=(UI, 20, 'bold'), width=3).grid(row=0, column=0, rowspan=3, sticky='n', pady=6)
            rb = tk.Radiobutton(row, variable=self.v_title, value=i, bg=bg, activebackground=bg, command=lambda i=i: self.choose_title(i))
            rb.grid(row=0, column=1, rowspan=3, sticky='n', pady=10)
            lab = tk.Label(row, text=x['t'], bg=bg, font=(UI, 12, 'bold'), anchor='w', justify='left', wraplength=900)
            lab.grid(row=0, column=2, sticky='we', pady=(6, 0))
            meta = tk.Frame(row, bg=bg); meta.grid(row=1, column=2, sticky='w')
            bar = tk.Canvas(meta, width=64, height=8, bg='#e4e9ef', highlightthickness=0); bar.pack(side='left', padx=(0, 4))
            bar.create_rectangle(0, 0, int(64 * max(0, min(10, x['diem'])) / 10), 8, fill=RED, width=0)
            tk.Label(meta, text=f"{x['diem']:.1f}", bg=bg, font=(UI, 9, 'bold')).pack(side='left', padx=(0, 10))
            for txt, col in self.title_meta(x['t']):
                tk.Label(meta, text=txt, bg='#e4e9ef', fg=col, font=(UI, 9, 'bold'), padx=6).pack(side='left', padx=3)
            if i == pick:
                tk.Label(meta, text='Đang chọn', bg=GOLD, fg='#17202b', font=(UI, 9, 'bold'), padx=6).pack(side='left', padx=3)
            if x.get('ly_do'):
                tk.Label(row, text=x['ly_do'], bg=bg, fg=MUTED, font=(UI, 9), anchor='w', justify='left', wraplength=900).grid(row=2, column=2, sticky='we', pady=(0, 6))
            cb = ttk.Button(row, text='Copy')
            cb.config(command=lambda t=x['t'], b=cb: self.copy(self.strip(t), b))
            cb.grid(row=0, column=3, rowspan=3, padx=10)
            row.columnconfigure(2, weight=1)
            for w in (row, lab):
                w.bind('<Button-1>', lambda e, i=i: self.choose_title(i))

    def strip(self, t):
        return P.re.sub(r'\s*#\w+\s*$', '', t).strip() if self.no_tag.get() else t

    def choose_title(self, i):
        if not self.d: return
        self.d['tieu_de_chon'] = i
        self.save_pkg(rewrite=True)
        self.render_titles(); self.render_desc()

    def check_own(self):
        t = self.v_own.get().strip()
        if not t:
            self.own_chk.config(text=''); return
        parts = self.title_meta(t)
        bad = any(c == BAD for _, c in parts); warn = any(c == WARN for _, c in parts)
        self.own_chk.config(text='  ·  '.join(p for p, _ in parts), fg=BAD if bad else (WARN if warn else OK))

    def use_own(self):
        t = self.v_own.get().strip()
        if not t or not self.need_pkg(): return
        self.d['tieu_de'].insert(0, {'t': t, 'diem': 0.0, 'ly_do': 'Tiêu đề bạn tự viết.'})
        self.d['tieu_de_chon'] = 0
        self.save_pkg(rewrite=True); self.v_own.set('')
        self.render_titles(); self.render_desc()

    # ================= TAB MÔ TẢ · TAG =================
    def build_desc(self):
        t = self.tabs['desc']
        t.columnconfigure(0, weight=3); t.columnconfigure(1, weight=2)
        self.boxes = {}

        def block(parent, key, title, height, row, col, getter, rowspan=1, editable=False):
            f = ttk.LabelFrame(parent, text=title + ('  ✎ sửa được' if editable else ''))
            f.grid(row=row, column=col, rowspan=rowspan, sticky='nsew', padx=8, pady=5)
            bar = ttk.Frame(f); bar.pack(fill='x', padx=4, pady=(2, 0))
            info = tk.Label(bar, text='', font=(UI, 9, 'bold')); info.pack(side='left')
            self.copy_btn(bar, getter).pack(side='right')
            if editable:
                b = ttk.Button(bar, text='Lưu', command=lambda k=key: self.save_box(k))
                b.pack(side='right', padx=4)
            tx = tk.Text(f, height=height, wrap='word', font=(UI, 10), relief='flat', padx=8, pady=6,
                         bg='white' if editable else '#f4f6f8', undo=editable)
            tx.pack(fill='both', expand=True, padx=4, pady=4)
            if editable:
                tx.bind('<KeyRelease>', lambda e, k=key: self.box_dirty(k))
            else:
                tx.config(state='disabled')
            self.boxes[key] = (tx, info)

        self._dirty = set()
        block(t, 'title', 'Tiêu đề đã chọn', 2, 0, 0, self.get_title)
        block(t, 'desc', 'Mô tả video', 16, 1, 0, self.get_desc, rowspan=3)
        block(t, 'tag', 'Thẻ tag', 6, 0, 1, lambda: (self.d or {}).get('tag', ''), rowspan=2, editable=True)
        block(t, 'hash', 'Hashtag', 2, 2, 1, lambda: f"{self.ch().get('hashtags', '')}\n{(self.d or {}).get('hashtag_truyen', '')}")
        block(t, 'pl', 'Playlist', 1, 3, 1, lambda: (self.d or {}).get('playlist', ''))
        block(t, 'pin', 'Bình luận ghim', 4, 4, 0, lambda: (self.d or {}).get('binh_luan_ghim', ''), editable=True)
        block(t, 'thumb', 'Chữ thumbnail (mỗi dòng 1 hàng)', 6, 4, 1, lambda: '\n'.join(self.thumb_texts()), editable=True)
        block(t, 'cmt', 'Mẫu bình luận cho người xem lớn tuổi (mỗi dòng 1 câu; 8 câu đầu vào mô tả)', 4, 5, 0,
              lambda: P.comment_block(self.d or {}, None).strip(), editable=True)
        cb = ttk.Frame(t); cb.grid(row=5, column=1, sticky='nw', padx=8, pady=12)
        self.cmt_btn = ttk.Button(cb, text='💬 AI viết mẫu bình luận', command=self.gen_comments)
        self.cmt_btn.pack(anchor='w')
        ttk.Label(cb, text='Ông bà, cô chú chỉ cần gõ 1 con số hoặc chép nguyên câu để nói cảm nghĩ về truyện. '
                           'Mục này tự đánh số và nằm trong mô tả video, ngay dưới câu hỏi 💬. '
                           'Nút Copy bên trái chép cả đoạn để dán làm bình luận ghim nếu muốn.', style='Muted.TLabel',
                  wraplength=360, justify='left').pack(anchor='w', pady=4)
        for r, w in enumerate([0, 1, 1, 1, 1, 1]):
            t.rowconfigure(r, weight=w)
        bar = ttk.Frame(t); bar.grid(row=6, column=0, columnspan=2, sticky='w', padx=8, pady=8)
        b = ttk.Button(bar, text='Copy tất cả một lần', style='Accent.TButton')
        b.config(command=lambda: self.copy(self.get_all(), b)); b.pack(side='left')
        ttk.Label(bar, text='Tiêu đề, mô tả, tag, bình luận ghim, mỗi phần cách một dòng trống.', style='Muted.TLabel').pack(side='left', padx=8)

    def gen_comments(self):
        """AI viết mẫu bình luận cho người xem lớn tuổi (giữ nguyên tiêu đề, mô tả, tag)."""
        if not self.need_pkg(): return
        ai = self.text_ai.get()
        if not ai:
            messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước.'); return
        src = P.find_story_file(self.d, self.out_folder)
        story = P.read_story(src) if src else None
        d, folder = self.d, self.out_folder

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_comments(ai, copy.deepcopy(d), folder, get, self.log, story=story)
            finally:
                close()

        def done(res):
            if self.d is not d: return
            self.d['binh_luan_mau'] = res['binh_luan_mau']
            self._dirty.discard('cmt')
            self.save_pkg(rewrite=True); self.render_desc()
            self.log('Đã thêm mẫu bình luận vào mô tả video (tab Mô tả · Tag).')
        self.with_chrome(job, done, buttons=(self.cmt_btn,))

    def box_dirty(self, key):
        self._dirty.add(key)
        tx, info = self.boxes[key]
        info.config(text='Chưa lưu – bấm Lưu (hoặc chuyển tab sẽ tự lưu)', fg=WARN)

    def box_text(self, key):
        return self.boxes[key][0].get('1.0', 'end').strip()

    def save_box(self, key, quiet=False):
        """Lưu ô vừa sửa ở tab Mô tả · Tag vào gói video."""
        if not self.d:
            if not quiet: self.need_pkg()
            return
        val = self.box_text(key)
        if key == 'tag':
            self.d['tag'] = ' '.join(val.split())
        elif key == 'pin':
            self.d['binh_luan_ghim'] = val
        elif key == 'cmt':
            self.d['binh_luan_mau'] = P.comment_list({'binh_luan_mau': [x for x in val.splitlines()
                                                                         if x.strip() and not x.startswith('✍️')]})
        elif key == 'thumb':
            self.apply_thumb_texts([s.strip() for s in val.splitlines() if s.strip()])
        self._dirty.discard(key)
        self.save_pkg(rewrite=True)
        self.render_desc(); self.render_prompt()
        if key == 'thumb' and not quiet:
            self.boxes['thumb'][1].config(text='Đã lưu ✓ – bố cục chữ và prompt ảnh đã cập nhật', fg=OK)

    def apply_thumb_texts(self, texts):
        """Chữ thumbnail sửa ở tab Mô tả → cập nhật luôn bố cục chữ (giữ vị trí, màu, font, độ nghiêng)."""
        if not texts:
            return
        lines = self.layout['lines'] if self.layout else []
        G = self.layout['G'] if self.layout else T.default_G(self.ch().get('palette', 'do-den-vang'))
        if lines and len(lines) == len(texts):
            for l, t in zip(lines, texts):
                if l['text'] != t:
                    l['text'] = t
                    l['size'] = T.fit_size(l, G, start=int(l['h'] * 0.95))
        else:                                                 # đổi số dòng → xếp lại, giữ kiểu cả khung
            self.layout = {'G': G, 'lines': T.auto_layout(texts, G['col'], G.get('font', 'roboto'),
                                                          G.get('side', 'left'), T.bg_style(G))}
            self.sel = 0
        self.d['bo_cuc'] = self.layout
        self.d['chu_thumbnail'] = texts
        self.draw_layout()

    def flush_boxes(self):
        for k in list(getattr(self, '_dirty', ())):
            self.save_box(k, quiet=True)

    def get_title(self):
        return P.selected_title(self.d, self.no_tag.get()) if self.d else ''

    def get_desc(self):
        return P.build_desc(self.d, self.ch_name, self.ch()) if self.d else ''

    def get_all(self):
        if not self.d: return ''
        return '\n'.join([self.get_title(), '', self.get_desc(), '', 'TAG:', self.d.get('tag', ''), '',
                          'BÌNH LUẬN GHIM:', self.d.get('binh_luan_ghim', '')])

    def thumb_texts(self):
        if self.layout and self.layout.get('lines'):
            return [l['text'] for l in self.layout['lines']]
        return (self.d or {}).get('chu_thumbnail', [])

    def render_desc(self):
        d, ch = self.d or {}, self.ch()
        vals = {'title': self.get_title(), 'desc': self.get_desc(), 'tag': d.get('tag', ''),
                'hash': f"{ch.get('hashtags', '')}\n{d.get('hashtag_truyen', '')}" if d else '',
                'pl': d.get('playlist', ''), 'pin': d.get('binh_luan_ghim', ''), 'thumb': '\n'.join(self.thumb_texts()),
                'cmt': '\n'.join(P.comment_list(d))}
        for k, (tx, info) in self.boxes.items():
            if k in getattr(self, '_dirty', ()):               # đang sửa dở thì không ghi đè
                continue
            self.set_text(tx, vals[k]); info.config(text='')
        if not d: return
        n = P.vn_len(vals['desc']); self.boxes['desc'][1].config(text=f'{n} / 5000 ký tự', fg=OK if n <= 5000 else BAD)
        n = P.vn_len(vals['tag']); td = (ch.get('tag_dau') or '').strip().lower()
        ok_head = not td or vals['tag'].lower().startswith(td)
        self.boxes['tag'][1].config(text=f"{n} / 500 ký tự  ·  {'đúng tag đầu của kênh' if ok_head else 'chưa bắt đầu bằng tag kênh'}",
                                    fg=OK if n < 480 and ok_head else WARN)
        in_pl = vals['pl'] in ch.get('playlists', [])
        self.boxes['pl'][1].config(text='có trong kênh' if in_pl else 'không thuộc playlist kênh', fg=OK if in_pl else WARN)
        n = P.vn_len(vals['title']); self.boxes['title'][1].config(text=f'{n} ký tự', fg=OK if 50 <= n <= 62 else WARN)

    # ================= TAB BỐ CỤC CHỮ =================
    def build_layout(self):
        t = self.tabs['layout']
        ttk.Label(t, text='Kéo dòng chữ để đổi chỗ. Kéo 4 GÓC để phóng to / thu nhỏ cả chữ lẫn nền '
                          '(giữ Shift: chỉ chữ, giữ Ctrl: chỉ nền). Kéo cạnh trái/phải: bề ngang nền, cạnh trên/dưới: chiều cao nền.\n'
                          'Lăn chuột trên dòng chữ: cỡ chữ (Shift + lăn: bề ngang nền, Ctrl + lăn: chiều cao nền). '
                          'Phím mũi tên để nhích (giữ Shift nhích nhanh). Kéo NÚT TRÒN phía trên khung để xoay nghiêng dòng chữ. Bấm THƯỚC NGANG (trên cùng) để thêm đường gióng dọc, bấm THƯỚC DỌC (bên trái) để thêm đường gióng ngang; muốn dời/xóa đường gióng thì nắm nó ở thước kéo đi (kéo ra ngoài khung là xóa) hoặc bấm chuột phải lên đường. Chữ kéo tới gần sẽ tự hít. Bố cục tự lưu vào gói.',
                  style='Muted.TLabel').pack(anchor='w', padx=12, pady=(8, 4))
        body = ttk.Frame(t); body.pack(fill='both', expand=True, padx=12)
        left = ttk.Frame(body); left.pack(side='left', anchor='n')
        self.cv = tk.Canvas(left, width=PW, height=PH, bg='black', highlightthickness=1, highlightbackground='#d5dbe2', cursor='fleur')
        self.cv.pack()
        self.cv_img = self.cv.create_image(0, 0, anchor='nw')
        self.cv_sel = self.cv.create_polygon(0, 0, 0, 0, 0, 0, 0, 0, outline=GOLD, fill='', width=2, dash=(6, 4))
        self.cv_rotln = self.cv.create_line(0, 0, 0, 0, fill=GOLD, width=2, state='hidden')
        self.cv_rot = self.cv.create_oval(0, 0, 0, 0, fill='white', outline=GOLD, width=3, state='hidden')
        self._rotating = None
        self.cv_snap = self.cv.create_line(0, 0, 0, 0, fill=GOLD, dash=(4, 4), state='hidden')
        self.cv_snap_y = self.cv.create_line(0, 0, 0, 0, fill=GOLD, dash=(4, 4), state='hidden')
        self.cv_hdl = {k: self.cv.create_rectangle(0, 0, 0, 0, fill=GOLD if len(k) == 2 else 'white', outline='#17202b',
                                                   width=1, state='hidden') for k in CURSORS}
        self._resize = None
        self.cv.bind('<Motion>', self.cv_hover)
        self.cv.bind('<MouseWheel>', lambda e: self.cv_wheel(e, 1 if e.delta > 0 else -1))
        self.cv.bind('<Button-4>', lambda e: self.cv_wheel(e, 1))
        self.cv.bind('<Button-5>', lambda e: self.cv_wheel(e, -1))
        self.cv.bind('<ButtonPress-1>', self.cv_down); self.cv.bind('<B1-Motion>', self.cv_move)
        self.cv.bind('<ButtonRelease-1>', self.cv_up)
        self.cv.bind('<Button-3>', self.cv_right)
        for k in ('b', 'i', 'u'):
            self.cv.bind(f'<Control-{k}>', lambda e, k=k: self.toggle_style(k))
            self.cv.bind(f'<Control-{k.upper()}>', lambda e, k=k: self.toggle_style(k))
        for k, dx, dy in [('Left', -1, 0), ('Right', 1, 0), ('Up', 0, -1), ('Down', 0, 1)]:
            self.cv.bind(f'<{k}>', lambda e, dx=dx, dy=dy: self.nudge(dx, dy, 2))
            self.cv.bind(f'<Shift-{k}>', lambda e, dx=dx, dy=dy: self.nudge(dx, dy, 10))
        ab = ttk.Frame(left); ab.pack(fill='x', pady=(8, 0))
        ttk.Label(ab, text='Căn thẳng:').pack(side='left')
        for txt, mode, tip in (('⇤ Đầu chữ', 'text_left', 'đầu chữ'), ('Cuối chữ ⇥', 'text_right', 'cuối chữ'),
                               ('▏Mép trái', 'box_left', 'mép trái nền'), ('Giữa', 'center', 'tâm'),
                               ('Mép phải▕', 'box_right', 'mép phải nền')):
            ttk.Button(ab, text=txt, width=len(txt) + 1, command=lambda m=mode: self.align_lines(m)).pack(side='left', padx=1)
        ttk.Button(ab, text='Chia đều dọc', width=12, command=self.distribute_v).pack(side='left', padx=(6, 1))
        self.v_ruler = tk.BooleanVar(value=bool(self.cfg.get('show_ruler', True)))
        ttk.Checkbutton(ab, text='Thước', variable=self.v_ruler, command=self.toggle_ruler).pack(side='left', padx=(6, 0))
        ttk.Button(ab, text='Xóa gióng', width=9, command=self.clear_guides).pack(side='left', padx=(4, 0))
        self.pos_info = ttk.Label(left, text='', style='Muted.TLabel'); self.pos_info.pack(anchor='w')
        bar = ttk.Frame(left); bar.pack(fill='x', pady=8)
        ttk.Button(bar, text='Xếp lại tự động', command=self.relayout).pack(side='left')
        ttk.Button(bar, text='Thêm dòng', command=self.add_line).pack(side='left', padx=6)
        ttk.Button(bar, text='Xóa dòng đang chọn', command=self.del_line).pack(side='left')
        ttk.Button(bar, text='Ưng rồi, xem thumbnail →', style='Accent.TButton', command=lambda: self.goto('image')).pack(side='right')

        mf = ttk.LabelFrame(left, text='Mẫu bố cục'); mf.pack(fill='x', pady=(0, 4))
        r1 = ttk.Frame(mf); r1.pack(fill='x', padx=6, pady=(6, 2))
        ttk.Button(r1, text='Tải ảnh mẫu…', command=self.pick_sample).pack(side='left')
        self.ai_sample_btn = ttk.Button(r1, text='AI đọc ảnh mẫu → xếp bố cục', command=self.ai_sample)
        self.ai_sample_btn.pack(side='left', padx=6)
        self.canva_btn = ttk.Button(r1, text='Lấy bố cục từ Canva…', command=self.canva_layout)
        self.canva_btn.pack(side='left')
        self.v_ghost, self.v_ghost_a = tk.BooleanVar(value=False), tk.IntVar(value=40)
        ttk.Checkbutton(r1, text='Hiện mờ ảnh mẫu', variable=self.v_ghost,
                        command=lambda: self.draw_layout(light=True)).pack(side='left', padx=(10, 2))
        ttk.Scale(r1, from_=10, to=90, variable=self.v_ghost_a, length=110,
                  command=lambda v: self.schedule_draw()).pack(side='left')
        self.sample_info = ttk.Label(r1, text='', style='Muted.TLabel'); self.sample_info.pack(side='left', padx=8)
        r2 = ttk.Frame(mf); r2.pack(fill='x', padx=6, pady=(2, 6))
        ttk.Label(r2, text='Mẫu đã lưu:').pack(side='left')
        self.v_tpl = tk.StringVar()
        self.cb_tpl = ttk.Combobox(r2, textvariable=self.v_tpl, state='readonly', width=28)
        self.cb_tpl.pack(side='left', padx=4)
        ttk.Button(r2, text='Áp dụng', command=self.apply_saved_tpl).pack(side='left')
        ttk.Button(r2, text='Lưu bố cục này làm mẫu…', command=self.save_tpl).pack(side='left', padx=6)
        ttk.Button(r2, text='Xóa mẫu', command=self.del_tpl).pack(side='left')
        r3 = ttk.Frame(mf); r3.pack(fill='x', padx=6, pady=(0, 4))
        self.MIX = 'Trộn nhiều AI (mỗi đợt 1 AI)'
        self.ai_suggest_btn = ttk.Button(r3, text='🤖 AI đề xuất khuôn', style='Accent.TButton', command=self.ai_suggest)
        self.ai_suggest_btn.pack(side='left', padx=(0, 4))
        self.v_sug_ai = tk.StringVar(value=self.cfg.get('ai_de_xuat') or '')
        self.cb_sug_ai = ttk.Combobox(r3, textvariable=self.v_sug_ai, state='readonly', width=24)
        self.cb_sug_ai.pack(side='left', padx=2)
        ttk.Label(r3, text='số').pack(side='left', padx=(4, 0))
        self.v_sug_n = tk.StringVar(value=str(self.cfg.get('so_khuon', 50)))
        cbn = ttk.Combobox(r3, textvariable=self.v_sug_n, state='readonly', width=3, values=['9', '15', '20', '30', '50'])
        cbn.pack(side='left', padx=2)
        for w in (self.cb_sug_ai, cbn):
            w.bind('<<ComboboxSelected>>', lambda e: self.save_sug_opts())
        ttk.Button(r3, text='↺ Xem lại', command=self.review_suggestions).pack(side='left', padx=(8, 2))
        ttk.Button(r3, text='📋 Dán', width=7, command=lambda: self.paste_ai('suggest')).pack(side='left', padx=2)
        r4 = ttk.Frame(mf); r4.pack(fill='x', padx=6, pady=(0, 6))
        ttk.Button(r4, text='★ Làm mẫu mặc định cho kênh này', command=self.set_channel_tpl).pack(side='left')
        self.ch_tpl_info = ttk.Label(r4, text='', style='Muted.TLabel', wraplength=480); self.ch_tpl_info.pack(side='left', padx=8)

        side = ttk.Frame(body); side.pack(side='left', fill='y', padx=(14, 0))
        f1 = ttk.LabelFrame(side, text='Các dòng'); f1.pack(fill='x')
        self.lb = tk.Listbox(f1, height=7, exportselection=False, font=(UI, 10), activestyle='none')
        self.lb.pack(fill='x', padx=6, pady=6)
        self.lb.bind('<<ListboxSelect>>', lambda e: self.pick_line(self.lb.curselection()[0]) if self.lb.curselection() else None)

        side_nb = ttk.Notebook(side); side_nb.pack(fill='x', pady=8)
        f2 = ttk.Frame(side_nb, padding=(0, 4)); side_nb.add(f2, text=' Dòng đang chọn ')
        self.v_ln = tk.StringVar()
        e = ttk.Entry(f2, textvariable=self.v_ln, font=(UI, 11)); e.pack(fill='x', padx=6, pady=(6, 2))
        self.e_ln = e; self._sel_rng = None
        for ev in ('<KeyRelease>', '<ButtonRelease-1>', '<B1-Motion>'):
            e.bind(ev, lambda _e: self.remember_sel())
        self.v_ln.trace_add('write', lambda *a: self.edit_line('text', self.v_ln.get()))
        rr = tk.Frame(f2); rr.pack(fill='x', padx=6, pady=(0, 2))
        tk.Label(rr, text='Bôi đen chữ rồi tô:', font=(UI, 9)).pack(side='left')
        for col in ((255, 230, 0), (255, 255, 255), (230, 30, 30), (0, 0, 0), (30, 136, 229), (0, 200, 83), (255, 109, 0)):
            tk.Button(rr, bg=hexc(col), activebackground=hexc(col), width=1, relief='raised', bd=1, takefocus=0,
                      command=lambda c=col: self.style_sel(fg=c)).pack(side='left', padx=1)
        rr2 = tk.Frame(f2); rr2.pack(fill='x', padx=6, pady=(0, 4))
        tk.Button(rr2, text='Màu khác…', takefocus=0, command=self.style_sel_pick).pack(side='left', padx=(0, 3))
        tk.Button(rr2, text='A−', width=3, takefocus=0, command=lambda: self.style_sel(k_mul=1 / 1.15)).pack(side='left')
        tk.Button(rr2, text='A+', width=3, takefocus=0, command=lambda: self.style_sel(k_mul=1.15)).pack(side='left', padx=3)
        tk.Button(rr2, text='Bỏ tô riêng', takefocus=0, command=lambda: self.style_sel(clear=True)).pack(side='left', padx=3)
        self.sel_info = ttk.Label(rr2, text='', style='Muted.TLabel'); self.sel_info.pack(side='left', padx=4)
        self.v_size, self.v_w, self.v_h = tk.IntVar(), tk.IntVar(), tk.IntVar()
        self.lab_size = ttk.Label(f2, text='Cỡ chữ'); self.lab_size.pack(anchor='w', padx=6)
        ttk.Scale(f2, from_=12, to=260, variable=self.v_size, command=lambda v: self.edit_line('size', int(float(v)))).pack(fill='x', padx=6)
        self.lab_w = ttk.Label(f2, text='Bề ngang nền'); self.lab_w.pack(anchor='w', padx=6)
        ttk.Scale(f2, from_=40, to=1280, variable=self.v_w, command=lambda v: self.edit_line('w', int(float(v)))).pack(fill='x', padx=6)
        self.lab_h = ttk.Label(f2, text='Chiều cao nền'); self.lab_h.pack(anchor='w', padx=6)
        ttk.Scale(f2, from_=20, to=500, variable=self.v_h, command=lambda v: self.edit_line('h', int(float(v)))).pack(fill='x', padx=6)
        self.v_rot = tk.DoubleVar(value=0.0)
        rr = ttk.Frame(f2); rr.pack(fill='x', padx=6)
        self.lab_rot = ttk.Label(rr, text='Độ nghiêng  0°'); self.lab_rot.pack(side='left')
        ttk.Button(rr, text='Thẳng lại', width=9, command=lambda: (self.v_rot.set(0), self.edit_line('rot', 0))).pack(side='right')
        ttk.Scale(f2, from_=-45, to=45, variable=self.v_rot,
                  command=lambda v: self.edit_line('rot', round(float(v), 1))).pack(fill='x', padx=6)
        srow = tk.Frame(f2); srow.pack(anchor='w', padx=6, pady=(2, 2))
        self.style_btns = {}
        for key, txt, fnt in (('b', 'B  Đậm', (UI, 10, 'bold')), ('i', 'I  Nghiêng', (UI, 10, 'italic')),
                              ('u', 'U  Gạch chân', (UI, 10, 'underline'))):
            b = tk.Button(srow, text=txt, font=fnt, relief='raised', bd=1, padx=6, width=10,
                          command=lambda k=key: self.toggle_style(k))
            b.pack(side='left', padx=(0, 3)); self.style_btns[key] = b
        crow2 = ttk.Frame(f2); crow2.pack(anchor='w', padx=6, pady=(0, 0))
        self.v_caps, self.v_hug = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        ttk.Checkbutton(crow2, text='IN HOA', variable=self.v_caps,
                        command=lambda: self.edit_line('caps', self.v_caps.get())).pack(side='left')
        ttk.Checkbutton(crow2, text='Nền ôm theo chữ', variable=self.v_hug,
                        command=lambda: self.edit_line('hug', self.v_hug.get())).pack(side='left', padx=(10, 0))
        ttk.Label(crow2, text='Ctrl+B/I/U', style='Muted.TLabel').pack(side='left', padx=(10, 0))
        g3 = ttk.Frame(f2); g3.pack(fill='x', padx=6, pady=(2, 0)); g3.columnconfigure(1, weight=1)
        ttk.Label(g3, text='Vị trí chữ').grid(row=0, column=0, sticky='w', padx=(0, 4))
        self.v_lalign = tk.StringVar()
        cba = ttk.Combobox(g3, textvariable=self.v_lalign, state='readonly', values=[INHERIT] + list(T.ALIGNS.values()))
        cba.grid(row=0, column=1, sticky='we', pady=1)
        cba.bind('<<ComboboxSelected>>', lambda e: self.edit_line('align', self.align_key(self.v_lalign.get())))
        ttk.Label(g3, text='Font').grid(row=1, column=0, sticky='w', padx=(0, 4))
        self.v_lfont = tk.StringVar()
        self.cb_lfont = ttk.Combobox(g3, textvariable=self.v_lfont, state='readonly', height=20, values=[INHERIT, T.DEFAULT_FONT])
        self.cb_lfont.grid(row=1, column=1, sticky='we', pady=1)
        self.cb_lfont.bind('<<ComboboxSelected>>', lambda e: self.edit_line(
            'font', '' if self.v_lfont.get() == INHERIT else self.font_key(self.v_lfont.get())))
        ttk.Label(g3, text='Nền').grid(row=2, column=0, sticky='w', padx=(0, 4))
        self.v_lbg = tk.StringVar()
        cbl = ttk.Combobox(g3, textvariable=self.v_lbg, state='readonly', values=[INHERIT] + list(BG_NAMES.values()))
        cbl.grid(row=2, column=1, sticky='we', pady=1)
        cbl.bind('<<ComboboxSelected>>', lambda e: self.edit_line('bg', self.bg_key(self.v_lbg.get())))
        ttk.Label(f2, text='Màu chữ / nền').pack(anchor='w', padx=6, pady=(1, 0))
        self.pal_frame = tk.Frame(f2); self.pal_frame.pack(anchor='w', padx=6, pady=(1, 2))
        crow = tk.Frame(f2); crow.pack(anchor='w', padx=6, pady=(0, 2))
        self.color_btns = {}
        for key, txt in (('fg', 'Màu chữ'), ('bgc', 'Màu nền'), ('sc', 'Màu viền')):
            b = tk.Button(crow, text=txt, font=(UI, 9, 'bold'), relief='raised', bd=1, padx=4,
                          command=lambda k=key: self.pick_color(k))
            b.pack(side='left', padx=(0, 3)); self.color_btns[key] = b
        ttk.Button(crow, text='Áp cho mọi dòng', command=self.colors_to_all).pack(side='left', padx=(4, 0))
        self.v_nosc = tk.BooleanVar(value=False)
        ttk.Checkbutton(f2, text='Không viền chữ', variable=self.v_nosc,
                        command=lambda: self.edit_line('no_sc', self.v_nosc.get())).pack(anchor='w', padx=6, pady=(0, 4))

        f3 = ttk.Frame(side_nb, padding=(0, 4)); side_nb.add(f3, text=' Cả khung ')
        self.v_col, self.v_dark = tk.IntVar(value=427), tk.IntVar(value=150)
        self.lab_col = ttk.Label(f3, text='Cột chữ rộng'); self.lab_col.pack(anchor='w', padx=6, pady=(6, 0))
        sc = ttk.Scale(f3, from_=300, to=640, variable=self.v_col,
                       command=lambda v: self.lab_col.config(text=f'Cột chữ rộng  {int(float(v))}px'))
        sc.pack(fill='x', padx=6); sc.bind('<ButtonRelease-1>', lambda e: self.set_G('col', int(self.v_col.get()), relayout=True))
        self.lab_dark = ttk.Label(f3, text='Làm tối sau chữ'); self.lab_dark.pack(anchor='w', padx=6)
        ttk.Scale(f3, from_=0, to=230, variable=self.v_dark, command=lambda v: self.set_G('dark', int(float(v)))).pack(fill='x', padx=6)
        ttk.Label(f3, text='Bảng màu').pack(anchor='w', padx=6, pady=(4, 0))
        self.v_pal = tk.StringVar()
        cb = ttk.Combobox(f3, textvariable=self.v_pal, values=list(PAL_NAMES.values()), state='readonly')
        cb.pack(fill='x', padx=6); cb.bind('<<ComboboxSelected>>', lambda e: self.set_G('pal', self.pal_key(self.v_pal.get())))
        ttk.Label(f3, text='Font chữ').pack(anchor='w', padx=6, pady=(4, 0))
        self.v_font = tk.StringVar()
        self.cb_font = ttk.Combobox(f3, textvariable=self.v_font, state='readonly', height=20, values=[T.DEFAULT_FONT])
        self.cb_font.pack(fill='x', padx=6)
        self.cb_font.bind('<<ComboboxSelected>>', lambda e: self.set_G('font', self.font_key(self.v_font.get())))
        ttk.Label(f3, text='Nền chữ').pack(anchor='w', padx=6, pady=(4, 0))
        self.v_bg = tk.StringVar()
        cbg = ttk.Combobox(f3, textvariable=self.v_bg, state='readonly', values=list(BG_NAMES.values()))
        cbg.pack(fill='x', padx=6, pady=(0, 6))
        cbg.bind('<<ComboboxSelected>>', lambda e: self.set_G('bg', self.bg_key(self.v_bg.get()) or 'co'))
        ttk.Label(f3, text='Vị trí chữ trong nền').pack(anchor='w', padx=6, pady=(4, 0))
        self.v_align = tk.StringVar()
        cga = ttk.Combobox(f3, textvariable=self.v_align, state='readonly', values=list(T.ALIGNS.values()))
        cga.pack(fill='x', padx=6, pady=(0, 6))
        cga.bind('<<ComboboxSelected>>', lambda e: self.set_G('align', self.align_key(self.v_align.get()) or 'giua'))
        ttk.Button(f3, text='Thẳng lại mọi dòng', command=self.unrotate_all).pack(anchor='w', padx=6, pady=(0, 6))
        ttk.Label(f3, text='Kiểu chữ cho MỌI dòng').pack(anchor='w', padx=6, pady=(4, 0))
        arow = ttk.Frame(f3); arow.pack(anchor='w', padx=6, pady=(2, 6))
        for key, txt in (('b', 'Đậm'), ('i', 'Nghiêng'), ('u', 'Gạch chân')):
            ttk.Button(arow, text=f'{txt}: bật', width=12, command=lambda k=key: self.style_all(k, True)).pack(side='left', padx=(0, 2))
        arow2 = ttk.Frame(f3); arow2.pack(anchor='w', padx=6, pady=(0, 6))
        for key, txt in (('b', 'Đậm'), ('i', 'Nghiêng'), ('u', 'Gạch chân')):
            ttk.Button(arow2, text=f'{txt}: tắt', width=12, command=lambda k=key: self.style_all(k, False)).pack(side='left', padx=(0, 2))
        self._drag = None; self._syncing = False
        self.refresh_tpls()
        self.cb_sug_ai['values'] = self.sug_ai_values()
        if self.v_sug_ai.get() not in self.cb_sug_ai['values']:
            tv = getattr(self, 'text_ai', None)
            self.v_sug_ai.set(tv.get() if tv is not None and tv.get() else (self.cb_sug_ai['values'] or [''])[0])

    @staticmethod
    def align_key(name):
        return next((k for k, v in T.ALIGNS.items() if v == name), '')

    def toggle_style(self, key):
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return
        self.edit_line(key, not self.layout['lines'][self.sel].get(key))
        self.sync_style_btns()
        return 'break'

    def style_all(self, key, on):
        if not self.need_pkg(): return
        G = self.layout['G']
        for l in self.layout['lines']:
            if on: l[key] = True
            else: l.pop(key, None)
            if key == 'b':
                l['size'] = T.fit_size(l, G, start=int(l['h'] * 0.95))
        self.draw_layout(); self.schedule_save(); self.sync_style_btns()

    def sync_style_btns(self):
        if not hasattr(self, 'style_btns'): return
        lines = self.layout['lines'] if self.layout else []
        l = lines[self.sel] if 0 <= self.sel < len(lines) else {}
        for k, b in self.style_btns.items():
            on = bool(l.get(k))
            b.config(relief='sunken' if on else 'raised', bg=GOLD if on else '#e8e8e8', activebackground=GOLD if on else '#f4f4f4')

    def unrotate_all(self):
        if not self.layout: return
        for l in self.layout['lines']: l.pop('rot', None)
        self.draw_layout(); self.schedule_save()

    @staticmethod
    def pal_key(name):
        return next((k for k, v in PAL_NAMES.items() if v == name), 'do-den-vang')

    def photo(self):
        key = self.img or ''
        if key not in self._photo_cache:
            self._photo_cache.clear()
            try:
                self._photo_cache[key] = T.load_photo(self.img)
            except Exception as e:
                self.log(f'Không đọc được ảnh: {e}')
                self._photo_cache[key] = T.load_photo(None)
        return self._photo_cache[key]

    def shaded(self):
        G = self.layout['G']; side = G.get('side', 'left'); key = (self.img or '', G['col'], G['dark'], side, G.get('shade'))
        if getattr(self, '_shade_key', None) != key:
            self._shade = T.add_shade(self.photo(), G['col'], G['dark'], side, G.get('shade')); self._shade_key = key
        return self._shade

    def draw_layout(self, light=False):
        if not self.layout:
            self.cv.itemconfigure(self.cv_sel, state='hidden'); return
        im = T.compose(self.shaded(), self.layout).resize((PW, PH), Image.BILINEAR)
        g = self.ghost_img() if self.v_ghost.get() else None
        if g is not None:
            im = Image.blend(im.convert('RGB'), g, max(0.0, min(0.9, self.v_ghost_a.get() / 100)))
        self._tkimg = ImageTk.PhotoImage(im)
        self.cv.itemconfigure(self.cv_img, image=self._tkimg)
        self.draw_guides()
        self.draw_sel()
        if not light:
            self.sync_side()

    def size_labels(self, l):
        self.lab_size.config(text=f"Cỡ chữ  {int(l['size'])}px")
        self.lab_w.config(text=f"Bề ngang nền  {int(l['w'])}px")
        self.lab_h.config(text=f"Chiều cao nền  {int(l['h'])}px")

    @staticmethod
    def handle_pts(l):
        a = math.radians(-float(l.get('rot', 0) or 0)); ca, sa = math.cos(a), math.sin(a)
        hw, hh = l['w'] / 2, l['h'] / 2
        loc = {'nw': (-hw, -hh), 'n': (0, -hh), 'ne': (hw, -hh), 'e': (hw, 0),
               'se': (hw, hh), 's': (0, hh), 'sw': (-hw, hh), 'w': (-hw, 0)}
        return {k: ((l['cx'] + x * ca - y * sa) / SC, (l['cy'] + x * sa + y * ca) / SC) for k, (x, y) in loc.items()}

    def draw_sel(self):
        lines = self.layout['lines']
        if 0 <= self.sel < len(lines):
            l = lines[self.sel]
            pts = [v / SC for xy in T.line_corners(l) for v in xy]
            self.cv.coords(self.cv_sel, *pts)
            self.cv.itemconfigure(self.cv_sel, state='normal'); self.cv.tag_raise(self.cv_sel)
            hx, hy = [v / SC for v in T.rot_handle(l)]
            tx, ty = self.handle_pts(l)['s' if T.handle_below(dict(l, rot=0)) else 'n']
            self.cv.coords(self.cv_rotln, tx, ty, hx, hy)
            self.cv.coords(self.cv_rot, hx - 7, hy - 7, hx + 7, hy + 7)
            for it in (self.cv_rotln, self.cv_rot):
                self.cv.itemconfigure(it, state='normal'); self.cv.tag_raise(it)
            for k, (hx, hy) in self.handle_pts(lines[self.sel]).items():
                r = HS if len(k) == 2 else HS - 1
                self.cv.coords(self.cv_hdl[k], hx - r, hy - r, hx + r, hy + r)
                self.cv.itemconfigure(self.cv_hdl[k], state='normal'); self.cv.tag_raise(self.cv_hdl[k])
        else:
            self.cv.itemconfigure(self.cv_sel, state='hidden')
            for h in list(self.cv_hdl.values()) + [self.cv_rot, self.cv_rotln]: self.cv.itemconfigure(h, state='hidden')

    def hit_handle(self, e):
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return None
        for k, (hx, hy) in self.handle_pts(self.layout['lines'][self.sel]).items():
            if abs(e.x - hx) <= HS + 3 and abs(e.y - hy) <= HS + 3:
                return k
        return None

    def hit_rot(self, e):
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return False
        return T.hit_rot_handle(self.layout['lines'][self.sel], e.x * SC, e.y * SC, r=12 * SC)

    def line_at(self, e):
        x, y = e.x * SC, e.y * SC
        for i in range(len(self.layout['lines']) - 1, -1, -1):
            if T.hit_line(self.layout['lines'][i], x, y):
                return i
        return None

    def cv_hover(self, e):
        if self._drag or self._resize or self._rotating or not self.layout: return
        h = self.hit_handle(e)
        if self.hit_rot(e):
            cur = 'exchange'
        elif self.v_ruler.get() and (e.y <= self.RULER or e.x <= self.RULER):
            cur = 'plus'
        elif self.guide_at(e) is not None and self.line_at(e) is None:
            cur = 'sb_h_double_arrow' if self.guide_at(e)[0] == 'x' else 'sb_v_double_arrow'
        else:
            cur = CURSORS[h] if h else ('fleur' if self.line_at(e) is not None else 'arrow')
        try:
            self.cv.config(cursor=cur)
        except tk.TclError:
            self.cv.config(cursor='fleur')

    def cv_wheel(self, e, step):
        if not self.layout: return
        i = self.line_at(e)
        if i is None: return
        if i != self.sel: self.sel = i
        l = self.layout['lines'][i]
        if e.state & 0x0001:                                   # Shift: bề ngang nền
            l['w'] = int(max(40, min(T.W * 1.5, l['w'] + step * 12)))
        elif e.state & 0x0004:                                 # Ctrl: chiều cao nền
            l['h'] = int(max(20, min(T.H, l['h'] + step * 6)))
        else:                                                  # cỡ chữ
            l['size'] = int(max(12, min(300, l['size'] + step * 3)))
        self.draw_layout(); self.schedule_save()
        return 'break'

    def do_resize(self, e):
        h, mx0, my0, o = self._resize
        l = self.layout['lines'][self.sel]
        mx, my = e.x * SC, e.y * SC
        if len(h) == 2:                                        # góc: phóng to / thu nhỏ quanh tâm
            d0 = max(8.0, math.hypot(mx0 - o['cx'], my0 - o['cy']))
            k = max(0.15, min(6.0, math.hypot(mx - o['cx'], my - o['cy']) / d0))
            only_text, only_bg = e.state & 0x0001, e.state & 0x0004
            l['size'] = o['size'] if only_bg else int(max(12, min(300, o['size'] * k)))
            if only_text:
                l['w'], l['h'] = o['w'], o['h']
            else:
                l['w'] = int(max(40, min(T.W * 1.5, o['w'] * k))); l['h'] = int(max(20, min(T.H, o['h'] * k)))
        else:                                                  # cạnh: tính theo trục của dòng (kể cả khi đã xoay)
            r = math.radians(float(o.get('rot', 0) or 0))
            dx, dy = mx - o['cx'], my - o['cy']
            lx, ly = dx * math.cos(r) - dy * math.sin(r), dx * math.sin(r) + dy * math.cos(r)
            ca, sa = math.cos(-r), math.sin(-r)
            if h in ('e', 'w'):                                # cạnh trái/phải: bề ngang nền, giữ cạnh đối diện
                a, b = -o['w'] / 2, o['w'] / 2
                if h == 'e': b = max(a + 40, lx)
                else: a = min(b - 40, lx)
                m = (a + b) / 2
                l['w'], l['cx'], l['cy'] = int(b - a), o['cx'] + m * ca, o['cy'] + m * sa
            else:                                              # cạnh trên/dưới: chiều cao nền
                a, b = -o['h'] / 2, o['h'] / 2
                if h == 's': b = max(a + 20, ly)
                else: a = min(b - 20, ly)
                m = (a + b) / 2
                l['h'], l['cx'], l['cy'] = int(b - a), o['cx'] - m * sa, o['cy'] + m * ca
        self.size_labels(l); self.draw_sel(); self.schedule_draw()

    def sync_side(self):
        self._syncing = True
        G, lines = self.layout['G'], self.layout['lines']
        self.lb.delete(0, 'end')
        for l in lines: self.lb.insert('end', l['text'] or '(trống)')
        if 0 <= self.sel < len(lines):
            self.lb.selection_set(self.sel); l = lines[self.sel]
            if self.focus_get() is None or str(self.focus_get()).find('entry') < 0:
                self.v_ln.set(l['text'])
            self.v_size.set(int(l['size'])); self.v_w.set(int(l['w'])); self.v_h.set(int(l['h']))
            self.size_labels(l)
        for w in self.pal_frame.winfo_children(): w.destroy()
        cols = T.PALETTES.get(G['pal'], T.PALETTES['do-den-vang'])
        for k, (fg, bg) in enumerate(cols):
            on = 0 <= self.sel < len(lines) and int(lines[self.sel].get('pal', 0)) % len(cols) == k
            tk.Button(self.pal_frame, text='Aa', bg=hexc(bg), fg=hexc(fg), activebackground=hexc(bg), activeforeground=hexc(fg),
                      font=(UI, 10, 'bold'), width=3, relief='sunken' if on else 'raised', bd=3 if on else 1,
                      command=lambda k=k: self.edit_line('pal', k)).pack(side='left', padx=2)
        if 0 <= self.sel < len(lines):
            for key, (fgc, bgc, sc) in [(k, self.line_colors(lines[self.sel])) for k in ('x',)]:
                for k, rgb in (('fg', fgc), ('bgc', bgc), ('sc', sc)):
                    light = sum(rgb) > 380
                    self.color_btns[k].config(bg=hexc(rgb), activebackground=hexc(rgb),
                                              fg='#000' if light else '#fff', activeforeground='#000' if light else '#fff')
        self.v_col.set(G['col']); self.lab_col.config(text=f"Cột chữ rộng  {G['col']}px")
        self.v_dark.set(G['dark']); self.lab_dark.config(text=f"Làm tối sau chữ  {round(G['dark'] / 2.55)}%")
        self.v_pal.set(PAL_NAMES.get(G['pal'], G['pal']))
        self.v_font.set(self.font_name(G.get('font')))
        self.v_bg.set(BG_NAMES.get(T.bg_style(G), BG_NAMES['co']))
        self.v_align.set(T.ALIGNS[T.text_align(G)])
        if 0 <= self.sel < len(lines):
            l = lines[self.sel]
            self.v_lfont.set(self.font_name(l['font']) if l.get('font') else INHERIT)
            self.v_lbg.set(BG_NAMES.get(l.get('bg'), INHERIT))
            self.v_nosc.set(bool(l.get('no_sc')))
            self.v_rot.set(float(l.get('rot', 0) or 0)); self.lab_rot.config(text=f"Độ nghiêng  {float(l.get('rot', 0) or 0):g}°")
            self.v_lalign.set(T.ALIGNS.get(l.get('align'), INHERIT))
            self.sync_style_btns()
            self.v_caps.set(bool(l.get('caps'))); self.v_hug.set(bool(l.get('hug')))
            self.color_btns['sc'].config(text='Không viền' if l.get('no_sc') else 'Màu viền')
        self.update_sample_info()
        self._syncing = False

    def line_colors(self, l):
        cols = T.PALETTES.get(self.layout['G'].get('pal'), T.PALETTES['do-den-vang'])
        fg, bg = cols[int(l.get('pal', 0)) % len(cols)]
        return (tuple(l['fg']) if l.get('fg') else fg, tuple(l['bgc']) if l.get('bgc') else bg,
                tuple(l['sc']) if l.get('sc') else (0, 0, 0))

    def remember_sel(self):
        try:
            if self.e_ln.selection_present():
                self._sel_rng = (self.e_ln.index('sel.first'), self.e_ln.index('sel.last'))
                self.sel_info.config(text=f'đang chọn {self._sel_rng[1] - self._sel_rng[0]} ký tự')
                if self.layout and 0 <= self.sel < len(self.layout['lines']):
                    self.show_ratio(self.layout['lines'][self.sel], self._sel_rng)
                return
        except tk.TclError:
            pass

    def style_sel(self, fg=None, k_mul=None, clear=False):
        """Tô màu / đổi cỡ phần chữ đang bôi đen trong ô chữ của dòng."""
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return
        l = self.layout['lines'][self.sel]
        try:
            rng = (self.e_ln.index('sel.first'), self.e_ln.index('sel.last')) if self.e_ln.selection_present() else self._sel_rng
        except tk.TclError:
            rng = self._sel_rng
        if not rng or rng[0] == rng[1]:
            if clear:
                l.pop('spans', None); self.draw_layout(); self.schedule_save(); self.sel_info.config(text='đã bỏ tô cả dòng'); return
            messagebox.showinfo('Chưa bôi đen chữ', 'Bôi đen (kéo chuột chọn) phần chữ trong ô chữ của dòng, rồi bấm màu hoặc A+ / A−.'); return
        T.style_range(l, rng[0], rng[1], fg=fg, k_mul=k_mul, clear=clear)
        if k_mul or clear:                              # chỉ đoạn đang chọn đổi cỡ, phần còn lại GIỮ NGUYÊN cỡ
            self.widen_to_fit(l)                        # nền tự nới ra cho vừa, không thu nhỏ chữ khác
        self.show_ratio(l, rng)
        self.draw_layout(); self.schedule_save()
        self.e_ln.focus_set()
        try:
            self.e_ln.selection_range(rng[0], rng[1])
        except tk.TclError:
            pass

    def widen_to_fit(self, l):
        """Nới bề ngang nền cho vừa chữ (giữ mép theo kiểu căn), thay vì thu nhỏ cỡ chữ."""
        G = self.layout['G']
        need = T.line_width(l, G) + 2 * T._pad(T.bg_style(G, l)) + 24
        if need <= l['w']: return
        new = int(min(T.W * 1.5, need)); grow = new - l['w']
        a = T.text_align(G, l)
        if a == 'trai': l['cx'] += grow / 2
        elif a == 'phai': l['cx'] -= grow / 2
        l['w'] = new
        left, right = l['cx'] - new / 2, l['cx'] + new / 2       # không cho nền lòi ra ngoài khung
        if new <= T.W:
            if left < 0: l['cx'] -= left
            elif right > T.W: l['cx'] -= right - T.W
        self.log(f'Nới nền dòng {self.sel + 1} ra {new}px cho vừa chữ (cỡ các chữ khác giữ nguyên).')

    def show_ratio(self, l, rng=None):
        if not hasattr(self, 'sel_info'): return
        n = len(l.get('text') or '')
        if not rng or rng[0] == rng[1]:
            self.sel_info.config(text=''); return
        _, k = T.char_styles(l, n)
        ks = sorted(set(round(x, 2) for x in k[rng[0]:rng[1]]))
        z = int(l['size'])
        self.sel_info.config(text=('cỡ ' + ' / '.join(f'{int(z * x)}px (×{x:g})' for x in ks[:2])) if ks else '')

    def style_sel_pick(self):
        rng = self._sel_rng
        rgb, _ = colorchooser.askcolor(title='Màu cho phần chữ đang chọn', parent=self)
        if rgb:
            self._sel_rng = rng
            self.style_sel(fg=tuple(int(v) for v in rgb))

    def pick_color(self, key):
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return
        l = self.layout['lines'][self.sel]
        cur = dict(zip(('fg', 'bgc', 'sc'), self.line_colors(l)))[key]
        title = {'fg': 'Chọn màu chữ', 'bgc': 'Chọn màu nền chữ', 'sc': 'Chọn màu viền chữ'}[key]
        rgb, _ = colorchooser.askcolor(color=hexc(cur), title=title, parent=self)
        if not rgb: return
        l[key] = [int(v) for v in rgb]
        if key == 'sc': l.pop('no_sc', None)                 # chọn màu viền thì bật lại viền
        self.draw_layout(); self.schedule_save()

    def colors_to_all(self):
        if not self.layout or not 0 <= self.sel < len(self.layout['lines']): return
        src = self.layout['lines'][self.sel]
        fg, bg, sc = self.line_colors(src)
        for l in self.layout['lines']:
            l['fg'], l['bgc'], l['sc'] = list(fg), list(bg), list(sc)
            if src.get('no_sc'): l['no_sc'] = True
            else: l.pop('no_sc', None)
        self.draw_layout(); self.schedule_save()

    def pick_line(self, i):
        self.sel = i; self.draw_layout(); self.cv.focus_set()

    def schedule_save(self):
        if self._save_job: self.after_cancel(self._save_job)
        def go():
            self._save_job = None
            if self.d:
                self.d['bo_cuc'] = self.layout
                self.d['chu_thumbnail'] = [l['text'] for l in self.layout['lines'] if l['text'].strip()]
                self.save_pkg(rewrite=True); self.render_desc()
        self._save_job = self.after(600, go)

    def schedule_draw(self):
        if self._render_job: return
        def go():
            self._render_job = None; self.draw_layout(light=True)
        self._render_job = self.after(15, go)

    def edit_line(self, key, val):
        if self._syncing or not self.layout: return
        lines = self.layout['lines']
        if not 0 <= self.sel < len(lines): return
        l = lines[self.sel]
        if key == 'text' and l.get('spans'):
            l['spans'] = T.shift_spans(l.get('text', ''), val, l['spans']) or None
            if not l['spans']: l.pop('spans', None)
        if key in ('font', 'bg', 'no_sc', 'align', 'rot', 'b', 'i', 'u', 'caps', 'hug') and not val:
            l.pop(key, None)
        else:
            l[key] = val
        if key == 'pal':
            l.pop('fg', None); l.pop('bgc', None); l.pop('sc', None)
        if key in ('font', 'b', 'caps'):
            if l.get('spans'):                          # dòng có chữ to / nhỏ riêng: giữ cỡ, nới nền nếu cần
                self.widen_to_fit(l)
            else:
                l['size'] = T.fit_size(l, self.layout['G'], start=int(l['h'] * 0.95))
            self.draw_layout()
        elif key in ('bg', 'no_sc', 'align', 'i', 'u', 'hug'):
            self.draw_layout()
        elif key == 'rot':
            self.lab_rot.config(text=f"Độ nghiêng  {float(val or 0):g}°")
            self.draw_sel(); self.schedule_draw()
        elif key == 'text':
            self.lb.delete(self.sel); self.lb.insert(self.sel, val or '(trống)'); self.lb.selection_set(self.sel)
            self.draw_layout(light=True)
        elif key == 'pal':
            self.draw_layout()
        else:
            self.size_labels(l)
            self.schedule_draw()
        self.schedule_save()

    def set_G(self, key, val, relayout=False):
        if self._syncing or not self.layout: return
        self.layout['G'][key] = val
        if key == 'bg':
            self.layout['G']['brush'] = val == 'co'
        if key == 'font':
            T.refit(self.layout)
        if key == 'pal':
            for l in self.layout['lines']: l.pop('fg', None); l.pop('bgc', None); l.pop('sc', None)
        if key == 'dark': self.lab_dark.config(text=f'Làm tối sau chữ  {round(val / 2.55)}%')
        if relayout:
            self.relayout(keep_msg=True); return
        self.schedule_draw() if key == 'dark' else self.draw_layout()
        self.schedule_save()

    def relayout(self, keep_msg=False):
        if not self.need_pkg(): return
        texts = [l['text'] for l in self.layout['lines']] or self.d.get('chu_thumbnail', [])
        G = self.layout['G']
        old = self.layout['lines']
        self.layout['lines'] = T.auto_layout(texts, G['col'], G.get('font', 'roboto'), G.get('side', 'left'), T.bg_style(G))
        for o, l in zip(old, self.layout['lines']):              # giữ kiểu Đậm / Nghiêng / Gạch chân
            for k in ('b', 'i', 'u'):
                if o.get(k): l[k] = True
            if l.get('b'): l['size'] = T.fit_size(l, G, start=l['size'])
        self.sel = 0; self.draw_layout(); self.schedule_save()

    def add_line(self):
        if not self.need_pkg(): return
        lines = self.layout['lines']; l = lines[-1] if lines else None
        lines.append({'text': 'Dòng mới', 'cx': l['cx'] if l else T.col_center(self.layout['G']), 'cy': min(T.H - 50, l['cy'] + l['h']) if l else 80,
                      'size': l['size'] if l else 70, 'w': l['w'] if l else 427, 'h': l['h'] if l else 90,
                      'pal': len(lines) % 4, 'seed': len(lines) * 7 + 3,
                      **({k: True for k in ('b', 'i', 'u') if l and l.get(k)})})
        self.sel = len(lines) - 1; self.draw_layout(); self.schedule_save()

    def del_line(self):
        if not self.layout or len(self.layout['lines']) <= 1: return
        self.layout['lines'].pop(self.sel); self.sel = max(0, self.sel - 1)
        self.draw_layout(); self.schedule_save()

    # ---------------- thước, đường gióng, căn thẳng ----------------
    RULER = 16                                                 # bề dày thước (pixel trên khung xem trước)

    def guides(self):
        return self.layout['G'].setdefault('guides', []) if self.layout else []        # đường gióng DỌC (giá trị x)

    def guides_y(self):
        return self.layout['G'].setdefault('guides_y', []) if self.layout else []      # đường gióng NGANG (giá trị y)

    def clear_guides(self):
        if not self.layout: return
        self.layout['G']['guides'] = []; self.layout['G']['guides_y'] = []
        self.draw_guides(); self.schedule_save()

    def toggle_ruler(self):
        self.cfg['show_ruler'] = self.v_ruler.get()
        try:
            c = B.load_json('config.json'); c['show_ruler'] = self.v_ruler.get(); B.save_json('config.json', c)
        except Exception:
            pass
        self.draw_guides()

    def line_vspan(self, l):
        return l['cy'] - l['h'] / 2, l['cy'] + l['h'] / 2

    def draw_guides(self):
        self.cv.delete('ruler'); self.cv.delete('guide')
        if not self.layout: return
        x0, y0, x1, y1 = [v / SC for v in T.SAFE]              # khung an toàn: chữ và nền chỉ nằm trong khung này
        self.cv.create_rectangle(x0, y0, x1, y1, outline='#ffffff', width=1, dash=(3, 3), tags=('guide',))
        for gx in self.guides():                               # đường gióng dọc (xanh)
            x = gx / SC
            self.cv.create_line(x, 0, x, PH, fill='#19c3ff', width=1, dash=(6, 3), tags=('guide',))
        for gy in self.guides_y():                             # đường gióng ngang (hồng)
            y = gy / SC
            self.cv.create_line(0, y, PW, y, fill='#ff4fa3', width=1, dash=(6, 3), tags=('guide',))
        if not self.v_ruler.get():
            self.cv.tag_raise('guide'); return
        R = self.RULER
        self.cv.create_rectangle(0, 0, PW, R, fill='#1e2833', outline='', tags=('ruler',))
        self.cv.create_rectangle(0, 0, R, PH, fill='#1e2833', outline='', tags=('ruler',))
        lines = self.layout['lines']
        if 0 <= self.sel < len(lines):                         # vùng dòng đang chọn hiện trên CẢ 2 thước
            l = lines[self.sel]; G = self.layout['G']
            a, b = T.text_span(l, G); t, bt = self.line_vspan(l)
            self.cv.create_rectangle(max(R, (l['cx'] - l['w'] / 2) / SC), 0, (l['cx'] + l['w'] / 2) / SC, R,
                                     fill='#3a4a5c', outline='', tags=('ruler',))
            self.cv.create_rectangle(max(R, a / SC), R - 5, b / SC, R, fill=GOLD, outline='', tags=('ruler',))
            self.cv.create_rectangle(0, max(R, t / SC), R, bt / SC, fill='#3a4a5c', outline='', tags=('ruler',))
            self.cv.create_rectangle(R - 5, max(R, t / SC), R, bt / SC, fill=GOLD, outline='', tags=('ruler',))
            self.cv.create_line(l['cx'] / SC, 0, l['cx'] / SC, R, fill='#ff4fa3', tags=('ruler',))
            self.cv.create_line(0, l['cy'] / SC, R, l['cy'] / SC, fill='#ff4fa3', tags=('ruler',))
        for v in range(0, T.W + 1, 20):                         # vạch mỗi 20px, số mỗi 100px (theo khung 1280)
            x = v / SC; big = v % 100 == 0
            self.cv.create_line(x, R, x, R - (9 if big else 4), fill='#cfd8e3', tags=('ruler',))
            if big and 0 < v < T.W:
                self.cv.create_text(x + 2, 1, text=str(v), anchor='nw', fill='#cfd8e3', font=(UI, 7), tags=('ruler',))
        for v in range(0, T.H + 1, 20):
            y = v / SC; big = v % 100 == 0
            self.cv.create_line(R, y, R - (9 if big else 4), y, fill='#cfd8e3', tags=('ruler',))
            if big and 0 < v < T.H:
                self.cv.create_text(1, y + 2, text=str(v), anchor='nw', fill='#cfd8e3', font=(UI, 6), tags=('ruler',))
        self.cv.create_rectangle(0, 0, R, R, fill='#11181f', outline='', tags=('ruler',))
        self.cv.tag_raise('ruler'); self.cv.tag_raise('guide')
        self.show_pos()

    def show_pos(self):
        if not hasattr(self, 'pos_info'): return
        lines = self.layout['lines'] if self.layout else []
        if not (0 <= self.sel < len(lines)):
            self.pos_info.config(text=''); return
        l = lines[self.sel]; a, b = T.text_span(l, self.layout['G']); t, bt = self.line_vspan(l)
        self.pos_info.config(text=f'Dòng {self.sel + 1}:  ngang  đầu chữ {a:.0f} → cuối chữ {b:.0f}   |   '
                                  f'dọc  trên {t:.0f} → dưới {bt:.0f}  (tâm {l["cx"]:.0f}, {l["cy"]:.0f})')

    def guide_at(self, e):
        """('x', i) nếu chuột ở đường gióng dọc, ('y', i) nếu ở đường gióng ngang."""
        for i, gx in enumerate(self.guides()):
            if abs(e.x - gx / SC) <= 5:
                return ('x', i)
        for i, gy in enumerate(self.guides_y()):
            if abs(e.y - gy / SC) <= 5:
                return ('y', i)
        return None

    def snap_y(self, l, ny):
        """Kéo dòng chữ lên xuống: hít mép trên / mép dưới / tâm vào đường gióng ngang hoặc dòng khác."""
        TH = 10; hh = l['h'] / 2
        offs = {'mép trên': -hh, 'mép dưới': hh, 'tâm': 0}
        targets = [(gy, 'đường gióng') for gy in self.guides_y()]
        for i, o in enumerate(self.layout['lines']):
            if i == self.sel: continue
            t, b = self.line_vspan(o)
            targets += [(t, 'mép trên'), (b, 'mép dưới'), (o['cy'], 'tâm')]
        targets += [(T.H / 2, 'giữa khung')]
        best = None
        for name, off in offs.items():
            for ty, tname in targets:
                d = abs(ny + off - ty)
                if d < TH and (best is None or d < best[0]):
                    best = (d, ty - off, ty)
        return (best[1], best[2]) if best else (ny, None)

    def snap_x(self, l, nx):
        """Kéo dòng chữ: tự hít đầu chữ / cuối chữ / mép nền / tâm vào đường gióng hoặc dòng khác."""
        G = self.layout['G']; TH = 10
        tl, tr = T.text_span(l, G)
        offs = {'đầu chữ': tl - l['cx'], 'cuối chữ': tr - l['cx'], 'mép trái nền': -l['w'] / 2,
                'mép phải nền': l['w'] / 2, 'tâm': 0}
        targets = [(gx, 'đường gióng') for gx in self.guides()]
        for i, o in enumerate(self.layout['lines']):
            if i == self.sel: continue
            a, b = T.text_span(o, G)
            targets += [(a, 'đầu chữ'), (b, 'cuối chữ'), (o['cx'] - o['w'] / 2, 'mép trái nền'),
                        (o['cx'] + o['w'] / 2, 'mép phải nền'), (o['cx'], 'tâm')]
        targets += [(T.col_center(G), 'giữa cột chữ'), (T.W / 2, 'giữa khung')]
        best = None
        for name, off in offs.items():
            for tx, tname in targets:
                d = abs(nx + off - tx)
                if d < TH and (best is None or d < best[0]):
                    best = (d, tx - off, tx)
        return (best[1], best[2]) if best else (nx, None)

    def align_lines(self, mode):
        """Căn mọi dòng thẳng theo dòng đang chọn."""
        if not self.need_pkg() or not self.layout['lines']: return
        G, lines = self.layout['G'], self.layout['lines']
        ref = lines[self.sel if 0 <= self.sel < len(lines) else 0]
        if mode in ('text_left', 'text_right'):
            k = 0 if mode == 'text_left' else 1
            target = T.text_span(ref, G)[k]
            for l in lines:
                l['cx'] += target - T.text_span(l, G)[k]
        elif mode == 'box_left':
            for l in lines: l['cx'] = (ref['cx'] - ref['w'] / 2) + l['w'] / 2
        elif mode == 'box_right':
            for l in lines: l['cx'] = (ref['cx'] + ref['w'] / 2) - l['w'] / 2
        else:
            for l in lines: l['cx'] = ref['cx']
        self.draw_layout(); self.schedule_save()

    def distribute_v(self):
        """Chia đều khoảng cách dọc giữa các dòng (giữ dòng trên cùng và dưới cùng)."""
        if not self.need_pkg(): return
        lines = sorted(self.layout['lines'], key=lambda l: l['cy'])
        if len(lines) < 3: return
        top, bot = lines[0]['cy'], lines[-1]['cy']
        for i, l in enumerate(lines):
            l['cy'] = top + (bot - top) * i / (len(lines) - 1)
        self.draw_layout(); self.schedule_save()

    def cv_down(self, e):
        self.cv.focus_set()
        if not self.layout: return
        if self.v_ruler.get() and e.y <= self.RULER and e.x > self.RULER:      # thước ngang: nắm / thêm gióng dọc
            near = [i for i, g in enumerate(self.guides()) if abs(e.x - g / SC) <= 5]
            if not near:
                self.guides().append(round(e.x * SC)); near = [len(self.guides()) - 1]
            self._guide_drag = ('x', near[0]); self.draw_guides(); return
        if self.v_ruler.get() and e.x <= self.RULER and e.y > self.RULER:      # thước dọc: nắm / thêm gióng ngang
            near = [i for i, g in enumerate(self.guides_y()) if abs(e.y - g / SC) <= 5]
            if not near:
                self.guides_y().append(round(e.y * SC)); near = [len(self.guides_y()) - 1]
            self._guide_drag = ('y', near[0]); self.draw_guides(); return
        gi = self.guide_at(e)
        if gi is not None and self.line_at(e) is None and not self.hit_handle(e) and not self.hit_rot(e):
            self._guide_drag = gi; return
        if self.hit_rot(e):
            self._drag = self._resize = None
            self._rotating = {'below': T.handle_below(dict(self.layout['lines'][self.sel], rot=0))}
            return
        h = self.hit_handle(e)
        if h:
            self._drag = None
            self._resize = (h, e.x * SC, e.y * SC, dict(self.layout['lines'][self.sel]))
            return
        x, y = e.x * SC, e.y * SC
        i = self.line_at(e)
        if i is not None:
            l = self.layout['lines'][i]
            self.sel = i; self._drag = (x - l['cx'], y - l['cy'])
            self.draw_layout(); return
        self._drag = None

    def cv_move(self, e):
        if getattr(self, '_guide_drag', None) is not None:
            k, i = self._guide_drag
            if k == 'x': self.guides()[i] = round(e.x * SC)
            else: self.guides_y()[i] = round(e.y * SC)
            self.draw_guides(); return
        if self._rotating:
            l = self.layout['lines'][self.sel]
            l['rot'] = T.angle_from_drag(l, e.x * SC, e.y * SC, snap=not (e.state & 0x0001),   # giữ Shift: không hít góc
                                         below=self._rotating['below'])
            if not l['rot']: l.pop('rot', None)
            self.v_rot.set(float(l.get('rot', 0))); self.lab_rot.config(text=f"Độ nghiêng  {l.get('rot', 0):g}°")
            self.draw_sel(); self.schedule_draw(); return
        if self._resize:
            self.do_resize(e); return
        if not self._drag: return
        l = self.layout['lines'][self.sel]
        nx, ny = e.x * SC - self._drag[0], e.y * SC - self._drag[1]
        snap = snapy = None
        if not (e.state & 0x0004):                             # giữ Ctrl khi kéo: không hít
            nx, snap = self.snap_x(l, nx)
            ny, snapy = self.snap_y(l, ny)
        l['cx'] = max(l['w'] * 0.1, min(T.W - l['w'] * 0.1, nx)); l['cy'] = max(10, min(T.H - 10, ny))
        if snap is not None:
            self.cv.coords(self.cv_snap, snap / SC, 0, snap / SC, PH); self.cv.itemconfigure(self.cv_snap, state='normal')
        else:
            self.cv.itemconfigure(self.cv_snap, state='hidden')
        if snapy is not None:
            self.cv.coords(self.cv_snap_y, 0, snapy / SC, PW, snapy / SC); self.cv.itemconfigure(self.cv_snap_y, state='normal')
        else:
            self.cv.itemconfigure(self.cv_snap_y, state='hidden')
        self.cv.tag_raise(self.cv_snap); self.cv.tag_raise(self.cv_snap_y)
        self.draw_sel(); self.draw_guides(); self.schedule_draw()

    def cv_right(self, e):
        gi = self.guide_at(e) if self.layout else None
        if gi is not None:
            (self.guides() if gi[0] == 'x' else self.guides_y()).pop(gi[1]); self.draw_guides(); self.schedule_save()

    def cv_up(self, e):
        self.cv.itemconfigure(self.cv_snap, state='hidden'); self.cv.itemconfigure(self.cv_snap_y, state='hidden')
        if getattr(self, '_guide_drag', None) is not None:
            k, i = self._guide_drag; self._guide_drag = None
            if k == 'x' and (not (self.RULER / 2 < e.x < PW - 2) or e.y < 0 or e.y > PH):    # kéo ra ngoài / về thước: xóa
                self.guides().pop(i)
            elif k == 'y' and (not (self.RULER / 2 < e.y < PH - 2) or e.x < 0 or e.x > PW):
                self.guides_y().pop(i)
            self.draw_guides(); self.schedule_save(); return
        if self._rotating:
            self._rotating = None; self.draw_layout(); self.schedule_save(); return
        if self._resize:
            self._resize = None; self.draw_layout(); self.schedule_save(); return
        if self._drag:
            self._drag = None; self.draw_layout(light=True); self.schedule_save()

    def nudge(self, dx, dy, step):
        if not self.layout: return
        l = self.layout['lines'][self.sel]
        l['cx'] += dx * step; l['cy'] += dy * step
        self.draw_layout(light=True); self.schedule_save()
        return 'break'

    # ---------------- mẫu bố cục ----------------
    def sample_path(self):
        p = ((self.d or {}).get('mau') or {}).get('anh')
        return p if p and os.path.exists(p) else None

    def ghost_img(self):
        p = self.sample_path()
        if not p: return None
        if getattr(self, '_ghost_key', None) != p:
            try:
                self._ghost = T.sample_frame(p).resize((PW, PH), Image.BILINEAR).convert('RGB')
            except Exception as e:
                self.log(f'Không đọc được ảnh mẫu: {e}'); return None
            self._ghost_key = p
        return self._ghost

    def update_sample_info(self):
        p = self.sample_path()
        self.sample_info.config(text=f'Ảnh mẫu: {os.path.basename(p)}' if p else 'Chưa có ảnh mẫu.')

    def set_sample(self, src):
        dst = os.path.join(self.out_folder, 'anh_mau.jpg')
        if os.path.abspath(src) != os.path.abspath(dst):
            T.sample_frame(src).save(dst, quality=92)
        self.d['mau'] = {'anh': dst}; self._ghost_key = None
        self.save_pkg(); self.update_sample_info()

    def pick_sample(self):
        if not self.need_pkg(): return
        p = filedialog.askopenfilename(title='Chọn ảnh thumbnail mẫu', filetypes=[('Ảnh', '*.png *.jpg *.jpeg *.webp')])
        if not p: return
        try:
            self.set_sample(p)
        except Exception as e:
            messagebox.showerror('Không đọc được ảnh', str(e)); return
        self.v_ghost.set(True); self.draw_layout(light=True)

    def ai_sample(self):
        if not self.need_pkg(): return
        p = self.sample_path()
        if not p:
            messagebox.showinfo('Chưa có ảnh mẫu', 'Bấm "Tải ảnh mẫu…" trước đã.'); return
        ai = self.text_ai.get()
        G0, folder = copy.deepcopy(self.layout['G']), self.out_folder
        self.save_chrome()
        self.sample_info.config(text=f'Đang nhờ {ai} đọc ảnh mẫu… xem tiến trình ở tab Chạy.')

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_sample(ai, p, folder, G0, get, self.log)
            finally:
                close()

        def done(tpl):
            self.apply_tpl(tpl)
            self.goto('layout')
            messagebox.showinfo('Đã xếp theo mẫu', 'Đã xếp chữ theo ảnh mẫu. Bật "Hiện mờ ảnh mẫu" để so, kéo chỉnh thêm nếu cần.\n'
                                'Ưng thì bấm "Lưu bố cục này làm mẫu…" để lần sau dùng lại không cần AI.')
        self.with_chrome(job, done, buttons=[self.ai_sample_btn])

    def canva_link_guess(self):
        """Link thiết kế Canva đang mở trong Chrome của tool (nếu có) để điền sẵn."""
        try:
            port = int(self.cfg.get('debug_port', 9333))
            if not B._port_open(port): return ''
            pw = B.sync_playwright().start()
            try:
                br = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                urls = [p.url for c in br.contexts for p in c.pages if 'canva.com/design/' in p.url]
                return urls[-1] if urls else ''
            finally:
                pw.stop()
        except Exception:
            return ''

    def canva_layout(self):
        """Đọc vị trí / cỡ / màu từng dòng chữ của 1 thiết kế Canva → khuôn bố cục của tool (+ ảnh chụp làm ảnh mẫu)."""
        if not self.need_pkg(): return
        if self.busy:
            messagebox.showinfo('Đang chạy', 'Tool đang làm việc, đợi xong đã.'); return
        url = simpledialog.askstring(
            'Lấy bố cục từ Canva',
            'Dán link thiết kế Canva (dạng https://www.canva.com/design/…/edit).\n'
            'Mở và đăng nhập Canva trong cửa sổ Chrome của tool. Mỗi dòng chữ trên Canva = 1 dòng chữ thumbnail,\n'
            'xếp từ trên xuống; khối màu nằm dưới chữ được lấy làm nền dòng đó.',
            initialvalue=self.canva_link_guess(), parent=self)
        if not url: return
        if 'canva.com' not in url:
            messagebox.showwarning('Link không đúng', 'Cần link thiết kế trên canva.com.'); return
        G0, folder = copy.deepcopy(self.layout['G']), self.out_folder
        self.sample_info.config(text='Đang đọc thiết kế Canva… xem tiến trình ở tab Chạy.')

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_canva(url.strip(), folder, G0, get, self.log)
            finally:
                close()

        def done(res):
            tpl, img = res
            if img:
                try:
                    self.set_sample(img)
                except Exception:
                    pass
            self.apply_tpl(tpl)
            self.v_ghost.set(bool(img)); self.goto('layout'); self.draw_layout(light=True)
            if messagebox.askyesno('Đã lấy bố cục từ Canva',
                                   f'Đã xếp {len(tpl["lines"])} dòng chữ theo thiết kế Canva (bật "Hiện mờ ảnh mẫu" để so).\n'
                                   'Font chữ Canva không đọc được — chọn font trong tool nếu cần.\n\n'
                                   'Lưu luôn thành mẫu bố cục để dùng cho truyện khác?'):
                self.save_tpl()
            else:
                self.update_sample_info()
        self.with_chrome(job, done, buttons=[self.canva_btn])

    def apply_tpl(self, tpl):
        texts = [l['text'] for l in self.layout['lines'] if l['text'].strip()] or self.d.get('chu_thumbnail', [])
        self.layout = T.apply_template(tpl, texts)
        self.d['bo_cuc'] = self.layout
        P.set_side(self.d, self.layout['G'].get('side', 'left'))
        if tpl.get('anh_mo_ta'):
            self.d['mau_anh'] = tpl['anh_mo_ta']
        self._shade_key = None; self.sel = 0
        self.save_pkg(rewrite=True)
        self.draw_layout(); self.render_prompt(); self.render_desc()

    def refresh_tpls(self, select=None):
        names = T.list_templates()
        self.update_ch_tpl_info()
        self.cb_tpl['values'] = names
        if select in names: self.v_tpl.set(select)
        elif self.v_tpl.get() not in names: self.v_tpl.set(names[0] if names else '')

    def apply_saved_tpl(self):
        if not self.need_pkg(): return
        name = self.v_tpl.get()
        if not name:
            messagebox.showinfo('Chưa có mẫu', 'Chưa có mẫu nào. Chỉnh bố cục cho ưng rồi bấm "Lưu bố cục này làm mẫu…".'); return
        try:
            tpl = T.load_template(name)
        except Exception as e:
            messagebox.showerror('Không mở được mẫu', str(e)); return
        if tpl.get('anh') and os.path.exists(tpl['anh']):
            self.set_sample(tpl['anh'])
        self.apply_tpl(tpl)

    def save_tpl(self):
        if not self.need_pkg(): return
        name = simpledialog.askstring('Lưu mẫu bố cục', 'Đặt tên cho mẫu (vd: NXX - 7 dòng nét cọ):',
                                      initialvalue=self.v_tpl.get() or '', parent=self)
        if not name or not name.strip(): return
        name = name.strip()
        if name in T.list_templates() and not messagebox.askyesno('Ghi đè?', f'Đã có mẫu "{name}". Ghi đè lên?'): return
        T.save_template(name, self.layout, self.sample_path(), self.d.get('mau_anh', ''))
        self.refresh_tpls(select=name)
        messagebox.showinfo('Đã lưu', f'Đã lưu mẫu "{name}" vào thư mục mau_bo_cuc.')

    def sug_ai_values(self):
        ais = B.text_sites(self.sites)
        return ais + ([self.MIX] if len(ais) > 1 else [])

    def save_sug_opts(self):
        self.cfg['ai_de_xuat'] = self.v_sug_ai.get(); self.cfg['so_khuon'] = int(self.v_sug_n.get() or 50)
        self.save_cfg()

    def ai_suggest(self):
        if not self.need_pkg(): return
        self.cb_sug_ai['values'] = self.sug_ai_values()
        pick = self.v_sug_ai.get() or self.text_ai.get()
        if pick == self.MIX:
            ai = B.text_sites(self.sites)
            first = self.text_ai.get()
            if first in ai: ai = [first] + [a for a in ai if a != first]
        else:
            ai = pick
        if not ai:
            messagebox.showwarning('Thiếu AI', 'Chọn AI ở ô "AI đề xuất".'); return
        n = int(self.v_sug_n.get() or 50)
        self.save_pkg()
        d, folder, ch_name, ch = self.d, self.out_folder, self.ch_name, dict(self.ch())
        G0 = copy.deepcopy(self.layout['G']); img = self.img if self.img and os.path.exists(self.img) else None
        sample = self.sample_path()                       # ảnh thumbnail mẫu đã chọn → gửi kèm để AI làm theo mẫu
        self.save_chrome()
        who = ' + '.join(ai) if isinstance(ai, list) else ai
        self.ch_tpl_info.config(text=f'Đang nhờ {who} đề xuất {n} khuôn ({(n + 9) // 10} đợt)… xem tiến trình ở tab Chạy.')

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_suggest(ai, d, ch_name, ch, folder, G0, get, self.log, img=img, n=n, sample=sample)
            finally:
                close()
        self.with_chrome(job, lambda opts: self.show_suggestions(opts, rounds=P.load_suggest_history(folder)),
                         buttons=[self.ai_suggest_btn])

    def review_suggestions(self):
        """Mở lại các khuôn AI đã đề xuất cho gói này (không phải hỏi AI lại)."""
        if not self.need_pkg(): return
        rounds = P.load_suggest_history(self.out_folder)
        if not rounds:
            messagebox.showinfo('Chưa có đề xuất', 'Gói này chưa có lần nào AI đề xuất khuôn. Bấm "🤖 AI đề xuất khuôn" trước.'); return
        self.show_suggestions(rounds[-1]['phuong_an'], rounds=rounds)

    def show_suggestions(self, opts, rounds=None):
        """Hộp xem các khuôn AI đề xuất (lưới 3 cột, xem trước trên ảnh nền thật), chọn 1 để dùng.
        rounds: các lần AI đã đề xuất cho gói này → chọn lần ở ô sổ xuống để xem lại, không cần hỏi AI."""
        self.update_ch_tpl_info()
        rounds = rounds or [{'thoi_gian': '', 'ai': '', 'phuong_an': opts}]
        win = tk.Toplevel(self); win.title('Khuôn thumbnail AI đề xuất'); win.transient(self)
        win.geometry('1250x900')
        top = ttk.Frame(win); top.pack(fill='x', padx=10, pady=(8, 2))
        ttk.Label(top, text='Lần đề xuất:').pack(side='left')
        names = [f"Lần {i + 1}" + (f" · {r['thoi_gian']}" if r.get('thoi_gian') else '') + (f" · {r['ai']}" if r.get('ai') else '')
                 + f" · {len(r['phuong_an'])} khuôn" for i, r in enumerate(rounds)]
        v_round = tk.StringVar(value=names[-1])
        cb = ttk.Combobox(top, textvariable=v_round, values=names[::-1], state='readonly', width=42); cb.pack(side='left', padx=6)
        def undo():
            prev = (self.d or {}).get('bo_cuc_truoc')
            if not prev:
                messagebox.showinfo('Không có', 'Chưa có bố cục nào trước đó để quay lại.', parent=win); return
            cur_lay = copy.deepcopy(self.layout)
            self.layout = copy.deepcopy(prev); self.d['bo_cuc'] = self.layout
            self.d['bo_cuc_truoc'] = cur_lay
            if self.d.get('chu_truoc'):
                self.d['chu_truoc'], self.d['chu_thumbnail'] = list(self.d.get('chu_thumbnail') or []), self.d['chu_truoc']
            self.d.pop('khuon_ai', None)
            P.set_side(self.d, self.layout['G'].get('side', 'left'))
            self._shade_key = None; self.sel = 0
            self.save_pkg(rewrite=True); self.draw_layout(); self.render_prompt(); self.render_desc()
            self.log('Đã quay lại bố cục trước khi chọn khuôn AI.'); win.destroy()
        ttk.Button(top, text='↶ Quay lại bố cục trước', command=undo).pack(side='left', padx=(4, 0))
        ttk.Label(top, text='"Dùng khuôn này": đổi bố cục + chữ của gói sang khuôn đó. "Chỉ lưu làm mẫu": cất vào Mẫu đã lưu, gói KHÔNG đổi.',
                  style='Muted.TLabel').pack(side='left', padx=8)
        body = ttk.Frame(win); body.pack(fill='both', expand=True, padx=6)
        cv = tk.Canvas(body, highlightthickness=0); sb = ttk.Scrollbar(body, orient='vertical', command=cv.yview)
        inner = ttk.Frame(cv); inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.create_window((0, 0), window=inner, anchor='nw'); cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        cv.bind_all('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units') if cv.winfo_exists() else None)
        photo = self.photo()
        cur = (self.d or {}).get('khuon_ai') or {}

        def pick(ri, i, o, save=False):
            self.use_suggestion(o, save=save)
            self.d['khuon_ai'] = {'lan': ri, 'so': i}; self.save_pkg()
            win.destroy()

        def render(ri):
            for w in inner.winfo_children(): w.destroy()
            self._sug_imgs = []
            many = len(rounds[ri]['phuong_an']) > 15
            COLS, TW, TH = (4, 292, 164) if many else (3, 384, 216)
            win.title(f"Khuôn thumbnail AI đề xuất — {len(rounds[ri]['phuong_an'])} khuôn")
            for i, o in enumerate(rounds[ri]['phuong_an']):
                lay = o['layout']; G = lay['G']
                on = cur.get('lan') == ri and cur.get('so') == i
                fr = tk.Frame(inner, padx=5, pady=5, bg=GOLD if on else inner.winfo_toplevel().cget('bg'))
                fr.grid(row=i // COLS, column=i % COLS, sticky='n', padx=2, pady=2)
                try:
                    im = T.compose(T.add_shade(photo, G['col'], G['dark'], G.get('side', 'left'), G.get('shade')), lay)
                    im = im.convert('RGB').resize((TW, TH), Image.LANCZOS)
                except Exception as e:
                    im = Image.new('RGB', (TW, TH), (60, 60, 60)); self.log(f'Không vẽ được xem trước: {e}')
                tkim = ImageTk.PhotoImage(im); self._sug_imgs.append(tkim)
                pic = tk.Label(fr, image=tkim, bd=1, relief='solid', cursor='hand2'); pic.pack()
                kieu = f"Kiểu {o['kieu']} · " if o.get('kieu') else '✨ '
                ttk.Label(fr, text=f"{i + 1}. {kieu}{o['ten']}" + ('  ·  ĐANG DÙNG' if on else ''), font=(UI, 10, 'bold'),
                          wraplength=TW).pack(anchor='w', pady=(4, 0))
                sub = ' · '.join(x for x in (o.get('ai'), o.get('mo_ta_kieu') if not o.get('kieu') else '', o.get('ly_do')) if x)
                ttk.Label(fr, text=sub or ' ', wraplength=TW, style='Muted.TLabel').pack(anchor='w')
                if o.get('giong'):
                    ttk.Label(fr, text=f"⚠ khá giống \"{o['giong']}\"", foreground=WARN).pack(anchor='w')
                br = ttk.Frame(fr); br.pack(anchor='w', pady=(3, 0))
                ttk.Button(br, text='Dùng khuôn này', style='Accent.TButton',
                           command=lambda o=o, i=i: pick(ri, i, o)).pack(side='left')
                ttk.Button(br, text='Chỉ lưu làm mẫu…',
                           command=lambda o=o: self.save_suggestion_tpl(o, win)).pack(side='left', padx=6)
                pic.bind('<Double-Button-1>', lambda e, o=o, i=i: pick(ri, i, o))
            cv.yview_moveto(0)

        cb.bind('<<ComboboxSelected>>', lambda e: render(names.index(v_round.get())))
        render(len(rounds) - 1)

    def save_suggestion_tpl(self, o, parent=None):
        """Cất 1 khuôn AI vào danh sách Mẫu đã lưu, KHÔNG áp vào gói đang mở."""
        name = simpledialog.askstring('Lưu làm mẫu', 'Tên mẫu (gói đang mở không bị đổi):',
                                      initialvalue=o.get('ten', ''), parent=parent or self)
        if not name or not name.strip(): return
        name = name.strip()
        if name in T.list_templates() and not messagebox.askyesno('Ghi đè?', f'Đã có mẫu "{name}". Ghi đè lên?', parent=parent or self):
            return
        T.save_template(name, o['layout'], None, o.get('goi_y_anh', ''))
        self.refresh_tpls()
        self.log(f'Đã lưu khuôn AI "{o.get("ten", "")}" thành mẫu "{name}" (gói đang mở giữ nguyên).')
        messagebox.showinfo('Đã lưu mẫu', f'Đã lưu mẫu "{name}".\nDùng sau ở ô "Mẫu đã lưu" → Áp dụng, '
                            'hoặc "★ Làm mẫu mặc định cho kênh này".', parent=parent or self)

    def use_suggestion(self, o, save=False):
        if self.layout:                                  # nhớ bố cục đang có để quay lại được
            self.d['bo_cuc_truoc'] = copy.deepcopy(self.layout)
            self.d['chu_truoc'] = list(self.d.get('chu_thumbnail') or [])
        self.layout = copy.deepcopy(o['layout'])
        self.d['bo_cuc'] = self.layout
        self.d['chu_thumbnail'] = [l['text'] for l in self.layout['lines']]
        P.set_side(self.d, self.layout['G'].get('side', 'left'))
        if o.get('goi_y_anh'):
            self.d['mau_anh'] = o['goi_y_anh']
        self._shade_key = None; self.sel = 0
        self.save_pkg(rewrite=True)
        self.goto('layout'); self.draw_layout(); self.render_prompt(); self.render_desc()
        self.log(f"Đã dùng khuôn AI đề xuất: {o['ten']}")
        if save:
            name = simpledialog.askstring('Lưu mẫu bố cục', 'Đặt tên cho mẫu:', initialvalue=o['ten'], parent=self)
            if name and name.strip():
                name = name.strip()
                if name in T.list_templates() and not messagebox.askyesno('Ghi đè?', f'Đã có mẫu "{name}". Ghi đè lên?'):
                    return
                T.save_template(name, self.layout, None, o.get('goi_y_anh', ''))
                self.refresh_tpls(select=name)
                messagebox.showinfo('Đã lưu', f'Đã lưu mẫu "{name}". Bấm "★ Làm mẫu mặc định cho kênh này" nếu muốn kênh luôn dùng.')

    def set_channel_tpl(self):
        if not self.need_pkg(): return
        name, ch = self.v_tpl.get(), self.ch_name
        if not ch or ch not in self.channels:
            messagebox.showinfo('Chưa rõ kênh', 'Mở một gói của kênh trước.'); return
        cur = self.channels[ch].get('mau_bo_cuc')
        if cur and cur == name:
            if messagebox.askyesno('Bỏ mặc định', f'Kênh "{ch}" đang dùng mẫu "{name}" làm mặc định. Bỏ mặc định?'):
                self.channels[ch].pop('mau_bo_cuc', None)
        elif name:
            self.channels[ch]['mau_bo_cuc'] = name
            messagebox.showinfo('Đã đặt', f'Từ nay gói mới của kênh "{ch}" tự xếp chữ theo mẫu "{name}".')
        B.save_json('channels.json', self.channels); self.update_ch_tpl_info()

    def update_ch_tpl_info(self):
        if not hasattr(self, 'ch_tpl_info'): return
        cur = self.channels.get(self.ch_name or '', {}).get('mau_bo_cuc')
        self.ch_tpl_info.config(text=f'Kênh này mặc định: {cur}' if cur else 'Kênh này chưa có mẫu mặc định.')

    def del_tpl(self):
        name = self.v_tpl.get()
        if name and messagebox.askyesno('Xóa mẫu', f'Xóa mẫu "{name}"?'):
            T.delete_template(name); self.refresh_tpls()

    # ================= TAB ẢNH · GHÉP =================
    def build_image(self):
        t = self.tabs['image']
        outer = ttk.Frame(t); outer.pack(side='left', fill='y', padx=(12, 6), pady=10)   # cột trái cuộn được (màn hình thấp)
        lcv = tk.Canvas(outer, highlightthickness=0, bd=0)
        lsb = ttk.Scrollbar(outer, orient='vertical', command=lcv.yview)
        left = ttk.Frame(lcv); lcv.create_window((0, 0), window=left, anchor='nw')
        left.bind('<Configure>', lambda e: lcv.configure(scrollregion=lcv.bbox('all'), width=left.winfo_reqwidth()))
        lcv.configure(yscrollcommand=lsb.set)
        lcv.pack(side='left', fill='y'); lsb.pack(side='left', fill='y')
        def _wheel(ev):
            if lcv.winfo_exists() and lcv.bbox('all') and lcv.bbox('all')[3] > lcv.winfo_height():
                lcv.yview_scroll(int(-ev.delta / 120), 'units')
        outer.bind('<Enter>', lambda e: outer.bind_all('<MouseWheel>', _wheel))
        outer.bind('<Leave>', lambda e: outer.unbind_all('<MouseWheel>'))
        f1 = ttk.LabelFrame(left, text='Bước 1 · Prompt ảnh'); f1.pack(fill='x')
        self.prompt_box = tk.Text(f1, width=46, height=14, wrap='word', font=(UI, 9), relief='flat', bg='#f4f6f8', padx=6, pady=6)
        self.prompt_box.pack(fill='x', padx=6, pady=6); self.prompt_box.config(state='disabled')
        pb = ttk.Frame(f1); pb.pack(fill='x', padx=6, pady=(0, 6))
        self.copy_btn(pb, lambda: P.full_image_prompt(self.d) if self.d else '', 'Copy prompt').pack(side='left')
        ttk.Button(pb, text='Sửa cảnh ảnh…', style='Accent.TButton', command=self.edit_scene).pack(side='left', padx=6)
        kr = ttk.Frame(f1); kr.pack(fill='x', padx=6, pady=(0, 4))
        ttk.Label(kr, text='Kiểu ảnh:').pack(side='left')
        self._kinds = {v[0]: k for k, v in P.SCENE_KINDS.items()}
        self.v_kind = tk.StringVar(value=P.SCENE_KINDS[P.scene_kind()][0])
        cbk = ttk.Combobox(kr, textvariable=self.v_kind, state='readonly', width=34, values=list(self._kinds))
        cbk.pack(side='left', padx=4, fill='x', expand=True)
        cbk.bind('<<ComboboxSelected>>', lambda e: (P.set_scene_kind(self._kinds[self.v_kind.get()]),
                                                     self.cfg.__setitem__('kieu_anh', self._kinds[self.v_kind.get()]),
                                                     self.d and self.render_prompt()))
        pb2 = ttk.Frame(f1); pb2.pack(fill='x', padx=6, pady=(0, 4))
        ttk.Button(pb2, text='Sửa mẫu prompt…', command=self.edit_scene_tpl).pack(side='left')
        self.hook_btn = ttk.Button(pb2, text='🔎 Tìm hook ảnh từ truyện', command=self.find_hook)
        self.hook_btn.pack(side='left', padx=6)
        self.hook_info = ttk.Label(f1, text='', style='Muted.TLabel', wraplength=340, justify='left')
        self.hook_info.pack(anchor='w', padx=6, pady=(2, 0))
        yc = ttk.Frame(f1); yc.pack(fill='x', padx=6, pady=(2, 0))
        ttk.Label(yc, text='Yêu cầu luôn có:').pack(side='left')
        self.v_rules = tk.StringVar(value=P.rules_choice())
        self.cb_rules = ttk.Combobox(yc, textvariable=self.v_rules, state='readonly', width=34, values=P.rules_presets())
        self.cb_rules.pack(side='left', padx=4, fill='x', expand=True)
        self.cb_rules.bind('<<ComboboxSelected>>', lambda e: self.pick_rules())
        yc2 = ttk.Frame(f1); yc2.pack(fill='x', padx=6, pady=(2, 0))
        ttk.Button(yc2, text='Sửa bộ này…', command=self.edit_rules).pack(side='left')
        ttk.Button(yc2, text='Tạo bộ mới…', command=self.new_rules).pack(side='left', padx=4)
        ttk.Button(yc2, text='↻', width=3, command=self.refresh_rules).pack(side='left')
        ttk.Button(yc2, text='Mở thư mục', command=lambda: self.open_path(P.YC_DIR)).pack(side='left', padx=4)
        self.rules_info = ttk.Label(f1, text=P.rules_info(), style='Muted.TLabel', wraplength=340)
        self.rules_info.pack(anchor='w', padx=6, pady=(2, 4))
        self.scene_info = ttk.Label(f1, text='', style='Muted.TLabel', wraplength=340); self.scene_info.pack(anchor='w', padx=6, pady=(0, 6))

        f2 = ttk.LabelFrame(left, text='Bước 2 · Tạo ảnh'); f2.pack(fill='x', pady=10)
        row = ttk.Frame(f2); row.pack(fill='x', padx=6, pady=6)
        ttk.Label(row, text='AI tạo ảnh:').pack(side='left')
        ttk.Combobox(row, textvariable=self.image_ai, values=self.img_ais, state='readonly', width=12).pack(side='left', padx=6)
        frow = ttk.Frame(f2); frow.pack(fill='x', padx=6, pady=(0, 6))
        ttk.Label(frow, text='Flow:').pack(side='left')
        self.v_flow_model = tk.StringVar(value=self.cfg.get('flow_model', 'Nano Banana 2.1'))
        cbm = ttk.Combobox(frow, textvariable=self.v_flow_model, width=17,
                           values=['Nano Banana 2.1', 'Nano Banana Pro', 'Nano Banana 2 Lite'])
        cbm.pack(side='left', padx=4)
        ttk.Label(frow, text='số ảnh').pack(side='left', padx=(6, 0))
        self.v_flow_n = tk.StringVar(value=str(self.cfg.get('flow_so_anh', 4)))
        cbn = ttk.Combobox(frow, textvariable=self.v_flow_n, width=3, state='readonly', values=['1', '2', '3', '4'])
        cbn.pack(side='left', padx=4)
        for w in (cbm, cbn):
            w.bind('<<ComboboxSelected>>', lambda e: self.save_flow_opts())
        cbm.bind('<FocusOut>', lambda e: self.save_flow_opts())
        self.gen_btn = ttk.Button(f2, text='🎨  Tạo ảnh với prompt này', style='Accent.TButton', command=self.gen_image)
        self.gen_btn.pack(fill='x', padx=6)
        self.pick_btn = ttk.Button(f2, text='🖼  Chọn ảnh khác…', command=self.choose_flow_variant)
        self.pick_btn.pack(fill='x', padx=6, pady=(4, 0))
        self.parts_btn = ttk.Button(f2, text='🧩  Vẽ nhân vật + bối cảnh trước rồi ghép (Flow)', command=self.gen_from_parts)
        self.parts_btn.pack(fill='x', padx=6, pady=(4, 0))
        prow = ttk.Frame(f2); prow.pack(fill='x', padx=6, pady=(4, 0))
        ttk.Button(prow, text='👤 Vẽ lại nhân vật / bối cảnh…', style='Accent.TButton', command=self.parts_window).pack(side='left')
        self.v_parts_redo = tk.BooleanVar(value=False)
        ttk.Checkbutton(prow, text='Vẽ lại tất cả', variable=self.v_parts_redo).pack(side='left', padx=8)
        ttk.Label(f2, text='Tool mở Chrome, nhờ AI vẽ (1–3 phút), tải ảnh về rồi tự ghép chữ. Vẽ nhiều ảnh (ô số ảnh Flow) '
                           'thì bấm "Chọn ảnh khác…" để đổi; ảnh các lần vẽ trước vẫn giữ để chọn lại.', style='Muted.TLabel',
                  wraplength=340).pack(anchor='w', padx=6, pady=4)
        ttk.Label(f2, text='AI đọc truyện → Flow vẽ riêng từng nhân vật và bối cảnh trống → gắn làm ảnh tham chiếu để Flow ghép '
                           'thành 1 ảnh (mặt, quần áo giữ đúng). Lần sau bấm lại: dùng lại thành phần cũ, chỉ ghép lại. '
                           'Chưa ưng 1 nhân vật hay bối cảnh: bấm "Vẽ lại nhân vật / bối cảnh…" để chọn phương án khác '
                           'hoặc vẽ lại riêng phần đó, rồi ghép lại.',
                  style='Muted.TLabel', wraplength=340).pack(anchor='w', padx=6, pady=(2, 6))
        row2 = ttk.Frame(f2); row2.pack(fill='x', padx=6, pady=(0, 6))
        ttk.Button(row2, text='Chọn ảnh có sẵn…', command=self.pick_image).pack(side='left')
        ttk.Button(row2, text='Dán ảnh (Ctrl+V)', command=self.paste_image).pack(side='left', padx=6)
        self.img_info = ttk.Label(f2, text='', style='Muted.TLabel', wraplength=340); self.img_info.pack(anchor='w', padx=6, pady=(0, 6))

        ttk.Label(left, text='Nhớ bật mục "Nội dung bị thay đổi hoặc tổng hợp" khi đăng video dùng ảnh AI.',
                  style='Muted.TLabel', wraplength=360).pack(anchor='w', pady=4)

        right = ttk.Frame(t); right.pack(side='left', fill='both', expand=True, pady=10, padx=(0, 12))
        head = ttk.Frame(right); head.pack(fill='x')
        ttk.Label(head, text='Thumbnail hoàn thiện', style='H.TLabel').pack(side='left')
        self._blank = ImageTk.PhotoImage(Image.new('RGB', (PW, PH), (34, 34, 34)))
        self.final_lbl = tk.Label(right, bg='#222', image=self._blank, compound='center', fg='white', font=(UI, 12))
        self.final_lbl.pack(anchor='w', pady=6)
        bar = ttk.Frame(right); bar.pack(fill='x')
        ttk.Button(bar, text='Ảnh ưng rồi, qua bố cục chữ →', style='Accent.TButton', command=lambda: self.goto('layout')).pack(side='left')
        ttk.Button(bar, text='Copy ảnh', command=self.copy_image).pack(side='left', padx=6)
        ttk.Button(bar, text='Lưu thumbnail', style='Accent.TButton', command=lambda: self.save_thumb(True)).pack(side='left')
        ttk.Button(bar, text='Mở ảnh', command=self.open_thumb).pack(side='left', padx=6)
        self.v_logo = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text='Xóa logo bằng tay (bấm vào chỗ logo trên ảnh)', variable=self.v_logo,
                        command=lambda: self.final_lbl.config(cursor='crosshair' if self.v_logo.get() else '')
                        ).pack(side='left', padx=(14, 4))
        ttk.Button(bar, text='Hoàn tác xóa logo', command=self.undo_logo).pack(side='left')
        self.final_lbl.bind('<Button-1>', self.click_logo)
        self.final_msg = ttk.Label(right, text='', style='Muted.TLabel', wraplength=PW); self.final_msg.pack(anchor='w', pady=6)

    def find_hook(self):
        """AI đọc lại truyện → tìm hook hình ảnh + phong cách truyện → viết lại cảnh ảnh (giữ tiêu đề, chữ, mô tả)."""
        if not self.need_pkg(): return
        ai = self.text_ai.get()
        if not ai:
            messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước.'); return
        src = P.find_story_file(self.d, self.out_folder)
        if not src:
            src = filedialog.askopenfilename(title='Chọn file truyện của gói này',
                                             initialdir=os.path.dirname(os.path.abspath(self.out_folder)),
                                             filetypes=[('Truyện', '*.txt *.srt'), ('Tất cả', '*.*')])
            if not src: return
        if self.d.get('canh_anh') and not messagebox.askyesno(
                'Tìm hook ảnh', f'AI sẽ đọc lại truyện "{os.path.basename(src)}", tìm hook hình ảnh và VIẾT LẠI cảnh ảnh '
                                '(các ô ở "Sửa cảnh ảnh…"). Tiêu đề, chữ thumbnail, mô tả giữ nguyên. Tiếp tục?'):
            return
        story = P.read_story(src)
        d, folder, ch = self.d, self.out_folder, self.ch()

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_hook(ai, copy.deepcopy(d), story, ch, folder, get, self.log)
            finally:
                close()

        def done(res):
            if self.d is not d: return                       # đã mở gói khác trong lúc chờ
            for k in ('hook_anh', 'canh_anh', 'canh_anh_vi', 'canh_anh_vi_goc'):
                if k in res: self.d[k] = res[k]
                else: self.d.pop(k, None)
            self.d['file_truyen'] = os.path.abspath(src)
            self.save_pkg(rewrite=True); self.render_prompt()
            self.log('Đã cập nhật cảnh ảnh theo hook mới. Xem / sửa ở "Sửa cảnh ảnh…", rồi bấm Tạo ảnh.')
        self.with_chrome(job, done, buttons=(self.hook_btn,))

    def render_prompt(self):
        self.set_text(self.prompt_box, P.full_image_prompt(self.d) if self.d else '')
        if hasattr(self, 'hook_info'):
            h = (self.d or {}).get('hook_anh') if self.d else None
            if isinstance(h, dict) and (h.get('hook_chon') or h.get('phong_cach')):
                self.hook_info.config(text='🎯 Hook: ' + str(h.get('hook_chon', '')).strip() +
                                      ('\n🎭 Phong cách: ' + str(h['phong_cach']).strip() if h.get('phong_cach') else ''),
                                      foreground=OK)
            elif self.d:
                self.hook_info.config(text='Gói này chưa có hook ảnh: bấm "🔎 Tìm hook ảnh từ truyện".', foreground=WARN)
            else:
                self.hook_info.config(text='')
        if hasattr(self, 'scene_info'):
            if not self.d:
                self.scene_info.config(text='')
            elif P.scene_prompt(self.d) and P.scene_tpl_is_old():
                self.scene_info.config(text='Prompt dùng mẫu mau_prompt_anh.txt bạn đã sửa (bản 1, chưa có vùng chữ theo %). '
                                            'Muốn dùng mẫu bản 2: đổi tên / xóa file đó rồi mở lại tool.', foreground=WARN)
            elif P.scene_prompt(self.d):
                x1, x2, y1, y2 = P.text_zone(self.d)
                self.scene_info.config(text=f'Prompt dùng MẪU bản 2, đã điền cảnh của truyện này. Vùng chữ theo bố cục: '
                                            f'{x1}–{x2}% ngang, {y1}–{y2}% dọc. Bấm "Sửa cảnh ảnh…" để chỉnh.', foreground=OK)
            else:
                self.scene_info.config(text='Gói này chưa có cảnh cho mẫu: bấm "Sửa cảnh ảnh…" để điền, hoặc Viết chữ lại.', foreground=WARN)
        if self.img:
            self.img_info.config(text=f'Ảnh nền: {os.path.basename(self.img)}')
        else:
            self.img_info.config(text='Chưa có ảnh nền.')

    def edit_scene_tpl(self):
        P.scene_template()                                     # tạo file mẫu gốc nếu chưa có
        f = P.scene_tpl_file()                                  # mẫu của kiểu ảnh đang chọn
        os.startfile(f) if os.name == 'nt' else subprocess.Popen(['xdg-open', f])
        messagebox.showinfo('Mẫu prompt ảnh', 'Đây là mẫu dùng cho MỌI truyện. Các ô {MOMENT}, {PLACE}, {PEOPLE}… tool tự điền.\n'
                            'Sửa xong bấm Lưu trong Notepad. Muốn quay về mẫu gốc thì xóa file mau_prompt_anh.txt.')

    def edit_scene(self):
        """Hộp sửa từng ô của mẫu prompt ảnh: trái tiếng Anh (gửi AI vẽ), phải tiếng Việt (chỉ để đọc, không gửi)."""
        if not self.need_pkg(): return
        c = dict(self.d.get('canh_anh') or {})
        if not c.get('moment') and self.d.get('image_prompt'):
            c['moment'] = self.d['image_prompt']                  # gói cũ: lấy prompt cũ làm khoảnh khắc
        vi, vi_goc = P.scene_vi(self.d)
        win = tk.Toplevel(self); win.title('Sửa cảnh ảnh (điền vào mẫu prompt)'); win.geometry('1340x820')
        win.transient(self)
        ttk.Label(win, text='Cột TRÁI tiếng Anh: gửi cho AI vẽ ảnh. Ô trống thì dòng đó bị bỏ khỏi prompt. Nhân vật: mỗi người một dòng.\n'
                            'Cột PHẢI tiếng Việt: chỉ để bạn đọc / ghi chú, KHÔNG gửi cho ai. Sửa tiếng Việt rồi bấm "Dịch Việt → Anh" để đổi cột trái theo.',
                  style='Muted.TLabel', justify='left').pack(anchor='w', padx=10, pady=(8, 2))
        body = ttk.Frame(win); body.pack(fill='both', expand=True, padx=10)
        cv = tk.Canvas(body, highlightthickness=0); sb = ttk.Scrollbar(body, orient='vertical', command=cv.yview)
        inner = ttk.Frame(cv); inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.create_window((0, 0), window=inner, anchor='nw', width=1290); cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        cv.bind_all('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units') if cv.winfo_exists() else None)
        inner.columnconfigure(0, weight=1, uniform='c'); inner.columnconfigure(1, weight=1, uniform='c')
        ttk.Label(inner, text='TIẾNG ANH — gửi AI vẽ', style='H.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(inner, text='TIẾNG VIỆT — chỉ để đọc, không gửi', style='H.TLabel').grid(row=0, column=1, sticky='w', padx=(10, 0))
        en, vn, notes, vn0 = {}, {}, {}, {}
        tall = {'moment': 4, 'hook': 2, 'mood': 2, 'people': 6, 'place': 3, 'split_second': 2, 'check_scene': 2, 'props': 2, 'clutter': 2}
        r = 1
        for key, label in P.SCENE_FIELDS:
            ttk.Label(inner, text=label, font=(UI, 9, 'bold')).grid(row=r, column=0, sticky='w', pady=(6, 0))
            notes[key] = ttk.Label(inner, text='', style='Muted.TLabel'); notes[key].grid(row=r, column=1, sticky='w', padx=(10, 0), pady=(6, 0))
            r += 1
            h = tall.get(key, 1) + (1 if tall.get(key, 1) == 1 else 0)
            tx = tk.Text(inner, height=h, wrap='word', font=(UI, 10), undo=True)
            val = c.get(key, '')
            if isinstance(val, list): val = '\n'.join(str(v) for v in val)
            tx.insert('1.0', val or ''); tx.grid(row=r, column=0, sticky='we'); en[key] = tx
            tv = tk.Text(inner, height=h, wrap='word', font=(UI, 10), undo=True, bg='#fffbe8')
            tv.insert('1.0', vi.get(key, '')); tv.grid(row=r, column=1, sticky='we', padx=(10, 0)); vn[key] = tv
            vn0[key] = vi.get(key, '')
            r += 1

        def cur_en(k):
            return P._flat(en[k].get('1.0', 'end').strip().splitlines()) if k == 'people' else P._flat(en[k].get('1.0', 'end'))

        def cur_vn(k):
            return vn[k].get('1.0', 'end').strip()

        def same(a, b):
            return ' '.join(str(a or '').split()) == ' '.join(str(b or '').split())

        def mark():
            for k in en:
                e = cur_en(k)
                if not e:
                    notes[k].config(text='')
                elif not cur_vn(k):
                    notes[k].config(text='(chưa dịch)', foreground=WARN)
                elif vi_goc.get(k) is not None and not same(vi_goc.get(k), e):
                    notes[k].config(text='⚠ tiếng Anh đã đổi sau khi dịch — bấm Dịch Anh → Việt', foreground=WARN)
                else:
                    notes[k].config(text='')
        mark()
        for k in en:
            en[k].bind('<KeyRelease>', lambda e: mark())

        def collect():
            out = {}
            for key, tx in en.items():
                v = tx.get('1.0', 'end').strip()
                out[key] = [x.strip() for x in v.splitlines() if x.strip()] if key == 'people' else ' '.join(v.split())
            return out

        def save(close=True):
            self.d['canh_anh'] = collect()
            self.d['canh_anh_vi'] = {k: cur_vn(k) for k in vn if cur_vn(k)}
            self.d['canh_anh_vi_goc'] = dict(vi_goc)
            self.save_pkg(); self.render_prompt()
            if close: win.destroy()

        def translate(to_vi):
            ai = self.text_ai.get()
            if not ai:
                messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước.', parent=win); return
            if to_vi:
                keys = [k for k in en if cur_en(k) and (not cur_vn(k) or not same(vi_goc.get(k), cur_en(k)))]
                if not keys:
                    if not messagebox.askyesno('Đã dịch hết', 'Ô nào cũng đã có tiếng Việt khớp. Dịch lại tất cả?', parent=win): return
                    keys = [k for k in en if cur_en(k)]
                fields = {k: (en[k].get('1.0', 'end').strip().splitlines() if k == 'people' else cur_en(k)) for k in keys}
            else:
                keys = [k for k in vn if cur_vn(k) and cur_vn(k) != vn0.get(k, '')]
                if not keys:
                    messagebox.showinfo('Chưa sửa ô tiếng Việt nào', 'Sửa nội dung ở cột tiếng Việt trước, rồi bấm lại để tool dịch sang tiếng Anh.', parent=win); return
                fields = {k: (cur_vn(k).splitlines() if k == 'people' else cur_vn(k)) for k in keys}
            folder, kenh = self.out_folder, self.ch_name or ''
            for b in (b_vi, b_en): b.config(state='disabled')
            status.config(text=f'Đang nhờ {ai} dịch {len(fields)} ô… (xem tab Chạy)')

            def job(factory):
                get, close = P.make_browser(factory)
                try:
                    return P.step_translate(ai, fields, to_vi, folder, get, self.log, kenh)
                finally:
                    close()

            def done(res):
                if not win.winfo_exists(): return
                for b in (b_vi, b_en): b.config(state='normal')
                for k, v in (res or {}).items():
                    text = '\n'.join(str(x) for x in v) if isinstance(v, list) else str(v)
                    if to_vi:
                        vn[k].delete('1.0', 'end'); vn[k].insert('1.0', text); vn0[k] = text
                        vi_goc[k] = cur_en(k)
                    else:
                        en[k].delete('1.0', 'end'); en[k].insert('1.0', text)
                        vi_goc[k] = cur_en(k); vn0[k] = cur_vn(k)
                mark(); save(close=False)
                status.config(text=f'Đã dịch {len(res or {})} ô và lưu. ' + ('' if to_vi else 'Cột tiếng Anh đã đổi theo tiếng Việt.'))
            self.with_chrome(job, done)

            def poll():                                       # lỗi giữa chừng: mở lại nút khi tool hết bận
                if not win.winfo_exists(): return
                if self.busy: win.after(800, poll)
                else: [b.config(state='normal') for b in (b_vi, b_en)]
            win.after(800, poll)

        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        ttk.Button(bar, text='Lưu và cập nhật prompt', style='Accent.TButton', command=save).pack(side='left')
        b_vi = ttk.Button(bar, text='🌐 Dịch Anh → Việt (ô chưa dịch / đã đổi)', command=lambda: translate(True))
        b_vi.pack(side='left', padx=(12, 4))
        b_en = ttk.Button(bar, text='🌐 Dịch Việt → Anh (ô tiếng Việt bạn đã sửa)', command=lambda: translate(False))
        b_en.pack(side='left', padx=4)
        ttk.Button(bar, text='Hủy', command=win.destroy).pack(side='left', padx=6)
        status = ttk.Label(bar, text='', style='Muted.TLabel'); status.pack(side='left', padx=10)

    def open_path(self, p):
        os.startfile(p) if os.name == 'nt' else subprocess.Popen(['xdg-open', p])

    def refresh_rules(self, select=None):
        names = P.rules_presets()
        self.cb_rules['values'] = names
        self.v_rules.set(select if select in names else P.rules_choice())
        self.rules_info.config(text=P.rules_info(self.v_rules.get()))
        if self.d: self.render_prompt()

    def pick_rules(self):
        name = self.v_rules.get()
        P.set_rules_choice(name); self.cfg['yeu_cau_anh'] = name
        self.rules_info.config(text=P.rules_info(name))
        if self.d: self.render_prompt()
        self.log(f'Yêu cầu luôn có: dùng bộ "{name}".')

    def edit_rules(self):
        """Hộp sửa bộ yêu cầu luôn có ngay trong tool: trái tiếng Anh (gửi AI), phải tiếng Việt (chỉ để đọc)."""
        name = self.v_rules.get()
        if name == P.YC_NONE:
            messagebox.showinfo('Không có gì để sửa', 'Đang chọn "Không gửi yêu cầu". Chọn một bộ khác để sửa, hoặc bấm "Tạo bộ mới…".'); return
        path = P.rules_path(name)
        data = P.parse_rules_file(path)
        win = tk.Toplevel(self); win.title(f'Sửa yêu cầu luôn có — bộ: {name}'); win.geometry('1340x820'); win.transient(self)
        ttk.Label(win, text='Các yêu cầu này được nối vào CUỐI mọi prompt ảnh (mọi truyện). Cột TRÁI tiếng Anh: gửi cho AI vẽ. '
                            'Cột PHẢI tiếng Việt: chỉ để bạn đọc, KHÔNG gửi cho ai.\n'
                            'Bỏ tick "Bật" để tạm tắt 1 yêu cầu. Tick "Chỉ ở Mỹ" thì yêu cầu tự bỏ khi truyện diễn ra ở Việt Nam.',
                  style='Muted.TLabel', justify='left').pack(anchor='w', padx=10, pady=(8, 2))
        hr = ttk.Frame(win); hr.pack(fill='x', padx=10, pady=(2, 4))
        ttk.Label(hr, text='Bộ này hợp với:').pack(side='left')
        v_hop = tk.StringVar(value=data['hop']); ttk.Entry(hr, textvariable=v_hop).pack(side='left', fill='x', expand=True, padx=6)
        body = ttk.Frame(win); body.pack(fill='both', expand=True, padx=10)
        cv = tk.Canvas(body, highlightthickness=0); sb = ttk.Scrollbar(body, orient='vertical', command=cv.yview)
        inner = ttk.Frame(cv); inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.create_window((0, 0), window=inner, anchor='nw', width=1290); cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        cv.bind_all('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units') if cv.winfo_exists() else None)
        rows = []  # các mục của bộ yêu cầu                                              # mỗi mục: dict + widget

        def same(a, b):
            return ' '.join(str(a or '').split()) == ' '.join(str(b or '').split())

        def txt(w):
            return w.get('1.0', 'end').strip()

        def mark(r):
            if r['type'] != 'rule': return
            e, v = txt(r['en_w']), txt(r['vn_w'])
            if not e: r['note'].config(text='')
            elif not v: r['note'].config(text='(chưa dịch)', foreground=WARN)
            elif not same(e, r['en0']) and same(v, r['vn0']): r['note'].config(text='⚠ tiếng Anh đã đổi — bấm Dịch Anh → Việt', foreground=WARN)
            else: r['note'].config(text='')

        def render():
            for w in inner.winfo_children(): w.destroy()
            inner.columnconfigure(2, weight=1, uniform='c'); inner.columnconfigure(3, weight=1, uniform='c')
            ttk.Label(inner, text='TIẾNG ANH — gửi AI vẽ', style='H.TLabel').grid(row=0, column=2, sticky='w')
            ttk.Label(inner, text='TIẾNG VIỆT — chỉ để đọc, không gửi', style='H.TLabel').grid(row=0, column=3, sticky='w', padx=(10, 0))
            gr = 1
            for idx, r in enumerate(rows):
                if r['type'] == 'section':
                    ttk.Label(inner, text=r['text'], font=(UI, 10, 'bold')).grid(row=gr, column=0, columnspan=4, sticky='w', pady=(12, 2))
                    gr += 1; continue
                if r['type'] == 'note':
                    ttk.Label(inner, text='Ghi chú: ' + r['text'], style='Muted.TLabel', wraplength=1200).grid(
                        row=gr, column=0, columnspan=4, sticky='w', pady=(4, 0))
                    gr += 1; continue
                ttk.Checkbutton(inner, text='Bật', variable=r['on_v']).grid(row=gr, column=0, sticky='nw', pady=3)
                ttk.Checkbutton(inner, text='Chỉ ở Mỹ', variable=r['us_v']).grid(row=gr, column=1, sticky='nw', padx=(2, 4), pady=3)
                h = max(2, min(5, len(r['en']) // 85 + 1))
                ew = tk.Text(inner, height=h, wrap='word', font=(UI, 10), undo=True); ew.insert('1.0', r['en'])
                ew.grid(row=gr, column=2, sticky='nwe', pady=3)
                vf = ttk.Frame(inner); vf.grid(row=gr, column=3, sticky='nwe', padx=(10, 0), pady=3)
                vw = tk.Text(vf, height=h, wrap='word', font=(UI, 10), undo=True, bg='#fffbe8'); vw.insert('1.0', r['vn'])
                vw.pack(fill='x')
                r['note'] = ttk.Label(vf, text='', style='Muted.TLabel'); r['note'].pack(anchor='w')
                tools = ttk.Frame(inner); tools.grid(row=gr, column=4, sticky='n', padx=(6, 0), pady=3)
                for t_, cmd, tip in (('↑', lambda i=idx: move(i, -1), 'lên'), ('↓', lambda i=idx: move(i, 1), 'xuống'),
                                     ('✕', lambda i=idx: delete(i), 'xóa')):
                    ttk.Button(tools, text=t_, width=3, command=cmd).pack(side='left', padx=1)
                r['en_w'], r['vn_w'] = ew, vw
                ew.bind('<KeyRelease>', lambda e, r=r: mark(r)); vw.bind('<KeyRelease>', lambda e, r=r: mark(r))
                mark(r); gr += 1

        def pull():                                            # lấy chữ đang gõ trong ô về dữ liệu trước khi vẽ lại
            for r in rows:
                if r['type'] == 'rule' and r.get('en_w') and r['en_w'].winfo_exists():
                    r['en'], r['vn'] = txt(r['en_w']), txt(r['vn_w'])

        def move(i, step):
            pull(); j = i + step
            while 0 <= j < len(rows) and rows[j]['type'] != 'rule': j += step
            if 0 <= j < len(rows):
                rows[i], rows[j] = rows[j], rows[i]; render()

        def delete(i):
            pull()
            if rows[i]['en'] and not messagebox.askyesno('Xóa yêu cầu', 'Xóa yêu cầu này?\n\n' + rows[i]['en'][:200], parent=win): return
            rows.pop(i); render()

        def add():
            pull()
            rows.append(dict(type='rule', en='', vn='', en0='', vn0='', on_v=tk.BooleanVar(value=True), us_v=tk.BooleanVar(value=False)))
            render(); win.after(50, lambda: (cv.yview_moveto(1.0), rows[-1]['vn_w'].focus_set()))

        for it in data['items']:
            if it['type'] == 'rule':
                rows.append(dict(type='rule', en=it['en'], vn=it['vn'], en0=it['en'], vn0=it['vn'],
                                 on_v=tk.BooleanVar(value=it['on']), us_v=tk.BooleanVar(value=it['us'])))
            else:
                rows.append(dict(it))
        render()

        def save(close=True):
            pull()
            items = []
            for r in rows:
                if r['type'] == 'rule':
                    items.append({'type': 'rule', 'en': r['en'], 'vn': r['vn'], 'on': r['on_v'].get(), 'us': r['us_v'].get()})
                    r['en0'], r['vn0'] = r['en'], r['vn']
                else:
                    items.append({k: r[k] for k in ('type', 'text')})
            P.write_rules_file(path, {'header': data['header'], 'hop': v_hop.get(), 'items': items}, name)
            self.refresh_rules(select=name)
            if close: win.destroy()
            else:
                for r in rows: mark(r)

        def translate(to_vi):
            ai = self.text_ai.get()
            if not ai:
                messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước.', parent=win); return
            pull()
            rr = [r for r in rows if r['type'] == 'rule']
            if to_vi:
                pick = [i for i, r in enumerate(rr) if r['en'] and (not r['vn'] or (not same(r['en'], r['en0']) and same(r['vn'], r['vn0'])))]
                if not pick:
                    if not messagebox.askyesno('Đã dịch hết', 'Yêu cầu nào cũng đã có tiếng Việt. Dịch lại tất cả?', parent=win): return
                    pick = [i for i, r in enumerate(rr) if r['en']]
                fields = {f'r{i}': rr[i]['en'] for i in pick}
            else:
                pick = [i for i, r in enumerate(rr) if r['vn'] and (not same(r['vn'], r['vn0']) or not r['en'])]
                if not pick:
                    messagebox.showinfo('Chưa sửa ô tiếng Việt nào', 'Sửa hoặc viết mới ở cột tiếng Việt trước, rồi bấm lại.', parent=win); return
                fields = {f'r{i}': rr[i]['vn'] for i in pick}
            folder = self.out_folder or P.HERE
            for b in (b_vi, b_en): b.config(state='disabled')
            status.config(text=f'Đang nhờ {ai} dịch {len(fields)} yêu cầu… (xem tab Chạy)')

            def job(factory):
                get, close = P.make_browser(factory)
                try:
                    return P.step_translate(ai, fields, to_vi, folder, get, self.log, 'yeu_cau')
                finally:
                    close()

            def done(res):
                if not win.winfo_exists(): return
                for k, v in (res or {}).items():
                    r = rr[int(k[1:])]
                    if to_vi: r['vn'] = str(v)
                    else: r['en'] = str(v)
                render(); save(close=False)
                status.config(text=f'Đã dịch {len(res or {})} yêu cầu và lưu.')
            self.with_chrome(job, done)

            def poll():
                if not win.winfo_exists(): return
                if self.busy: win.after(800, poll)
                else: [b.config(state='normal') for b in (b_vi, b_en)]
            win.after(800, poll)

        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        ttk.Button(bar, text='Lưu', style='Accent.TButton', command=save).pack(side='left')
        ttk.Button(bar, text='＋ Thêm yêu cầu', command=add).pack(side='left', padx=(8, 0))
        b_vi = ttk.Button(bar, text='🌐 Dịch Anh → Việt', command=lambda: translate(True)); b_vi.pack(side='left', padx=(12, 4))
        b_en = ttk.Button(bar, text='🌐 Dịch Việt → Anh (dòng tiếng Việt đã sửa / mới)', command=lambda: translate(False)); b_en.pack(side='left', padx=4)
        ttk.Button(bar, text='Mở file (Notepad)', command=lambda: self.open_path(path)).pack(side='left', padx=(12, 4))
        ttk.Button(bar, text='Hủy', command=win.destroy).pack(side='left', padx=4)
        status = ttk.Label(bar, text='', style='Muted.TLabel'); status.pack(side='left', padx=10)

    def new_rules(self):
        base = self.v_rules.get()
        name = simpledialog.askstring('Tạo bộ yêu cầu mới', f'Tên bộ mới (chép từ bộ "{base}"):', parent=self)
        if not name or not name.strip(): return
        if name.strip() in P.rules_presets() and not messagebox.askyesno('Ghi đè?', f'Đã có bộ "{name.strip()}". Ghi đè?'): return
        name = P.new_rules_preset(name.strip(), base)
        P.set_rules_choice(name); self.refresh_rules(select=name); self.edit_rules()

    def refresh_final(self):
        if not self.layout:
            self.final_lbl.config(image=self._blank, text='Chưa có gói video'); return
        im = T.compose(self.shaded(), self.layout).convert('RGB').resize((PW, PH), Image.LANCZOS)
        self._final_tk = ImageTk.PhotoImage(im)
        self.final_lbl.config(image=self._final_tk, text='')
        if self.img:
            self.save_thumb(False)
        else:
            self.final_msg.config(text='Đang là ảnh nền tạm. Bấm "Tạo ảnh", chọn ảnh có sẵn hoặc dán ảnh để ghép.')

    def save_thumb(self, notify):
        if not self.need_pkg(): return
        if not self.img:
            if notify: messagebox.showinfo('Chưa có ảnh', 'Tạo ảnh hoặc chọn ảnh nền trước đã.')
            return
        out = P.thumb_path(self.out_folder, self.ch())
        self.d['bo_cuc'] = self.layout; self.save_pkg()
        # Ghép chữ trên ảnh ĐỘ PHÂN GIẢI GỐC (không thu nhỏ còn 1280 nên không mờ). Chạy nền để tool không bị đứng;
        # bấm / sửa liên tục thì chỉ lần sửa cuối cùng được ghi ra file.
        lay, img = copy.deepcopy(self.layout), self.img
        self._thumb_req = getattr(self, '_thumb_req', 0) + 1
        req = self._thumb_req
        if not hasattr(self, '_thumb_lock'): self._thumb_lock = threading.Lock()
        self.final_msg.config(text='Đang lưu thumbnail độ nét gốc…')

        def work():
            with self._thumb_lock:
                if req != self._thumb_req: return
                tmp = out + '.dang_luu.jpg'
                try:
                    im = T.render(img, lay, tmp)
                    if req != self._thumb_req:
                        os.remove(tmp); return
                    os.replace(tmp, out)
                    kb = os.path.getsize(out) // 1024
                    msg = f'Đã lưu: {out}  ({im.width}×{im.height} JPG, {kb} KB, giữ độ nét ảnh gốc)'
                except Exception as e:
                    msg = f'Không lưu được thumbnail: {e}'
            def show():
                if req == self._thumb_req: self.final_msg.config(text=msg)
                if notify: self.log(msg.replace('Đã lưu: ', 'Đã lưu thumbnail → '))
            try: self.after(0, show)
            except RuntimeError: pass
        threading.Thread(target=work, daemon=True).start()

    def ensure_clean(self):
        """Ảnh nền làm từ bản tool cũ chưa xóa logo: xóa một lần, giữ bản gốc *_raw để hoàn tác."""
        if not self.img or not os.path.exists(self.img) or os.path.exists(self.raw_path()): return
        import shutil; shutil.copyfile(self.img, self.raw_path())
        try:
            if T.clean_image_file(self.img): self.log('Đã xóa logo Gemini trên ảnh nền.')
        except Exception as e:
            self.log(f'Không xóa được logo: {e}')

    def raw_path(self):
        b, ext = os.path.splitext(self.img)
        return b + '_raw' + ext

    def click_logo(self, e):
        if not self.v_logo.get() or not self.img: return
        x, y = T.preview_to_src(self.img, e.x * SC, e.y * SC)
        raw = self.raw_path()
        if not os.path.exists(raw):
            import shutil; shutil.copyfile(self.img, raw)        # giữ bản gốc để hoàn tác
        try:
            ok = T.clean_image_file(self.img, near=(x, y))
        except Exception as ex:
            messagebox.showerror('Không xóa được', str(ex)); return
        self.set_image(self.img)
        self.final_msg.config(text='Đã xóa logo chỗ bạn bấm. Còn sót thì bấm thêm lần nữa.' if ok else
                              'Không thấy logo ở chỗ đó. Bấm đúng vào giữa ngôi sao.')

    def undo_logo(self):
        if not self.img: return
        raw = self.raw_path()
        if not os.path.exists(raw):
            messagebox.showinfo('Hoàn tác', 'Chưa có bản gốc để hoàn tác.'); return
        import shutil; shutil.copyfile(raw, self.img)
        self.set_image(self.img)
        self.final_msg.config(text='Đã trả lại ảnh gốc (còn logo).')

    def set_image(self, path):
        self.img = path; self._photo_cache.clear(); self._shade_key = None
        self.render_prompt(); self.refresh_final(); self.draw_layout()
        self.update_pick_btn()

    def update_pick_btn(self):
        """Nút "Chọn ảnh khác…" ghi số ảnh đang có để chọn."""
        try:
            n = len(P.flow_variants(self.out_folder)) + len(P.history_images(self.out_folder)) if self.out_folder else 0
            self.pick_btn.config(text=f'🖼  Chọn ảnh khác… ({n} ảnh đã vẽ)' if n else '🖼  Chọn ảnh khác…')
        except Exception:
            pass

    def gen_image(self):
        if not self.need_pkg(): return
        ai = self.image_ai.get()
        if not ai:
            messagebox.showwarning('Thiếu AI', 'Chọn AI tạo ảnh trước.'); return
        self.save_chrome(); self.img_info.config(text=f'Đang nhờ {ai} tạo ảnh… xem tiến trình ở tab Chạy.')
        d, folder = self.d, self.out_folder

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_image(ai, d, folder, get, self.log)
            finally:
                close()

        def done(img):
            self.set_image(img)
            if ai == 'Flow':                                   # Flow vẽ nhiều phương án → mở bảng chọn ảnh
                self.after(300, self.auto_choose_variant)
        self.with_chrome(job, done, buttons=[self.gen_btn])

    def gen_from_parts(self):
        """Flow vẽ riêng nhân vật + bối cảnh, rồi ghép thành ảnh nền thumbnail."""
        if not self.need_pkg(): return
        ai = self.text_ai.get()
        redo = self.v_parts_redo.get()
        has = bool((self.d.get('thanh_phan') or {}).get('nhan_vat'))
        story = None
        if redo or not has or not self.d.get('canh_anh'):
            if not ai:
                messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước (AI sẽ mô tả nhân vật, bối cảnh).'); return
            src = P.find_story_file(self.d, self.out_folder)
            if not src:
                src = filedialog.askopenfilename(title='Chọn file truyện của gói này',
                                                 initialdir=os.path.dirname(os.path.abspath(self.out_folder)),
                                                 filetypes=[('Truyện', '*.txt *.srt'), ('Tất cả', '*.*')])
                if not src: return
            story = P.read_story(src)
            self.d['file_truyen'] = os.path.abspath(src)
        self.save_chrome()
        self.img_info.config(text='Đang vẽ nhân vật + bối cảnh trên Flow rồi ghép… xem tiến trình ở tab Chạy.')
        d, folder, ch = self.d, self.out_folder, self.ch()

        def job(factory):
            get, close = P.make_browser(factory)
            try:
                return P.step_image_parts(d, folder, get, self.log, ai=ai, story=story, ch=ch, redo=redo)
            finally:
                close()

        def done(img):
            self.v_parts_redo.set(False)
            self.render_prompt()
            self.set_image(img)
            self.after(300, self.auto_choose_variant)
        self.with_chrome(job, done, buttons=[self.parts_btn, self.gen_btn])

    def auto_choose_variant(self):
        """Flow vẽ xong nhiều phương án → mở luôn bảng chọn ảnh (như trước), không bắt bạn tự đi tìm nút."""
        if self.out_folder and len(P.flow_variants(self.out_folder)) > 1:
            self.choose_flow_variant()

    def parts_window(self):
        """Bảng thành phần: mỗi nhân vật / bối cảnh 1 hàng, bấm ảnh để chọn phương án, vẽ lại riêng phần chưa ưng, rồi ghép lại."""
        if not self.need_pkg(): return
        if not (self.d.get('thanh_phan') or {}).get('nhan_vat'):
            messagebox.showinfo('Chưa có thành phần', 'Gói này chưa vẽ thành phần. Bấm "🧩 Vẽ nhân vật + bối cảnh trước rồi ghép".'); return
        old = getattr(self, '_parts_win', None)
        if old is not None and old.winfo_exists():
            old.destroy()
        win = tk.Toplevel(self); win.title('Thành phần ảnh: chọn / vẽ lại từng phần'); win.transient(self)
        self._parts_win = win
        self._pw_imgs = []
        folder = self.out_folder
        pd = P.parts_dir(folder)
        ttk.Label(win, text='Bấm vào 1 phương án để dùng (viền vàng = đang dùng). Phần nào chưa ưng: "Vẽ lại phần này" '
                            '(sửa mô tả nếu muốn). Chọn xong bấm "Ghép lại" ở dưới.', style='Muted.TLabel',
                  wraplength=900).pack(anchor='w', padx=10, pady=(8, 4))
        body = ttk.Frame(win); body.pack(fill='both', expand=True, padx=10)

        def thumb(p, size=(220, 124)):
            try:
                im = Image.open(p).convert('RGB'); im.thumbnail(size, Image.LANCZOS)
            except Exception:
                im = Image.new('RGB', size, (60, 60, 60))
            t = ImageTk.PhotoImage(im); self._pw_imgs.append(t); return t

        for r, (fn, label, prompt) in enumerate(P.part_prompts(self.d)):
            cur = os.path.join(pd, fn)
            vs = P.part_variants(folder, fn)
            chon = ((self.d.get('thanh_phan') or {}).get('chon') or {}).get(fn)
            row = ttk.Frame(body); row.grid(row=r, column=0, sticky='w', pady=6)
            ttk.Label(row, text=label, font=(UI, 10, 'bold'), width=26, wraplength=190).pack(side='left', anchor='n')
            if not vs and os.path.isfile(cur):
                vs = [cur]                                        # gói vẽ trước bản này: chỉ có 1 ảnh
                chon = fn
            if not vs:
                ttk.Label(row, text='(chưa vẽ)', style='Muted.TLabel').pack(side='left', padx=6)
            for i, v in enumerate(vs, 1):
                on = os.path.basename(v) == (chon or os.path.basename(vs[0]))
                fr = tk.Frame(row, bg=GOLD if on else '#d0d4d9', padx=3, pady=3); fr.pack(side='left', padx=4)
                lb = tk.Label(fr, image=thumb(v), cursor='hand2', bd=0); lb.pack()
                tk.Label(fr, text=f'Phương án {i}' + ('  ·  ĐANG DÙNG' if on else ''), bg=fr['bg'], font=(UI, 9)).pack(fill='x')
                if v != cur:
                    def pick(e=None, fn=fn, v=v, i=i, label=label):
                        P.use_part_variant(folder, fn, v, self.d)
                        self.log(f'Thành phần {label}: dùng phương án {i}.')
                        self.parts_window()
                    lb.bind('<Button-1>', pick)
            ttk.Button(row, text='✎ Sửa / vẽ lại phần này…',
                       command=lambda fn=fn, label=label, prompt=prompt: self.redraw_part(fn, label, prompt)).pack(side='left', padx=8)

        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        def compose():
            win.destroy()
            self.v_parts_redo.set(False)
            self.gen_from_parts()
        ttk.Button(bar, text='🧩 Ghép lại ảnh từ các phần đang chọn', style='Accent.TButton', command=compose).pack(side='left')
        ttk.Button(bar, text='Mở thư mục thành phần', command=lambda: self.open_path(pd)).pack(side='left', padx=6)
        ttk.Button(bar, text='Đóng', command=win.destroy).pack(side='right')

    def redraw_part(self, fn, label, prompt=None):
        """Sửa 1 nhân vật / bối cảnh như "Sửa cảnh ảnh": trái tiếng Anh (gửi Flow vẽ), phải tiếng Việt (chỉ để đọc).
        Bấm "Vẽ lại": tiếng Việt vừa sửa được tự dịch sang tiếng Anh, rồi tool tự gửi Flow vẽ lại RIÊNG phần này."""
        src, keys = P.part_fields(self.d, fn)
        win = tk.Toplevel(self); win.title(f'Sửa {label} (điền vào mẫu prompt vẽ thành phần)'); win.geometry('1340x640')
        win.transient(self)
        ttk.Label(win, text='Cột TRÁI tiếng Anh: gửi Flow vẽ. Cột PHẢI tiếng Việt: chỉ để bạn đọc / sửa, KHÔNG gửi.\n'
                            'Sửa tiếng Việt rồi bấm "Vẽ lại phần này": tool tự dịch sang tiếng Anh rồi tự gửi Flow vẽ lại. '
                            'Để nguyên mà bấm Vẽ lại thì Flow vẽ phương án khác với cùng mô tả.',
                  style='Muted.TLabel', justify='left').pack(anchor='w', padx=10, pady=(8, 2))
        inner = ttk.Frame(win); inner.pack(fill='both', expand=True, padx=10)
        inner.columnconfigure(0, weight=1, uniform='c'); inner.columnconfigure(1, weight=1, uniform='c')
        ttk.Label(inner, text='TIẾNG ANH — gửi Flow vẽ', style='H.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(inner, text='TIẾNG VIỆT — chỉ để đọc, không gửi', style='H.TLabel').grid(row=0, column=1, sticky='w', padx=(10, 0))
        en, vn, notes, vn0, goc = {}, {}, {}, {}, {}
        r = 1
        for k, lab, h in keys:
            ttk.Label(inner, text=lab, font=(UI, 9, 'bold')).grid(row=r, column=0, sticky='w', pady=(6, 0))
            notes[k] = ttk.Label(inner, text='', style='Muted.TLabel'); notes[k].grid(row=r, column=1, sticky='w', padx=(10, 0), pady=(6, 0))
            r += 1
            tx = tk.Text(inner, height=h, wrap='word', font=(UI, 10), undo=True); tx.insert('1.0', src.get(k, ''))
            tx.grid(row=r, column=0, sticky='nswe'); en[k] = tx
            tv = tk.Text(inner, height=h, wrap='word', font=(UI, 10), undo=True, bg='#fffbe8'); tv.insert('1.0', src.get(k + '_vi', ''))
            tv.grid(row=r, column=1, sticky='nswe', padx=(10, 0)); vn[k] = tv
            vn0[k] = src.get(k + '_vi', ''); goc[k] = src.get(k + '_vi_goc')
            inner.rowconfigure(r, weight=h)
            r += 1

        def cur_en(k): return ' '.join(en[k].get('1.0', 'end').split())
        def cur_vn(k): return vn[k].get('1.0', 'end').strip()
        def same(a, b): return ' '.join(str(a or '').split()) == ' '.join(str(b or '').split())
        def vn_changed(): return [k for k in vn if cur_vn(k) and not same(cur_vn(k), vn0[k])]

        def mark():
            changed = vn_changed()
            for k in en:
                if k in changed:
                    notes[k].config(text='✎ đã sửa tiếng Việt — khi Vẽ lại tool tự dịch sang tiếng Anh', foreground=WARN)
                elif not cur_en(k):
                    notes[k].config(text='')
                elif not cur_vn(k):
                    notes[k].config(text='(chưa dịch — bấm Dịch Anh → Việt để đọc)', foreground=WARN)
                elif goc.get(k) is not None and not same(goc[k], cur_en(k)):
                    notes[k].config(text='⚠ tiếng Anh đã đổi sau khi dịch — bấm Dịch Anh → Việt', foreground=WARN)
                else:
                    notes[k].config(text='')
        mark()
        for w in list(en.values()) + list(vn.values()):
            w.bind('<KeyRelease>', lambda e: mark())

        def save():
            P.save_part_fields(self.d, fn, {k: cur_en(k) for k in en}, {k: cur_vn(k) for k in vn}, goc)
            self.save_pkg()

        def busy_ui(on, msg=''):
            for b in (b_draw, b_vi, b_en, b_save): b.config(state='disabled' if on else 'normal')
            status.config(text=msg)

        def poll():                                           # lỗi giữa chừng: mở lại nút khi tool hết bận
            if not win.winfo_exists(): return
            if self.busy: win.after(800, poll)
            else: busy_ui(False, status.cget('text'))

        def need_ai():
            ai = self.text_ai.get()
            if not ai:
                messagebox.showwarning('Thiếu AI', 'Chọn "AI viết chữ" ở tab Chạy trước (để dịch).', parent=win)
            return ai

        def apply_trans(res, to_vi):
            for k, v in (res or {}).items():
                if k not in en: continue
                v = ' '.join(v) if isinstance(v, list) else str(v)
                if to_vi:
                    vn[k].delete('1.0', 'end'); vn[k].insert('1.0', v); vn0[k] = v; goc[k] = cur_en(k)
                else:
                    en[k].delete('1.0', 'end'); en[k].insert('1.0', v); goc[k] = cur_en(k); vn0[k] = cur_vn(k)

        def translate(to_vi):
            ai = need_ai()
            if not ai: return
            if to_vi:
                ks = [k for k in en if cur_en(k) and (not cur_vn(k) or not same(goc.get(k), cur_en(k)))] or [k for k in en if cur_en(k)]
                fields = {k: cur_en(k) for k in ks}
            else:
                ks = vn_changed()
                if not ks:
                    messagebox.showinfo('Chưa sửa ô tiếng Việt nào', 'Sửa cột tiếng Việt trước rồi bấm lại.', parent=win); return
                fields = {k: cur_vn(k) for k in ks}
            folder, kenh = self.out_folder, self.ch_name or ''
            busy_ui(True, f'Đang nhờ {ai} dịch… (xem tab Chạy)')

            def job(factory):
                get, close = P.make_browser(factory)
                try:
                    return P.step_translate(ai, fields, to_vi, folder, get, self.log, kenh)
                finally:
                    close()

            def done(res):
                if not win.winfo_exists(): return
                apply_trans(res, to_vi); mark(); save()
                busy_ui(False, f'Đã dịch {len(res or {})} ô và lưu.')
            self.with_chrome(job, done); win.after(800, poll)

        def draw():
            ks = vn_changed()
            ai = need_ai() if ks else None
            if ks and not ai: return
            fields = {k: cur_vn(k) for k in ks}
            save()                                            # lưu tiếng Anh đang có (kể cả bạn sửa thẳng cột trái)
            d, folder, kenh = self.d, self.out_folder, self.ch_name or ''
            busy_ui(True, f'Đang {"dịch rồi " if ks else ""}gửi Flow vẽ lại {label}… (xem tab Chạy)')
            self.save_chrome()
            self.img_info.config(text=f'Đang vẽ lại {label} trên Flow… xem tiến trình ở tab Chạy.')

            def job(factory):
                get, close = P.make_browser(factory)
                try:
                    res = {}
                    if fields:
                        res = P.step_translate(ai, fields, False, folder, get, self.log, kenh)
                        missing = [k for k in fields if k not in res]
                        if missing:
                            raise ValueError('AI chưa dịch được ô: ' + ', '.join(missing) + '. Bấm Vẽ lại lần nữa.')
                        en_new = {k: (' '.join(v) if isinstance(v, list) else str(v)) for k, v in res.items()}
                        P.save_part_fields(d, fn, en_new, dict(fields), dict(en_new))
                        self.log(f'Đã dịch phần tiếng Việt bạn sửa của {label} sang tiếng Anh.')
                    return res, P.draw_part(d, folder, get, self.log, fn)
                finally:
                    close()

            def done(out):
                if win.winfo_exists():
                    win.destroy()
                self.log(f'Xong: {label} đã vẽ lại. Chọn phương án trong bảng Thành phần rồi bấm "Ghép lại".')
                self.parts_window()
            self.with_chrome(job, done, buttons=[self.parts_btn, self.gen_btn]); win.after(800, poll)

        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        b_draw = ttk.Button(bar, text='🔄 Vẽ lại phần này (tự gửi Flow)', style='Accent.TButton', command=draw); b_draw.pack(side='left')
        b_save = ttk.Button(bar, text='Lưu', command=lambda: (save(), status.config(text='Đã lưu.'))); b_save.pack(side='left', padx=6)
        b_vi = ttk.Button(bar, text='🌐 Dịch Anh → Việt', command=lambda: translate(True)); b_vi.pack(side='left', padx=(12, 4))
        b_en = ttk.Button(bar, text='🌐 Dịch Việt → Anh (ô tiếng Việt đã sửa)', command=lambda: translate(False)); b_en.pack(side='left', padx=4)
        ttk.Button(bar, text='Hủy', command=win.destroy).pack(side='left', padx=6)
        status = ttk.Label(bar, text='', style='Muted.TLabel'); status.pack(side='left', padx=10)

    def open_parts(self):
        if not self.need_pkg(): return
        pd = P.parts_dir(self.out_folder)
        if not os.path.isdir(pd):
            messagebox.showinfo('Chưa có thành phần', 'Gói này chưa vẽ thành phần. Bấm "🧩 Vẽ nhân vật + bối cảnh trước rồi ghép".'); return
        self.open_path(pd)

    def save_flow_opts(self):
        self.cfg['flow_model'] = self.v_flow_model.get().strip() or 'Nano Banana 2.1'
        self.cfg['flow_so_anh'] = int(self.v_flow_n.get() or 4)
        self.save_cfg()

    def choose_flow_variant(self):
        """Bảng chọn ảnh nền: các ảnh vừa vẽ ở trên, ảnh các lần vẽ trước ở dưới. Bấm ảnh nào thì dùng ảnh đó."""
        if not self.need_pkg(): return
        folder = self.out_folder
        vs, old = P.flow_variants(folder), P.history_images(folder)
        if not vs and not old:
            messagebox.showinfo('Chưa có ảnh', 'Gói này chưa có ảnh nào vẽ bằng Flow. '
                                'Chọn "Flow" ở ô AI tạo ảnh rồi bấm Tạo ảnh.'); return
        w0 = getattr(self, '_pick_win', None)
        if w0 is not None and w0.winfo_exists():
            w0.destroy()
        cur = self.d.get('flow_chon', os.path.basename(vs[0]) if vs else '')
        win = tk.Toplevel(self); win.title(f'Chọn ảnh khác ({len(vs) + len(old)} ảnh)'); win.transient(self)
        win.geometry('1010x760'); self._pick_win = win
        ttk.Label(win, text='Bấm vào ảnh muốn dùng (viền vàng = đang dùng). Chữ thumbnail tự ghép lại lên ảnh mới. '
                            'Phím 1–4: chọn nhanh ảnh vừa vẽ.', style='Muted.TLabel').pack(anchor='w', padx=10, pady=(8, 4))
        body = ttk.Frame(win); body.pack(fill='both', expand=True, padx=10)
        cv = tk.Canvas(body, highlightthickness=0); sb = ttk.Scrollbar(body, orient='vertical', command=cv.yview)
        inner = ttk.Frame(cv); inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.create_window((0, 0), window=inner, anchor='nw'); cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        win.bind('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units'))
        self._fv_imgs = []

        def use(v, name):
            self.set_image(P.use_flow_variant(v, self.d, folder))
            self.img_info.config(text=f'Đang dùng {name}.')
            self.log(f'Đổi ảnh nền sang {name} ({os.path.basename(v)}).')
            win.destroy()

        def grid(paths, row0, cols, size, title, names):
            sec = ttk.Frame(inner); sec.grid(row=row0, column=0, sticky='w')      # mỗi phần 1 khung riêng, cột không lệch nhau
            ttk.Label(sec, text=title, font=(UI, 10, 'bold')).grid(row=0, column=0, columnspan=cols, sticky='w', pady=(6, 2))
            for i, v in enumerate(paths):
                try:
                    im = Image.open(v).convert('RGB'); wh = f'{im.size[0]}×{im.size[1]}'
                    im.thumbnail(size, Image.LANCZOS)
                except Exception:
                    im = Image.new('RGB', size, (60, 60, 60)); wh = 'lỗi ảnh'
                tkim = ImageTk.PhotoImage(im); self._fv_imgs.append(tkim)
                on = os.path.basename(v) == cur
                fr = tk.Frame(sec, bg=GOLD if on else '#d0d4d9', padx=3, pady=3)
                fr.grid(row=1 + i // cols, column=i % cols, padx=5, pady=5, sticky='n')
                lb = tk.Label(fr, image=tkim, cursor='hand2', bd=0); lb.pack()
                tk.Label(fr, text=f'{names[i]}  ·  {wh}' + ('  ·  ĐANG DÙNG' if on else ''), bg=fr['bg'],
                         font=(UI, 9, 'bold' if on else 'normal')).pack(fill='x')
                lb.bind('<Button-1>', lambda e, v=v, n=names[i]: use(v, n))
            return row0 + 1

        r = 0
        if vs:
            r = grid(vs, r, 2, (470, 265), f'Lần vẽ mới nhất ({len(vs)} ảnh)', [f'Ảnh {i + 1}' for i in range(len(vs))])
            for i, v in enumerate(vs[:4]):
                win.bind(f'<Key-{i + 1}>', lambda e, v=v, i=i: use(v, f'Ảnh {i + 1}'))
        if old:
            def nm(p):
                b = os.path.basename(p)                       # 1106_231500_anh_flow_2.png
                m = re.match(r'(\d\d)(\d\d)_(\d\d)(\d\d)\d\d_anh_flow_(\d+)', b)
                return f'{m.group(2)}/{m.group(1)} {m.group(3)}:{m.group(4)} · ảnh {m.group(5)}' if m else b
            grid(old, r, 3, (305, 172), f'Các lần vẽ trước ({len(old)} ảnh, mới nhất trước)', [nm(p) for p in old])
        bar = ttk.Frame(win); bar.pack(fill='x', padx=10, pady=8)
        if old:
            ttk.Button(bar, text='Mở thư mục ảnh cũ', command=lambda: self.open_path(os.path.join(folder, P.IMG_HISTORY_DIR))).pack(side='left')
        ttk.Button(bar, text='Đóng', command=win.destroy).pack(side='right')
        win.focus_set()

    def next_flow_variant(self):                                   # giữ tên cũ cho chỗ khác gọi
        self.choose_flow_variant()

    def pick_image(self):
        if not self.need_pkg(): return
        p = filedialog.askopenfilename(filetypes=[('Ảnh', '*.png *.jpg *.jpeg *.webp')])
        if p:
            self.set_image(P.use_image_file(p, self.d, self.out_folder))

    def paste_image(self):
        if not self.need_pkg(): return
        try:
            from PIL import ImageGrab
            g = ImageGrab.grabclipboard()
        except Exception as e:
            messagebox.showwarning('Không dán được', f'Không đọc được clipboard: {e}'); return
        if isinstance(g, list) and g and os.path.isfile(g[0]):
            self.set_image(P.use_image_file(g[0], self.d, self.out_folder)); return
        if isinstance(g, Image.Image):
            dst = os.path.join(self.out_folder, 'anh_goc.png'); g.convert('RGB').save(dst)
            g.convert('RGB').save(os.path.join(self.out_folder, 'anh_goc_raw.png'))
            try:
                T.clean_image_file(dst)
            except Exception:
                pass
            self.d['anh'] = dst; self.save_pkg(); self.set_image(dst); return
        messagebox.showinfo('Chưa có ảnh', 'Clipboard chưa có ảnh. Trên trang AI, bấm chuột phải vào ảnh → Sao chép hình ảnh, rồi bấm lại.')

    def on_ctrl_v(self, e):
        if self.nb.select() == str(self.tabs['image']) and not isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text)):
            self.paste_image()

    def copy_image(self):
        if not self.need_pkg(): return
        out = P.thumb_path(self.out_folder, self.ch())
        if not self.img or not os.path.exists(out):
            messagebox.showinfo('Chưa có ảnh', 'Chưa có thumbnail hoàn chỉnh để copy.'); return
        if os.name != 'nt':
            messagebox.showinfo('Copy ảnh', f'Copy ảnh chỉ có trên Windows. File nằm ở:\n{out}'); return
        p = out.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
              f"$i=[System.Drawing.Image]::FromFile('{p}'); [System.Windows.Forms.Clipboard]::SetImage($i); $i.Dispose()")
        r = subprocess.run(['powershell', '-NoProfile', '-STA', '-Command', ps], capture_output=True, text=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.final_msg.config(text='Đã copy ảnh, dán thẳng vô YouTube Studio.' if r.returncode == 0 else f'Không copy được ảnh: {r.stderr[:200]}')

    def open_thumb(self):
        if not self.d: return
        out = P.thumb_path(self.out_folder, self.ch())
        if os.path.exists(out):
            os.startfile(out) if os.name == 'nt' else subprocess.Popen(['xdg-open', out])

    # ================= CHROME =================
    def pick_chrome_exe(self):
        cur = B.clean_exe(self.v_exe.get())
        start = os.path.dirname(cur) if cur and os.path.isdir(os.path.dirname(cur)) else None
        p = filedialog.askopenfilename(title='Chọn chrome.exe', initialdir=start,
                                       filetypes=[('chrome.exe', 'chrome.exe'), ('Chương trình', '*.exe')])
        if p:
            self.v_exe.set(os.path.normpath(p)); self.save_chrome()
            self.log(f'Đã đổi Chrome sang: {self.cfg["chrome_exe"]}')

    def save_chrome(self):
        exe = B.set_chrome_exe(self.cfg, self.v_exe.get())
        if exe != self.v_exe.get():
            self.v_exe.set(exe)                         # bỏ dấu ngoặc kép, chuẩn hóa \
        self.save_cfg()

    def toggle_hide(self):
        self.cfg['an_chrome'] = self.v_hide.get(); self.save_cfg()
        if self.v_hide.get():
            self.log('Bật chạy ẩn: lần chạy tới cửa sổ Chrome sẽ nằm ngoài màn hình. '
                     'Nếu Chrome đang mở từ trước, bấm "Ẩn ngay"; nếu trang chờ mãi không chạy khi ẩn, đóng Chrome để tool mở lại.')
        else:
            self.show_chrome()

    def _chrome_bg(self, fn, msg):
        def go():
            try:
                fn()
            except Exception as e:
                self.log(f'{msg}: {e}')
        threading.Thread(target=go, daemon=True).start()

    def show_chrome(self):
        self._chrome_bg(lambda: B.show_chrome(self.cfg.get('debug_port'), self.log), 'Không hiện được Chrome')

    def hide_chrome_now(self):
        def go():
            port = int(self.cfg.get('debug_port', 9333))
            if not B._port_open(port):
                self.log('Chrome của tool chưa mở. Bật ô "Ẩn Chrome khi chạy" rồi bấm Chạy, Chrome sẽ mở ẩn.'); return
            pw = B.sync_playwright().start()
            try:
                br = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                for ctx in br.contexts:
                    for pg in ctx.pages[:1]:
                        B._set_window(ctx, pg, True)
                self.log('Đã ẩn Chrome (cửa sổ nằm ngoài màn hình).')
            finally:
                pw.stop()
        self._chrome_bg(go, 'Không ẩn được Chrome')

    def save_cfg(self):
        """Lưu config của tool nhưng giữ các mục do phần khác ghi (bộ yêu cầu ảnh, ô Thước...)."""
        try:
            disk = B.load_json('config.json')
        except Exception:
            disk = {}
        for k in ('yeu_cau_anh', 'yeu_cau_da_chuyen', 'kieu_anh'):   # các mục này do pipeline ghi
            if k in disk:
                self.cfg[k] = disk[k]
        B.save_json('config.json', self.cfg)

    def show_exe_state(self):
        exe = B.clean_exe(self.v_exe.get())
        if exe and os.path.isfile(exe):
            self.exe_info.config(text=f'✔ Đã thấy chrome.exe', foreground=OK)
        else:
            self.exe_info.config(text='✖ Không thấy chrome.exe ở đường dẫn này. Bấm "Chọn..." hoặc "Tự tìm".', foreground=WARN)

    def sync_exe_from_config(self):
        """Browser có thể tự đổi đường dẫn (tìm thấy Chrome ở chỗ mới) → cập nhật lại ô nhập."""
        try:
            c = B.load_json('config.json')
        except Exception:
            return
        for k in ('chrome_exe', 'chrome_exe_rel'):
            if c.get(k) is not None:
                self.cfg[k] = c[k]
        if c.get('chrome_exe') and c['chrome_exe'] != self.v_exe.get():
            self.v_exe.set(c['chrome_exe'])

    def pick_from_candidates(self, cands):
        """Chọn 1 trong các chrome.exe tìm được, hoặc tự duyệt file. Trả về đường dẫn hay None."""
        if cands:
            v = self.choose_from(cands + ['(Duyệt tìm file khác…)'], 'Chọn Chrome portable có tài khoản của bạn')
            if v and not v.startswith('('):
                return v
            if not v:
                return None
        p = filedialog.askopenfilename(title='Chọn chrome.exe', filetypes=[('chrome.exe', 'chrome.exe'), ('Chương trình', '*.exe')])
        return os.path.normpath(p) if p else None

    def auto_find_chrome(self):
        self.exe_info.config(text='Đang tìm chrome.exe trên các ổ đĩa…', foreground=WARN)
        def work():
            cands = B.find_chrome()
            def done():
                if not cands:
                    self.exe_info.config(text='Không tìm thấy chrome.exe nào. Bấm "Chọn..." để chỉ đường dẫn.', foreground=WARN); return
                v = cands[0] if len(cands) == 1 else self.pick_from_candidates(cands)
                if v:
                    self.v_exe.set(v); self.save_chrome(); self.log(f'Dùng Chrome: {self.cfg["chrome_exe"]}')
                self.show_exe_state()
            self.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def check_chrome_on_start(self):
        """Mở tool trên máy khác / Chrome đã chuyển chỗ: tự tìm lại theo đường dẫn tương đối hoặc quét ổ đĩa."""
        if os.path.isfile(B.clean_exe(self.v_exe.get())):
            self.show_exe_state(); return
        try:
            exe = B.resolve_exe(dict(self.cfg), self.log, save=False)
        except B.ChromeNotFound as e:
            self.show_exe_state()
            if e.candidates:
                self.log(f'Không thấy Chrome ở "{e.wanted}". Tìm thấy {len(e.candidates)} chrome.exe, bấm "Tự tìm" để chọn.')
            return
        except Exception:
            return
        self.v_exe.set(exe); self.save_chrome()
        self.log(f'Không thấy Chrome ở đường dẫn cũ, đã tự chuyển sang: {exe}')

    def test_chrome(self):
        self.save_chrome()
        def job(factory):
            b = factory(); b.start()
            for name in [k for k in b.sites if not k.startswith('_')]:
                b._new_page().goto(b.sites[name]['url'])
            b.stop()
            self.log('Đã mở các trang AI trong Chrome của bạn. Kiểm tra đã đăng nhập chưa.')
            return True
        self.with_chrome(job)

    # ================= TAB KÊNH =================
    def build_channels(self):
        t, pad = self.tabs['ch'], {'padx': 8, 'pady': 4}
        left = ttk.Frame(t); left.pack(side='left', fill='y', **pad)
        ttk.Label(left, text='Danh sách kênh').pack(anchor='w')
        self.ch_list = tk.Listbox(left, width=26, height=20, exportselection=False)
        self.ch_list.pack(fill='y', expand=True)
        self.ch_list.bind('<<ListboxSelect>>', self.load_channel)
        ttk.Button(left, text='+ Kênh mới', command=self.new_channel).pack(fill='x', pady=2)
        ttk.Button(left, text='Xóa kênh', command=self.del_channel).pack(fill='x')
        right = ttk.Frame(t); right.pack(side='left', fill='both', expand=True, **pad)
        self.fv = {}
        for i, (lab, key) in enumerate(FIELDS):
            ttk.Label(right, text=lab).grid(row=i, column=0, sticky='w', pady=3)
            v = tk.StringVar(); self.fv[key] = v
            ttk.Entry(right, textvariable=v, width=56).grid(row=i, column=1, sticky='we')
        ttk.Label(right, text='Màu thumbnail').grid(row=len(FIELDS), column=0, sticky='w', pady=3)
        self.fv['palette'] = tk.StringVar(value='do-den-vang')
        ttk.Combobox(right, textvariable=self.fv['palette'], values=list(T.PALETTES), state='readonly').grid(row=len(FIELDS), column=1, sticky='w')
        ttk.Button(right, text='Lưu kênh', command=self.save_channel).grid(row=len(FIELDS) + 1, column=1, sticky='w', pady=8)
        ttk.Label(right, text='Ví dụ hashtag: #NguoiXaXu #ChuyenVietKieu #VietKieuMy\n'
                              'Ví dụ playlist: Chuyện Đời Bên Mỹ; Nhớ Quê; Truyện Đêm Khuya Dễ Ngủ\n'
                              'Độ tuổi khán giả: AI viết tiêu đề, mô tả, tag, chữ thumbnail hợp với tuổi này (vd 45-75, 30-55, 18-35)\n'
                              'Màu: do-den-vang, xanh-trang-cam, tim-trang-vang, xanhla-trang-do, den-trang-do',
                  foreground='gray').grid(row=len(FIELDS) + 2, column=0, columnspan=2, sticky='w')
        right.columnconfigure(1, weight=1)
        self.refresh_channels()

    def refresh_channels(self, select=None):
        self.ch_list.delete(0, 'end')
        for n in self.channels: self.ch_list.insert('end', n)
        self.ch_combo['values'] = list(self.channels)
        if self.channel.get() not in self.channels:
            self.channel.set(next(iter(self.channels), ''))
        if select in self.channels:
            i = list(self.channels).index(select); self.ch_list.selection_set(i); self.load_channel()

    def load_channel(self, _=None):
        sel = self.ch_list.curselection()
        if not sel: return
        name = self.ch_list.get(sel[0]); c = self.channels[name]
        self.fv['name'].set(name)
        for _, key in FIELDS[1:]:
            val = c.get(key, '')
            self.fv[key].set('; '.join(val) if isinstance(val, list) else val)
        self.fv['palette'].set(c.get('palette', 'do-den-vang'))

    def new_channel(self):
        self.ch_list.selection_clear(0, 'end')
        for v in self.fv.values(): v.set('')
        self.fv['palette'].set('do-den-vang')

    def save_channel(self):
        name = self.fv['name'].get().strip()
        tags = self.fv['hashtags'].get().split()
        if not name or len(tags) < 1 or not all(t.startswith('#') for t in tags):
            messagebox.showwarning('Thiếu thông tin', 'Cần tên kênh và hashtag chính (bắt đầu bằng #).'); return
        handle = self.fv['handle'].get().strip()
        if handle and not handle.startswith('@'): handle = '@' + handle
        code = self.fv['code'].get().strip() or ''.join(w[0] for w in P.slug(name).split('-') if w)
        code = P.slug(code).replace('-', '').upper()[:6] or 'KENH'
        sel = self.ch_list.curselection()
        old = self.ch_list.get(sel[0]) if sel else None
        if old and old != name: self.channels.pop(old, None)
        keep = dict(self.channels.get(old or name) or {})         # giữ các mục khác (vd mẫu bố cục của kênh)
        self.channels[name] = {
            **keep,
            'code': code, 'handle': handle, 'hashtags': ' '.join(tags[:3]),
            'playlists': [p.strip() for p in self.fv['playlists'].get().split(';') if p.strip()] or ['Truyện Đêm Khuya Dễ Ngủ'],
            'tag_dau': self.fv['tag_dau'].get().strip(), 'chu_de': self.fv['chu_de'].get().strip(),
            'do_tuoi': self.fv['do_tuoi'].get().strip(),
            'palette': self.fv['palette'].get() or 'do-den-vang'}
        B.save_json('channels.json', self.channels)
        self.refresh_channels(select=name)
        if self.d: self.refresh_all()
        messagebox.showinfo('Đã lưu', f'Đã lưu kênh "{name}".')

    def del_channel(self):
        sel = self.ch_list.curselection()
        if not sel: return
        name = self.ch_list.get(sel[0])
        if messagebox.askyesno('Xóa kênh', f'Xóa kênh "{name}" khỏi danh sách?'):
            self.channels.pop(name, None); B.save_json('channels.json', self.channels)
            self.new_channel(); self.refresh_channels()


if __name__ == '__main__':
    App().mainloop()
