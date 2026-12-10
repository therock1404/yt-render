"""Các bước xử lý: đọc truyện, hỏi AI viết chữ, tạo ảnh, ghép thumbnail, xuất gói video."""
import os, re, json, shutil, time, unicodedata
from thumb import make_thumbnail, render, auto_layout, default_G
import thumb as T

HERE = os.path.dirname(os.path.abspath(__file__))
DISCLAIMER = ('⚠️ Truyện kể hư cấu, mọi tên người và tình tiết đều do tác giả sáng tạo. '
              'Nếu có trùng hợp với người thật việc thật thì chỉ là ngẫu nhiên.')
BANNED = ['ma túy', 'ma tuý', 'cô-ca-in', 'cocaine', 'buôn người', 'giết', 'chấn động']


def slug(s):
    s = unicodedata.normalize('NFD', s.replace('đ', 'd').replace('Đ', 'D'))
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-zA-Z0-9]+', '-', s).strip('-').lower()[:50] or 'truyen'


def vn_len(s):
    return len(unicodedata.normalize('NFC', s or ''))


def ban_hits(s):
    s = (s or '').lower()
    return [w for w in BANNED if w in s]


def load_channels():
    return json.load(open(os.path.join(HERE, 'channels.json'), encoding='utf-8'))


def read_story(path):
    raw = open(path, 'rb').read()
    for enc in ('utf-8-sig', 'utf-16', 'cp1258', 'latin-1'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if path.lower().endswith('.srt'):
        out = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.isdigit() or '-->' in line:
                continue
            line = re.sub(r'<[^>]+>', '', line)
            out.append(line)
        text = ' '.join(out)
        text = re.sub(r'\s+', ' ', text)
    return text.strip()


IMAGE_MATCH_RULE = ('\n\nQUY TẮC CHO image_prompt (bắt buộc): ảnh phải minh họa ĐÚNG khoảnh khắc mà tiêu đề được chọn '
                    '(tieu_de_chon) và 2 dòng đầu của chu_thumbnail đang nói tới: cùng địa điểm, cùng hành động, cùng đồ vật '
                    'then chốt, cùng nhân vật (tuổi, quan hệ, cảm xúc). Ví dụ hook là "bị còng tay giữa phòng tranh" thì ảnh phải là '
                    'phòng trưng bày tranh, có tranh treo tường, nhân vật bị còng tay; KHÔNG được vẽ một cảnh khác trong truyện. '
                    'Viết image_prompt SAU khi đã chốt tiêu đề và chữ thumbnail.')
HOOK_FIND_RULE = """

TÌM HOOK HÌNH ẢNH TỪ NỘI DUNG TRUYỆN (bắt buộc, làm TRƯỚC khi viết canh_anh):
Đọc kỹ cả truyện, tìm những khoảnh khắc mà người xem NHÌN ẢNH LÀ MUỐN BẤM VÀO. Một hook hình ảnh tốt:
- là khoảnh khắc đỉnh điểm hoặc bước ngoặt CÓ THẬT trong truyện (bị phát hiện, bị bỏ rơi, bị đuổi khỏi nhà, sự thật lộ ra, gặp lại sau nhiều năm, bị lừa mất tiền...);
- có MÂU THUẪN nhìn thấy được bằng mắt: hai người đối lập (giàu/nghèo, già/trẻ, kẻ lừa/người bị lừa, người ở lại/người ra đi), hoặc vẻ ngoài trái ngược với sự thật;
- có MỘT ĐỒ VẬT BIỂU TƯỢNG của truyện, nhìn là đoán được chuyện (tờ di chúc, giấy tờ nhà, chiếc nhẫn, bàn thờ có di ảnh, lá thư cũ, va li, hóa đơn, chìa khóa, phong bì tiền...);
- có phản ứng trên mặt người mạnh nhưng thật (sững người, nghẹn lời, giận câm lặng, xấu hổ quay đi, run tay);
- gợi tò mò nhưng KHÔNG lộ hết kết truyện;
- vẽ ĐÚNG NGHĨA ĐEN các danh từ chính của dòng chữ hook trên thumbnail: "xách vali rách về quê" → thấy rõ vali rách; "ICE bắt" → thấy rõ người bị còng tay dẫn đi bởi nhân viên ICE; "mâm cơm nguội góc cầu thang" → thấy rõ góc cầu thang và mâm cơm nguội. Người xem đọc chữ xong nhìn ảnh phải thấy đúng thứ đó;
- KHÔNG THỂ HIỂU NHẦM khi chỉ nhìn ảnh. AI vẽ ảnh hay biến cảnh thành chuyện bình thường, tử tế (vd "đưa mâm cơm" thành "mời cơm lịch sự").
  Vì vậy hook phải có DẤU HIỆU ĐỐI LẬP rõ ràng: cử chỉ khinh (dằn mâm xuống rồi quay lưng bỏ đi, chỉ tay, phẩy tay đuổi) chứ không phải cử chỉ phục vụ;
  đồ vật thấy rõ là thừa / cũ / rẻ (đồ ăn dở dang, xương cá, chén mẻ) đặt CẠNH thứ sang trọng của người kia (mâm tiệc đầy, vàng, đồ gỗ);
  nét mặt nói rõ cảm xúc (khinh, lạnh, xấu hổ, uất nghẹn) chứ không trung tính.
THÊM khóa "hook_anh" (viết TIẾNG VIỆT) vào JSON:
"hook_anh": {
  "phong_cach": "1–2 câu: thể loại và không khí của truyện (vd bi kịch gia đình nặng nề, bí ẩn hồi hộp, uất ức rồi được minh oan, ấm áp đoàn tụ, cảnh tỉnh lòng tham...) và cảm xúc chủ đạo người xem phải thấy ngay trên ảnh",
  "cac_hook": ["ĐÚNG 3 khoảnh khắc ứng viên, mỗi cái 1 câu: chuyện gì xảy ra + đồ vật biểu tượng + mâu thuẫn / cảm xúc nhìn thấy được"],
  "hook_chon": "khoảnh khắc mạnh nhất được chọn để vẽ ảnh (1–2 câu)",
  "ly_do": "1 câu: vì sao khoảnh khắc này làm người xem tò mò"
}
Không chọn cảnh máu me, vũ khí, xác người, trẻ em, tình dục."""
HOOK_TITLE_RULE = ('\nTiêu đề được chọn (tieu_de_chon) và 2 dòng đầu chu_thumbnail nên xoay quanh hook_chon, '
                   'để chữ và ảnh cùng kể MỘT chuyện; canh_anh vẽ đúng hook_chon.')
SCENE_RULE = """

THÊM MỘT KHÓA "canh_anh" vào JSON (bắt buộc), viết bằng TIẾNG ANH, mô tả ĐÚNG khoảnh khắc của tiêu đề được chọn và chữ thumbnail (chính là hook_chon), để điền vào mẫu prompt ảnh:
"canh_anh": {
  "moment": "2-3 câu: thời điểm trong ngày, nơi chốn cụ thể ở Mỹ hoặc Việt Nam theo truyện, hành động chính, ai đang chứng kiến",
  "hook": "1-3 câu: chi tiết hình ảnh mà mắt người xem phải thấy NGAY, kèm DẤU HIỆU ĐỐI LẬP để không thể hiểu nhầm thành cảnh tử tế / bình thường trên màn hình điện thoại — đồ vật biểu tượng, cử chỉ hoặc sự đối lập của hook_chon — và nó nằm ở đâu (trong tay ai, trên bàn ngay trước mặt nhân vật chính), rõ nét, đủ to để nhận ra, không nằm trong vùng chữ",
  "mood": "1 câu: không khí / phong cách của truyện thể hiện qua nét mặt, dáng người, khoảng cách giữa các nhân vật, góc máy (vd tense silent confrontation, the older woman small and alone at the edge of the group) — KHÔNG qua màu ảnh hay ánh sáng tối",
  "split_second": "1 câu: mỗi nhân vật đang làm dở động tác gì (đang bước, quay đầu, vừa đưa tay lên miệng)",
  "lens": "70-200mm nếu ngoài trời chụp từ xa, 35mm nếu trong nhà",
  "light": "vd soft overcast morning light / soft window light / even fluorescent indoor light",
  "accent_color": "1 câu: màu nhấn duy nhất hơi phai trong ảnh và nó nằm ở đâu (không nằm sau chữ), hoặc chuỗi rỗng",
  "place": "2-3 câu tả nơi chốn kiểu Mỹ đúng tiểu bang trong truyện (nhà, đường phố, xe, nội thất) và LUÔN có 1 lá cờ Mỹ thật ở đâu đó (hiên nhà, cột cờ, tường, tòa án, văn phòng), không nằm trong vùng chữ. Chỉ khi truyện diễn ra ở Việt Nam thì tả nơi chốn Việt Nam, không có cờ Mỹ",
  "props": "2-4 đồ vật then chốt của truyện, cách nhau dấu chấm phẩy",
  "clutter": "2-3 đồ lặt vặt đời thường cho ảnh thật",
  "shot": "Wide-medium / Medium / Medium close-up",
  "empty_area": "thứ nằm trong vùng trống để đặt chữ (bức tường, mặt đường, xe tuần tra, quầy...)",
  "intrusion": "1 câu (không bắt buộc): vật lấn mép khung cho ảnh thật, đặt ở MÉP PHẢI hoặc GÓC DƯỚI, không đặt trong vùng chữ; hoặc chuỗi rỗng",
  "light_detail": "1 câu (không bắt buộc): chi tiết ánh sáng riêng, vd đèn xe cảnh sát bật nhưng yếu dưới trời sáng; hoặc chuỗi rỗng",
  "action_y": "chiều cao đặt mặt nhóm nhân vật chính, vd about 15%-35%",
  "second_group": "1 câu (không bắt buộc): nhóm người thứ hai đứng ở đâu (vd FAR RIGHT behind the tape, about 86%-98% of the width), mặt ở khoảng bao nhiêu % chiều cao; hoặc chuỗi rỗng",
  "people": ["mỗi người (hoặc nhóm) 1 chuỗi: vai trò, tuổi, gốc; ngoại hình + quần áo cho thấy hoàn cảnh; tư thế, hành động; nét mặt thật (eyes red and wet, lips pressed...). TẤT CẢ là người lớn (từ 18 tuổi, kể cả khi truyện nói nhân vật nhỏ tuổi hơn). Người bị bắt/nghi phạm thì nhìn nghiêng từ phía sau, mặt khuất. Cảnh sát: đồng phục thật của nơi đó, phù hiệu không đọc được. Tối đa 4 mục"],
  "extra_bans": "điều cấm riêng của truyện, hoặc chuỗi rỗng",
  "check_scene": "1 câu tóm cảnh để AI vẽ tự soát"
}
Không tả máu, vũ khí, xác người, trẻ em, cảnh tình dục. Không đưa tên hãng tin hay logo cơ quan thật.
THÊM khóa "canh_anh_vi": bản dịch TIẾNG VIỆT dễ hiểu của "canh_anh", đúng các khóa như trên (people cũng là danh sách, cùng thứ tự). Phần này chỉ để người dùng đọc, không dùng vẽ ảnh.
"""
COMMENT_COUNT = 6            # số câu AI viết kèm lúc Viết chữ
COMMENT_BANK = 100           # số câu khi bấm "AI viết mẫu bình luận"
COMMENT_IN_DESC = 8          # số câu đưa vào mô tả video (mô tả YouTube tối đa 5000 ký tự)
COMMENT_RULE_TPL = """

THÊM KHÓA "binh_luan_mau" (danh sách {n} chuỗi): các câu bình luận MẪU để người xem LỚN TUỔI (ông bà, cô chú 60–80 tuổi, gõ phím khó)
chỉ cần chọn 1 số hoặc chép nguyên câu để nói cảm nghĩ THẬT của mình về truyện này. Yêu cầu:
- Mỗi câu 8–20 chữ, giọng người lớn tuổi miền Nam mộc mạc, chân thành, có nhắc tên nhân vật hoặc chi tiết RIÊNG của truyện này.
- Các câu phải KHÁC hướng cảm nghĩ để ai cũng tìm được câu đúng ý mình: thương nhân vật chính; giận / trách nhân vật sai;
  bài học rút ra; kể mình cũng từng gặp chuyện giống vậy; khen giọng đọc / cách kể; 1 câu góp ý nhẹ (vd truyện hơi buồn, mong cái kết có hậu hơn).
- Không khen kênh quá đà, không xin đăng ký, không chữ tục, không nhắc chính trị.{them}
"""
COMMENT_RULE = COMMENT_RULE_TPL.format(n=COMMENT_COUNT, them='')
COMMENT_BANK_EXTRA = """
- Viết ĐỦ {n} câu, KHÔNG câu nào trùng ý hay trùng chữ câu khác. Xếp theo nhóm, mỗi nhóm khoảng {g} câu, theo thứ tự:
  thương nhân vật chính; giận / trách người sai; nói với từng nhân vật khác (gọi tên); bài học về tình thân, tiền bạc, lòng người;
  kể chuyện mình / người quen cũng giống vậy; xúc động, khóc khi nghe; khen giọng đọc, cách kể; mong phần tiếp / cái kết;
  góp ý nhẹ, chân thành; lời chúc, cầu mong cho nhân vật.
- 8 câu ĐẦU danh sách phải là 8 câu tiêu biểu nhất, mỗi câu 1 nhóm khác nhau (8 câu này sẽ đưa vào mô tả video)."""
OUTPUT_RULE = HOOK_FIND_RULE + HOOK_TITLE_RULE + IMAGE_MATCH_RULE + SCENE_RULE + COMMENT_RULE + ('\n\nNHẮC LẠI CÁCH TRẢ LỜI (bắt buộc): trả lời ngay trong khung chat, KHÔNG tạo artifact / tệp / canvas; chỉ trả về MỘT khối mã ```json ... ```. '
               'Bên trong chỉ dùng dấu nháy kép thẳng ("), KHÔNG dùng nháy cong “ ”. '
               'Nếu nội dung cần trích lời nói thì dùng nháy đơn \' \'. '
               'Không viết gì trước hoặc sau khối mã.')


AUDIENCE = 'Việt kiều tại Mỹ từ 18 tuổi trở lên (người lớn tuổi, trung niên, và người trẻ thế hệ 2, du học sinh, người mới định cư)'

SEO_AUDIENCE_RULE = """

KHÁN GIẢ & SEO (bắt buộc):
- Khán giả là {aud}. {age_rule}
- Tiêu đề: từ khóa chính đặt trong 40 ký tự đầu; có ít nhất 1 tiêu đề nhắc tới "Mỹ" hoặc tên tiểu bang/thành phố trong truyện; được dùng chữ Mỹ quen thuộc mà người Việt ở Mỹ hay nói (green card, quốc tịch, ICE, 401k, tiệm nail, ...) nếu đúng nội dung truyện.
- Tag (dưới 480 ký tự): trộn 3 loại cho người tìm kiếm ở mọi tuổi: (1) tiếng Việt có dấu, (2) cùng cụm đó viết không dấu (vd "viet kieu my"), (3) 3–5 cụm tiếng Anh ngắn (vd "vietnamese american story", "vietnamese drama", "vietnamese audiobook").
- Mô tả: 2 câu đầu chứa từ khóa chính và địa danh ở Mỹ; giọng gần gũi, không giật gân rẻ tiền.
- Nội dung dành cho người lớn (18+) nhưng tiêu đề, thumbnail KHÔNG được có chữ tục, bạo lực chi tiết, tình dục, máu me — để video được quảng cáo bình thường.
"""


def age_range(ch):
    """Độ tuổi khán giả của kênh (ô "Độ tuổi khán giả" ở tab Kênh, vd "45-75") → (từ, đến) hoặc None."""
    m = re.findall(r'\d+', str((ch or {}).get('do_tuoi') or ''))
    if not m:
        return None
    a = int(m[0]); b = int(m[1]) if len(m) > 1 else max(a + 20, 80)
    return (min(a, b), max(a, b))


def audience(ch):
    """Khán giả để nói với AI: "khan_gia" viết tay > độ tuổi của kênh > mặc định chung."""
    if (ch.get('khan_gia') or '').strip():
        return ch['khan_gia'].strip()
    r = age_range(ch)
    return f'người Việt ở Mỹ (Việt kiều) {r[0]}–{r[1]} tuổi' if r else AUDIENCE


def age_rule(ch):
    """Cách viết tiêu đề / mô tả / tag / chữ thumbnail cho hợp độ tuổi khán giả của kênh."""
    r = age_range(ch)
    if not r:
        return ('Mọi tiêu đề, mô tả, chữ thumbnail phải dễ hiểu với cả người 18–30 tuổi lẫn người 50–70 tuổi: câu ngắn, chữ thông dụng, '
                'tránh từ quá cổ hoặc quá địa phương; vẫn giữ giọng kể miền Nam mộc mạc.\n'
                '- Hook đánh vào điều cả hai nhóm cùng quan tâm: tiền bạc và nhà cửa ở Mỹ, giấy tờ di trú, công việc, gia đình nhiều thế hệ, '
                'khoảng cách cha mẹ và con cái lớn lên ở Mỹ, bị lừa, bị oan, bí mật gia đình.')
    a, b = r
    mid = (a + b) / 2
    head = f'Viết tiêu đề, mô tả, tag, chữ thumbnail, câu hỏi và bình luận ghim cho ĐÚNG người {a}–{b} tuổi:'
    if mid >= 55:
        body = ('\n- Câu ngắn, rõ nghĩa, nhịp chậm, chữ quen thuộc; giọng miền Nam mộc mạc, xưng hô lễ phép, ấm áp như người cùng thế hệ kể chuyện. '
                'KHÔNG dùng tiếng lóng, chữ của giới trẻ, viết tắt, teencode; chữ tiếng Anh chỉ dùng những chữ người lớn tuổi ở Mỹ quen nói '
                '(green card, quốc tịch, tiệm nail, Medicare, an sinh xã hội, nursing home).\n'
                '- Hook đánh vào điều tuổi này quan tâm: con cháu, tình nghĩa vợ chồng, tuổi già nơi đất khách, nhà cửa và tiền dưỡng già, '
                'Medicare, an sinh xã hội, bị con cái bỏ rơi hay bị lừa tiền, nhớ quê, ân nghĩa, lòng người.\n'
                '- Tag: thêm cụm người lớn tuổi hay gõ khi tìm (vd "truyện đêm khuya", "truyện đọc dễ ngủ", "chuyện đời có thật", '
                'cùng cụm viết không dấu).')
    elif mid >= 35:
        body = ('\n- Câu gọn, thẳng vào việc; giọng miền Nam gần gũi, không màu mè; dùng tự nhiên các chữ Mỹ quen thuộc '
                '(green card, quốc tịch, ICE, 401k, mortgage, tiệm nail, IRS) nếu đúng truyện.\n'
                '- Hook đánh vào điều tuổi này lo: tiền bạc, nợ nhà, công việc, giấy tờ di trú, hôn nhân, vừa lo cha mẹ già vừa nuôi con lớn lên ở Mỹ, '
                'bị lừa, bị oan, bí mật gia đình.\n'
                '- Tag: trộn cụm tiếng Việt có dấu, không dấu và vài cụm tiếng Anh ngắn.')
    else:
        body = ('\n- Câu ngắn, nhịp nhanh, đi thẳng vào nút thắt ngay từ chữ đầu; được dùng tự nhiên chữ Anh và cách nói của người Việt trẻ ở Mỹ '
                '(thế hệ 2, du học sinh), nhưng không tục, không teencode khó đọc.\n'
                '- Hook đánh vào điều tuổi này quan tâm: khoảng cách với cha mẹ, áp lực học hành và công việc, tình yêu, tiền bạc, giấy tờ, '
                'bí mật gia đình, bị lừa trên mạng.\n'
                '- Tag: nhiều cụm tiếng Anh ngắn hơn (vd "vietnamese american story", "vietnamese drama") cùng cụm tiếng Việt không dấu.')
    return head + body


def build_prompt(ch_name, ch, story):
    tpl = open(os.path.join(HERE, 'prompt_mau.txt'), encoding='utf-8').read()
    aud = audience(ch)
    text = tpl.format(ten_kenh=ch_name, handle=ch['handle'],
                      chu_de=(ch.get('chu_de') or '').strip() or 'chuyện đời người Việt ở Mỹ, tình thân, lòng người',
                      hashtag_dau=ch['hashtags'].split()[0], playlists=', '.join(ch['playlists']),
                      tag_dau=ch['tag_dau'], truyen=story)
    # thay câu "Khán giả: ..." cũ (vd 45–80 tuổi) trong prompt_mau.txt bằng khán giả mới
    text = re.sub(r'Khán giả:.*?(?=\s*Chủ đề kênh:|\n|$)', 'Khán giả: ' + aud + '.', text, count=1)
    return text + SEO_AUDIENCE_RULE.format(aud=aud, age_rule=age_rule(ch)) + template_text_rule(ch) + OUTPUT_RULE


TPL_TEXT_RULES = {
    'khuon-4-dong-nhan-do': (
        '\n\nCHỮ THUMBNAIL theo khuôn 4 dòng của kênh: "chu_thumbnail" phải có ĐÚNG 4 dòng, mỗi dòng 1 hàng:\n'
        '- Dòng 1: nhãn ngắn 2–4 chữ (vd "CHUYỆN CÓ THẬT", "PHIÊN TÒA", "TẠI SÂN BAY"), không dùng từ giật gân kiểu "CHẤN ĐỘNG".\n'
        '- Dòng 2: câu hook chính, tối đa 32 ký tự, gợi tò mò nhưng đúng với truyện.\n'
        '- Dòng 3: ý phụ làm rõ hook, tối đa 34 ký tự.\n'
        '- Dòng 4: một câu kể ngắn hoặc câu nói của nhân vật, tối đa 45 ký tự.\n'
        'Ảnh minh họa: mặt nhân vật chính ở BÊN PHẢI khung, nửa dưới bên trái để trống cho chữ.'),
    'khuon-5-hang-giua-trai': (
        '\n\nCHỮ THUMBNAIL theo khuôn tin thời sự của kênh: "chu_thumbnail" có ĐÚNG 5 dòng, mỗi dòng 1 hàng:\n'
        '- Dòng 1: nhãn IN HOA 2–5 chữ, tối đa 30 ký tự, kết thúc bằng dấu hai chấm (vd "BI KỊCH Ở SAN DIEGO:"). '
        'KHÔNG dùng "CHẤN ĐỘNG", "SỐC".\n'
        '- Dòng 2 và 3: câu hook chính tách làm 2 hàng liền ý, MỖI HÀNG tối đa 25 ký tự, viết Hoa Chữ Cái Đầu.\n'
        '- Dòng 4: câu sự việc / manh mối, tối đa 34 ký tự (vd "Sự Thật Đằng Sau Tấn Bi Kịch").\n'
        '- Dòng 5: một câu nói của nhân vật trong ngoặc kép, tối đa 45 ký tự.\n'
        'Không ghi tuổi vị thành niên trên chữ (ảnh luôn vẽ người lớn). Ảnh: mặt nhân vật ở BÊN PHẢI, nửa trái để trống cho chữ.'),
}


def template_text_rule(ch):
    """Kênh dùng khuôn bố cục cố định → nói AI viết đúng số dòng / độ dài cho khuôn đó."""
    name = ch.get('mau_bo_cuc')
    if not name:
        return ''
    for slug, tpl in T.BUILTIN_TEMPLATES.items():
        if tpl['name'] == name and slug in TPL_TEXT_RULES:
            return TPL_TEXT_RULES[slug]
    try:
        n = len(T.load_template(name).get('lines', []))
        return f'\n\nCHỮ THUMBNAIL: "chu_thumbnail" có đúng {n} dòng (khớp mẫu bố cục của kênh), mỗi dòng ngắn gọn 1 hàng.' if n else ''
    except Exception:
        return ''


_ODD_SPACES = ['\xa0', ' ', ' ', '​', '‌', '‍', '⁠', '﻿']


def _clean_spaces(s):
    """Khoảng trắng lạ do trình duyệt sinh ra khi lấy chữ đã hiển thị → khoảng trắng thường."""
    for c in _ODD_SPACES:
        s = s.replace(c, ' ')
    return s.replace('\r\n', '\n')


def _fix_quotes(s):
    """Đổi ngoặc cong thành " CHỈ ở vị trí cấu trúc JSON (quanh khóa, dấu : , { } [ ]),
    để không đụng tới ngoặc cong nằm trong nội dung truyện."""
    s = re.sub(r'([{\[,:]\s*)[“”„‟]', r'\1"', s)
    s = re.sub(r'[“”„‟](\s*[:,}\]])', r'"\1', s)
    return s


def _no_trailing_commas(s):
    return re.sub(r',\s*([}\]])', r'\1', s)


def _escape_inner_quotes(s):
    """AI hay viết nháy thẳng " BÊN TRONG nội dung (vd: nói "chia đất"). Dấu " nào trong chuỗi mà
    phía sau không phải : , } ] thì coi là chữ trong nội dung và thêm \\ phía trước."""
    out, in_str, i, n = [], False, 0, len(s)
    while i < n:
        c = s[i]
        if in_str and c == '\\' and i + 1 < n:
            out.append(s[i:i + 2]); i += 2; continue
        if c == '\n' and in_str:
            out.append('\\n'); i += 1; continue
        if c == '"':
            if not in_str:
                in_str = True
            else:
                j = i + 1
                while j < n and s[j] in ' \t\r\n':
                    j += 1
                if j >= n or s[j] in ':,}]':
                    in_str = False
                else:
                    out.append('\\"'); i += 1; continue
        out.append(c); i += 1
    return ''.join(out)


TEXT_KEYS = ('tieu_de', 'chu_thumbnail', 'image_prompt')     # khóa bắt buộc của bước viết chữ
SAMPLE_KEYS = ('dong',)                                       # khóa bắt buộc khi đọc ảnh mẫu


def _decode_all(text):
    """Thử giải mã JSON bắt đầu từ MỌI dấu { — bỏ qua chữ thừa, dấu { lẻ AI viết trước JSON."""
    dec, out = json.JSONDecoder(), []
    for m in re.finditer(r'\{', text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj:
            out.append(obj)
    return out


def _first_error(text):
    """Tìm lỗi JSON đầu tiên để báo cho người dùng."""
    s, e = text.find('{'), text.rfind('}')
    if s == -1:
        return None, text
    body = text[s:e + 1] if e > s else text[s:]
    try:
        json.loads(body)
        return None, body
    except json.JSONDecodeError as ex:
        return ex, body


def parse_json(reply, need=TEXT_KEYS):
    """Đọc khối JSON trong câu trả lời của AI. Chịu được:
    chữ thừa / dấu { lẻ trước JSON, ngoặc cong “ ”, dấu phẩy thừa, nhiều khối ```json```.
    Chọn khối có đủ các khóa trong `need` nhất."""
    reply = _clean_spaces(reply or '')
    blocks = re.findall(r'```(?:json|JSON)?\s*(.*?)```', reply, re.S)
    found = []
    for cand in blocks + [reply]:
        fq = _no_trailing_commas(_fix_quotes(cand))
        for v in (cand, _no_trailing_commas(cand), _fix_quotes(cand), fq):
            found += _decode_all(v)
        if not any(all(k in d for k in need) for d in found):
            s = fq.find('{')
            if s != -1:                                  # nháy thẳng lẫn trong nội dung
                found += _decode_all(_escape_inner_quotes(fq[s:]))
        if any(all(k in d for k in need) for d in found):
            break
    if not found:
        try:                                             # cứu lần cuối nếu có cài: pip install json-repair
            from json_repair import repair_json
            d = json.loads(repair_json(_fix_quotes(reply)))
            if isinstance(d, dict) and d:
                found.append(d)
        except Exception:
            pass
    if found:
        return max(found, key=lambda d: (sum(k in d for k in need), len(d)))
    last, body = _first_error(_no_trailing_commas(_fix_quotes(reply)))
    if last is None:
        raise ValueError('Không thấy JSON trong câu trả lời của AI. Xem file tra_loi_ai.txt.')
    pos = last.pos
    near = body[max(0, pos - 40): pos + 40]
    raise ValueError(f'JSON của AI bị lỗi ({last}). Đoạn quanh chỗ lỗi: {near!r}. '
                     f'Câu trả lời gốc đã lưu trong tra_loi_ai.txt.')


REPAIR_PROMPT = ('JSON vừa rồi không đọc được. Hãy gửi lại NGAY TRONG KHUNG CHAT (không dùng artifact / tệp) ĐÚNG MỘT khối ```json ... ``` hợp lệ với cùng nội dung: '
                 'chỉ dùng dấu nháy kép thẳng ("), không dùng nháy cong “ ”, không có dấu phẩy thừa, '
                 'không viết gì trước hoặc sau khối JSON.')


REFUSALS = ['không thể giúp', 'không có khả năng', 'chỉ là một mô hình ngôn ngữ', 'tôi không thể hỗ trợ',
            'không thể thực hiện yêu cầu', "can't help", 'cannot help', "i'm just a language model",
            "i'm not able to help", 'i can\'t assist', 'unable to help']


class AIRefused(Exception):
    pass


def is_refusal(text):
    t = (text or '').lower()
    return '{' not in t and len(t) < 600 and any(r in t for r in REFUSALS)


def ask_json(browser, ai, prompt, chat, save_to, log, need=TEXT_KEYS, **kw):
    """Hỏi AI và đọc JSON. Nếu JSON hỏng hoặc thiếu khóa, tự nhắc AI gửi lại 1 lần trong cùng đoạn chat."""
    def done(t):                                         # câu trả lời đã có đủ JSON → tool không phải chờ thêm
        try:
            d = parse_json(t, need)
            return all(k in d for k in need)
        except Exception:
            return False
    reply, page = browser().ask(ai, prompt, chat=chat, done=done, **kw)
    open(save_to, 'w', encoding='utf-8').write(reply)
    if is_refusal(reply):
        raise AIRefused(reply.strip()[:200])
    try:
        d = parse_json(reply, need)
        missing = [k for k in need if k not in d]
        if not missing:
            return d
        log(f'AI trả thiếu mục {", ".join(missing)}, nhắc AI gửi lại...')
    except ValueError as e:
        log(f'JSON của AI bị lỗi, nhắc AI gửi lại... ({str(e)[:80]})')
    import browser as Bm
    keep, Bm.Browser.force_new = Bm.Browser.force_new, False    # nhắc lại phải gửi vào CÙNG đoạn chat
    try:
        # gửi ngay trên tab vừa hỏi: mở lại link cũ có thể ra đoạn chat trống (Gemini tắt lưu hoạt động) → AI quên JSON
        reply2, _ = browser().ask(ai, REPAIR_PROMPT, chat=chat, done=done, page=page)
    finally:
        Bm.Browser.force_new = keep
    with open(save_to, 'a', encoding='utf-8') as f:
        f.write('\n\n===== LẦN GỬI LẠI =====\n\n' + reply2)
    d = parse_json(reply2, need)
    missing = [k for k in need if k not in d]
    if missing:
        raise ValueError(f'AI vẫn thiếu mục {", ".join(missing)}. Bấm Viết chữ lại, hoặc tick "Lần chạy tới mở đoạn chat mới".')
    return d


# ---------------- gói video ----------------
def norm_titles(d):
    """Đưa tiêu đề về dạng [{t, diem, ly_do}] xếp từ cao xuống thấp. Nhận cả dạng cũ (danh sách chữ)."""
    raw = d.get('tieu_de', []) or []
    pick = int(d.get('tieu_de_chon', 0) or 0)
    out = []
    for i, x in enumerate(raw):
        if isinstance(x, dict):
            t = x.get('t') or x.get('tieu_de') or x.get('title') or ''
            sc = x.get('diem', x.get('score'))
            why = x.get('ly_do') or x.get('why') or ''
        else:
            t, sc, why = str(x), None, ''
        if not t.strip():
            continue
        if sc is None:                                 # dạng cũ: tiêu đề được chọn lên đầu
            sc = 9.5 if i == pick else round(9.0 - i * 0.3, 1)
        try:
            sc = float(sc)
        except (TypeError, ValueError):
            sc = 0.0
        out.append({'t': t.strip(), 'diem': sc, 'ly_do': why})
    if not d.get('_da_xep'):                           # lần đầu: xếp điểm cao lên trên, giữ tiêu đề AI chọn
        chosen = out[pick]['t'] if 0 <= pick < len(out) else None
        out.sort(key=lambda x: -x['diem'])
        d['tieu_de_chon'] = next((i for i, x in enumerate(out) if x['t'] == chosen), 0)
        d['_da_xep'] = True
    elif not 0 <= pick < len(out):
        d['tieu_de_chon'] = 0
    d['tieu_de'] = out
    return out


def selected_title(d, strip_tag=False):
    titles = d.get('tieu_de', [])
    i = int(d.get('tieu_de_chon', 0) or 0)
    if not titles:
        return ''
    t = titles[min(i, len(titles) - 1)]['t']
    return re.sub(r'\s*#\w+\s*$', '', t).strip() if strip_tag else t


COMMENT_HEAD = '✍️ Ông bà, cô chú ngại gõ chữ? Chỉ cần bình luận 1 CON SỐ, hoặc chép nguyên câu đúng ý mình:'


def comment_list(d):
    v = (d or {}).get('binh_luan_mau') or []
    if isinstance(v, str):
        v = v.splitlines()
    out = []
    for x in v:
        x = re.sub(r'^\s*(\d+[.)]|[-•*])\s*', '', str(x)).strip().strip('"').strip()
        if x:
            out.append(x)
    return out


def comment_block(d, limit=COMMENT_IN_DESC):
    """Mục mẫu bình luận trong mô tả video (rỗng nếu gói chưa có). limit=None: lấy hết."""
    cs = comment_list(d)[:limit] if limit else comment_list(d)
    if not cs:
        return ''
    return COMMENT_HEAD + '\n' + '\n'.join(f'{i}. {c}' for i, c in enumerate(cs, 1)) + '\n\n'


COMMENT_PROMPT = """Bạn viết cho kênh YouTube "{kenh}" (truyện đời kể bằng giọng đọc, nhiều người xem lớn tuổi).
Tiêu đề video: "{tieu_de}"
Tóm tắt truyện: {tom_tat}
Câu chuyện (trong mô tả): {cau_chuyen}
{rule}
CÁCH TRẢ LỜI (bắt buộc): trả lời ngay trong khung chat, KHÔNG tạo artifact / tệp; chỉ trả về MỘT khối mã ```json chứa đúng 1 khóa "binh_luan_mau". Bên trong chỉ dùng nháy kép thẳng ("). Không viết gì trước hoặc sau khối mã.
{truyen}"""


def step_comments(ai, d, folder, browser, log, story=None, n=COMMENT_BANK):
    """Nhờ AI viết lại mẫu bình luận cho người xem lớn tuổi (gói đã có, không đụng phần khác)."""
    try:
        title = selected_title(d, strip_tag=True)
    except Exception:
        title = ''
    ask = COMMENT_PROMPT.format(kenh=d.get('kenh', ''), tieu_de=title, tom_tat=d.get('tom_tat', '') or '(không có)',
                                cau_chuyen=d.get('cau_chuyen', '') or '(không có)',
                                rule=COMMENT_RULE_TPL.format(n=n, them=COMMENT_BANK_EXTRA.format(n=n, g=max(1, n // 10))
                                                             if n > 20 else '').strip(),
                                truyen=('\nTRUYỆN:\n' + short_story(story, 9000)) if story else '')
    log(f'Nhờ {ai} viết mẫu bình luận cho người xem lớn tuổi...')
    a = ask_json(browser, ai, ask, chat=f"hook|{d.get('kenh', '')}", save_to=os.path.join(folder, 'tra_loi_binh_luan.txt'),
                 log=log, need=('binh_luan_mau',))
    d['binh_luan_mau'] = comment_list(a)
    if not d['binh_luan_mau']:
        raise ValueError('AI trả mẫu bình luận rỗng. Xem tra_loi_binh_luan.txt.')
    log(f"Đã có {len(d['binh_luan_mau'])} mẫu bình luận ({min(COMMENT_IN_DESC, len(d['binh_luan_mau']))} câu đầu vào mô tả video, "
        f"đủ cả trong binh_luan_mau.txt).")
    return d


def build_desc(d, ch_name, ch):
    pl = d.get('playlist') or (ch['playlists'][0] if ch.get('playlists') else '')
    return (f"{d.get('mo_dau', '').strip()}\n\n📖 Câu chuyện:\n{d.get('cau_chuyen', '').strip()}\n\n"
            f"💬 {d.get('cau_hoi', '').strip()}\n\n"
            f"{comment_block(d)}"
            f"🎧 Nghe thêm: [link playlist {pl}]\n"
            f"🔔 Đăng ký kênh {ch_name}: https://www.youtube.com/{ch['handle']}?sub_confirmation=1\n\n"
            f"{DISCLAIMER}\n\n{ch['hashtags']}\n{d.get('hashtag_truyen', '')}").strip()


def save_json(d, folder):
    json.dump(d, open(os.path.join(folder, 'goi_video.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def hook_md(d):
    """Mục "Hook ảnh" trong goi_video.md (AI tìm từ nội dung truyện)."""
    h = d.get('hook_anh')
    if not isinstance(h, dict) or not h:
        return []
    out = ["\n## Hook ảnh (tìm từ nội dung truyện)"]
    if h.get('phong_cach'): out.append(f"- Phong cách truyện: {h['phong_cach']}")
    for i, x in enumerate(h.get('cac_hook') or [], 1):
        out.append(f"- Ứng viên {i}: {x}")
    if h.get('hook_chon'): out.append(f"- ⭐ Chọn: {h['hook_chon']}")
    if h.get('ly_do'): out.append(f"- Vì sao: {h['ly_do']}")
    return out


def write_package(d, ch_name, ch, folder):
    titles = norm_titles(d)
    d['kenh'] = ch_name
    pick = int(d.get('tieu_de_chon', 0) or 0)
    desc = build_desc(d, ch_name, ch)
    md = [f"# {ch_name} · gói video\n", "## Tiêu đề (xếp từ mạnh tới yếu)"]
    for i, x in enumerate(titles):
        md.append(f"{i + 1}. {x['t']} ({vn_len(x['t'])} ký tự, {x['diem']:.1f} điểm){' ⭐' if i == pick else ''}")
    md += ["\n## Mô tả video (copy nguyên khối)", "```", desc, "```",
           "\n## Thẻ tag", "```", d.get('tag', ''), "```",
           "\n## Chữ thumbnail", ' | '.join(d.get('chu_thumbnail', [])),
           *hook_md(d),
           "\n## Prompt ảnh", "```", d.get('image_prompt', ''), "```",
           "\n## Bình luận ghim (đăng dưới tên kênh)", d.get('binh_luan_ghim', ''),
           "\n## Mẫu bình luận cho người xem lớn tuổi (đã có trong mô tả)",
           *[f"{i}. {c}" for i, c in enumerate(comment_list(d), 1)],
           "\n## Tóm tắt (nội bộ)", d.get('tom_tat', ''),
           "\n## Nhắc trước khi đăng",
           "- Bật mục khai báo nội dung bị thay đổi/tổng hợp nếu dùng ảnh hoặc giọng AI.",
           "- Không đăng cùng một truyện lên hai kênh."]
    with open(os.path.join(folder, 'goi_video.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    with open(os.path.join(folder, 'mo_ta.txt'), 'w', encoding='utf-8') as f:
        f.write(desc)
    with open(os.path.join(folder, 'tieu_de.txt'), 'w', encoding='utf-8') as f:
        f.write(selected_title(d))
    with open(os.path.join(folder, 'tag.txt'), 'w', encoding='utf-8') as f:
        f.write(d.get('tag', ''))
    if comment_list(d):
        with open(os.path.join(folder, 'binh_luan_mau.txt'), 'w', encoding='utf-8') as f:
            f.write(comment_block(d, None).strip())
    save_json(d, folder)


def get_layout(d, ch):
    lay = d.get('bo_cuc')
    if lay and lay.get('lines'):
        return lay
    name = ch.get('mau_bo_cuc')
    if name and name in T.list_templates():               # kênh có mẫu bố cục mặc định
        try:
            tpl = T.load_template(name)
            lay = T.apply_template(tpl, d.get('chu_thumbnail', []))
            if tpl.get('anh_mo_ta') and not d.get('mau_anh'):
                d['mau_anh'] = tpl['anh_mo_ta']
            set_side(d, lay['G'].get('side', 'left'))
            d['bo_cuc'] = lay
            return lay
        except Exception:
            pass
    G = default_G(ch.get('palette', 'do-den-vang'))
    lay = {'G': G, 'lines': auto_layout(d.get('chu_thumbnail', []), G['col'])}
    d['bo_cuc'] = lay
    return lay


def find_channel(d, folder, channels, fallback=None):
    if d.get('kenh') in channels:
        return d['kenh']
    code = os.path.basename(folder).split('_')[0]
    for n, c in channels.items():
        if c.get('code') == code:
            return n
    return fallback if fallback in channels else next(iter(channels))


def load_package(folder, channels, fallback=None):
    jpath = os.path.join(folder, 'goi_video.json')
    d = json.load(open(jpath, encoding='utf-8'))
    ch_name = find_channel(d, folder, channels, fallback)
    norm_titles(d)
    return d, ch_name


def image_path(d, folder):
    p = d.get('anh')
    if p and os.path.exists(p):
        return p
    p = os.path.join(folder, 'anh_goc.png')
    return p if os.path.exists(p) else None


def thumb_path(folder, ch):
    return os.path.join(folder, f"{ch['code']}_thumbnail.jpg")


# ---------------- các bước ----------------
def prepare(opts, log):
    channels = load_channels()
    ch = channels[opts['channel']]
    story = read_story(opts['story'])
    log(f'Đọc truyện: {len(story):,} ký tự.')
    base = os.path.splitext(os.path.basename(opts['story']))[0]
    folder = os.path.join(os.path.dirname(opts['story']), f"{ch['code']}_{slug(base)}")
    os.makedirs(folder, exist_ok=True)
    return ch, story, folder


def short_story(story, limit=14000):
    """Rút gọn truyện quá dài: giữ phần đầu (cảnh mở, nhân vật) và phần cuối (kết, câu hỏi)."""
    if len(story) <= limit:
        return story
    head, tail = int(limit * 0.7), int(limit * 0.3)
    return story[:head] + '\n\n[... lược bớt phần giữa ...]\n\n' + story[-tail:]


def ask_text_auto(opts, ch, story, folder, browser, log):
    """Hỏi AI viết chữ; nếu AI từ chối hoặc JSON hỏng thì tự thử: chat mới → truyện rút gọn → AI khác."""
    import browser as Bm
    save = os.path.join(folder, 'tra_loi_ai.txt')
    main = opts['text_ai']
    others = [a for a in ('Claude', 'ChatGPT', 'Gemini') if a != main and a in browser().sites]
    plans = [(main, story, False, ''),
             (main, story, True, 'mở đoạn chat mới'),
             (main, short_story(story), True, 'gửi truyện rút gọn')]
    plans += [(a, short_story(story), True, f'chuyển sang {a}') for a in others]
    last = None
    for ai, st, new_chat, why in plans:
        if why:
            log(f'{ai if why.startswith("chuyển") else main}: thử lại – {why}...')
        Bm.Browser.force_new = Bm.Browser.force_new or new_chat
        try:
            return ask_json(browser, ai, build_prompt(opts['channel'], ch, st),
                            chat=f"viet_chu|{opts['channel']}", save_to=save, log=log)
        except AIRefused as e:
            last = e
            log(f'{ai} từ chối: "{str(e)[:90]}"')
        except (ValueError, TimeoutError) as e:
            last = e
            log(f'{ai} trả lời không dùng được: {str(e)[:90]}')
        except RuntimeError as e:                        # vd chưa đăng nhập AI dự phòng
            last = e
            log(f'Bỏ qua {ai}: {str(e)[:90]}')
        finally:
            Bm.Browser.force_new = False
    raise RuntimeError(f'Đã thử mọi cách nhưng AI không viết được ({last}). Xem tra_loi_ai.txt.')


def step_text(opts, ch, story, folder, browser, log):
    log(f"Bước 1: nhờ {opts['text_ai']} viết tiêu đề, mô tả, tag...")
    d = ask_text_auto(opts, ch, story, folder, browser, log)
    if opts.get('story') and os.path.isfile(opts['story']):
        d['file_truyen'] = os.path.abspath(opts['story'])        # để nút "Tìm hook ảnh" đọc lại truyện
    return finish_text(d, opts['channel'], ch, folder, log)


def finish_text(d, channel, ch, folder, log=print):
    """Lưu kết quả Viết chữ (AI trả về, hoặc bạn dán tay) thành gói video."""
    if isinstance(d.get('canh_anh'), dict) and isinstance(d.get('canh_anh_vi'), dict):   # nhớ bản tiếng Anh lúc dịch
        d['canh_anh_vi'] = {k: _flat(v) for k, v in d['canh_anh_vi'].items()}
        d['canh_anh_vi_goc'] = {k: _flat(v) for k, v in d['canh_anh'].items()}
    old = os.path.join(folder, 'goi_video.json')
    if os.path.exists(old):                              # giữ lại ảnh đã có nếu chạy lại
        try:
            prev = json.load(open(old, encoding='utf-8'))
            for k in ('anh', 'bo_cuc', 'mau', 'mau_anh', 'flow_chon', 'file_truyen'):
                if prev.get(k) and k not in d:
                    d[k] = prev[k]
            d.pop('bo_cuc', None) if d.get('chu_thumbnail') != prev.get('chu_thumbnail') else None
        except Exception:
            pass
    write_package(d, channel, ch, folder)
    log('Đã lưu goi_video.md, mo_ta.txt, tieu_de.txt, tag.txt.')
    return d


RULES_FILE = os.path.join(HERE, 'yeu_cau_anh.txt')   # bản cũ (1 file); nay mỗi bộ là 1 file trong thư mục yeu_cau_anh
# ---------------- yêu cầu luôn có: nhiều bộ, chọn bằng ô sổ xuống ----------------
YC_DIR = os.path.join(HERE, 'yeu_cau_anh')
YC_NONE = '(Không gửi yêu cầu)'
RULES_MARK = '# yeu_cau_anh ban 2'

YC_HEADER = '''# ===================================================================
# YÊU CẦU LUÔN CÓ — bộ: {ten}
# -------------------------------------------------------------------
# FILE NÀY LÀM GÌ?
#   Mỗi lần tool nhờ AI (Flow, Gemini, ChatGPT) vẽ ảnh nền thumbnail, các dòng
#   KHÔNG bắt đầu bằng dấu # trong file này được nối vào CUỐI prompt ảnh, dưới
#   tiêu đề "ALWAYS-ON REALISM RULES". Chúng áp dụng cho MỌI truyện.
#   Phần riêng của từng truyện (khoảnh khắc, nơi chốn, nhân vật, vùng chữ) KHÔNG nằm ở đây:
#   nó nằm ở mau_prompt_anh.txt và nút "Sửa cảnh ảnh…" trong tab 5.
#
# CÁCH ĐỌC / CÁCH SỬA
#   - Dòng bắt đầu bằng # là ghi chú và bản dịch tiếng Việt cho BẠN đọc. Tool KHÔNG gửi cho AI.
#   - Mỗi yêu cầu là 1 dòng tiếng Anh bắt đầu bằng "- ". Viết tiếng Anh để Flow hiểu đúng.
#     Ngay trên mỗi dòng tiếng Anh là dòng "# VN:" dịch nghĩa dòng đó.
#   - Dòng có [US] tự BỎ khi truyện diễn ra ở Việt Nam (tool đọc nơi chốn trong "Sửa cảnh ảnh…").
#   - Muốn tắt 1 yêu cầu: thêm dấu # vào đầu dòng tiếng Anh đó.
#   - Muốn thêm yêu cầu: viết 1 dòng "- ..." bằng tiếng Anh (và 1 dòng "# VN: ..." để nhớ nghĩa).
#   - Sửa xong bấm Lưu. Lần tạo ảnh sau tool tự dùng bản mới.
#   - Đổi bộ yêu cầu khác: tab 5 · Ảnh · Ghép → ô sổ xuống "Yêu cầu luôn có".
#     Xóa file này thì lần mở tool sau sẽ tạo lại bản gốc.
#
# BỘ NÀY HỢP VỚI: {hop}
# ===================================================================
'''

YC_US = '''
# --- BỐI CẢNH NƯỚC MỸ (2 dòng [US] tự bỏ khi truyện ở Việt Nam) ---
# VN: Bối cảnh rõ ràng là nước Mỹ: nhà, đường phố, xe, biển số, hộp thư, cột điện, nội thất, vật liệu đúng kiểu tiểu bang trong truyện. Không có kiến trúc châu Á hay châu Âu.
- [US] The setting is clearly the United States: American-style houses, streets, cars, license plates, mailboxes, power lines, interiors and building materials typical of the state in the story. Never Asian or European architecture.
# VN: Luôn có 1 lá cờ Mỹ thật xuất hiện tự nhiên (hiên nhà, cột cờ, tường, tòa án, văn phòng, cửa kính tiệm): hơi phai, đúng sao và sọc, thấy một phần cũng được; nằm ở vùng nhân vật hoặc hậu cảnh, không lọt vào vùng chữ, không che mặt ai.
- [US] A real American flag always appears naturally somewhere in the scene (a porch bracket, a flagpole, a wall, a courthouse, an office or a store window): slightly faded, correct stars and stripes, partly visible is fine. It sits in the action area or the background, never inside the text zone and never covering a face.
'''

YC_CORNERS = '''
# VN: Ảnh 16:9 tràn viền, góc vuông sắc: không bo góc, không viền, không khung, không tối góc, không watermark.
- Full-bleed 16:9 rectangular image with sharp square corners, edge to edge: no rounded corners, no border, no frame, no vignette, no watermark.
'''

P1 = '''
# --- CÁCH CHỤP ---
# VN: Chụp tự nhiên, không tạo dáng: bắt khoảnh khắc mọi người đang làm dở việc, không ai nhìn vào máy ảnh.
- Candid and unposed: people are caught in the middle of what they are doing, never posing; nobody looks at the camera.
# VN: Ánh sáng tự nhiên chiếu chủ yếu từ một phía, phía tối có ánh sáng phụ nhẹ để mặt ai cũng nhìn rõ. Không đèn studio, không đèn flash.
- Natural light coming mostly from one side, with soft fill on the shadow side so every face stays clearly readable. No studio light, no flash look.
# VN: Mặt nhân vật chính luôn nét. Chỉ hậu cảnh và bàn tay đang cử động mới được hơi mềm. Không rung máy ở mặt.
- The main faces are in sharp focus. Only the background and fast-moving hands may be slightly soft. No camera shake on the faces.

# --- NGƯỜI THẬT ---
# VN: Người bình thường, không phải người mẫu: mặt hơi lệch tự nhiên, da không đều màu, hơi đỏ quanh mũi và má, thấy lỗ chân lông, lông tơ, nếp nhăn nhỏ, vài nốt mụn hay nốt ruồi, quầng mắt nhẹ, môi hơi khô. Da lì, chỉ hơi bóng dầu ở trán và mũi.
- Real, ordinary people, not models: naturally asymmetrical faces, uneven skin tone with slight redness around the nose and cheeks, visible pores, fine vellus hair, small wrinkles, a few blemishes or moles, faint under-eye shadows, slightly dry lips. Matte skin with natural oil only on the forehead and nose.
# VN: Mắt ướt tự nhiên, có đốm sáng nhỏ thật. Nét mặt thư thả hoặc xúc động thật, không cường điệu.
- Eyes have natural moisture and small realistic catchlights. Expressions are relaxed or genuinely emotional, never exaggerated.
# VN: Tóc có sợi bay, sợi rối, không chải chuốt hoàn hảo. Quần áo có nếp nhăn, nếp gấp, chút xơ vải và vết sờn tự nhiên.
- Hair has flyaways and loose strands, not perfectly styled. Clothing shows real wrinkles, creases, a bit of lint and natural wear.
# VN: Bàn tay đúng giải phẫu: mỗi tay 5 ngón, có nếp đốt ngón, thấy gân tay, móng tay không hoàn hảo.
- Hands are anatomically correct: five fingers each, natural knuckle creases, visible veins, imperfect nails.

# --- KHUNG CẢNH & MÀU ---
# VN: Đồ đạc sinh hoạt được phép hơi bừa ở vùng nhân vật, nhưng vùng đặt chữ phải gọn, yên.
- Everyday belongings may be slightly messy inside the action area, but the text zone stays calm and uncluttered.
# VN: Màu thật như ngoài đời, hơi nhiễu hạt ở vùng tối, chỉ hơi cháy sáng ở trời hoặc cửa sổ. Không HDR, không filter làm đẹp, không chỉnh sửa, không mịn kiểu ảnh AI.
- True-to-life colors, mild digital noise in the shadows, a small highlight clip only in bright sky or windows. No HDR look, no beauty filter, no retouching, no smooth AI-render look.
# VN: Tỷ lệ cơ thể, da và ánh sáng đúng vật lý, giống một bức ảnh thật chưa qua chỉnh sửa.
- Physically accurate proportions, skin and lighting, like an unedited real photograph.
'''

P2 = '''
# LƯU Ý: bộ này tả ảnh ĐIỆN THOẠI. Mẫu prompt ảnh đang ghi ống kính 70-200mm / 35mm.
#   Muốn khớp hẳn: bấm "Sửa cảnh ảnh…" và đổi ô Ống kính (LENS) thành: smartphone main camera (26mm equivalent)

# --- CÁCH CHỤP ---
# VN: Ảnh chụp vội bằng điện thoại, không tạo dáng, như một người qua đường tình cờ giơ điện thoại lên chụp một khoảnh khắc bình thường.
- A candid, unposed smartphone snapshot, as if a passerby casually raised their phone and caught an ordinary moment.
# VN: Chụp bằng camera chính của điện thoại thường, ngang tầm mắt. Nhân vật hơi lệch khỏi giữa khung, đang làm dở việc.
- Shot on a regular smartphone main camera at eye level. The subject is slightly off-center, caught in the middle of an action.
# VN: Ánh sáng từ một phía, để lại bóng tự nhiên ở phía đối diện, nhưng mặt vẫn nhìn rõ.
- Light comes mostly from one side, casting natural shadows on the opposite side, while every face stays readable.
# VN: Có cảm giác cầm tay rất nhẹ, nhưng mặt nhân vật chính vẫn nét.
- A very slight handheld feel, but the main faces stay in focus.

# --- NGƯỜI THẬT ---
# VN: Người thật bình thường, không phải người mẫu: mặt lệch tự nhiên, da không đều màu, hơi đỏ quanh mũi và má, vài nốt mụn, tàn nhang hoặc nốt ruồi, quầng mắt nhẹ, môi hơi khô.
- The people look like real, ordinary individuals, not models: naturally asymmetrical faces, uneven skin tone with slight redness around the nose and cheeks, a few blemishes, freckles or moles, faint under-eye shadows, slightly dry lips.
# VN: Thấy lỗ chân lông, lông tơ, nếp nhăn nhỏ. Da lì, chỉ hơi bóng dầu ở trán và mũi.
- Skin shows visible pores, fine vellus hair and small wrinkles. Matte skin with natural oil only on the forehead and nose.
# VN: Mắt ướt tự nhiên, đốm sáng nhỏ thật, nét mặt thư thả không gượng ép.
- Eyes have natural moisture and small, realistic catchlights, with relaxed, unforced expressions.
# VN: Tóc có sợi bay, sợi rối. Quần áo nhăn, có nếp gấp, chút xơ vải, vết sờn.
- Hair has flyaways and loose strands. Clothing has real wrinkles, creases, a bit of lint and natural wear.
# VN: Bàn tay đúng giải phẫu: 5 ngón, nếp đốt ngón, gân tay, móng không hoàn hảo.
- Hands look anatomically correct, with five fingers each, natural knuckle creases, visible veins and imperfect nails.

# --- KHUNG CẢNH & MÀU ---
# VN: Nền là nơi có người sống thật, đồ đạc hơi lộn xộn để nguyên như vậy, nhưng vùng đặt chữ vẫn gọn.
- The background is a lived-in space with everyday belongings left slightly messy, just as they are, but the text zone stays calm.
# VN: Màu thật, hơi nhiễu hạt ở vùng tối, vùng sáng hơi cháy. Không HDR, không filter làm đẹp, không chỉnh sửa.
- True-to-life colors, mild digital noise in the shadows, slightly blown-out highlights, no HDR look, no beauty filter and no retouching.
# VN: Ảnh thô, chưa chỉnh sửa. Tỷ lệ, da và ánh sáng đúng vật lý như ảnh thật.
- Raw, unedited look. Proportions, skin and lighting are physically accurate, like a real photograph.
'''

P3 = '''
# --- CHỈ CHỐNG LỖI HAY GẶP (để mẫu prompt ảnh tự quyết phong cách) ---
# VN: Mặt và da như người thật, không bóng nhựa, không sáp, mắt không vô hồn.
- Faces and skin look like real people: no plastic or waxy skin, no dead eyes.
# VN: Bàn tay đúng: mỗi tay 5 ngón.
- Hands are anatomically correct, with five fingers each.
# VN: Mọi người đều là người lớn, mặc quần áo đầy đủ.
- Every person is an adult and fully dressed.
# VN: Không có chữ, số hay logo đọc được ở bất kỳ đâu trong ảnh.
- No readable text, numbers or logos anywhere in the image.
'''

YC_BUILTIN = {
    '1 - Ảnh tài liệu thật (mặc định)': (
        'ảnh kiểu phóng sự / báo chí, mặt nét, màu dịu — đi cùng mẫu prompt ảnh bản 2. Dùng cho hầu hết truyện.', P1),
    '2 - Ảnh điện thoại người qua đường': (
        'cảnh đời thường trong nhà, tiệm, quán, khi muốn ảnh trông như ai đó giơ điện thoại chụp vội (bản gốc của bạn, đã sửa để mặt vẫn nét).', P2),
    '3 - Tối giản (chỉ chống lỗi)': (
        'khi muốn mẫu prompt ảnh hoặc ảnh mẫu tự quyết phong cách; chỉ chặn lỗi tay, da nhựa, chữ trên ảnh.', P3),
}


def builtin_text(name):
    hop, body = YC_BUILTIN[name]
    return YC_HEADER.format(ten=name, hop=hop) + body + YC_CORNERS + YC_US

YC_DEFAULT = '1 - Ảnh tài liệu thật (mặc định)'
DEFAULT_IMAGE_RULES = builtin_text(YC_DEFAULT)


def _cfg():
    try:
        return json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    except Exception:
        return {}


def _cfg_set(**kw):
    c = _cfg(); c.update(kw)
    json.dump(c, open(os.path.join(HERE, 'config.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def _send_lines(text):
    return [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith('#')]


def _install_rules():
    """Tạo các bộ có sẵn (không ghi đè bản bạn đã sửa) + chuyển yeu_cau_anh.txt cũ vào thư mục, 1 lần."""
    os.makedirs(YC_DIR, exist_ok=True)
    for name in YC_BUILTIN:
        p = os.path.join(YC_DIR, name + '.txt')
        if not os.path.exists(p):
            open(p, 'w', encoding='utf-8').write(builtin_text(name))
    c = _cfg()
    if c.get('yeu_cau_da_chuyen'):
        return
    pick = YC_DEFAULT
    if os.path.exists(RULES_FILE):
        txt = open(RULES_FILE, encoding='utf-8-sig').read()
        mine = _send_lines(txt)
        if not mine:
            pick = YC_NONE                                   # file cũ để trống = bạn chọn không gửi
        elif all(mine != _send_lines(builtin_text(n)) for n in YC_BUILTIN):
            pick = 'Bản của tôi (từ yeu_cau_anh.txt)'
            open(os.path.join(YC_DIR, pick + '.txt'), 'w', encoding='utf-8').write(
                YC_HEADER.format(ten=pick, hop='bản bạn đã tự viết trước đây.') + '\n' + txt)
        try:
            os.replace(RULES_FILE, os.path.join(HERE, 'yeu_cau_anh_cu.txt'))
        except Exception:
            pass
    _cfg_set(yeu_cau_da_chuyen=True, yeu_cau_anh=c.get('yeu_cau_anh') or pick)


def rules_presets():
    """Danh sách bộ yêu cầu cho ô sổ xuống."""
    _install_rules()
    names = sorted(os.path.splitext(f)[0] for f in os.listdir(YC_DIR) if f.lower().endswith('.txt'))
    return names + [YC_NONE]


def rules_path(name):
    return os.path.join(YC_DIR, name + '.txt')


def rules_choice():
    _install_rules()
    n = _cfg().get('yeu_cau_anh') or YC_DEFAULT
    return n if n == YC_NONE or os.path.exists(rules_path(n)) else YC_DEFAULT


def set_rules_choice(name):
    _cfg_set(yeu_cau_anh=name)


def rules_info(name=None):
    """Số yêu cầu + dòng 'BỘ NÀY HỢP VỚI' trong file, hiện dưới ô sổ xuống."""
    name = name or rules_choice()
    if name == YC_NONE:
        return 'Không nối yêu cầu nào vào prompt ảnh.'
    try:
        txt = open(rules_path(name), encoding='utf-8-sig').read()
        n = len(_send_lines(txt))
        for l in txt.splitlines():
            if 'BỘ NÀY HỢP VỚI' in l:
                return f'{n} yêu cầu · hợp với ' + l.split(':', 1)[1].strip()
        return f'{n} yêu cầu.'
    except Exception:
        return ''


def parse_rules_file(path):
    """Đọc 1 bộ yêu cầu thành: phần đầu (ghi chú), 'hợp với', và danh sách mục (nhóm / ghi chú / yêu cầu)."""
    lines = open(path, encoding='utf-8-sig').read().splitlines() if os.path.exists(path) else []
    header, i, bars = [], 0, 0
    if lines and lines[0].startswith('# ====='):
        while i < len(lines):
            header.append(lines[i])
            if lines[i].startswith('# ====='):
                bars += 1
                if bars == 2:
                    i += 1; break
            i += 1
    hop = ''
    for l in header:
        if 'BỘ NÀY HỢP VỚI' in l:
            hop = l.split(':', 1)[1].strip()
    items, vn = [], ''
    for l in lines[i:]:
        t = l.strip()
        if not t:
            continue
        m = re.match(r'#\s*---\s*(.*?)\s*-*\s*$', t)
        if m and t.startswith('# ---'):
            items.append({'type': 'section', 'text': m.group(1).strip(' -')}); vn = ''; continue
        if re.match(r'#\s*VN\s*:', t):
            vn = t.split(':', 1)[1].strip(); continue
        on = True
        if t.startswith('#'):
            body = t.lstrip('#').strip()
            if body.startswith('- '):
                on, t = False, body
            else:
                items.append({'type': 'note', 'text': body}); vn = ''; continue
        en = t[2:].strip() if t.startswith('- ') else t
        us = '[US]' in en
        en = en.replace('[US] ', '').replace('[US]', '').strip()
        items.append({'type': 'rule', 'en': en, 'vn': vn, 'on': on, 'us': us}); vn = ''
    return {'header': header, 'hop': hop, 'items': items}


def write_rules_file(path, data, name=None):
    """Ghi lại bộ yêu cầu từ hộp sửa trong tool (giữ phần giải thích ở đầu file)."""
    header = list(data.get('header') or [])
    if not header:
        header = YC_HEADER.format(ten=name or os.path.splitext(os.path.basename(path))[0], hop=data.get('hop') or '').splitlines()
    else:
        header = [('# BỘ NÀY HỢP VỚI: ' + (data.get('hop') or '').strip()) if 'BỘ NÀY HỢP VỚI' in l else l for l in header]
    out = header[:]
    for it in data.get('items') or []:
        if it['type'] == 'section':
            out += ['', f"# --- {it['text']} ---"]
        elif it['type'] == 'note':
            out.append('# ' + it['text'])
        else:
            en = ' '.join(str(it.get('en') or '').split())
            if not en:
                continue
            vn = ' '.join(str(it.get('vn') or '').split())
            if vn:
                out.append('# VN: ' + vn)
            out.append(('- ' if it.get('on', True) else '# - ') + ('[US] ' if it.get('us') else '') + en)
    open(path, 'w', encoding='utf-8').write('\n'.join(out).rstrip() + '\n')


def new_rules_preset(name, base=None):
    """Tạo bộ mới bằng cách chép bộ đang chọn."""
    name = re.sub(r'[\\/:*?"<>|]', '-', name).strip()
    src = rules_path(base) if base and base != YC_NONE else None
    txt = open(src, encoding='utf-8-sig').read() if src and os.path.exists(src) else builtin_text(YC_DEFAULT)
    txt = re.sub(r'(# YÊU CẦU LUÔN CÓ — bộ: ).*', lambda m: m.group(1) + name, txt, count=1)
    open(rules_path(name), 'w', encoding='utf-8').write(txt)
    return name


_NOT_US = ('vietnam', 'việt nam', 'viet nam', 'saigon', 'sài gòn', 'sai gon', 'ho chi minh', 'hồ chí minh', 'hanoi', 'hà nội',
           'ha noi', 'da nang', 'đà nẵng', 'tan son nhat', 'tân sơn nhất', 'noi bai', 'nội bài', 'cần thơ', 'can tho', 'huế')


def story_in_us(d):
    """Truyện có diễn ra ở Mỹ không (đọc nơi chốn / khoảnh khắc trong cảnh ảnh). Không rõ thì coi là Mỹ."""
    c = (d or {}).get('canh_anh') or {}
    txt = ' '.join(str(c.get(k) or '') for k in ('place', 'moment', 'check_scene')).lower()
    if not txt.strip():
        txt = str((d or {}).get('image_prompt') or '').lower()
    return not any(w in txt for w in _NOT_US)


def image_rules(d=None, name=None):
    """Các dòng của bộ yêu cầu đang chọn, gửi kèm prompt ảnh. Dòng # không gửi; dòng [US] bỏ khi truyện ở Việt Nam."""
    name = name or rules_choice()
    if name == YC_NONE or not os.path.exists(rules_path(name)):
        return ''
    us = story_in_us(d)
    out = []
    for l in _send_lines(open(rules_path(name), encoding='utf-8-sig').read()):
        if '[US]' in l:
            if not us:
                continue
            l = l.replace('[US] ', '').replace('[US]', '')
        out.append(l)
    return '\n'.join(out)


def thumb_texts(d):
    """Chữ thumbnail mới nhất: lấy từ bố cục đang chỉnh (nếu đã sửa ở tab Bố cục chữ), không thì từ chu_thumbnail."""
    lay = (d.get('bo_cuc') or {}).get('lines') or []
    texts = [str(l.get('text', '')).strip() for l in lay if str(l.get('text', '')).strip()]
    return texts or [str(t).strip() for t in (d.get('chu_thumbnail') or []) if str(t).strip()]


SCENE_TPL_FILE = os.path.join(HERE, 'mau_prompt_anh.txt')
OLD_SCENE_TPL_V1 = """Create a 16:9 landscape photograph at the highest resolution you can produce, maximum detail, crisp faces, no compression artifacts.

THE MOMENT
{MOMENT}
A serious, quiet, real-life moment caught by a documentary photographer — not a staged movie scene.

PHOTOJOURNALISM LOOK
- Looks like a real documentary news photograph published in a newspaper the next day: full-frame camera, {LENS} lens, handheld, eye level, horizon level.
- Available light only: no flash look, no studio light, no added glow.
- A candid split second in the middle of the action: {SPLIT_SECOND}
- Slightly imperfect, hurried composition; main faces sharp, background people slightly out of focus; fine natural grain.
- NOT a movie still, NOT a TV-drama look, NOT a poster, NOT symmetrical, NOT posed. Nobody looks at the camera.

COLOR — MUTED AND NATURAL
- Muted, slightly desaturated newspaper-photo palette: neutral white balance, {LIGHT}, realistic shadows, true skin tones.
- NO saturated colors, NO neon, NO orange-and-teal grading, NO HDR, NO glow, NO lens flare, NO color filter, NO vignette.
- {ACCENT_COLOR}

THE PLACE
- {PLACE}
- Key props: {PROPS}
- Everyday clutter: {CLUTTER}
- All printed words in the scene (signs, uniforms, papers, car doors) are blurred and NOT readable. No logos.

CAMERA AND FRAMING
- {SHOT} shot.
- {TEXT_SIDE} THIRD of the image: {EMPTY_AREA}. No faces and no people there (space for headline text added later); calm and uncluttered, but still a sharp, normal, fully detailed part of the photo.
- The main action is in the {ACTION_SIDE} part of the image.
- All faces are completely inside the frame, in the upper half of the image, with a small margin from the edges.

THE PEOPLE (everyone is an adult)
{PEOPLE}

FACES AND SKIN
- Real skin texture appropriate to age, pores and fine lines, slight natural asymmetry.
- NOT plastic or waxy skin, NOT over-sharpened wrinkles, NOT dead eyes, NOT wide staring eyes.
- Each person has two hands with five fingers each.

LIGHT AND BOTTOM EDGE
- Soft natural light with gentle shadows: every face clearly readable. NOT dark, NOT moody, NOT cinematic.
- The photo continues naturally to the bottom edge, as sharp and bright as the rest. NO haze, NO fade, NO blur, NO gradient, NO blank band at the bottom.

MUST NOT APPEAR
- No text, letters or numbers anywhere in the image. No logos, no watermark.
- No weapons drawn, no blood, no injuries, no body, no nudity.
- No children; every person is an adult.
- {EXTRA_BANS}

SELF-CHECK BEFORE OUTPUT
- Real documentary photograph look, muted natural colors, faces clearly readable.
- The scene shows exactly: {CHECK_SCENE}
- The {TEXT_SIDE} third is empty of people and calm. No text anywhere. Bottom edge sharp.
- Everyone is an adult, fully dressed, with correct hands."""


DEFAULT_SCENE_TPL = """Create a YouTube thumbnail photograph, exact 16:9 landscape, at the highest resolution and quality you can produce: maximum detail, crisp sharp faces, no compression artifacts.

THE MOMENT
{MOMENT}
A serious, heavy, real-life moment caught by a documentary photographer — not a staged movie scene.

DOCUMENTARY PHOTO LOOK — VERY IMPORTANT
- Looks like a real documentary photograph published in a newspaper the next day: full-frame camera, {LENS} lens, handheld, eye level, horizon level.
- Available light only: no flash look, no studio light, no added glow.
- A candid split second in the middle of the action: {SPLIT_SECOND}
- Slightly imperfect, hurried composition. {INTRUSION}
- Main faces sharp, people in the background slightly out of focus. Fine natural film-like grain.
- NOT a movie still, NOT a TV-drama look, NOT a poster, NOT symmetrical, NOT posed. Nobody looks at the camera.

COLOR — MUTED, NATURAL, NOT FLASHY — VERY IMPORTANT
- Muted, natural, slightly desaturated newspaper-photo palette: neutral white balance, {LIGHT}, realistic grey-blue shadows, true skin tones.
- {LIGHT_DETAIL}
- NO saturated colors, NO neon, NO strong colored glow over the scene, NO orange-and-teal grading, NO HDR, NO glow, NO lens flare, NO color filter, NO vignette.
- {ACCENT_COLOR}

THE PLACE
- {PLACE}
- Key props: {PROPS}
- Everyday clutter: {CLUTTER}
- All printed words in the scene (tape, signs, uniforms, car doors, papers) are blurred and NOT readable. No logos.

CAMERA AND FRAMING (positions in percent of the image)
- {SHOT} shot.
- TEXT ZONE: {TEXT_ZONE} shows {EMPTY_AREA}. No faces, no hands, no people and no busy detail there (space for headline text added later); slightly darker and calm, but still a sharp, normal, fully detailed part of the photo. NO grey panel, NO gradient box, NO frame.
- The main action is at {ACTION_X} of the image width; those faces are at {ACTION_Y} of the image height.
- {SECOND_GROUP}
- All faces are completely inside the frame, never inside the text zone, with a small margin from the edges.

THE PEOPLE (everyone is an adult)
{PEOPLE}

FACES AND SKIN
- Real skin texture appropriate to age, slight natural asymmetry, soft natural tones.
- NOT plastic or waxy skin, NOT over-sharpened wrinkles, NOT dead eyes, NOT wide staring eyes.

LIGHT AND BOTTOM EDGE
- Soft natural light (it may come mostly from one side) with gentle shadows: bright enough that every face is clearly readable. NOT dark, NOT moody, NOT cinematic.
- The photo continues naturally to the bottom edge, exactly as sharp, detailed and bright as the rest. NO white haze, NO fog, NO fade-out, NO blur, NO gradient, NO vignette, NO blank band at the bottom.

MUST NOT APPEAR
- No text, letters or numbers anywhere in the image. No logos, no watermark.
- No weapons drawn, no blood, no injuries, no body.
- No children; every person is an adult. Everyone is fully dressed.
- {EXTRA_BANS}

SELF-CHECK BEFORE OUTPUT
- A real documentary photograph taken with a camera, not a movie still or an AI render. Muted natural colors, faces clearly readable.
- The scene shows exactly: {CHECK_SCENE}
- The text zone ({TEXT_ZONE_SHORT}) has no faces, hands or busy detail, and no strong accent color.
- No readable text in the photo. Nobody looks at the camera. Bottom edge sharp, no haze.
- Each person has two hands with five fingers each."""


_LIGHT_V20 = '- Soft, even light: bright enough that every face is clearly readable, gentle shadows. NOT dark, NOT moody, NOT cinematic.'
_LIGHT_V22 = '- Soft natural light (it may come mostly from one side) with gentle shadows: bright enough that every face is clearly readable. NOT dark, NOT moody, NOT cinematic.'


# Kiểu "Tin thời sự rõ nét": lấy NGUYÊN mẫu tài liệu (Flow chấp nhận) rồi chỉ đổi phần phong cách.
# (Viết mẫu mới hoàn toàn thì Flow hay từ chối "vi phạm chính sách" — phần cấm và câu "ảnh tài liệu" giúp prompt qua lọc.)
_NEWS_SWAPS = [
    ('A serious, heavy, real-life moment caught by a documentary photographer — not a staged movie scene.',
     'A serious, heavy, real-life moment caught by a documentary photographer — not a staged movie scene.\n'
     'Every key element of this moment (the people, the place, the key objects) is clearly visible and recognisable, '
     'so the story is understood in one second.'),
    ('- Slightly imperfect, hurried composition. {INTRUSION}',
     '- Wide-medium framing that shows where we are and who is involved: 2–4 main people seen at three-quarter or full body. {INTRUSION}'),
    ('- Main faces sharp, people in the background slightly out of focus. Fine natural film-like grain.',
     '- Crisp and sharp from front to back: faces, hands and key objects in clear focus. Clean image, no grain.'),
    ('COLOR — MUTED, NATURAL, NOT FLASHY — VERY IMPORTANT',
     'COLOR — TRUE-TO-LIFE, CLEAN, NOT FLASHY — VERY IMPORTANT'),
    ('- Muted, natural, slightly desaturated newspaper-photo palette: neutral white balance, {LIGHT}, realistic grey-blue shadows, true skin tones.',
     '- True-to-life colors with normal saturation and clean contrast: neutral white balance, {LIGHT}, true skin tones. Not muted grey.'),
    ('- Real skin texture appropriate to age, slight natural asymmetry, soft natural tones.',
     '- Real skin texture appropriate to age, slight natural asymmetry. Clear, easy-to-read emotion on the faces (tears, shock, sadness, coldness).'),
    ('slightly darker and calm, but still a sharp, normal, fully detailed part of the photo.',
     'calm, but still a sharp, normal, fully detailed part of the photo; clothing, floor and background simply continue there.'),
]


def _news_template():
    t = DEFAULT_SCENE_TPL
    for a, b in _NEWS_SWAPS:
        t = t.replace(a, b)
    return t


NEWS_SCENE_TPL = _news_template()

SCENE_KINDS = {'tai_lieu': ('Tài liệu / phóng sự (màu dịu)', SCENE_TPL_FILE),
               'tin_thoi_su': ('Tin thời sự rõ nét (kiểu Tuệ Tâm)', os.path.join(HERE, 'mau_prompt_anh_tin_thoi_su.txt'))}


def scene_kind():
    k = _cfg().get('kieu_anh') or 'tai_lieu'
    return k if k in SCENE_KINDS else 'tai_lieu'


def set_scene_kind(k):
    _cfg_set(kieu_anh=k if k in SCENE_KINDS else 'tai_lieu')


def scene_tpl_file(kind=None):
    return SCENE_KINDS[kind or scene_kind()][1]


def scene_template(kind=None):
    """Mẫu prompt ảnh của kiểu ảnh đang chọn. Kiểu "tin thời sự": file mau_prompt_anh_tin_thoi_su.txt (xóa = mẫu gốc)."""
    kind = kind or scene_kind()
    if kind == 'tin_thoi_su':
        f = scene_tpl_file(kind)
        if not os.path.exists(f):
            with open(f, 'w', encoding='utf-8') as fh:
                fh.write(NEWS_SCENE_TPL + '\n')
        return open(f, encoding='utf-8-sig').read().strip()
    return _doc_template()


def _doc_template():
    """Mẫu prompt ảnh. Sửa trong file mau_prompt_anh.txt cạnh tool (xóa file = dùng lại mẫu gốc).
    File còn là mẫu bản 1 chưa sửa gì → tự nâng lên bản 2 (bản cũ giữ ở mau_prompt_anh_ban1.txt)."""
    if os.path.exists(SCENE_TPL_FILE):
        cur = open(SCENE_TPL_FILE, encoding='utf-8-sig').read().strip()
        if cur in (OLD_SCENE_TPL_V1.strip(), DEFAULT_SCENE_TPL.replace(_LIGHT_V22, _LIGHT_V20).strip()):
            shutil.copyfile(SCENE_TPL_FILE, os.path.join(HERE, 'mau_prompt_anh_ban1.txt'))
            os.remove(SCENE_TPL_FILE)
    if not os.path.exists(SCENE_TPL_FILE):
        with open(SCENE_TPL_FILE, 'w', encoding='utf-8') as f:
            f.write(DEFAULT_SCENE_TPL + '\n')
    return open(SCENE_TPL_FILE, encoding='utf-8-sig').read().strip()


def scene_tpl_is_old():
    """Mẫu trong file là bản bạn tự sửa từ bản 1 (chưa có vùng chữ theo %)."""
    try:
        return '{TEXT_ZONE}' not in scene_template()
    except Exception:
        return False


SCENE_FIELDS = [('moment', 'Khoảnh khắc (MOMENT)'), ('hook', 'Hook hình ảnh – chi tiết người xem thấy ngay (HOOK)'),
                ('mood', 'Không khí / phong cách truyện (MOOD)'), ('split_second', 'Động tác dở dang (SPLIT_SECOND)'),
                ('place', 'Nơi chốn (PLACE)'), ('props', 'Đồ vật then chốt (PROPS)'), ('clutter', 'Đồ lặt vặt (CLUTTER)'),
                ('people', 'Nhân vật – mỗi người 1 dòng (PEOPLE)'), ('empty_area', 'Vùng trống để chữ (EMPTY_AREA)'),
                ('lens', 'Ống kính (LENS)'), ('light', 'Ánh sáng (LIGHT)'), ('accent_color', 'Màu nhấn (ACCENT_COLOR)'),
                ('shot', 'Cỡ cảnh (SHOT)'), ('action_y', 'Độ cao mặt nhóm chính (ACTION_Y)'),
                ('second_group', 'Nhóm người thứ hai (SECOND_GROUP)'), ('intrusion', 'Vật lấn khung (INTRUSION)'),
                ('light_detail', 'Chi tiết ánh sáng (LIGHT_DETAIL)'), ('extra_bans', 'Điều cấm riêng (EXTRA_BANS)'),
                ('check_scene', 'Câu tự soát (CHECK_SCENE)')]


# ---------------- dịch ô cảnh ảnh (chỉ để đọc, không gửi khi tạo ảnh) ----------------
TRANSLATE_PROMPT = """Dịch các ô mô tả cảnh ảnh dưới đây {huong}. Giữ nguyên nghĩa, tên riêng, địa danh, con số, số tuổi.
{luu_y}
Mỗi khóa giữ nguyên tên. Khóa "people" là danh sách: dịch từng phần tử, giữ đúng thứ tự và số phần tử.
Trả về DUY NHẤT một khối ```json: {{"ban_dich": {{...cùng các khóa...}}}}

Nội dung cần dịch:
```json
{noi_dung}
```"""


def step_translate(ai, fields, to_vi, folder, browser, log, kenh=''):
    """fields: {khóa: chữ hoặc danh sách}. to_vi=True: Anh → Việt (để đọc). False: Việt → Anh (để gửi AI vẽ)."""
    fields = {k: v for k, v in fields.items() if (v if isinstance(v, str) else any(str(x).strip() for x in v))}
    if not fields:
        return {}
    huong = 'từ TIẾNG ANH sang TIẾNG VIỆT tự nhiên, dễ hiểu' if to_vi else 'từ TIẾNG VIỆT sang TIẾNG ANH'
    luu_y = ('Viết câu tiếng Việt gọn, giọng miền Nam bình thường.' if to_vi else
             'Viết tiếng Anh tự nhiên kiểu mô tả ảnh chụp (photo description), câu rõ ràng, giữ các con số % và đơn vị như cũ.')
    log(f"Nhờ {ai} dịch {len(fields)} ô cảnh ảnh {'sang tiếng Việt' if to_vi else 'sang tiếng Anh'}...")
    a = ask_json(browser, ai, TRANSLATE_PROMPT.format(huong=huong, luu_y=luu_y,
                                                      noi_dung=json.dumps(fields, ensure_ascii=False, indent=1)),
                 chat=f'dich|{kenh}', save_to=os.path.join(folder, 'tra_loi_dich.txt'), log=log, need=('ban_dich',))
    out = a.get('ban_dich') or {}
    return {k: out[k] for k in fields if k in out}


HOOK_ONLY_PROMPT = """Bạn là đạo diễn hình ảnh thumbnail YouTube cho kênh "{kenh}" (truyện đời thật cho {aud}).
Nhiệm vụ: đọc truyện bên dưới, tìm HOOK HÌNH ẢNH mạnh nhất và phong cách của câu chuyện, rồi viết cảnh ảnh thumbnail làm nổi bật hook đó.

Tiêu đề video đã chọn: "{tieu_de}"
Chữ thumbnail: "{chu}"
Ảnh phải khớp tiêu đề và chữ thumbnail trên: trong các khoảnh khắc khớp, chọn cái có hook hình ảnh mạnh nhất.
VÙNG CHỮ trên thumbnail: {vung_chu}. Mặt người, tay và chi tiết hook PHẢI nằm NGOÀI vùng này (hook, mood, action_y, empty_area phải khớp với vùng chữ; không đặt nhân vật ở mép khung nằm trong vùng chữ).
Giữ máy NGANG TẦM MẮT, người đủ to (thấy rõ nét mặt), giống ảnh thumbnail tin tức: mặt người và vật hook nằm ở dải trên, còn thân người, chân, sàn nhà cứ để nằm sau chữ — KHÔNG cần đặt máy cao nhìn chúc xuống (người sẽ bị nhỏ, mất cảm xúc). Vật hook nên được cầm trên tay ngang ngực / ngang mặt, không đặt dưới sàn nếu sàn thuộc vùng chữ.
{hook_rule}
{scene_rule}
CÁCH TRẢ LỜI (bắt buộc): trả lời ngay trong khung chat, KHÔNG tạo artifact / tệp / canvas; chỉ trả về MỘT khối mã ```json chứa đúng 3 khóa "hook_anh", "canh_anh", "canh_anh_vi". Bên trong chỉ dùng nháy kép thẳng ("); trích lời nói thì dùng nháy đơn ' '. Không viết gì trước hoặc sau khối mã.

TRUYỆN:
{truyen}"""


def find_story_file(d, folder):
    """File truyện của gói: theo đường dẫn đã lưu, không thì tìm trong thư mục cha file có tên khớp tên thư mục gói."""
    p = (d or {}).get('file_truyen')
    if p and os.path.isfile(p):
        return p
    parent, name = os.path.dirname(os.path.abspath(folder)), os.path.basename(os.path.abspath(folder))
    try:
        files = os.listdir(parent)
    except OSError:
        return None
    for f in files:
        base, ext = os.path.splitext(f)
        if ext.lower() in ('.txt', '.srt') and '_' in name and name.split('_', 1)[1] == slug(base):
            return os.path.join(parent, f)
    return None


def step_hook(ai, d, story, ch, folder, browser, log):
    """Chỉ nhờ AI đọc lại truyện → tìm hook hình ảnh + viết lại cảnh ảnh (canh_anh), giữ nguyên tiêu đề / chữ / mô tả."""
    aud = audience(ch)
    try:
        title = selected_title(d, strip_tag=True)
    except Exception:
        title = ''
    x1, x2, y1, y2 = text_zone(d)
    vung = f'từ {x1}% đến {x2}% chiều ngang và từ {y1}% đến {y2}% chiều dọc của khung (0% = mép trái / mép trên)'
    ask = HOOK_ONLY_PROMPT.format(kenh=d.get('kenh', ''), aud=aud, tieu_de=title, chu=' | '.join(thumb_texts(d)), vung_chu=vung,
                                  hook_rule=HOOK_FIND_RULE.strip(), scene_rule=SCENE_RULE.strip(), truyen=story)
    log(f'Nhờ {ai} đọc truyện, tìm hook hình ảnh và viết lại cảnh ảnh...')
    a = ask_json(browser, ai, ask, chat=f"hook|{d.get('kenh', '')}", save_to=os.path.join(folder, 'tra_loi_hook.txt'),
                 log=log, need=('hook_anh', 'canh_anh'))
    if not isinstance(a.get('canh_anh'), dict):
        raise ValueError('AI trả "canh_anh" không đúng dạng. Xem tra_loi_hook.txt.')
    d['hook_anh'] = a['hook_anh'] if isinstance(a['hook_anh'], dict) else {'hook_chon': str(a['hook_anh'])}
    d['canh_anh'] = a['canh_anh']
    if isinstance(a.get('canh_anh_vi'), dict):
        d['canh_anh_vi'] = {k: _flat(v) for k, v in a['canh_anh_vi'].items()}
        d['canh_anh_vi_goc'] = {k: _flat(v) for k, v in a['canh_anh'].items()}
    else:
        d.pop('canh_anh_vi', None); d.pop('canh_anh_vi_goc', None)
    log('Hook chọn: ' + str(d['hook_anh'].get('hook_chon', ''))[:200])
    return d


def scene_vi(d):
    """(bản dịch tiếng Việt, bản tiếng Anh lúc dịch) của từng ô — để biết ô nào đã đổi sau khi dịch."""
    return dict(d.get('canh_anh_vi') or {}), dict(d.get('canh_anh_vi_goc') or {})


def _flat(v):
    return '\n'.join(str(x).strip() for x in v if str(x).strip()) if isinstance(v, list) else ' '.join(str(v or '').split())


def text_side(d):
    side = ((d.get('bo_cuc') or {}).get('G') or {}).get('side') or d.get('ben_chu') or 'left'
    return 'right' if side == 'right' else 'left'


def text_zone(d):
    """Vùng chữ thật trên thumbnail (theo bố cục đang dùng), tính bằng % khung → để AI vẽ chừa đúng chỗ."""
    lines = (d.get('bo_cuc') or {}).get('lines') or []
    side = text_side(d)
    if not lines:
        x1, x2, y1, y2 = (0, 38, 0, 100) if side == 'left' else (62, 100, 0, 100)
    else:
        x1 = min(l['cx'] - l['w'] / 2 for l in lines) / T.W * 100 - 2
        x2 = max(l['cx'] + l['w'] / 2 for l in lines) / T.W * 100 + 2
        y1 = min(l['cy'] - l['h'] / 2 for l in lines) / T.H * 100 - 2
        y2 = max(l['cy'] + l['h'] / 2 for l in lines) / T.H * 100 + 2
    x1, x2 = max(0, round(x1)), min(100, round(x2))
    y1, y2 = max(0, round(y1)), min(100, round(y2))
    if x1 <= 3: x1 = 0
    if x2 >= 97: x2 = 100
    if y1 <= 4: y1 = 0
    if y2 >= 96: y2 = 100
    return x1, x2, y1, y2


def _zone_words(d):
    x1, x2, y1, y2 = text_zone(d)
    side = 'LEFT' if text_side(d) == 'left' else 'RIGHT'
    hh = 'the full height' if (y1, y2) == (0, 100) else f'from {y1}% to {y2}% of the height'
    full = f'the {side} part of the image, from {x1}% to {x2}% of the width and {hh},'
    short = f'{x1}%–{x2}% of the width, ' + ('full height' if (y1, y2) == (0, 100) else f'{y1}%–{y2}% of the height')
    if x2 - x1 >= 80:                                   # vùng chữ chiếm gần hết chiều ngang (chữ ở dải dưới) → người dàn ngang dải trên
        a1, a2 = 8, 94
    elif side == 'LEFT':
        a1 = min(88, x2 + 6); a2 = min(96, max(a1 + 22, a1 + 30))
    else:
        a2 = max(12, x1 - 6); a1 = max(4, min(a2 - 22, a2 - 30))
    y_face = 'about 12%–38%' if y1 >= 25 else 'about 12%–45%'
    return full, short, f'about {a1}%–{a2}%', y_face


def _fill_template(tpl, vals):
    """Điền {KHÓA}; dòng nào chỉ còn ô trống (vd "- {EXTRA_BANS}" rỗng) thì bỏ hẳn dòng đó."""
    out = []
    for line in tpl.splitlines():
        keys = re.findall(r'\{([A-Z_]+)\}', line)
        if keys and all(not str(vals.get(k, '')).strip() for k in keys):
            if re.fullmatch(r'\s*[-•]?\s*(\{[A-Z_]+\}\s*)+[.:]?\s*', line) or any(w in line for w in ('Key props', 'clutter', 'Visual hook', 'Everyday details')):
                continue
        for k in keys:
            line = line.replace('{' + k + '}', str(vals.get(k, '')).strip())
        out.append(line)
    return '\n'.join(out)


def scene_prompt(d, kind=None):
    """Khối ảnh theo mẫu, điền từ d['canh_anh'] (AI viết lúc Viết chữ, hoặc bạn sửa tay). Không có thì trả về ''."""
    c = d.get('canh_anh')
    if not isinstance(c, dict) or not (c.get('moment') or '').strip():
        return ''
    side = text_side(d)
    people = c.get('people') or []
    if isinstance(people, str):
        people = [x for x in people.splitlines()]
    people = '\n'.join('- ' + p.strip().lstrip('-• ').strip() for p in people if str(p).strip())
    zone, zone_short, act_x, act_y = _zone_words(d)
    if (c.get('second_group') or '').strip():            # có nhóm thứ hai ở mép xa → nhóm chính dừng sớm hơn
        m = re.match(r'about (\d+)%–(\d+)%', act_x)
        if m:
            a1, a2 = int(m.group(1)), int(m.group(2))
            act_x = f'about {a1}%–{min(a2, 84)}%' if text_side(d) == 'left' else f'about {max(a1, 16)}%–{a2}%'
    vals = {'MOMENT': c.get('moment'), 'SPLIT_SECOND': c.get('split_second'), 'LENS': c.get('lens') or '35mm',
            'TEXT_ZONE': zone, 'TEXT_ZONE_SHORT': zone_short, 'ACTION_X': act_x,
            'ACTION_Y': c.get('action_y') or act_y, 'SECOND_GROUP': c.get('second_group'),
            'INTRUSION': c.get('intrusion'), 'LIGHT_DETAIL': c.get('light_detail'),
            'LIGHT': c.get('light') or 'soft natural light', 'ACCENT_COLOR': c.get('accent_color'),
            'PLACE': c.get('place'), 'PROPS': c.get('props'), 'CLUTTER': c.get('clutter'),
            'SHOT': c.get('shot') or 'Medium', 'EMPTY_AREA': c.get('empty_area') or 'a calm part of the background',
            'TEXT_SIDE': side.upper(), 'ACTION_SIDE': 'center-right' if side == 'left' else 'center-left',
            'PEOPLE': people, 'EXTRA_BANS': c.get('extra_bans'), 'CHECK_SCENE': c.get('check_scene') or c.get('moment'),
            'HOOK': c.get('hook'), 'MOOD': c.get('mood'), 'ID_LABELS': _id_labels(c)}
    tpl = scene_template(kind)
    out = _fill_template(tpl, vals)
    if '{HOOK}' not in tpl:                              # mẫu chưa có ô {HOOK} → tool tự thêm khối hook
        hb = hook_block(c, zone_short)
        m = re.search(r'THE MOMENT\n.*?\n\n', out, re.S)  # đặt NGAY SAU phần THE MOMENT: AI vẽ coi trọng đầu prompt hơn cuối
        out = (out[:m.end()] + hb.strip('\n') + '\n\n' + out[m.end():]) if (hb and m) else out + hb
    return out


_OFFICIAL = ('police', 'officer', 'ice agent', ' ice ', 'sheriff', 'fbi', 'deputy', 'court', 'judge', 'border', 'customs',
             'immigration', 'agent', 'security guard', 'foreclosure', 'eviction notice', 'công an')


def _id_labels(c):
    """Kiểu tin thời sự: chỉ cho chữ trên đồng phục / giấy tờ khi cảnh có cảnh sát, nhân viên công vụ, tòa án...
    (truyện không có thì bỏ hẳn dòng này — Flow hay từ chối prompt nhắc POLICE / ICE / FBI vô cớ)."""
    txt = ' ' + ' '.join(str(v) for v in (list(c.values()) + list(c.get('people') or []))).lower() + ' '
    if not any(w in txt for w in _OFFICIAL):
        return ''
    return ('Short generic identity labels that belong in this scene may be readable when they help the story '
            '(a uniform patch with one plain word, an official notice taped on a door); badges and names stay unreadable.')


def hook_block(c, zone_short=''):
    """Khối nhấn hook hình ảnh + không khí truyện (AI tìm từ nội dung truyện). Rỗng nếu gói chưa có."""
    hook, mood = ' '.join(str(c.get('hook') or '').split()), ' '.join(str(c.get('mood') or '').split())
    if not hook and not mood:
        return ''
    out = '\n\nSTORY HOOK — WHAT MAKES A VIEWER STOP SCROLLING (VERY IMPORTANT)'
    if hook:
        out += (f'\n- Visual hook: {hook}'
                '\n- The hook must be instantly readable on a small phone screen: in sharp focus, close to the main faces, '
                'large enough to recognise at a glance' + (f', never inside the text zone ({zone_short})' if zone_short else '') + '.')
    if mood:
        out += (f'\n- Story mood: {mood}'
                '\n- Show this mood only through faces, body language, gestures, the distance between people and the camera angle. '
                'Keep the muted natural colors and soft readable light described above.')
    out += ('\n- A viewer must understand the conflict of the story in one second, without any text. '
            'It must NOT look like a normal, polite or happy everyday moment.')
    return out


def full_image_prompt(d, rules_name=None, kind=None):
    """Prompt ảnh đầy đủ: mẫu prompt (điền theo truyện) + khớp tiêu đề/chữ thumbnail + bố cục ảnh mẫu + yêu cầu luôn có.
    rules_name: dùng bộ "yêu cầu luôn có" này thay cho bộ đang chọn (để thử nhiều bộ)."""
    kind = kind or scene_kind()
    body = scene_prompt(d, kind)
    if body:
        out = body
    else:                                                # gói cũ chưa có canh_anh → cách cũ
        out = 'Hãy tạo một bức ảnh khung ngang 16:9 theo mô tả sau, không thêm chữ:\n\n' + (d.get('image_prompt') or '')
    try:
        hook_title = selected_title(d, strip_tag=True)
    except Exception:
        hook_title = ''
    hook_lines = ' '.join(thumb_texts(d))                # toàn bộ chữ thumbnail, theo bản bạn vừa sửa
    if hook_title or hook_lines:                         # để ảnh khớp với tiêu đề và chữ thumbnail
        out += ('\n\nSTORY MATCH (for understanding only — NEVER write any of these words in the image): the photo must show '
                'exactly the moment of this Vietnamese video title, with the right place, action, objects and people. '
                f'Title: "{hook_title}". Thumbnail headline: "{hook_lines}". Show the shock of the first headline line '
                'and the clue of the last line through actions, faces and objects, not through text.')
    # bố cục học từ ảnh mẫu: chỉ dùng khi mẫu prompt chưa có vùng chữ theo bố cục thật — ảnh mẫu cũ hay để chữ
    # chỗ khác (vd nửa trái) → 2 chỉ dẫn bố cục cãi nhau, AI vẽ lệch
    if d.get('mau_anh') and not (body and '{TEXT_ZONE}' in scene_template(kind)):
        out += '\n\nComposition reference (follow this framing): ' + d['mau_anh']
    rules = image_rules(d, rules_name)
    if rules:
        out += '\n\nALWAYS-ON REALISM RULES (apply to the whole photo):\n' + rules
    return out


IMG_HISTORY_DIR = 'anh_da_ve'                               # ảnh các lần vẽ trước, để chọn lại khi lần mới chưa ưng
IMG_HISTORY_MAX = 40


def history_images(folder):
    """Ảnh của các lần vẽ trước (mới nhất trước)."""
    hd = os.path.join(folder, IMG_HISTORY_DIR)
    if not os.path.isdir(hd):
        return []
    fs = [os.path.join(hd, f) for f in os.listdir(hd) if f.lower().endswith('.png')]
    return sorted(fs, key=os.path.getmtime, reverse=True)


FLOW_SIZE = (1280, 720)                                     # ảnh nền Flow lưu đúng cỡ thumbnail YouTube


def flow_to_1280(data):
    """Ảnh Flow (bản nét nhất 4K/2K) → PNG đúng 1280×720: cắt giữa cho đúng 16:9 rồi thu nhỏ mịn,
    thu từ ảnh to nên ảnh 1280×720 nét hơn hẳn lấy bản 1K."""
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data)); im.load()
    except Exception:
        return data
    im = T._crop_169(im.convert('RGB'))
    if im.size != FLOW_SIZE:
        im = im.resize(FLOW_SIZE, Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, 'PNG')
    return buf.getvalue()


def _save_flow_variants(variants, d, folder, log):
    """Lưu các phương án ảnh nền (đã đổi về 1280×720), trả về danh sách ảnh đã đổi."""
    variants = [flow_to_1280(v) for v in variants]
    old = flow_variants(folder)
    if old:                                                 # không xóa ảnh lần trước: cất vào anh_da_ve để còn chọn lại
        hd = os.path.join(folder, IMG_HISTORY_DIR)
        os.makedirs(hd, exist_ok=True)
        stamp = time.strftime('%m%d_%H%M%S')
        for p in old:
            try:
                shutil.move(p, os.path.join(hd, f'{stamp}_{os.path.basename(p)}'))
            except Exception:
                pass
        for p in history_images(folder)[IMG_HISTORY_MAX:]:  # giữ tối đa 40 ảnh cũ
            try:
                os.remove(p)
            except Exception:
                pass
    d.pop('flow_chon', None)
    for i, v in enumerate(variants, 1):                     # Flow vẽ nhiều phương án: lưu hết để chọn
        open(os.path.join(folder, f'anh_flow_{i}.png'), 'wb').write(v)
    if len(variants) > 1:
        log(f'Flow vẽ {len(variants)} phương án: anh_flow_1.png … anh_flow_{len(variants)}.png. '
            'Tool dùng ảnh 1; muốn đổi, ở tab Ảnh · Ghép bấm "🖼 Chọn ảnh khác…".')
    return variants


def step_image(image_ai, d, folder, browser, log):
    img = os.path.join(folder, 'anh_goc.png')
    log(f"Bước 2: nhờ {image_ai} tạo ảnh (có thể mất 1–3 phút)...")
    ask = full_image_prompt(d)
    chat = f"tao_anh|{d.get('kenh', '')}"
    if image_ai == 'Flow':
        b = browser()
        data, _ = b.ask_flow(ask, chat=chat)
        data = _save_flow_variants(getattr(b, 'flow_variants', None) or [data], d, folder, log)[0]
    else:
        try:
            data, _ = browser().ask(image_ai, ask, want_image=True, chat=chat)
        except Exception as e:                               # AI đã vẽ nhưng tool không nhận ra → lấy ảnh có sẵn trên trang
            log(f'Chưa nhận được ảnh ({str(e)[:80]}). Thử lấy ảnh {image_ai} đã tạo trên Chrome...')
            data = browser().grab_existing_image(image_ai, chat)
    open(img, 'wb').write(data)
    open(os.path.join(folder, 'anh_goc_raw.png'), 'wb').write(data)        # giữ bản gốc còn logo để hoàn tác
    if image_ai == 'Flow':                                  # ảnh Flow không có logo ngôi sao Gemini
        d['anh'] = img
        save_json(d, folder)
        log('Đã tải ảnh Flow về anh_goc.png (1280×720).')
        return img
    try:
        log('Đã xóa logo Gemini trên ảnh.' if T.clean_image_file(img) else
            'Không thấy logo Gemini ở góc ảnh. Nếu vẫn thấy logo, vào tab Ảnh · Ghép bấm "Xóa logo bằng tay".')
    except Exception as e:
        log(f'Không xóa được logo: {e}')
    d['anh'] = img
    save_json(d, folder)
    log('Đã tải ảnh về anh_goc.png.')
    return img


# ---------------- ảnh ghép từ thành phần (nhân vật + bối cảnh tạo riêng trên Flow) ----------------
PARTS_DIR = 'thanh_phan'
PARTS_PROMPT = """Bạn là đạo diễn hình ảnh thumbnail YouTube cho kênh "{kenh}". Tool sẽ dùng Google Flow vẽ RIÊNG từng nhân vật và RIÊNG bối cảnh
của thumbnail, rồi đưa các ảnh đó làm ảnh tham chiếu để ghép thành thumbnail. Hãy chuẩn bị mô tả cho từng thành phần.

Tiêu đề video: "{tieu_de}"
Chữ thumbnail: "{chu}"
Hook hình ảnh đã chọn: {hook}
Cảnh thumbnail (JSON, tiếng Anh):
{canh}

Trả về JSON có đúng 2 khóa:
"nhan_vat": danh sách 1–3 nhân vật CHÍNH thấy rõ mặt trong thumbnail (người đứng xa, mờ, quay lưng thì bỏ), mỗi mục:
  {{"ten": "tên trong truyện", "vai": "vai trò ngắn, tiếng Việt",
    "mo_ta": "TIẾNG ANH, chỉ NGOẠI HÌNH cố định để vẽ ảnh nhận diện: tuổi, gốc (Vietnamese...), dáng người, khuôn mặt, nước da, tóc, râu, kính, quần áo cụ thể (màu, chất liệu, độ cũ), 1 nét riêng dễ nhận ra. KHÔNG tả hành động, nơi chốn",
    "bieu_cam": "TIẾNG ANH, nét mặt thật của người này trong khoảnh khắc hook (eyes red and wet, lips pressed...)",
    "mo_ta_vi": "bản dịch TIẾNG VIỆT dễ hiểu của mo_ta (chỉ để người dùng đọc)",
    "bieu_cam_vi": "bản dịch TIẾNG VIỆT của bieu_cam"}}
  TẤT CẢ là người lớn (từ 18 tuổi). Ngoại hình phải khớp truyện và khớp "people" trong cảnh trên.
"boi_canh": "TIẾNG ANH, 3–5 câu: nơi chốn của cảnh trên KHÔNG CÓ NGƯỜI: phòng / đường phố cụ thể, đồ đạc, vật hook và đạo cụ đặt đúng chỗ (vd mâm cơm trên ghế đẩu ở chân cầu thang), ánh sáng, giờ trong ngày, máy đặt ngang tầm mắt, đúng góc nhìn của cảnh. Khung 16:9, chừa vùng trống để đặt chữ: {vung_chu}"
"boi_canh_vi": bản dịch TIẾNG VIỆT dễ hiểu của boi_canh (chỉ để người dùng đọc)

CÁCH TRẢ LỜI (bắt buộc): trả lời ngay trong khung chat, KHÔNG tạo artifact / tệp / canvas; chỉ trả về MỘT khối mã ```json. Bên trong chỉ dùng nháy kép thẳng ("). Không viết gì trước hoặc sau khối mã.

TRUYỆN (để đối chiếu ngoại hình nhân vật):
{truyen}"""

CHAR_TPL = ("Photorealistic character reference photograph for a film production, exact 16:9 landscape. "
            "ONE single adult person only, standing in the center, front view from the knees up, looking at the camera, "
            "whole face sharp and fully visible: {mo_ta}. Facial expression: {bieu_cam}. "
            "Plain seamless light-grey studio backdrop, soft even daylight from the front, true-to-life natural skin texture and colors, "
            "real fabric folds, no makeup look, no retouching. Nothing else in the frame: no other people, no furniture, no props, "
            "no text, no watermark.")
BG_TPL = ("Photorealistic documentary location photograph, exact 16:9 landscape, camera at eye level, "
          "an EMPTY scene with absolutely NO people, no person, no figure, no silhouette: {boi_canh} "
          "True-to-life natural colors, real everyday details and wear, crisp focus everywhere. No text, no watermark.")
COMPOSE_HEAD = ("REFERENCE IMAGES ARE ATTACHED, IN THIS ORDER. Build ONE new photograph from them:\n{refs}\n"
                "- Keep every person EXACTLY as in their reference image: same face, age, hairstyle, body and clothing. "
                "Do not invent extra main characters.\n"
                "- Keep the location from the location reference: same room / street, furniture, objects and light.\n"
                "- Do NOT copy the grey studio backdrop of the character images: place each person naturally INSIDE the location, "
                "with matching light direction, shadows, scale, perspective and color, as if photographed together in one shot. "
                "Poses, actions and expressions follow the scene below, not the studio pose.\n\n")


def parts_dir(folder):
    return os.path.join(folder, PARTS_DIR)


def parts_files(d, folder):
    """{'nv': [ảnh nhân vật đã có], 'bg': ảnh bối cảnh hoặc None}."""
    tp = d.get('thanh_phan') or {}
    pd = parts_dir(folder)
    nv = [os.path.join(pd, f'nhan_vat_{i}.png') for i in range(1, len(tp.get('nhan_vat') or []) + 1)]
    bg = os.path.join(pd, 'boi_canh.png')
    return {'nv': [f for f in nv if os.path.isfile(f)], 'bg': bg if os.path.isfile(bg) else None}


def step_parts_plan(ai, d, story, ch, folder, browser, log):
    """Nhờ AI viết mô tả từng nhân vật + bối cảnh trống (để vẽ riêng trên Flow)."""
    if not isinstance(d.get('canh_anh'), dict):
        if not story:
            raise ValueError('Gói chưa có cảnh ảnh: bấm "🔎 Tìm hook ảnh từ truyện" trước.')
        log('Gói chưa có cảnh ảnh, tìm hook ảnh từ truyện trước...')
        step_hook(ai, d, story, ch, folder, browser, log)
    try:
        title = selected_title(d, strip_tag=True)
    except Exception:
        title = ''
    x1, x2, y1, y2 = text_zone(d)
    h = d.get('hook_anh')
    hook = h.get('hook_chon', '') if isinstance(h, dict) else ''
    ask = PARTS_PROMPT.format(kenh=d.get('kenh', ''), tieu_de=title, chu=' | '.join(thumb_texts(d)), hook=hook or '(chưa có)',
                              canh=json.dumps(d['canh_anh'], ensure_ascii=False, indent=1),
                              vung_chu=f'từ {x1}% đến {x2}% chiều ngang, {y1}% đến {y2}% chiều dọc',
                              truyen=short_story(story, 9000) if story else '(không có)')
    log(f'Nhờ {ai} mô tả từng nhân vật và bối cảnh để vẽ riêng...')
    os.makedirs(parts_dir(folder), exist_ok=True)
    a = ask_json(browser, ai, ask, chat=f"hook|{d.get('kenh', '')}",
                 save_to=os.path.join(parts_dir(folder), 'tra_loi_thanh_phan.txt'), log=log, need=('nhan_vat', 'boi_canh'))
    nv = [x for x in (a.get('nhan_vat') or []) if isinstance(x, dict) and x.get('mo_ta')][:3]
    if not nv or not str(a.get('boi_canh') or '').strip():
        raise ValueError('AI trả thiếu nhân vật hoặc bối cảnh. Xem thanh_phan/tra_loi_thanh_phan.txt.')
    for x in nv:                                          # nhớ bản tiếng Anh lúc có bản dịch (để báo khi tiếng Anh bị sửa)
        for k in ('mo_ta', 'bieu_cam'):
            x[k] = _flat(x.get(k, ''))
            if x.get(k + '_vi'):
                x[k + '_vi'] = _flat(x[k + '_vi']); x[k + '_vi_goc'] = x[k]
    d['thanh_phan'] = {'nhan_vat': nv, 'boi_canh': _flat(a['boi_canh'])}
    if a.get('boi_canh_vi'):
        d['thanh_phan'].update(boi_canh_vi=_flat(a['boi_canh_vi']), boi_canh_vi_goc=d['thanh_phan']['boi_canh'])
    log('Thành phần: ' + ', '.join(f"{x.get('ten', '?')} ({x.get('vai', '')})" for x in nv) + ' + bối cảnh.')
    return d


def part_prompts(d):
    """[(tên file, nhãn, prompt)] cho từng nhân vật rồi bối cảnh. Phần nào bạn đã sửa mô tả lúc "Vẽ lại phần này"
    thì dùng mô tả bạn sửa (lưu ở thanh_phan.prompt_rieng)."""
    tp = d.get('thanh_phan') or {}
    rieng = tp.get('prompt_rieng') or {}
    out = []
    for i, x in enumerate(tp.get('nhan_vat') or [], 1):
        fn = f'nhan_vat_{i}.png'
        out.append((fn, f"nhân vật {i}: {x.get('ten', '')}",
                    rieng.get(fn) or CHAR_TPL.format(mo_ta=_flat(x.get('mo_ta', '')).rstrip('. '),
                                                     bieu_cam=_flat(x.get('bieu_cam', '')).rstrip('. ') or 'natural, serious')))
    out.append(('boi_canh.png', 'bối cảnh', rieng.get('boi_canh.png') or BG_TPL.format(boi_canh=_flat(tp.get('boi_canh', '')).strip())))
    return out


def part_fields(d, fn):
    """Các ô sửa được của 1 thành phần: (dict chứa ô, [(khóa, nhãn, số dòng)]). Tiếng Việt nằm ở <khóa>_vi."""
    tp = d.setdefault('thanh_phan', {})
    if fn == 'boi_canh.png':
        return tp, [('boi_canh', 'Bối cảnh KHÔNG có người (LOCATION): nơi chốn, đồ đạc, vật hook, ánh sáng, góc máy', 9)]
    i = int(fn[len('nhan_vat_'):-4]) - 1
    return tp['nhan_vat'][i], [('mo_ta', 'Ngoại hình cố định (APPEARANCE): tuổi, gốc, dáng, mặt, da, tóc, râu, kính, quần áo', 8),
                               ('bieu_cam', 'Nét mặt (EXPRESSION) trong khoảnh khắc hook', 3)]


def save_part_fields(d, fn, en, vn=None, goc=None):
    """Lưu ô tiếng Anh (gửi Flow) + tiếng Việt (chỉ để đọc) của 1 thành phần. Bỏ prompt sửa tay cũ của phần này
    để prompt vẽ được dựng lại từ các ô."""
    src, keys = part_fields(d, fn)
    for k, _, _ in keys:
        if k in en:
            src[k] = ' '.join(str(en[k]).split())
        if vn is not None and k in vn:
            v = str(vn[k]).strip()
            if v: src[k + '_vi'] = v
            else: src.pop(k + '_vi', None)
        if goc is not None and goc.get(k) is not None:
            src[k + '_vi_goc'] = goc[k]
    (d['thanh_phan'].get('prompt_rieng') or {}).pop(fn, None)


def part_variants(folder, fn):
    """Các phương án Flow đã vẽ cho 1 thành phần: nhan_vat_1_pa1.png, nhan_vat_1_pa2.png …"""
    pd, stem = parts_dir(folder), fn[:-4]
    out, i = [], 1
    while os.path.isfile(os.path.join(pd, f'{stem}_pa{i}.png')):
        out.append(os.path.join(pd, f'{stem}_pa{i}.png')); i += 1
    return out


def use_part_variant(folder, fn, path, d=None):
    """Chọn 1 phương án làm ảnh đang dùng của thành phần (file nhan_vat_1.png / boi_canh.png)."""
    shutil.copyfile(path, os.path.join(parts_dir(folder), fn))
    if d is not None:
        d.setdefault('thanh_phan', {}).setdefault('chon', {})[fn] = os.path.basename(path)
        save_json(d, folder)


def draw_part(d, folder, browser, log, fn, prompt=None, n=None):
    """Flow vẽ (lại) RIÊNG 1 thành phần, ra nhiều phương án để chọn; phương án 1 thành ảnh đang dùng.
    prompt: mô tả bạn sửa (None = dùng mô tả hiện có). n: số phương án (mặc định theo ô số ảnh Flow)."""
    items = {f: (lb, p) for f, lb, p in part_prompts(d)}
    if fn not in items:
        raise ValueError(f'Không có thành phần {fn} trong gói này.')
    label, cur = items[fn]
    if prompt is not None and prompt.strip() and prompt.strip() != cur.strip():
        d.setdefault('thanh_phan', {}).setdefault('prompt_rieng', {})[fn] = prompt.strip()
        cur = prompt.strip()
    pd = parts_dir(folder)
    os.makedirs(pd, exist_ok=True)
    open(os.path.join(pd, fn[:-4] + '_prompt.txt'), 'w', encoding='utf-8').write(cur)
    b = browser()
    log(f'Flow vẽ {label}...')
    data, _ = b.ask_flow(cur, chat=f"tao_anh|{d.get('kenh', '')}", n=n)
    vs = getattr(b, 'flow_variants', None) or [data]
    for old in part_variants(folder, fn):                   # xóa phương án của lần vẽ trước
        try:
            os.remove(old)
        except Exception:
            pass
    for i, v in enumerate(vs, 1):
        open(os.path.join(pd, f'{fn[:-4]}_pa{i}.png'), 'wb').write(v)
    open(os.path.join(pd, fn), 'wb').write(vs[0])
    d.setdefault('thanh_phan', {}).setdefault('chon', {})[fn] = f'{fn[:-4]}_pa1.png'
    save_json(d, folder)
    log(f'Đã vẽ {label}: {len(vs)} phương án' + (' (đang dùng phương án 1; đổi trong bảng "Thành phần").' if len(vs) > 1 else '.'))
    return [os.path.join(pd, f'{fn[:-4]}_pa{i}.png') for i in range(1, len(vs) + 1)]


def compose_prompt(d):
    """Prompt ghép: chú thích ảnh tham chiếu + prompt ảnh đầy đủ như thường lệ (hook, vùng chữ, yêu cầu luôn có)."""
    nv = (d.get('thanh_phan') or {}).get('nhan_vat') or []
    refs = [f"- Image {i} = {x.get('ten', '')} ({x.get('vai', '')})." for i, x in enumerate(nv, 1)]
    refs.append(f'- Image {len(nv) + 1} = the location (background).')
    return COMPOSE_HEAD.format(refs='\n'.join(refs)) + full_image_prompt(d)


def step_image_parts(d, folder, browser, log, ai=None, story=None, ch=None, redo=False):
    """Vẽ riêng từng nhân vật + bối cảnh trên Flow (mỗi thứ 1 ảnh), rồi gắn chúng làm ảnh tham chiếu để Flow ghép
    thành ảnh thumbnail. Thành phần đã vẽ thì dùng lại (redo=True: hỏi AI và vẽ lại hết)."""
    if redo or not (d.get('thanh_phan') or {}).get('nhan_vat'):
        if not ai:
            raise ValueError('Chọn "AI viết chữ" ở tab Chạy để AI mô tả nhân vật và bối cảnh.')
        step_parts_plan(ai, d, story, ch or {}, folder, browser, log)
        save_json(d, folder)
    pd = parts_dir(folder)
    os.makedirs(pd, exist_ok=True)
    chat = f"tao_anh|{d.get('kenh', '')}"
    b = browser()
    items = part_prompts(d)
    for k, (fn, label, prompt) in enumerate(items, 1):
        path = os.path.join(pd, fn)
        open(os.path.join(pd, fn[:-4] + '_prompt.txt'), 'w', encoding='utf-8').write(prompt)
        if os.path.isfile(path) and not redo:
            log(f'Dùng lại {label} đã vẽ ({PARTS_DIR}/{fn}).')
            continue
        log(f'Bước 2.{k}:')
        draw_part(d, folder, browser, log, fn)              # vẽ nhiều phương án, lưu để chọn lại sau
    files = parts_files(d, folder)
    refs = files['nv'] + ([files['bg']] if files['bg'] else [])
    stamp = time.strftime('%H%M%S')                          # tên file lạ để tìm đúng ảnh vừa tải lên trong Flow
    up = []
    for f in refs:
        u = os.path.join(pd, '_tai_len', f'{os.path.basename(os.path.abspath(folder))[:24]}_{stamp}_{os.path.basename(f)}')
        os.makedirs(os.path.dirname(u), exist_ok=True)
        shutil.copyfile(f, u)
        up.append(u)
    prompt = compose_prompt(d)
    open(os.path.join(pd, 'ghep_prompt.txt'), 'w', encoding='utf-8').write(prompt)
    log(f'Bước 2.{len(items) + 1}: Flow ghép {len(refs)} thành phần thành ảnh thumbnail...')
    try:
        data, _ = b.ask_flow(prompt, chat=chat, refs=up)
    finally:
        for u in up:
            try:
                os.remove(u)
            except Exception:
                pass
    data = _save_flow_variants(getattr(b, 'flow_variants', None) or [data], d, folder, log)[0]
    img = os.path.join(folder, 'anh_goc.png')
    open(img, 'wb').write(data)
    open(os.path.join(folder, 'anh_goc_raw.png'), 'wb').write(data)
    d['anh'] = img
    save_json(d, folder)
    log('Đã ghép xong ảnh từ nhân vật + bối cảnh → anh_goc.png.')
    return img


# ---------------- ảnh mẫu ----------------
SAMPLE_PROMPT = """Ảnh đính kèm là một thumbnail YouTube mẫu, khung đúng 1280x720 pixel.
Hãy đo bố cục CHỮ trên ảnh và trả về DUY NHẤT một khối ```json, không giải thích, đúng các khóa sau:
{
  "ben_chu": "trai",
  "cot_chu_rong": 430,
  "lam_toi": 60,
  "nen_chu": "co",
  "dong": [
    {"cx": 220, "cy": 70, "w": 420, "h": 95, "cao_chu": 55, "mau_chu": "#FFFFFF", "mau_nen": "#1A3C8C"}
  ],
  "bo_cuc_anh": "..."
}
Ý nghĩa:
- ben_chu: cột chữ nằm bên "trai" hay "phai" của khung.
- cot_chu_rong: bề ngang cột chữ (pixel).
- lam_toi: 0-100, mức nền ảnh bị làm tối phía sau cột chữ.
- nen_chu: "co" nếu mỗi dòng có nền kiểu nét cọ / giấy xé, "khoi" nếu nền hình chữ nhật gọn, "khong" nếu chữ không có nền, chỉ có viền.
- dong: mỗi dòng chữ một mục, xếp từ trên xuống. cx, cy là tâm dòng; w, h là bề ngang, chiều cao của nền dòng (nếu không nền thì của chữ); cao_chu là chiều cao chữ IN HOA tính bằng pixel; mau_chu, mau_nen là mã màu.
- bo_cuc_anh: 1-2 câu TIẾNG ANH tả bố cục ảnh nền: nhân vật chính ở đâu trong khung, cỡ cảnh, góc máy, ánh sáng, tông màu, hậu cảnh. Không nhắc tới chữ.
Mọi tọa độ tính trên khung 1280x720."""


def _hex(s):
    s = str(s or '').strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(c * 2 for c in s)
    try:
        return [int(s[i:i + 2], 16) for i in (0, 2, 4)] if len(s) == 6 else None
    except ValueError:
        return None


def _num(v, default, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def tpl_from_ai(a, G0):
    """Đổi câu trả lời của AI về ảnh mẫu thành một mẫu bố cục cho thumb.apply_template."""
    side = 'right' if str(a.get('ben_chu', '')).strip().lower().startswith('ph') else 'left'
    bg = a.get('nen_chu') if a.get('nen_chu') in T.BG_STYLES else 'co'
    G = dict(G0 or default_G())
    G.update(col=int(_num(a.get('cot_chu_rong'), 427, 200, 900)),
             dark=int(_num(a.get('lam_toi'), 60, 0, 90) * 2.55),
             bg=bg, brush=bg == 'co', side=side)
    lines = []
    for i, x in enumerate(a.get('dong') or []):
        if not isinstance(x, dict):
            continue
        h = _num(x.get('h'), 90, 24, 400)
        cap = _num(x.get('cao_chu'), 0, 0, 300)
        l = {'cx': _num(x.get('cx'), T.col_center(G), 0, T.W), 'cy': _num(x.get('cy'), 60 + i * 95, 0, T.H),
             'w': int(_num(x.get('w'), G['col'], 80, T.W)), 'h': int(h),
             'size': int(_num(cap / 0.72 if cap else h * 0.8, 60, 20, 200)), 'pal': i % 4, 'seed': i * 7 + 3}
        fg, bc = _hex(x.get('mau_chu')), _hex(x.get('mau_nen'))
        if fg: l['fg'] = fg
        if bc: l['bgc'] = bc
        lines.append(l)
    if not lines:
        raise ValueError('AI không đọc ra dòng chữ nào trong ảnh mẫu. Xem file tra_loi_mau.txt.')
    return {'name': '(AI đọc ảnh mẫu)', 'G': G, 'lines': lines, 'anh_mo_ta': str(a.get('bo_cuc_anh') or '').strip()}


def _rgb(s):
    """'rgb(1, 2, 3)' / 'rgba(…)' / '#abc' → [r, g, b] (None nếu không đọc được)."""
    s = str(s or '').strip()
    m = re.match(r'rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)', s)
    return [int(m.group(i)) for i in (1, 2, 3)] if m else _hex(s)


def tpl_from_canva(data, G0, name='(Canva)'):
    """Đổi dữ liệu đọc từ thiết kế Canva (browser.read_canva) thành mẫu bố cục CỐ ĐỊNH cho thumb.apply_template:
    giữ đúng vị trí, cỡ chữ, màu chữ, màu nền từng dòng như trên Canva."""
    texts = sorted([t for t in data.get('texts') or [] if str(t.get('text') or '').strip()], key=lambda t: t['y'])
    if not texts:
        raise ValueError('Thiết kế Canva không có dòng chữ nào.')
    shapes = data.get('shapes') or []
    lines = []
    for i, t in enumerate(texts):
        bx, fill, rnd = t, None, False
        if t.get('own_fill'):                             # chữ có nền ngay trong khối chữ (hiệu ứng nền chữ / nút)
            bx, fill, rnd = t.get('el') or t, t['own_fill'], t.get('own_round')
        else:                                            # khối màu nhỏ nhất nằm dưới tâm dòng chữ
            cx, cy = t['x'] + t['w'] / 2, t['y'] + t['h'] / 2
            under = [s for s in shapes if s['x'] <= cx <= s['x'] + s['w'] and s['y'] <= cy <= s['y'] + s['h']
                     and s['w'] * s['h'] < 1280 * 720 * 0.5 and s['h'] < t['h'] * 3]
            if under:
                s = min(under, key=lambda s: s['w'] * s['h'])
                bx, fill, rnd = s, s['fill'], s.get('round')
        fg, bgc = _rgb(t.get('color')), _rgb(fill) if fill else None
        al = {'center': 'giua', 'right': 'phai', 'end': 'phai'}.get(str(t.get('align')), 'trai')
        l = {'cx': round(bx['x'] + bx['w'] / 2), 'cy': round(bx['y'] + bx['h'] / 2),
             'w': int(max(80, min(T.W, bx['w']))), 'h': int(max(24, min(400, bx['h']))),
             'size': int(_num(t.get('size'), 40, 12, 220)), 'align': al, 'pal': i % 4, 'seed': i * 7 + 3,
             'caps': bool(t.get('caps')), 'b': (t.get('weight') or 400) >= 600, 'i': bool(t.get('italic'))}
        if fg: l['fg'] = fg
        if bgc:
            l.update(bg='bo' if rnd else 'khoi', bgc=bgc, no_sc=True)
        else:
            l['bg'] = 'khong'
            sc = _rgb(t.get('stroke')) or ([0, 0, 0] if (fg and sum(fg) > 380) else None)   # chữ sáng không nền → viền đen cho dễ đọc
            if sc: l['sc'] = sc
            else: l['no_sc'] = True
        lines.append(l)
    # Hộp chữ Canva thường ôm sát chữ mẫu → chữ truyện dài hơn sẽ bị co nhỏ. Giãn mọi dòng ra hết bề ngang cột chữ
    # (giữ mép canh lề), dòng có nền thì nền tự ôm theo chữ.
    lo = min(l['cx'] - l['w'] / 2 for l in lines); hi = max(l['cx'] + l['w'] / 2 for l in lines)
    for l in lines:
        a, b = l['cx'] - l['w'] / 2, l['cx'] + l['w'] / 2
        if l['align'] == 'trai': b = max(b, hi)
        elif l['align'] == 'phai': a = min(a, lo)
        else: a, b = min(a, lo), max(b, hi)
        l['cx'], l['w'] = round((a + b) / 2), int(b - a)
        if l.get('bgc'): l['hug'] = True
    left = sum(l['cx'] for l in lines) / len(lines) < T.W / 2
    G = dict(G0 or default_G())
    G.update(bg='khong', brush=False, side='left' if left else 'right', co_dinh=True,
             align=lines[0]['align'], col=int(min(T.W, max(l['cx'] + l['w'] / 2 for l in lines) if left
                                                 else T.W - min(l['cx'] - l['w'] / 2 for l in lines))))
    return {'name': name, 'co_dinh': True, 'G': G, 'lines': lines, 'anh_mo_ta': ''}


def step_canva(url, folder, G0, browser, log):
    """Đọc bố cục chữ từ link thiết kế Canva → (mẫu bố cục, đường dẫn ảnh chụp thiết kế hoặc None)."""
    log('Mở thiết kế Canva để đọc bố cục chữ...')
    data, shot = browser().read_canva(url)
    json.dump(data, open(os.path.join(folder, 'canva_bo_cuc.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    img = None
    if shot:
        img = os.path.join(folder, 'anh_mau_canva.png')
        open(img, 'wb').write(shot)
    tpl = tpl_from_canva(data, G0, name=f"Canva · {re.sub(r' - Canva$', '', str(data.get('title') or '')).strip()[:40]}")
    log(f"Đã đổi {len(tpl['lines'])} dòng chữ Canva thành khuôn bố cục.")
    return tpl, img


def step_sample(ai, sample, folder, G0, browser, log):
    """Gửi ảnh mẫu cho AI đọc bố cục, trả về mẫu bố cục."""
    log(f'Nhờ {ai} đọc bố cục ảnh mẫu...')
    tmp = os.path.join(folder, 'anh_mau_1280.jpg')
    T.sample_frame(sample).save(tmp, quality=92)
    a = ask_json(browser, ai, SAMPLE_PROMPT, chat='doc_mau', save_to=os.path.join(folder, 'tra_loi_mau.txt'),
                 log=log, need=SAMPLE_KEYS, files=[tmp])
    tpl = tpl_from_ai(a, G0)
    log(f"AI đọc được {len(tpl['lines'])} dòng chữ, cột chữ bên {'phải' if tpl['G']['side'] == 'right' else 'trái'}.")
    return tpl



# ---------------- AI đề xuất khuôn thumbnail ----------------
SUGGEST_KEYS = ('phuong_an',)

SUGGEST_PROMPT = """Bạn là người thiết kế thumbnail YouTube cho kênh "{kenh}" (truyện đời thật cho {aud}).
Hãy ĐỀ XUẤT {so} KHUÔN BỐ CỤC CHỮ cho thumbnail của video này, PHONG CÁCH HOÀN TOÀN KHÁC NHAU{dot}. Khung ảnh 1280x720.
{anh}
Tiêu đề video: {tieu_de}
Chữ thumbnail hiện có (mỗi dòng 1 ý): {chu}
Nội dung truyện (tóm tắt): {tom}

Yêu cầu chung:
- Đọc được trên điện thoại: chữ IN HOA cao ít nhất 26px, dòng chính (hook) to nhất. 3–6 dòng chữ.
- Màu chữ / nền tương phản mạnh. Không che mặt nhân vật. Chừa góc dưới bên phải (x > 85%, y > 88%) vì YouTube hiện thời lượng ở đó.
- Không dùng từ giật gân sai sự thật ("CHẤN ĐỘNG", "SỐC"...). Giữ đủ dấu tiếng Việt. Được tách / gộp / rút gọn chữ hiện có nhưng giữ đúng ý truyện.
- {so} phương án phải KHÁC HẲN nhau: khác vị trí khối chữ, khác kiểu nền, khác font, khác bảng màu, khác số dòng. Không được 2 phương án chỉ khác màu.
{kieu}
- Font chỉ chọn trong danh sách: {fonts}

Trả lời NGAY TRONG KHUNG CHAT, KHÔNG tạo artifact, KHÔNG tạo tệp / canvas. Trả về DUY NHẤT một khối ```json, không giải thích ngoài JSON:
{{
  "phuong_an": [
    {{
      "kieu": 1,
      "mo_ta_kieu": "1 câu tả phong cách (vị trí khối chữ, kiểu nền, ý tưởng riêng)",
      "ten": "tên ngắn của khuôn",
      "ly_do": "1 câu: vì sao hợp truyện này",
      "ben_chu": "trai",
      "lam_toi": 55,
      "kieu_lam_toi": "cot",
      "font": "Anton",
      "goi_y_anh": "1-2 câu TIẾNG ANH: nhân vật / mặt người nên ở đâu trong ảnh để chừa chỗ cho chữ",
      "dong": [
        {{"chu": "TIN NÓNG", "x": 3, "y": 52, "rong": 30, "cao_chu": 30, "nen": "bo", "mau_chu": "#FFFFFF",
          "mau_nen": "#D7191F", "vien": "none", "in_hoa": true, "dam": false, "nghieng": false,
          "gach_chan": false, "om_chu": true, "can": "trai", "font": "", "xoay": 0}}
      ]
    }}
  ]
}}
Ý nghĩa các khóa:
- ben_chu: "trai" hoặc "phai" (bên có chữ). lam_toi: 0-100 mức làm tối ảnh sau chữ. kieu_lam_toi: "cot" (tối dần theo cột bên có chữ) hoặc "duoi" (tối dần nửa dưới).
- x: mép trái của dòng, % bề ngang khung (0-100). y: tâm dòng, % chiều cao khung (0-100). rong: bề ngang tối đa của dòng, % khung.
- cao_chu: chiều cao chữ IN HOA, pixel trên khung 1280x720.
- KHUNG AN TOÀN: mọi dòng chữ VÀ nền chữ phải nằm trọn trong vùng x từ 6% đến 94%, y từ 10% đến 90% (không sát mép khung).
- nen: "co" (nét cọ), "khoi" (khối vuông), "bo" (khối bo góc), "vien" (bo tròn viên thuốc), "khong" (không nền, chỉ chữ có viền).
- mau_chu, mau_nen, vien: mã màu #RRGGBB; vien = "none" nếu không viền chữ.
- in_hoa, dam, nghieng, gach_chan: true/false. om_chu: true nếu nền co vừa chữ (kiểu nhãn). can: "trai" | "giua" | "phai".
- font của từng dòng: để "" nếu dùng font chung của khuôn.
- xoay: độ nghiêng của dòng, từ -12 đến 12 (âm = nghiêng lên bên phải), 0 nếu thẳng. Chỉ dùng cho kiểu có chữ nghiêng."""


SUGGEST_STYLES = [
    'Cột chữ DỌC BÊN TRÁI cao gần hết khung, 4–6 dòng, nền NÉT CỌ nhiều màu xen kẽ (đỏ / đen / vàng).',
    'Cột chữ DỌC BÊN PHẢI, 3–5 dòng, nền KHỐI VUÔNG gọn, 2 màu tương phản, chữ IN HOA.',
    'TIN THỜI SỰ: khối chữ ngang ở NỬA DƯỚI bên trái: nhãn đỏ bo góc nhỏ + hook chữ vàng viền đen (không nền) + dải trắng chữ đỏ + câu trích nhỏ.',
    'DẢI NGANG TRÊN CÙNG: 1 dòng hook rộng gần hết khung ở mép trên (nền khối đậm), thêm 1 câu trích nhỏ ở góc dưới bên trái.',
    'MỘT CỤM CHỮ CỰC LỚN (2–3 từ, chữ hoa cao 90–130px) không nền, viền đen dày, + 1 dòng nhỏ giải thích phía dưới.',
    'NHÃN DÁN NGHIÊNG: 2–3 dòng nền BO TRÒN (viên thuốc), mỗi dòng xoay -6 đến -10 độ, màu nổi (vàng, đỏ, trắng).',
    'TỐI GIẢN CÂU HỎI: 1–2 dòng câu hỏi lớn, chữ trắng hoặc vàng, IN NGHIÊNG hoặc GẠCH CHÂN, không nền, nhiều khoảng trống.',
    'BỐ CỤC CHÉO: nhãn nhỏ ở góc TRÊN TRÁI + hook lớn ở GÓC DƯỚI PHẢI (tránh mặt người), hai khối cách xa nhau.',
    'TRÍCH DẪN LỜI NHÂN VẬT: câu nói trong ngoặc kép là dòng lớn nhất (nền khối trắng chữ đen hoặc đỏ), tên/nhãn người nói nhỏ phía trên, đặt cạnh mặt nhân vật nhưng không che.',
    'DẢI BẢN TIN TV (lower third): 1 dải khối đỏ đậm chạy ngang gần hết khung ở khoảng 70–82% chiều cao, chữ trắng IN HOA; một nhãn vàng nhỏ chữ đen nằm ngay trên đầu dải bên trái (vd "TIN NÓNG", "CÓ THẬT"). Chừa góc dưới phải.',
    'HAI BÊN ĐỐI LẬP: hai cụm chữ ở hai mép trái và phải khung, mỗi cụm 1–2 dòng, màu tương phản nhau (vd trái trắng/xanh, phải vàng/đỏ), nói 2 vế trái ngược của truyện (trước – sau, người này – người kia). Mặt người ở giữa.',
    'BẬC THANG: 3–4 dòng, mỗi dòng lệch dần sang phải (x tăng 4–6% mỗi dòng), cỡ chữ to dần hoặc nhỏ dần, mỗi dòng một màu nền khối khác nhau.',
    'CON SỐ GÂY SỐC: một con số / số tiền / số năm CÓ THẬT trong truyện (vd "30 NĂM", "$80.000", "3 ĐỨA CON") cực lớn (chữ hoa cao 110–150px) màu vàng hoặc đỏ viền đen, kèm 1–2 dòng nhỏ giải thích.',
    'DẤU MỘC + HOOK: một nhãn nhỏ nền đỏ bo tròn xoay -8 đến -12 độ ở góc trên (vd "CÓ THẬT", "MỚI"), cộng hook 2 dòng chữ trắng to viền đen dày, không nền, ở nửa bên kia so với mặt người.',
    'BONG BÓNG TIN NHẮN: 2–3 câu nói ngắn đặt trong nền bo tròn (viên thuốc) như tin nhắn điện thoại: bong bóng trắng chữ đen và bong bóng xanh chữ trắng, xen kẽ lệch trái / lệch phải, chữ thường, không in hoa.',
]


def bundled_fonts():
    """Các font nằm trong thư mục fonts của tool: {tên: khóa}."""
    fdir = os.path.normcase(os.path.join(HERE, 'fonts'))
    out = {}
    try:
        for name, key in T.list_fonts().items():
            if key == 'roboto' or os.path.normcase(key.split('|')[0]).startswith(fdir):
                out[name] = key
    except Exception:
        out = {T.DEFAULT_FONT: 'roboto'}
    return out


CREATIVE_RULE = """- TỰ SÁNG TẠO {n} phong cách MỚI, dựa trên chi tiết RIÊNG của truyện này: đồ vật then chốt, nơi chốn, nghề nghiệp,
  câu nói của nhân vật, con số, thời điểm, cảm xúc. Ví dụ hướng sáng tạo (không bắt buộc): chữ như nhãn hồ sơ / phiếu
  tòa án, như tờ ghi chú dán tường, như biển báo, như dòng tin nhắn, như dòng chữ tay (font viết tay), chữ xếp theo
  hình bậc / chéo / so le, một từ khóa thật lớn ghép với chữ rất nhỏ, chữ viền không nền chồng lên nền khối, đảo màu
  âm bản, bảng màu theo đồ vật trong truyện...
- Chỉ dùng được: vị trí, cỡ chữ, nền (co/khoi/bo/vien/khong), màu, font trong danh sách, in hoa/đậm/nghiêng/gạch chân,
  nền ôm chữ, xoay -12..12 độ. Không vẽ hình, không icon.
- Mỗi phương án ghi "mo_ta_kieu" (1 câu) và đặt "kieu": 0.
- KHÔNG trùng các phong cách đã có dưới đây (khác cả vị trí lẫn cách trình bày):
{avoid}"""


def suggest_image_note(has_image, has_sample):
    """Câu giải thích ảnh đính kèm cho AI đề xuất khuôn (thứ tự: ảnh nền trước, ảnh mẫu sau)."""
    out = []
    if has_image:
        out.append(('Ảnh đính kèm THỨ NHẤT' if has_sample else 'Ảnh đính kèm') + ' là ẢNH NỀN sẽ dùng cho thumbnail: '
                   'nhìn xem mặt người / chi tiết chính nằm ở đâu và đặt chữ vào chỗ trống, không che mặt.')
    else:
        out.append('Chưa có ảnh nền: đề xuất cả chỗ đặt nhân vật trong "goi_y_anh".')
    if has_sample:
        out.append(('Ảnh đính kèm THỨ HAI' if has_image else 'Ảnh đính kèm') + ' là THUMBNAIL MẪU của kênh (đã có chữ). '
                   'Mọi phương án phải DỰA THEO MẪU NÀY: học cách đặt khối chữ, số dòng, cỡ chữ to nhỏ, kiểu nền (khối màu / nét cọ / viền), '
                   'bảng màu, độ đậm, in hoa, font gần giống nhất trong danh sách font. Các phương án là biến thể của mẫu '
                   '(đổi vị trí cho hợp ảnh nền, đổi nhấn màu, đổi cách ngắt dòng...), KHÔNG chép chữ của mẫu: dùng chữ thumbnail của video này. '
                   'Nếu kiểu ở danh sách bên dưới khác hẳn mẫu thì vẫn giữ màu, font, kiểu nền của mẫu.')
    return chr(10).join(out)


def suggest_prompt(d, ch_name, ch, fonts, has_image, n=15, styles=None, creative=0, avoid=(), dot='', has_sample=False):
    """styles: danh sách kiểu cố định (số thứ tự, mô tả); creative: số khuôn AI tự sáng tạo thêm; avoid: kiểu đã có."""
    if styles is None and not creative:
        styles = list(enumerate(SUGGEST_STYLES[:n], 1))
    parts = []
    if styles:
        parts.append('- ' + ('' if not creative else f'{len(styles)} phương án đầu ') +
                     'theo ĐÚNG MỘT kiểu dưới đây, theo thứ tự, không lặp kiểu, đặt "kieu" bằng số của kiểu:\n'
                     + '\n'.join(f'  {i}. {k}' for i, k in styles))
    if creative:
        av = list(avoid) + [k for _, k in (styles or [])]
        parts.append(CREATIVE_RULE.format(n=creative, avoid='\n'.join(f'  · {a}' for a in av[-60:]) or '  (chưa có)'))
    tit = norm_titles(d)
    tom = (d.get('tom_tat') or d.get('cau_chuyen') or d.get('mo_dau') or '').strip()
    if isinstance(tom, list):
        tom = ' '.join(map(str, tom))
    chu = [l.get('text', '') for l in (d.get('bo_cuc') or {}).get('lines', []) if l.get('text')] or d.get('chu_thumbnail', [])
    return SUGGEST_PROMPT.format(
        kenh=ch_name, aud=audience(ch),
        anh=suggest_image_note(has_image, has_sample),
        tieu_de=(tit[0]['t'] if tit else ''), chu=' | '.join(chu), tom=tom[:1200] or '(không có)',
        fonts=', '.join(list(fonts)[:40]), so=n, dot=dot, kieu='\n'.join(parts))


def _font_lookup(fonts, name):
    n = str(name or '').strip().lower()
    if not n:
        return None
    for k, v in fonts.items():
        if k.lower() == n:
            return v
    for k, v in fonts.items():
        if k.lower().startswith(n) or n.startswith(k.lower().split(' (')[0]):
            return v
    return None


_CAP = 0.71                                           # chiều cao chữ IN HOA ≈ 0,71 cỡ chữ


def layout_from_suggest(opt, G0, fonts):
    """Một phương án AI đề xuất → bố cục của tool."""
    side = 'right' if str(opt.get('ben_chu', '')).lower().startswith('ph') else 'left'
    G = dict(G0 or default_G())
    G.update(side=side, dark=int(_num(opt.get('lam_toi'), 55, 0, 90) * 2.55), guides=[], guides_y=[], align='trai')
    if str(opt.get('kieu_lam_toi', '')).lower().startswith('du'):
        G['shade'] = 'duoi'
    else:
        G.pop('shade', None)
    fk = _font_lookup(fonts, opt.get('font'))
    G['font'] = fk or G.get('font') or 'roboto'
    lines = []
    for i, x in enumerate(opt.get('dong') or []):
        if not isinstance(x, dict) or not str(x.get('chu') or '').strip():
            continue
        bg = x.get('nen') if x.get('nen') in T.BG_STYLES else 'khoi'
        cap = _num(x.get('cao_chu'), 40, 18, 150)
        z = int(cap / _CAP)
        h = int(z * {'khong': 1.2, 'bo': 1.25, 'vien': 1.3, 'co': 1.45}.get(bg, 1.35) + (16 if bg in ('bo', 'vien') else 0))
        left = _num(x.get('x'), 3, 0, 95) * T.W / 100
        w = _num(x.get('rong'), 35, 8, 100) * T.W / 100
        w = min(w, T.W - 6 - left)
        l = {'text': str(x['chu']).strip(), 'cx': left + w / 2, 'cy': _num(x.get('y'), 20 + i * 15, 3, 97) * T.H / 100,
             'w': int(max(60, w)), 'h': max(24, h), 'size': max(14, z), 'bg': bg, 'pal': i % 4, 'seed': i * 7 + 3}
        fg, bc = _hex(x.get('mau_chu')), _hex(x.get('mau_nen'))
        if fg: l['fg'] = fg
        if bc: l['bgc'] = bc
        vien = str(x.get('vien') or '').strip().lower()
        sc = _hex(vien)
        if sc: l['sc'] = sc
        elif vien in ('none', 'khong', 'không', 'false', '') and bg != 'khong': l['no_sc'] = True
        for key, k2 in (('in_hoa', 'caps'), ('dam', 'b'), ('nghieng', 'i'), ('gach_chan', 'u'), ('om_chu', 'hug')):
            if x.get(key) is True or str(x.get(key)).lower() == 'true':
                l[k2] = True
        a = str(x.get('can') or 'trai').lower()
        l['align'] = 'phai' if a.startswith('ph') else ('giua' if a.startswith('gi') else 'trai')
        rot = _num(x.get('xoay'), 0, -15, 15)
        if abs(rot) >= 1: l['rot'] = round(rot, 1)
        lf = _font_lookup(fonts, x.get('font'))
        if lf and lf != G['font']: l['font'] = lf
        lines.append(l)
    if not lines:
        raise ValueError('Phương án không có dòng chữ nào.')
    lines.sort(key=lambda l: l['cy'])
    for a, b in zip(lines, lines[1:]):                    # tách các dòng chồng lên nhau
        gap = (b['cy'] - b['h'] / 2) - (a['cy'] + a['h'] / 2)
        if gap < 2 and abs(a['cx'] - b['cx']) < (a['w'] + b['w']) / 2:
            b['cy'] += 2 - gap
    sx0, sy0, sx1, sy1 = T.SAFE                           # cả khối chữ phải nằm trong khung an toàn
    top = min(l['cy'] - l['h'] / 2 for l in lines); bot = max(l['cy'] + l['h'] / 2 for l in lines)
    if bot - top > sy1 - sy0:                             # cao quá khung → thu cả khối lại
        k = (sy1 - sy0) / (bot - top)
        for l in lines:
            l['cy'] = top + (l['cy'] - top) * k; l['h'] = max(20, int(l['h'] * k)); l['size'] = max(12, int(l['size'] * k))
        bot = top + (bot - top) * k
    shift = (sy1 - bot) if bot > sy1 else (sy0 - top if top < sy0 else 0)
    for l in lines:
        l['cy'] += shift
        l['size'] = T.fit_size(l, G, start=l['size'])
        T.fit_safe(l, G)
    right = max(l['cx'] + l['w'] / 2 for l in lines); leftm = min(l['cx'] - l['w'] / 2 for l in lines)
    G['col'] = int(_num((right - 8) if side == 'left' else (T.W - 8 - leftm), 427, 260, 1100))   # cột làm tối ảnh (không phải nền chữ)
    return {'G': G, 'lines': lines}


SUGGEST_BATCH = 10                                         # mỗi lần hỏi AI tối đa 10 khuôn (trả lời dài quá AI hay cắt)


def suggest_plan(total):
    """Chia tổng số khuôn thành các đợt: trước hết 15 kiểu có sẵn, sau đó AI tự sáng tạo."""
    plan, fixed = [], list(enumerate(SUGGEST_STYLES, 1))
    left = total
    while left > 0:
        k = min(SUGGEST_BATCH, left)
        st = fixed[:k]; fixed = fixed[len(st):]
        plan.append((st, k - len(st)))
        left -= k
    return plan


def step_suggest(ai, d, ch_name, ch, folder, G0, browser, log, img=None, n=15, sample=None):
    """Nhờ AI đề xuất n khuôn (chia đợt 10). ai: tên 1 AI hoặc danh sách AI (mỗi đợt xoay vòng 1 AI).
    img: ảnh nền thumbnail. sample: ảnh THUMBNAIL MẪU bạn chọn → gửi kèm để AI làm theo phong cách chữ của mẫu."""
    ais = list(ai) if isinstance(ai, (list, tuple)) else [ai]
    fonts = bundled_fonts()
    has = bool(img and os.path.exists(img))
    files = []
    if has:
        tmp = os.path.join(folder, 'anh_nen_1280.jpg')
        T.load_photo(img).convert('RGB').save(tmp, quality=90)
        files.append(tmp)
    has_sample = False
    if sample and os.path.exists(sample):
        try:
            tmp = os.path.join(folder, 'anh_mau_1280.jpg')
            T.sample_frame(sample).save(tmp, quality=92)
            files.append(tmp)
            has_sample = True
            log('Gửi kèm ảnh thumbnail mẫu để AI đề xuất khuôn theo mẫu.')
        except Exception as e:
            log(f'Không đọc được ảnh mẫu ({str(e)[:60]}), đề xuất không kèm mẫu.')
    files = files or None
    plan = suggest_plan(n)
    out, idx, errs = [], None, []
    for b, (styles, creative) in enumerate(plan):
        who = ais[b % len(ais)]
        k = len(styles) + creative
        dot = f' (đợt {b + 1}/{len(plan)})' if len(plan) > 1 else ''
        avoid = [o.get('mo_ta_kieu') or o.get('ten') for o in out]
        log(f'Nhờ {who} đề xuất {k} khuôn{dot}{" (gửi kèm ảnh nền)" if has else ""}... (có thể mất 2–4 phút mỗi đợt)')
        try:
            a = ask_json(browser, who, suggest_prompt(d, ch_name, ch, fonts, has, k, styles=styles, creative=creative, has_sample=has_sample,
                                                      avoid=avoid, dot=dot),
                         chat=f"de_xuat|{ch_name}", save_to=os.path.join(folder, f'tra_loi_de_xuat_{b + 1}.txt'),
                         log=log, need=SUGGEST_KEYS, files=files)
            got = suggest_from_json(a, G0, log, ai=who, start=len(out))
        except Exception as e:                            # 1 đợt hỏng thì vẫn giữ các đợt khác
            errs.append(f'đợt {b + 1} ({who}): {str(e)[:80]}')
            log(f'Đợt {b + 1} không dùng được: {str(e)[:100]}')
            continue
        out += got
        mark_similar(out, log)
        idx = save_suggest_round(folder, ' + '.join(dict.fromkeys(ais)), out, idx=idx)   # lưu dần sau mỗi đợt
        log(f'Đã có {len(out)}/{n} khuôn.')
    if not out:
        raise ValueError('AI chưa đưa ra khuôn dùng được. ' + '; '.join(errs))
    return out


def suggest_from_json(a, G0, log=print, ai='', start=0):
    """JSON {"phuong_an": [...]} (AI trả về, hoặc bạn dán tay) → danh sách khuôn cho hộp chọn."""
    fonts = bundled_fonts()
    out = []
    for i, opt in enumerate(a.get('phuong_an') or []):
        if not isinstance(opt, dict):
            continue
        try:
            lay = layout_from_suggest(opt, G0, fonts)
        except Exception as e:
            log(f'Bỏ phương án {i + 1}: {e}')
            continue
        try:
            k = int(opt.get('kieu') or 0)
        except (TypeError, ValueError):
            k = 0
        out.append({'kieu': k if 1 <= k <= len(SUGGEST_STYLES) else 0, 'ai': ai,
                    'mo_ta_kieu': str(opt.get('mo_ta_kieu') or '').strip(),
                    'ten': str(opt.get('ten') or f'Phương án {i + 1}').strip(), 'ly_do': str(opt.get('ly_do') or '').strip(),
                    'goi_y_anh': str(opt.get('goi_y_anh') or '').strip(), 'layout': lay})
    if not out:
        raise ValueError('AI chưa đưa ra phương án dùng được. Xem file tra_loi_de_xuat.txt trong thư mục gói.')
    log(f'Đọc được {len(out)} khuôn: ' + ' · '.join(o['ten'] for o in out))
    return out


def mark_similar(out, log=print):
    """Đánh dấu khuôn gần giống khuôn trước đó (cùng kiểu, hoặc cùng vị trí + nền + font + cỡ)."""
    seen = {}
    for o in out:
        o.pop('giong', None)
        G, ls = o['layout']['G'], o['layout']['lines']
        sig = ('kieu', o['kieu']) if o.get('kieu') else (
            G.get('side'), G.get('font'), tuple(sorted({T.bg_style(G, l) for l in ls})), len(ls),
            round(sum(l['cy'] for l in ls) / len(ls) / 120), max(l['size'] for l in ls) // 25)
        if sig in seen:
            o['giong'] = seen[sig]
        else:
            seen[sig] = o['ten']
    dup = [o for o in out if o.get('giong')]
    if dup:
        log(f'Lưu ý: {len(dup)} khuôn khá giống khuôn khác (có dấu ⚠ trong hộp chọn).')


PASTE_KINDS = {'text': 'Viết chữ (tiêu đề, mô tả, tag, chữ thumbnail…)', 'suggest': 'Đề xuất khuôn thumbnail',
               'sample': 'Đọc bố cục ảnh mẫu'}


def detect_paste(text):
    """Đoán câu trả lời dán vào là của bước nào. Trả về (loại, dict JSON) hoặc (None, lỗi)."""
    for kind, need in (('suggest', SUGGEST_KEYS), ('text', TEXT_KEYS), ('sample', SAMPLE_KEYS)):
        try:
            dct = parse_json(text, need)
        except Exception:
            continue
        if all(k in dct for k in need):
            return kind, dct
    try:
        dct = parse_json(text, ())
        return None, 'Có JSON nhưng thiếu khóa (cần "phuong_an" cho khuôn, hoặc "tieu_de" + "chu_thumbnail" cho Viết chữ, hoặc "dong" cho ảnh mẫu). Có: ' + ', '.join(list(dct)[:8])
    except Exception as e:
        return None, f'Chưa đọc được JSON: {str(e)[:120]}'


SUGGEST_FILE = 'de_xuat_khuon.json'                      # lưu mọi lần AI đề xuất khuôn của gói này


def load_suggest_history(folder):
    """Các lần AI đã đề xuất khuôn cho gói (cũ → mới): [{thoi_gian, ai, phuong_an:[...]}]."""
    try:
        h = json.load(open(os.path.join(folder, SUGGEST_FILE), encoding='utf-8'))
        return [r for r in h.get('lan', []) if r.get('phuong_an')]
    except Exception:
        return []


def save_suggest_round(folder, ai, opts, keep=15, idx=None):
    import datetime
    rounds = load_suggest_history(folder)
    item = {'thoi_gian': datetime.datetime.now().strftime('%d/%m %H:%M'), 'ai': ai, 'phuong_an': opts}
    if idx is not None and 0 <= idx < len(rounds):
        rounds[idx] = item                                  # cùng 1 lần đề xuất nhiều đợt: cập nhật thay vì thêm mới
        json.dump({'lan': rounds}, open(os.path.join(folder, SUGGEST_FILE), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return idx
    rounds.append(item)
    rounds = rounds[-keep:]
    try:
        json.dump({'lan': rounds}, open(os.path.join(folder, SUGGEST_FILE), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception:
        pass
    return len(rounds) - 1


def _swap_lr(s):
    m = {'left': 'right', 'right': 'left', 'Left': 'Right', 'Right': 'Left', 'LEFT': 'RIGHT', 'RIGHT': 'LEFT'}
    return re.sub(r'\b(left|right|Left|Right|LEFT|RIGHT)\b', lambda x: m[x.group(1)], s or '')


def set_side(d, side):
    """Cột chữ đổi bên thì đổi luôn trái/phải trong prompt ảnh để nhân vật không bị chữ che."""
    if d.get('ben_chu', 'left') != side:
        d['image_prompt'] = _swap_lr(d.get('image_prompt', ''))
        d['ben_chu'] = side


def flow_variants(folder):
    out, i = [], 1
    while os.path.exists(os.path.join(folder, f'anh_flow_{i}.png')):
        out.append(os.path.join(folder, f'anh_flow_{i}.png')); i += 1
    return out


def use_flow_variant(path, d, folder):
    """Dùng 1 phương án ảnh Flow làm ảnh nền (không chạy xóa logo)."""
    dst = os.path.join(folder, 'anh_goc.png')
    shutil.copyfile(path, dst)
    shutil.copyfile(path, os.path.join(folder, 'anh_goc_raw.png'))
    d['anh'] = dst
    d['flow_chon'] = os.path.basename(path)
    save_json(d, folder)
    return dst


def use_image_file(src, d, folder):
    """Chép ảnh người dùng chọn vào thư mục gói để lần sau mở lại vẫn còn."""
    ext = os.path.splitext(src)[1].lower() or '.png'
    dst = os.path.join(folder, 'anh_goc' + ext)
    if os.path.abspath(src) != os.path.abspath(dst):
        shutil.copyfile(src, dst)
        b, e = os.path.splitext(dst)
        shutil.copyfile(src, b + '_raw' + e)               # bản gốc để hoàn tác xóa logo
        try:
            T.clean_image_file(dst)
        except Exception:
            pass
    d['anh'] = dst
    save_json(d, folder)
    return dst


def step_thumb(d, ch, folder, img, log=print):
    out = thumb_path(folder, ch)
    render(img, get_layout(d, ch), out)
    save_json(d, folder)
    log(f'Bước 3: đã ghép thumbnail → {out}')
    return out


def make_browser(browser_factory):
    box = {}

    def get():
        if 'b' not in box:
            box['b'] = browser_factory()
            box['b'].start()
        return box['b']

    def close():
        if 'b' in box:
            import sys
            err = sys.exc_info()[0] is not None             # đang có lỗi (gọi từ finally) → giữ tab để bạn xem
            try:
                box['b'].stop(keep_tabs=err)
            except TypeError:                                # Browser giả / bản cũ không có keep_tabs
                box['b'].stop()
    return get, close


def run(opts, log, browser_factory):
    """Chạy liền một mạch (chế độ tự động, không chờ duyệt).
    opts: story, channel, text_ai, image_ai ('Gemini'|'ChatGPT'|'Flow'|'Ảnh có sẵn'|'Bỏ qua'), image_file, do_text, do_image, do_thumb"""
    ch, story, folder = prepare(opts, log)
    jpath = os.path.join(folder, 'goi_video.json')
    browser, close = make_browser(browser_factory)
    try:
        if opts['do_text'] or not os.path.exists(jpath):
            d = step_text(opts, ch, story, folder, browser, log)
        else:
            d, _ = load_package(folder, load_channels(), opts['channel'])
            log('Dùng lại goi_video.json đã có.')
            write_package(d, opts['channel'], ch, folder)
        img = image_path(d, folder)
        if opts['do_image']:
            if opts['image_ai'] == 'Ảnh có sẵn':
                if not opts.get('image_file'):
                    raise ValueError('Bạn chưa chọn file ảnh có sẵn.')
                img = use_image_file(opts['image_file'], d, folder)
            elif opts['image_ai'] not in ('', 'Bỏ qua'):
                img = step_image(opts['image_ai'], d, folder, browser, log)
        elif opts.get('image_file'):
            img = use_image_file(opts['image_file'], d, folder)
        if opts['do_thumb']:
            if not img or not os.path.exists(img):
                raise FileNotFoundError('Chưa có ảnh để ghép thumbnail. Chọn "Ảnh có sẵn" hoặc bật bước tạo ảnh.')
            step_thumb(d, ch, folder, img, log)
        log(f'XONG. Mọi file nằm trong: {folder}')
        return folder
    finally:
        close()
