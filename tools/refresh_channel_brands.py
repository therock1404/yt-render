import json
import shutil
import textwrap
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ROOT = Path(r"C:\Users\PC\Desktop\Youtube")
LIST = ROOT / "List_channel"
REGISTRY = json.loads((LIST / "channel-registry.json").read_text(encoding="utf-8"))
FONT_REG = Path(r"C:\Windows\Fonts\arial.ttf")
FONT_BOLD = Path(r"C:\Windows\Fonts\arialbd.ttf")

# Each channel has its own photographic subject, visual mark, and hook.
ASSETS = {
    2: {"photo": 41080760, "page": "https://www.pexels.com/photo/rustic-workshop-scene-with-mechanics-at-work-41080760/", "creator": "Henry Suwardi", "hook": "MỘT NGHỀ\nBA THẾ HỆ", "tagline": "Chuyện nghề, chuyện đời", "mark": "tools"},
    3: {"photo": 40505091, "page": "https://www.pexels.com/photo/elderly-vietnamese-woman-in-traditional-setting-40505091/", "creator": "Felix Schickel", "hook": "BÀ MUỐN\nSỐNG TỰ CHỦ", "tagline": "Lắng nghe năm tháng xa nhà", "mark": "sunchair"},
    4: {"photo": 30174321, "page": "https://www.pexels.com/photo/traditional-vietnamese-house-with-woman-in-doorway-30174321/", "creator": "Quang Nguyen Vinh", "hook": "TRỞ VỀ SAU\nBA MƯƠI NĂM", "tagline": "Đi xa để hiểu nơi mình thuộc về", "mark": "door"},
    5: {"photo": 4792285, "page": "https://www.pexels.com/photo/person-choosing-document-in-folder-4792285/", "creator": "Anete Lusina", "hook": "CÁO BUỘC\nCHƯA PHẢI PHÁN QUYẾT", "tagline": "Theo dấu hồ sơ, tôn trọng sự thật", "mark": "casefile"},
    6: {"photo": 11077597, "page": "https://www.pexels.com/photo/old-book-and-drawings-on-table-11077597/", "creator": "Mathias Reding", "hook": "KÝ ỨC CẦN\nĐƯỢC ĐỐI CHIẾU", "tagline": "Lịch sử qua tư liệu và con người", "mark": "book"},
    7: {"photo": 30234701, "page": "https://www.pexels.com/photo/serene-da-nang-sunset-over-vietnamese-waters-30234701/", "creator": "Nghĩa Văn", "hook": "MỘT CHUYẾN ĐI\nHAI BỜ KÝ ỨC", "tagline": "Ký ức được kể, phẩm giá được gìn giữ", "mark": "boat", "cross_channel_similarity_note": "Use a distinct Pexels asset/source from kênh 1; the hook is a broad metaphor, not a claim about a real person."},
    8: {"photo": 34930151, "page": "https://www.pexels.com/photo/professional-manicure-service-at-salon-34930151/", "creator": "José Antonio Otegui Auzmendi", "hook": "KỸ NĂNG TRƯỚC\nTỐC ĐỘ SAU", "tagline": "Từ đôi tay đến sinh kế", "mark": "nail"},
    9: {"photo": 21370585, "page": "https://www.pexels.com/photo/vintage-handwritten-letter-and-pictures-in-basket-21370585/", "creator": "Rosa Stone", "hook": "BỨC THƯ KHÔNG GỬI\nSUỐT HAI MƯƠI NĂM", "tagline": "Ký ức nối những cuộc gặp", "mark": "letter"},
    10: {"photo": 4922356, "page": "https://www.pexels.com/photo/person-holding-an-opened-passport-4922356/", "creator": "Ekaterina Belinskaya", "hook": "ĐỌC NGÀY CẬP NHẬT\nTRƯỚC KHI TIN", "tagline": "Hiểu hồ sơ, biết nguồn tin", "mark": "passport"},
}


def font(size, bold=False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), size)


def rgb(hex_color):
    return tuple(int(hex_color[i:i+2], 16) for i in (1, 3, 5))


def icon_svg(kind, accent, cream):
    s = f'stroke="{accent}" stroke-width="24" stroke-linecap="round" stroke-linejoin="round"'
    f = f'fill="{cream}"'
    templates = {
        "homebridge": f'<path d="M145 430L300 285L455 430V575H145Z" fill="none" {s}/><path d="M345 430L500 285L655 430V575H345Z" fill="none" {s}/><path d="M270 570C320 510 390 510 445 570" fill="none" {s}/><path d="M270 620H530" {s}/>',
        "tools": f'<path d="M250 245a100 100 0 0 0 125 125L535 530l-70 70-160-160a100 100 0 0 1-125-125l67 67 65-65Z" {f} {s}/><circle cx="560" cy="280" r="112" fill="none" {s}/><path d="M560 200V360M480 280H640" {s}/>',
        "sunchair": f'<path d="M190 440a210 210 0 0 1 420 0" fill="none" {s}/><circle cx="400" cy="330" r="70" fill="none" {s}/><path d="M280 475V590H525V475M280 535H525M345 590L315 650M465 590L495 650" fill="none" {s}/>',
        "door": f'<path d="M250 620V260L500 190V620" fill="none" {s}/><circle cx="455" cy="410" r="10" fill="{accent}"/><path d="M500 620C565 560 605 500 650 400" fill="none" {s}/><path d="M555 620H665M620 480L650 400L690 460" fill="none" {s}/>',
        "casefile": f'<path d="M190 230H390L435 280H610V615H190Z" fill="none" {s}/><path d="M270 355H520M270 415H455" fill="none" {s}/><circle cx="515" cy="500" r="82" fill="none" {s}/><path d="M575 560L655 635" {s}/>',
        "book": f'<path d="M150 275Q290 220 400 300V615Q290 535 150 575Z" fill="none" {s}/><path d="M650 275Q510 220 400 300V615Q510 535 650 575Z" fill="none" {s}/><path d="M400 300V615M260 350V460M540 350V460" fill="none" {s}/><circle cx="400" cy="190" r="34" fill="{accent}"/>',
        "boat": f'<path d="M180 480H620L555 585H260Z" fill="none" {s}/><path d="M395 250V475M395 270L555 445H395Z" fill="{cream}" {s}/><path d="M160 635Q225 605 290 635T420 635T550 635T680 635" fill="none" {s}/><path d="M620 215L640 255L680 275L640 295L620 335L600 295L560 275L600 255Z" fill="{accent}"/>',
        "nail": f'<path d="M270 585V330Q270 220 400 220T530 330V585Z" fill="none" {s}/><path d="M320 390Q400 330 480 390" fill="none" {s}/><path d="M600 260L655 315L490 480L435 425Z" fill="none" {s}/><path d="M425 435L480 490" {s}/>',
        "letter": f'<rect x="180" y="260" width="440" height="330" rx="24" fill="none" {s}/><path d="M200 285L400 445L600 285" fill="none" {s}/><circle cx="245" cy="615" r="54" fill="{cream}" {s}/><circle cx="555" cy="615" r="54" fill="{cream}" {s}/><path d="M300 615H500" {s}/>',
        "passport": f'<rect x="210" y="190" width="380" height="470" rx="34" fill="none" {s}/><path d="M400 205V640M280 300H355M280 360H355" fill="none" {s}/><circle cx="495" cy="405" r="72" fill="none" {s}/><path d="M495 352V458M442 405H548" {s}/><path d="M335 540H470" {s}/>',
    }
    return templates[kind]


def write_brand_svgs(channel, cfg, brand_dir):
    bg, accent = channel["color"], channel["accent"]
    cream = "#FFF8EE"
    mark = cfg["mark"]
    if channel["slot"] == 1:
        mark = "homebridge"
    icon = icon_svg(mark, accent, cream)
    logo = f'''<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 800 800">
<rect width="800" height="800" rx="190" fill="{bg}"/><circle cx="400" cy="390" r="300" fill="none" stroke="{accent}" stroke-width="8" opacity=".28"/>{icon}</svg>'''
    (brand_dir / "logo.svg").write_text(logo, encoding="utf-8")
    lockup = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="500" viewBox="0 0 1500 500">
<rect width="1500" height="500" rx="34" fill="{bg}"/><circle cx="250" cy="250" r="184" fill="none" stroke="{accent}" stroke-width="7" opacity=".4"/><g transform="translate(70 70) scale(0.45)">{icon}</g>
<text x="500" y="245" fill="{cream}" font-family="Arial,sans-serif" font-size="70" font-weight="700">{channel['name']}</text><text x="505" y="320" fill="{accent}" font-family="Arial,sans-serif" font-size="32">{cfg['tagline']}</text></svg>'''
    # Use the square mark for avatars; retain the lockup for brand docs and end cards.
    (brand_dir / "logo-lockup.svg").write_text(lockup, encoding="utf-8")
    template = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
<rect width="1280" height="720" fill="{bg}"/><path d="M0 0H1280V720H0Z" fill="{accent}" opacity=".12"/><path d="M0 620Q420 510 840 620T1280 590" fill="none" stroke="{accent}" stroke-width="5"/>
<rect x="46" y="54" width="760" height="610" rx="34" fill="#111820" opacity=".83"/><text x="90" y="145" fill="{accent}" font-family="Arial,sans-serif" font-size="32" font-weight="700">{channel['name']}</text>
<text x="90" y="340" fill="#fff8ee" font-family="Arial,sans-serif" font-size="70" font-weight="700">HOOK CỦA TẬP</text><text x="90" y="430" fill="#fff8ee" font-family="Arial,sans-serif" font-size="42">Ảnh thật có bản quyền, không giả làm nhân vật</text><text x="90" y="615" fill="#fff8ee" font-family="Arial,sans-serif" font-size="24">ẢNH MINH HỌA • THAY BẰNG HOOK CHÍNH XÁC</text></svg>'''
    (brand_dir / "thumbnail_template.svg").write_text(template, encoding="utf-8")
    banner_guide = f'''<svg xmlns="http://www.w3.org/2000/svg" width="2560" height="1440" viewBox="0 0 2560 1440"><rect width="2560" height="1440" fill="{bg}"/><text x="1280" y="1280" text-anchor="middle" fill="{cream}" font-family="Arial,sans-serif" font-size="30">Ảnh bìa raster: banner.png — vùng an toàn nằm giữa khung</text></svg>'''
    (brand_dir / "banner.svg").write_text(banner_guide, encoding="utf-8")


def photo_for(slot, cfg, brand_dir):
    media = brand_dir / "media"
    media.mkdir(parents=True, exist_ok=True)
    target = media / f"pexels_{cfg['photo']}.jpg"
    expected = f"pexels_{cfg['photo']}.jpg"
    target = media / expected
    if not target.exists():
        url = f"https://images.pexels.com/photos/{cfg['photo']}/pexels-photo-{cfg['photo']}.jpeg?auto=compress&cs=tinysrgb&w=2400"
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=60) as response, target.open("wb") as out:
            shutil.copyfileobj(response, out)
    return target


def photo_card(source, channel, cfg, out_path, size, is_thumbnail=False):
    width, height = size
    photo = Image.open(source).convert("RGB")
    base = ImageOps.fit(photo, size, method=Image.Resampling.LANCZOS, centering=(0.65, 0.48))
    base = ImageEnhance.Color(base).enhance(0.90)
    base = ImageEnhance.Contrast(base).enhance(1.06)
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    from PIL import ImageFilter
    dark = (9, 18, 28)
    accent = rgb(channel["accent"])
    # Draw horizontal gradients once and stretch vertically; avoids millions of Python pixel writes.
    grad = Image.new("RGBA", (width, 1))
    line = grad.load()
    for x in range(width):
        t = x / max(1, width - 1)
        if t > .74:
            a = int(40 * (t - .74) / .26)
            line[x, 0] = (*accent, max(0, a))
        else:
            line[x, 0] = (*dark, int(205 * max(0, 1 - t / .79)))
    overlay = grad.resize(size)
    base = Image.alpha_composite(base.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(base)
    if is_thumbnail:
        title_font = font(32, True)
        hook_font = font(70, True)
        # Deep shadow and accent rule make the title readable at mobile size.
        draw.rounded_rectangle((72, 60, 520, 120), radius=18, fill=(*rgb(channel["color"]), 242), outline=(*accent, 255), width=2)
        draw.text((96, 70), channel["name"], font=title_font, fill=(*accent, 255))
        draw.rounded_rectangle((74, 178, 91, 515), radius=8, fill=(*accent, 255))
        lines = cfg["hook"].splitlines()
        y = 190
        for line in lines[:2]:
            draw.text((122, y + 4), line, font=hook_font, fill=(0, 0, 0, 220), stroke_width=4, stroke_fill=(0, 0, 0, 210))
            draw.text((116, y), line, font=hook_font, fill=(255, 249, 239, 255), stroke_width=1, stroke_fill=(20, 25, 32, 230))
            y += 94
        draw.rounded_rectangle((76, height - 94, 372, height - 43), radius=16, fill=(12, 20, 29, 210))
        draw.text((96, height - 82), "ẢNH MINH HỌA", font=font(22, True), fill=(255, 249, 239, 255))
        draw.ellipse((width - 123, height - 123, width - 56, height - 56), fill=(*accent, 255), outline=(255, 255, 255, 220), width=3)
        draw.text((width - 89, height - 90), str(channel["slot"]), font=font(27, True), fill=rgb(channel["color"]), anchor="mm")
    else:
        # YouTube's centered safe area is kept clear of crop-prone edges.
        draw.rounded_rectangle((430, 510, 2130, 930), radius=35, fill=(8, 16, 25, 130), outline=(*accent, 115), width=3)
        draw.text((1280, 606), channel["name"], font=font(88, True), fill=(255, 249, 239, 255), anchor="mm", stroke_width=2, stroke_fill=(5, 12, 20, 230))
        draw.rounded_rectangle((790, 704, 1770, 714), radius=5, fill=(*accent, 255))
        draw.text((1280, 787), cfg["tagline"], font=font(42), fill=(255, 249, 239, 255), anchor="mm", stroke_width=1, stroke_fill=(5, 12, 20, 220))
        draw.text((1280, 860), "KỂ CHUYỆN • TƯ LIỆU • GÓC NHÌN", font=font(24, True), fill=(*accent, 255), anchor="mm")
    base.convert("RGB").save(out_path, quality=94)


def main():
    today = date(2026, 12, 2).isoformat()
    for channel in REGISTRY["channels"]:
        slot = channel["slot"]
        brand_dir = Path(channel["folder_path"]) / "brand"
        brand_dir.mkdir(parents=True, exist_ok=True)
        archive = brand_dir / "archive-template-v1"
        archive.mkdir(exist_ok=True)
        for name in ("logo.svg", "banner.svg", "thumbnail_template.svg"):
            src = brand_dir / name
            dst = archive / name
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)
        cfg = ASSETS.get(slot)
        if cfg:
            photo = photo_for(slot, cfg, brand_dir)
        else:
            # Extract a clean frame from the channel's own river footage; avoid text-baked thumbnails.
            photo = brand_dir / "media" / "k1_river_still.jpg"
            if not photo.exists():
                photo.parent.mkdir(parents=True, exist_ok=True)
                import cv2
                source = Path(channel["folder_path"]) / "projects" / "Video01" / "footage" / "background_pexels" / "vietnam_river_sunset.mp4"
                cap = cv2.VideoCapture(str(source))
                cap.set(cv2.CAP_PROP_POS_MSEC, 8000)
                ok, frame = cap.read()
                cap.release()
                if not ok:
                    raise RuntimeError(f"Could not read clean frame from {source}")
                import numpy as np
                Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).save(photo, quality=95)
            cfg = {"mark": "homebridge", "tagline": "Tình nhà nối hai nơi", "hook": "15 NĂM LÀM DÂU\nBÀ CHỌN RỜI ĐI", "page": "channel-owned river footage", "creator": "channel project footage", "photo": "existing"}
        write_brand_svgs(channel, cfg, brand_dir)
        banner = brand_dir / "banner.png"
        photo_card(photo, channel, cfg, banner, (2560, 1440), is_thumbnail=False)
        project = Path(channel["folder_path"]) / "projects" / "Video01" / "deliverables"
        thumbnail = project / ("NhaMinhHaiNoi_Video01_thumbnail_v2.png" if slot == 1 else f"Kenh{slot}_Video01_thumbnail_v2.png")
        if slot == 1:
            # Keep the already successful episode headline; use a cleaner photo-first layout.
            cfg["hook"] = "15 NĂM LÀM DÂU\nBÀ CHỌN RỜI ĐI"
        photo_card(photo, channel, cfg, thumbnail, (1280, 720), is_thumbnail=True)
        if slot == 1:
            source_line = "- Kênh 1: khung hình sạch trích từ footage sông Pexels đã có của chính kênh; không dùng cho kênh khác."
        else:
            source_line = f"- Ảnh: {cfg['creator']} via Pexels — {cfg['page']} — tải {today}; dùng theo Pexels License."
        note = cfg.get("cross_channel_similarity_note", "")
        extra = f"\n- Editorial note: {note}" if note else ""
        source_text = f"# Visual source log\n\nAccess date: {today}\n\n{source_line}\n- Official license terms checked: https://www.pexels.com/license/\n- Use: one channel only; edited into branded thumbnail/banner. Stock people are illustrative and do not depict story subjects.\n- Do not use these assets as channel trademarks or imply model endorsement.{extra}\n"
        (brand_dir / "SOURCES.md").write_text(source_text, encoding="utf-8")
        readme = f"# Brand assets — {channel['name']}\n\n- Avatar/logo: `logo.svg` (channel-specific mark)\n- Wordmark: `logo-lockup.svg`\n- Channel banner: `banner.png` (2560 × 1440; text stays in the centered safe area)\n- Thumbnail guide: `thumbnail_template.svg`\n- Video01 thumbnail: `{thumbnail.name}`\n- Unique visual source for this channel is documented in `SOURCES.md`.\n- Do not present stock models as real story participants.\n"
        (brand_dir / "README.md").write_text(readme, encoding="utf-8")
        print(f"kênh {slot}: brand and thumbnail refreshed")


if __name__ == "__main__":
    main()
