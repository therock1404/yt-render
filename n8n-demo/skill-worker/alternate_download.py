"""Run in the downloader venv so the gateway can enforce a wall-clock deadline."""
import json
import sys
import tempfile
from pathlib import Path

from pytubefix import YouTube


def main():
    video = YouTube('https://www.youtube.com/watch?v=' + sys.argv[1])
    info = dict(title=video.title, channel=video.author, duration=video.length,
                description=video.description or '', _alternate=True)
    if len(sys.argv) > 2:
        path = Path(sys.argv[2])
        stream = video.streams.filter(progressive=True, file_extension='mp4', res='360p').first()
        if not stream:
            raise RuntimeError('No progressive 360p MP4 available')
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            output = Path(stream.download(output_path=temp, filename='video.mp4', timeout=30, max_retries=2))
            if output.stat().st_size < 1_000_000:
                raise RuntimeError('Incomplete MP4')
            output.replace(path)
    print(json.dumps(info, ensure_ascii=True))


if __name__ == '__main__':
    main()
