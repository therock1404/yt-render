import csv, json, re, subprocess, hashlib, sys, time
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(r'C:\Users\PC\Desktop\Youtube')
LIST = ROOT / 'List_channel'
TOOLS = ROOT / 'tools'
YT_DLP = TOOLS / 'yt-dlp-meta-venv' / 'Scripts' / 'yt-dlp.exe'
FFMPEG_DIR = TOOLS / 'VideoRemakerStudio'
CANDIDATES = LIST / 'source-video-candidates.csv'
HISTORY = LIST / 'source-download-history.csv'
ARCHIVE = LIST / 'source-download-archive.txt'
MANIFEST = LIST / 'source-download-batch.csv'
FIELDS = ['channel_key','channel_slot','channel_name','source_channel','source_handle','video_id','video_title','video_url','upload_date','duration_seconds','duration_hms','downloaded_at','video_path','file_size_bytes','sha256','source_status','download_status','rights_status','processing_status','notes']
MANIFEST_FIELDS = ['channel_key','channel_slot','channel_name','source_channel','source_handle','video_id','video_title','video_url','upload_date','duration_seconds','duration_hms','playlist_index','status','local_path','error','rights_status']
DATE = datetime.now().strftime('%Y-%m-%d %H:%M:%S %Z')

def csv_read(p):
    if not p.exists(): return []
    with p.open('r',encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def csv_write(p,fields,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def safe(s):
    s=re.sub(r'[^\w.-]+','_',s,flags=re.UNICODE).strip('._')
    return (s[:80] or 'video')
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

reg=json.loads((LIST/'channel-registry.json').read_text(encoding='utf-8'))
bykey={c['key']:c for c in reg['channels']}
rows=csv_read(HISTORY)
# A rendered source may be intentionally removed from source_library. Keep its ID reserved so future batches do not download it again.
known={r.get('video_id'):r for r in rows if r.get('video_id') and ((r.get('download_status')=='downloaded' and Path(r.get('video_path','')).exists()) or r.get('download_status')=='rendered_source_removed')}
# Log the user-provided kênh 4 test download so subsequent batches never fetch it again.
meta_path=LIST/'kênh 4'/'projects'/'Video02'/'inputs'/'source_metadata.json'
if meta_path.exists():
    m=json.loads(meta_path.read_text(encoding='utf-8'))
    vid=m['video_id']
    f=Path(m['url'])
    local=LIST/'kênh 4'/'projects'/'Video02'/'inputs'/'LKcBVWylaxA_360p.mp4'
    if vid not in known and local.exists():
        rows.append({'channel_key':'kenh-4','channel_slot':'kênh 4','channel_name':'Trở Về Mái Nhà','source_channel':m['channel'],'source_handle':'@PhanDoiXaXuOfficial','video_id':vid,'video_title':m['title'],'video_url':m['url'],'upload_date':m['upload_date'],'duration_seconds':m['duration_seconds'],'duration_hms':m['duration'],'downloaded_at':m['downloaded_at'],'video_path':str(local),'file_size_bytes':local.stat().st_size,'sha256':sha(local),'source_status':'user-supplied source for summary test','download_status':'downloaded','rights_status':'user-confirmed; written permission held privately','processing_status':'summary-created; not rendered','notes':'360p user-requested test; count toward max 10 for kênh 4; keep Video01 pilot untouched'})
        known[vid]=rows[-1]

candidates=csv_read(CANDIDATES)
manifest=[]
perchannel=10
for key,c in bykey.items():
    already=[r for r in rows if r.get('channel_key')==key and ((r.get('download_status')=='downloaded' and Path(r.get('video_path','')).exists()) or r.get('download_status')=='rendered_source_removed')]
    remaining=max(0,perchannel-len(already))
    picks=sorted([r for r in candidates if r.get('channel_key')==key and int(r.get('duration_seconds') or 0)>3600],key=lambda r:int(r.get('source_playlist_index') or 9999))
    seen=set()
    for r in picks:
        vid=r.get('video_id')
        if not vid or vid in known or vid in seen: continue
        seen.add(vid)
        manifest.append({'channel_key':key,'channel_slot':r['channel_slot'],'channel_name':r['channel_name'],'source_channel':r['source_channel'],'source_handle':r['source_handle'],'video_id':vid,'video_title':r['video_title'],'video_url':r['video_url'],'upload_date':r['upload_date'],'duration_seconds':r['duration_seconds'],'duration_hms':r['duration_hms'],'playlist_index':r['source_playlist_index'],'status':'queued','rights_status':'user-confirmed; written permission held privately'})
        if sum(1 for x in manifest if x['channel_key']==key)>=remaining: break
csv_write(HISTORY,FIELDS,rows)
csv_write(MANIFEST,MANIFEST_FIELDS,manifest)
# natively keep a yt-dlp archive as a second idempotency check
archive_lines={f"youtube {r['video_id']}" for r in rows if r.get('download_status') in {'downloaded','rendered_source_removed'} and r.get('video_id')}
if archive_lines:
    ARCHIVE.write_text('\n'.join(sorted(archive_lines))+'\n',encoding='utf-8')
print(f'Existing history entries: {len(rows)}; new queued downloads: {len(manifest)}; channels: {len(bykey)}')
if not manifest: sys.exit(0)

# Persist status after every result to survive interruption and allow a later run to resume without duplicates.
def download_one(r):
    ch=bykey[r['channel_key']]
    folder=Path(ch['folder_path'])/'assets'/'source_library'/safe(r['source_handle'])
    folder.mkdir(parents=True,exist_ok=True)
    out=folder/f"{r['video_id']}__{safe(r['video_title'])}.mp4"
    if out.exists() and out.stat().st_size>1_000_000:
        return r,out,0,'file already existed'
    cmd=[str(YT_DLP),'--no-warnings','--no-playlist','--continue','--no-overwrites','-f','bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360][ext=mp4]/best[height<=360]','--merge-output-format','mp4','--ffmpeg-location',str(FFMPEG_DIR),'-o',str(out),r['video_url']]
    cp=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace')
    if cp.returncode!=0 or not out.exists() or out.stat().st_size<1_000_000:
        return r,out,cp.returncode,(cp.stderr[-1800:] if cp.stderr else cp.stdout[-1800:])
    return r,out,0,'downloaded'

with ThreadPoolExecutor(max_workers=3) as pool:
    futures={pool.submit(download_one,r):r for r in manifest}
    completed=0
    for fut in as_completed(futures):
        r,out,rc,msg=fut.result(); completed+=1
        if rc==0 and out.exists():
            row={'channel_key':r['channel_key'],'channel_slot':r['channel_slot'],'channel_name':r['channel_name'],'source_channel':r['source_channel'],'source_handle':r['source_handle'],'video_id':r['video_id'],'video_title':r['video_title'],'video_url':r['video_url'],'upload_date':r['upload_date'],'duration_seconds':r['duration_seconds'],'duration_hms':r['duration_hms'],'downloaded_at':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'video_path':str(out),'file_size_bytes':out.stat().st_size,'sha256':sha(out),'source_status':'user-supplied source channel catalog','download_status':'downloaded','rights_status':'user-confirmed; written permission held privately','processing_status':'not rendered','notes':'360p source-library file; eligible for VideoRemakerStudio import'}
            if row['video_id'] not in {x.get('video_id') for x in rows}:
                rows.append(row)
            r['status']='downloaded'; r['local_path']=str(out)
            archive_lines.add(f"youtube {r['video_id']}")
        else:
            r['status']='failed'; r['error']=msg[:1500]
        csv_write(HISTORY,FIELDS,rows)
        csv_write(MANIFEST,MANIFEST_FIELDS,manifest)
        ARCHIVE.write_text('\n'.join(sorted(archive_lines))+'\n',encoding='utf-8')
        print(f"[{completed}/{len(manifest)}] {r['channel_slot']} {r['video_id']} => {r['status']} {out.name}",flush=True)
print('Batch complete; history and manifest updated.')
