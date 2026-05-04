import argparse
import json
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


def make_timestamps(start, end, every):
    timestamps = []
    t = start

    while t <= end:
        timestamps.append(round(t, 2))
        t += every

    if not timestamps or timestamps[-1] < end:
        timestamps.append(round(end, 2))

    return timestamps


def dedupe_by_id(items):
    deduped = {}

    for item in items:
        deduped[item["item_id"]] = item

    return sorted(
        deduped.values(),
        key=lambda x: (safe_float(x.get("timestamp", 0)), x.get("item_id", "")),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", help="Source video path")
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    parser.add_argument("--blocks", default="movie_scene_blocks_safe.json")
    parser.add_argument("--every", type=float, default=5.0)
    parser.add_argument("--scene-id", default=None, help="Optional single scene_id to sample")
    parser.add_argument("--replace-items", action="store_true")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    data_dir = run_dir / "data"
    blocks = load_json(data_dir / args.blocks, [])

    if args.scene_id:
        blocks = [
            block for block in blocks
            if block.get("scene_id") == args.scene_id
        ]

    existing_items = []

    if not args.replace_items:
        existing_items = load_json(data_dir / "movie_label_items.json", [])

    new_items = []
    frame_root = data_dir / "movie_block_label_frames"

    for block in blocks:
        scene_id = block.get("scene_id")
        start = safe_float(block.get("safe_start", 0))
        end = safe_float(block.get("safe_end", start))

        if end <= start:
            continue

        for i, timestamp in enumerate(make_timestamps(start, end, args.every)):
            output_path = frame_root / scene_id / f"frame_{i:04d}_{int(timestamp)}.jpg"
            extract_frame(args.video, timestamp, output_path)

            if not output_path.exists():
                continue

            new_items.append({
                "item_id": f"block_{scene_id}_{i:04d}_{int(timestamp)}",
                "timestamp": timestamp,
                "image_path": str(output_path.as_posix()),
                "source": "movie_block_refinement_sample",
                "scene_id": scene_id,
                "block_safe_start": start,
                "block_safe_end": end,
                "frame_label": "block_refine",
                "model_scene_type": None,
                "model_description": "",
                "window_visual_type": None,
            })

    all_items = dedupe_by_id(existing_items + new_items)
    save_json(data_dir / "movie_label_items.json", all_items)

    print(f"Movie label items updated: {data_dir / 'movie_label_items.json'}")
    print(f"New block label items: {len(new_items)}")
    print(f"Total label items: {len(all_items)}")


if __name__ == "__main__":
    main()
