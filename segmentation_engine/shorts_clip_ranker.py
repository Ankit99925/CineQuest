import json
from collections import Counter
from pathlib import Path

import joblib
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from segmentation_engine.shorts_detector import shorts_feature_vector


DEFAULT_SHORTS_RANKER_MODEL = "models/shorts_clip_ranker.joblib"
DEFAULT_SHORTS_RANKER_REPORT = "models/shorts_clip_ranker_report.json"

POSITIVE_LABELS = {
    "upload_ready",
    "usable_with_edit",
}

NEGATIVE_LABELS = {
    "not_interesting",
    "bad_clip",
    "broken_file",
    "menu_loading",
    "too_much_dead_air",
}


def load_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def find_run_dirs(project_root="."):
    runs_root = Path(project_root) / "outputs" / "runs"

    if not runs_root.exists():
        return []

    return [
        path
        for path in sorted(runs_root.iterdir())
        if (path / "data").exists()
    ]


def label_to_target(label):
    label = (label or "").strip().lower()

    if label in POSITIVE_LABELS:
        return 1

    if label in NEGATIVE_LABELS:
        return 0

    return None


def item_key(item):
    return (
        item.get("clip_id")
        or item.get("id")
        or f"{item.get('start')}:{item.get('end')}"
    )


def collect_training_examples(project_root="."):
    project_root = Path(project_root)
    examples = []
    skipped = Counter()
    seen_generated = set()

    for run_dir in find_run_dirs(project_root):
        data_dir = run_dir / "data"
        reviews = load_json(data_dir / "shorts_clip_reviews.json", {})
        metadata = load_json(data_dir / "shorts_metadata.json", [])
        candidates = load_json(data_dir / "shorts_candidates.json", [])

        items = {}
        for item in candidates:
            items[item_key(item)] = dict(item)

        for item in metadata:
            key = item_key(item)
            merged = dict(items.get(key, {}))
            merged.update(item)
            items[key] = merged

        for key, review in reviews.items():
            target = label_to_target(review.get("label"))

            if target is None:
                skipped["ignored_label"] += 1
                continue

            item = items.get(key)

            if not item:
                skipped["missing_candidate"] += 1
                continue

            examples.append({
                "run_dir": str(run_dir),
                "clip_id": key,
                "target": target,
                "label": review.get("label"),
                "tags": review.get("tags", []),
                "features": shorts_feature_vector(item),
            })
            seen_generated.add((str(run_dir), key))

    generated_manifest = load_json(
        project_root / "datasets" / "generated_reviews" / "shorts_reviews_manifest.json",
        {},
    )

    for record in generated_manifest.get("records", []):
        target = label_to_target(record.get("label"))

        if target is None:
            skipped["generated_ignored_label"] += 1
            continue

        candidate = record.get("candidate") or {}

        if not candidate:
            skipped["generated_missing_candidate"] += 1
            continue

        key = (record.get("run_dir", "generated"), record.get("clip_id"))

        if key in seen_generated:
            skipped["generated_duplicate_live_output"] += 1
            continue

        examples.append({
            "run_dir": record.get("run_dir", "generated_reviews"),
            "clip_id": record.get("clip_id"),
            "target": target,
            "label": record.get("label"),
            "tags": record.get("tags", []),
            "features": shorts_feature_vector(candidate),
        })
        seen_generated.add(key)

    manual_manifest = load_json(
        project_root / "datasets" / "manual_shorts" / "manual_shorts_manifest.json",
        {},
    )

    for record in manual_manifest.get("records", []):
        target = record.get("target")

        if target not in {0, 1}:
            skipped["manual_missing_target"] += 1
            continue

        candidate = record.get("candidate") or {}

        if not candidate:
            skipped["manual_missing_candidate"] += 1
            continue

        examples.append({
            "run_dir": "manual_shorts",
            "clip_id": record.get("clip_id"),
            "target": target,
            "label": record.get("label"),
            "tags": ["manual_short"],
            "features": shorts_feature_vector(candidate),
        })

    gamevibe_manifest = load_json(
        project_root / "datasets" / "gameVibe" / "gamevibe_manifest.json",
        {},
    )

    for record in gamevibe_manifest.get("records", []):
        target = record.get("target")

        if target not in {0, 1}:
            skipped["gamevibe_missing_target"] += 1
            continue

        candidate = record.get("candidate") or {}

        if not candidate:
            skipped["gamevibe_missing_candidate"] += 1
            continue

        examples.append({
            "run_dir": "gamevibe",
            "clip_id": record.get("clip_id"),
            "target": target,
            "label": record.get("label"),
            "tags": ["gamevibe"],
            "features": shorts_feature_vector(candidate),
        })

    return examples, dict(skipped)


def train_shorts_clip_ranker(
    project_root=".",
    model_path=DEFAULT_SHORTS_RANKER_MODEL,
    report_path=DEFAULT_SHORTS_RANKER_REPORT,
    test_size=0.25,
    random_state=42,
):
    examples, skipped = collect_training_examples(project_root)

    if len(examples) < 8:
        raise ValueError(
            "Need at least 8 reviewed Shorts clips with positive/negative labels "
            "before training a ranker."
        )

    label_counts = Counter(example["target"] for example in examples)

    if len(label_counts) < 2:
        raise ValueError("Need both good and bad Shorts labels before training a ranker.")

    x = [example["features"] for example in examples]
    y = [example["target"] for example in examples]

    stratify = y if min(label_counts.values()) >= 2 else None
    x_train, x_test, y_train, y_test = train_test_split(
        x,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=stratify,
    )

    model = Pipeline([
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])
    model.fit(x_train, y_train)

    y_pred = model.predict(x_test)
    accuracy = accuracy_score(y_test, y_pred) if y_test else 0

    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)

    report = {
        "model_path": str(model_path),
        "examples_used": len(examples),
        "train_count": len(x_train),
        "test_count": len(x_test),
        "label_counts": dict(label_counts),
        "skipped": skipped,
        "accuracy": accuracy,
        "confusion_matrix": confusion_matrix(y_test, y_pred, labels=[0, 1]).tolist(),
    }

    save_json(report_path, report)
    return report
