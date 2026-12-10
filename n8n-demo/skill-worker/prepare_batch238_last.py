"""Direct skill plan for the final queued source; full narration reviewed by operator."""
import shutil
from pathlib import Path
from media import BASE,read,write
from channel_stock import root_for,load,save,digest,record_selection
from footage_coverage import check_plan
from complete_batch238 import context
from server import update_stage,now

RID='159a6cb76cafced474b4e8d1'
c=context(RID);w=Path(c['work'])
synopsis=('Sau năm năm xa cách, bà Lành và ông Dũng nhận cuộc gọi của con dâu Thảo đòi về ăn Tết và chuẩn bị tiền mừng tuổi. '
    'Ký ức về lúc ông Dũng nằm viện, việc bị ép bán đất và cuộc sống tự lập của hai người được kể lại; bà Lành sau đó biết vợ chồng Vinh và Thảo đang mắc nợ và toan tính nhờ ông bà giải cứu. '
    'Hai ông bà khóa nhà đi du lịch, giữ ranh giới tài sản và từ chối yêu cầu bán đất. Phần kết trở về cuộc sống bình yên, đồng thời suy ngẫm về lòng biết ơn và quyền tự chủ của tuổi già.')
last='Chỉ có tình yêu thương thuần khiết, lòng hiếu đạo và sự bình yên trong tâm hồn mới là bến đỗ vững bền nhất, đưa chúng ta đi qua dông bão của kiếp nhân sinh.'
beats=[
 (0,620,'Bà Lành nhận cuộc gọi về ăn Tết, yêu cầu tiền mừng tuổi sau năm năm xa cách; hai vợ chồng nghĩ đến chuyến đi riêng.',{'phone','elderly','older couple','house','family','reflection'}),
 (620,1080,'Hồi tưởng ngày Vinh cưới Thảo, chênh lệch cách sống và những tính toán tiền bạc với hai bên gia đình.',{'family','financial','budget','documents','dinner','meal','reflection'}),
 (1080,1630,'Ông Dũng ngã trong vườn, nhập viện; vợ chồng người con từ chối giúp tiền mổ, bà Lành xoay xở chăm chồng.',{'hospital','medical','ambulance','elderly','family','phone','budget','caregiving'}),
 (1630,2020,'Con dâu và con trai ép chia đất hoặc ký giấy đoạn tuyệt; hai ông bà giữ lại nơi thờ cúng và tổ ấm.',{'documents','financial','office','family','house','door','reflection','budget'}),
 (2020,2440,'Hai ông bà phục hồi, làm vườn và trả nợ; dần có quỹ dự phòng và học sống tự chủ.',{'gardening','countryside','village','elderly','older couple','budget','family','reflection'}),
 (2440,2835,'Lan cho bà Lành biết chuyện nợ nần và nghe kế hoạch về quê ép bố mẹ bán đất.',{'documents','financial','office','phone','family','reflection','budget'}),
 (2835,3200,'Bà Lành và ông Dũng đặt chuyến du lịch; con dâu vẫn gọi yêu cầu chuẩn bị nhà cửa, quà và tiền.',{'phone','documents','budget','packing','airport','older couple','reflection'}),
 (3200,3600,'Những yêu cầu tiếp tục tăng; ông bà chuẩn bị hành lý, thuốc và gửi chìa khóa cho người thân.',{'packing','phone','elderly','older couple','house','family','budget','documents'}),
 (3600,3970,'Hai ông bà khóa cổng, lên xe đi du lịch và dứt cuộc gọi trước khi người con về quê.',{'packing','airport','flight','door','house','phone','older couple','countryside'}),
 (3970,4380,'Gia đình Vinh về tới nhà, gặp cổng khóa; người chú nói rõ việc ông bà đi nghỉ và giữ ranh giới.',{'door','apartment','house','family','phone','reflection','countryside','village'}),
 (4380,4750,'Đêm Tết đối lập: ông bà bình yên trong chuyến đi, còn Vinh và Thảo tranh cãi trong cảnh nợ nần.',{'older couple','beach','family','phone','financial','budget','house','reflection','dinner'}),
 (4750,5060,'Bà Lành nhận cuộc gọi, nói rõ đã biết khoản nợ và từ chối bán đất giải cứu con.',{'phone','older couple','elderly','documents','family','financial','reflection','budget'}),
 (5060,5290,'Ông bà trở về nhà; lời kể nêu hệ quả với gia đình người con và cuộc sống tự chủ của hai người.',{'gardening','countryside','village','family','house','elderly','older couple','budget','reflection'}),
 (5290,5630.821,'Suy ngẫm về giới hạn hy sinh, lòng biết ơn và sự bình yên tuổi già; giữ đầy đủ lời kết của nguồn.',{'gardening','countryside','village','elderly','older couple','family','reflection','cooking','meal'}),
]
plan={'title':'Sau năm năm xa cách, con dâu đòi về ăn Tết: ông bà chọn chuyến đi riêng',
    'synopsis':synopsis,'output_basename':'Kenh3_Video05','thumbnail_hook':'TẾT NÀY / ÔNG BÀ ĐI VẮNG',
    'keep_ranges':[{'start':0,'end':5630.821,'reason':'Full source transcript (3387 cues) reviewed. Preserve opening story hook, complete plot and directly related closing reflection through the final complete line.'}],
    'removed_ranges':[{'start':5630.821,'end':c['source_duration'],'reason':'Non-story trailing Yeah and tail after the completed closing sentence.','evidence':'Last full story cue ends 5630.821s; final isolated cue is Yeah from 5630.821-5630.989s.'}],
    'expected_last_story_line':last,'scene_beats':[{'start':a,'end':b,'summary':s,'stock_keywords':sorted(tags)}for a,b,s,tags in beats],
    'editorial_notes':'Narrative is an unverified story, not evidence of a real family or a legal/medical recommendation. Child gender and monetary figures vary in captions; metadata does not assert those details as fact. All retained narration remains unchanged.'}
write(w/'content_plan.json',plan)
# Reuse already licensed shared stock with original provenance; no fresh search or download.
source=BASE/'List_channel/kênh 2/assets/reusable_backgrounds/stock';dest=root_for(c)
catalog=load(dest);existing={x['file']:x for x in catalog['clips']};copied=[]
shared={'airport','flight','packing','older couple','hanoi','vietnam','Vietnamese','budget','family','caregiving'}
for item in load(source)['clips']:
    if not item.get('auto_select',True) or not set(item.get('tags',[])).intersection(shared):continue
    if item['file'] in existing:continue
    original=source/item['file'];evidence=source/item['evidence']
    if not evidence.is_file() or digest(original)!=item['sha256']:raise ValueError('Stock provenance/hash mismatch')
    target=dest/item['file']
    if target.exists() and digest(target)!=item['sha256']:raise ValueError('Different stock file already exists')
    if not target.exists():shutil.copy2(original,target)
    proof=dest/item['evidence'];proof.parent.mkdir(exist_ok=True)
    if not proof.exists():shutil.copy2(evidence,proof)
    catalog['clips'].append({**item,'reused_from_channel_library':str(source)});copied.append(item['file'])
save(dest,catalog)
scenes=[]
for i,(a,b,summary,tags) in enumerate(beats):
    pool=[]
    for item in catalog['clips']:
        t=set(item.get('tags',[]))
        if not item.get('auto_select',True) or not tags.intersection(t):continue
        if t.intersection({'police','court','investigation','forest','Cannon Beach','Oregon coast'}):continue
        if i!=2 and t.intersection({'hospital','medical','ambulance'}):continue
        pool.append('library://'+item['file'])
    scenes.append({'start':a,'end':b,'summary':summary,'files':pool,
        'rationale':'Licensed illustrative stock for the stated daily-life, family, financial or travel beat. Models are not the named family. Generic travel footage is not presented as the actual hotels or destinations. No stock material establishes legal or medical claims.'})
write(w/'scene_plan.json',{'scenes':scenes,'direct_skill_review':'Full story reviewed by Codex desktop; no separate worker AI planning sessions'})
record_selection(c);result=check_plan(c)
write(w/'skill_recovery.json',{'execution':'238','original_ticket':'7511ee9abfc5b296b461e86c',
    'mode':'direct_skill_full_transcript_review','shared_licensed_stock_reused':copied,'coverage':result,
    'skill_source':str(BASE/'skills/video-story-producer/SKILL.md')})
if not result['sufficient']:raise ValueError(result)
update_stage(RID,'analyze',status='succeeded',error=None,message='Direct skill reviewed complete verified transcript and saved precise full-story plan',completed_at=now())
update_stage(RID,'footage',status='succeeded',error=None,message='Direct skill selected licensed library stock; full scheduling/rights verified without worker AI',completed_at=now())
print('Direct final-source plan ready',result,flush=True)
