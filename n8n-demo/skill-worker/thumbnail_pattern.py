"""Describe the source video's thumbnail as a reusable template (the proven, SEO-friendly one).

One multimodal Gemini API call reads the source thumbnail image and returns a structured pattern. packaging.py
then builds the Gemini-web thumbnail prompt from this pattern so the new thumbnail follows the same composition,
colours and lettering style. Any failure returns None: packaging falls back to a generic layout and QC reports it.
"""
import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import ai_providers

PATTERN_FILE = 'thumbnail_pattern.json'
ENDPOINT = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
TEXT = {'type': 'string'}
SCHEMA = {
    'type': 'object',
    'required': ['composition', 'subject', 'background', 'palette', 'text_layout', 'graphics', 'mood', 'click_drivers',
                 'sample_text', 'headline_words', 'subline_words'],
    'properties': {
        'composition': TEXT,   # frame split, where the subject sits, shot size, angle, depth
        'subject': TEXT,       # who/what is shown, expression, gaze, pose (no names)
        'background': TEXT,    # setting, blur, lighting
        'palette': TEXT,       # dominant colours, accent colour, contrast level
        'text_layout': TEXT,   # number of lines, position, case, font style, colour, outline/shadow, plates
        'graphics': TEXT,      # arrows, circles, badges, icons, borders, or "none"
        'mood': TEXT,
        'click_drivers': TEXT,  # why this thumbnail earns clicks (curiosity gap, emotion, contrast...)
        'sample_text': TEXT,   # exact lettering seen, so it is NOT reused
        'headline_words': {'type': 'integer'},
        'subline_words': {'type': 'integer'},
    },
}
INSTRUCTION = (
    'You analyse one YouTube thumbnail that performs well in search and recommendations. Describe it as a reusable '
    'template that a designer could reproduce with a different person, scene and wording. Write short, concrete English '
    'phrases, no names of real people. Report the exact lettering in sample_text and the word counts of the main '
    'headline (headline_words) and of any second line (subline_words, 0 if none).')


def pattern_path(work):
    return Path(work) / PATTERN_FILE


def load(work):
    path = pattern_path(work)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get('composition') else None


def _post(model, key, body):
    request = urllib.request.Request(ENDPOINT.format(model=model), data=json.dumps(body).encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def analyze(image, post=None):
    """Return the pattern dict for the image, or raise RuntimeError with the reason."""
    image = Path(image)
    config = ai_providers.load_config()['providers'].get('gemini', {})
    key = os.environ.get(config.get('api_key_env') or 'GEMINI_API_KEY', '')
    if not key:
        raise RuntimeError('chưa có GEMINI_API_KEY để phân tích thumbnail nguồn')
    body = {'contents': [{'parts': [{'text': INSTRUCTION},
                                    {'inline_data': {'mime_type': 'image/jpeg',
                                                     'data': base64.b64encode(image.read_bytes()).decode()}}]}],
            'generationConfig': {'responseMimeType': 'application/json', 'responseSchema': SCHEMA, 'temperature': 0.2}}
    errors = []
    for model in [config.get('model')] + list(config.get('fallback_models', [])):
        if not model:
            continue
        try:
            answer = (post or _post)(model, key, body)
            text = answer['candidates'][0]['content']['parts'][0]['text']
            value = json.loads(text)
            if isinstance(value, dict) and value.get('composition') and value.get('text_layout'):
                return value
            errors.append(f'{model}: thiếu trường mẫu')
        except (urllib.error.URLError, KeyError, IndexError, ValueError, OSError) as exc:
            errors.append(f'{model}: {str(exc)[:120]}')
    raise RuntimeError('; '.join(errors) or 'không có model Gemini nào được cấu hình')


def ensure(context, post=None):
    """Analyse the source thumbnail once per run. Returns the pattern or None (with a reason in the note file)."""
    work = Path(context['work'])
    cached = load(work)
    if cached:
        return cached
    image = Path(context.get('source_thumbnail') or '')
    if not image.is_file():
        return None
    try:
        value = analyze(image, post)
    except RuntimeError as exc:
        (work / 'thumbnail_pattern_error.txt').write_text(str(exc), encoding='utf-8')
        return None
    pattern_path(work).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    return value
