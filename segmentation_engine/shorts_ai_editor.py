import base64
import json
import os
from pathlib import Path

import cv2
import requests


DEFAULT_SHORTS_EDITOR_MODEL = "qwen2.5vl:3b"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"


def load_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default if default is not None else []

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def item_key(item, index):
    return item.get("clip_id") or item.get("id") or f"short_{index:03d}"


def clamp(value, low, high):
    return max(low, min(high, value))


def read_image_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def get_transcript_text(transcript, start, end):
    texts = []

    for segment in transcript:
        if safe_float(segment.get("end")) >= start and safe_float(segment.get("start")) <= end:
            texts.append(segment.get("text", ""))

    return " ".join(texts).strip()


def parse_json_response(text):
    try:
        return json.loads(text)
    except Exception:
        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except Exception:
            return {
                "keep": False,
                "score": 0,
                "creative_type": "unknown",
                "reason": f"AI parse failed: {text[:240]}",
            }


def sample_clip_frames(
    video_path,
    output_dir,
    clip_id,
    start,
    end,
    frames_per_clip=5,
    image_width=768,
    jpeg_quality=75,
):
    output_dir = Path(output_dir) / clip_id
    output_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    duration = max(0.1, end - start)

    if frames_per_clip <= 1:
        offsets = [0.5]
    else:
        offsets = [
            0.08 + (0.84 * i / max(frames_per_clip - 1, 1))
            for i in range(frames_per_clip)
        ]

    frame_paths = []

    for index, offset in enumerate(offsets):
        timestamp = start + duration * offset
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(timestamp * fps))
        ok, frame = cap.read()

        if not ok:
            continue

        if image_width and frame.shape[1] > image_width:
            scale = image_width / frame.shape[1]
            frame = cv2.resize(
                frame,
                (image_width, int(frame.shape[0] * scale)),
                interpolation=cv2.INTER_AREA,
            )

        frame_path = output_dir / f"frame_{index:02d}_{int(round(timestamp))}.jpg"
        cv2.imwrite(str(frame_path), frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        frame_paths.append({
            "path": str(frame_path),
            "timestamp": round(timestamp, 2),
        })

    cap.release()
    return frame_paths


def build_prompt(candidate, metadata, frames, transcript_text=""):
    transcript = (
        metadata.get("transcript_text")
        or transcript_text
        or " ".join(candidate.get("nearby_text", []))
        or ""
    )[:2400]

    return f"""
You are an AI shorts editor for gameplay videos.

Judge this candidate as if you are deciding whether it is worth making into a
short-form upload. Creativity is allowed: funny, action, fail, dramatic,
surprising, weird, satisfying, skillful, emotional, or dialogue-driven moments
can all be good.

Be strict. Activity alone is not enough. A good short needs at least one of:
- clear hook,
- clear payoff,
- funny/weird/surprising moment,
- strong action/fail/win,
- dramatic dialogue/reveal,
- satisfying edit potential.

Reject:
- random walking,
- dead air,
- menus/loading,
- cut-off dialogue,
- missing setup,
- missing payoff,
- clips that only make sense if the viewer watched previous clips.

Candidate:
ID: {candidate.get("id")}
Start: {candidate.get("start")}
End: {candidate.get("end")}
Duration: {candidate.get("duration")}
Rule score: {candidate.get("final_score")}
Type: {candidate.get("candidate_type")}
Reason: {candidate.get("reason")}
Sources: {candidate.get("sources")}

Transcript/OCR, may be noisy:
{transcript or "No transcript available."}

Frame timestamps:
{json.dumps([frame.get("timestamp") for frame in frames])}

Return ONLY valid JSON:
{{
  "keep": false,
  "score": 0,
  "creative_type": "funny|action|fail|dramatic|dialogue|surprise|skill|weird|satisfying|not_good",
  "has_hook": false,
  "has_payoff": false,
  "problem": "short reason if rejected",
  "suggested_start": {candidate.get("start")},
  "suggested_end": {candidate.get("end")},
  "caption": "short caption/hook text or empty",
  "edit_plan": "brief edit plan or empty",
  "reason": "short reason"
}}
"""


def ask_vision_editor(prompt, frame_paths, model, timeout=180):
    images = [read_image_b64(frame["path"]) for frame in frame_paths]
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": images,
            }
        ],
        "stream": False,
    }

    response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    content = data.get("message", {}).get("content", "")
    return parse_json_response(content)


def normalize_edit(candidate, edit):
    start = safe_float(candidate.get("start"))
    end = safe_float(candidate.get("end"), start)
    score = safe_float(edit.get("score"), 0)

    if score > 10:
        score = score / 10

    suggested_start = clamp(safe_float(edit.get("suggested_start"), start), start, end)
    suggested_end = clamp(safe_float(edit.get("suggested_end"), end), suggested_start, end)

    if suggested_end - suggested_start > 179:
        suggested_end = suggested_start + 179

    return {
        "keep": bool(edit.get("keep")) and score >= 6,
        "score": round(clamp(score, 0, 10), 1),
        "creative_type": edit.get("creative_type") or "unknown",
        "has_hook": bool(edit.get("has_hook")),
        "has_payoff": bool(edit.get("has_payoff")),
        "problem": edit.get("problem") or "",
        "suggested_start": round(suggested_start, 2),
        "suggested_end": round(suggested_end, 2),
        "caption": edit.get("caption") or "",
        "edit_plan": edit.get("edit_plan") or "",
        "reason": edit.get("reason") or "",
    }


def score_shorts_candidates_with_ai_editor(
    video_path,
    data_dir,
    model=DEFAULT_SHORTS_EDITOR_MODEL,
    frames_per_clip=5,
    image_width=768,
    jpeg_quality=75,
    timeout=180,
    keep_only=False,
    min_score=7.0,
    apply_trim=False,
):
    data_dir = Path(data_dir)
    candidates_path = data_dir / "shorts_candidates.json"
    metadata_path = data_dir / "shorts_metadata.json"
    pre_filter_path = data_dir / "shorts_candidates_before_ai_editor.json"
    output_path = data_dir / "shorts_ai_edits.json"
    frames_dir = data_dir / "shorts_ai_frames"

    candidates = load_json(candidates_path, [])
    metadata = load_json(metadata_path, [])
    transcript = load_json(data_dir / "transcript.json", [])
    metadata_by_id = {
        item_key(item, index): item
        for index, item in enumerate(metadata)
    }

    edits = []
    updated_candidates = []

    for index, candidate in enumerate(candidates):
        clip_id = item_key(candidate, index)
        start = safe_float(candidate.get("start"))
        end = safe_float(candidate.get("end"), start)
        print(f"AI editor judging {clip_id} ({start:.2f}-{end:.2f})...")

        try:
            frames = sample_clip_frames(
                video_path=video_path,
                output_dir=frames_dir,
                clip_id=clip_id,
                start=start,
                end=end,
                frames_per_clip=frames_per_clip,
                image_width=image_width,
                jpeg_quality=jpeg_quality,
            )
            transcript_text = get_transcript_text(transcript, start, end)
            prompt = build_prompt(
                candidate,
                metadata_by_id.get(clip_id, {}),
                frames,
                transcript_text=transcript_text,
            )
            raw_edit = ask_vision_editor(prompt, frames, model, timeout=timeout)
            edit = normalize_edit(candidate, raw_edit)
        except Exception as exc:
            frames = []
            edit = {
                "keep": False,
                "score": 0,
                "creative_type": "vision_error",
                "has_hook": False,
                "has_payoff": False,
                "problem": str(exc),
                "suggested_start": start,
                "suggested_end": end,
                "caption": "",
                "edit_plan": "",
                "reason": f"AI editor failed: {exc}",
            }

        edit_record = {
            "clip_id": clip_id,
            "start": start,
            "end": end,
            "frames": frames,
            **edit,
        }
        edits.append(edit_record)

        candidate = dict(candidate)
        candidate["ai_editor_keep"] = edit["keep"]
        candidate["ai_editor_score"] = edit["score"]
        candidate["ai_editor_type"] = edit["creative_type"]
        candidate["ai_editor_reason"] = edit["reason"]
        candidate["ai_editor_problem"] = edit["problem"]
        candidate["ai_editor_caption"] = edit["caption"]
        candidate["ai_editor_plan"] = edit["edit_plan"]
        candidate["ai_suggested_start"] = edit["suggested_start"]
        candidate["ai_suggested_end"] = edit["suggested_end"]

        if apply_trim and edit["keep"]:
            candidate["start"] = edit["suggested_start"]
            candidate["end"] = edit["suggested_end"]
            candidate["duration"] = round(candidate["end"] - candidate["start"], 2)

        if not keep_only or (edit["keep"] and edit["score"] >= min_score):
            updated_candidates.append(candidate)

    save_json(output_path, edits)

    if keep_only or apply_trim:
        save_json(pre_filter_path, candidates)
        save_json(candidates_path, updated_candidates)
    else:
        save_json(candidates_path, [
            {
                **candidate,
                **{
                    key: next(
                        (
                            updated.get(key)
                            for updated in updated_candidates
                            if updated.get("id") == candidate.get("id")
                        ),
                        candidate.get(key),
                    )
                    for key in [
                        "ai_editor_keep",
                        "ai_editor_score",
                        "ai_editor_type",
                        "ai_editor_reason",
                        "ai_editor_problem",
                        "ai_editor_caption",
                        "ai_editor_plan",
                        "ai_suggested_start",
                        "ai_suggested_end",
                    ]
                }
            }
            for candidate in candidates
        ])

    print(f"Shorts AI edits saved: {output_path}")
    return edits
