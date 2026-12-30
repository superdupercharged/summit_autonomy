#!/usr/bin/env python3
"""Serve the Raspberry Pi camera as a live MJPEG web page.

GET /            the page (works in iPhone Safari and Android Chrome)
GET /stream.mjpg the live stream
GET /snapshot.jpg the latest single frame
GET /status      JSON used by the page to show errors and to reconnect

Only the latest frame is kept, so a slow phone skips frames instead of lagging.
"""

import argparse
import io
import json
import logging
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("camera_stream")

PAGE = Path(__file__).with_name("index.html")
STALE_AFTER_S = 5.0
RESTART_DELAY_S = 10.0


class FrameHub(io.BufferedIOBase):
    """Holds the newest JPEG. The camera encoder writes, HTTP clients wait."""

    def __init__(self):
        self._cond = threading.Condition()
        self._frame = None
        self._seq = 0
        self._time = 0.0
        self.error = None

    def writable(self):
        return True

    def write(self, buf):
        with self._cond:
            self._frame = bytes(buf)
            self._seq += 1
            self._time = time.monotonic()
            self._cond.notify_all()
        return len(buf)

    def wait_newer(self, seq, timeout):
        """Return (seq, frame) newer than seq, or None on timeout."""
        with self._cond:
            if not self._cond.wait_for(lambda: self._seq != seq, timeout):
                return None
            return self._seq, self._frame

    def latest(self):
        with self._cond:
            return self._frame

    def is_live(self):
        with self._cond:
            return self._seq > 0 and time.monotonic() - self._time < STALE_AFTER_S


def choose_sensor_mode(modes, fps):
    """Pick the mode with the widest view that reaches fps, then the smallest size.

    Letting picamera2 choose by output size can select a cropped mode (on the
    Camera Module V2 the 1920x1080 mode sees only the middle of the image).
    """
    def view(mode):
        return mode["crop_limits"][2] * mode["crop_limits"][3]

    fast = [m for m in modes if m["fps"] >= fps] or [max(modes, key=lambda m: m["fps"])]
    widest = max(view(m) for m in fast)
    # Modes with nearly the same view differ only by rounding.
    wide = [m for m in fast if view(m) >= 0.95 * widest]
    return min(wide, key=lambda m: (m["size"][0] * m["size"][1], -m["bit_depth"]))


def output_size(mode, width):
    """Scale the sensor mode to width, keeping its aspect ratio, even height."""
    w, h = mode["size"]
    return width, round(width * h / w / 2) * 2


def start_camera(hub, args):
    """Open the camera and stream JPEGs into hub. Returns the Picamera2 object."""
    from libcamera import Transform
    from picamera2 import Picamera2
    from picamera2.encoders import JpegEncoder
    from picamera2.outputs import FileOutput

    if not Picamera2.global_camera_info():
        raise RuntimeError("Keine Kamera gefunden. Kabel und Steckrichtung prüfen.")
    picam2 = Picamera2()
    mode = choose_sensor_mode(picam2.sensor_modes, args.fps)
    size = output_size(mode, args.width)
    flip = int(args.rotate_180)
    picam2.configure(picam2.create_video_configuration(
        main={"size": size, "format": "YUV420"},
        sensor={"output_size": mode["size"], "bit_depth": mode["bit_depth"]},
        transform=Transform(hflip=flip, vflip=flip),
        controls={"FrameRate": args.fps},
    ))
    picam2.start_recording(JpegEncoder(q=args.quality), FileOutput(hub))
    log.info("camera running: sensor mode %s, output %s, %s fps", mode["size"], size, args.fps)
    return picam2


def run_camera(hub, args):
    """Run the camera; on any failure show it on the page, then exit.

    systemd restarts the process, which is the reliable way to make libcamera
    look for cameras again.
    """
    try:
        picam2 = start_camera(hub, args)  # noqa: F841  keep a reference
        time.sleep(STALE_AFTER_S)
        while hub.is_live():
            time.sleep(1)
        hub.error = "Die Kamera liefert keine Bilder mehr."
    except Exception as exc:
        log.exception("camera failed")
        hub.error = str(exc) or type(exc).__name__
    log.error("%s Restarting in %s s", hub.error, RESTART_DELAY_S)
    time.sleep(RESTART_DELAY_S)
    os._exit(1)


class Handler(BaseHTTPRequestHandler):
    hub = None  # set in make_server
    timeout = 10  # drops phones that left Wi-Fi range

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        try:
            if path in ("/", "/index.html"):
                self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif path == "/status":
                body = {"live": self.hub.is_live(), "error": self.hub.error}
                self._send(200, "application/json", json.dumps(body).encode())
            elif path == "/snapshot.jpg":
                frame = self.hub.latest()
                if frame is None:
                    self.send_error(503, "No frame yet")
                else:
                    self._send(200, "image/jpeg", frame)
            elif path == "/stream.mjpg":
                self._stream()
            else:
                self.send_error(404)
        except (ConnectionError, TimeoutError):
            pass  # the phone closed the page or left

    def _send(self, code, content_type, body):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _stream(self):
        # A small send buffer keeps old frames from queueing up on weak Wi-Fi.
        self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 128 * 1024)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        seq = 0
        while (item := self.hub.wait_newer(seq, STALE_AFTER_S)) is not None:
            seq, frame = item
            head = f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(frame)}\r\n\r\n"
            self.wfile.write(head.encode() + frame + b"\r\n")

    def log_message(self, fmt, *args):
        log.debug("%s %s", self.address_string(), fmt % args)


class Server(ThreadingHTTPServer):
    daemon_threads = True


def make_server(hub, port):
    return Server(("", port), type("BoundHandler", (Handler,), {"hub": hub}))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--width", type=int, default=960, help="output width in pixels")
    parser.add_argument("--fps", type=int, default=25)
    parser.add_argument("--quality", type=int, default=60, help="JPEG quality 1-100")
    parser.add_argument("--rotate-180", action="store_true", help="camera is mounted upside down")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    hub = FrameHub()
    server = make_server(hub, args.port)
    threading.Thread(target=run_camera, args=(hub, args), daemon=True).start()
    log.info("serving on port %s", args.port)
    server.serve_forever()


if __name__ == "__main__":
    main()
