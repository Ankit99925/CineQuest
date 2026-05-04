import json
import os

def load_transcript(data_dir):
    path = os.path.join(data_dir, "transcript.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_transcript_text(transcript, start, end):
    texts = []
    for seg in transcript:
        if seg["end"] >= start and seg["start"] <= end:
            texts.append(seg["text"])
    return " ".join(texts).strip()

def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_clip_metadata(data_dir, clips_dir, mode):
    metadata = []

    candidate_file = {
        "shorts": "shorts_candidates.json",
        "movie": "movie_windows_visual.json",
        "walkthrough": "mission_segments.json",
    }.get(mode)

    if candidate_file is None:
        raise ValueError(f"Unsupported mode for metadata: {mode}")

    candidates = load_json(os.path.join(data_dir, candidate_file))

    transcript = load_transcript(data_dir)

    for i, item in enumerate(candidates):
        start = item.get("start")
        end = item.get("end")
        subtitle_text = item.get("subtitle_text") or item.get("transcript_text") or ""
        whisper_text = get_transcript_text(transcript, start, end)

        combined_parts = []

        if subtitle_text:
            combined_parts.append(f"[Subtitle OCR] {subtitle_text}")

        if whisper_text:
            combined_parts.append(f"[Whisper] {whisper_text}")

        combined_text = "\n".join(combined_parts).strip()

        metadata.append({
            "mode": mode,
            "clip_index": i,
            "clip_path": os.path.join(clips_dir, f"{mode}_{i}_{start}_{end}.mp4"),
            "start": start,
            "end": end,
            "duration": end - start if start is not None and end is not None else None,
            "reason": item.get("reason"),
            "text": item.get("text", ""),
            "audio_score": item.get("audio_score", item.get("audio_boost", 0)),
            "motion_score": item.get("motion_score", item.get("score", 0)),
            "ocr_boost": item.get("ocr_boost", 0),
            "final_score": item.get("final_score", 0),
            "visual_context": item.get("visual_context", {}),
            "ai_score": None,
            "ai_reason": None,
            "label": None,
            "transcript_text": combined_text,
            "subtitle_text": subtitle_text,
            "whisper_text": whisper_text,
            "text_source": item.get("text_source", "mixed"),
            "window_sources": item.get("window_sources", []),
        })

    output_path = os.path.join(data_dir, f"{mode}_metadata.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=4)

    print(f"Metadata saved: {output_path}")
    return metadata
