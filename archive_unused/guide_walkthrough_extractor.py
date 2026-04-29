import json
from segmentation_engine.clip_extractor import cut_clip

MATCHES_PATH = "/home/bhopali/cinequest/data/guide_matches.json"


def load_matches():
    with open(MATCHES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def cut_guide_walkthroughs():
    matches = load_matches()

    matched = [m for m in matches if m.get("is_match")]

    if not matched:
        print("No guide-matched walkthrough segments found. No clips cut.")
        return

    for i, item in enumerate(matched):
        start_time = max(0, item["start"] - 60)
        end_time = item["end"] + 120

        safe_name = item["mission"].lower().replace(" ", "_")
        filename = f"guide_walkthrough_{i}_{safe_name}.mp4"

        print(f"Cutting guide walkthrough: {filename}")
        print(f"Mission: {item['mission']}")
        print(f"Reason: {item['text']}")

        cut_clip(start_time, end_time, filename)


if __name__ == "__main__":
    cut_guide_walkthroughs()
