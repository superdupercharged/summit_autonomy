"""Run with: python3 -m unittest discover camera_stream/tests"""
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import camera_stream as cs  # noqa: E402

# Camera Module V2 (imx219) modes: the 1080p and 640x480 modes are cropped.
V2_MODES = [
    {"size": (640, 480), "bit_depth": 10, "fps": 206.0, "crop_limits": (1000, 752, 1280, 960)},
    {"size": (1640, 1232), "bit_depth": 10, "fps": 41.8, "crop_limits": (0, 0, 3280, 2464)},
    {"size": (1920, 1080), "bit_depth": 10, "fps": 47.6, "crop_limits": (680, 692, 1920, 1080)},
    {"size": (3280, 2464), "bit_depth": 10, "fps": 21.2, "crop_limits": (0, 0, 3280, 2464)},
]


class SensorModeTest(unittest.TestCase):
    def test_full_view_mode_is_chosen(self):
        mode = cs.choose_sensor_mode(V2_MODES, 25)
        self.assertEqual(mode["size"], (1640, 1232))
        self.assertEqual(cs.output_size(mode, 960), (960, 722))

    def test_falls_back_to_fastest_mode(self):
        self.assertEqual(cs.choose_sensor_mode(V2_MODES, 500)["size"], (640, 480))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.hub = cs.FrameHub()
        self.server = cs.make_server(self.hub, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def get(self, path):
        return self.opener.open(self.base + path, timeout=5)

    def test_status_and_snapshot(self):
        self.assertFalse(json.load(self.get("/status"))["live"])
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/snapshot.jpg")
        self.assertEqual(ctx.exception.code, 503)
        self.hub.write(b"JPEG1")
        self.assertTrue(json.load(self.get("/status"))["live"])
        self.assertEqual(self.get("/snapshot.jpg").read(), b"JPEG1")

    def test_stream_sends_each_new_frame(self):
        self.hub.write(b"first")
        with self.get("/stream.mjpg") as stream:
            self.assertIn("multipart/x-mixed-replace", stream.headers["Content-Type"])
            for expected in (b"first", b"second"):
                self.assertEqual(stream.readline(), b"--frame\r\n")
                stream.readline()
                length = int(stream.readline().split(b":")[1])
                stream.readline()
                self.assertEqual(stream.read(length), expected)
                stream.readline()
                self.hub.write(b"second")


if __name__ == "__main__":
    unittest.main()
