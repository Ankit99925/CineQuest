import os
import json
from segmentation_engine.clip_extractor import cut_clip


def load_segments(data_dir):
    with open(os.path.join(data_dir, "mission_segments.json"), "r", encoding="utf-8") as f:
        return json.load(f)

def cut_mission_clips(video_path, output_dir, data_dir):
    os.makedirs(output_dir, exist_ok=True)
    segments = load_segments(data_dir)

    for i, segment in enumerate(segments):
        start_time = max(0, segment["start"] - 10)
        end_time = segment["end"] + 120

        safe_name = segment["mission"].lower().replace(" ", "_")
        filename = os.path.join(output_dir, f"mission_{i}_{safe_name}_{segment['start']}_{segment['end']}.mp4")

        print(f"Cutting mission: {filename}")
        print(f"Events found: {len(segment['events'])}")

        cut_clip(video_path, start_time, end_time, filename)

