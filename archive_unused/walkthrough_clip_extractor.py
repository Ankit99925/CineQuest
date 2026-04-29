import json
from segmentation_engine.clip_extractor import cut_clip

SEGMENTS_PATH = "/home/bhopali/cinequest/data/walkthrough_segments.json"

def load_segments():
    with open(SEGMENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def cut_walkthrough_clips():
    segments = load_segments()

    for i, segment in enumerate(segments):
        start_time = segment["start"]
        end_time = segment["end"]

        filename = f"walkthrough_{i}_{start_time}_{end_time}.mp4"

        print(f"Cutting walkthrough: {filename}")
        print(f"Reason: {segment.get('reason', '')}")

        cut_clip(start_time, end_time, filename)

if __name__ == "__main__":
    cut_walkthrough_clips()
