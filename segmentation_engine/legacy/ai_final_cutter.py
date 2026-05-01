import json
import os
from segmentation_engine.clip_extractor import cut_clip


def cut_ai_final_clips(video_path, data_dir, clips_root_dir, mode):
    metadata_path = os.path.join(data_dir, f"{mode}_metadata.json")
    output_dir = os.path.join(clips_root_dir, f"{mode}_ai")

    os.makedirs(output_dir, exist_ok=True)

    with open(metadata_path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    selected = []

    for item in metadata:
        if not item.get("ai_keep"):
            continue

        start = item.get("ai_adjusted_start") or item.get("start")
        end = item.get("ai_adjusted_end") or item.get("end")

        if start is None or end is None:
            continue

        start = int(start)
        end = int(end)

        if end <= start:
            continue

        selected.append({
            **item,
            "final_start": start,
            "final_end": end
        })

    # movie mode must be chronological
    selected = sorted(selected, key=lambda x: x["final_start"])

    for i, item in enumerate(selected):
        start = item["final_start"]
        end = item["final_end"]

        filename = os.path.join(
            output_dir,
            f"{mode}_ai_{i}_{start}_{end}.mp4"
        )

        print(f"Cutting AI-approved clip: {filename}")
        print(f"AI score: {item.get('ai_score')}")
        print(f"AI reason: {item.get('ai_reason')}")

        cut_clip(video_path, start, end, filename)

    print(f"AI-approved clips saved to: {output_dir}")
