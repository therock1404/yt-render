from pathlib import Path
from tempfile import gettempdir
from PySide6.QtCore import Qt,QSize,QRectF
from PySide6.QtGui import QGuiApplication,QImage,QPainter,QColor,QFont
root=Path(r"C:\Users\PC\Desktop\Youtube\List_channel\kênh 1\projects")
out=Path(gettempdir())/"youtube-thumbnail-contact-videos03-11-reference.jpg"
app=QGuiApplication([])
img=QImage(1440,870,QImage.Format.Format_RGB32);img.fill(QColor("#0A1420"))
p=QPainter(img);p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform);p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
for j,n in enumerate(range(3,12)):
    col=j%3;row=j//3;x=col*480;y=row*290
    path=root/f"Video{n:02d}"/"deliverables"/f"NhaMinhHaiNoi_Video{n:02d}_thumbnail_v2.png"
    thumb=QImage(str(path)).scaled(QSize(460,259),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
    p.drawImage(x+10,y+8,thumb)
    f=QFont("Segoe UI");f.setPixelSize(21);f.setBold(True);p.setFont(f);p.setPen(QColor("#F4C44E"))
    p.drawText(QRectF(x+10,y+270,460,24),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,f"VIDEO {n:02d}")
p.end();img.save(str(out),"JPG",92);del app
print(out)

