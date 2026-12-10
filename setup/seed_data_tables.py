"""Tao cac Data Table rong, giu nguyen ID de workflow khong phai chon lai bang.

n8n khong co lenh CLI cho Data Table nen ghi truc tiep vao SQLite. Chi chay khi n8n dang tat.
"""
import json
import pathlib
import secrets
import sqlite3
import sys

SQL_TYPES = {'string': 'TEXT', 'number': 'REAL', 'boolean': 'BOOLEAN', 'date': 'DATETIME'}
NOW = "DATETIME NOT NULL DEFAULT (STRFTIME('%Y-%m-%d %H:%M:%f', 'NOW'))"

db = sqlite3.connect(sys.argv[1])
tables = json.loads(pathlib.Path(__file__).with_name('data-tables.json').read_text(encoding='utf-8'))
project = db.execute("select id from project where type = 'personal'").fetchone()[0]
with db:
    for table in tables:
        if db.execute('select 1 from data_table where id = ?', (table['id'],)).fetchone():
            continue
        db.execute('insert into data_table (id, name, projectId) values (?, ?, ?)',
                   (table['id'], table['name'], project))
        columns = []
        for index, column in enumerate(table['columns']):
            db.execute('insert into data_table_column (id, name, type, "index", dataTableId) values (?, ?, ?, ?, ?)',
                       (secrets.token_urlsafe(12), column['name'], column['type'], index, table['id']))
            columns.append(f'"{column["name"]}" {SQL_TYPES[column["type"]]}')
        db.execute(f'create table "data_table_user_{table["id"]}" (id integer primary key not null, '
                   f'{", ".join(columns)}, createdAt {NOW}, updatedAt {NOW})')
        print('Da tao Data Table:', table['id'])
db.close()
