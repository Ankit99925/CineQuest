import json
import os
import subprocess


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else []

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def load_guide_text(guide_path):
    if not guide_path:
        return ""

    if not os.path.exists(guide_path):
        return ""

    with open(guide_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def get_video_duration(video_path):
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    try:
        return float(result.stdout.strip())
    except Exception:
        return None


def get_text_in_range(items, start, end, key="text"):
    texts = []

    for item in items:
        item_start = float(item.get("start", 0))
        item_end = float(item.get("end", item_start))

        # overlap check
        if item_end >= start and item_start <= end:
            text = (item.get(key) or "").strip()
            if text:
                texts.append(text)

    return " ".join(texts).strip()


def has_items_in_range(items, start, end):
    for item in items:
        item_start = float(item.get("start", 0))
        item_end = float(item.get("end", item_start))

        if item_end >= start and item_start <= end:
            return True

    return False


def make_combined_text(subtitle_text, whisper_text):
    parts = []

    if subtitle_text:
        parts.append(f"[Subtitle OCR] {subtitle_text}")

    if whisper_text:
        parts.append(f"[Whisper] {whisper_text}")

    return "\n".join(parts).strip()


def build_mixed_timeline_windows(
    subtitle_items,
    transcript_items,
    duration,
    window_size=45,
    step=30,
):
    """
    Universal Movie Mode windowing.

    Every part of the video gets covered by broad visual safety windows.
    Subtitle OCR and Whisper are attached as evidence, not used as the only trigger.
    """
    windows = []

    if not duration:
        # fallback if duration unavailable
        max_end = 0

        for item in subtitle_items + transcript_items:
            max_end = max(max_end, float(item.get("end", item.get("start", 0))))

        duration = max_end

    t = 0.0
    index = 0

    while t < duration:
        start = round(t, 2)
        end = round(min(t + window_size, duration), 2)

        subtitle_text = get_text_in_range(subtitle_items, start, end)
        whisper_text = get_text_in_range(transcript_items, start, end)
        transcript_text = make_combined_text(subtitle_text, whisper_text)

        window_sources = ["visual_safety"]

        if subtitle_text:
            window_sources.append("subtitle_ocr")

        if whisper_text:
            window_sources.append("whisper")

        windows.append({
            "window_index": index,
            "start": start,
            "end": end,
            "duration": round(end - start, 2),
            "type": "movie_window",
            "reason": "mixed_timeline_window",
            "window_sources": window_sources,
            "text_source": "mixed",
            "subtitle_text": subtitle_text,
            "whisper_text": whisper_text,
            "transcript_text": transcript_text,
            "text": transcript_text,
            "guide_required": True,
            "guide_context_available": True,
            "audio_score": 0,
            "motion_score": 0,
            "final_score": 0,
        })

        t += step
        index += 1

    return windows


def build_movie_windows(
    data_dir,
    guide_path,
    video_path=None,
    window_size=45,
    step=30,
):
    subtitle_path = os.path.join(data_dir, "subtitle_timeline.json")
    transcript_path = os.path.join(data_dir, "transcript.json")
    output_path = os.path.join(data_dir, "movie_windows.json")

    subtitle_items = load_json(subtitle_path, [])
    transcript_items = load_json(transcript_path, [])

    guide_text = load_guide_text(guide_path)

    duration = None

    if video_path:
        duration = get_video_duration(video_path)

    if duration is None:
        duration = 0

        for item in subtitle_items + transcript_items:
            duration = max(duration, float(item.get("end", item.get("start", 0))))

    if not subtitle_items:
        print("No subtitle_timeline.json data found. Using visual safety + Whisper evidence.")

    if not transcript_items:
        print("No transcript.json data found. Using visual safety + subtitle OCR evidence.")

    print("Building mixed Movie Mode windows.")
    print(f"Video duration used: {round(duration, 2)}s")
    print(f"Subtitle OCR items: {len(subtitle_items)}")
    print(f"Whisper transcript items: {len(transcript_items)}")
    print(f"Window size: {window_size}s")
    print(f"Step: {step}s")

    windows = build_mixed_timeline_windows(
        subtitle_items=subtitle_items,
        transcript_items=transcript_items,
        duration=duration,
        window_size=window_size,
        step=step,
    )

    save_json(output_path, windows)

    print(f"Movie windows saved: {output_path}")
    print(f"Movie windows generated: {len(windows)}")

    return windows
