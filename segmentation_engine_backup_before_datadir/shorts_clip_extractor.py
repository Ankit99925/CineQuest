import os
import json
from segmentation_engine.clip_extractor import cut_clip

CANDIDATES_PATH = "/home/bhopali/cinequest/data/shorts_candidates.json"

def load_candidates():
    with open(CANDIDATES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def cut_shorts_clips(video_path, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    candidates = load_candidates()

    for i, item in enumerate(candidates):
        start_time = item["start"]
        end_time = item["end"]

        filename = os.path.join(output_dir, f"short_{i}_{start_time}_{end_time}.mp4")

        print(f"Cutting short: {filename}")
        print(f"Reason: {item.get('reason', '')}")

        cut_clip(video_path, start_time, end_time, filename)

if __name__ == "__main__":
    cut_shorts_clips()
