"""Local, allowlisted VRS job bridge. No shell commands or arbitrary paths from HTTP."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parents[2]
CHANNELS = BASE / "List_channel"
TOOL = (BASE / "tools" / "VideoRemakerStudio").resolve()
PYTHON = TOOL / "python" / "python.exe"
FFMPEG = TOOL / "ffmpeg.exe"
FFPROBE = TOOL / "ffprobe.exe"
STATE = Path(__file__).parent / "jobs"
PORT = 9280
LOCK = threading.Lock()
RUNNING = None
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def inside(path, root):
    path = path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Path is outside the selected channel")
    return path


def run(args, timeout=60, **kw):
    return subprocess.run([str(x) for x in args], check=True, timeout=timeout,
                          creationflags=HIDDEN, **kw)


def process_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def probe(path):
    return json.loads(run([FFPROBE, "-v", "error", "-show_format", "-show_streams",
                           "-of", "json", path], capture_output=True, text=True,
                          encoding="utf-8").stdout)


def prepare(data):
    slot = str(data.get("channel", "1"))
    episode = str(data.get("episode", "Video11"))
    mode = data.get("mode", "preview")
    if not re.fullmatch(r"(?:[1-9]|10)", slot) or not re.fullmatch(r"Video\d{2,4}", episode):
        raise ValueError("Use channel 1..10 and an episode such as Video11")
    if mode not in ("preview", "full"):
        raise ValueError("mode must be preview or full")
    seconds = int(data.get("preview_seconds", 12))
    start = float(data.get("preview_start", 60))
    if not 5 <= seconds <= 60 or not 0 <= start <= 86400:
        raise ValueError("preview_seconds must be 5..60; preview_start must be 0..86400")
    channel = inside(CHANNELS / f"kênh {slot}", CHANNELS)
    project = inside(channel / "projects" / episode, channel)
    profile = channel / "channel_profile.md"
    manifest_path = project / "working" / "project_manifest.json"
    if not profile.is_file() or not manifest_path.is_file():
        raise ValueError("Missing channel_profile.md or working/project_manifest.json")
    manifest = read(manifest_path)
    if "user-confirmed" not in manifest.get("rights_status", "").lower():
        raise ValueError("Episode manifest needs the recorded source permission status")
    source = project / "inputs" / "story_source.mp4"
    if not source.is_file():
        source = inside(Path(manifest.get("source_library_path", "")), channel)
    if not source.is_file():
        raise ValueError("Source media is absent; completed episodes are not rendered again")
    source = inside(source, channel)
    footage = inside(project / "footage", channel)
    clips = sorted(footage.glob("*.mp4"))
    if not clips or not (footage / "SOURCES.md").is_file():
        raise ValueError("Prepare footage/*.mp4 and footage/SOURCES.md first")
    for clip in clips:
        inside(clip, channel)
    template = project / "inputs" / "template_story_source.json"
    if not template.is_file():
        raise ValueError("Missing inputs/template_story_source.json")
    for executable in (PYTHON, FFMPEG, FFPROBE):
        if not executable.is_file():
            raise ValueError(f"Missing executable: {executable.name}")
    if manifest.get("status") == "rendered_and_qc_passed" and mode == "full":
        raise ValueError("Episode already passed QC; choose an unrendered episode")
    media = probe(source)
    duration = float(media["format"]["duration"])
    if mode == "preview" and start + seconds > duration:
        raise ValueError("Preview range exceeds source duration")
    size = source.stat().st_size
    required = 2 * 1024**3 if mode == "preview" else max(15 * 1024**3, size * 8)
    if shutil.disk_usage(project).free < required:
        raise ValueError("Insufficient disk space for this render")
    spec = {"channel": slot, "episode": episode, "mode": mode,
            "preview_seconds": seconds, "preview_start": start,
            "source": str(source), "project": str(project), "profile": str(profile),
            "template": str(template), "footage": str(footage),
            "source_duration": duration, "footage_count": len(clips),
            "title": manifest.get("episode_title_draft", episode),
            "source_id": manifest.get("source_id", ""),
            "source_size": size, "source_mtime": source.stat().st_mtime_ns,
            "template_hash": hashlib.sha256(template.read_bytes()).hexdigest(),
            "footage_signature": [(c.name, c.stat().st_size, c.stat().st_mtime_ns) for c in clips],
            "bridge_version": 1}
    spec["job_id"] = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:24]
    return spec


def get_job(job_id):
    if not re.fullmatch(r"[a-f0-9]{24}", job_id):
        raise ValueError("Invalid job id")
    path = STATE / f"{job_id}.json"
    if not path.is_file():
        raise FileNotFoundError("Job not found")
    value = read(path)
    value["terminal"] = value["status"] in ("succeeded", "failed", "interrupted")
    return value


def update_job(job_id, **fields):
    path = STATE / f"{job_id}.json"
    value = read(path)
    value.update(fields, updated_at=now())
    save(path, value)
    return value


def process_job(spec):
    global RUNNING
    job_id = spec["job_id"]
    work = Path(spec["project"]) / "working" / "n8n" / job_id
    work.mkdir(parents=True, exist_ok=True)
    log_path = work / "worker.log"
    try:
        update_job(job_id, status="running", log_path=str(log_path), work_dir=str(work))
        spec_path = work / "job.json"
        save(spec_path, spec)
        with log_path.open("a", encoding="utf-8") as log:
            result = subprocess.Popen([str(PYTHON), "-u", str(Path(__file__).resolve()),
                                       "--run", str(spec_path)], cwd=work,
                                      stdout=log, stderr=log, creationflags=HIDDEN,
                                      env={**os.environ, "PYTHONIOENCODING": "utf-8",
                                           "QT_QPA_PLATFORM": "offscreen"})
            update_job(job_id, render_pid=result.pid)
            deadline = time.monotonic() + (1800 if spec["mode"] == "preview" else 43200)
            while result.poll() is None:
                if time.monotonic() > deadline:
                    subprocess.run(["taskkill", "/PID", str(result.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=HIDDEN)
                    result.wait(timeout=30)
                    raise RuntimeError("Render exceeded its time limit; see worker.log")
                progress_path = work / "progress.json"
                if progress_path.is_file():
                    progress = read(progress_path)
                    update_job(job_id, progress=progress)
                time.sleep(2)
        if result.returncode != 0:
            raise RuntimeError(f"VRS exited with code {result.returncode}; see {log_path}")
        outcome = read(work / "result.json")
        update_job(job_id, status="succeeded", result=outcome, progress={"percent": 100, "stage": "Technical QC passed"})
    except Exception as exc:
        update_job(job_id, status="failed", error=str(exc))
        with log_path.open("a", encoding="utf-8") as log:
            log.write(traceback.format_exc())
    finally:
        with LOCK:
            RUNNING = None


def submit(data):
    global RUNNING
    spec = prepare(data)
    job_id = spec["job_id"]
    with LOCK:
        if (STATE / f"{job_id}.json").exists():
            existing = get_job(job_id)
            if existing["status"] in ("queued", "running"):
                return existing
            if existing["status"] == "succeeded" and Path(existing["result"]["video"]).is_file():
                return existing
        if RUNNING is not None:
            raise RuntimeError(f"Renderer busy with job {RUNNING}; retry after it completes")
        RUNNING = job_id
        save(STATE / f"{job_id}.json", {"job_id": job_id, "status": "queued",
             "channel": spec["channel"], "episode": spec["episode"], "mode": spec["mode"],
             "created_at": now(), "updated_at": now(), "terminal": False})
        threading.Thread(target=process_job, args=(spec,), daemon=True).start()
    return get_job(job_id)


def render(spec_path):
    spec = read(spec_path)
    work = spec_path.parent
    os.chdir(work)
    sys.path.insert(0, str(TOOL))
    os.environ["PATH"] = str(TOOL) + os.pathsep + os.environ.get("PATH", "")
    os.environ["HF_HUB_CACHE"] = str(TOOL / "models")
    os.environ["HF_HUB_OFFLINE"] = "1"
    from PySide6.QtWidgets import QApplication
    from gui.pipeline_worker import PipelineWorker
    import gui.pipeline_worker as pipeline
    import core.video_mixer as mixer
    import ctranslate2
    device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    if device == "cpu":
        original_transcriber = pipeline.WhisperTranscriber

        class CpuTranscriber(original_transcriber):
            def __init__(self, *args, **kwargs):
                kwargs["device"] = "cpu"
                kwargs["compute_type"] = "int8"
                super().__init__(*args, **kwargs)

        pipeline.WhisperTranscriber = CpuTranscriber
    print(f"Using Whisper device: {device}", flush=True)
    source = work / "story_source.mp4"
    if not source.exists():
        if spec["mode"] == "preview":
            run([FFMPEG, "-nostdin", "-v", "error", "-ss", str(spec["preview_start"]),
                 "-i", spec["source"], "-t", str(spec["preview_seconds"]),
                 "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "veryfast",
                 "-threads", "2", "-c:a", "aac", "-y", source], timeout=180)
        else:
            shutil.copy2(spec["source"], source)
    template = read(Path(spec["template"]))
    template.update(whisper_device=device, whisper_model="large-v3-turbo", run_whisper=True,
                    resolution=[1920, 1080])
    save(work / "template_story_source.json", template)
    config = {"background_videos_dir": spec["footage"], "pitch_shift": 0,
              "speed_factor": 1.0, "audio_volume": 100, "bgm_path": "", "bgm_volume": 0,
              "run_whisper": True, "bg_random_segments": True, "output_4k": False,
              "export_quality": "standard", "cpu_limit_percent": 40,
              "whisper_model": "large-v3-turbo", "whisper_device": device}
    mixer.BG_SEG_MIN_SEC = 35
    mixer.BG_SEG_MAX_SEC = 65
    app = QApplication([])
    worker = PipelineWorker([{"row_index": 0, "video_path": str(source)}], config)
    statuses = []
    worker.log_signal.connect(lambda msg: print(msg, flush=True))
    worker.progress_signal.connect(lambda pct, stage: save(work / "progress.json", {"percent": pct, "stage": stage}))
    worker.status_update_signal.connect(lambda row, status, color: statuses.append(status))
    worker.finished_signal.connect(app.quit)
    worker.start()
    app.exec()
    worker.wait()
    if not statuses or statuses[-1] != "Đã xong":
        raise RuntimeError("VRS did not report success")
    output = Path(worker.video_mixer.last_output_path or (work / "story_source_reup.mp4"))
    if not output.is_file():
        raise RuntimeError("VRS output is missing")
    media = probe(output)
    video = next((s for s in media["streams"] if s["codec_type"] == "video"), {})
    audio = next((s for s in media["streams"] if s["codec_type"] == "audio"), {})
    duration = float(media["format"]["duration"])
    srt = sorted(work.glob("*.srt"))
    if (video.get("width"), video.get("height")) != (1920, 1080) or not audio or duration <= 0:
        raise RuntimeError("Technical QC failed: video dimensions, audio or duration")
    if not srt or not srt[0].read_text(encoding="utf-8-sig").strip():
        raise RuntimeError("Technical QC failed: no subtitles")
    if spec["mode"] == "preview" and abs(duration - spec["preview_seconds"]) > 3:
        raise RuntimeError("Preview duration is outside tolerance")
    frames = []
    for index, at in enumerate((min(1, duration / 4), duration / 2, max(0, duration - 1))):
        frame = work / f"qc_{index + 1}.jpg"
        run([FFMPEG, "-nostdin", "-v", "error", "-ss", str(at), "-i", output,
             "-frames:v", "1", "-y", frame], timeout=45)
        frames.append(str(frame))
    outcome = {"video": str(output), "subtitles": str(srt[0]), "duration_seconds": duration,
               "width": video["width"], "height": video["height"], "audio_codec": audio.get("codec_name"),
               "frames": frames, "technical_qc": "passed", "editorial_qc": "pending",
               "review_required": True, "upload_ready": False,
               "next_action": "Review complete narration, intro/outro, scene relevance; prepare episode thumbnail and metadata before final delivery",
               "mode": spec["mode"], "source_unchanged": True}
    save(work / "result.json", outcome)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}") or self.headers.get("Origin"):
            self.respond(403, {"error": "Local service calls only"})
            return
        path = urlparse(self.path).path
        try:
            if self.command == "GET" and path == "/health":
                return self.respond(200, {"status": "ok", "service": "youtube-vrs-worker", "running_job": RUNNING})
            if self.command == "GET" and path.startswith("/jobs/"):
                return self.respond(200, get_job(path.split("/")[-1]))
            if self.command != "POST" or path not in ("/preflight", "/jobs"):
                return self.respond(404, {"error": "Unknown action"})
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Content-Type must be application/json")
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError("Request body must be 1..4096 bytes")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            if path == "/preflight":
                spec = prepare(data)
                return self.respond(200, {"ok": True, "request": data, "spec": spec})
            return self.respond(200, submit(data))
        except (ValueError, KeyError, TypeError) as exc:
            self.respond(400, {"error": str(exc)})
        except FileNotFoundError as exc:
            self.respond(404, {"error": str(exc)})
        except RuntimeError as exc:
            self.respond(409, {"error": str(exc)})
        except Exception as exc:
            self.respond(500, {"error": str(exc)})

    do_GET = handle_request
    do_POST = handle_request


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run":
        render(Path(sys.argv[2]).resolve())
    else:
        STATE.mkdir(parents=True, exist_ok=True)
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        for state_path in STATE.glob("*.json"):
            state = read(state_path)
            if state.get("status") in ("running", "queued"):
                if process_alive(state.get("render_pid")):
                    raise RuntimeError(f"Previous render PID {state['render_pid']} is still running. Wait for it to finish before restarting this bridge.")
                update_job(state["job_id"], status="interrupted", error="Bridge restarted; previous job needs review")
        print(f"VRS worker ready at http://127.0.0.1:{PORT}", flush=True)
        server.serve_forever()
