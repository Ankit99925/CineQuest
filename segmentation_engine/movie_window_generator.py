import json
import os


def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_guide_text(guide_path):
    if guide_path is None or not os.path.exists(guide_path):
        raise ValueError("Movie/Story mode requires a guide file.")

    with open(guide_path, "r", encoding="utf-8") as f:
        return f.read()


def clean_text(text):
    return " ".join((text or "").split()).strip()


def is_bad_repeated_line(text):
    text = clean_text(text).lower()

    bad_repeats = [
        "bye",
        "i'm sorry",
        "i'm not going to let you down",
    ]

    return text in bad_repeats


def build_movie_windows(
    data_dir,
    guide_path,
    target_window_count=30,
    min_window=25,
    max_window=60,
    gap_threshold=8,
    pre_buffer=4,
    post_buffer=6,
):
    """
    Builds broad transcript-based movie/story windows.

    This replaces rule-based movie_candidates generation.
    It does NOT decide final clips.
    It only creates broad options for AI to judge.
    """

    transcript_path = os.path.join(data_dir, "transcript.json")
    output_path = os.path.join(data_dir, "movie_windows.json")

    transcript = load_json(transcript_path)
    guide_text = load_guide_text(guide_path)

    if not transcript:
        raise ValueError("No transcript.json found. Run Whisper before building movie windows.")

    cleaned_segments = []

    for seg in transcript:
        text = clean_text(seg.get("text", ""))

        if not text:
            continue

        if is_bad_repeated_line(text):
            continue

        cleaned_segments.append({
            "start": float(seg["start"]),
            "end": float(seg["end"]),
            "text": text
        })

    windows = []
    current = None

    for seg in cleaned_segments:
        if current is None:
            current = {
                "start": seg["start"],
                "end": seg["end"],
                "texts": [seg["text"]],
            }
            continue

        gap = seg["start"] - current["end"]
        duration = current["end"] - current["start"]

        should_continue = (
            gap <= gap_threshold
            and duration <= max_window
        )

        if should_continue:
            current["end"] = seg["end"]
            current["texts"].append(seg["text"])
        else:
            windows.append(current)
            current = {
                "start": seg["start"],
                "end": seg["end"],
                "texts": [seg["text"]],
            }

    if current:
        windows.append(current)

    final_windows = []

    for i, win in enumerate(windows):
        start = max(0, int(win["start"] - pre_buffer))
        end = int(win["end"] + post_buffer)

        if end - start < min_window:
            end = start + min_window

        transcript_text = clean_text(" ".join(win["texts"]))

        final_windows.append({
            "start": start,
            "end": end,
            "duration": end - start,
            "type": "movie_window",
            "reason": "transcript_story_window",
            "text": "",
            "transcript_text": transcript_text,
            "guide_required": True,
            "guide_context_available": True,
            "window_index": i,
            "audio_score": 0,
            "motion_score": 0,
            "final_score": 0,
        })

    # If too many windows, keep chronological but sample evenly.
    if len(final_windows) > target_window_count:
        step = len(final_windows) / target_window_count
        sampled = []
        used = set()

        for i in range(target_window_count):
            idx = int(i * step)
            if idx not in used and idx < len(final_windows):
                sampled.append(final_windows[idx])
                used.add(idx)

        final_windows = sampled

    # Always chronological for movie/story mode
    final_windows = sorted(final_windows, key=lambda x: x["start"])

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final_windows, f, indent=4, ensure_ascii=False)

    print(f"Movie windows saved: {output_path}")
    print(f"Movie windows generated: {len(final_windows)}")

    return final_windows
