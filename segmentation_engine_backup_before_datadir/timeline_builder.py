import json
import os
from segmentation_engine.clean_text import is_objective_line

OCR_EVENTS_PATH = "/home/bhopali/cinequest/data/events.json"
MOTION_EVENTS_PATH = "/home/bhopali/cinequest/data/motion_events.json"


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def events_overlap(a, b, buffer=2):
    return a["start"] <= b["end"] + buffer and b["start"] <= a["end"] + buffer


def build_timeline(data_dir, ):
    ocr_events = load_json(OCR_EVENTS_PATH)
    motion_events = load_json(MOTION_EVENTS_PATH)

    timeline = []

    for ocr in ocr_events:
        text = ocr.get("text", "").lower().strip()

        valid_starts = ("objective", "use ", "enter ", "reach ", "talk ", "find ", "go to ")

        if not text.startswith(valid_starts):
            continue
        merged = {
            "start": ocr["start"],
            "end": ocr["end"],
            "type": "ocr",
            "text": ocr.get("text", ""),
            "motion": False
        }

        for motion in motion_events:
            if events_overlap(ocr, motion):
                merged["start"] = min(merged["start"], motion["start"])
                merged["end"] = max(merged["end"], motion["end"])
                merged["type"] = "ocr+motion"
                merged["motion"] = True

        timeline.append(merged)

    os.makedirs(data_dir, exist_ok=True)

    with open(os.path.join(data_dir, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=4)

    print(f"Timeline saved: {os.path.join(data_dir, "timeline.json")}")

    return timeline


if __name__ == "__main__":
    timeline = build_timeline()

    print("\n=== TIMELINE ===")
    for item in timeline:
        print(item)
