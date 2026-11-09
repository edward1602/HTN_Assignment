"""Train a Keras logistic classifier and export a full-INT8 TFLite model."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score
from sklearn.model_selection import StratifiedShuffleSplit


ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "parking_dataset/data/samples"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
HEADER = ROOT / "sensor_camera_firmware/components/parking_inference/model_data.h"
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


def report(y: np.ndarray, logits: np.ndarray, rows: list[dict]) -> dict:
    pred = logits >= 0.0
    result = {"count": len(y), "accuracy": float(accuracy_score(y, pred)),
              "roc_auc": float(roc_auc_score(y, logits)),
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
         "expected": rows[i]["state"], "logit": round(float(logits[i]), 6)}
        for i in np.flatnonzero(pred != y)
    ]
    return result


def int8_logits(model_bytes: bytes, features: np.ndarray) -> tuple[np.ndarray, dict]:
    import tensorflow as tf

    interpreter = tf.lite.Interpreter(model_content=model_bytes)
    interpreter.allocate_tensors()
    inputs = interpreter.get_input_details()
    outputs = interpreter.get_output_details()
    if (len(inputs) != 1 or len(outputs) != 1 or inputs[0]["dtype"] != np.int8
            or outputs[0]["dtype"] != np.int8):
        raise ValueError("Expected one INT8 input and one INT8 output")
    if list(inputs[0]["shape"]) != [1, 256] or list(outputs[0]["shape"]) != [1, 1]:
        raise ValueError("Unexpected TFLite tensor shape")
    in_scale, in_zero = inputs[0]["quantization"]
    out_scale, out_zero = outputs[0]["quantization"]
    if in_scale <= 0 or out_scale <= 0:
        raise ValueError("Missing INT8 quantization parameters")
    logits = np.empty(len(features), dtype=np.float32)
    for i, row in enumerate(features):
        quantized = np.clip(np.rint(row.astype(np.float32) / in_scale + in_zero), -128, 127).astype(np.int8)
        interpreter.set_tensor(inputs[0]["index"], quantized.reshape(1, 256))
        interpreter.invoke()
        raw = int(interpreter.get_tensor(outputs[0]["index"])[0, 0])
        logits[i] = (raw - out_zero) * out_scale
    return logits, {"input_scale": float(in_scale), "input_zero_point": int(in_zero),
                    "output_scale": float(out_scale), "output_zero_point": int(out_zero)}


def export_header(model_bytes: bytes, path: Path) -> None:
    lines = ["// Generated by tinyml_training/parking_occupancy/train.py. Do not edit.",
             "#pragma once", "", "#include <cstddef>", "#include <cstdint>", "",
             "alignas(16) static const uint8_t parking_model_data[] = {"]
    for offset in range(0, len(model_bytes), 12):
        lines.append("    " + ", ".join(f"0x{byte:02x}" for byte in model_bytes[offset:offset + 12]) + ",")
    lines += ["};", "static constexpr size_t parking_model_size = sizeof(parking_model_data);", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, default=SAMPLES)
    parser.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    parser.add_argument("--header", type=Path, default=HEADER)
    parser.add_argument("--epochs", type=int, default=120)
    args = parser.parse_args()

    import tensorflow as tf

    tf.keras.utils.set_random_seed(SEED)
    x, y, rows = load_dataset(args.dataset_root)
    groups = split_indices(rows)
    x_float = x.astype(np.float32)  # Same 0..255 edge feature units as firmware.
    mean = x_float[groups["train"]].mean(axis=0)
    scale = x_float[groups["train"]].std(axis=0)
    scale = np.where(scale < 1e-8, 1.0, scale)
    x_scaled = (x_float - mean) / scale
    training_model = tf.keras.Sequential([
        tf.keras.Input(shape=(256,), name="edge_features"),
        tf.keras.layers.Dense(1, kernel_regularizer=tf.keras.regularizers.L2(0.13),
                              name="occupied_logit"),
    ])
    training_model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=0.01),
                  loss=tf.keras.losses.BinaryCrossentropy(from_logits=True))
    training_model.fit(x_scaled[groups["train"]], y[groups["train"]],
              validation_data=(x_scaled[groups["validation_s1"]], y[groups["validation_s1"]]),
              batch_size=32, epochs=args.epochs, verbose=0,
              callbacks=[tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=20,
                                                          restore_best_weights=True)])

    # Fold StandardScaler into Dense so firmware still supplies raw uint8 features.
    weights, bias = training_model.layers[0].get_weights()
    folded_weights = weights / scale[:, None]
    folded_bias = bias - mean @ folded_weights
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(256,), name="edge_features"),
        tf.keras.layers.Dense(1, name="occupied_logit"),
    ])
    model.layers[0].set_weights([folded_weights, folded_bias])
    check = training_model.predict(x_scaled, batch_size=64, verbose=0).reshape(-1)
    folded = model.predict(x_float, batch_size=64, verbose=0).reshape(-1)
    if not np.allclose(check, folded, atol=1e-3):
        raise AssertionError("Folded Keras model differs from trained model")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    keras_path = args.output_dir / "parking_occupancy.keras"
    tflite_path = args.output_dir / "parking_occupancy_int8.tflite"
    model.save(keras_path)
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8

    def representative_data():
        for row in x_float[groups["train"]]:
            yield [row.reshape(1, 256)]

    converter.representative_dataset = representative_data
    model_bytes = converter.convert()
    tflite_path.write_bytes(model_bytes)
    int8_all, quantization = int8_logits(model_bytes, x)
    float_all = model.predict(x_float, batch_size=64, verbose=0).reshape(-1)
    result = {"preprocess": {"jpeg_scale": "1/8", "decoded_size": [WIDTH, HEIGHT],
                              "roi_x": ROI_X, "roi_y": ROI_Y, "feature_size": [16, 16],
                              "class_mapping": {"FREE": 0, "OCCUPIED": 1}},
              "model": "Keras Dense(1) logistic classifier; 256 edge features",
              "int8_model_bytes": len(model_bytes), "quantization": quantization,
              "float": {}, "int8": {}}
    for name, indices in groups.items():
        selected = [rows[i] for i in indices]
        result["float"][name] = report(y[indices], float_all[indices], selected)
        result["int8"][name] = report(y[indices], int8_all[indices], selected)
        print(f"{name}: float {result['float'][name]['accuracy']:.1%}, "
              f"INT8 {result['int8'][name]['accuracy']:.1%} ({len(indices)} ROI)")
    (args.output_dir / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    export_header(model_bytes, args.header)
    print(f"Keras: {keras_path}\nINT8: {tflite_path}\nReport: {args.output_dir / 'evaluation.json'}")
    print(f"Firmware model: {args.header}")


if __name__ == "__main__":
    main()
