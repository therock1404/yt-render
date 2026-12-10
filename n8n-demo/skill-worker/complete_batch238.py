"""Deterministic repair helpers for the authorized execution 238 recovery.

Editorial decisions are made by the skill operator; this helper performs local
media/file work and preserves the prior AI ledgers and editable artifacts.
"""
import json
from pathlib import Path
from media import BASE, read, write
from channel_stock import record_selection, root_for
from footage_coverage import check_plan

BATCH = '8ae4c23b80d1e7c8ff79e515'
RUNS = ['28fd8a6500f8dcfab65ef2f7', 'd1855c738cfd31438f7f6453',
        'fabcf99a4dd4e7f857ed2246', '82b78ba48c32f93b88da946a',
        '7347ca662b9fd5f86f8aff50', 'fd75ba44e91b6b08347b038b',
        'd3d759349b5028da6d042b57']

def context(run):
    return read(Path(__file__).parent / 'state' / (run + '.json'))

def install_verified_repair(c):
    """Replace a prior local delivery only when both audited hashes match."""
    import os,shutil
    from server import digest
    w=Path(c['work']);repair=w/'orientation_repair/manifest.json'
    if not repair.is_file():return
    proof=read(repair);plan=read(w/'content_plan.json');dest=Path(c['project'])/(plan['output_basename']+'.mp4')
    if dest.exists() and digest(dest)!=digest(w/'final_candidate.mp4'):
        if proof.get('status')!='verified' or digest(dest)!=proof['old_candidate_sha256'] or digest(w/'final_candidate.mp4')!=proof['new_candidate_sha256']:
            raise ValueError('Corrective delivery hash mismatch; previous final retained')
        previous=w/'delivered_before_orientation_repair.mp4'
        if not previous.exists():os.link(dest,previous)
        temp=dest.with_suffix('.mp4.repair-partial');shutil.copy2(w/'final_candidate.mp4',temp);os.replace(temp,dest)

def finish_review(run):
    """Finalize only after the skill operator has actually inspected this candidate."""
    import qc_checks
    from server import finalize, digest, update_stage, now
    c=context(run);w=Path(c['work'])
    review=read(w/'skill_editorial_review.json')
    if review.get('reviewer')!='Codex desktop / video-story-producer':
        raise ValueError('Missing direct skill review')
    if digest(w/'final_candidate.mp4')!=review['candidate_sha256']:
        raise ValueError('Candidate changed after direct review')
    if digest(w/'thumbnail_v2.png')!=review['thumbnail_sha256']:
        raise ValueError('Thumbnail changed after direct review')
    report,blocking=qc_checks.run(c)
    if blocking:raise ValueError('; '.join(blocking))
    write(w/'editorial_qc.json',review)
    merged=qc_checks.merge(c,report)
    if not merged['passed']:raise ValueError('Direct editorial review did not pass')
    install_verified_repair(c)
    delivery=finalize(c)
    prior=c.get('stages',{}).get('qc',{})
    update_stage(run,'qc',status='succeeded',error=None,delivery=delivery,reviewer=review['reviewer'],
        prior_error=prior.get('error'),message='Completed and reviewed directly with video-story-producer; no new worker AI call',
        completed_at=now())
    write(w/'qc-response.json',{'status':'completed','message':'Direct skill editorial review passed; delivery verified','issues':[]})
    print(json.dumps({'run':run,'delivery':delivery},ensure_ascii=False),flush=True)

def repair_coverage(run):
    c = context(run)
    work = Path(c['work'])
    plan = read(work / 'scene_plan.json')
    catalog = read(root_for(c) / 'stock_catalog.json')['clips']
    # Contextual illustrations: never claim these models/locations are the people
    # or exact addresses in the narration. No licence or repeat limits are relaxed.
    if c['channel'] == '2':
        groups = [
            {'paperwork','legal','packing','luggage'},
            {'mechanic','repair','packing','luggage'},
            {'hanoi','Vietnam','airport','flight'},
            {'hanoi','Vietnam','grocery','housing'},
            {'vietnam','Vietnamese','grocery','market'},
            {'writing','learning','class','paperwork','legal'},
            {'paperwork','legal','lease','housing'},
            {'paperwork','legal','lease','housing'},
            {'hanoi','Vietnam','walking','phone','writing'},
            {'hospital','doctor','ambulance','emergency','medicine'},
            {'learning','class','writing','conversation','video call'},
            {'legal','paperwork','letter','writing','video call','delivery'},
            {'video call','conversation','album','memory','reflection'},
            {'family','older couple','airport','learning'},
            {'family','older couple','airport','reflection','letter'},
        ]
    else:
        groups = [
            {'dinner','banquet','conversation','phone'},
            {'family','reflection','phone','financial stress'},
            {'office','documents','financial','house'},
            {'family','reflection','phone','door','cooking'},
            {'documents','office','financial','billing','investigation'},
            {'dinner','banquet','conversation','family','phone','reflection'},
            {'office','documents','financial','conversation'},
            {'family','house','reflection','phone','grandmother'},
            {'family','grandmother','gardening','countryside','village','study'},
        ]
    excluded = {n.rsplit('/',1)[-1] for n in plan.get('excluded_files', [])}
    added = []
    for i, scene in enumerate(plan['scenes']):
        before = set(scene['files'])
        for clip in catalog:
            tags = set(clip.get('tags', []))
            if not clip.get('auto_select', True) or clip['file'] in excluded:
                continue
            if c['channel'] == '3' and tags.intersection({'police','medical','court','hospital','ambulance'}):
                continue
            if tags.intersection(groups[i]):
                scene['files'].append('library://' + clip['file'])
        scene['files'] = list(dict.fromkeys(scene['files']))
        scene['rationale'] = (scene.get('rationale','') + ' Recovery: licensed contextual stock supports the stated '
            'family, work, paperwork or daily-life beat; models and locations are illustrative, not the named people or actual addresses.')
        added.append({'scene':i+1,'added': sorted(set(scene['files'])-before)})
    write(work / 'scene_plan.json', plan)
    record_selection(c)
    result = check_plan(c)
    write(work / 'skill_recovery.json', {'execution':'238','operator':'Codex skill video-story-producer',
        'mode':'direct_skill_repair_no_new_worker_ai','scene_additions':added,'coverage_verified':result['sufficient']})
    print(json.dumps({'run':run,'episode':c['episode'],'coverage':result},ensure_ascii=False),flush=True)
    return result

if __name__ == '__main__':
    import sys
    if sys.argv[1] == 'coverage':
        for run in ('d1855c738cfd31438f7f6453','fd75ba44e91b6b08347b038b'):
            repair_coverage(run)
