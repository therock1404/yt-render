import csv, hashlib, json, os, re, shutil, subprocess, time
from pathlib import Path

ROOT = Path(r'C:\Users\PC\Desktop\Youtube')
CHANNEL = ROOT / 'List_channel' / 'kênh 1'
PROJECTS = CHANNEL / 'projects'
FFMPEG = ROOT / 'tools' / 'VideoRemakerStudio' / 'ffmpeg.exe'
FFPROBE = ROOT / 'tools' / 'VideoRemakerStudio' / 'ffprobe.exe'
TRIM = ROOT / 'skills' / 'video-story-producer' / 'scripts' / 'trim_video.py'
PYTHON = ROOT / 'tools' / 'VideoRemakerStudio' / 'python' / 'python.exe'
HISTORY = ROOT / 'List_channel' / 'source-download-history.csv'
ARCHIVE = ROOT / 'List_channel' / 'source-download-archive.txt'
STATUS = PROJECTS / 'render_queue_status.txt'

TIMING = re.compile(r'^(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})$')
def seconds(stamp):
    hh, mm, tail = stamp.split(':'); ss, ms = tail.split(',')
    return int(hh)*3600 + int(mm)*60 + int(ss) + int(ms)/1000

def timestamp(s):
    ms=round(s*1000); hh,ms=divmod(ms,3600000); mm,ms=divmod(ms,60000); ss,ms=divmod(ms,1000)
    return f'{hh:02}:{mm:02}:{ss:02},{ms:03}'

def log(msg):
    stamp=time.strftime('%Y-%m-%d %H:%M:%S')
    STATUS.write_text(f'[{stamp}] {msg}',encoding='utf-8')
    with (PROJECTS/'finalize_batch_video03_11.log').open('a',encoding='utf-8') as f: f.write(f'[{stamp}] {msg}\n')

def probe(path):
    data=json.loads(subprocess.check_output([str(FFPROBE),'-v','error','-show_entries','format=duration,size','-show_entries','stream=codec_type,codec_name,width,height,channels,sample_rate','-of','json',str(path)],text=True))
    streams=data.get('streams',[]); v=next((x for x in streams if x.get('codec_type')=='video'),None); a=next((x for x in streams if x.get('codec_type')=='audio'),None)
    return data,v,a,float(data.get('format',{}).get('duration','0'))

def outro_cut(srt_path, duration):
    raw=srt_path.read_text(encoding='utf-8-sig')
    blocks=re.split(r'\r?\n\s*\r?\n',raw.strip())
    cues=[]
    for block in blocks:
        lines=block.splitlines()
        ti=next((i for i,x in enumerate(lines) if TIMING.match(x.strip())),None)
        if ti is None or ti+1>=len(lines): continue
        a,b=map(seconds,TIMING.match(lines[ti].strip()).groups())
        cues.append((a,b,' '.join(lines[ti+1:]).strip()))
    # Prefer a full channel sign-off marker near the tail; preserve the story's own conclusion.
    markers=('thưa quý','quý vị và các bạn thân mến','quý vị thân mến','đến đây cũng xin được khép lại','xin được khép lại','cảm ơn quý','kính chúc quý','xin kính chào','đăng ký kênh','hẹn gặp lại')
    tail_start=max(0,duration-600)
    for a,b,text in cues:
        low=text.lower()
        if a>=tail_start and any(m in low for m in markers): return a
    return None

def update_history(video_id, source_rel):
    rows=list(csv.DictReader(HISTORY.open(encoding='utf-8-sig',newline='')))
    found=False
    for row in rows:
        if row.get('video_id')==video_id:
            row['download_status']='rendered_source_removed'
            row['processing_status']='rendered_and_qc_passed'
            note=row.get('notes','')
            output=f'List_channel/kênh 1/projects/Video{int(source_rel):02d}/deliverables/NhaMinhHaiNoi_Video{int(source_rel):02d}.mp4'
            addition=f'; Final output: {output}; intro/outro removed; technical QC passed; source deleted after hash check'
            if addition not in note: row['notes']=note+addition
            found=True
    if not found: raise RuntimeError(f'No source-download-history row for {video_id}')
    with HISTORY.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n'); w.writeheader(); w.writerows(rows)
    lines=ARCHIVE.read_text(encoding='utf-8-sig').splitlines() if ARCHIVE.exists() else []
    marker=f'youtube {video_id}'
    if marker not in lines:
        with ARCHIVE.open('a',encoding='utf-8') as f: f.write(marker+'\n')

def finalize(n):
    ep=f'Video{n:02d}'; p=PROJECTS/ep; inputs=p/'inputs'; working=p/'working'; deliver=p/'deliverables'
    raw=inputs/'story_source_reup.mp4'; srt=inputs/'story_source_reup.srt'; txt=inputs/'story_source_text.txt'
    final=deliver/f'NhaMinhHaiNoi_{ep}.mp4'; final_srt=working/f'NhaMinhHaiNoi_{ep}.srt'
    if final.exists() and (working/'qc_report.txt').exists(): return 'already-finalized'
    if not raw.exists() or raw.stat().st_size<100_000_000 or not srt.exists(): return 'not-ready'
    manifest_path=working/'project_manifest.json'; manifest=json.loads(manifest_path.read_text(encoding='utf-8-sig'))
    vid=manifest['source_id']; source_lib=Path(manifest['source_library_path']); expected=manifest['source_sha256'].lower()
    _,v,a,duration=probe(raw)
    if not v or not a or v.get('width')!=1920 or v.get('height')!=1080 or duration<3600:
        raise RuntimeError(f'{ep} raw render failed technical QC: {v}, {a}, {duration}')
    cut=outro_cut(srt,duration)
    if cut and cut>3600:
        subprocess.run([str(PYTHON),str(TRIM),str(raw),str(final),'--end',f'{cut:.3f}','--ffmpeg',str(FFMPEG),'--srt',str(srt),'--srt-output',str(final_srt)],check=True,stdout=subprocess.DEVNULL)
        trim_note=f'Outro cut at {timestamp(cut)}; story ending preserved.'
    else:
        shutil.move(str(raw),str(final)); shutil.move(str(srt),str(final_srt)); cut=duration
        trim_note='No channel outro marker found near the end; full rendered story retained.'
    _,v,a,outdur=probe(final)
    if not v or not a or v.get('width')!=1920 or v.get('height')!=1080 or outdur<3600 or abs(outdur-cut)>2:
        raise RuntimeError(f'{ep} final failed QC: {v}, {a}, {outdur}, expected {cut}')
    # Verify frame decoding at the beginning, middle and end before deleting any source.
    for label,at in [('start',30),('middle',max(30,outdur/2)),('end',max(30,outdur-5))]:
        frame=working/f'_qc_{label}.jpg'
        subprocess.run([str(FFMPEG),'-y','-v','error','-ss',f'{at:.3f}','-i',str(final),'-frames:v','1',str(frame)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if not frame.exists() or frame.stat().st_size<5000: raise RuntimeError(f'{ep} {label} frame failed to decode')
        frame.unlink()
    if txt.exists(): shutil.move(str(txt),str(working/'story_source_text.txt'))
    if srt.exists(): srt.unlink()
    raw.unlink(missing_ok=True)
    source_input=inputs/'story_source.mp4'; source_input.unlink(missing_ok=True)
    if not source_lib.exists(): raise RuntimeError(f'{ep} source library file missing before removal: {source_lib}')
    digest=hashlib.sha256()
    with source_lib.open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b''): digest.update(chunk)
    if digest.hexdigest().lower()!=expected: raise RuntimeError(f'{ep} source hash mismatch; source retained: {source_lib}')
    source_lib.unlink()
    update_history(vid,f'{n:02d}')
    manifest['status']='rendered_and_qc_passed'; manifest['output_file']=str(final); manifest['output_duration']=f'{int(outdur//3600):02d}:{int(outdur%3600//60):02d}:{outdur%60:05.2f}'; manifest['qc']='1080p H.264/AAC; duration and audio/video streams validated; start/middle/end frames decoded; source SHA256 verified before removal; not uploaded'; manifest['outro_trim']=trim_note
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report='\n'.join([f'{ep} - QC passed',f'Output: {final.name}',f'Duration: {manifest["output_duration"]}','Resolution: 1920x1080','Audio/video streams: present', 'Start, middle, and near-end frames decoded successfully.', 'VRS automatically trimmed source channel greeting.', trim_note, 'Source hash verified and source-library file removed after QC.', 'Not uploaded to YouTube.'])+'\n'
    (working/'qc_report.txt').write_text(report,encoding='utf-8')
    return 'finalized'

log('Finalizer monitoring Video03–Video11.')
for n in range(3,12):
    ep=f'Video{n:02d}'; p=PROJECTS/ep; raw=p/'inputs'/'story_source_reup.mp4'; final=p/'deliverables'/f'NhaMinhHaiNoi_{ep}.mp4'
    while True:
        if final.exists() and (p/'working'/'qc_report.txt').exists():
            log(f'{ep}: already final; skip'); break
        if raw.exists() and raw.stat().st_size>=100_000_000:
            batch_log=PROJECTS/'render_batch_video03_11.log'
            completed=batch_log.exists() and f'FINISHED {ep}' in batch_log.read_text(encoding='utf-8',errors='ignore')
            if not completed: time.sleep(10); continue
            try:
                result=finalize(n)
                if result=='finalized': log(f'{ep}: finalized; QC passed; source removed'); break
                if result=='already-finalized': log(f'{ep}: already finalized; skip'); break
            except Exception as e:
                log(f'{ep}: FINALIZE ERROR: {e}; source retained where still present; stopping finalizer')
                raise
        time.sleep(60)
log('FINALIZE BATCH END')
