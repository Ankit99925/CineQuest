import json
import os


def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def should_keep_item(item, min_score=7):
    """
    Keep only when AI explicitly keeps the window
    AND the score is high enough.
    """
    if item.get("ai_keep") is not True:
        return False

    try:
        score = float(item.get("ai_score", 0))
    except Exception:
        score = 0

    return score >= min_score

def merge_raw_scene_ranges(items, merge_gap=12):
    """
    Merge nearby/overlapping kept windows BEFORE padding.

    Example:
    10-20 and 22-36 with merge_gap=12
    becomes 10-36.
    """
    if not items:
        return []

    items = sorted(items, key=lambda x: x["start"])

    merged = []

    for item in items:
        start = int(item["start"])
        end = int(item["end"])

        if end <= start:
            continue

        scene = {
            "estimated_start": start,
            "estimated_end": end,
            "source_clip_indexes": [item.get("clip_index")],
            "source_window_indexes": [item.get("window_index")],
            "transcript_text": item.get("transcript_text", ""),
            "ai_reasons": [item.get("ai_reason", "")],
            "ai_scores": [item.get("ai_score", 0)],
        }

        if not merged:
            merged.append(scene)
            continue

        current = merged[-1]
        gap = start - current["estimated_end"]

        if gap <= merge_gap:
            current["estimated_end"] = max(current["estimated_end"], end)
            current["source_clip_indexes"].append(item.get("clip_index"))
            current["source_window_indexes"].append(item.get("window_index"))
            current["transcript_text"] = (
                current["transcript_text"] + " " + item.get("transcript_text", "")
            ).strip()
            current["ai_reasons"].append(item.get("ai_reason", ""))
            current["ai_scores"].append(item.get("ai_score", 0))
        else:
            merged.append(scene)

    return merged


def apply_fixed_padding(scenes, padding_before=10, padding_after=10):
    """
    Apply the same padding to every detected scene.
    This keeps padding consistent across true clips and false positives.
    """
    padded = []

    for scene in scenes:
        estimated_start = int(scene["estimated_start"])
        estimated_end = int(scene["estimated_end"])

        safe_start = max(0, estimated_start - padding_before)
        safe_end = estimated_end + padding_after

        padded.append({
            **scene,
            "safe_start": safe_start,
            "safe_end": safe_end,
            "duration": safe_end - safe_start,
            "padding_before": padding_before,
            "padding_after": padding_after,
        })

    return padded


def merge_overlapping_padded_blocks(scenes):
    """
    After padding, two separate blocks may overlap.
    For Movie Mode, merge overlapping padded blocks to avoid cutting
    a real scene in the middle.
    """
    if not scenes:
        return []

    scenes = sorted(scenes, key=lambda x: x["safe_start"])
    merged = []

    for scene in scenes:
        if not merged:
            merged.append(scene)
            continue

        current = merged[-1]

        if scene["safe_start"] <= current["safe_end"]:
            current["safe_end"] = max(current["safe_end"], scene["safe_end"])
            current["duration"] = current["safe_end"] - current["safe_start"]

            current["estimated_start"] = min(
                current["estimated_start"],
                scene["estimated_start"]
            )
            current["estimated_end"] = max(
                current["estimated_end"],
                scene["estimated_end"]
            )

            current["source_clip_indexes"].extend(scene.get("source_clip_indexes", []))
            current["source_window_indexes"].extend(scene.get("source_window_indexes", []))

            current["transcript_text"] = (
                current.get("transcript_text", "") + " " + scene.get("transcript_text", "")
            ).strip()

            current["ai_reasons"].extend(scene.get("ai_reasons", []))
            current["ai_scores"].extend(scene.get("ai_scores", []))
        else:
            merged.append(scene)

    return merged


def build_movie_scene_blocks(
    data_dir,
    padding_before=10,
    padding_after=10,
    merge_gap=12,
    min_ai_score=5,
):
    """
    Converts AI-judged movie metadata into safe scene blocks.

    Input:
      movie_metadata.json

    Output:
      movie_scene_blocks.json

    Key idea:
      AI decides keep/reject.
      Code merges nearby scenes.
      Code applies consistent padding.
    """
    metadata_path = os.path.join(data_dir, "movie_metadata.json")
    output_path = os.path.join(data_dir, "movie_scene_blocks.json")

    metadata = load_json(metadata_path)

    kept = [
        item for item in metadata
        if should_keep_item(item, min_score=min_ai_score)
    ]

    raw_scenes = merge_raw_scene_ranges(kept, merge_gap=merge_gap)

    padded = apply_fixed_padding(
        raw_scenes,
        padding_before=padding_before,
        padding_after=padding_after
    )

    final_blocks = merge_overlapping_padded_blocks(padded)

    for i, block in enumerate(final_blocks):
        block["scene_id"] = f"movie_scene_{i:03d}"
        block["mode"] = "movie"
        block["type"] = "movie_safe_scene_block"

    save_json(output_path, final_blocks)

    print(f"Movie safe scene blocks saved: {output_path}")
    print(f"Movie safe scene blocks generated: {len(final_blocks)}")

    return final_blocks
