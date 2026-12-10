from pathlib import Path
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont, QFontMetricsF, QLinearGradient, QBrush, QPen
import json

ROOT = Path(r"C:\Users\PC\Desktop\Youtube\List_channel\kênh 1\projects")
app = QGuiApplication([])
items = [
    {
        "n":3, "bg":"Video03/working/thumbnail_repair_art.png",
        "kicker":"CÂU CHUYỆN Ở MỸ",
        "lines":["30 NĂM","XA XỨ"],
        "sub":"CHA CON CÁCH XA",
        "side":"right", "font":"Georgia", "sizes":[84,104], "subsize":27
    },
    {
        "n":4, "bg":"Video04/working/thumbnail_repair_art.png",
        "kicker":"HÀNH TRÌNH NĂM 1979",
        "lines":["MẸ CON","VƯỢT BIỂN"],
        "sub":"MỘT LẦN RA ĐI, MỘT ĐỜI NHỚ",
        "side":"left", "font":"Segoe UI", "sizes":[82,72], "subsize":24
    },
    {
        "n":5, "bg":"Video05/working/thumbnail_art.png",
        "kicker":"MỘT CA LÀM Ở TIỆM NAIL",
        "lines":["35 USD","THẺ BỊ TỪ CHỐI?"],
        "sub":"CHUYỆN GÌ ĐÃ THAY ĐỔI?",
        "side":"right", "font":"Segoe UI", "sizes":[91,48], "subsize":27
    },
    {
        "n":11, "bg":"Video11/working/thumbnail_repair_art.png",
        "kicker":"NGƯỜI VIỆT Ở ANH",
        "lines":["3 TIỆM NAIL","MỘT BIẾN CỐ"],
        "sub":"MỘT QUYẾT ĐỊNH KHÓ LƯỜNG",
        "side":"left", "font":"Georgia", "sizes":[68,61], "subsize":24
    }
]

def fit_font(family, text, target_width, initial, bold=True):
    size = initial
    while size > 18:
        f = QFont(family)
        f.setPixelSize(size)
        f.setBold(bold)
        f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
        if QFontMetricsF(f).horizontalAdvance(text) <= target_width:
            return f
        size -= 1
    f = QFont(family); f.setPixelSize(18); f.setBold(bold)
    return f

def draw_line(p, text, x, baseline, maxw, size, family, color):
    f = fit_font(family, text, maxw, size)
    p.setFont(f)
    p.setPen(QPen(QColor(0,0,0,190), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawText(x+2, baseline+3, text)
    p.setPen(color)
    p.drawText(x, baseline, text)

for it in items:
    bg = ROOT / it["bg"]
    out = ROOT / f'Video{it["n"]:02d}' / "deliverables" / f'NhaMinhHaiNoi_Video{it["n"]:02d}_thumbnail_v2.png'
    original = out.with_name(out.stem + "_before_fix.png")
    if out.exists() and not original.exists():
        original.write_bytes(out.read_bytes())
    src = QImage(str(bg))
    if src.isNull():
        raise RuntimeError(f"Unreadable background: {bg}")
    target = QSize(1280,720)
    scaled = src.scaled(target, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    image = scaled.copy(max(0,(scaled.width()-1280)//2), max(0,(scaled.height()-720)//2), 1280,720).convertToFormat(QImage.Format.Format_ARGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    side = it["side"]
    if side == "right":
        grad = QLinearGradient(650,0,1280,0)
        grad.setColorAt(0,QColor(6,17,28,0)); grad.setColorAt(.18,QColor(6,17,28,165)); grad.setColorAt(1,QColor(6,17,28,242))
        p.fillRect(QRectF(620,0,660,720),QBrush(grad))
        x,w = 710,510
    else:
        grad = QLinearGradient(0,0,670,0)
        grad.setColorAt(0,QColor(6,17,28,238)); grad.setColorAt(.78,QColor(6,17,28,185)); grad.setColorAt(1,QColor(6,17,28,0))
        p.fillRect(QRectF(0,0,710,720),QBrush(grad))
        x,w = 64,580

    # Episode-specific composition and accent treatment.
    gold = QColor("#F0C66E")
    cream = QColor("#FFF8EA")
    if it["n"] == 3:
        p.fillRect(QRectF(x,157,w,3),QColor(240,198,110,210))
        kicker_y, title_y, gap, sub_y = 218, 344, 116, 548
    elif it["n"] == 4:
        kicker_y, title_y, gap, sub_y = 220, 345, 112, 570
        p.setPen(QPen(gold,4)); p.drawLine(x,270,x+140,270)
    elif it["n"] == 5:
        p.setPen(QPen(gold,4)); p.drawLine(x,165,x+110,165)
        kicker_y, title_y, gap, sub_y = 200, 306, 112, 535
    else:
        p.setPen(QPen(gold,3)); p.setBrush(QColor(6,17,28,185)); p.drawRoundedRect(QRectF(x,130,390,56),14,14)
        kicker_y, title_y, gap, sub_y = 171, 298, 112, 535

    # Kicker badge: fit to the episode text safe area.
    kicker = it["kicker"]
    kfont = fit_font("Segoe UI", kicker, w-18, 28)
    p.setFont(kfont); p.setPen(gold if it["n"] != 5 else cream)
    p.drawText(QRectF(x,kicker_y-32,w,42), Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter, kicker)

    for idx, line in enumerate(it["lines"]):
        draw_line(p,line,x,title_y+idx*gap,w-10,it["sizes"][idx],it["font"],cream if not (it["n"]==5 and idx==0) else gold)
    # Supporting hook sits within a bounded width and may shrink to fit.
    sf=fit_font("Segoe UI",it["sub"],w-8,it["subsize"],True)
    p.setFont(sf); p.setPen(QColor("#FFF4D8"))
    p.drawText(QRectF(x,sub_y,w-8,58),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,it["sub"])
    p.end()
    if not image.save(str(out),"PNG"):
        raise RuntimeError(f"Could not save {out}")
    print(f"created {out}")
del app


