"""Create the two missing episode packages using the operator's editorial choices."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import subprocess
from pathlib import Path
from PySide6.QtGui import QGuiApplication,QImage,QPainter,QColor,QFont,QFontDatabase,QFontMetrics
from PySide6.QtCore import QRect,Qt
from media import TOOL,HIDDEN,read,write
from complete_batch238 import context
from channel_stock import root_for

app=QGuiApplication([])
fonts={}
for name,file in [('sans','tahomabd.ttf'),('serif','timesbd.ttf')]:
    ident=QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+file)
    assert ident>=0,file
    fonts[name]=QFontDatabase.applicationFontFamilies(ident)[0]

def cover(p,im,rect):
    ratio=max(rect.width()/im.width(),rect.height()/im.height())
    width,height=round(rect.width()/ratio),round(rect.height()/ratio)
    p.drawImage(rect,im,QRect((im.width()-width)//2,(im.height()-height)//2,width,height))

def text(p,line,x,y,width,size,color,family='sans'):
    f=QFont(fonts[family]);f.setPixelSize(size)
    while QFontMetrics(f).horizontalAdvance(line)>width:
        f.setPixelSize(f.pixelSize()-1)
    assert f.pixelSize()>=20,line
    p.setFont(f);p.setPen(QColor(color));p.drawText(x,y,line)

def package(run):
    c=context(run);w=Path(c['work']);plan=read(w/'content_plan.json');is_two=c['channel']=='2'
    is_last=c['channel']=='3' and c['episode']=='Video05'
    clip='pexels_5708391.mp4' if is_two else 'pexels_7560583.mp4' if is_last else 'pexels_8165214.mp4'
    still=w/'thumbnail_story_source.png'
    subprocess.run([str(TOOL/'ffmpeg.exe'),'-v','error','-y','-ss','2','-i',str(root_for(c)/clip),
                    '-frames:v','1',str(still)],check=True,creationflags=HIDDEN,capture_output=True)
    src=QImage(str(still));assert not src.isNull()
    im=QImage(1280,720,QImage.Format_RGB32);im.fill(QColor('#0A1E1F' if is_two else '#FFF8E9'))
    p=QPainter(im);p.setRenderHint(QPainter.Antialiasing);p.setRenderHint(QPainter.SmoothPixmapTransform)
    if is_two:
        cover(p,src,QRect(850,0,430,720));p.fillRect(QRect(60,70,9,100),QColor('#C88455'))
        text(p,'65 TUỔI',95,174,700,116,'#E5B27C')
        text(p,'HỌC LẠI',60,325,760,95,'#FFF4E8')
        text(p,'TIẾNG VIỆT',60,440,760,95,'#FFF4E8')
        p.fillRect(QRect(60,514,690,3),QColor('#C88455'))
        text(p,'NGHỀ VIỆT BỐN PHƯƠNG',60,575,740,28,'#E5B27C')
        text(p,'TRUYỆN KỂ • HÌNH ẢNH MINH HỌA',60,655,740,25,'#FFF4E8')
        meta={'title':'65 tuổi, ông Hậu học lại tiếng Việt để sống ở quê nhà',
            'description':plan['synopsis'],
            'disclosure':'Truyện kể theo lời nguồn được phép sử dụng; nhân vật và tình tiết chưa được xác minh độc lập. Hình ảnh stock chỉ minh họa, không phải ông Hậu hoặc địa điểm thực trong lời kể. Các tình tiết di trú và sức khỏe không phải tư vấn chuyên môn.',
            'cta':'Theo dõi Nghề Việt Bốn Phương để nghe thêm chuyện nghề, chuyện đời và những lựa chọn mưu sinh xa quê.',
            'hashtags':['#NgheVietBonPhuong','#ChuyenDoiXaQue','#HocTiengViet'],
            'tags':['Nghề Việt Bốn Phương','truyện kể','tuổi 65','học lại tiếng Việt','đời sống xa quê','gia đình xa cách','trở về Việt Nam']}
    elif is_last:
        cover(p,src,QRect(0,0,1280,720))
        p.fillRect(QRect(0,0,1280,100),QColor('#3D503A'))
        p.fillRect(QRect(0,450,1280,270),QColor('#3D503A'))
        text(p,'TUỔI VÀNG XA XỨ • TRUYỆN KỂ',60,66,1160,31,'#FFF8E9','serif')
        text(p,'SAU 5 NĂM XA CÁCH',60,492,1160,28,'#D9C997')
        text(p,'TẾT NÀY',60,574,1160,76,'#FFF8E9','serif')
        text(p,'ÔNG BÀ ĐI VẮNG',60,672,1160,89,'#FFF8E9','serif')
        meta={'title':'Sau 5 năm xa cách, con dâu đòi về ăn Tết: ông bà chọn chuyến đi riêng',
            'description':plan['synopsis'],
            'disclosure':'Truyện kể/phóng tác theo nguồn được phép sử dụng; nhân vật, số tiền và sự kiện chưa được xác minh độc lập. Hình ảnh stock chỉ minh họa, không phải gia đình bà Lành hay địa điểm thực. Những chi tiết tài sản, nợ và sức khỏe là tình tiết truyện, không phải tư vấn chuyên môn.',
            'cta':'Theo dõi Tuổi Vàng Xa Xứ để cùng lắng nghe những câu chuyện gia đình, lòng biết ơn và quyền tự chủ ở tuổi già.',
            'hashtags':['#TuoiVangXaXu','#TruyenKeGiaDinh','#TuChuTuoiGia'],
            'tags':['Tuổi Vàng Xa Xứ','truyện kể gia đình','Tết gia đình','cha mẹ và con cái','tuổi già tự chủ','lòng biết ơn','ranh giới gia đình']}
    else:
        cover(p,src,QRect(0,0,500,720))
        p.fillRect(QRect(500,0,12,720),QColor('#C6B98D'))
        text(p,'BỊ COI THƯỜNG',550,160,680,66,'#3D503A','serif')
        text(p,'MẸ VỢ LÀ',550,295,680,88,'#3D503A','serif')
        text(p,'CHỦ TỊCH?',550,410,680,96,'#3D503A','serif')
        p.fillRect(QRect(550,485,650,3),QColor('#C6B98D'))
        text(p,'TUỔI VÀNG XA XỨ',550,553,650,31,'#3D503A','serif')
        text(p,'TRUYỆN KỂ • HÌNH ẢNH MINH HỌA',550,640,650,23,'#3D503A')
        meta={'title':'Con rể coi thường mẹ vợ, không biết bà là chủ tịch | Truyện kể gia đình',
            'description':plan['synopsis'],
            'disclosure':'Truyện kể/phóng tác theo nguồn được phép sử dụng; nhân vật, tập đoàn và các tình tiết gia đình, công việc chưa được xác minh độc lập. Hình ảnh stock chỉ minh họa, không phải các nhân vật hay hồ sơ thật. Nội dung không phải tư vấn pháp lý hoặc tài chính.',
            'cta':'Theo dõi Tuổi Vàng Xa Xứ để cùng lắng nghe chuyện gia đình, lòng tự trọng và sự nâng đỡ giữa các thế hệ.',
            'hashtags':['#TuoiVangXaXu','#TruyenKeGiaDinh','#TinhThan'],
            'tags':['Tuổi Vàng Xa Xứ','truyện kể gia đình','mẹ vợ con rể','lòng tự trọng','tình mẹ con','người cao tuổi','gia đình']}
    p.end();assert im.save(str(w/'thumbnail_v2.png'))
    write(w/'metadata.json',meta)
    (w/'upload_metadata.txt').write_text('Tiêu đề: '+meta['title']+'\n\nMô tả: '+meta['description']+
        '\n\nCông bố: '+meta['disclosure']+'\n\n'+meta['cta']+'\n\n'+' '.join(meta['hashtags'])+
        '\nTags: '+', '.join(meta['tags'])+'\n',encoding='utf-8')
    template=read(TOOL/'_template_mac_dinh.json')
    template.update(resolution=[1920,1080],bgm_path='',bgm_volume=0,run_whisper=False,
        whisper_device='cpu',background_dir=c['footage'],pitch_shift=0,speed_factor=1.0,layers=[])
    template['subtitle'].update(font_family='Tahoma',font_size=52,border_px=4,margin_bottom=72,
        color_text='#FFF8E9',color_border='#182719',letter_spacing=0)
    write(w/'template.json',template)
    plan['output_basename']='Kenh'+c['channel']+'_'+c['episode'];write(w/'content_plan.json',plan)
    write(w/'thumbnail_notes.json',{'source':str(root_for(c)/clip),'source_id':clip,'illustrative':True,
        'font_files':['C:/Windows/Fonts/tahomabd.ttf','C:/Windows/Fonts/timesbd.ttf'],
        'license_evidence':str(root_for(c)/'stock_catalog.json'),'operator':'Codex video-story-producer'})
    print(c['channel'],c['episode'],'package ready',flush=True)

if __name__=='__main__':
    import sys
    for r in sys.argv[1:] or ['d1855c738cfd31438f7f6453','fd75ba44e91b6b08347b038b']:package(r)
