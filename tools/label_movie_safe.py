import json
import os
import sys
from pathlib import Path


VALID_LABELS = {"good", "maybe", "bad", "skip"}


def load_json(path, default):
    if not os.path.exists(path):
        return default

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python tools/label_movie_safe.py outputs/runs/<run_id>")
        sys.exit(1)

    run_dir = Path(sys.argv[1])
    data_dir = run_dir / "data"
    clips_dir = run_dir / "clips" / "movie_safe"

    scene_blocks_path = data_dir / "movie_scene_blocks_safe.json"
    if not scene_blocks_path.exists():
        scene_blocks_path = data_dir / "movie_scene_blocks.json"
    labels_path = data_dir / "movie_safe_labels.json"

    if not scene_blocks_path.exists():
        print(f"Missing: {scene_blocks_path}")
        sys.exit(1)

    if not clips_dir.exists():
        print(f"Missing: {clips_dir}")
        sys.exit(1)

    scene_blocks = load_json(scene_blocks_path, [])
    existing_labels = load_json(labels_path, [])

    labels_by_scene_id = {
        item.get("scene_id"): item
        for item in existing_labels
        if item.get("scene_id")
    }

    updated_labels = []

    print("\nMovie Safe Labeling")
    print("-------------------")
    print("Labels:")
    print("  good  = full real cutscene/story scene contained, padding okay")
    print("  maybe = useful but too much garbage / uncertain / partial")
    print("  bad   = false positive")
    print("  skip  = leave unlabeled for now")
    print("")

    for i, block in enumerate(scene_blocks):
        scene_id = block.get("scene_id", f"movie_scene_{i:03d}")
        safe_start = block.get("safe_start")
        safe_end = block.get("safe_end")

        clip_name_prefix = f"movie_safe_{i}_{safe_start}_{safe_end}"
        matching_clips = sorted(clips_dir.glob(f"{clip_name_prefix}*.mp4"))

        clip_file = matching_clips[0].name if matching_clips else ""

        previous = labels_by_scene_id.get(scene_id)

        print("=" * 60)
        print(f"Scene: {scene_id}")
        print(f"Time: {safe_start}–{safe_end}")
        print(f"Clip: {clip_file or 'NOT FOUND'}")
        print(f"Transcript preview:")
        transcript = (block.get("transcript_text") or "").strip()
        print(transcript[:500] + ("..." if len(transcript) > 500 else ""))

        if previous:
            print(f"\nPrevious label: {previous.get('label')}")
            print(f"Previous reason: {previous.get('reason')}")

        label = input("\nLabel [good/maybe/bad/skip] (Enter to keep previous/skip): ").strip().lower()

        if not label:
            if previous:
                updated_labels.append(previous)
            continue

        while label not in VALID_LABELS:
            label = input("Invalid. Label [good/maybe/bad/skip]: ").strip().lower()

        if label == "skip":
            if previous:
                updated_labels.append(previous)
            continue

        reason = input("Reason: ").strip()

        updated_labels.append({
            "scene_id": scene_id,
            "clip_file": clip_file,
            "safe_start": safe_start,
            "safe_end": safe_end,
            "estimated_start": block.get("estimated_start"),
            "estimated_end": block.get("estimated_end"),
            "label": label,
            "reason": reason,
            "source_clip_indexes": block.get("source_clip_indexes", []),
            "source_window_indexes": block.get("source_window_indexes", []),
        })

    save_json(labels_path, updated_labels)

    print("\nSaved labels:")
    print(labels_path)


if __name__ == "__main__":
    main()
