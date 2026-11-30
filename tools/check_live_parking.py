"""Measure the running parking system without restarting or reflashing devices.

Run from the repository root with the Gateway Python environment. The scene
must contain the three specified cars. Gate checks run only while fresh FFF
data and a CLOSED gate are reported; OPEN is expected to be rejected as FULL.
"""

import argparse
import datetime as dt
import hashlib
import json
import re
import ssl
import statistics
import threading
import time
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=7))


def frame_key(value):
    return tuple(value[k] for k in ("node_id", "boot_id", "frame_seq"))


def stats(values):
    return {
        "count": len(values),
        "min": min(values) if values else None,
        "mean": statistics.mean(values) if values else None,
        "max": max(values) if values else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=65)
    parser.add_argument("--serial-port", default="COM9")
    parser.add_argument("--gate-checks", action="store_true")
    args = parser.parse_args()
    started = dt.datetime.now(TZ)
    out = ROOT / "docs/graphics/Kiem_thu_Chuong_4" / started.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    context = ssl.create_default_context(cafile=str(ROOT / "pc_sample_collector/certs/gateway.crt"))
    base = "https://localhost:8443"
    client = httpx.Client(base_url=base, verify=context, trust_env=False, timeout=8)
    expected = {"P1": "28A-25194", "P2": "74A-10395", "P3": "22A-19376"}

    def request(path, payload=None, raw=False):
        response = client.get(path) if payload is None else client.post(path, json=payload)
        response.raise_for_status()
        return response.content if raw else response.json()

    serial_state = {"port": args.serial_port, "opened": False, "error": None}
    captures, acknowledgements = [], []
    stop = threading.Event()

    def read_serial():
        try:
            import serial

            port = serial.Serial(port=None, baudrate=115200, timeout=0.2)
            port.dtr = False
            port.rts = False
            port.port = args.serial_port
            port.open()
            serial_state["opened"] = True
        except Exception as exc:
            serial_state["error"] = str(exc)
            return
        try:
            with (out / "serial_COM9.log").open("w", encoding="utf-8") as log:
                while not stop.is_set():
                    line = port.readline().decode("utf-8", errors="replace")
                    if not line:
                        continue
                    clean = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
                    log.write(clean + "\n")
                    log.flush()
                    cap = re.search(r"I\s*\((\d+)\)\s+capture_task: Frame (\d+) occupancy P1=([EF])\s+\([^)]*\)\s+P2=([EF])\s+\([^)]*\)\s+P3=([EF])", clean)
                    ack = re.search(r"I\s*\((\d+)\)\s+status_task: YoloUNO ACK received: boot=(\d+) frame=(\d+)", clean)
                    if cap:
                        captures.append({"board_ms": int(cap[1]), "frame_seq": int(cap[2]), "occupancy": "".join(cap.groups()[2:])})
                    if ack:
                        acknowledgements.append({"board_ms": int(ack[1]), "boot_id": int(ack[2]), "frame_seq": int(ack[3])})
        finally:
            port.close()

    reader = threading.Thread(target=read_serial, daemon=True)
    reader.start()
    initial = request("/api/status")
    (out / "initial_status.json").write_text(json.dumps(initial, indent=2), encoding="utf-8")
    frames, ocr_frames, errors = {}, {}, []
    begin = time.monotonic()
    latest = initial
    print("ARTIFACTS", out, flush=True)
    with (out / "status_samples.jsonl").open("w", encoding="utf-8") as stream:
        while time.monotonic() - begin < args.seconds:
            try:
                latest = request("/api/status")
                stream.write(json.dumps({"observed_at": dt.datetime.now(TZ).isoformat(), "status": latest}) + "\n")
                stream.flush()
                key = frame_key(latest["frame_id"])
                if key not in frames:
                    frames[key] = latest
                    print("FRAME", key, latest["data_quality"], latest["sensor"]["last"]["occupancy"], flush=True)
                fid = latest.get("ocr_frame_id")
                if fid and frame_key(fid) in frames:
                    readings = latest["plates"]
                    if all(v.get("frame_id") == fid for v in readings.values()):
                        ocr_frames.setdefault(frame_key(fid), readings)
            except Exception as exc:
                errors.append(str(exc))
            stop.wait(0.5)
    stop.set()
    reader.join(timeout=3)
    ended_observation = dt.datetime.now(TZ)
    history = request("/api/history?limit=60")
    (out / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    history_map = {frame_key(v["frame_id"]): v for v in history["frames"]}
    history_checks = []
    for key in sorted(frames):
        record = history_map.get(key)
        if record is None:
            history_checks.append({"frame_id": key, "ok": False, "reason": "not in history"})
            continue
        payload = request("/api/frames/{}/{}/{}.jpg".format(*key), raw=True)
        path = out / "frames" / ("{}_{}_{}.jpg".format(*key))
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(payload)
        image_ok = payload.startswith(b"\xff\xd8") and payload.endswith(b"\xff\xd9")
        from PIL import Image

        with Image.open(path) as image:
            size = list(image.size)
            image.verify()
        slots_match = all(record["slots"][name]["state"] == frames[key]["slots"][name]["state"] for name in expected)
        history_checks.append({"frame_id": key, "ok": image_ok and size == [1600, 1200] and slots_match and record["quality"] == "COMPLETE", "bytes": len(payload), "size": size, "sha256": hashlib.sha256(payload).hexdigest()})

    commands = []
    if args.gate_checks:
        for action in ["CLOSE"] * 3 + ["OPEN"] * 3:
            state = request("/api/status")
            eligible = state["gate"] == "CLOSED" and state["data_quality"] == "OK" and state["data_age_s"] < 10
            if action == "OPEN":
                eligible = eligible and all(v["state"] == "OCCUPIED" for v in state["slots"].values())
            if not eligible:
                commands.append({"action": action, "skipped": True, "reason": "Fresh CLOSED precondition (also FFF for OPEN) no longer satisfied"})
                break
            before = time.perf_counter()
            submitted = request("/api/gate", {"action": action})
            cid = submitted["command_id"]
            deadline = time.monotonic() + 5
            while True:
                result = request("/api/commands/" + cid)
                if result["status"] != "PENDING" or time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
            result["client_observation_ms"] = (time.perf_counter() - before) * 1000
            result["gateway_result_ms"] = None if result.get("finished_at") is None else (result["finished_at"] - result["created_at"]) * 1000
            result["expected"] = {"status": "APPLIED", "code": "ALREADY"} if action == "CLOSE" else {"status": "REJECTED", "code": "REJECTED_FULL"}
            result["pass"] = all(result[k] == v for k, v in result["expected"].items())
            commands.append(result)
            print("COMMAND", action, cid, result["status"], result.get("code"), flush=True)
            if not result["pass"]:
                break
            time.sleep(0.3)

    unique_caps = {v["frame_seq"]: v for v in captures}
    caps = sorted(unique_caps.values(), key=lambda v: v["frame_seq"])
    intervals = [b["board_ms"] - a["board_ms"] for a, b in zip(caps, caps[1:]) if b["frame_seq"] == a["frame_seq"] + 1]
    boot_ids = {key[1] for key in frames}
    ack_map = {(v["boot_id"], v["frame_seq"]): v for v in acknowledgements}
    matching = [v for v in caps if any((boot, v["frame_seq"]) in ack_map for boot in boot_ids)]
    checked_plates = [{"frame_id": key, "slot": slot, "expected": expected[slot], "observed": reading.get("plate"), "color": reading.get("color"), "pass": reading.get("status") == "READ" and reading.get("plate") == expected[slot] and reading.get("color") == "BLUE"} for key, values in sorted(ocr_frames.items()) for slot, reading in values.items()]
    final = request("/api/status")
    summary = {
        "started_at": started.isoformat(), "observation_ended_at": ended_observation.isoformat(),
        "finished_at": dt.datetime.now(TZ).isoformat(), "requested_observation_s": args.seconds,
        "scene": {"occupancy": "FFF", "plates": expected, "colors": "BLUE"},
        "serial": serial_state, "captures": caps, "acks": acknowledgements,
        "capture_intervals_ms": stats(intervals), "ack_matching_captures": len(matching),
        "gateway_unique_frames": len(frames), "gateway_frame_ids": [list(k) for k in sorted(frames)],
        "gateway_healthy_frames": sum(v["data_quality"] == "OK" for v in frames.values()),
        "gateway_matching_scene_frames": sum(all(r["state"] == "OCCUPIED" for r in v["slots"].values()) for v in frames.values()),
        "ocr_unique_frames": len(ocr_frames), "ocr_roi_checks": checked_plates,
        "history_checks": history_checks, "commands": commands, "http_observation_errors": errors,
        "connections_initial": initial["connections"], "connections_final": final["connections"],
        "stats_initial": initial["stats"], "stats_final": final["stats"],
        "scope": "Live fixed FFF scene; no board reboot, reset, firmware upload, service shutdown or CoreIOT RPC trigger. Gate commands test only ALREADY/CLOSED and FULL rejection; servo travel is not measured.",
    }
    (out / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "final_status.json").write_text(json.dumps(final, indent=2), encoding="utf-8")
    print("SUMMARY", json.dumps({"frames": len(frames), "serial_captures": len(caps), "matching_acks": len(matching), "ocr_frames": len(ocr_frames), "ocr_correct_rois": sum(v["pass"] for v in checked_plates), "history_ok": sum(v["ok"] for v in history_checks), "commands_pass": sum(v.get("pass", False) for v in commands), "intervals_ms": stats(intervals)}), flush=True)
    print("RESULT", out / "results.json", flush=True)
    client.close()


if __name__ == "__main__":
    main()
