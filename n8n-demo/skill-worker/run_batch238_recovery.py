"""Run prepared repairs serially under real queue reservations, without worker AI.

After each render, wait for an actual direct skill editorial review. This script
cannot approve videos and cannot mark the batch successful on its own.
"""
import json,os,sys,subprocess,time,urllib.request,urllib.error
from pathlib import Path
from complete_batch238 import context
from media import read,write,HIDDEN
from server import update_stage,now,PYTHON

ROOT=Path(__file__).resolve().parent
RUNS=['28fd8a6500f8dcfab65ef2f7','d1855c738cfd31438f7f6453',
      '7347ca662b9fd5f86f8aff50','fd75ba44e91b6b08347b038b']
LEDGER=ROOT/'batch238-recovery.json'
if sys.argv[1:]:
    RUNS=sys.argv[1:]
    LEDGER=ROOT/'batch238-last-recovery.json'

def request(path,body=None):
    req=urllib.request.Request('http://127.0.0.1:9282'+path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json'} if body is not None else {})
    with urllib.request.urlopen(req,timeout=70) as r:return json.load(r)

def run():
    ledger=read(LEDGER) if LEDGER.exists() else {'original_execution':'238','mode':'direct skill; queue limit unchanged','jobs':{}}
    for rid in RUNS:
        c=context(rid)
        if c['stages'].get('qc',{}).get('status')=='succeeded':continue
        job=ledger['jobs'].get(rid,{})
        if not job.get('ticket_id'):
            response=request('/queue/enqueue',{**{k:c[k] for k in ['channel_key','episode','revision']},
                'source_file':c['source'],'execution_id':'238','request_source':'direct_skill_recovery'})
            job={'ticket_id':response['ticket_id'],'episode':c['episode'],'channel':c['channel'],'status':'queued'}
            ledger['jobs'][rid]=job;write(LEDGER,ledger)
    for rid in RUNS:
        c=context(rid)
        if c['stages'].get('qc',{}).get('status')=='succeeded':continue
        job=ledger['jobs'][rid]
        while True:
            try:
                ticket=request('/queue/tickets/'+job['ticket_id'])
                if ticket.get('admitted'):break
            except (OSError,ValueError):pass
            time.sleep(15)
        started=request('/queue/tickets/'+job['ticket_id']+'/start',{})
        assert started['run_id']==rid
        c=context(rid);w=Path(c['work'])
        # Prepared coverage is verified before changing the stage state.
        from server import stage_files
        stage_files(c,'footage')
        if c['stages']['footage']['status']!='succeeded':
            update_stage(rid,'footage',status='succeeded',error=None,prior_error=c['stages']['footage'].get('error'),
                message='Direct skill repaired scene pools from licensed channel library; scheduling verified without another worker AI call')
        if c['stages'].get('produce',{}).get('status')!='succeeded':
            old=c['stages'].get('produce',{})
            update_stage(rid,'produce',status='running',error=None,prior_error=old.get('error'),started_at=now(),
                message='Direct skill: prepared template/thumbnail/metadata; rendering locally, no worker AI')
            with (w/'produce.log').open('a',encoding='utf-8') as log:
                proc=subprocess.Popen([str(PYTHON),'-u',str(ROOT/'batch238_media.py'),rid],cwd=ROOT,
                    stdout=log,stderr=log,creationflags=HIDDEN,
                    env={**os.environ,'PYTHONIOENCODING':'utf-8','QT_QPA_PLATFORM':'offscreen'})
                update_stage(rid,'produce',process_pid=proc.pid)
                job.update(status='rendering',pid=proc.pid);write(LEDGER,ledger)
                print('Rendering',c['channel'],c['episode'],rid,flush=True)
                code=proc.wait()
            if code:
                update_stage(rid,'produce',status='failed',error='Direct local render failed; inspect produce.log')
                job.update(status='failed');write(LEDGER,ledger)
                raise RuntimeError('Render failed '+rid)
            stage_files(context(rid),'produce')
            update_stage(rid,'produce',status='succeeded',message='Direct skill local render complete; awaiting editorial review')
        job.update(status='awaiting_direct_review');write(LEDGER,ledger)
        print('Awaiting direct editorial review',rid,flush=True)
        while context(rid)['stages'].get('qc',{}).get('status')!='succeeded':time.sleep(15)
        request('/queue/batches/8ae4c23b80d1e7c8ff79e515')
        job.update(status='delivered');write(LEDGER,ledger)
    ledger['status']='completed';write(LEDGER,ledger)
    print('All four direct repairs delivered',flush=True)

if __name__=='__main__':run()
