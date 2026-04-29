import json
import os

MOTION_EVENTS_PATH = "/home/bhopali/cinequest/data/motion_events.json"
OUTPUT_PATH = "/home/bhopali/cinequest/data/shorts_candidates.json"
AUDIO_EVENTS_PATH = "/home/bhopali/cinequest/data/audio_events.json"
OCR_EVENTS_PATH = "/home/bhopali/cinequest/data/events.json"


def load_motion_events():
    with open(MOTION_EVENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)
    
def load_audio_events():
    with open(AUDIO_EVENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)
    
def load_ocr_events():
    with open(OCR_EVENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def ocr_boost_for_candidate(candidate, ocr_events):
    boost = 0
    nearby_text = []

    for event in ocr_events:
        overlaps = candidate["start"] <= event["end"] and event["start"] <= candidate["end"]

        if overlaps:
            text = event.get("text", "")
            nearby_text.append(text)

            # basic text boost
            boost += 10

            # stronger boost for dialogue/objective-like text
            if "?" in text or "!" in text:
                boost += 10

            if len(text.split()) >= 5:
                boost += 5

    return boost, nearby_text        

def audio_boost_for_candidate(candidate, audio_events):
    boost = 0

    for audio in audio_events:
        overlaps = candidate["start"] <= audio["end"] and audio["start"] <= candidate["end"]

        if overlaps:
            boost += audio.get("max_audio_score", 0)

    return boost        


def build_shorts_candidates(min_duration=8, before_buffer=6, after_buffer=8):
    motion_events = load_motion_events()
    audio_events = load_audio_events()
    ocr_events = load_ocr_events()

    high_motion = [m for m in motion_events if m.get("type") == "motion"]

    candidates = []

    for i, event in enumerate(high_motion):
        start = max(0, event["start"] - before_buffer)
        end = event["end"] + after_buffer

        if end - start < min_duration:
            end = start + min_duration

        candidate = {
            "start": start,
            "end": end,
            "type": "short_candidate",
            "reason": "high_motion",
            "score": event.get("max_motion_score", 0),
            "source_start": event["start"],
            "source_end": event["end"]
        }

        candidates.append(candidate)

    for candidate in candidates:
        audio_boost = audio_boost_for_candidate(candidate, audio_events)
        ocr_boost, nearby_text = ocr_boost_for_candidate(candidate, ocr_events)

        candidate["audio_boost"] = audio_boost
        candidate["ocr_boost"] = ocr_boost
        candidate["nearby_text"] = nearby_text
        candidate["final_score"] = candidate["score"] + audio_boost + ocr_boost   

    # sort strongest motion candidates first
    candidates = sorted(
        candidates,
        key=lambda x: x["final_score"],
        reverse=True
    )

    selected = []
    min_gap = 30  # seconds between shorts

    for candidate in candidates:
        too_close = False

        for chosen in selected:
            if abs(candidate["start"] - chosen["start"]) < min_gap:
                too_close = True
                break

        if not too_close:
            selected.append(candidate)

        if len(selected) >= 10:
            break

    candidates = selected       

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(candidates, f, indent=4)

    print(f"Shorts candidates saved: {OUTPUT_PATH}")

    return candidates


if __name__ == "__main__":
    candidates = build_shorts_candidates()

    print("\n=== SHORTS CANDIDATES ===")
    for c in candidates:
        print(c)
