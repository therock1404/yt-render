"""Chuyen ban export tho cua n8n thanh du lieu seed trong setup/ (khong kem du lieu rieng)."""
import json
import pathlib
import sqlite3
import sys

# Chua du lieu kenh viet cung / dung tai khoan Google rieng.
SKIP = {'Qs91t0HUF5WQyXBs', 'ytApiTest0000001'}
PRIVATE_KEYS = ('shared', 'pinData', 'staticData', 'activeVersion', 'activeVersionId')

source, database = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
setup = pathlib.Path(__file__).resolve().parent
target = setup / 'workflows'

workflows = [json.loads(f.read_text(encoding='utf-8')) for f in sorted(source.glob('*.json'))]
workflows = [w for w in workflows if w['id'] not in SKIP]
if not workflows:
    sys.exit('Khong co workflow nao de ghi')

target.mkdir(exist_ok=True)
for old in target.glob('*.json'):
    old.unlink()
active = []
for workflow in workflows:
    if workflow.get('active'):
        active.append(workflow['id'])
    for key in PRIVATE_KEYS:
        workflow.pop(key, None)
    workflow['active'] = False
    for node in workflow['nodes']:
        node.pop('credentials', None)
    (target / f"{workflow['id']}.json").write_text(
        json.dumps(workflow, ensure_ascii=False, indent=2), encoding='utf-8')
(setup / 'active-workflows.txt').write_text('\n'.join(active) + '\n', encoding='ascii')

# Chi doc cau truc bang, khong doc dong du lieu.
db = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
tables = [{'id': table_id, 'name': name, 'columns': [
    {'name': column, 'type': kind} for column, kind in db.execute(
        'select name, type from data_table_column where dataTableId = ? order by "index"', (table_id,))]}
    for table_id, name in db.execute('select id, name from data_table')]
(setup / 'data-tables.json').write_text(json.dumps(tables, indent=2), encoding='utf-8')
print(f'Da ghi {len(workflows)} workflow ({len(active)} active), {len(tables)} Data Table')
