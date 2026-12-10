"""Packaging stage: CTR/SEO title, description with chapters, tags, and a Gemini-web thumbnail prompt.

One short AI call (provider chain stage "package") writes the copy from the episode brief. The workflow does
NOT render a thumbnail: code assembles a copy-paste prompt for the Gemini web app from the AI's scene/text
and the channel's fixed design signature (DESIGNS: unique per channel), and writes it into
upload_metadata.txt. The operator pastes it into Gemini, checks the Vietnamese diacritics and uploads.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Generic layouts used only when the source thumbnail could not be analysed.
FALLBACK_LAYOUTS = [
    'bold close-up of the main character filling the right half with an emotional expression, a symbolic object in the foreground left',
    'over-the-shoulder view toward the other character, strong depth, text in the out-of-focus foreground',
    'top-down still life of the key objects of the story with one hand reaching in',
]

EXAMPLE = '''Ví dụ mức chất lượng (tập khác, chỉ để tham khảo giọng điệu, KHÔNG chép nội dung):
- Tiêu đề: "24 năm gây dựng tiệm nội thất ở Mỹ, gia đình Việt bất ngờ nhận lệnh rời đi ngay trước Giáng sinh"
- Mô tả mở bằng móc câu + từ khóa chính trong 150 ký tự đầu, kể đủ để tò mò nhưng KHÔNG tiết lộ kết thúc.'''


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def design(context):
    slot = str(context.get('channel', '')).strip()
    index = int(slot) if slot.isdigit() else sum(map(ord, slot))
    return {'name': context.get('channel_name', ''), 'layout': FALLBACK_LAYOUTS[index % len(FALLBACK_LAYOUTS)],
            'palette': 'strong contrast, saturated but natural colours',
            'type': 'one bold sans-serif headline family with thick outline, short subline', 'mood': 'curiosity'}


def pattern_block(pattern):
    """The source thumbnail template as prompt text (English, one line per trait)."""
    return '\n'.join(f'- {label}: {pattern.get(key, "")}' for label, key in (
        ('composition', 'composition'), ('subject', 'subject'), ('background', 'background'), ('palette', 'palette'),
        ('text layout', 'text_layout'), ('graphics', 'graphics'), ('mood', 'mood'), ('why it gets clicks', 'click_drivers')))


def playbook_row(context):
    path = Path(context['channel_dir']).parent / 'THUMBNAIL-PLAYBOOK.md'
    if not path.is_file():
        return ''
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith(f"| {context['channel']} —"):
            return line.strip('| ').replace(' | ', ' — ')
    return ''


def timestamp(seconds):
    seconds = int(seconds)
    h, m, s = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def source_pattern(context):
    import thumbnail_pattern
    return thumbnail_pattern.load(context['work'])


def thumbnail_direction(context, look):
    pattern = source_pattern(context)
    if pattern:
        return ('SOURCE THUMBNAIL TEMPLATE (the source video\'s thumbnail performs well in search; the new thumbnail must '
                'follow it closely: same composition, shot size, colour scheme, lettering style and graphics; only the '
                'people, setting and wording change, nothing is copied from it):\n' + pattern_block(pattern)
                + f"\n- original lettering (do NOT reuse): {pattern.get('sample_text', '')}")
    return (f"THUMBNAIL DIRECTION (source thumbnail unavailable, generic layout): {playbook_row(context)} "
            f"layout: {look['layout']}; mood: {look['mood']}.")


def thumbnail_task(context):
    pattern = source_pattern(context)
    if pattern:
        head, sub = int(pattern.get('headline_words') or 4), int(pattern.get('subline_words') or 0)
        sub_rule = (f'subline {max(2, sub - 1)}-{sub + 1} words' if sub else 'subline: empty string')
        return (f"headline {max(2, head - 1)}-{head + 1} words that create the curiosity gap (printed in CAPITALS), {sub_rule}, "
                "badge 1-3 words or empty (only if the template has a badge/plate); scene_en: an English description of the "
                "image that REUSES the template's composition, shot size, subject placement, expression type, background style "
                "and palette, but shows THIS story: the actual characters (Vietnamese ethnicity, age, clothing), their exact "
                "emotions, the setting and the one key object, in a moment of maximum tension. Never copy the original person, "
                "text or logo.")
    return ("headline 2-5 words that create the curiosity gap (printed in CAPITALS), subline 3-7 words that raises the stakes "
            "or asks the question, badge 1-3 words or empty; scene_en: an English description of the image: the actual "
            "characters (Vietnamese ethnicity, age, clothing), their exact emotions, the setting and the one key object of "
            "the story, in a moment of maximum tension.")


def prompt(context):
    work = Path(context['work'])
    brief, plan = _read(work / 'episode_brief.json'), _read(work / 'content_plan.json')
    channel = brief['channel']
    beats = '\n'.join(f"- beat {b['id']} [{timestamp(b['start'])}]: {b['summary']}" for b in plan['scene_beats'])
    minutes = round(sum(k['end'] - k['start'] for k in plan['keep_ranges']) / 60)
    look = design(context)
    return f'''You are a senior YouTube packaging strategist for the Vietnamese channel "{channel['name']}" ({channel['topic']}).
{('Audience: ' + channel['audience'] + '. ') if channel['audience'] else ''}{('Tone: ' + channel['tone'] + '. ') if channel['tone'] else ''}Do NOT use tools or read files; everything is below.
The video re-tells this story unchanged ({minutes} minutes). Goals: high CTR, strong curiosity, YouTube SEO and
long watch time, WITHOUT inventing facts, names, numbers or twists that are not in the story.

SYNOPSIS: {plan['synopsis']}
FACTS: {json.dumps(plan.get('story_facts', {}), ensure_ascii=False)}
STORY BEATS (timestamps in the final video):
{beats}

{thumbnail_direction(context, look)}

Write in Vietnamese with correct diacritics:
1. primary_keyword: the 2-5 word phrase people would search for this story (e.g. "việt kiều mỹ", "con kiện cha").
2. titles: exactly 6 options, 2 of each style:
   - "curiosity": open a gap the viewer must click to close (hint at the reveal/outcome, never give it away);
   - "drama": the sudden reversal, harsh timing, concrete number or the price paid;
   - "emotion": family bond, sacrifice, regret, starting over.
   Rules: 55-75 characters (mobile shows ~60, put the hook and primary_keyword in the first 45 characters), a concrete
   detail (age, years, place, amount) when the story has one, a strong verb, no ALL CAPS, no emoji, no "| tên kênh".
   chosen_title = the option with the best CTR potential (copy it exactly).
3. description_hook: 1-2 sentences, <=150 characters, shown in search: contains primary_keyword and the central
   conflict, ends on tension.
4. description_body: 2 short paragraphs (450-800 characters total): who/where/how long/what happened, then the stakes
   and the turning points, leaving the ending OPEN so the viewer watches to the end. Weave in 2-3 related search phrases
   naturally. End with one specific question inviting comments.
5. chapters: one short curiosity label (3-7 words, no spoilers of the ending) for each beat id above, in order.
6. hashtags: 3-5, the first must be {channel['hashtag']}; the rest searchable topics (no spaces, no diacritics).
7. tags: 12-18 search phrases (mix broad and long-tail, include primary_keyword and the main characters' situation).
8. pinned_comment: one question or poll-like line to pin under the video that sparks replies.
9. thumbnail: {thumbnail_task(context)}
   The text must not repeat the title word for word.
10. disclosure: one short Vietnamese line stating the story is re-told from an authorized source video and footage is
   illustrative stock.

{EXAMPLE}
'''


PACKAGE_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['status', 'message', 'issues', 'primary_keyword', 'titles', 'chosen_title', 'description_hook',
                 'description_body', 'chapters', 'hashtags', 'tags', 'pinned_comment', 'thumbnail', 'disclosure'],
    'properties': {
        'status': {'type': 'string', 'enum': ['completed', 'blocked']},
        'message': {'type': 'string'}, 'issues': {'type': 'array', 'items': {'type': 'string'}},
        'primary_keyword': {'type': 'string'},
        'titles': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['style', 'text'],
                   'properties': {'style': {'type': 'string', 'enum': ['curiosity', 'drama', 'emotion']}, 'text': {'type': 'string'}}}},
        'chosen_title': {'type': 'string'}, 'description_hook': {'type': 'string'}, 'description_body': {'type': 'string'},
        'chapters': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['beat', 'label'],
                     'properties': {'beat': {'type': 'integer'}, 'label': {'type': 'string'}}}},
        'hashtags': {'type': 'array', 'items': {'type': 'string'}}, 'tags': {'type': 'array', 'items': {'type': 'string'}},
        'pinned_comment': {'type': 'string'},
        'thumbnail': {'type': 'object', 'additionalProperties': False, 'required': ['headline', 'subline', 'badge', 'scene_en'],
                      'properties': {'headline': {'type': 'string'}, 'subline': {'type': 'string'},
                                     'badge': {'type': 'string'}, 'scene_en': {'type': 'string'}}},
        'disclosure': {'type': 'string'},
    },
}


def chapters(plan, answer):
    """YouTube chapters: first at 00:00, ascending, each at least 10 s (merge shorter beats)."""
    labels = {int(c['beat']): c['label'].strip() for c in answer.get('chapters', []) if str(c.get('label', '')).strip()}
    rows = []
    for beat in plan['scene_beats']:
        label = labels.get(int(beat['id']))
        if not label:
            continue
        start = 0.0 if not rows else float(beat['start'])
        if rows and (float(beat['end']) - start < 10 or start - rows[-1][0] < 10):
            continue  # too short for a YouTube chapter: stays inside the previous one
        rows.append((start, label))
    return [f'{timestamp(s)} {label}' for s, label in rows] if len(rows) >= 3 else []


def thumbnail_prompt(context, spec, source_name=''):
    """Copy-paste prompt for the Gemini web app: the image AND the exact Vietnamese lettering."""
    headline, subline, badge = spec['headline'].strip().upper(), spec['subline'].strip().upper(), spec.get('badge', '').strip().upper()
    pattern = source_pattern(context)
    lines = []
    if pattern:
        attach = f' ({source_name})' if source_name else ''
        lines += [f'ẢNH MẪU: đính kèm ảnh thumbnail nguồn{attach} nằm cùng thư mục với file này. Bám sát ảnh mẫu về bố cục, cỡ cảnh, '
                  'vị trí nhân vật, bảng màu, kiểu chữ và đồ họa; chỉ thay nhân vật, bối cảnh và chữ theo câu chuyện bên dưới. '
                  'Không sao chép khuôn mặt, logo hay nguyên văn chữ của ảnh mẫu.', '',
                  f'Tạo 1 ảnh thumbnail YouTube tỉ lệ 16:9 (1280x720), ảnh chân thực điện ảnh, cho kênh "{context.get("channel_name", "")}".',
                  '', 'MẪU CẦN BÁM (mô tả ảnh nguồn):', pattern_block(pattern), '']
    else:
        look = design(context)
        lines += [f'Tạo 1 ảnh thumbnail YouTube tỉ lệ 16:9 (1280x720), ảnh chân thực điện ảnh, cho kênh "{context.get("channel_name", "")}".', '',
                  f'BỐ CỤC: {look["layout"]}.', f'MÀU: {look["palette"]}.', f'CẢM XÚC: {look["mood"]}.']
    lines += [f'CẢNH (câu chuyện này): {spec["scene_en"].strip()}', '',
              'CHỮ TRÊN ẢNH (in chính xác từng ký tự, đúng dấu tiếng Việt, không thêm chữ nào khác):',
              f'- Tiêu đề lớn: "{headline}"']
    if subline:
        lines.append(f'- Dòng phụ: "{subline}"')
    if badge:
        lines.append(f'- Nhãn nhỏ: "{badge}"')
    lines.append('KIỂU CHỮ: ' + (pattern['text_layout'] if pattern else look['type']) + '.')
    lines += ['', 'YÊU CẦU: gương mặt người Việt biểu cảm rõ, ánh mắt và tình huống gợi tò mò "chuyện gì đã xảy ra?"; '
              'chữ to, đọc rõ khi thu nhỏ trên điện thoại, không che mặt; chừa trống góc phải dưới (nhãn thời lượng YouTube); '
              'không logo, không watermark, không con dấu/biểu tượng cơ quan thật; độ tương phản cao.']
    return '\n'.join(lines)


def apply(context, answer):
    """Write metadata.json and upload_metadata.txt (title, description, chapters, tags, Gemini thumbnail prompt)."""
    from episode_brief import channel_hashtag
    work = Path(context['work'])
    plan = _read(work / 'content_plan.json')
    title = answer['chosen_title'].strip()[:100]
    if not title:
        raise ValueError('package: chosen_title is empty')
    channel_tag = channel_hashtag(context.get('channel_name', ''))
    hashtags = [('#' + re.sub(r'[^\w]', '', h.lstrip('#'))) for h in answer.get('hashtags', []) if h.strip('# ')]
    hashtags = ([channel_tag] + [h for h in hashtags if h.casefold() != channel_tag.casefold()])[:5]
    disclosure = answer.get('disclosure', '').strip() or 'Câu chuyện được kể lại từ video nguồn đã được cho phép; hình ảnh là stock minh họa.'
    chapter_lines = chapters(plan, answer)
    cta = f"Theo dõi {context.get('channel_name', '')} và bật chuông để không bỏ lỡ những câu chuyện tiếp theo."
    description = answer['description_hook'].strip() + '\n\n' + answer['description_body'].strip()
    full = description + ('\n\nNội dung chính:\n' + '\n'.join(chapter_lines) if chapter_lines else '') \
        + f'\n\n{cta}\n\n{disclosure}\n\n' + ' '.join(hashtags)
    basename = plan.get('output_basename', '')
    source_name = f'{basename}_source_thumbnail.jpg' if basename and context.get('source_thumbnail') else ''
    thumb = thumbnail_prompt(context, answer['thumbnail'], source_name)
    metadata = {'title': title, 'title_options': answer.get('titles', []), 'primary_keyword': answer.get('primary_keyword', ''),
                'description': description, 'description_full': full, 'chapters': chapter_lines,
                'disclosure': disclosure, 'cta': cta, 'hashtags': hashtags,
                'tags': [t.strip() for t in answer.get('tags', []) if t.strip()][:18],
                'pinned_comment': answer.get('pinned_comment', '').strip(),
                'thumbnail_text': answer['thumbnail'], 'thumbnail_prompt': thumb}
    _write(work / 'metadata.json', metadata)
    plan['title'], plan['thumbnail_hook'] = title, answer['thumbnail']['headline']
    _write(work / 'content_plan.json', plan)
    alternatives = '\n'.join(f"- [{t['style']}] {t['text']}" for t in metadata['title_options'] if t['text'].strip() != title)
    text = (f"Tiêu đề: {title}\n\nTiêu đề thay thế (A/B, dùng Test & Compare của YouTube):\n{alternatives}\n\n"
            f"Từ khóa chính: {metadata['primary_keyword']}\n\n"
            f"Mô tả (dán nguyên khối):\n{full}\n\n"
            f"Tags: {', '.join(metadata['tags'])}\n\n"
            f"Bình luận ghim:\n{metadata['pinned_comment']}\n\n"
            f"===== PROMPT THUMBNAIL — dán vào Gemini (gemini.google.com), kiểm tra lại dấu tiếng Việt trước khi dùng =====\n"
            f"{thumb}\n")
    (work / 'upload_metadata.txt').write_text(text, encoding='utf-8')
    return metadata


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
