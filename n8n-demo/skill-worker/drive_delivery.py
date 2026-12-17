"""Google Drive delivery through the user's rclone OAuth remote."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

TOOLS = Path(__file__).resolve().parents[2] / 'tools'


def drive_config():
    """Match setup/drive.ps1 even when the worker predates the new client file."""
    folder = Path(os.environ['LOCALAPPDATA']) / 'yt-render'
    path = TOOLS.parent / 'drive-client.json'
    if not path.is_file():
        path = folder / 'drive-client.json'
    if not path.is_file():
        if (TOOLS.parent / 'setup/drive-client.json.enc').is_file():
            raise ValueError('Chạy setup\\drive.ps1 để mở khóa OAuth và đăng nhập Google Drive.')
        return [], None
    try:
        client = json.loads(path.read_text(encoding='utf-8-sig'))['installed']
        ident, secret = client['client_id'], client['client_secret']
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com', ident) or not secret:
            raise ValueError
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError('drive-client.json phải là OAuth Desktop app của Google') from exc
    config = folder / f'drive-{ident}.conf'
    if not config.is_file():
        raise ValueError('Chưa kết nối Drive riêng. Chạy setup\\drive.ps1 để đăng nhập.')
    return ['--config', str(config)], {**os.environ, 'RCLONE_CONFIG_GDRIVE_CLIENT_ID': ident,
                                     'RCLONE_CONFIG_GDRIVE_CLIENT_SECRET': secret}


def folder_id(value):
    if not value:
        return ''
    url = urlsplit(str(value).strip())
    match = re.fullmatch(r'/drive/(?:u/\d+/)?folders/([\w-]{10,})/?', url.path, re.ASCII)
    if url.scheme != 'https' or url.netloc != 'drive.google.com' or not match:
        raise ValueError('Cần URL thư mục https://drive.google.com/drive/folders/…')
    return match[1]


def run(folder, *args):
    if not re.fullmatch(r'[\w-]{10,}', folder, re.ASCII):
        raise ValueError('ID thư mục Drive không hợp lệ')
    exe = next(TOOLS.glob('rclone-v*-windows-amd64/rclone.exe'), None) or shutil.which('rclone')
    if not exe:
        raise ValueError('Cần cài rclone và kết nối Google Drive với tên gdrive')
    options, env = drive_config()
    result = subprocess.run([str(exe), *args, *options, '--drive-root-folder-id', folder, '--ask-password=false',
                             '--retries', '3', '--log-level', 'ERROR'], capture_output=True,
                            env=env,
                            encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW,
                            timeout=14400 if args[0] == 'copyto' else 90)
    if result.returncode:
        raise RuntimeError('Google Drive: kiểm tra kết nối rclone gdrive và quyền thư mục. ' + result.stderr[-400:])
    return result.stdout


def check_remote(folder):
    remotes = run(folder, 'listremotes', '--long').splitlines()
    if not any(re.fullmatch(r'gdrive:\s+drive', line.strip()) for line in remotes):
        raise ValueError('Hãy chạy rclone config và kết nối Google Drive với tên gdrive')
    # Listing forces a Drive API request even when rclone synthesizes root metadata.
    run(folder, 'lsf', 'gdrive:', '--max-depth', '1', '--dirs-only')
    root = json.loads(run(folder, 'lsjson', 'gdrive:', '--stat'))
    if not root.get('IsDir') or root.get('ID') not in (None, '', folder):
        raise ValueError('Không xác minh được thư mục Drive')


def upload(path, folder):
    check_remote(folder)
    with path.open('rb') as stream:
        md5 = hashlib.file_digest(stream, 'md5').hexdigest()
    dest = 'gdrive:' + path.name
    run(folder, 'copyto', str(path), dest, '--immutable', '--checksum')
    item = json.loads(run(folder, 'lsjson', dest, '--stat', '--hash', '--hash-type', 'md5'))
    if (not item.get('ID') or item.get('Name') != path.name or item.get('Size') != path.stat().st_size
            or item.get('Hashes', {}).get('md5') != md5):
        raise ValueError('ZIP trên Drive chưa khớp, giữ bản local')
    return {'url': 'https://drive.google.com/file/d/' + item['ID'] + '/view',
            'folder': folder, 'md5': md5, 'size': item['Size']}
