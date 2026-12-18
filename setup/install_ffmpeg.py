"""Choose a working FFmpeg pair during Windows setup."""
import ctypes
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

TOOLS = ('ffmpeg.exe', 'ffprobe.exe')


def driver_api():
    try:
        dll = ctypes.WinDLL('nvEncodeAPI64.dll', winmode=0x800)  # System32
        version = ctypes.c_uint()
        if dll.NvEncodeAPIGetMaxSupportedVersion(ctypes.byref(version)) == 0:
            return version.value >> 4, version.value & 15
    except (OSError, AttributeError):
        pass
    return None


def works(exe, *args):
    try:
        result = subprocess.run([str(exe), *args], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=25)
        if result.returncode:
            print(result.stderr.decode(errors='replace')[:400])
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(exc)
        return False


def encode(folder, codec):
    return works(folder / 'ffmpeg.exe', '-v', 'error', '-f', 'lavfi',
                 '-i', 'color=black:s=1920x1080:r=30:d=1', '-c:v', codec,
                 '-preset', 'p5' if codec == 'h264_nvenc' else 'ultrafast', '-f', 'null', '-')


def download(url, folder):
    folder.mkdir()
    archive = folder / 'build.zip'
    with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as out:
        shutil.copyfileobj(response, out)
    with zipfile.ZipFile(archive) as package:
        prefix = next(n.removesuffix('ffmpeg.exe') for n in package.namelist() if n.endswith('/bin/ffmpeg.exe'))
        for tool in TOOLS:
            with package.open(prefix + tool) as src, (folder / tool).open('wb') as dst:
                shutil.copyfileobj(src, dst)


def install_pair(folder, studio):
    if folder == studio:
        return
    # Same-volume replacement with rollback if a running process locks an executable.
    with tempfile.TemporaryDirectory(dir=studio) as temp:
        stage = Path(temp)
        for tool in TOOLS:
            shutil.copyfile(folder / tool, stage / tool)
        replaced = []
        try:
            for tool in TOOLS:
                target = studio / tool
                backup = stage / (tool + '.old')
                if target.exists():
                    target.replace(backup)
                replaced.append((target, backup))
                (stage / tool).replace(target)
        except OSError:
            for target, backup in reversed(replaced):
                if backup.exists():
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise


def select(studio, temp):
    api = driver_api()
    print('NVIDIA driver NVENC API:', '%d.%d' % api if api else 'unavailable')
    builds = {'installed': None}
    latest = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
    releases = 'https://github.com/GyanD/codexffmpeg/releases/download'
    if not api or api > (12, 1):
        builds['latest'] = latest
        versions = ['8.0', '7.1.1', '6.1.1', '5.1.2']
    else:
        versions = ['6.1.1', '5.1.2']
    for v in versions:
        builds[v] = f'{releases}/{v}/ffmpeg-{v}-essentials_build.zip'
    builds.setdefault('latest', latest)
    fallback = None
    for label, url in builds.items():
        folder = temp / label if url else studio
        if url:
            print('Downloading FFmpeg', label, flush=True)
            try:
                download(url, folder)
            except (OSError, zipfile.BadZipFile, KeyError, StopIteration) as exc:
                print('Skipping unavailable build:', exc)
                continue
        if not all((folder / name).is_file() for name in TOOLS):
            continue
        if not works(folder / 'ffprobe.exe', '-version') or not encode(folder, 'libx264'):
            continue
        fallback = fallback or folder
        if not api:
            break
        if encode(folder, 'h264_nvenc'):
            install_pair(folder, studio)
            print('FFmpeg', label, 'H.264 NVENC available')
            return
    if not fallback:
        raise RuntimeError('No working FFmpeg/FFprobe pair available')
    install_pair(fallback, studio)
    print('NVENC unavailable. Using CPU fallback (libx264).')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        select(Path(sys.argv[1]), Path(temp))
