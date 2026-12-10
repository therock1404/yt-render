from pathlib import Path
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont, QFontMetricsF, QLinearGradient, QBrush, QPen

ROOT=Path(r"C:\Users\PC\Desktop\Youtube\List_channel\kênh 1\projects")
GOLD=QColor("#F4C44E"); CREAM=QColor("#FFF7E8"); NAVY=QColor("#071727")
plans={
3:dict(bg="thumbnail_repair_art.png", side="right", family="Georgia", kicker="CHA 55 TUỔI Ở MỸ", lines=[("30 NĂM XA XỨ",78,GOLD),("CHA NGỦ TRONG XE?",52,CREAM)], sub="CON TRAI XÂY NHÀ CHO NGƯỜI KHÁC", style="rule"),
4:dict(bg="thumbnail_repair_art.png", side="left", family="Segoe UI", kicker="MẤT CHỒNG KHI ĐANG MANG THAI", lines=[("MẸ GÓA",84,CREAM),("CÙNG 2 CON VƯỢT BIỂN",53,GOLD)], sub="HÀNH TRÌNH NĂM 1979", style="year"),
5:dict(bg="thumbnail_art.png", side="right", family="Georgia", kicker="TIỆM NAIL • MỸ", lines=[("35 USD",100,GOLD),("THẺ BỊ TỪ CHỐI?",50,CREAM)], sub="SAU ĐÓ CHUYỆN GÌ XẢY RA?", style="coin"),
6:dict(bg="thumbnail_art.png", side="right", family="Segoe UI", kicker="SANG ÚC THĂM CON", lines=[("NGUY CƠ",70,CREAM),("TRỤC XUẤT?",86,GOLD)], sub="CHUYẾN ĐI ĐOÀN TỤ RẼ SANG HƯỚNG NÀO?", style="legal"),
7:dict(bg="thumbnail_refresh_art.png", side="left", family="Arial", kicker="VƯỢT BIỂN • 1979", lines=[("RA ĐI",74,CREAM),("18 SỐNG SÓT?",67,GOLD)], sub="CON SỐ THEO LỜI KỂ NGUỒN", style="numbers"),
8:dict(bg="thumbnail_refresh_art.png", side="left", family="Segoe UI", kicker="CHUYỆN ANH EM", lines=[("RẠN NỨT",84,QColor("#FF4E91")),("VÌ TIỆM NAIL?",60,QColor("#5FE7D2"))], sub="MÂU THUẪN BẮT ĐẦU TỪ ĐÂU?", style="split"),
9:dict(bg="thumbnail_refresh_art.png", side="left", family="Georgia", kicker="MỘT BIẾN CỐ Ở MỸ", lines=[("CHIẾC GHẾ",72,CREAM),("CÒN TRỐNG",82,QColor("#E8B768"))], sub="AI ĐÃ RỜI ĐI MÃI MÃI?", style="home"),
10:dict(bg="thumbnail_refresh_art.png", side="right", family="Segoe UI", kicker="KÝ ỨC GIA ĐÌNH", lines=[("1975",112,GOLD),("MẸ BẦU + 4 CON",55,CREAM)], sub="CÙNG VƯỢT BIỂN", style="date"),
11:dict(bg="thumbnail_repair_art.png", side="left", family="Arial", kicker="ANH QUỐC", lines=[("CHỦ 3 TIỆM NAIL",59,CREAM),("BỊ BẮT?",87,QColor("#FFE34D"))], sub="BIẾN CỐ NÀO ĐÃ XẢY RA?", style="arrest")
}

def fit_font(family,text,maxw,size,bold=True):
    while size>20:
        f=QFont(family); f.setPixelSize(size); f.setBold(bold); f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias|QFont.StyleStrategy.PreferQuality)
        if QFontMetricsF(f).horizontalAdvance(text)<=maxw: return f
        size-=1
    f=QFont("Segoe UI"); f.setPixelSize(20); f.setBold(bold); return f

def text(p,text,x,baseline,maxw,size,family,color,outline=5):
    f=fit_font(family,text,maxw,size)
    p.setFont(f)
    p.setPen(QPen(QColor(0,0,0,220),outline,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    p.drawText(x+2,baseline+3,text)
    p.setPen(color); p.drawText(x,baseline,text)

def panel(p,side):
    if side=="right":
        g=QLinearGradient(635,0,1280,0)
        g.setColorAt(0,QColor(5,15,27,0));g.setColorAt(.19,QColor(5,15,27,185));g.setColorAt(1,QColor(5,15,27,248))
        p.fillRect(QRectF(610,0,670,720),QBrush(g)); return (690,530)
    g=QLinearGradient(0,0,690,0)
    g.setColorAt(0,QColor(5,15,27,245));g.setColorAt(.72,QColor(5,15,27,200));g.setColorAt(1,QColor(5,15,27,0))
    p.fillRect(QRectF(0,0,710,720),QBrush(g));return (60,570)

def compose(n,plan):
    bg=ROOT/f"Video{n:02d}"/"working"/plan["bg"]
    out=ROOT/f"Video{n:02d}"/"deliverables"/f"NhaMinhHaiNoi_Video{n:02d}_thumbnail_v2.png"
    backup=ROOT/f"Video{n:02d}"/"working"/f"NhaMinhHaiNoi_Video{n:02d}_thumbnail_v2_before_reference_refresh.png"
    if out.exists() and not backup.exists(): backup.write_bytes(out.read_bytes())
    src=QImage(str(bg))
    if src.isNull(): raise RuntimeError(f"Cannot read {bg}")
    scaled=src.scaled(QSize(1280,720),Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
    img=scaled.copy(max(0,(scaled.width()-1280)//2),max(0,(scaled.height()-720)//2),1280,720).convertToFormat(QImage.Format.Format_ARGB32)
    p=QPainter(img);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setRenderHint(QPainter.RenderHint.TextAntialiasing);p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    x,w=panel(p,plan["side"])
    sty=plan["style"]
    if sty=="rule":
        p.fillRect(QRectF(x,154,w,4),GOLD)
        ky,base,gap,sy=222,342,104,558
    elif sty=="year":
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor("#B5292F"));p.drawRoundedRect(QRectF(x,128,218,70),12,12)
        f=QFont("Segoe UI");f.setPixelSize(48);f.setBold(True);p.setFont(f);p.setPen(CREAM);p.drawText(QRectF(x,128,218,70),Qt.AlignmentFlag.AlignCenter,"1979")
        ky,base,gap,sy=255,368,110,592
    elif sty=="coin":
        p.fillRect(QRectF(x,154,150,8),QColor("#B73544"))
        p.fillRect(QRectF(x,122,w,4),GOLD);ky,base,gap,sy=186,320,120,566
    elif sty=="legal":
        p.fillRect(QRectF(x-26,126,8,460),QColor("#C94842"));ky,base,gap,sy=202,346,124,598
    elif sty=="numbers":
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor("#CF9E36"));p.drawRoundedRect(QRectF(x,145,365,86),8,8)
        f=QFont("Arial");f.setPixelSize(30);f.setBold(True);p.setFont(f);p.setPen(NAVY);p.drawText(QRectF(x+18,145,340,86),Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft,"82 NGƯỜI")
        ky,base,gap,sy=252,360,112,610
    elif sty=="split":
        p.fillRect(QRectF(x,139,w,12),QColor("#5FE7D2"));ky,base,gap,sy=210,354,112,600
    elif sty=="home":
        p.setPen(QPen(QColor("#E8B768"),3));p.setBrush(QColor(16,24,28,150));p.drawRoundedRect(QRectF(x,128,w,66),8,8)
        ky,base,gap,sy=170,310,112,592
    elif sty=="date":
        p.fillRect(QRectF(x-28,250,5,300),QColor("#A63538"));ky,base,gap,sy=245,365,124,590
    else:
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor("#B2222D"));p.drawRoundedRect(QRectF(x,128,240,62),10,10)
        ky,base,gap,sy=170,314,112,594
    kicker=plan["kicker"]
    kf=fit_font("Segoe UI",kicker,w-12,29)
    p.setFont(kf);p.setPen(GOLD if sty not in ("year","numbers","arrest") else CREAM)
    p.drawText(QRectF(x,ky-30,w-8,44),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,kicker)
    for idx,(line,size,color) in enumerate(plan["lines"]):
        text(p,line,x,base+idx*gap,w-12,size,plan["family"],color,6)
    sf=fit_font("Segoe UI",plan["sub"],w-12,26)
    p.setFont(sf)
    if sty=="numbers":
        p.setPen(QColor("#FFE7A7"))
    else: p.setPen(CREAM)
    p.drawText(QRectF(x,sy,w-10,58),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,plan["sub"])
    p.end()
    if not img.save(str(out),"PNG"): raise RuntimeError(f"Cannot save {out}")
    print(f"UPDATED {out}")

app=QGuiApplication([])
for n,plan in plans.items(): compose(n,plan)
del app





