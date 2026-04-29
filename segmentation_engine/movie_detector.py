import json
import os


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def overlaps(a_start, a_end, b_start, b_end):
    return a_start <= b_end and b_start <= a_end


def build_movie_candidates(data_dir, min_duration=20, before_buffer=5, after_buffer=8):
    events_path = os.path.join(data_dir, "events.json")
    audio_path = os.path.join(data_dir, "audio_events.json")
    motion_path = os.path.join(data_dir, "motion_events.json")

    ocr_events = load_json(events_path)
    audio_events = load_json(audio_path)
    motion_events = load_json(motion_path)

    candidates = []

    for event in ocr_events:
        text = event.get("text", "")
        start = event["start"]
        end = event["end"]

        # story/dialogue-like OCR
        has_dialogue_signal = (
            "?" in text
            or "!" in text
            or len(text.split()) >= 6
        )

        if not has_dialogue_signal:
            continue

        audio_score = 0
        for audio in audio_events:
            if overlaps(start - 5, end + 5, audio["start"], audio["end"]):
                audio_score += audio.get("max_audio_score", 0)

        # movie/story moments usually have audio/dialogue
        if audio_score <= 0:
            continue

        motion_score = 0
        for motion in motion_events:
            if overlaps(start - 5, end + 5, motion["start"], motion["end"]):
                motion_score += motion.get("max_motion_score", 0)

        # avoid very chaotic combat-style clips
        if motion_score > 160:
            continue

        clip_start = max(0, start - before_buffer)
        clip_end = end + after_buffer

        if clip_end - clip_start < min_duration:
            clip_end = clip_start + min_duration

        candidates.append({
            "start": int(clip_start),
            "end": int(clip_end),
            "type": "movie_candidate",
            "reason": "dialogue_audio_story",
            "text": text,
            "audio_score": round(audio_score, 2),
            "motion_score": round(motion_score, 2),
            "final_score": round(audio_score + 20 - (motion_score * 0.2), 2)
        })

    # strongest first
    candidates = sorted(candidates, key=lambda x: x["final_score"], reverse=True)

    # keep top 10 for now
    candidates = candidates[:10]

    output_path = os.path.join(data_dir, "movie_candidates.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(candidates, f, indent=4)

    print(f"Movie candidates saved: {output_path}")
    return candidates
