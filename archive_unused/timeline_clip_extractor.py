import json
from segmentation_engine.clip_extractor import cut_clip

TIMELINE_PATH = "/home/bhopali/cinequest/data/timeline.json"

def load_timeline():
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def cut_timeline_clips():
    timeline = load_timeline()

    for i, item in enumerate(timeline):
        if item["end"] <= item["start"]:
            print(f"Skipping bad timeline item: {item}")
            continue
        start_time = max(0, item["start"] - 5)
        end_time = item["end"] + 8

        filename = f"timeline_clip_{i}_{item['start']}_{item['end']}.mp4"

        print(f"Cutting: {filename}")
        print(f"Reason: {item.get('text', '')}")

        cut_clip(start_time, end_time, filename)

if __name__ == "__main__":
    cut_timeline_clips()
