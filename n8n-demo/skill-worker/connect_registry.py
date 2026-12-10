"""Historical JSON migration, retained for reference. Do not run after Data Table migration."""
import json
import sqlite3
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
OUT = BASE / 'n8n-demo/workflows'
DB = BASE / 'n8n-data/.n8n/database.sqlite'
API = 'http://127.0.0.1:9281'


def live(workflow_id):
    with sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute('select * from workflow_entity where id=?', (workflow_id,)).fetchone()
    return {k: json.loads(row[k]) if k in ('nodes', 'connections', 'settings', 'nodeGroups') else row[k]
            for k in ('id', 'name', 'nodes', 'connections', 'settings', 'nodeGroups')}


def node(name, kind, parameters, position, version=1):
    return {'id': str(uuid.uuid4()), 'name': name, 'type': 'n8n-nodes-base.' + kind,
            'typeVersion': version, 'parameters': parameters, 'position': position}


def http(name, path, position):
    return node(name, 'httpRequest', {'url': API + path, 'options': {'timeout': 15000}}, position, 4.5)


def edge(flow, source, target, output=0):
    main = flow['connections'].setdefault(source, {'main': []})['main']
    while len(main) <= output:
        main.append([])
    main[output].append({'node': target, 'type': 'main', 'index': 0})


def condition(name, expression, position):
    return node(name, 'if', {'conditions': {'options': {'caseSensitive': True, 'typeValidation': 'strict'},
                'conditions': [{'leftValue': expression, 'rightValue': True,
                'operator': {'type': 'boolean', 'operation': 'true', 'singleValue': True}}],
                'combinator': 'and'}, 'options': {}}, position, 2.4)


def save(flow, filename):
    flow['active'] = False
    (OUT / filename).write_text(json.dumps(flow, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def production():
    f = live('EWFBQyzx4OKMoLPu')
    if any(n['name'] == 'Đọc kênh từ danh sách chung' for n in f['nodes']):
        raise RuntimeError('Registry integration is already installed')
    selected = next(n for n in f['nodes'] if n['name'] == 'Chọn kênh và video nguồn')
    selected['parameters']['assignments']['assignments'] = [
        {'id': k, 'name': k, 'value': v, 'type': 'string'} for k, v in
        [('channel_key', ''), ('episode', ''), ('source_file', ''), ('revision', '1')]]
    selected['notes'] = 'Chọn kênh bằng tên tại http://127.0.0.1:9281/channels/manage; hoặc điền channel_key từ GET /channels. Không nhập số slot.'
    resolve = http('Đọc kênh từ danh sách chung', '/channels/resolve', [480, 0])
    resolve['parameters'].update(method='POST', sendBody=True, contentType='json', specifyBody='json', jsonBody='={{ JSON.stringify($json) }}')
    webhook = node('Chọn kênh từ bảng quản lý', 'webhook', {
        'httpMethod': 'POST', 'path': 'youtube-produce', 'responseMode': 'responseNode',
        'options': {'ipWhitelist': '127.0.0.1,::1,::ffff:127.0.0.1'}}, [0, -300], 2.1)
    webhook['webhookId'] = str(uuid.uuid4())
    normalize = node('Kiểm tra yêu cầu từ bảng quản lý', 'code', {'jsCode': '''const b = $json.body;
if (!b || typeof b !== 'object' || typeof b.channel_key !== 'string' || !b.channel_key.trim()) throw new Error('Choose channel_key from the shared list');
if (!/^Video\\d{2,4}$/.test(b.episode || '')) throw new Error('Choose episode VideoNN');
if (b.dry_run !== true && b.confirm_start !== true) throw new Error('Confirm production before starting');
return [{json:{channel_key:b.channel_key,episode:b.episode,source_file:b.source_file||'',revision:b.revision||'1',dry_run:b.dry_run===true,confirm_start:b.confirm_start===true,request_source:'picker'}}];'''}, [240, -300], 2)
    dry = condition('Chỉ kiểm tra lựa chọn', '={{ $json.dry_run }}', [720, 0])
    picker = condition('Yêu cầu từ bảng quản lý', "={{ $json.request_source === 'picker' }}", [960, 80])
    check = node('Trả kết quả đối chiếu kênh', 'respondToWebhook', {'respondWith': 'json',
        'responseBody': '={{ JSON.stringify({status:"checked",channel_key:$json.channel_key,channel_name:$json.name,episode:$json.episode,registry_version:$json.registry_version,production_started:false}) }}',
        'options': {'responseCode': 200}}, [960, -200], 1.5)
    accepted = node('Xác nhận đã nhận yêu cầu tạo video', 'respondToWebhook', {'respondWith': 'json',
        'responseBody': '={{ JSON.stringify({status:"accepted",channel_key:$json.channel_key,channel_name:$json.name,episode:$json.episode,execution_id:$execution.id}) }}',
        'options': {'responseCode': 202}}, [1200, -60], 1.5)
    f['nodes'].extend([resolve, webhook, normalize, dry, picker, check, accepted])
    intake = 'Kiểm tra nguồn và mở hồ sơ sản xuất'
    f['connections'][selected['name']] = {'main': []}
    for source, target, output in [(selected['name'], resolve['name'], 0), (webhook['name'], normalize['name'], 0),
        (normalize['name'], resolve['name'], 0), (resolve['name'], dry['name'], 0),
        (dry['name'], check['name'], 0), (dry['name'], picker['name'], 1),
        (picker['name'], accepted['name'], 0), (picker['name'], intake, 1), (accepted['name'], intake, 0)]:
        edge(f, source, target, output)
    next(n for n in f['nodes'] if n['name'] == intake)['position'] = [1440, 80]
    note = next(n for n in f['nodes'] if n['type'].endswith('.stickyNote'))
    note['parameters']['content'] = '''## Danh sách kênh dùng chung
Mở http://127.0.0.1:9281/channels/manage để chọn kênh bằng tên và nhập tập/nguồn.
Kiểm tra lựa chọn chỉ đọc registry qua n8n; không gọi AI hoặc render.
Chạy tạo video cần đánh dấu xác nhận. Theo dõi kết quả trong Executions.
Chạy thủ công: điền channel_key và episode trong Chọn kênh và video nguồn.
Registry: List_channel/channel-registry.json. GET /channels trả danh sách; mọi lựa chọn được đối chiếu lại trước intake.
4 bước sản xuất và quy tắc skill giữ nguyên. Không upload/publish YouTube.
Khởi động: Start-VideoWorkflow.ps1.'''
    note['parameters'].update(height=420, width=720)
    group = f['nodeGroups'][0]
    group['nodeIds'].extend(n['id'] for n in [resolve, normalize, dry, picker, check, accepted])
    group['description'] = 'Chọn channel_key từ registry dùng chung; kiểm tra lựa chọn hoặc tiếp nhận tập đã xác nhận.'
    save(f, '05-video-story-producer.json')
    sdk(f)


def sdk(flow):
    """Keep the editable SDK source aligned with the importable workflow."""
    def js(value):
        if isinstance(value, str) and value.startswith('='):
            return 'expr(' + json.dumps(value[1:], ensure_ascii=False) + ')'
        if isinstance(value, dict):
            return '{' + ','.join(json.dumps(k) + ':' + js(v) for k, v in value.items()) + '}'
        if isinstance(value, list):
            return '[' + ','.join(map(js, value)) + ']'
        return json.dumps(value, ensure_ascii=False)
    lines = ["import {workflow,node,trigger,expr} from '@n8n/workflow-sdk';"]
    aliases = {}
    for i, n in enumerate(flow['nodes']):
        alias = f'n{i}'
        aliases[n['name']] = alias
        config = {k: v for k, v in n.items() if k not in ('type', 'typeVersion', 'position')}
        kind = 'trigger' if n['type'].endswith(('.manualTrigger', '.webhook')) else 'node'
        lines.append(f'const {alias}={kind}({{type:{js(n["type"])},version:{n["typeVersion"]},config:{js(config)}}});')
    lines.append(f'const flow=workflow({js(flow["id"])},{js(flow["name"])});')
    lines += [f'flow.add({a});' for a in aliases.values()]
    for source, connections in flow['connections'].items():
        for index, targets in enumerate(connections.get('main', [])):
            for target in targets:
                lines.append(f'{aliases[source]}.output({index}).to({aliases[target["node"]]});')
    ids = {n['id']: aliases[n['name']] for n in flow['nodes']}
    for group in flow.get('nodeGroups') or []:
        lines.append(f'flow.group({js(group["name"])},[{",".join(ids[i] for i in group["nodeIds"])}],{{description:{js(group.get("description", ""))}}});')
    lines.append('export default flow;')
    (OUT / '05-video-story-producer.sdk.js').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def setup_and_monitor():
    setup = live('Tq5lR0ifGWqw3u2J')
    trigger = setup['nodes'][0]
    selected = node('Chọn channel_key', 'set', {'mode': 'manual', 'assignments': {'assignments': [
        {'id': 'key', 'name': 'channel_key', 'value': '', 'type': 'string'}]}, 'options': {}}, [240, 240], 3.5)
    read = http('Đọc hồ sơ từ danh sách chung', '/channels/={{ $json.channel_key }}', [480, 240])
    read['parameters']['url'] = '=http://127.0.0.1:9281/channels/{{ encodeURIComponent($json.channel_key) }}'
    prepare = node('Chuẩn bị hồ sơ thiết lập kênh', 'code', {'jsCode': '''const c=$json;
if(!c.channel_key) throw new Error('Choose a channel_key from the shared list');
return [{json:{channel:c,descriptionDraft:c.description,setupChecklist:['Xác nhận đúng tài khoản trong YouTube Studio','Tạo kênh thủ công nếu chưa có','Dùng logo/banner và hồ sơ của kênh đã chọn','Lưu youtube_channel_id và youtube_handle tại bảng quản lý chung','Kết nối OAuth trong n8n và xác minh đúng channel ID'],management_url:'http://127.0.0.1:9281/channels/manage'}}];'''}, [720, 240], 2)
    setup['nodes'] = [trigger, selected, read, prepare]
    setup['connections'] = {}
    for a, b in zip(setup['nodes'], setup['nodes'][1:]): edge(setup, a['name'], b['name'])
    setup['nodeGroups'] = []
    save(setup, '01-channel-setup.json')
    monitor = live('hzN6lxY2ljLwoU8X')
    original = monitor['nodes']
    read = http('Đọc danh sách kênh dùng chung', '/channels', [230, 260])
    original[1]['parameters']['jsCode'] = '''const end=new Date(); const start=new Date(end); start.setUTCDate(start.getUTCDate()-28);
return $json.channels.filter(c=>c.monitor_enabled&&c.youtube_channel_id).map(c=>({json:{...c,channelKey:c.channel_key,channelId:c.youtube_channel_id,period:{startDate:start.toISOString().slice(0,10),endDate:end.toISOString().slice(0,10)},metrics:['views','estimatedMinutesWatched','averageViewDuration','subscribersGained','subscribersLost'],dashboardState:'requires verified Analytics OAuth',note:'Read from shared registry; no analytics values are fabricated.'}}));'''
    monitor['nodes'].insert(1, read)
    monitor['connections'][original[0]['name']] = {'main': []}
    edge(monitor, original[0]['name'], read['name'])
    edge(monitor, read['name'], original[2]['name'])
    save(monitor, '03-monitor-channels.json')


if __name__ == '__main__':
    raise SystemExit('This JSON migration is retired. YouTube Channel Registry in n8n Data Table is now the only source; use the current workflow exports.')
