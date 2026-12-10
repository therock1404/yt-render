import json, math, re, subprocess, textwrap, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT=Path(r"C:\Users\PC\Desktop\Youtube")
REG=json.loads((ROOT/"List_channel"/"channel-registry.json").read_text(encoding="utf-8"))
PYPER=ROOT/"tools"/"piper-runtime"/".venv"/"Scripts"/"python.exe"
VOICE_DIR=ROOT/"tools"/"piper-runtime"/"voices"
FF=ROOT/"VideoRemakerStudio"/"ffmpeg.exe"
FONT=Path(r"C:\Windows\Fonts\arial.ttf")
FONT_B=Path(r"C:\Windows\Fonts\arialbd.ttf")

PILOTS={
2:{"title":"Một nghề, ba thế hệ: chiếc xe đẩy mở cửa lúc bình minh","kind":"Hư cấu minh họa","hook":"Một nghề, ba thế hệ","script":"\n".join([
"Bốn giờ sáng, con phố còn tối. Minh đẩy chiếc xe bán bánh mì của gia đình ra góc đường quen thuộc.",
"Cha anh đã đứng ở đây gần hai mươi năm. Bây giờ Minh muốn đổi cách làm: ghi đơn hàng trên điện thoại, nhận đặt trước và thử một loại bánh mới.",
"Cha lo rằng khách quen sẽ không thích thay đổi. Mẹ thì hỏi liệu đơn hàng nhiều hơn có đồng nghĩa cả nhà phải làm đến khuya hay không.",
"Minh không vội gọi đó là thành công. Cả nhà cùng thử trong hai tuần, ghi lại chi phí nguyên liệu, giờ làm và số phần bánh bán được.",
"Họ giữ món cũ, chỉ thử cách nhận đơn mới. Cuối tuần, gia đình ngồi lại xem điều gì hiệu quả và điều gì khiến mọi người quá mệt.",
"Một công việc gia đình không chỉ là doanh thu. Nó còn là kỹ năng, thời gian và cách các thế hệ cùng quyết định.",
"Đây là câu chuyện hư cấu để minh họa chủ đề nghề nghiệp; không mô tả một doanh nghiệp có thật."
]),"scenes":["Bình minh trên con phố","Chiếc xe của gia đình","Ý tưởng của thế hệ mới","Hai tuần thử nghiệm","Cùng nhìn lại công việc"]},
3:{"title":"Chiếc chìa khóa riêng của bà Lan","kind":"Hư cấu","hook":"Bà muốn sống tự chủ","script":"\n".join([
"Bà Lan sáu mươi tám tuổi, sống một mình trong căn hộ nhỏ gần khu chợ người Việt.",
"Con gái muốn mẹ chuyển đến ở cùng. Lời đề nghị xuất phát từ thương yêu, nhưng bà Lan biết mình cần thời gian riêng và muốn tiếp tục gặp bạn bè mỗi tuần.",
"Hai mẹ con không tranh luận ai đúng. Họ cùng lập danh sách điều khiến bà thấy an toàn: người thân gọi vào buổi tối, hàng xóm có số liên lạc của con gái, và một chuyến thăm cố định cuối tuần.",
"Bà cũng hỏi bác sĩ về những thay đổi cần lưu ý trong sinh hoạt, rồi tự chọn dịch vụ hỗ trợ phù hợp với ngân sách của mình.",
"Sau một tháng, con gái vẫn lo, còn bà vẫn giữ chiếc chìa khóa của riêng mình. Họ hiểu rằng quan tâm không nhất thiết phải quyết định thay nhau.",
"Tuổi già có thể cần thêm hỗ trợ, nhưng người lớn tuổi vẫn có tiếng nói trong lựa chọn của chính họ.",
"Đây là câu chuyện hư cấu; nội dung không thay thế tư vấn y tế hoặc chăm sóc chuyên môn."
]),"scenes":["Căn hộ nhỏ gần khu chợ","Cuộc gọi quan tâm","Danh sách điều khiến bà an tâm","Giữ nhịp sống riêng","Một cách chăm sóc cùng nhau"]},
4:{"title":"Trở về sau ba mươi năm: điều gì nằm trong chiếc vali?","kind":"Hư cấu minh họa","hook":"Trở về không chỉ là chuyến bay","script":"\n".join([
"Sau ba mươi năm ở xa, ông Hòa mua vé về Việt Nam với một chiếc vali và rất nhiều hình dung về quê nhà.",
"Những ngày đầu thật ấm áp: bữa cơm đông đủ, tiếng rao buổi sáng và con đường ông vẫn nhớ.",
"Rồi nhịp sống thường ngày bắt đầu. Ông cần tìm nơi khám bệnh, tính lại chi phí sinh hoạt và nói chuyện với gia đình về căn nhà sẽ ở.",
"Em gái ông cũng có công việc và lịch riêng. Thương nhau không có nghĩa ai cũng sẵn sàng thay đổi mọi thứ ngay lập tức.",
"Hai anh em chia việc thành từng bước: ở thử một thời gian, ghi lại chi tiêu, hỏi cơ quan có thẩm quyền về giấy tờ và cùng thống nhất ranh giới riêng tư.",
"Ông Hòa chưa cần quyết định cả phần đời còn lại trong một tuần. Trở về là một quá trình thích nghi, không chỉ là ngày máy bay hạ cánh.",
"Đây là câu chuyện hư cấu minh họa; không phải lời khuyên về di trú, tài chính hay y tế."
]),"scenes":["Chiếc vali ở sân bay","Bữa cơm sum họp","Nhịp sống thường ngày","Bảng kế hoạch từng bước","Một quyết định có thời gian"]},
5:{"title":"Trước khi gọi một người là thủ phạm","kind":"Giải thích nguyên tắc, không nêu vụ án cụ thể","hook":"Cáo buộc chưa phải phán quyết","script":"\n".join([
"Một tiêu đề nóng có thể khiến người xem tin rằng mọi chuyện đã rõ. Nhưng trong một hồ sơ vụ án, từ ngữ chính xác rất quan trọng.",
"Cáo buộc là điều cơ quan tố tụng nêu ra. Lời khai là thông tin được ghi nhận trong quá trình điều tra hoặc xét xử. Phán quyết là kết luận của tòa ở một giai đoạn cụ thể.",
"Các giai đoạn có thể khác nhau giữa từng vụ và từng hệ thống pháp luật. Vì vậy, người kể chuyện cần kiểm tra tài liệu gốc, ngày công bố và kết quả mới nhất.",
"Nếu chưa có kết luận cuối cùng, hãy nói rõ hồ sơ đang ở giai đoạn nào. Nếu có sai sót, cần sửa công khai.",
"Tôn trọng nạn nhân cũng có nghĩa không biến đau buồn thành trò giải trí, không suy đoán động cơ và không công bố dữ liệu riêng tư không cần thiết.",
"Một hồ sơ tốt giúp khán giả hiểu điều đã được xác nhận, điều còn tranh luận và nguồn nào đang nói điều đó.",
"Video này nói về nguyên tắc biên tập, không phải tư vấn pháp lý hay tường thuật một vụ án cụ thể."
]),"scenes":["Tiêu đề và hồ sơ","Phân biệt các khái niệm","Kiểm tra tài liệu gốc","Cập nhật khi hồ sơ thay đổi","Kể chuyện có trách nhiệm"]},
6:{"title":"Một trang giấy cũ và cách kiểm tra ký ức lịch sử","kind":"Minh họa phương pháp, nhân vật hư cấu","hook":"Ký ức cần được đối chiếu","script":"\n".join([
"Trong chiếc hộp gỗ của gia đình, An tìm thấy một tấm bưu thiếp đã ngả màu. Mặt sau có tên một con phố và ngày tháng viết bằng mực xanh.",
"Bà ngoại nhớ rằng tấm thiếp được gửi trong một năm nhiều biến động. Nhưng trí nhớ của con người có thể giữ cảm xúc rất rõ, trong khi ngày tháng lại lẫn vào nhau.",
"An không vội dựng thành một câu chuyện chắc chắn. Cô ghi lại điều bà nhớ, chụp tấm thiếp, rồi tìm bản đồ và báo chí lưu trữ từ nhiều nguồn.",
"Một chi tiết khớp với địa danh. Chi tiết khác vẫn chưa tìm được tài liệu xác nhận. An giữ cả khoảng trống ấy trong bản thảo.",
"Lịch sử không chỉ là mốc sự kiện. Đó còn là cách ta phân biệt tư liệu, hồi ức và suy luận của người kể.",
"Tấm bưu thiếp trong tập này là đạo cụ hư cấu. Câu chuyện nhắc ta đối chiếu nguồn trước khi khẳng định điều gì đã xảy ra.",
"Khi dữ kiện chưa đủ, nói chưa biết cũng là một cách tôn trọng lịch sử."
]),"scenes":["Chiếc hộp gỗ cũ","Tấm bưu thiếp","Đối chiếu bản đồ và báo chí","Ghi rõ điều chưa biết","Tư liệu, ký ức, suy luận"]},
7:{"title":"Chiếc radio đi qua ba mái nhà","kind":"Hư cấu, không phải hồi ký thật","hook":"Một chiếc radio, ba mái nhà","script":"\n".join([
"Trong câu chuyện hư cấu này, chiếc radio nhỏ theo gia đình ông Bình rời căn nhà ven biển, rồi nằm trong một căn phòng thuê ở nơi xa lạ.",
"Khi tiếng Việt vang lên từ chiếc loa cũ, những đứa trẻ ngồi gần lại. Người lớn nghe tin tức, còn chúng chỉ nhớ giọng đọc chậm và những bài hát cuối tuần.",
"Nhiều năm sau, chiếc radio được đặt trong phòng khách của người con gái đã trưởng thành. Cô không xem nó như bằng chứng của một hành trình có thật, mà là vật gợi chuyện để cả nhà hỏi nhau về ký ức.",
"Mỗi người nhớ một đoạn khác nhau. Có người nhớ tiếng sóng. Có người nhớ tên một bến tàu. Có người chỉ nhớ bàn tay mẹ giữ chặt chiếc hộp.",
"Kể về di tản và vượt biên cần sự cẩn trọng. Hồi ức cá nhân đáng được lắng nghe, đồng thời phải được ghi nhãn đúng là hồi ức, không thay cho hồ sơ lịch sử.",
"Chiếc radio này hoàn toàn là hư cấu. Nó mở ra một câu hỏi về cách gia đình gìn giữ ký ức qua nhiều thế hệ."
]),"scenes":["Căn nhà ven biển","Chiếc radio cũ","Một mái nhà nơi xa","Ký ức qua thế hệ","Lắng nghe khác biệt"]},
8:{"title":"Bài học đầu tiên của người học nghề nail","kind":"Hư cấu minh họa","hook":"Kỹ năng trước, tốc độ sau","script":"\n".join([
"Ngày đầu học việc, Mai nhìn đôi tay mình nhiều hơn nhìn đồng hồ. Cô sợ làm chậm và sợ khách hàng phải chờ.",
"Người hướng dẫn nhắc cô rằng nghề này cần sự kiên nhẫn, vệ sinh dụng cụ và giao tiếp rõ ràng. Tốc độ sẽ đến sau khi quy trình đã chắc.",
"Mai ghi lại từng bước, hỏi khi chưa hiểu và tập trên mẫu trước. Cuối ngày, cô chưa làm nhanh hơn bao nhiêu, nhưng đã biết cách nhận ra lúc nào cần dừng để kiểm tra.",
"Tháng đầu tiên có những ngày mỏi vai và những lần phải sửa lại. Cô bắt đầu học cách sắp xếp lịch nghỉ, tính thời gian cho mỗi dịch vụ và trao đổi thẳng thắn với chủ tiệm.",
"Một nghề không chỉ có hình ảnh thành công trên mạng. Phía sau là kỹ năng, sức khỏe, tiêu chuẩn an toàn và điều kiện lao động.",
"Mai là nhân vật hư cấu, không đại diện cho toàn ngành nail. Những nội dung về hóa chất và sức khỏe cần tham khảo hướng dẫn chuyên môn cập nhật."
]),"scenes":["Ngày đầu học nghề","Quy trình và vệ sinh","Tập trước khi làm thật","Sắp xếp thời gian và nghỉ","Kỹ năng là nền tảng"]},
9:{"title":"Bức thư không gửi suốt hai mươi năm","kind":"Hư cấu","hook":"Một bức thư được tìm thấy","script":"\n".join([
"Trong ngăn bàn của mẹ, Linh tìm thấy một phong thư chưa dán tem. Bên ngoài chỉ có tên người chị đã sang nước ngoài từ rất lâu.",
"Linh không mở thư ngay. Cô hỏi mẹ có muốn kể về nó không. Mẹ gật đầu, nhưng xin đọc một mình trước.",
"Bức thư không chứa bí mật lớn. Nó chỉ nói về một mùa mưa, một lần giận nhau và câu xin lỗi mà người viết không biết gửi đi đâu.",
"Linh gọi cho dì. Hai người bắt đầu bằng chuyện nhỏ: ai còn giữ tấm ảnh cũ, món ăn nào vẫn nấu vào ngày lễ, và lần gần nhất họ nói chuyện thật lâu là khi nào.",
"Không phải cuộc đoàn tụ nào cũng giải quyết được mọi chuyện. Nhưng một lời hỏi thăm tử tế có thể mở ra cơ hội để lắng nghe.",
"Các nhân vật trong câu chuyện này đều hư cấu. Trong đời thực, việc chia sẻ thư từ, hình ảnh và thông tin cá nhân cần có sự đồng ý của người liên quan.",
"Đôi khi, tìm lại nhau bắt đầu bằng một câu hỏi nhẹ nhàng."
]),"scenes":["Ngăn bàn cũ","Phong thư chưa gửi","Xin phép trước khi đọc","Cuộc gọi đầu tiên","Bắt đầu bằng lắng nghe"]},
10:{"title":"Cách kiểm tra thông tin di trú từ nguồn chính thức","kind":"Hướng dẫn tìm nguồn, không tư vấn hồ sơ","hook":"Đọc ngày cập nhật trước","script":"\n".join([
"Khi gặp một video nói về di trú, đừng vội dựa vào tiêu đề. Hãy tìm trang chính thức của cơ quan được nhắc đến và đọc đúng loại thủ tục liên quan.",
"Ghi lại tên biểu mẫu, cơ quan ban hành và ngày cập nhật. Kiểm tra xem trang nói về quy định hiện hành, hướng dẫn chung hay một tình huống cụ thể.",
"Nếu một bài đăng mạng xã hội đưa ra hạn chót hoặc hứa chắc kết quả, hãy đối chiếu từng chi tiết với nguồn chính thức. Tránh gửi giấy tờ cá nhân cho người lạ chỉ vì họ nói có thể xử lý nhanh.",
"Thông tin trên mạng có thể cũ, thiếu bối cảnh hoặc áp dụng cho một loại hồ sơ khác. Người xem cần trao đổi với luật sư di trú đủ chuyên môn về trường hợp riêng.",
"Video này chỉ hướng dẫn cách tìm và ghi nguồn, không đánh giá tình trạng của bất kỳ cá nhân nào và không thay thế tư vấn pháp lý.",
"Trong mô tả tập, chúng tôi sẽ đặt liên kết đến trang chính thức và ghi ngày kiểm tra để người xem tự mở lại nguồn."
]),"scenes":["Một tiêu đề trên mạng","Tìm cơ quan ban hành","Đọc loại thủ tục và ngày","Đối chiếu trước khi chia sẻ","Nguồn chính thức, ngày kiểm tra"]}
}

def font(size,bold=False): return ImageFont.truetype(str(FONT_B if bold else FONT),size)
def make_frame(path, c, title, caption, idx, total):
    W,H=1920,1080
    col=tuple(int(c['color'].lstrip('#')[i:i+2],16) for i in (0,2,4))
    acc=tuple(int(c['accent'].lstrip('#')[i:i+2],16) for i in (0,2,4))
    im=Image.new('RGB',(W,H)); px=im.load()
    for y in range(H):
        t=y/H; base=tuple(int(col[k]*(1-t*0.42)+12*t*0.42) for k in range(3))
        for x in range(W):
            f=0.10*math.sin((x/W+idx*.08)*math.pi)*math.cos(t*math.pi)
            px[x,y]=tuple(max(0,min(255,int(base[k]+acc[k]*f))) for k in range(3))
    haze=Image.new('RGBA',(W,H),(0,0,0,0)); hd=ImageDraw.Draw(haze)
    hd.ellipse((1150+idx*25,120,1810+idx*25,780),fill=(*acc,35))
    hd.ellipse((1280,220+idx*12,1600,540+idx*12),outline=(*acc,95),width=7)
    haze=haze.filter(ImageFilter.GaussianBlur(36)); im=Image.alpha_composite(im.convert('RGBA'),haze)
    d=ImageDraw.Draw(im)
    # editorial frame motif: a path changes by scene to suggest a journey
    d.line([(80,930),(350,860),(620,910),(900,780),(1180,850),(1480,710),(1810,760)],fill=(*acc,160),width=5)
    d.rounded_rectangle((86,68,600,142),radius=28,fill=(*acc,230))
    d.text((116,82),c['name'],font=font(34,True),fill=(25,28,32,255))
    d.text((92,208),f"TẬP THỬ {idx+1:02d} / {total:02d}",font=font(28,True),fill=(*acc,255))
    d.rounded_rectangle((84,320,1240,832),radius=34,fill=(10,16,24,210),outline=(*acc,85),width=2)
    d.text((134,378),title,font=font(46,True),fill=(250,247,239,255))
    lines=textwrap.wrap(caption,width=36)
    y=500
    for line in lines[:3]:
        d.text((136,y),line,font=font(42),fill=(238,232,220,255)); y+=64
    d.text((92,986),"PILOT • NỘI DUNG GỐC • HÌNH MINH HỌA",font=font(23,True),fill=(230,224,214,215))
    d.text((1820,978),str(c['slot']),font=font(27,True),fill=(*acc,255),anchor="ra")
    im.convert('RGB').save(path,quality=94)

def esc(p): return str(p).replace('\\','/')

for c in REG['channels']:
    slot=c['slot']; data=PILOTS.get(slot)
    if not data: continue
    folder=Path(c['folder_path']); project=folder/'projects'/'Video01'
    inputs=project/'inputs'; working=project/'working'; footage=project/'footage'; deliver=project/'deliverables'
    for p in (inputs,working,footage,deliver): p.mkdir(parents=True,exist_ok=True)
    script=data['script'].strip()
    (inputs/'narration_vi.txt').write_text(script+'\n',encoding='utf-8')
    (inputs/'episode_brief.md').write_text(f"# {data['title']}\n\n- Channel: {c['name']}\n- Type: {data['kind']}\n- Status: internal pilot for format/voice review; not a 1-hour finished episode.\n- Source channel: {c['source']} ({c['url']}); research reference only.\n- Audio/video rights from source: not granted; source media not used.\n- Narration: original text, synthetic Vietnamese voice.\n- Visuals: generated vector illustration; no source-channel footage.\n\n## Story\n{script}\n",encoding='utf-8')
    wav=working/'narration.wav'
    cp=subprocess.run([str(PYPER),'-m','piper','--data-dir',str(VOICE_DIR),'-m','vi_VN-vais1000-medium','-f',str(wav),'--input-file',str(inputs/'narration_vi.txt')],capture_output=True,text=True)
    if cp.returncode: raise RuntimeError(f"Piper failed on channel {slot}: {cp.stderr}")
    with wave.open(str(wav),'rb') as wf: duration=wf.getnframes()/wf.getframerate()
    mp3=deliver/f"Kenh{slot}_Video01_narration.mp3"
    subprocess.run([str(FF),'-y','-hide_banner','-loglevel','error','-i',str(wav),'-codec:a','libmp3lame','-b:a','160k',str(mp3)],check=True)
    sentences=[s.strip() for s in re.split(r'(?<=[.!?])\s+',script.replace('\n',' ')) if s.strip()]
    weights=[max(1,len(s)) for s in sentences]; total=sum(weights); cursor=0.0
    srt=[]
    def stamp(seconds):
        ms=int(round(seconds*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); sec,ms=divmod(ms,1000)
        return f"{h:02}:{m:02}:{sec:02},{ms:03}"
    for i,(s,wgt) in enumerate(zip(sentences,weights),1):
        end=duration*sum(weights[:i])/total
        srt.append(f"{i}\n{stamp(cursor)} --> {stamp(end)}\n{s}\n")
        cursor=end
    srt_path=deliver/f"Kenh{slot}_Video01.srt"; srt_path.write_text('\n'.join(srt),encoding='utf-8-sig')
    frames=[]
    caps=data['scenes']
    for i,cap in enumerate(caps):
        fp=working/f"scene_{i+1:02}.jpg"; make_frame(fp,c,data['title'],cap,i,len(caps)); frames.append(fp)
    concat=working/'scenes.txt'; seconds=max(3,duration/len(frames))
    lines=[]
    for fp in frames: lines.extend([f"file '{esc(fp)}'",f"duration {seconds:.3f}"])
    lines.append(f"file '{esc(frames[-1])}'")
    concat.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    mp4=deliver/f"Kenh{slot}_Video01.mp4"
    subprocess.run([str(FF),'-y','-hide_banner','-loglevel','error','-f','concat','-safe','0','-i',str(concat),'-i',str(mp3),'-vf','fps=30,scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,format=yuv420p','-c:v','libx264','-preset','ultrafast','-crf','23','-c:a','aac','-b:a','160k','-shortest','-movflags','+faststart',str(mp4)],check=True)
    thumb=Image.open(frames[0]).convert('RGB').resize((1280,720)); td=ImageDraw.Draw(thumb)
    td.rounded_rectangle((30,30,1110,230),radius=28,fill=(10,16,24))
    td.text((70,54),c['name'],font=font(30,True),fill=tuple(int(c['accent'][i:i+2],16) for i in (1,3,5)))
    for k,line in enumerate(textwrap.wrap(data['hook'],width=25)[:2]): td.text((70,110+k*58),line,font=font(46,True),fill='white')
    thumb_path=deliver/f"Kenh{slot}_Video01_thumbnail.png"; thumb.save(thumb_path)
    voice_credit="Giọng tổng hợp: Piper vi_VN-vais1000-medium. Ghi công: VAIS-1000 Vietnamese Speech Synthesis Corpus, Truong Do & Chi Mai Luong, IEEE DataPort, CC BY 4.0 (https://doi.org/10.21227/H2B887); model chain also uses Hi-Fi TTS reader 92 (Cori Samuel), CC BY 4.0. Piper model card: https://huggingface.co/rhasspy/piper-voices/tree/main/vi/vi_VN/vais1000/medium."
    desc=f"{data['kind']}. Đây là tập thử nội bộ, câu chuyện do chúng tôi viết; không dùng audio/video của kênh nguồn và không mô tả người thật. Nội dung cần biên tập và xác minh trước khi xuất bản.\n\n{voice_credit}\n\n#VietKieu #KeChuyen #Pilot"
    tags="Việt kiều, chuyện người Việt xa xứ, kể chuyện, nội dung hư cấu, video thử"
    (deliver/'upload_metadata.txt').write_text(f"TITLE: {data['title']}\n\nDESCRIPTION:\n{desc}\n\nTAGS:\n{tags}\n\nCATEGORY: Entertainment\nVISIBILITY: Private until reviewed\n",encoding='utf-8')
    (footage/'SOURCES.md').write_text("# Visual source log\n\nNo third-party footage downloaded. All background panels were generated locally as original vector-style illustrations for this internal pilot. They are not depictions of actual people or events.\n",encoding='utf-8')
    (deliver/'VOICE_LICENSE.txt').write_text(voice_credit+'\n',encoding='utf-8')
    duration_text=f"{int(duration//60)}m {int(duration%60)}s"
    (deliver/'README.txt').write_text(f"Pilot rendered: {mp4.name}\nDuration: {duration_text}\nType: {data['kind']}\nThis is a short internal format test, not the requested 1–1.5 hour episode.\n",encoding='utf-8')
    print(f"kênh {slot}: {duration_text} | {mp4}")

