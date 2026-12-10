import os, sys, time, traceback
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEventLoop, QTimer

ROOT = Path(r'C:\Users\PC\Desktop\Youtube')
CHANNEL = ROOT / 'List_channel' / 'kênh 1'
TOOL = ROOT / 'tools' / 'VideoRemakerStudio'
sys.path.insert(0, str(TOOL))
os.chdir(TOOL)
from gui.pipeline_worker import PipelineWorker
from core.cpu_limit import apply_cpu_limit

LOG = CHANNEL / 'projects' / 'render_batch_video03_11.log'
STATUS = CHANNEL / 'projects' / 'render_queue_status.txt'

def log(msg):
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    with LOG.open('a', encoding='utf-8') as f: f.write(f'[{stamp}] {msg}\n')
    STATUS.write_text(f'[{stamp}] {msg}', encoding='utf-8')
    print(msg, flush=True)

app = QApplication.instance() or QApplication([])
apply_cpu_limit(65)
for n in range(3, 12):
    project = CHANNEL / 'projects' / f'Video{n:02d}'
    source = project / 'inputs' / 'story_source.mp4'
    output = project / 'inputs' / 'story_source_reup.mp4'
    final = project / 'deliverables' / f'NhaMinhHaiNoi_Video{n:02d}.mp4'
    qc = project / 'working' / 'qc_report.txt'
    if final.exists() and qc.exists():
        log(f'SKIP Video{n:02d}: final output already QC passed')
        continue
    if not source.exists():
        log(f'SKIP Video{n:02d}: source missing'); continue
    if output.exists() and output.stat().st_size > 50_000_000:
        log(f'SKIP Video{n:02d}: output already exists ({output.stat().st_size} bytes)'); continue
    bg = project / 'footage'
    cfg = {
        'output_dir': str(project / 'deliverables'),
        'background_videos_dir': str(bg),
        'bg_random_segments': True,
        'output_4k': False,
        'export_quality': 'standard',
        'pitch_shift': 0,
        'speed_factor': 1.0,
        'audio_volume': 100,
        'run_whisper': True,
        'whisper_model': 'large-v3-turbo',
        'whisper_device': 'cuda',
    }
    log(f'START Video{n:02d}: source={source}; background={bg}')
    worker = PipelineWorker([{'row_index': 0, 'video_path': str(source)}], cfg)
    def on_log(message, p=project):
        with (p / 'working' / 'vrs_render.log').open('a', encoding='utf-8') as f: f.write(message + '\n')
        print(message, flush=True)
    worker.log_signal.connect(on_log)
    loop = QEventLoop()
    worker.finished_signal.connect(loop.quit)
    worker.start()
    while worker.isRunning():
        app.processEvents()
        loop.processEvents()
        time.sleep(0.25)
    app.processEvents()
    if output.exists() and output.stat().st_size > 50_000_000:
        log(f'FINISHED Video{n:02d}: {output.stat().st_size} bytes')
    else:
        log(f'FAILED Video{n:02d}: no full output; stop batch to avoid silent bad renders')
        break
log('BATCH END')


