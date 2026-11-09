import json
import socket
import ssl
import tempfile
import threading
import unittest
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image
import server
import settings


def make_jpeg():
    output = BytesIO()
    Image.new("RGB", (60, 40), (120, 70, 30)).save(output, "JPEG")
    return output.getvalue()


JPEG = make_jpeg()


def slots(a="E", b="F", c="F"):
    return [
        {"slot": "P1", "state": a, "plate": "NONE" if a == "E" else "49A-16289"},
        {"slot": "P2", "state": b, "plate": "NONE" if b == "E" else "51F-23864"},
        {"slot": "P3", "state": c, "plate": "NONE" if c == "E" else "80A-13724"},
    ]


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved = (server.DATA, server.SAMPLES, server.ARCHIVE, server.LATEST,
                      server.FROZEN, server.MANIFEST, server.state.copy())
        server.DATA = Path(self.temp.name)
        server.SAMPLES = server.DATA / "samples"
        server.ARCHIVE = server.DATA / "archive"
        server.LATEST = server.DATA / "latest.jpg"
        server.FROZEN = server.DATA / "frozen.jpg"
        server.MANIFEST = server.SAMPLES / "labels.jsonl"
        server.state.update(latest=None, frozen=None, pending=None, next_command=42,
                            sample_count=0, next_sample_number=1)
        server.load_samples()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(server.ROOT / "certs/gateway.crt", server.ROOT / "certs/gateway.key")
        self.http = server.TLSServer(("127.0.0.1", 0), context)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"https://localhost:{self.http.server_port}"
        self.ssl = ssl.create_default_context(cafile=server.ROOT / "certs/gateway.crt")

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        server.DATA, server.SAMPLES, server.ARCHIVE, server.LATEST, server.FROZEN, server.MANIFEST, original = self.saved
        server.state.clear()
        server.state.update(original)
        self.temp.cleanup()

    def call(self, path, data=None, headers=None):
        req = Request(self.url + path, data=data, headers=headers or {})
        with urlopen(req, context=self.ssl, timeout=5) as response:
            return response.status, response.read()

    def test_stalled_tls_handshake_does_not_block_other_clients(self):
        stalled = socket.create_connection(("127.0.0.1", self.http.server_port), timeout=2)
        try:
            status, body = self.call("/api/status")
            self.assertEqual(status, 200)
            self.assertIn("next_sample_number", json.loads(body))
        finally:
            stalled.close()

    def test_capture_and_labeled_sample(self):
        payload = json.dumps({"sample_number": 7, "slots": slots("E", "F", "E")}).encode()
        status, body = self.call("/api/samples/request", payload, {"Content-Type": "application/json"})
        self.assertEqual(status, 202)
        command = json.loads(body)["command_id"]
        _, body = self.call("/api/device/command", headers={"X-Device-Token": settings.DEVICE_TOKEN})
        self.assertEqual(body, str(command).encode())
        headers = {
            "Content-Type": "image/jpeg", "X-Device-Token": settings.DEVICE_TOKEN,
            "X-Device-Id": "sensor-camera-01", "X-Frame-Id": "3", "X-Command-Id": str(command),
            "X-Boot-Id": "12345", "X-Image-Age-Ms": "37", "X-Capture-Period-Ms": "5000",
            "X-Occupancy": "EFE",
        }
        status, _ = self.call("/api/frames", JPEG, headers)
        self.assertEqual(status, 200)
        _, body = self.call("/api/device/command", headers={"X-Device-Token": settings.DEVICE_TOKEN})
        self.assertEqual(body, b"0")
        self.assertEqual(server.LATEST.read_bytes(), JPEG)
        record = json.loads(server.MANIFEST.read_text(encoding="utf-8").strip())
        self.assertEqual([item["state"] for item in record["slots"]], ["E", "F", "E"])
        self.assertEqual([item["plate"] for item in record["slots"]], ["NONE", "51F-23864", "NONE"])
        self.assertEqual(record["sample_number"], 7)
        self.assertEqual(record["occupancy"], "EFE")
        self.assertEqual(record["boot_id"], 12345)
        self.assertEqual(record["image_age_ms"], 37)
        self.assertEqual(record["capture_period_ms"], 5000)
        _, body = self.call("/api/status")
        self.assertEqual(json.loads(body)["next_sample_number"], 8)
        self.assertEqual(Path(record["full_file"]).parts[0], "sample_000007")
        self.assertEqual(Path(record["full_file"]).name,
                         "P1-E-NONE__P2-F-51F-23864__P3-E-NONE.jpg")
        self.assertEqual((server.SAMPLES / record["full_file"]).read_bytes(), JPEG)
        self.assertEqual(Path(record["roi_files"]["P1"]).name, "P1-E-NONE.jpg")
        self.assertEqual(Path(record["roi_files"]["P2"]).name, "P2-F-51F-23864.jpg")
        self.assertEqual(Path(record["roi_files"]["P3"]).name, "P3-E-NONE.jpg")
        for file in record["roi_files"].values():
            with Image.open(server.SAMPLES / file) as roi:
                self.assertGreater(roi.width, 0)
                self.assertGreater(roi.height, 0)
        duplicate = json.dumps({"sample_number": 7, "slots": slots("E", "F", "E")}).encode()
        with self.assertRaises(HTTPError) as caught:
            self.call("/api/samples/request", duplicate, {"Content-Type": "application/json"})
        self.assertEqual(caught.exception.code, 409)

    def test_periodic_upload_and_incomplete_jpeg_rejected(self):
        headers = {
            "Content-Type": "image/jpeg", "X-Device-Token": settings.DEVICE_TOKEN,
            "X-Device-Id": "sensor-camera-01", "X-Frame-Id": "9", "X-Command-Id": "0",
            "X-Boot-Id": "12345", "X-Image-Age-Ms": "42", "X-Capture-Period-Ms": "5000",
            "X-Occupancy": "EFE",
        }
        with self.assertRaises(HTTPError) as caught:
            self.call("/api/frames", JPEG[:-2], headers)
        self.assertEqual(caught.exception.code, 400)
        self.assertFalse(server.LATEST.exists())
        status, _ = self.call("/api/frames", JPEG, headers)
        self.assertEqual(status, 200)
        self.assertFalse(server.MANIFEST.exists())
        _, body = self.call("/api/status")
        latest = json.loads(body)["latest"]
        self.assertEqual(latest["occupancy"], "EFE")
        self.assertEqual(latest["frame_id"], 9)
        self.assertEqual(latest["boot_id"], 12345)
        self.assertEqual(latest["image_age_ms"], 42)
        self.assertEqual(latest["capture_period_ms"], 5000)
        with self.assertRaises(HTTPError) as caught:
            self.call("/api/frames", JPEG, {**headers, "X-Occupancy": "EFFX"})
        self.assertEqual(caught.exception.code, 400)

    def test_plate_catalog_and_slot_rules(self):
        _, body = self.call("/api/plates")
        catalog = json.loads(body)
        self.assertEqual(len(catalog["white"]), 20)
        self.assertEqual(len(catalog["blue"]), 20)
        self.assertEqual(len(set(catalog["white"] + catalog["blue"])), 40)
        self.assertEqual(server.validate_sample({"sample_number": 1, "slots": slots()})["slots"][1]["plate_style"], "white")
        invalid = slots()
        invalid[0]["plate"] = "49A-16289"
        with self.assertRaises(ValueError):
            server.validate_sample({"sample_number": 1, "slots": invalid})
        duplicate = slots("F", "F", "F")
        duplicate[1]["plate"] = duplicate[0]["plate"]
        with self.assertRaises(ValueError):
            server.validate_sample({"sample_number": 1, "slots": duplicate})

    def test_sample_plan_matches_capture_checklist(self):
        _, body = self.call("/api/sample-plan")
        plan = json.loads(body)
        self.assertEqual(len(plan), 320)
        self.assertEqual(plan["21"]["combination"], "FEE")
        self.assertEqual(plan["21"]["slots"][0]["plate"], "49A-16289")
        self.assertEqual(plan["22"]["slots"][0],
                         {"state": "F", "plate": "80A-13724", "car": "xe B"})
        self.assertEqual([slot["state"] for slot in plan["81"]["slots"]], ["F", "F", "E"])
        self.assertEqual(plan["161"]["session_id"], "S2")
        self.assertEqual(plan["320"]["combination"], "FFF")

    def test_pause_save_resume_and_reset_frame_id(self):
        def upload(frame_id, occupancy=None):
            headers = {
                "Content-Type": "image/jpeg", "X-Device-Token": settings.DEVICE_TOKEN,
                "X-Device-Id": "sensor-camera-01", "X-Frame-Id": str(frame_id), "X-Command-Id": "0",
                "X-Boot-Id": "12345", "X-Image-Age-Ms": "25", "X-Capture-Period-Ms": "5000",
            }
            if occupancy is not None:
                headers["X-Occupancy"] = occupancy
            return self.call("/api/frames", JPEG, headers)

        def post(path, payload=None):
            _, body = self.call(path, json.dumps(payload or {}).encode(), {"Content-Type": "application/json"})
            return json.loads(body)

        upload(10, "EFF")
        post("/api/pause")
        upload(99, "FEE")
        _, body = self.call("/api/status")
        status = json.loads(body)
        self.assertEqual(status["display"]["frame_id"], 10)
        self.assertEqual(status["display"]["occupancy"], "EFF")
        self.assertEqual(status["latest"]["frame_id"], 99)
        self.assertEqual(status["latest"]["occupancy"], "FEE")
        self.assertTrue(status["paused"])
        saved = post("/api/samples/save", {"sample_number": 1, "slots": slots("F", "E", "F")})
        self.assertEqual(saved["saved"]["frame_id"], 10)
        self.assertEqual(saved["saved"]["sample_number"], 1)
        self.assertEqual(Path(saved["saved"]["full_file"]).parts[0], "sample_000001")
        _, body = self.call("/api/status")
        self.assertEqual(json.loads(body)["next_sample_number"], 2)
        post("/api/resume")
        _, body = self.call("/api/status")
        self.assertEqual(json.loads(body)["display"]["frame_id"], 99)
        result = post("/api/reset")
        self.assertTrue(Path(result["archived"]).exists())
        self.assertFalse(server.LATEST.exists())
        self.assertEqual(server.state["sample_count"], 0)
        _, body = self.call("/api/device/command", headers={"X-Device-Token": settings.DEVICE_TOKEN})
        self.assertEqual(body, f"R{result['command_id']}".encode())
        self.call("/api/device/reset_ack", b"", {
            "X-Device-Token": settings.DEVICE_TOKEN, "X-Command-Id": str(result["command_id"])
        })
        upload(1)
        _, body = self.call("/api/status")
        status = json.loads(body)
        self.assertEqual(status["display"]["frame_id"], 1)
        self.assertEqual(status["sample_count"], 0)
        self.assertEqual(status["next_sample_number"], 1)


if __name__ == "__main__":
    unittest.main()
