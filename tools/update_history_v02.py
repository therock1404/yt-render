import csv
from pathlib import Path
p=Path(r'C:\Users\PC\Desktop\Youtube\List_channel\source-download-history.csv')
rows=list(csv.DictReader(p.open(encoding='utf-8-sig',newline='')))
for r in rows:
    if r.get('video_id')=='6v_4RUGuGNs':
        r['download_status']='rendered_source_removed'
        r['processing_status']='rendered_and_qc_passed'
        old=r.get('notes','')
        r['notes']=old+'; Final output: List_channel/kênh 1/projects/Video02/deliverables/NhaMinhHaiNoi_Video02.mp4; intro/outro removed; QC passed; source removed after hash verification'
with p.open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n'); w.writeheader(); w.writerows(rows)
