import json
import os
import subprocess
from pathlib import Path


ALLOWED_SCENE_TYPES = {
    "cutscene_dialogue",
    "cinematic_story",
    "story_transition",
    "reject_walkthrough_gameplay",
    "unclear",
}

CUTSCENE_TYPES = {
    "cutscene_dialogue",
    "cinematic_story",
    "story_transition",
}

BREAK_VISUAL_TYPES = {
    "menu_inventory_map",
    "gameplay",
    "gameplay_or_exploration",
    "combat",
    "exploration",
    "object_interaction",
}

BRIDGE_VISUAL_TYPES = {
    "black_fade_loading",
}

MENU_TEXT_HINTS = {
    "inventory",
    "menu screen",
    "map screen",
    "select all",
    "unselect all",
    "confirm delivery",
    "transfer all items",
    "item list",
    "grid of",
}

GAMEPLAY_TEXT_HINTS = {
    "gameplay footage",
    "player's health",
    "health and stamina",
    "stamina bars",
    "first-person perspective",
    "player-controlled",
    "the player is exploring",
    "the player is in",
    "the player's character",
    "walking through",
    "looking down",
    "combat",
}

OBJECT_INTERACTION_TEXT_HINTS = {
    "dialogue prompt",
    "interaction prompt",
    "prompt appears",
    "instructing the player",
    "build a pyramid",
    "add cracked skulls",
    "add bones",
    "pick up",
    "find a way out",
    "quest objective",
}

BLACK_TEXT_HINTS = {
    "screen is black",
    "mostly black",
    "loading",
    "fade",
    "transition",
}


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else []

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def safe_bool(value):
    return value is True or str(value).lower() == "true"


def normalize_scene_type(scene_type):
    """
    Local models sometimes copy prompt enum examples such as
    "cutscene_dialogue | cinematic_story | story_transition".
    Normalize that into one usable value before downstream logic sees it.
    """
    scene_type = (scene_type or "unclear").strip()

    if scene_type in ALLOWED_SCENE_TYPES:
        return scene_type

    for part in scene_type.split("|"):
        candidate = part.strip()
        if candidate in ALLOWED_SCENE_TYPES:
            return candidate

    return "unclear"


def get_window_index(item):
    return item.get("window_index", item.get("clip_index"))


def get_visual_context(item):
    return item.get("visual_context") or {}


def get_visual_type(item):
    visual = get_visual_context(item)
    return (
        visual.get("window_visual_type")
        or visual.get("scene_type")
        or "unclear"
    )


def text_contains_any(text, hints):
    text = (text or "").lower()
    return any(hint in text for hint in hints)


def repair_vlm_frame_flags(frame):
    """
    Small local VLMs often describe a gameplay/menu frame correctly in text but
    set the boolean flags as cutscene. Trust obvious description keywords over
    contradictory flags so portable Movie Mode does not collapse whole VODs.
    """
    description = frame.get("description", "")
    scene_type = frame.get("scene_type", "")
    camera_context = frame.get("camera_context", "")
    text = " ".join([description, scene_type, camera_context]).lower()

    if text_contains_any(text, BLACK_TEXT_HINTS):
        frame["is_black_or_fade"] = True
        frame["is_cutscene_like"] = False
        frame["is_gameplay"] = False
        frame["is_menu"] = False
        frame["scene_type"] = "black_fade_loading"
        frame["vlm_repaired_from_description"] = True
        return frame

    if text_contains_any(text, MENU_TEXT_HINTS):
        frame["is_menu"] = True
        frame["is_cutscene_like"] = False
        frame["is_gameplay"] = False
        frame["scene_type"] = "menu_inventory_map"
        frame["vlm_repaired_from_description"] = True
        return frame

    if text_contains_any(text, GAMEPLAY_TEXT_HINTS):
        frame["is_gameplay"] = True
        frame["is_cutscene_like"] = False
        frame["is_menu"] = False
        frame["scene_type"] = "gameplay_or_exploration"
        frame["vlm_repaired_from_description"] = True
        return frame

    if text_contains_any(text, OBJECT_INTERACTION_TEXT_HINTS):
        frame["has_object_interaction"] = True
        frame["is_cutscene_like"] = False
        frame["scene_type"] = "object_interaction"
        frame["vlm_repaired_from_description"] = True

    return frame


def repair_vlm_visual_context(visual):
    if not visual or visual.get("source") == "movie_frame_classifier":
        return visual

    frames = visual.get("frames") or []

    if not frames:
        return visual

    repaired_frames = [repair_vlm_frame_flags(dict(frame)) for frame in frames]
    cutscene_votes = sum(1 for frame in repaired_frames if safe_bool(frame.get("is_cutscene_like")))
    gameplay_votes = sum(1 for frame in repaired_frames if safe_bool(frame.get("is_gameplay")))
    menu_votes = sum(1 for frame in repaired_frames if safe_bool(frame.get("is_menu")))
    black_votes = sum(1 for frame in repaired_frames if safe_bool(frame.get("is_black_or_fade")))
    object_votes = sum(1 for frame in repaired_frames if safe_bool(frame.get("has_object_interaction")))

    if menu_votes >= 1:
        window_type = "menu_inventory_map"
    elif gameplay_votes >= 1 and cutscene_votes == 0:
        window_type = "gameplay_or_exploration"
    elif gameplay_votes >= 2:
        window_type = "gameplay_or_exploration"
    elif black_votes >= 1 and cutscene_votes == 0:
        window_type = "black_fade_loading"
    elif object_votes >= 1 and cutscene_votes == 0:
        window_type = "object_interaction"
    elif cutscene_votes >= 1:
        window_type = "cutscene_dialogue"
    else:
        window_type = "unclear"

    repaired = dict(visual)
    repaired["frames"] = repaired_frames
    repaired["window_visual_type"] = window_type
    repaired["cutscene_votes"] = cutscene_votes
    repaired["gameplay_votes"] = gameplay_votes
    repaired["menu_votes"] = menu_votes
    repaired["black_fade_votes"] = black_votes
    repaired["object_interaction_votes"] = object_votes
    repaired["scene_types"] = [
        frame.get("scene_type", "unclear")
        for frame in repaired_frames
    ]

    if any(frame.get("vlm_repaired_from_description") for frame in repaired_frames):
        repaired["vlm_description_repaired"] = True

    return repaired


def has_text_evidence(item):
    text = " ".join([
        item.get("subtitle_text") or "",
        item.get("whisper_text") or "",
        item.get("transcript_text") or "",
        item.get("text") or "",
    ]).strip()

    return len(text) >= 12


def get_ai_score(item):
    return safe_float(item.get("ai_score", 0))


def get_merge_with_next(item):
    return safe_bool(
        item.get("ai_merge_with_next", item.get("merge_with_next", False))
    )


def is_tiny_window(item, min_duration=1.0):
    start = safe_float(item.get("start", 0))
    end = safe_float(item.get("end", start))
    return end - start < min_duration


def classify_window(item):
    if is_tiny_window(item):
        return "ignore"

    visual = get_visual_context(item)
    visual_type = get_visual_type(item)

    cutscene_votes = int(safe_float(visual.get("cutscene_votes", 0)))
    gameplay_votes = int(safe_float(visual.get("gameplay_votes", 0)))
    menu_votes = int(safe_float(visual.get("menu_votes", 0)))
    black_votes = int(safe_float(visual.get("black_fade_votes", 0)))
    object_votes = int(safe_float(visual.get("object_interaction_votes", 0)))

    ai_keep = safe_bool(item.get("ai_keep"))
    ai_score = get_ai_score(item)
    classifier_source = visual.get("source") == "movie_frame_classifier"
    classifier_confidence = safe_float(visual.get("classifier_avg_confidence", 0))
    classifier_cutscene_majority = (
        classifier_source
        and cutscene_votes >= 2
        and cutscene_votes > gameplay_votes
        and menu_votes == 0
    )

    if (visual_type in BRIDGE_VISUAL_TYPES or black_votes > 0) and not classifier_cutscene_majority:
        return "bridge"

    if visual_type in BREAK_VISUAL_TYPES:
        if visual_type == "object_interaction" and cutscene_votes > 0:
            return "weak_positive"
        return "break"

    if menu_votes >= 2:
        return "break"

    if gameplay_votes >= 2 and cutscene_votes < 2:
        return "break"

    if gameplay_votes >= 1 and cutscene_votes == 0:
        return "break"

    if classifier_cutscene_majority:
        if classifier_confidence >= 0.55:
            return "positive"
        return "weak_positive"

    if classifier_source and cutscene_votes >= 1 and gameplay_votes == 0:
        if classifier_confidence >= 0.55:
            return "positive"
        return "weak_positive"

    # A single cutscene-looking frame in a 45s window is too weak for Pass 1.
    # Local VLMs often hallucinate cutscene-like labels on normal gameplay.
    if cutscene_votes >= 2 and gameplay_votes == 0:
        return "positive"

    if cutscene_votes >= 2 and ai_keep and ai_score >= 7:
        return "weak_positive"

    if visual_type in CUTSCENE_TYPES and cutscene_votes >= 1 and ai_keep and ai_score >= 8:
        return "weak_positive"

    if ai_keep and ai_score >= 8 and has_text_evidence(item):
        if menu_votes == 0 and gameplay_votes == 0 and object_votes == 0:
            return "weak_positive"

    return "ignore"


def load_evidence_windows(data_dir):
    metadata_path = os.path.join(data_dir, "movie_metadata.json")
    visual_path = os.path.join(data_dir, "movie_windows_visual.json")

    items = load_json(metadata_path, [])
    visual_items = load_json(visual_path, [])
    visual_by_index = {
        get_window_index(item): item
        for item in visual_items
    }

    if not items:
        items = visual_items
    else:
        for item in items:
            window_index = get_window_index(item)
            visual_item = visual_by_index.get(window_index)

            if not visual_item:
                continue

            item["visual_context"] = visual_item.get(
                "visual_context",
                item.get("visual_context", {})
            )
            item["subtitle_text"] = visual_item.get("subtitle_text", item.get("subtitle_text", ""))
            item["whisper_text"] = visual_item.get("whisper_text", item.get("whisper_text", ""))
            item["transcript_text"] = visual_item.get(
                "transcript_text",
                item.get("transcript_text", "")
            )

    for item in items:
        if item.get("visual_context"):
            item["visual_context"] = repair_vlm_visual_context(item.get("visual_context"))

    return sorted(items, key=lambda x: safe_float(x.get("start", 0)))


def append_window_evidence(run, item, classification):
    start = safe_float(item.get("start", 0))
    end = safe_float(item.get("end", start))
    visual_type = get_visual_type(item)
    window_index = get_window_index(item)
    visual = get_visual_context(item)

    run["estimated_start"] = min(run["estimated_start"], start)
    run["estimated_end"] = max(run["estimated_end"], end)

    if window_index is not None and window_index not in run["source_window_indexes"]:
        run["source_window_indexes"].append(window_index)

    run["evidence_types"].append(classification)
    run["visual_types"].append(visual_type)
    run["ai_scores"].append(get_ai_score(item))

    if visual.get("source") == "movie_frame_classifier":
        run["classifier_window_count"] = run.get("classifier_window_count", 0) + 1

    if item.get("ai_reason"):
        run["ai_reasons"].append(item.get("ai_reason"))

    if visual.get("human_override"):
        run["human_labeled_window_count"] = run.get("human_labeled_window_count", 0) + 1

    for label, count in (visual.get("human_label_counts") or {}).items():
        run.setdefault("human_label_counts", {})
        run["human_label_counts"][label] = run["human_label_counts"].get(label, 0) + count


def make_run(item, classification):
    start = safe_float(item.get("start", 0))
    end = safe_float(item.get("end", start))

    run = {
        "estimated_start": start,
        "estimated_end": end,
        "source_window_indexes": [],
        "evidence_types": [],
        "visual_types": [],
        "ai_scores": [],
        "ai_reasons": [],
        "human_labeled_window_count": 0,
        "human_label_counts": {},
        "classifier_window_count": 0,
        "source": "deterministic_evidence_run",
    }

    append_window_evidence(run, item, classification)
    return run


def run_has_positive_evidence(run):
    return any(
        evidence_type in {"positive", "weak_positive"}
        for evidence_type in run.get("evidence_types", [])
    )


def run_has_classifier_evidence(run):
    return run.get("classifier_window_count", 0) > 0


def finalize_run(runs, current, min_run_duration):
    if not current:
        return

    duration = current["estimated_end"] - current["estimated_start"]

    if duration < min_run_duration:
        return

    if not run_has_positive_evidence(current):
        return

    runs.append(current)


def is_hard_break_window(entry):
    if entry.get("classification") != "break":
        return False

    item = entry["item"]
    visual = get_visual_context(item)
    visual_type = get_visual_type(item)
    cutscene_votes = int(safe_float(visual.get("cutscene_votes", 0)))
    gameplay_votes = int(safe_float(visual.get("gameplay_votes", 0)))
    menu_votes = int(safe_float(visual.get("menu_votes", 0)))

    if menu_votes > 0:
        return True

    if gameplay_votes >= 2:
        return True

    if visual_type in {"menu_inventory_map", "gameplay", "gameplay_or_exploration", "combat", "exploration"}:
        return cutscene_votes < 2

    return False


def smooth_classifier_classifications(classified_windows):
    smoothed = []

    for index, entry in enumerate(classified_windows):
        item = entry["item"]
        classification = entry["classification"]
        visual = get_visual_context(item)

        if visual.get("source") != "movie_frame_classifier":
            smoothed.append(entry)
            continue

        if classification not in {"break", "ignore"}:
            smoothed.append(entry)
            continue

        if is_hard_break_window(entry):
            smoothed.append(entry)
            continue

        previous_class = None
        next_class = None

        if index > 0:
            previous_class = classified_windows[index - 1]["classification"]

        if index + 1 < len(classified_windows):
            next_class = classified_windows[index + 1]["classification"]

        # A single classifier miss inside a cutscene run should not split the scene.
        # Safe Movie Mode values continuity more than tight first-pass cuts.
        if (
            previous_class in {"positive", "weak_positive", "bridge"}
            and next_class in {"positive", "weak_positive", "bridge"}
        ):
            entry = dict(entry)
            entry["classification"] = "bridge"
            entry["smoothed_from"] = classification

        smoothed.append(entry)

    return smoothed


def build_evidence_runs(
    windows,
    min_run_duration=8.0,
):
    """
    Build broad cutscene-safe runs from visual evidence.

    This intentionally does not merge every ai_keep window. A menu/gameplay window
    is a hard break, while black/fade/loading can bridge an already-active run.
    """
    runs = []
    current = None
    ended_on_hard_break = False
    classified_windows = [
        {
            "item": item,
            "classification": classify_window(item),
        }
        for item in windows
    ]
    classified_windows = smooth_classifier_classifications(classified_windows)

    for entry in classified_windows:
        item = entry["item"]
        classification = entry["classification"]
        start = safe_float(item.get("start", 0))
        end = safe_float(item.get("end", start))

        if classification == "ignore":
            finalize_run(runs, current, min_run_duration)
            current = None
            continue

        if classification in {"positive", "weak_positive"}:
            if current is None:
                current = make_run(item, classification)
                current["started_after_hard_break"] = ended_on_hard_break
            else:
                append_window_evidence(current, item, classification)
            ended_on_hard_break = False
            continue

        if classification == "bridge":
            if current is not None:
                append_window_evidence(current, item, classification)
            continue

        if classification == "break":
            if current is not None:
                current["estimated_end"] = min(current["estimated_end"], start)
                current["ended_by_hard_break"] = is_hard_break_window(entry)
                finalize_run(runs, current, min_run_duration)
                current = None
            ended_on_hard_break = is_hard_break_window(entry)
            continue

    finalize_run(runs, current, min_run_duration)
    return runs


def merge_overlapping_runs(runs, overlap_tolerance=0.75):
    if not runs:
        return []

    runs = sorted(runs, key=lambda x: x["estimated_start"])
    merged = [runs[0]]

    for run in runs[1:]:
        current = merged[-1]

        if run["estimated_start"] <= current["estimated_end"] + overlap_tolerance:
            current["estimated_end"] = max(current["estimated_end"], run["estimated_end"])

            for key in [
                "source_window_indexes",
                "evidence_types",
                "visual_types",
                "ai_scores",
                "ai_reasons",
            ]:
                for value in run.get(key, []):
                    if key == "source_window_indexes" and value in current[key]:
                        continue
                    current[key].append(value)
        else:
            merged.append(run)

    return merged


def merge_nearby_classifier_runs(runs, max_gap=45.0):
    if not runs:
        return []

    runs = sorted(runs, key=lambda x: x["estimated_start"])
    merged = [runs[0]]

    for run in runs[1:]:
        current = merged[-1]
        gap = safe_float(run.get("estimated_start", 0)) - safe_float(
            current.get("estimated_end", 0)
        )

        if (
            gap <= max_gap
            and run_has_classifier_evidence(current)
            and run_has_classifier_evidence(run)
            and run_has_positive_evidence(current)
            and run_has_positive_evidence(run)
            and not current.get("ended_by_hard_break")
            and not run.get("started_after_hard_break")
        ):
            current["estimated_end"] = max(current["estimated_end"], run["estimated_end"])
            current["source"] = "classifier_merged_nearby_cutscene_runs"
            current["merge_reason"] = (
                "Classifier-positive runs were close together; kept as one "
                "continuous safe movie scene to avoid stitching later."
            )

            for key in [
                "source_window_indexes",
                "evidence_types",
                "visual_types",
                "ai_scores",
                "ai_reasons",
            ]:
                for value in run.get(key, []):
                    if key == "source_window_indexes" and value in current[key]:
                        continue
                    current[key].append(value)

            current["classifier_window_count"] = (
                current.get("classifier_window_count", 0)
                + run.get("classifier_window_count", 0)
            )
            current["human_labeled_window_count"] = (
                current.get("human_labeled_window_count", 0)
                + run.get("human_labeled_window_count", 0)
            )

            for label, count in run.get("human_label_counts", {}).items():
                current.setdefault("human_label_counts", {})
                current["human_label_counts"][label] = (
                    current["human_label_counts"].get(label, 0) + count
                )
        else:
            merged.append(run)

    return merged


def split_long_runs(
    runs,
    max_run_duration=300,
    overlap=30,
):
    """
    Fallback for collapsed local-model evidence.

    If every window is labeled cutscene-like, there is no trustworthy split signal.
    Returning the full VOD is useless, so split the long positive run into
    overlapping safe review chunks. This preserves coverage while making output
    inspectable and refinable later.
    """
    split = []

    for run in runs:
        start = safe_float(run.get("estimated_start", 0))
        end = safe_float(run.get("estimated_end", start))
        duration = end - start

        has_human_labels = run.get("human_labeled_window_count", 0) > 0

        has_classifier_evidence = run_has_classifier_evidence(run)

        if duration <= max_run_duration or has_human_labels or has_classifier_evidence:
            split.append(run)
            continue

        source_indexes = run.get("source_window_indexes", [])
        step = max(max_run_duration - overlap, 1)
        chunk_start = start
        chunk_index = 0

        while chunk_start < end:
            chunk_end = min(chunk_start + max_run_duration, end)

            source_window_indexes = []
            for window_index in source_indexes:
                try:
                    idx = int(window_index)
                except Exception:
                    continue

                window_start = idx * 30.0
                window_end = window_start + 45.0

                if window_end >= chunk_start and window_start <= chunk_end:
                    source_window_indexes.append(window_index)

            chunk = {
                **run,
                "estimated_start": round(chunk_start, 2),
                "estimated_end": round(chunk_end, 2),
                "source_window_indexes": source_window_indexes,
                "source": "fallback_chunked_long_positive_run",
                "chunk_index": chunk_index,
                "original_run_start": round(start, 2),
                "original_run_end": round(end, 2),
                "fallback_reason": (
                    "Positive evidence run exceeded max duration; "
                    "vision/text evidence likely collapsed across the VOD."
                ),
            }

            split.append(chunk)

            if chunk_end >= end:
                break

            chunk_start += step
            chunk_index += 1

    return split


def make_safe_block(
    run,
    index,
    padding_before=20,
    padding_after=12,
    video_duration=None,
):
    estimated_start = safe_float(run.get("estimated_start", 0))
    estimated_end = safe_float(run.get("estimated_end", estimated_start))

    safe_start = max(0, estimated_start - padding_before)
    safe_end = estimated_end + padding_after

    if video_duration:
        safe_end = min(safe_end, video_duration)

    ai_scores = [safe_float(score) for score in run.get("ai_scores", [])]

    return {
        "scene_id": f"movie_scene_{index:03d}",
        "pass": "safe",
        "safe_start": round(safe_start, 2),
        "safe_end": round(safe_end, 2),
        "estimated_start": round(estimated_start, 2),
        "estimated_end": round(estimated_end, 2),
        "duration": round(safe_end - safe_start, 2),
        "padding_before": padding_before,
        "padding_after": padding_after,
        "source": run.get("source", "deterministic_evidence_run"),
        "source_window_indexes": sorted(run.get("source_window_indexes", [])),
        "evidence_types": run.get("evidence_types", []),
        "visual_types": run.get("visual_types", []),
        "ai_scores": ai_scores,
        "max_ai_score": max(ai_scores) if ai_scores else 0,
        "avg_ai_score": round(sum(ai_scores) / len(ai_scores), 2) if ai_scores else 0,
        "ai_reasons": run.get("ai_reasons", []),
        "human_labeled_window_count": run.get("human_labeled_window_count", 0),
        "human_label_counts": run.get("human_label_counts", {}),
        "classifier_window_count": run.get("classifier_window_count", 0),
        "merge_reason": run.get("merge_reason"),
        "movie_safe": True,
    }


def get_frame_evidence(data_dir):
    visual_items = load_json(os.path.join(data_dir, "movie_windows_visual.json"), [])
    frames = []

    for item in visual_items:
        window_index = get_window_index(item)
        visual = get_visual_context(item)

        for frame in visual.get("frames", []):
            scene_type = normalize_scene_type(frame.get("scene_type", "unclear"))
            timestamp = safe_float(frame.get("timestamp", 0))

            if timestamp <= 0 and frame.get("timestamp") != 0:
                continue

            frames.append({
                "timestamp": timestamp,
                "window_index": window_index,
                "scene_type": scene_type,
                "is_cutscene_like": safe_bool(frame.get("is_cutscene_like")),
                "is_gameplay": safe_bool(frame.get("is_gameplay")),
                "is_menu": safe_bool(frame.get("is_menu")),
                "is_black_or_fade": safe_bool(frame.get("is_black_or_fade")),
                "has_object_interaction": safe_bool(frame.get("has_object_interaction")),
                "label": frame.get("label"),
                "description": frame.get("description", ""),
            })

    return sorted(frames, key=lambda x: x["timestamp"])


def get_dense_refinement_evidence(data_dir):
    path = os.path.join(data_dir, "movie_refinement_frame_evidence.json")
    items = load_json(path, [])

    frames = []

    for item in items:
        scene_type = normalize_scene_type(item.get("scene_type", "unclear"))
        frames.append({
            "timestamp": safe_float(item.get("timestamp", 0)),
            "window_index": item.get("scene_id"),
            "scene_type": scene_type,
            "is_cutscene_like": safe_bool(item.get("is_cutscene_like")),
            "is_gameplay": safe_bool(item.get("is_gameplay")),
            "is_menu": safe_bool(item.get("is_menu")),
            "is_black_or_fade": safe_bool(item.get("is_black_or_fade")),
            "has_object_interaction": safe_bool(item.get("has_object_interaction")),
            "label": item.get("label"),
            "description": item.get("description", ""),
            "source": "dense_refinement",
        })

    return frames


def extract_refinement_frame(video_path, timestamp, output_path):
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-ss", str(timestamp),
        "-i", video_path,
        "-frames:v", "1",
        "-vf", "scale=512:-1",
        "-q:v", "5",
        output_path,
    ]

    subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def build_refinement_prompt(block, timestamp):
    return f"""
You are analyzing one frame inside a Pass 1 safe cutscene candidate.

Safe candidate:
- scene_id: {block.get("scene_id")}
- safe_start: {block.get("safe_start")}
- safe_end: {block.get("safe_end")}

Frame timestamp: {timestamp}

Classify what is visible in this frame.

Important:
- Do NOT decide final clip timestamps.
- Only describe visual evidence.
- Mark menu/inventory/map/loading/fade strictly.
- Mark player-controlled walking/exploration/combat as gameplay.
- Mark cinematic dialogue, locked-camera dialogue, NPC conversation, or cutscene-like framing as cutscene-like.

Return ONLY valid JSON:
{{
  "scene_type": "cutscene_dialogue",
  "is_cutscene_like": false,
  "is_gameplay": false,
  "is_menu": false,
  "is_black_or_fade": false,
  "has_dialogue_subtitle": false,
  "has_object_interaction": false,
  "camera_context": "cinematic",
  "description": "short visual description"
}}
"""


def build_dense_refinement_evidence(
    data_dir,
    video_path,
    safe_blocks,
    sample_every=3.0,
    overwrite=False,
):
    output_path = os.path.join(data_dir, "movie_refinement_frame_evidence.json")

    if os.path.exists(output_path) and not overwrite:
        return load_json(output_path, [])

    from segmentation_engine.movie_vision_analyzer import ask_vision

    keyframes_root = os.path.join(data_dir, "movie_refinement_keyframes")
    evidence = []

    for block in safe_blocks:
        scene_id = block.get("scene_id")
        safe_start = safe_float(block.get("safe_start", 0))
        safe_end = safe_float(block.get("safe_end", safe_start))

        if safe_end <= safe_start:
            continue

        timestamps = []
        t = safe_start

        while t <= safe_end:
            timestamps.append(round(t, 2))
            t += sample_every

        if not timestamps or timestamps[-1] < safe_end:
            timestamps.append(round(safe_end, 2))

        for i, timestamp in enumerate(timestamps):
            frame_path = os.path.join(
                keyframes_root,
                scene_id,
                f"frame_{i:04d}_{int(timestamp)}.jpg",
            )

            extract_refinement_frame(video_path, timestamp, frame_path)

            if not os.path.exists(frame_path):
                continue

            result = ask_vision(frame_path, build_refinement_prompt(block, timestamp))

            result["scene_id"] = scene_id
            result["timestamp"] = timestamp
            result["label"] = f"refine_{i:04d}"
            result["path"] = frame_path
            evidence.append(result)

    save_json(output_path, evidence)
    print(f"Movie refinement frame evidence saved: {output_path}")
    return evidence


def get_subtitle_evidence(data_dir):
    items = load_json(os.path.join(data_dir, "subtitle_timeline.json"), [])
    evidence = []

    for item in items:
        text = (item.get("text") or "").strip()
        start = safe_float(item.get("start", 0))
        end = safe_float(item.get("end", start))

        if not text or end <= start:
            continue

        evidence.append({
            "start": start,
            "end": end,
            "text": text,
        })

    return evidence


def is_positive_frame(frame):
    return (
        frame.get("scene_type") in CUTSCENE_TYPES
        or frame.get("is_cutscene_like") is True
    )


def is_break_frame(frame):
    return (
        frame.get("is_menu") is True
        or frame.get("is_gameplay") is True
        or frame.get("scene_type") in BREAK_VISUAL_TYPES
    )


def classify_dense_frame(frame):
    if frame.get("is_cutscene_like") is True or frame.get("scene_type") in CUTSCENE_TYPES:
        return "positive"

    if frame.get("is_black_or_fade") is True or frame.get("scene_type") in BRIDGE_VISUAL_TYPES:
        return "bridge"

    if is_break_frame(frame):
        return "break"

    return "ignore"


def make_refined_from_dense_run(
    safe_block,
    run_frames,
    index,
    padding_before=2,
    padding_after=3,
):
    safe_start = safe_float(safe_block.get("safe_start", 0))
    safe_end = safe_float(safe_block.get("safe_end", safe_start))
    positive_times = [
        safe_float(frame.get("timestamp", 0))
        for frame in run_frames
        if classify_dense_frame(frame) == "positive"
    ]

    if not positive_times:
        return None

    refined_start = max(safe_start, min(positive_times) - padding_before)
    refined_end = min(safe_end, max(positive_times) + padding_after)

    if refined_end <= refined_start:
        return None

    refined = dict(safe_block)
    refined["scene_id"] = f"movie_scene_{index:03d}"
    refined["source_scene_id"] = safe_block.get("scene_id")
    refined["pass"] = "refined"
    refined["original_safe_start"] = round(safe_start, 2)
    refined["original_safe_end"] = round(safe_end, 2)
    refined["safe_start"] = round(refined_start, 2)
    refined["safe_end"] = round(refined_end, 2)
    refined["refined_start"] = round(refined_start, 2)
    refined["refined_end"] = round(refined_end, 2)
    refined["duration"] = round(refined_end - refined_start, 2)
    refined["padding_before"] = padding_before
    refined["padding_after"] = padding_after
    refined["source"] = "human_dense_refinement"
    refined["refinement_status"] = "split_from_human_dense_labels"
    refined["dense_label_count"] = len(run_frames)
    refined["dense_positive_count"] = len(positive_times)
    refined["dense_labels"] = [
        {
            "timestamp": frame.get("timestamp"),
            "label": frame.get("label"),
            "scene_type": frame.get("scene_type"),
            "notes": frame.get("notes", ""),
        }
        for frame in run_frames
    ]
    return refined


def build_refined_blocks_from_dense_evidence(
    safe_blocks,
    dense_evidence,
    padding_before=2,
    padding_after=3,
):
    refined_blocks = []

    for safe_block in safe_blocks:
        scene_id = safe_block.get("scene_id")
        safe_start = safe_float(safe_block.get("safe_start", 0))
        safe_end = safe_float(safe_block.get("safe_end", safe_start))
        frames = [
            frame for frame in dense_evidence
            if (
                frame.get("scene_id") == scene_id
                and safe_start <= safe_float(frame.get("timestamp", 0)) <= safe_end
            )
        ]
        frames = sorted(frames, key=lambda x: safe_float(x.get("timestamp", 0)))

        if not frames:
            fallback = dict(safe_block)
            fallback["pass"] = "refined"
            fallback["original_safe_start"] = round(safe_start, 2)
            fallback["original_safe_end"] = round(safe_end, 2)
            fallback["refinement_status"] = "kept_safe_no_dense_labels"
            refined_blocks.append(fallback)
            continue

        current_run = []
        block_outputs = []

        for frame in frames:
            classification = classify_dense_frame(frame)

            if classification == "positive":
                current_run.append(frame)
                continue

            if classification == "bridge":
                if current_run:
                    current_run.append(frame)
                continue

            if classification in {"break", "ignore"}:
                if current_run:
                    refined = make_refined_from_dense_run(
                        safe_block,
                        current_run,
                        index=len(refined_blocks) + len(block_outputs),
                        padding_before=padding_before,
                        padding_after=padding_after,
                    )

                    if refined:
                        block_outputs.append(refined)

                    current_run = []

        if current_run:
            refined = make_refined_from_dense_run(
                safe_block,
                current_run,
                index=len(refined_blocks) + len(block_outputs),
                padding_before=padding_before,
                padding_after=padding_after,
            )

            if refined:
                block_outputs.append(refined)

        if not block_outputs:
            fallback = dict(safe_block)
            fallback["pass"] = "refined"
            fallback["original_safe_start"] = round(safe_start, 2)
            fallback["original_safe_end"] = round(safe_end, 2)
            fallback["refinement_status"] = "kept_safe_no_positive_dense_labels"
            refined_blocks.append(fallback)
        else:
            refined_blocks.extend(block_outputs)

    for i, block in enumerate(refined_blocks):
        block["scene_id"] = f"movie_scene_{i:03d}"

    return refined_blocks


def refine_safe_block(
    block,
    frame_evidence,
    subtitle_evidence,
    padding_before=2,
    padding_after=3,
    min_positive_frames=2,
    max_trim_each_side=12,
):
    safe_start = safe_float(block.get("safe_start", 0))
    safe_end = safe_float(block.get("safe_end", safe_start))

    frames = [
        frame for frame in frame_evidence
        if safe_start <= safe_float(frame.get("timestamp", 0)) <= safe_end
    ]

    positive_frames = [frame for frame in frames if is_positive_frame(frame)]

    if len(positive_frames) < min_positive_frames:
        refined = dict(block)
        refined["pass"] = "refined"
        refined["refinement_status"] = "kept_safe_low_positive_frame_confidence"
        refined["original_safe_start"] = safe_start
        refined["original_safe_end"] = safe_end
        return refined

    first_positive = min(safe_float(frame.get("timestamp", safe_start)) for frame in positive_frames)
    last_positive = max(safe_float(frame.get("timestamp", safe_end)) for frame in positive_frames)

    subtitle_items = [
        item for item in subtitle_evidence
        if safe_start <= safe_float(item.get("end", 0))
        and safe_float(item.get("start", 0)) <= safe_end
    ]

    if subtitle_items:
        subtitle_start = min(safe_float(item.get("start", safe_start)) for item in subtitle_items)
        subtitle_end = max(safe_float(item.get("end", safe_end)) for item in subtitle_items)

        if abs(subtitle_start - first_positive) <= 15:
            first_positive = min(first_positive, subtitle_start)

        if abs(subtitle_end - last_positive) <= 15:
            last_positive = max(last_positive, subtitle_end)

    refined_start = max(safe_start, first_positive - padding_before)
    refined_end = min(safe_end, last_positive + padding_after)

    # Fail safely if sparse frame evidence would trim too aggressively.
    if refined_start - safe_start > max_trim_each_side:
        refined_start = safe_start

    if safe_end - refined_end > max_trim_each_side:
        refined_end = safe_end

    if refined_end <= refined_start:
        refined_start = safe_start
        refined_end = safe_end
        status = "kept_safe_invalid_refined_range"
    else:
        status = "refined_from_frame_and_subtitle_evidence"

    refined = dict(block)
    refined["pass"] = "refined"
    refined["original_safe_start"] = round(safe_start, 2)
    refined["original_safe_end"] = round(safe_end, 2)
    refined["safe_start"] = round(refined_start, 2)
    refined["safe_end"] = round(refined_end, 2)
    refined["refined_start"] = round(refined_start, 2)
    refined["refined_end"] = round(refined_end, 2)
    refined["duration"] = round(refined_end - refined_start, 2)
    refined["padding_before"] = padding_before
    refined["padding_after"] = padding_after
    refined["positive_frame_count"] = len(positive_frames)
    refined["break_frame_count"] = len([frame for frame in frames if is_break_frame(frame)])
    refined["refinement_status"] = status
    return refined


def build_refined_blocks(
    data_dir,
    safe_blocks,
    padding_before=2,
    padding_after=3,
    allow_sparse_refinement=False,
):
    frame_evidence = get_frame_evidence(data_dir)
    dense_evidence = get_dense_refinement_evidence(data_dir)

    if dense_evidence:
        return build_refined_blocks_from_dense_evidence(
            safe_blocks,
            dense_evidence,
            padding_before=padding_before,
            padding_after=padding_after,
        )

    subtitle_evidence = get_subtitle_evidence(data_dir)

    refined_blocks = []

    for i, block in enumerate(safe_blocks):
        if allow_sparse_refinement:
            refined = refine_safe_block(
                block,
                frame_evidence=frame_evidence,
                subtitle_evidence=subtitle_evidence,
                padding_before=padding_before,
                padding_after=padding_after,
            )
        else:
            refined = dict(block)
            refined["pass"] = "refined"
            refined["original_safe_start"] = round(safe_float(block.get("safe_start", 0)), 2)
            refined["original_safe_end"] = round(safe_float(block.get("safe_end", 0)), 2)
            refined["refinement_status"] = "kept_safe_no_dense_labels"
        refined["scene_id"] = f"movie_scene_{i:03d}"
        refined_blocks.append(refined)

    return refined_blocks


def find_overlapping_scene_ids(blocks, start, end):
    scene_ids = []

    for block in blocks:
        block_start = safe_float(block.get("safe_start", 0))
        block_end = safe_float(block.get("safe_end", block_start))

        if block_end >= start and block_start <= end:
            scene_ids.append(block.get("scene_id"))

    return scene_ids


def save_movie_debug_report(data_dir, safe_blocks, refined_blocks):
    windows = load_evidence_windows(data_dir)
    boundary_edits = load_json(os.path.join(data_dir, "movie_boundary_edits.json"), [])

    boundary_by_region = {
        edit.get("region_id"): edit
        for edit in boundary_edits
    }

    rows = []

    for item in windows:
        start = safe_float(item.get("start", 0))
        end = safe_float(item.get("end", start))

        rows.append({
            "window_index": get_window_index(item),
            "start": round(start, 2),
            "end": round(end, 2),
            "duration": round(end - start, 2),
            "classification": classify_window(item),
            "visual_type": get_visual_type(item),
            "ai_keep": item.get("ai_keep"),
            "ai_score": item.get("ai_score"),
            "ai_merge_with_next": get_merge_with_next(item),
            "subtitle_text_present": bool((item.get("subtitle_text") or "").strip()),
            "whisper_text_present": bool((item.get("whisper_text") or "").strip()),
            "safe_scene_ids": find_overlapping_scene_ids(safe_blocks, start, end),
            "refined_scene_ids": find_overlapping_scene_ids(refined_blocks, start, end),
        })

    report = {
        "safe_blocks": safe_blocks,
        "refined_blocks": refined_blocks,
        "boundary_edits": boundary_by_region,
        "windows": rows,
    }

    json_path = os.path.join(data_dir, "movie_debug_report.json")
    txt_path = os.path.join(data_dir, "movie_debug_report.txt")

    save_json(json_path, report)

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("Movie Mode Debug Report\n")
        f.write("=======================\n\n")
        f.write("Safe blocks:\n")
        for block in safe_blocks:
            f.write(
                f"- {block.get('scene_id')} "
                f"{block.get('safe_start')}-{block.get('safe_end')} "
                f"source={block.get('source')} "
                f"windows={block.get('source_window_indexes')}\n"
            )

        f.write("\nRefined blocks:\n")
        for block in refined_blocks:
            f.write(
                f"- {block.get('scene_id')} "
                f"{block.get('safe_start')}-{block.get('safe_end')} "
                f"status={block.get('refinement_status')}\n"
            )

        f.write("\nWindows:\n")
        for row in rows:
            f.write(
                f"- w{row.get('window_index')} "
                f"{row.get('start')}-{row.get('end')} "
                f"{row.get('classification')} "
                f"visual={row.get('visual_type')} "
                f"ai={row.get('ai_keep')}/{row.get('ai_score')} "
                f"safe={row.get('safe_scene_ids')} "
                f"refined={row.get('refined_scene_ids')}\n"
            )

    print(f"Movie debug report saved: {json_path}")
    print(f"Movie debug report saved: {txt_path}")


def build_movie_scene_blocks_from_boundaries(
    data_dir,
    min_confidence=0.45,
    technical_overlap_tolerance=0.75,
    safe_padding_before=20,
    safe_padding_after=20,
    refined_padding_before=2,
    refined_padding_after=3,
    video_path=None,
    dense_refinement=False,
    dense_sample_every=3.0,
    allow_sparse_refinement=False,
):
    """
    Two-pass Movie Mode block builder.

    Pass 1 writes movie_scene_blocks_safe.json using deterministic evidence runs.
    Pass 2 writes movie_scene_blocks_refined.json by trimming inside Pass 1 only.
    movie_scene_blocks.json is kept as a compatibility alias for the safe pass.
    """
    safe_output_path = os.path.join(data_dir, "movie_scene_blocks_safe.json")
    refined_output_path = os.path.join(data_dir, "movie_scene_blocks_refined.json")
    compatibility_output_path = os.path.join(data_dir, "movie_scene_blocks.json")

    windows = load_evidence_windows(data_dir)
    video_duration = max(
        [safe_float(item.get("end", 0)) for item in windows] or [0]
    )
    runs = build_evidence_runs(windows)
    runs = merge_overlapping_runs(
        runs,
        overlap_tolerance=technical_overlap_tolerance,
    )
    runs = merge_nearby_classifier_runs(runs)
    runs = split_long_runs(runs)

    safe_blocks = [
        make_safe_block(
            run,
            index=i,
            padding_before=safe_padding_before,
            padding_after=safe_padding_after,
            video_duration=video_duration,
        )
        for i, run in enumerate(runs)
    ]

    if dense_refinement and video_path and safe_blocks:
        build_dense_refinement_evidence(
            data_dir,
            video_path=video_path,
            safe_blocks=safe_blocks,
            sample_every=dense_sample_every,
        )

    refined_blocks = build_refined_blocks(
        data_dir,
        safe_blocks,
        padding_before=refined_padding_before,
        padding_after=refined_padding_after,
        allow_sparse_refinement=allow_sparse_refinement,
    )

    save_json(safe_output_path, safe_blocks)
    save_json(refined_output_path, refined_blocks)
    save_json(compatibility_output_path, safe_blocks)
    save_movie_debug_report(data_dir, safe_blocks, refined_blocks)

    print(f"Movie safe scene blocks saved: {safe_output_path}")
    print(f"Movie refined scene blocks saved: {refined_output_path}")
    print(f"Movie scene compatibility blocks saved: {compatibility_output_path}")
    print(f"Safe scene blocks generated: {len(safe_blocks)}")
    print(f"Refined scene blocks generated: {len(refined_blocks)}")

    return {
        "safe": safe_blocks,
        "refined": refined_blocks,
    }
