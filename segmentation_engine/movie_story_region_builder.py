import json
import os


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


def should_use_window(item):
    """
    High-recall region stage.

    Do not use fixed score thresholds as hard truth.
    If AI marked the evidence window as keep=true, let the boundary editor decide later.
    """
    return item.get("ai_keep") is True


def is_clear_break(item):
    """
    Evidence-based break, not duration-based break.
    This should stay conservative. Boundary editor can still reject/split later.
    """
    visual = item.get("visual_context") or {}
    visual_type = (
        visual.get("window_visual_type")
        or visual.get("scene_type")
        or ""
    ).lower()

    reason = (item.get("ai_reason") or "").lower()
    text = (
        (item.get("subtitle_text") or "")
        + " "
        + (item.get("whisper_text") or "")
        + " "
        + (item.get("transcript_text") or "")
    ).lower()

    menu_words = [
        "menu", "inventory", "settings", "map", "pause", "configuration",
        "tutorial-only", "loading-only",
    ]

    if "menu" in visual_type or "inventory" in visual_type or "map" in visual_type:
        return True

    if any(word in reason for word in menu_words):
        return True

    if any(word in text for word in ["settings", "configuration", "inventory", "pause menu"]):
        return True

    return False


def should_merge_with_previous(previous_item, current_item):
    """
    Universal-ish continuity rule:
    Merge evidence windows when AI says the previous one continues,
    or when both windows are explicitly kept and there is no strong evidence break.

    No fixed max duration.
    No fixed story gap threshold.
    """
    if previous_item is None:
        return False

    if is_clear_break(current_item):
        return False

    previous_merge = previous_item.get(
        "ai_merge_with_next",
        previous_item.get("merge_with_next", False)
    )

    if previous_merge is True or str(previous_merge).lower() == "true":
        return True

    # If both are kept and adjacent in window index, keep them in the same broad region.
    # They are still NOT final clips. Boundary editor will split/reject.
    prev_idx = previous_item.get("window_index", previous_item.get("clip_index"))
    cur_idx = current_item.get("window_index", current_item.get("clip_index"))

    try:
        if int(cur_idx) == int(prev_idx) + 1:
            return True
    except Exception:
        pass

    return False


def append_item_to_region(region, item):
    start = safe_float(item.get("start", 0))
    end = safe_float(item.get("end", start))

    region["region_end"] = max(region["region_end"], end)
    region["source_window_indexes"].append(item.get("window_index", item.get("clip_index")))
    region["source_clip_indexes"].append(item.get("clip_index"))
    region["ai_scores"].append(item.get("ai_score", 0))
    region["ai_reasons"].append(item.get("ai_reason", ""))

    for src in item.get("window_sources", []):
        if src not in region["window_sources"]:
            region["window_sources"].append(src)

    if item.get("subtitle_text"):
        region["subtitle_text"] = (
            region["subtitle_text"] + " " + item.get("subtitle_text", "")
        ).strip()

    if item.get("whisper_text"):
        region["whisper_text"] = (
            region["whisper_text"] + " " + item.get("whisper_text", "")
        ).strip()

    if item.get("transcript_text"):
        region["transcript_text"] = (
            region["transcript_text"] + "\n" + item.get("transcript_text", "")
        ).strip()

    visual_type = (item.get("visual_context") or {}).get("window_visual_type", "unknown")
    region["visual_types"].append(visual_type)


def make_region(item):
    start = safe_float(item.get("start", 0))
    end = safe_float(item.get("end", start))

    return {
        "region_start": start,
        "region_end": end,
        "source_window_indexes": [item.get("window_index", item.get("clip_index"))],
        "source_clip_indexes": [item.get("clip_index")],
        "ai_scores": [item.get("ai_score", 0)],
        "ai_reasons": [item.get("ai_reason", "")],
        "window_sources": item.get("window_sources", []),
        "subtitle_text": item.get("subtitle_text", ""),
        "whisper_text": item.get("whisper_text", ""),
        "transcript_text": item.get("transcript_text", ""),
        "visual_types": [
            (item.get("visual_context") or {}).get("window_visual_type", "unknown")
        ],
    }


def build_movie_story_regions(data_dir):
    """
    Converts AI-kept evidence windows into broad story regions.

    Important:
    These are NOT final clips.
    No fixed duration cap decides story continuity.
    """
    metadata_path = os.path.join(data_dir, "movie_metadata.json")
    output_path = os.path.join(data_dir, "movie_story_regions.json")

    items = load_json(metadata_path, [])

    kept = [
        item for item in items
        if should_use_window(item)
    ]

    kept = sorted(kept, key=lambda x: safe_float(x.get("start", 0)))

    regions = []
    previous_item = None

    for item in kept:
        start = safe_float(item.get("start", 0))
        end = safe_float(item.get("end", start))

        if end <= start:
            continue

        if not regions:
            regions.append(make_region(item))
            previous_item = item
            continue

        if should_merge_with_previous(previous_item, item):
            append_item_to_region(regions[-1], item)
        else:
            regions.append(make_region(item))

        previous_item = item

    for i, region in enumerate(regions):
        scores = [safe_float(s) for s in region.get("ai_scores", [])]

        region["region_id"] = f"movie_region_{i:03d}"
        region["duration"] = round(region["region_end"] - region["region_start"], 2)
        region["max_ai_score"] = max(scores) if scores else 0
        region["avg_ai_score"] = round(sum(scores) / len(scores), 2) if scores else 0
        region["region_type"] = "broad_story_region"
        region["not_final_clip"] = True

    save_json(output_path, regions)

    print(f"Movie story regions saved: {output_path}")
    print(f"Story regions generated: {len(regions)}")

    return regions
