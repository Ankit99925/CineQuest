import json
import os

MATCHES_PATH = "/home/bhopali/cinequest/data/guide_matches.json"
OUTPUT_PATH = "/home/bhopali/cinequest/data/mission_segments.json"


def load_matches():
    with open(MATCHES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_mission_segments(data_dir, max_gap=250):
    matches = load_matches()

    # keep only matched events
    matched = [m for m in matches if m.get("is_match")]

    # sort by time
    matched = sorted(matched, key=lambda x: x["start"])

    segments = []
    current = None

    for item in matched:
        if current is None:
            current = {
                "start": item["start"],
                "end": item["end"],
                "mission": item["mission"],
                "events": [item]
            }
            continue

        gap = item["start"] - current["end"]

        if gap <= max_gap:
            current["end"] = max(current["end"], item["end"])
            current["events"].append(item)
        else:
            segments.append(current)
            current = {
                "start": item["start"],
                "end": item["end"],
                "mission": item["mission"],
                "events": [item]
            }

    if current is not None:
        segments.append(current)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(segments, f, indent=4)

    print(f"Mission segments saved: {OUTPUT_PATH}")
    return segments


if __name__ == "__main__":
    segments = build_mission_segments()

    print("\n=== MISSION SEGMENTS ===")
    for s in segments:
        print({
            "start": s["start"],
            "end": s["end"],
            "mission": s["mission"],
            "event_count": len(s["events"])
        })
