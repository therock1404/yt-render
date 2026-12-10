"""Check the new deterministic renderer independently of the full production job."""
import shutil
import re
from pathlib import Path
from media import BASE, read, write, render

fixture = BASE / 'List_channel/kênh 1/projects/Video11/working/n8n/2eb062678eadcc2b0a4d52fa'
work = Path(__file__).resolve().parent / 'verification-media'
work.mkdir(exist_ok=True)
def seconds(stamp):
    h, m, s = stamp.replace(',', '.').split(':')
    return (int(h) * 3600 + int(m) * 60 + float(s)) * 1000
timings = []
for block in re.split(r'\r?\n\s*\r?\n', (fixture / 'story_source_reup.srt').read_text(encoding='utf-8-sig').strip()):
    lines = block.splitlines()
    if len(lines) > 2:
        a, b = lines[1].split(' --> ')
        timings.append({'start_ms': round(seconds(a)), 'end_ms': round(seconds(b)), 'text': ' '.join(lines[2:])})
context = {'work': str(work), 'source': str(fixture / 'story_source.mp4'),
           'source_duration': 15, 'source_sha256': 'local-renderer-verification',
           'footage': str(BASE / 'List_channel/kênh 1/projects/Video11/footage')}
write(work / 'source_transcript.json', timings)
write(work / 'content_plan.json', {'keep_ranges': [{'start': 0, 'end': 15}]})
write(work / 'scene_plan.json', {'scenes': [{'start': 0, 'end': 15,
    'files': ['pexels_6930823_documents_laptop_office.mp4']}]})
shutil.copy2(fixture / 'template_story_source.json', work / 'template.json')
render(context)
print(read(work / 'technical_qc.json'))
