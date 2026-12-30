#!/usr/bin/env python3
"""Phone-controlled recorder for the USB webcam on the Pi (no extra packages).

v4l2-ctl streams the camera's own MJPEG frames; nothing is re-encoded.
- Live preview: http://<pi>:<port>/  (throttled MJPEG stream + Start/Stop button)
- Recording: <dir>/<YYYYmmdd_HHMMSS>/video.mjpeg (concatenated JPEG frames, survives power loss)
  + frames.csv (frame index, wall-clock time, byte offset, size) + meta.json.
  Convert on heavy:  ffmpeg -framerate 30 -i video.mjpeg -c copy video.mkv

Run: python3 recorder.py [--device /dev/video0] [--size 1920x1080] [--fps 30] [--port 8000]
"""
import argparse
import json
import logging
import shutil
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

log = logging.getLogger("recorder")
HERE = Path(__file__).resolve().parent
MIN_FREE_BYTES = 300_000_000  # stop recording before the SD card is full


def v4l2(device, *args):
    return subprocess.run(["v4l2-ctl", "-d", device, *args], capture_output=True, text=True)


class Camera:
    """Reads MJPEG frames from v4l2-ctl; hands every frame to the recorder, the latest to preview."""

    def __init__(self, device, width, height, fps):
        self.device, self.size, self.fps = device, (width, height), fps
        # constant frame rate (no slow-down in low light); everything else stays automatic
        v4l2(device, "--set-ctrl=exposure_dynamic_framerate=0")
        self.cmd = ["v4l2-ctl", "-d", device,
                    f"--set-fmt-video=width={width},height={height},pixelformat=MJPG",
                    f"--set-parm={fps}", "--stream-mmap", "--stream-to=-", "--stream-count=0"]
        self.frame = None
        self.frame_id = 0
        self.cond = threading.Condition()
        self.sink = None  # callable(frame_bytes, t) while recording
        self.measured_fps = 0.0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            buf = b""
            n, t0 = 0, time.time()
            while True:
                chunk = proc.stdout.read1(1 << 20)
                if not chunk:
                    break
                buf += chunk
                while True:
                    s = buf.find(b"\xff\xd8")
                    e = buf.find(b"\xff\xd9", s + 2) if s >= 0 else -1
                    if s < 0 or e < 0:
                        break
                    frame, buf = buf[s:e + 2], buf[e + 2:]
                    t = time.time()
                    sink = self.sink
                    if sink:
                        sink(frame, t)
                    with self.cond:
                        self.frame = frame
                        self.frame_id += 1
                        self.cond.notify_all()
                    n += 1
                    if t - t0 >= 2:
                        self.measured_fps, n, t0 = n / (t - t0), 0, t
                if len(buf) > 16_000_000:
                    buf = b""
            log.error("v4l2-ctl exited (code %s), restarting in 2 s", proc.wait())
            self.measured_fps = 0.0
            time.sleep(2)


class Recorder:
    def __init__(self, cam, outdir):
        self.cam = cam
        self.outdir = Path(outdir).expanduser()
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.clip = None
        self.video = self.csv = None
        self.started = None
        self.frames = 0
        self.bytes = 0
        self.last_error = None

    def _write(self, frame, t):
        try:
            self.csv.write(f"{self.frames},{t:.6f},{self.bytes},{len(frame)}\n")
            self.video.write(frame)
            self.frames += 1
            self.bytes += len(frame)
            if self.frames % 30 == 0 and shutil.disk_usage(self.outdir).free < MIN_FREE_BYTES:
                self.last_error = "SD card full: recording stopped"
                threading.Thread(target=self.stop, daemon=True).start()
        except Exception as e:  # never kill the camera thread
            self.last_error = f"write error: {e}"
            self.cam.sink = None

    def start(self):
        with self.lock:
            if self.clip:
                return
            if shutil.disk_usage(self.outdir).free < MIN_FREE_BYTES:
                self.last_error = "not enough free space"
                return
            self.last_error = None
            self.clip = self.outdir / datetime.now().strftime("%Y%m%d_%H%M%S")
            self.clip.mkdir()
            ctrls = v4l2(self.cam.device, "--list-ctrls").stdout
            (self.clip / "meta.json").write_text(json.dumps({
                "start_local": datetime.now().isoformat(timespec="seconds"),
                "device": self.cam.device,
                "camera": v4l2(self.cam.device, "--info").stdout,
                "size": self.cam.size,
                "fps_requested": self.cam.fps,
                "controls": ctrls,
            }, indent=2))
            self.video = open(self.clip / "video.mjpeg", "wb")
            self.csv = open(self.clip / "frames.csv", "w")
            self.csv.write("frame,wall_time_s,offset,size\n")
            self.frames = self.bytes = 0
            self.started = time.time()
            self.cam.sink = self._write
            log.info("recording %s", self.clip)

    def stop(self):
        with self.lock:
            if not self.clip:
                return
            self.cam.sink = None
            time.sleep(0.1)  # let an in-flight write finish
            self.video.close()
            self.csv.close()
            log.info("stopped %s: %d frames, %.0f MB", self.clip, self.frames, self.bytes / 1e6)
            self.clip = self.started = None

    def status(self):
        free = shutil.disk_usage(self.outdir).free
        dur = time.time() - self.started if self.started else 0
        rate = self.bytes / dur if dur > 1 else None
        return {
            "recording": self.clip is not None,
            "clip": self.clip.name if self.clip else None,
            "elapsed": round(dur, 1),
            "frames": self.frames,
            "mb": round(self.bytes / 1e6),
            "free_gb": round(free / 1e9, 2),
            "minutes_left": round((free - MIN_FREE_BYTES) / rate / 60) if rate else None,
            "fps": round(self.cam.measured_fps, 1),
            "size": self.cam.size,
            "temp_c": cpu_temp(),
            "error": self.last_error,
        }


def cpu_temp():
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except OSError:
        return None


def list_clips(outdir):
    out = []
    for d in sorted(outdir.iterdir(), reverse=True):
        v = d / "video.mjpeg"
        if v.is_file():
            n = max(sum(1 for _ in open(d / "frames.csv")) - 1, 0) if (d / "frames.csv").exists() else 0
            out.append({"name": d.name, "mb": round(v.stat().st_size / 1e6), "frames": n})
    return out


class Handler(BaseHTTPRequestHandler):
    rec: Recorder = None
    preview_fps = 10

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        cam = self.rec.cam
        if p == "/":
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif p == "/status":
            self._send(200, self.rec.status())
        elif p == "/clips":
            self._send(200, list_clips(self.rec.outdir))
        elif p == "/snapshot.jpg":
            self._send(200, cam.frame or b"", "image/jpeg")
        elif p == "/stream.mjpg":
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()
            period, last = 1.0 / self.preview_fps, 0.0
            try:
                while True:
                    with cam.cond:
                        cam.cond.wait(timeout=5)
                        frame = cam.frame
                    now = time.time()
                    if frame is None or now - last < period:
                        continue
                    last = now
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\n"
                                     b"Content-Length: %d\r\n\r\n" % len(frame) + frame + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif p.startswith("/files/"):
            f = (self.rec.outdir / unquote(p[7:])).resolve()
            if not f.is_relative_to(self.rec.outdir.resolve()) or not f.is_file():
                return self._send(404, "not found", "text/plain")
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(f.stat().st_size))
            self.end_headers()
            with open(f, "rb") as fh:
                shutil.copyfileobj(fh, self.wfile)
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        if self.path == "/start":
            self.rec.start()
        elif self.path == "/stop":
            self.rec.stop()
        elif self.path == "/shutdown":
            self.rec.stop()
            self._send(200, {"ok": True})
            subprocess.Popen(["sudo", "-n", "systemctl", "poweroff"])
            return
        else:
            return self._send(404, "not found", "text/plain")
        self._send(200, self.rec.status())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="/dev/video0")
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--dir", default="~/recordings")
    ap.add_argument("--preview-fps", type=int, default=10)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    w, h = map(int, a.size.split("x"))
    cam = Camera(a.device, w, h, a.fps)
    rec = Recorder(cam, a.dir)
    Handler.rec = rec
    Handler.preview_fps = a.preview_fps
    srv = ThreadingHTTPServer(("", a.port), Handler)
    srv.daemon_threads = True
    log.info("serving on :%d", a.port)
    try:
        srv.serve_forever()
    finally:
        rec.stop()


if __name__ == "__main__":
    main()
