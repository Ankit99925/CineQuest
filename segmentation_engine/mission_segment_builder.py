import json
import os



def load_matches(data_dir):
    with open(os.path.join(data_dir, "guide_matches.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def build_mission_segments(data_dir, max_gap=250):
    matches = load_matches(data_dir)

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

    with open(os.path.join(data_dir, "mission_segments.json"), "w", encoding="utf-8") as f:
        json.dump(segments, f, indent=4)

    print(f"Mission segments saved: {os.path.join(data_dir, 'mission_segments.json')}")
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
