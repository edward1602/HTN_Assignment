"""Train the parking E/F edge classifier and export firmware coefficients."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score
from sklearn.model_selection import StratifiedShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "parking_dataset/data/samples"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
HEADER = ROOT / "sensor_camera_firmware/components/parking_inference/edge_model_data.h"
WIDTH, HEIGHT = 200, 150  # UXGA JPEG decoded at 1/8 scale on ESP32-S3.
ROI_X = ((0, 66), (66, 134), (134, 200))
ROI_Y = (38, 117)
SEED = 2026


def records_from_manifest(root: Path) -> list[dict]:
    with (root / "labels.jsonl").open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
    numbers = [int(record["sample_number"]) for record in records]
    if sorted(numbers) != list(range(1, 321)):
        raise ValueError("Expected exactly one record for each sample 1..320")
    return records


def small_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        if image.size != (1600, 1200):
            raise ValueError(f"Expected UXGA 1600x1200: {path}: {image.size}")
        # libjpeg's reduced IDCT is the closest PC equivalent to ESP JPEG 1/8.
        image.draft("RGB", (WIDTH, HEIGHT))
        image = image.convert("RGB")
        if image.size != (WIDTH, HEIGHT):
            raise ValueError(f"JPEG 1/8 decode unavailable: {path}: {image.size}")
        return np.asarray(image, dtype=np.uint8)


def edge_features(rgb: np.ndarray, slot_index: int) -> np.ndarray:
    """Exact integer operations mirrored by firmware edge_features.c."""
    x0, x1 = ROI_X[slot_index]
    y0, y1 = ROI_Y
    xs = x0 + ((2 * np.arange(32) + 1) * (x1 - x0)) // 64
    ys = y0 + ((2 * np.arange(32) + 1) * (y1 - y0)) // 64
    pixels = rgb[ys[:, None], xs[None, :]].astype(np.uint16)
    gray = ((77 * pixels[:, :, 0] + 150 * pixels[:, :, 1]
             + 29 * pixels[:, :, 2] + 128) >> 8).astype(np.int16)
    left = np.concatenate((gray[:, :1], gray[:, :-1]), axis=1)
    up = np.concatenate((gray[:1, :], gray[:-1, :]), axis=0)
    edge = np.minimum(255, 3 * (np.abs(gray - left) + np.abs(gray - up)))
    # Round the average of each 2x2 block to an unsigned byte.
    reduced = edge.reshape(16, 2, 16, 2).sum(axis=(1, 3))
    return ((reduced + 2) // 4).astype(np.uint8).reshape(256)


def load_dataset(root: Path) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    features, labels, rows = [], [], []
    for record in records_from_manifest(root):
        number = int(record["sample_number"])
        full = root / record["full_file"]
        rgb = small_rgb(full)
        slots = {slot["slot"]: slot for slot in record["slots"]}
        for index, name in enumerate(("P1", "P2", "P3")):
            slot = slots[name]
            label = {"E": 0, "F": 1}[slot["state"]]
            roi = root / record["roi_files"][name]
            if not roi.is_file() or f"{name}-{slot['state']}-" not in roi.name:
                raise ValueError(f"Missing or inconsistent ROI for sample {number}: {roi}")
            features.append(edge_features(rgb, index))
            labels.append(label)
            rows.append({"sample_number": number, "session_id": record["session_id"],
                         "combination": "".join(slots[s]["state"] for s in ("P1", "P2", "P3")),
                         "slot": name, "state": slot["state"], "file": str(full)})
    return np.stack(features), np.asarray(labels, dtype=np.uint8), rows


def split_indices(rows: list[dict]) -> dict[str, np.ndarray]:
    s1 = [row for row in rows if row["slot"] == "P1" and row["session_id"] == "S1"]
    if len(s1) != 160:
        raise ValueError("Expected 160 S1 images")
    splitter = StratifiedShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    tr, val = next(splitter.split(np.arange(len(s1)), [row["combination"] for row in s1]))
    train_numbers = {s1[i]["sample_number"] for i in tr}
    val_numbers = {s1[i]["sample_number"] for i in val}
    return {
        "train": np.asarray([i for i, row in enumerate(rows) if row["sample_number"] in train_numbers]),
        "validation_s1": np.asarray([i for i, row in enumerate(rows) if row["sample_number"] in val_numbers]),
        "test_s2": np.asarray([i for i, row in enumerate(rows) if row["session_id"] == "S2"]),
    }


def report(y: np.ndarray, scores: np.ndarray, rows: list[dict]) -> dict:
    pred = scores >= 0.5
    result = {"count": len(y), "accuracy": float(accuracy_score(y, pred)),
              "roc_auc": float(roc_auc_score(y, scores)),
              "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist()}
    result["by_slot"] = {}
    for name in ("P1", "P2", "P3"):
        mask = np.asarray([row["slot"] == name for row in rows])
        result["by_slot"][name] = {
            "accuracy": float(accuracy_score(y[mask], pred[mask])),
            "confusion_matrix": confusion_matrix(y[mask], pred[mask], labels=[0, 1]).tolist(),
        }
    result["errors"] = [
        {"sample_number": rows[i]["sample_number"], "slot": rows[i]["slot"],
         "expected": rows[i]["state"], "occupied_probability": round(float(scores[i]), 6)}
        for i in np.flatnonzero(pred != y)
    ]
    return result


def export_header(weights: np.ndarray, bias: float, path: Path) -> None:
    lines = ["// Generated by tinyml_training/parking_occupancy/train.py. Do not edit by hand.",
             "#pragma once", "", "#define EDGE_FEATURE_COUNT 256", "",
             f"static const float edge_model_bias = {bias:.12g}f;",
             "static const float edge_model_weights[EDGE_FEATURE_COUNT] = {"]
    for offset in range(0, len(weights), 8):
        lines.append("    " + ", ".join(f"{value:.12g}f" for value in weights[offset:offset + 8]) + ",")
    lines += ["};", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, default=SAMPLES)
    parser.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    parser.add_argument("--header", type=Path, default=HEADER)
    args = parser.parse_args()
    x, y, rows = load_dataset(args.dataset_root)
    groups = split_indices(rows)
    # Standardization is fused into the exported linear weights and bias.
    model = make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=2000, random_state=SEED))
    model.fit(x[groups["train"]].astype(np.float32) / 255.0, y[groups["train"]])
    scaler, classifier = model.steps[0][1], model.steps[1][1]
    weights = (classifier.coef_[0] / scaler.scale_) / 255.0
    bias = float(classifier.intercept_[0] - np.dot(classifier.coef_[0], scaler.mean_ / scaler.scale_))
    result = {"preprocess": {"jpeg_scale": "1/8", "decoded_size": [WIDTH, HEIGHT],
                              "roi_x": ROI_X, "roi_y": ROI_Y, "feature_size": [16, 16],
                              "class_mapping": {"FREE": 0, "OCCUPIED": 1}},
              "splits": {}}
    for name, indices in groups.items():
        scores = model.predict_proba(x[indices].astype(np.float32) / 255.0)[:, 1]
        logits = bias + x[indices].astype(np.float64) @ weights
        if not np.allclose(scores, 1.0 / (1.0 + np.exp(-logits)), atol=1e-6):
            raise AssertionError("Exported coefficients differ from scikit-learn")
        result["splits"][name] = report(y[indices], scores, [rows[i] for i in indices])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    export_header(weights, bias, args.header)
    for name, metrics in result["splits"].items():
        print(f"{name}: {metrics['accuracy']:.1%} ({metrics['count']} ROI), "
              f"AUC {metrics['roc_auc']:.3f}, errors {len(metrics['errors'])}")
    print(f"Report: {args.output_dir / 'evaluation.json'}")
    print(f"Firmware model: {args.header}")


if __name__ == "__main__":
    main()
