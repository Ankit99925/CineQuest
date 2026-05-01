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

    # merge into scenes
    scenes = merge_movie_candidates(candidates)

    scenes = [
    s for s in scenes
    if s["duration"] >= 25 and s["motion_score"] < 220]


    # optional: keep top scenes by duration or score
    scenes = sorted(scenes, key=lambda x: x["start"])[:10]

    output_path = os.path.join(data_dir, "movie_candidates.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(scenes, f, indent=4)

    print(f"Movie scenes saved: {output_path}")
    return scenes


def merge_movie_candidates(candidates, gap_threshold=20, pre_buffer=8, post_buffer=8):
    if not candidates:
        return []

    # sort by start time
    candidates = sorted(candidates, key=lambda x: x["start"])

    merged = []
    current = candidates[0].copy()

    for nxt in candidates[1:]:
        gap = nxt["start"] - current["end"]

        if gap <= gap_threshold:
            # merge
            current["end"] = max(current["end"], nxt["end"])
            current["audio_score"] += nxt.get("audio_score", 0)
            current["motion_score"] += nxt.get("motion_score", 0)
        else:
            merged.append(current)
            current = nxt.copy()

    merged.append(current)

    # apply buffers
    final_scenes = []
    for m in merged:
        start = max(0, m["start"] - pre_buffer)
        end = m["end"] + post_buffer

        final_scenes.append({
            "start": int(start),
            "end": int(end),
            "type": "movie_scene",
            "audio_score": round(m.get("audio_score", 0), 2),
            "motion_score": round(m.get("motion_score", 0), 2),
            "duration": int(end - start)
        })

    return final_scenes