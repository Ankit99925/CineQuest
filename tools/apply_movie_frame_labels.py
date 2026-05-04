import argparse
import json
from collections import Counter
from pathlib import Path


LABEL_TO_VISUAL = {
    "cutscene": "cutscene_dialogue",
    "gameplay": "gameplay_or_exploration",
    "dialogue_gameplay": "dialogue_gameplay",
    "menu": "menu_inventory_map",
    "loading_fade": "black_fade_loading",
    "unclear": "unclear",
}

LABEL_TO_FLAGS = {
    "cutscene": {
        "is_cutscene_like": True,
        "is_gameplay": False,
        "is_menu": False,
        "is_black_or_fade": False,
    },
    "gameplay": {
        "is_cutscene_like": False,
        "is_gameplay": True,
        "is_menu": False,
        "is_black_or_fade": False,
    },
    "dialogue_gameplay": {
        "is_cutscene_like": False,
        "is_gameplay": True,
        "is_menu": False,
        "is_black_or_fade": False,
    },
    "menu": {
        "is_cutscene_like": False,
        "is_gameplay": False,
        "is_menu": True,
        "is_black_or_fade": False,
    },
    "loading_fade": {
        "is_cutscene_like": False,
        "is_gameplay": False,
        "is_menu": False,
        "is_black_or_fade": True,
    },
    "unclear": {
        "is_cutscene_like": False,
        "is_gameplay": False,
        "is_menu": False,
        "is_black_or_fade": False,
    },
}


def load_json(path, default=None):
    if not path.exists():
        return default if default is not None else []

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def choose_window_label(labels):
    counts = Counter(labels)

    if counts["menu"] >= 2:
        return "menu"

    if counts["gameplay"] >= 2:
        return "gameplay"

    if counts["dialogue_gameplay"] >= 2:
        return "dialogue_gameplay"

    if counts["loading_fade"] >= 2:
        return "loading_fade"

    if counts["cutscene"] >= 2:
        return "cutscene"

    if counts["cutscene"] >= 1 and counts["loading_fade"] >= 1:
        return "cutscene"

    if counts:
        return counts.most_common(1)[0][0]

    return "unclear"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    data_dir = run_dir / "data"

    label_items = load_json(data_dir / "movie_label_items.json", [])
    labels = load_json(data_dir / "movie_frame_labels.json", {})
    visual_windows = load_json(data_dir / "movie_windows_visual.json", [])

    label_items_by_id = {
        item.get("item_id"): item
        for item in label_items
    }

    label_by_image_path = {
        item.get("image_path"): labels[item_id]
        for item_id, item in label_items_by_id.items()
        if item_id in labels
    }

    updated = []
    changed_windows = 0

    for window in visual_windows:
        visual_context = window.get("visual_context") or {}
        frame_labels = []

        for frame in visual_context.get("frames", []):
            frame_path = frame.get("path")
            label_item = label_by_image_path.get(frame_path)

            if not label_item:
                continue

            truth_label = label_item.get("label", "unclear")
            frame["human_label"] = truth_label
            frame["human_notes"] = label_item.get("notes", "")
            frame["scene_type"] = LABEL_TO_VISUAL.get(truth_label, "unclear")
            frame["is_cutscene_like"] = truth_label == "cutscene"
            frame["is_gameplay"] = truth_label in {"gameplay", "dialogue_gameplay"}
            frame["is_menu"] = truth_label == "menu"
            frame["is_black_or_fade"] = truth_label == "loading_fade"
            frame["has_object_interaction"] = False
            frame_labels.append(truth_label)

        if frame_labels:
            window_label = choose_window_label(frame_labels)
            visual_type = LABEL_TO_VISUAL.get(window_label, "unclear")

            visual_context["window_visual_type"] = visual_type
            visual_context["human_label_counts"] = dict(Counter(frame_labels))
            visual_context["human_override"] = True
            visual_context["cutscene_votes"] = sum(1 for label in frame_labels if label == "cutscene")
            visual_context["gameplay_votes"] = sum(1 for label in frame_labels if label in {"gameplay", "dialogue_gameplay"})
            visual_context["menu_votes"] = sum(1 for label in frame_labels if label == "menu")
            visual_context["black_fade_votes"] = sum(1 for label in frame_labels if label == "loading_fade")
            visual_context["object_interaction_votes"] = 0
            visual_context["scene_types"] = [
                LABEL_TO_VISUAL.get(label, "unclear")
                for label in frame_labels
            ]
            changed_windows += 1

        window["visual_context"] = visual_context
        updated.append(window)

    output_path = data_dir / "movie_windows_visual_human.json"
    active_path = data_dir / "movie_windows_visual.json"
    backup_path = data_dir / "movie_windows_visual.before_human_labels.json"

    if active_path.exists() and not backup_path.exists():
        save_json(backup_path, visual_windows)

    save_json(output_path, updated)
    save_json(active_path, updated)

    refinement_evidence = []

    for item_id, label_item in labels.items():
        source_item = label_items_by_id.get(item_id, {})

        if source_item.get("source") != "movie_block_refinement_sample":
            continue

        truth_label = label_item.get("label", "unclear")
        flags = LABEL_TO_FLAGS.get(truth_label, LABEL_TO_FLAGS["unclear"])

        refinement_evidence.append({
            "scene_id": source_item.get("scene_id"),
            "timestamp": safe_float(source_item.get("timestamp", 0)),
            "image_path": source_item.get("image_path"),
            "label": truth_label,
            "notes": label_item.get("notes", ""),
            "scene_type": LABEL_TO_VISUAL.get(truth_label, "unclear"),
            "is_cutscene_like": flags["is_cutscene_like"],
            "is_gameplay": flags["is_gameplay"],
            "is_menu": flags["is_menu"],
            "is_black_or_fade": flags["is_black_or_fade"],
            "has_object_interaction": False,
            "source": "human_block_refinement_label",
            "block_safe_start": source_item.get("block_safe_start"),
            "block_safe_end": source_item.get("block_safe_end"),
        })

    refinement_evidence = sorted(
        refinement_evidence,
        key=lambda x: (x.get("scene_id") or "", safe_float(x.get("timestamp", 0))),
    )

    if refinement_evidence:
        refinement_path = data_dir / "movie_refinement_frame_evidence.json"
        save_json(refinement_path, refinement_evidence)
        print(f"Human block refinement evidence saved: {refinement_path}")
        print(f"Block refinement labels: {len(refinement_evidence)}")

    print(f"Human-labeled movie windows saved: {output_path}")
    print(f"Active movie windows updated: {active_path}")
    print(f"Windows with human labels: {changed_windows}")


if __name__ == "__main__":
    main()
