import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def load_json(path, default=None):
    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def normalize_model_label(item):
    scene_type = (item.get("model_scene_type") or item.get("window_visual_type") or "").lower()

    if "menu" in scene_type or "inventory" in scene_type or "map" in scene_type:
        return "menu"

    if "black" in scene_type or "fade" in scene_type or "loading" in scene_type:
        return "loading_fade"

    if "gameplay" in scene_type or "exploration" in scene_type or "combat" in scene_type:
        return "gameplay"

    if "cutscene" in scene_type or "cinematic" in scene_type or "story" in scene_type:
        return "cutscene"

    return "unclear"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    data_dir = run_dir / "data"
    item_path = data_dir / "movie_label_items.json"
    label_path = data_dir / "movie_frame_labels.json"

    items = load_json(item_path, [])
    labels = load_json(label_path, {})

    items_by_id = {
        item.get("item_id"): item
        for item in items
    }

    truth_counts = Counter()
    model_counts = Counter()
    confusion = defaultdict(Counter)

    for item_id, label_item in labels.items():
        truth = label_item.get("label", "unclear")
        item = items_by_id.get(item_id, label_item)
        model_label = normalize_model_label(item)

        truth_counts[truth] += 1
        model_counts[model_label] += 1
        confusion[truth][model_label] += 1

    total = sum(truth_counts.values())

    print(f"Labels: {total}")
    print("\nTruth counts:")
    for label, count in truth_counts.most_common():
        print(f"  {label}: {count}")

    print("\nModel counts:")
    for label, count in model_counts.most_common():
        print(f"  {label}: {count}")

    print("\nConfusion matrix: truth -> model")
    for truth in sorted(confusion):
        parts = ", ".join(
            f"{model}:{count}"
            for model, count in confusion[truth].most_common()
        )
        print(f"  {truth}: {parts}")

    if total:
        correct = sum(confusion[label][label] for label in confusion)
        print(f"\nCrude exact accuracy: {correct}/{total} = {correct / total:.2%}")


if __name__ == "__main__":
    main()
