"""Replace every occurrence of an unsuitable rotating-camera master in Video07.

Waits for the serial recovery queue to finish before encoding. Original final
remains available until a new direct editorial review and hash-checked delivery.
"""
import os,time,subprocess,hashlib
from pathlib import Path
from media import read,write,TOOL,HIDDEN,probe,qc_frames
from complete_batch238 import context
from channel_stock import root_for,record_selection
import core.video_mixer as mixer
ROOT=Path(__file__).resolve().parent
C=context('82b78ba48c32f93b88da946a');W=Path(C['work']);R=W/'orientation_repair';R.mkdir(exist_ok=True)
mixer.FFMPEG_CPU_THREADS=8

def call(args):
    with (R/'ffmpeg.log').open('a',encoding='utf-8') as log:
        subprocess.run([str(TOOL/'ffmpeg.exe'),'-nostdin','-v','error','-y',*map(str,args)],
            check=True,stdout=log,stderr=log,creationflags=HIDDEN)

def audio_hash(p):
    r=subprocess.run([str(TOOL/'ffmpeg.exe'),'-v','error','-i',str(p),'-map','0:a:0','-c:a','copy',
        '-f','hash','-hash','sha256','-'],capture_output=True,text=True,check=True,creationflags=HIDDEN)
    return r.stdout.strip()

def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def run():
    while True:
        ledgers=[ROOT/'batch238-recovery.json',ROOT/'batch238-last-recovery.json']
        if all(p.is_file() and read(p).get('status')=='completed' for p in ledgers):break
        time.sleep(20)
    import urllib.request,json
    while json.load(urllib.request.urlopen('http://127.0.0.1:9281/health'))['active_jobs']:time.sleep(10)
    slots=[];cursor=0
    for item in read(W/'render/cache/bg.json')['plan']:
        frames=round(item.get('real',item['seg'])*30)
        if 'pexels_7225745.mp4' in item['clip']:
            slots.append({'start':cursor,'frames':frames,'file':'pexels_8088084.mp4' if len(slots)%2==0 else 'pexels_8795484.mp4'})
        cursor+=frames
    assert len(slots)==5
    ass=str((W/'render/cache/subtitles.ass').resolve()).replace('\\','/').replace(':',r'\:')
    for i,s in enumerate(slots):
        output=R/f'patch_{i:02d}.mp4';s['patch']=output
        if not output.exists():
            vf=f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,setsar=1,format=yuv420p,setpts=PTS+{s['start']/30:.9f}/TB,ass=filename='{ass}',setpts=PTS-STARTPTS"
            call(['-i',root_for(C)/s['file'],'-vf',vf,'-frames:v',s['frames'],
                *mixer.video_encode_args(final=True,use_gpu=False),'-bf','0','-an',output])
    lengths=read(W/'render/cache/render.json')['done'];paths=[];cursor=0
    for n in sorted(map(int,lengths)):
        frames=round(lengths[str(n)]*30);original=W/f'render/cache/chunks/chunk_{n:03d}.mp4'
        overlaps=[s for s in slots if s['start']<cursor+frames and s['start']+s['frames']>cursor]
        out=R/f'chunk_{n:03d}.mp4'
        if overlaps and not out.exists():
            args=['-i',original];filters=[];current='[0:v]'
            for i,s in enumerate(overlaps,1):
                start=max(cursor,s['start']);end=min(cursor+frames,s['start']+s['frames'])
                args+=['-ss',(start-s['start'])/30,'-t',(end-start)/30,'-i',s['patch']]
                filters.append(f'[{i}:v]setpts=PTS-STARTPTS+{(start-cursor)/30:.9f}/TB[p{i}]')
                filters.append(f"{current}[p{i}]overlay=0:0:eof_action=pass:repeatlast=0:enable='gte(t,{(start-cursor)/30:.9f})*lt(t,{(end-cursor)/30:.9f})'[v{i}]");current=f'[v{i}]'
            call([*args,'-filter_complex',';'.join(filters),'-map',current,'-frames:v',frames,
                *mixer.video_encode_args(final=True,use_gpu=False),'-bf','0','-an',out])
            print('Repaired rotating-camera footage in chunk',n,flush=True)
        paths.append(out if overlaps else original);cursor+=frames
    listing=R/'concat.txt';listing.write_text(''.join("file '"+str(p.resolve()).replace('\\','/')+"'\n"for p in paths),encoding='utf-8')
    technical=read(W/'technical_qc.json');output=R/'candidate.mp4'
    call(['-f','concat','-safe','0','-i',listing,'-i',W/'render/cache/audio_track.m4a','-map','0:v:0','-map','1:a:0',
        '-c','copy','-t',technical['expected_duration'],output])
    oldsha=digest(W/'final_candidate.mp4');before=audio_hash(W/'final_candidate.mp4');after=audio_hash(output)
    info=probe(output);assert before==after;assert abs(float(info['format']['duration'])-technical['expected_duration'])<.1
    backup=W/'final_candidate_before_orientation_repair.mp4'
    if not backup.exists():os.link(W/'final_candidate.mp4',backup)
    os.replace(output,W/'final_candidate.mp4')
    plan=read(W/'scene_plan.json')
    for scene in plan['scenes']:
        scene['files']=[n for n in scene['files'] if '7225745' not in n]
        scene['catalog_peer_files']=[n for n in scene.get('catalog_peer_files',[]) if '7225745' not in n]
    for s in slots:
        at=(s['start']+s['frames']/2)/30
        sc=next(v for v in plan['scenes'] if v['start']<=at<v['end']);sc['files']=list(dict.fromkeys(sc['files']+['library://'+s['file']]))
    plan['excluded_files']=list(dict.fromkeys(plan.get('excluded_files',[])+['library://pexels_7225745.mp4']))
    write(W/'scene_plan.json',plan);record_selection(C)
    technical.update(frames=qc_frames(C,W/'final_candidate.mp4',technical['duration']),orientation_repair=str(R/'manifest.json'))
    write(W/'technical_qc.json',technical)
    write(R/'manifest.json',{'status':'verified','old_candidate_sha256':oldsha,'new_candidate_sha256':digest(W/'final_candidate.mp4'),
        'audio_packet_hash':after,'duration':float(info['format']['duration']),
        'slots':[{k:v for k,v in s.items() if k!='patch'}for s in slots]})
    print('Orientation repair ready for direct review; narration unchanged',flush=True)

if __name__=='__main__':run()
