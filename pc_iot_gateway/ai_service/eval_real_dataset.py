"""Đo tỷ lệ đọc đúng biển số trên ảnh OV2640 thật của parking_dataset, so sánh các mức ROI_SCALE.

Mỗi ảnh toàn cảnh 1600×1200 được cắt ba ROI bằng crop_rois của Gateway, gửi tới dịch vụ và ánh xạ bằng
interpret_response như khi chạy thật. Đáp án lấy từ labels.jsonl:
    ô F  đúng khi READ và chuỗi (bỏ '-', '.', khoảng trắng) khớp biển gốc
    ô E  đúng khi NO_PLATE
Chạy khi dịch vụ đang nghe 127.0.0.1:8080, bằng Python của Gateway (cần httpx, Pillow, parking_gateway):
    ..\\gateway\\.venv\\Scripts\\python.exe eval_real_dataset.py --scales 1 2 --csv ket_qua.csv
"""

import argparse
import csv
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT.parents[1] / "parking_dataset" / "data" / "samples"
sys.path.insert(0, str(ROOT.parent / "gateway"))

import httpx

from parking_gateway.plates import PlateStatus, crop_rois, interpret_response, load_rois


def normalize(text):
    return re.sub(r"[-.\s]", "", text or "").upper()


def outcome(state, truth, reading):
    if reading.status is PlateStatus.OCR_UNAVAILABLE:
        return "unavailable"
    if state == "E":
        return "ok" if reading.status is PlateStatus.NO_PLATE else "false_plate"
    if reading.status is PlateStatus.READ:
        return "ok" if normalize(reading.plate) == normalize(truth) else "wrong"
    return reading.status.value.lower()


def percentile(values, q):
    ordered = sorted(values)
    return ordered[round(q * (len(ordered) - 1))]


def report(scale, rows, frame_times):
    print(f"\n=== ROI_SCALE {scale}: {len(frame_times)} ảnh ===")
    for state, label in (("F", "Ô có xe"), ("E", "Ô trống")):
        subset = [row for row in rows if row["state"] == state]
        counts = Counter(row["outcome"] for row in subset)
        ok = counts["ok"]
        print(f"{label}: đúng {ok}/{len(subset)} ({100 * ok / max(len(subset), 1):.1f}%)  {dict(counts)}")
    for key in ("plate_style", "session", "slot"):
        groups = sorted({row[key] for row in rows if row["state"] == "F"})
        parts = []
        for group in groups:
            subset = [row for row in rows if row["state"] == "F" and row[key] == group]
            ok = sum(row["outcome"] == "ok" for row in subset)
            parts.append(f"{group} {ok}/{len(subset)}")
        print(f"  Ô có xe theo {key}: " + ", ".join(parts))
    roi_times = [row["ms"] for row in rows]
    print(
        f"Thời gian một ROI: trung vị {statistics.median(roi_times):.0f} ms, p95 {percentile(roi_times, 0.95):.0f} ms"
    )
    frame_ms = [seconds * 1000 for seconds in frame_times]
    print(
        f"Một khung (3 ROI tuần tự): trung vị {statistics.median(frame_ms):.0f} ms, "
        f"p95 {percentile(frame_ms, 0.95):.0f} ms, lớn nhất {max(frame_ms):.0f} ms"
    )
    failures = [row for row in rows if row["outcome"] != "ok"]
    for row in failures[:12]:
        print(
            f"  sai: mẫu {row['sample']} {row['slot']} {row['state']} đáp án={row['truth']} "
            f"{row['outcome']} ocr={row['ocr_texts']}"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scales", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--step", type=int, default=1, help="lấy 1 ảnh mỗi STEP ảnh")
    parser.add_argument("--rois", default=str(ROOT.parent / "gateway" / "rois.example.json"))
    parser.add_argument("--csv", help="ghi kết quả từng ROI")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    lines = (SAMPLES / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines if line.strip()][:: args.step]
    rois = load_rois(args.rois)
    client = httpx.Client(base_url="http://127.0.0.1:8080", timeout=120, trust_env=False)
    all_rows = []
    for scale in args.scales:
        rows, frame_times = [], []
        for index, record in enumerate(records, 1):
            crops = crop_rois((SAMPLES / record["full_file"]).read_bytes(), rois, scale)
            if index == 1:
                client.post("/api/plates", files={"image_file": ("roi.png", crops["P1"], "image/png")})
            frame_seconds = 0.0
            for slot in record["slots"]:
                start = time.perf_counter()
                response = client.post(
                    "/api/plates", files={"image_file": ("roi.png", crops[slot["slot"]], "image/png")}
                )
                elapsed = time.perf_counter() - start
                frame_seconds += elapsed
                body = response.json() if response.status_code == 200 else {}
                reading = interpret_response(body)
                rows.append(
                    {
                        "scale": scale,
                        "sample": record["sample_number"],
                        "session": record["session_id"],
                        "slot": slot["slot"],
                        "state": slot["state"],
                        "truth": slot["plate"],
                        "plate_style": slot.get("plate_style") or "",
                        "status": reading.status.value,
                        "plate": reading.plate or "",
                        "outcome": outcome(slot["state"], slot["plate"], reading),
                        "ocr_texts": "|".join(str(plate.get("ocr_text")) for plate in body.get("plates", [])),
                        "det_conf": reading.det_conf,
                        "ocr_conf": reading.ocr_conf,
                        "ms": round(elapsed * 1000),
                    }
                )
            frame_times.append(frame_seconds)
            if index % 40 == 0:
                done = sum(row["outcome"] == "ok" for row in rows)
                print(f"scale {scale}: {index}/{len(records)} ảnh, đúng {done}/{len(rows)} ROI", flush=True)
        report(scale, rows, frame_times)
        all_rows.extend(rows)
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=list(all_rows[0]))
            writer.writeheader()
            writer.writerows(all_rows)


if __name__ == "__main__":
    main()
