import json
import ssl
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server
import settings


# JPEG toi gian co SOF 3x2 va EOI de kiem tra giao thuc upload.
JPEG = bytes.fromhex(
    "ffd8 ffc0 0011 08 0002 0003 03 011100 021100 031100 "
    "ffda 0008 01 0100003f00 00 ffd9"
)


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved = (server.DATA, server.SAMPLES, server.LATEST, server.MANIFEST, server.state.copy())
        server.DATA = Path(self.temp.name)
        server.SAMPLES = server.DATA / "samples"
        server.LATEST = server.DATA / "latest.jpg"
        server.MANIFEST = server.SAMPLES / "labels.jsonl"
        server.state.update(latest=None, pending=None, next_command=42, sample_count=0)
        server.load_samples()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(server.ROOT / "certs/gateway.crt", server.ROOT / "certs/gateway.key")
        self.http.socket = context.wrap_socket(self.http.socket, server_side=True)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"https://localhost:{self.http.server_port}"
        self.ssl = ssl.create_default_context(cafile=server.ROOT / "certs/gateway.crt")

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        server.DATA, server.SAMPLES, server.LATEST, server.MANIFEST, original = self.saved
        server.state.clear()
        server.state.update(original)
        self.temp.cleanup()

    def call(self, path, data=None, headers=None):
        req = Request(self.url + path, data=data, headers=headers or {})
        with urlopen(req, context=self.ssl, timeout=5) as response:
            return response.status, response.read()

    def test_capture_and_labeled_sample(self):
        payload = json.dumps({"sample_number": 7, "slots": ["E", "F", "E"]}).encode()
        status, body = self.call("/api/samples/request", payload, {"Content-Type": "application/json"})
        self.assertEqual(status, 202)
        command = json.loads(body)["command_id"]
        _, body = self.call("/api/device/command", headers={"X-Device-Token": settings.DEVICE_TOKEN})
        self.assertEqual(body, str(command).encode())
        headers = {
            "Content-Type": "image/jpeg", "X-Device-Token": settings.DEVICE_TOKEN,
            "X-Device-Id": "sensor-camera-01", "X-Frame-Id": "3", "X-Command-Id": str(command),
        }
        status, _ = self.call("/api/frames", JPEG, headers)
        self.assertEqual(status, 200)
        _, body = self.call("/api/device/command", headers={"X-Device-Token": settings.DEVICE_TOKEN})
        self.assertEqual(body, b"0")
        self.assertEqual(server.LATEST.read_bytes(), JPEG)
        record = json.loads(server.MANIFEST.read_text(encoding="utf-8").strip())
        self.assertEqual(record["slots"], ["E", "F", "E"])
        self.assertEqual(record["sample_number"], 7)
        self.assertEqual((server.SAMPLES / record["file"]).read_bytes(), JPEG)
        with self.assertRaises(HTTPError) as caught:
            self.call("/api/samples/request", payload, {"Content-Type": "application/json"})
        self.assertEqual(caught.exception.code, 409)

    def test_periodic_upload_and_incomplete_jpeg_rejected(self):
        headers = {
            "Content-Type": "image/jpeg", "X-Device-Token": settings.DEVICE_TOKEN,
            "X-Device-Id": "sensor-camera-01", "X-Frame-Id": "9", "X-Command-Id": "0",
        }
        with self.assertRaises(HTTPError) as caught:
            self.call("/api/frames", JPEG[:-2], headers)
        self.assertEqual(caught.exception.code, 400)
        self.assertFalse(server.LATEST.exists())
        status, _ = self.call("/api/frames", JPEG, headers)
        self.assertEqual(status, 200)
        self.assertFalse(server.MANIFEST.exists())
        _, body = self.call("/api/status")
        self.assertEqual(json.loads(body)["latest"]["frame_id"], 9)


if __name__ == "__main__":
    unittest.main()
