import argparse
import json
import math
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2


MEDIA_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".m4v"}

POSITIVE_LABELS = {"upload_ready", "usable_with_edit"}
NEGATIVE_LABELS = {"rejected", "bad_clip", "not_interesting", "too_much_dead_air"}


def safe_float(value, default=0.0):
    try:
        value = float(value)

        if math.isnan(value) or math.isinf(value):
            return default

        return value
    except Exception:
        return default


def round_float(value, digits=3):
    return round(safe_float(value), digits)


def label_from_path(path, dataset_dir):
    try:
        relative = path.relative_to(dataset_dir)
    except ValueError:
        return "unknown"

    if len(relative.parts) < 2:
        return "unknown"

    return relative.parts[0].strip().lower()


def target_from_label(label):
    if label in POSITIVE_LABELS:
        return 1

    if label in NEGATIVE_LABELS:
        return 0

    return None


def extract_visual_features(video_path, sample_every=1.0):
    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        raise ValueError(f"Could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration = frame_count / fps if fps > 0 else 0
    frame_interval = max(1, int(round(fps * sample_every)))

    prev_gray = None
    motion_scores = []
    brightness_scores = []
    edge_scores = []
    sampled = 0
    frame_index = 0

    while True:
        ok, frame = cap.read()

        if not ok:
            break

        if frame_index % frame_interval != 0:
            frame_index += 1
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (320, 180), interpolation=cv2.INTER_AREA)
        small_float = small.astype("float32") / 255.0
        edges = cv2.Canny(small, 70, 150)

        brightness_scores.append(float(small_float.mean()))
        edge_scores.append(float((edges > 0).mean()))

        if prev_gray is not None:
            diff = cv2.absdiff(prev_gray, small)
            motion_scores.append(float(diff.mean()))

        prev_gray = small
        sampled += 1
        frame_index += 1

    cap.release()

    if not motion_scores:
        motion_scores = [0.0]

    if not brightness_scores:
        brightness_scores = [0.0]

    if not edge_scores:
        edge_scores = [0.0]

    motion_sorted = sorted(motion_scores)
    edge_sorted = sorted(edge_scores)

    def percentile(values, ratio):
        if not values:
            return 0.0

        index = min(len(values) - 1, max(0, int(round((len(values) - 1) * ratio))))
        return values[index]

    return {
        "duration": round_float(duration, 3),
        "sampled_frames": sampled,
        "motion_mean_raw": round_float(sum(motion_scores) / len(motion_scores)),
        "motion_p95_raw": round_float(percentile(motion_sorted, 0.95)),
        "motion_max_raw": round_float(max(motion_scores)),
        "brightness_mean": round_float(sum(brightness_scores) / len(brightness_scores)),
        "edge_mean": round_float(sum(edge_scores) / len(edge_scores)),
        "edge_p95": round_float(percentile(edge_sorted, 0.95)),
    }


def candidate_from_features(features):
    duration = features["duration"]
    motion_raw = features["motion_p95_raw"]
    edge_mean = features["edge_mean"]

    motion_score = min(70.0, max(0.0, 35.0 + motion_raw * 0.55))
    audio_score = 0.0

    if motion_raw >= 25:
        audio_score = 45.0

    if motion_raw >= 45:
        audio_score = 60.0

    duration_score = 12.0 if 12 <= duration <= 179 else -12.0

    if 15 <= duration <= 60:
        duration_score += 8.0
    elif duration > 75:
        duration_score -= min((duration - 75) * 0.18, 18.0)

    final_score = motion_score * 0.45 + audio_score * 0.35 + duration_score
    sources = ["motion"]

    if audio_score > 0:
        sources.append("audio")

    return {
        "start": 0,
        "end": duration,
        "duration": duration,
        "final_score": round_float(final_score, 2),
        "motion_score": round_float(motion_score, 2),
        "audio_score": round_float(audio_score, 2),
        "ocr_boost": 0,
        "sources": sources,
        "nearby_text": [],
        "candidate_type": "manual_short",
        "sequence_count": 1,
        "manual_motion_raw": motion_raw,
        "manual_edge_mean": edge_mean,
    }


def collect_media_files(dataset_dir):
    files = []

    for path in sorted(dataset_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS:
            files.append(path)

    return files


def import_manual_shorts(dataset_dir, output_path, sample_every=1.0):
    dataset_dir = Path(dataset_dir)
    output_path = Path(output_path)
    records = []
    skipped = []

    for path in collect_media_files(dataset_dir):
        label = label_from_path(path, dataset_dir)
        target = target_from_label(label)

        if target is None:
            skipped.append({
                "path": str(path),
                "reason": f"unsupported label folder: {label}",
            })
            continue

        print(f"Importing {path} [{label}]...")

        try:
            features = extract_visual_features(path, sample_every=sample_every)
            candidate = candidate_from_features(features)
        except Exception as exc:
            skipped.append({
                "path": str(path),
                "reason": str(exc),
            })
            continue

        records.append({
            "clip_id": path.stem,
            "path": str(path),
            "label": label,
            "target": target,
            "features": features,
            "candidate": candidate,
        })

    manifest = {
        "dataset_dir": str(dataset_dir),
        "records": records,
        "skipped": skipped,
        "summary": {
            "records": len(records),
            "skipped": len(skipped),
            "positive": sum(1 for item in records if item["target"] == 1),
            "negative": sum(1 for item in records if item["target"] == 0),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4, ensure_ascii=False)

    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset_dir", default="datasets/manual_shorts", nargs="?")
    parser.add_argument("--output", default="datasets/manual_shorts/manual_shorts_manifest.json")
    parser.add_argument("--sample-every", type=float, default=1.0)
    args = parser.parse_args()

    manifest = import_manual_shorts(
        dataset_dir=args.dataset_dir,
        output_path=args.output,
        sample_every=args.sample_every,
    )

    print(f"Manifest saved: {args.output}")
    print(f"Records: {manifest['summary']['records']}")
    print(f"Positive: {manifest['summary']['positive']}")
    print(f"Negative: {manifest['summary']['negative']}")
    print(f"Skipped: {manifest['summary']['skipped']}")


if __name__ == "__main__":
    main()
