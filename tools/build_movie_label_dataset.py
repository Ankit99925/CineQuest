import argparse
import json
import os
import subprocess
from pathlib import Path


def load_json(path, default=None):
    if not path.exists():
        return default if default is not None else []

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def normalize_path(path):
    return str(Path(path).as_posix())


def visual_items_from_run(data_dir):
    visual_path = data_dir / "movie_windows_visual.json"
    visual_items = load_json(visual_path, [])

    items = []

    for window in visual_items:
        window_index = window.get("window_index")
        visual_context = window.get("visual_context") or {}

        for frame in visual_context.get("frames", []):
            frame_path = frame.get("path")

            if not frame_path:
                continue

            items.append({
                "item_id": f"window_{int(window_index):04d}_{frame.get('label', 'frame')}",
                "timestamp": safe_float(frame.get("timestamp", window.get("start", 0))),
                "image_path": normalize_path(frame_path),
                "source": "movie_windows_visual",
                "window_index": window_index,
                "window_start": window.get("start"),
                "window_end": window.get("end"),
                "frame_label": frame.get("label"),
                "model_scene_type": frame.get("scene_type"),
                "model_is_cutscene_like": frame.get("is_cutscene_like"),
                "model_is_gameplay": frame.get("is_gameplay"),
                "model_is_menu": frame.get("is_menu"),
                "model_is_black_or_fade": frame.get("is_black_or_fade"),
                "model_description": frame.get("description", ""),
                "window_visual_type": visual_context.get("window_visual_type"),
            })

    return items


def sample_items_evenly(items, max_items):
    if max_items is None or max_items <= 0 or len(items) <= max_items:
        return items

    if max_items == 1:
        return [items[len(items) // 2]]

    step = (len(items) - 1) / (max_items - 1)
    selected = []
    used = set()

    for i in range(max_items):
        index = round(i * step)

        if index in used:
            continue

        selected.append(items[index])
        used.add(index)

    return selected


def extract_frame(video_path, timestamp, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-ss", str(timestamp),
        "-i", video_path,
        "-frames:v", "1",
        "-vf", "scale=640:-1",
        "-q:v", "5",
        str(output_path),
    ]

    subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def get_video_duration(video_path):
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    try:
        return float(result.stdout.strip())
    except Exception:
        return None


def extracted_items_from_video(run_dir, video_path, every_seconds, max_items):
    if not video_path or not every_seconds:
        return []

    duration = get_video_duration(video_path)

    if not duration:
        return []

    timestamps = []
    t = 0.0

    while t < duration:
        timestamps.append(round(t, 2))
        t += every_seconds

    timestamps = sample_items_evenly(timestamps, max_items)
    output_root = run_dir / "data" / "manual_label_frames"
    items = []

    for i, timestamp in enumerate(timestamps):
        output_path = output_root / f"frame_{i:05d}_{int(timestamp)}.jpg"
        extract_frame(video_path, timestamp, output_path)

        if not output_path.exists():
            continue

        items.append({
            "item_id": f"sample_{i:05d}_{int(timestamp)}",
            "timestamp": timestamp,
            "image_path": normalize_path(output_path),
            "source": "manual_interval_sample",
            "window_index": None,
            "window_start": None,
            "window_end": None,
            "frame_label": "sample",
            "model_scene_type": None,
            "model_description": "",
            "window_visual_type": None,
        })

    return items


def dedupe_items(items):
    seen = set()
    deduped = []

    for item in sorted(items, key=lambda x: (safe_float(x.get("timestamp", 0)), x.get("item_id", ""))):
        key = item.get("image_path")

        if not key or key in seen:
            continue

        seen.add(key)
        deduped.append(item)

    return deduped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    parser.add_argument("--video", default=None, help="Optional source video for interval sampling")
    parser.add_argument("--every", type=float, default=None, help="Extract one label frame every N seconds")
    parser.add_argument("--max-items", type=int, default=300, help="Evenly cap label items")
    parser.add_argument("--no-existing-keyframes", action="store_true")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    data_dir = run_dir / "data"

    items = []

    if not args.no_existing_keyframes:
        items.extend(visual_items_from_run(data_dir))

    items.extend(
        extracted_items_from_video(
            run_dir=run_dir,
            video_path=args.video,
            every_seconds=args.every,
            max_items=args.max_items,
        )
    )

    items = dedupe_items(items)
    items = sample_items_evenly(items, args.max_items)

    output_path = data_dir / "movie_label_items.json"
    save_json(output_path, items)

    print(f"Movie label items saved: {output_path}")
    print(f"Label items: {len(items)}")


if __name__ == "__main__":
    main()
