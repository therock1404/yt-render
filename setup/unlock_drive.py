"""Unlock the bundled OAuth desktop client once per Windows user."""
import base64
import getpass
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HEADER = b'YTDRIVE1\0'


def unlock():
    folder = Path(os.environ['LOCALAPPDATA']) / 'yt-render'
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / 'drive-client.json'
    if destination.exists():
        return
    blob = Path(__file__).with_name('drive-client.json.enc').read_bytes()
    if not blob.startswith(HEADER) or len(blob) <= len(HEADER) + 28:
        raise SystemExit('Invalid encrypted Drive client file.')
    repo_key = Path(__file__).resolve().parents[1] / 'drive-client.key'
    encoded = ''
    for key_file in (repo_key, folder / 'drive-client.key'):
        if key_file.is_file():
            encoded = key_file.read_text(encoding='utf-8-sig').strip()
            if encoded and not encoded.startswith('#'):
                break
            encoded = ''
    if not encoded:
        encoded = getpass.getpass('Paste the private key from drive-client.key (hidden): ')
    try:
        key = base64.b64decode(encoded.strip(), validate=True)
        if len(key) != 32:
            raise ValueError
        offset = len(HEADER)
        plaintext = AESGCM(key).decrypt(blob[offset:offset + 12], blob[offset + 12:], HEADER)
        client = json.loads(plaintext)['installed']
        if not client['client_id'] or not client['client_secret']:
            raise ValueError
    except (InvalidTag, ValueError, TypeError, KeyError):
        raise SystemExit('Incorrect Drive key or damaged file. Check drive-client.key and retry.') from None
    # Exclusive creation keeps an existing local OAuth client intact.
    with destination.open('xb') as output:
        output.write(plaintext)


if __name__ == '__main__':
    unlock()
