import os
import json
from segmentation_engine.clip_extractor import cut_clip


def load_candidates(data_dir):
    with open(os.path.join(data_dir, "shorts_candidates.json"), "r", encoding="utf-8") as f:
        return json.load(f)

def cut_shorts_clips(video_path, output_dir, data_dir):
    os.makedirs(output_dir, exist_ok=True)
    candidates = load_candidates(data_dir)

    for i, item in enumerate(candidates):
        start_time = item["start"]
        end_time = item["end"]
        start_label = int(round(start_time))
        end_label = int(round(end_time))
        clip_id = item.get("id") or f"short_{i:03d}"
        clip_filename = item.get("clip_filename") or f"{clip_id}_{start_label}_{end_label}.mp4"

        filename = os.path.join(output_dir, clip_filename)

        print(f"Cutting short: {filename}")
        print(f"Reason: {item.get('reason', '')}")

        cut_clip(video_path, start_time, end_time, filename)
