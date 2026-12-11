"""Episode render template. The workflow writes no title, description or thumbnail prompt."""
import json
from pathlib import Path


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def template(context):
    """Episode render template: the channel's latest episode template, else a readable default."""
    work = Path(context['work'])
    from channel_stock import root_for
    found = sorted(Path(context['channel_dir']).glob('projects/Video*/working/automation/*/template.json'),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    base = _read(found[0]) if found else {
        'run_whisper': False, 'whisper_model': 'small', 'whisper_device': 'cpu', 'auto_trim_phrase': '',
        'subtitle': {'font_family': 'Arial', 'font_size': 48, 'border_px': 5, 'margin_bottom': 70,
                     'color_text': '#FFFFFF', 'color_border': '#000000', 'color_bg': '#000000', 'bg_enabled': False,
                     'bg_opacity': 100, 'uppercase': False, 'letter_spacing': 2}, 'layers': []}
    base.update(resolution=[1920, 1080], bgm_path='', bgm_volume=0, pitch=0, speed=1, background_dir=str(root_for(context)))
    _write(work / 'template.json', base)
    return work / 'template.json'
