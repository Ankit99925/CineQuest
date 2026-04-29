import os
import json
from segmentation_engine.clip_extractor import cut_clip

SEGMENTS_PATH = "/home/bhopali/cinequest/data/mission_segments.json"

def load_segments():
    with open(SEGMENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def cut_mission_clips(video_path, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    segments = load_segments()

    for i, segment in enumerate(segments):
        start_time = max(0, segment["start"] - 10)
        end_time = segment["end"] + 120

        safe_name = segment["mission"].lower().replace(" ", "_")
        filename = os.path.join(output_dir, f"mission_{i}_{safe_name}_{segment['start']}_{segment['end']}.mp4")

        print(f"Cutting mission: {filename}")
        print(f"Events found: {len(segment['events'])}")

        cut_clip(video_path, start_time, end_time, filename)

if __name__ == "__main__":
    cut_mission_clips()
