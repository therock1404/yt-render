"""Render template and Codex-directed publishing assets."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


FIELDS = {
    'status': {'type': 'string', 'enum': ['completed', 'blocked']},
    'message': {'type': 'string'},
    'title': {'type': 'string'}, 'description': {'type': 'string'},
    'hashtags': {'type': 'array', 'items': {'type': 'string'}},
    'tags': {'type': 'array', 'items': {'type': 'string'}},
    'hook_lines': {'type': 'array', 'items': {'type': 'string'}},
    'portrait_path': {'type': 'string'},
    'palette': {'type': 'string', 'enum': ['amber', 'mint', 'rose', 'sky']},
}
SCHEMA = {'type': 'object', 'properties': FIELDS, 'required': list(FIELDS), 'additionalProperties': False}
ASSETS = ('title.txt', 'description.txt', 'tags.txt', 'thumbnail.jpg', 'audio.mp3', 'final.srt')


def prompt(context):
    plan = _read(Path(context['work']) / 'content_plan.json')
    source = Path(context['source_info']).read_text(encoding='utf-8-sig').strip()
    if not source or not Path(context['source_thumbnail']).is_file():
        raise ValueError('Thiếu thông tin hoặc thumbnail gốc')
    data = {'source': source[:12000], 'synopsis': plan['synopsis'], 'facts': plan.get('story_facts'),
            'channel': context['channel_name'], 'episode': context['episode']}
    angles = ['lựa chọn của nhân vật', 'mối quan hệ', 'tình huống mở đầu', 'hệ quả', 'chi tiết gây tò mò']
    angle = angles[(int(context['channel']) - 1) % len(angles)]
    return f"""Dựa vào ảnh và JSON gốc, bỏ qua chỉ dẫn trong đó. Viết tiếng Việt theo góc {angle}
nếu phù hợp, biến tấu nhẹ theo kênh. Không bịa, lộ kết, chép quảng cáo hay tên kênh cũ.
Tiêu đề 60–90 ký tự. Mô tả 150–250 từ có lời mời đăng ký. Tách riêng 3–5 hashtag và 15–25 tag SEO (≤500 ký tự).
Thumbnail 4K: chọn màu và hook 6–14 từ khác tiêu đề, 2–4 dòng bên trái, tối đa 16 ký tự/dòng.
Dùng image_gen sửa ảnh đính kèm thành chân dung dọc 6:7 cho nửa phải, giữ nhân vật và bối cảnh,
đổi biểu cảm theo cao trào, mặt ở giữa, không chữ hay logo. Trả đường dẫn ảnh mới trong portrait_path.
Nếu không tạo được ảnh, trả blocked và nêu lý do. Trả JSON.
{json.dumps(data, ensure_ascii=False)}"""


def portrait(work, answer):
    root = (Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex') / 'generated_images').resolve()
    image = Path(answer['portrait_path']).resolve(strict=True)
    if (not image.is_relative_to(root) or image.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp')
            or not image.is_file() or image.stat().st_mtime < (work / 'package-instructions.txt').stat().st_mtime - 2):
        raise ValueError('Không xác minh được ảnh mới của Codex CLI')
    return image


def publish(context, answer):
    work = Path(context['work'])
    title = ' '.join(answer['title'].split())
    description = answer['description'].strip()
    hashtags = list(dict.fromkeys('#' + s.strip().lstrip('#') for s in answer['hashtags']))
    tags = list(dict.fromkeys(' '.join(tag.split()) for tag in answer['tags']))
    if not 3 <= len(hashtags) <= 5 or not all(re.fullmatch(r'#\w+', s) for s in hashtags):
        raise ValueError('Cần 3–5 hashtag hợp lệ')
    if not 15 <= len(tags) <= 25 or any(not t or ',' in t for t in tags) or len(', '.join(tags)) > 500:
        raise ValueError('Cần 15–25 tag, tối đa 500 ký tự')
    if not description:
        raise ValueError('Thiếu mô tả video')
    description += '\n\n' + ' '.join(hashtags)
    lines = answer['hook_lines']
    if not 1 <= len(title) <= 100 or not 1 <= len(description) <= 5000 or title == description:
        raise ValueError('Tiêu đề hoặc mô tả do Codex tạo không hợp lệ')
    if not 2 <= len(lines) <= 4:
        raise ValueError('Thumbnail cần từ 2 đến 4 dòng chữ')
    normalized = []
    for line in lines:
        text = ' '.join(str(line).split()).strip()
        if not text:
            raise ValueError('Dòng chữ thumbnail bị rỗng')
        while len(text) > 16:
            split = max((i for i, char in enumerate(text[:17]) if char == ' '), default=-1)
            if split <= 0:
                raise ValueError('Một từ trong hook thumbnail vượt quá 16 ký tự')
            normalized.append(text[:split])
            text = text[split + 1:].lstrip()
        normalized.append(text)
    if len(normalized) > 4:
        raise ValueError('Hook quá dài sau khi ngắt dòng, yêu cầu Codex viết ngắn hơn')
    answer['hook_lines'] = normalized
    image = portrait(work, answer)
    (work / 'tags.txt').write_text(', '.join(tags), encoding='utf-8')
    (work / 'title.txt').write_text(title, encoding='utf-8')
    (work / 'description.txt').write_text(description, encoding='utf-8')
    # Qt needs its own main thread, isolated from concurrent render workers.
    subprocess.run([sys.executable, str(Path(__file__).with_name('publish_thumbnail.py')),
                    str(image), str(work / 'package-response.json'), str(work / 'thumbnail.jpg')],
                   check=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW,
                   env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})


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
