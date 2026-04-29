import json
import os

TIMELINE_PATH = "/home/bhopali/cinequest/data/timeline.json"
OUTPUT_PATH = "/home/bhopali/cinequest/data/walkthrough_segments.json"


def load_timeline():
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_walkthrough_segments():
    timeline = load_timeline()
    segments = []

    for i, event in enumerate(timeline):
        start = max(0, event["start"] - 60)
        end = event["end"] + 120

        segment = {
            "start": start,
            "end": end,
            "type": "walkthrough_segment",
            "reason": event.get("text", ""),
            "source_event_start": event["start"],
            "source_event_end": event["end"]
        }

        segments.append(segment)

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(segments, f, indent=4)

    print(f"Walkthrough segments saved: {OUTPUT_PATH}")

    return segments


if __name__ == "__main__":
    segments = build_walkthrough_segments()

    print("\n=== WALKTHROUGH SEGMENTS ===")
    for s in segments:
        print(s)
