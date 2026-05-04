import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import cv2
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


DEFAULT_CLASSIFIER_MODEL = "models/movie_frame_classifier.joblib"
DEFAULT_CLASSIFIER_REPORT = "models/movie_frame_classifier_report.json"

MOVIE_ROLE_LABELS = {
    "cutscene": "cutscene",
    "gameplay": "break",
    "dialogue_gameplay": "break",
    "menu": "break",
    "loading_fade": "bridge",
}

ROLE_TO_VISUAL = {
    "cutscene": "cutscene_dialogue",
    "break": "gameplay_or_exploration",
    "bridge": "black_fade_loading",
    "unclear": "unclear",
}

ROLE_TO_FLAGS = {
    "cutscene": {
        "is_cutscene_like": True,
        "is_gameplay": False,
        "is_menu": False,
        "is_black_or_fade": False,
    },
    "break": {
        "is_cutscene_like": False,
        "is_gameplay": True,
        "is_menu": False,
        "is_black_or_fade": False,
    },
    "bridge": {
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


def resolve_image_path(image_path, run_dir=None, project_root="."):
    if not image_path:
        return None

    path = Path(image_path)

    if path.is_absolute() and path.exists():
        return path

    project_path = Path(project_root) / path

    if project_path.exists():
        return project_path

    if path.exists():
        return path

    if run_dir is not None:
        run_path = Path(run_dir) / path

        if run_path.exists():
            return run_path

    return None


def normalize_label(label):
    return (label or "unclear").strip().lower()


def label_to_movie_role(label):
    return MOVIE_ROLE_LABELS.get(normalize_label(label), "unclear")


def find_run_dirs(project_root="."):
    runs_root = Path(project_root) / "outputs" / "runs"

    if not runs_root.exists():
        return []

    return [
        path
        for path in sorted(runs_root.iterdir())
        if (path / "data").exists()
    ]


def collect_training_examples(project_root="."):
    project_root = Path(project_root)
    examples = []
    skipped = Counter()

    for run_dir in find_run_dirs(project_root):
        data_dir = run_dir / "data"
        labels = load_json(data_dir / "movie_frame_labels.json", {})
        items = load_json(data_dir / "movie_label_items.json", [])
        items_by_id = {
            item.get("item_id"): item
            for item in items
        }

        for item_id, label_item in labels.items():
            label = normalize_label(label_item.get("label"))
            role = label_to_movie_role(label)

            if role == "unclear":
                skipped["unclear_or_unsupported_label"] += 1
                continue

            source_item = items_by_id.get(item_id, {})
            image_path = (
                source_item.get("image_path")
                or label_item.get("image_path")
            )
            resolved_path = resolve_image_path(
                image_path,
                run_dir=run_dir,
                project_root=project_root,
            )

            if not resolved_path:
                skipped["missing_image"] += 1
                continue

            examples.append({
                "item_id": item_id,
                "run_dir": str(run_dir),
                "image_path": str(resolved_path),
                "label": label,
                "movie_role": role,
                "source": source_item.get("source") or label_item.get("source"),
                "timestamp": source_item.get("timestamp") or label_item.get("timestamp"),
            })

    return examples, dict(skipped)


def extract_frame_features(image_path):
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)

    if image is None:
        raise ValueError(f"Could not read image: {image_path}")

    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    resized = cv2.resize(image, (64, 36), interpolation=cv2.INTER_AREA)
    resized_float = resized.astype(np.float32) / 255.0

    raw = resized_float.reshape(-1)

    gray = cv2.cvtColor(resized, cv2.COLOR_RGB2GRAY)
    gray_float = gray.astype(np.float32) / 255.0
    hsv = cv2.cvtColor(resized, cv2.COLOR_RGB2HSV)

    h_hist = cv2.calcHist([hsv], [0], None, [12], [0, 180]).reshape(-1)
    s_hist = cv2.calcHist([hsv], [1], None, [8], [0, 256]).reshape(-1)
    v_hist = cv2.calcHist([hsv], [2], None, [8], [0, 256]).reshape(-1)
    hist = np.concatenate([h_hist, s_hist, v_hist]).astype(np.float32)
    hist = hist / max(float(hist.sum()), 1.0)

    edges = cv2.Canny(gray, 70, 150)
    bottom = gray_float[int(gray_float.shape[0] * 0.70):, :]
    center = gray_float[
        int(gray_float.shape[0] * 0.25):int(gray_float.shape[0] * 0.75),
        int(gray_float.shape[1] * 0.25):int(gray_float.shape[1] * 0.75),
    ]

    stats = np.array([
        float(gray_float.mean()),
        float(gray_float.std()),
        float((gray_float < 0.05).mean()),
        float((gray_float > 0.90).mean()),
        float((edges > 0).mean()),
        float(bottom.mean()) if bottom.size else 0.0,
        float(bottom.std()) if bottom.size else 0.0,
        float((bottom > 0.75).mean()) if bottom.size else 0.0,
        float(center.mean()) if center.size else 0.0,
        float(center.std()) if center.size else 0.0,
    ], dtype=np.float32)

    return np.concatenate([raw, hist, stats]).astype(np.float32)


def featurize_examples(examples):
    features = []
    kept = []
    skipped = Counter()

    for example in examples:
        try:
            features.append(extract_frame_features(example["image_path"]))
            kept.append(example)
        except Exception:
            skipped["feature_error"] += 1

    if not features:
        return np.empty((0, 0), dtype=np.float32), kept, dict(skipped)

    return np.vstack(features), kept, dict(skipped)


def can_stratify(labels):
    counts = Counter(labels)
    return len(counts) >= 2 and min(counts.values()) >= 2


def train_movie_frame_classifier(
    project_root=".",
    model_path=DEFAULT_CLASSIFIER_MODEL,
    report_path=DEFAULT_CLASSIFIER_REPORT,
    test_size=0.2,
    random_state=42,
):
    project_root = Path(project_root)
    examples, collection_skipped = collect_training_examples(project_root)
    X, kept_examples, feature_skipped = featurize_examples(examples)
    y = np.array([str(example["movie_role"]) for example in kept_examples], dtype=str)

    role_counts = Counter(str(label) for label in y)

    if len(role_counts) < 2:
        raise ValueError(
            "Need at least two movie role classes to train. "
            f"Found: {dict(role_counts)}"
        )

    stratify = y if can_stratify(y) else None
    X_train, X_test, y_train, y_test, train_examples, test_examples = train_test_split(
        X,
        y,
        kept_examples,
        test_size=test_size,
        random_state=random_state,
        stratify=stratify,
    )

    pipeline = Pipeline([
        ("scale", StandardScaler()),
        ("classifier", LogisticRegression(
            class_weight="balanced",
            max_iter=1200,
            solver="lbfgs",
            random_state=random_state,
        )),
    ])
    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)
    classes = sorted(str(label) for label in role_counts)
    accuracy = float(accuracy_score(y_test, predictions))
    confusion = confusion_matrix(y_test, predictions, labels=classes)
    report = classification_report(
        y_test,
        predictions,
        labels=classes,
        output_dict=True,
        zero_division=0,
    )

    model_bundle = {
        "version": 1,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "project_root": str(project_root.resolve()),
        "label_mode": "movie_role",
        "roles": classes,
        "pipeline": pipeline,
        "feature_shape": int(X.shape[1]),
        "training_counts": dict(role_counts),
        "label_counts": dict(Counter(str(example["label"]) for example in kept_examples)),
    }

    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model_bundle, model_path)

    test_items = []

    for example, truth, pred in zip(test_examples, y_test, predictions):
        if truth == pred:
            continue

        test_items.append({
            "item_id": example.get("item_id"),
            "run_dir": example.get("run_dir"),
            "image_path": example.get("image_path"),
            "label": example.get("label"),
            "truth_role": str(truth),
            "predicted_role": str(pred),
        })

    json_report = {
        "model_path": str(model_path),
        "trained_at": model_bundle["trained_at"],
        "examples_total": len(examples),
        "examples_used": len(kept_examples),
        "train_count": len(train_examples),
        "test_count": len(test_examples),
        "training_counts": dict(role_counts),
        "label_counts": model_bundle["label_counts"],
        "collection_skipped": collection_skipped,
        "feature_skipped": feature_skipped,
        "accuracy": round(accuracy, 4),
        "classes": classes,
        "confusion_matrix": {
            "labels": classes,
            "matrix": confusion.tolist(),
        },
        "classification_report": report,
        "misclassified_test_items": test_items[:100],
    }

    save_json(report_path, json_report)
    return json_report


def load_movie_frame_classifier(model_path=DEFAULT_CLASSIFIER_MODEL):
    model_path = Path(model_path)

    if not model_path.exists():
        raise FileNotFoundError(f"Missing movie classifier model: {model_path}")

    return joblib.load(model_path)


def predict_movie_frame(image_path, model_bundle):
    features = extract_frame_features(image_path).reshape(1, -1)
    pipeline = model_bundle["pipeline"]
    role = str(pipeline.predict(features)[0])

    probabilities = {}
    confidence = None

    if hasattr(pipeline, "predict_proba"):
        proba = pipeline.predict_proba(features)[0]
        classes = list(pipeline.classes_)
        probabilities = {
            str(label): round(float(value), 4)
            for label, value in zip(classes, proba)
        }
        confidence = probabilities.get(role)

    if confidence is None:
        confidence = 1.0

    return {
        "movie_role": role,
        "confidence": float(confidence),
        "probabilities": probabilities,
    }


def frame_result_from_prediction(frame, prediction, model_path):
    role = prediction.get("movie_role", "unclear")
    flags = ROLE_TO_FLAGS.get(role, ROLE_TO_FLAGS["unclear"])
    scene_type = ROLE_TO_VISUAL.get(role, "unclear")
    probabilities = prediction.get("probabilities", {})
    probability_text = ", ".join(
        f"{key}:{value:.2f}"
        for key, value in sorted(probabilities.items())
    )

    return {
        "scene_type": scene_type,
        "is_cutscene_like": flags["is_cutscene_like"],
        "is_gameplay": flags["is_gameplay"],
        "is_menu": flags["is_menu"],
        "is_black_or_fade": flags["is_black_or_fade"],
        "has_dialogue_subtitle": False,
        "has_object_interaction": False,
        "camera_context": "classifier",
        "description": (
            f"Movie classifier predicted {role} "
            f"confidence={prediction.get('confidence', 0):.2f}"
            + (f" probabilities={probability_text}" if probability_text else "")
        ),
        "classifier_role": role,
        "classifier_confidence": round(float(prediction.get("confidence", 0)), 4),
        "classifier_probabilities": probabilities,
        "classifier_model": str(model_path),
        "label": frame.get("label"),
        "timestamp": frame.get("timestamp"),
        "path": frame.get("path"),
    }


def summarize_classifier_window(frame_results):
    cutscene_votes = sum(1 for item in frame_results if item.get("is_cutscene_like"))
    gameplay_votes = sum(1 for item in frame_results if item.get("is_gameplay"))
    menu_votes = sum(1 for item in frame_results if item.get("is_menu"))
    black_votes = sum(1 for item in frame_results if item.get("is_black_or_fade"))
    object_votes = sum(1 for item in frame_results if item.get("has_object_interaction"))
    scene_types = [item.get("scene_type", "unclear") for item in frame_results]

    if gameplay_votes > cutscene_votes and gameplay_votes >= 1:
        window_type = "gameplay_or_exploration"
    elif cutscene_votes >= 1:
        window_type = "cutscene_dialogue"
    elif black_votes >= 1:
        window_type = "black_fade_loading"
    elif gameplay_votes >= 1:
        window_type = "gameplay_or_exploration"
    else:
        window_type = "unclear"

    confidences = [
        float(item.get("classifier_confidence", 0))
        for item in frame_results
    ]
    avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

    return {
        "window_visual_type": window_type,
        "cutscene_votes": cutscene_votes,
        "gameplay_votes": gameplay_votes,
        "menu_votes": menu_votes,
        "black_fade_votes": black_votes,
        "object_interaction_votes": object_votes,
        "scene_types": scene_types,
        "classifier_avg_confidence": round(avg_confidence, 4),
        "visual_summary": (
            f"Movie classifier window={window_type}; "
            f"cutscene_votes={cutscene_votes}; break_votes={gameplay_votes}; "
            f"bridge_votes={black_votes}; avg_confidence={avg_confidence:.2f}"
        ),
        "source": "movie_frame_classifier",
    }


def classify_movie_windows_with_classifier(
    data_dir,
    model_path=DEFAULT_CLASSIFIER_MODEL,
    activate=True,
):
    data_dir = Path(data_dir)
    model_path = Path(model_path)
    windows_path = data_dir / "movie_windows.json"
    samples_path = data_dir / "movie_frame_samples.json"
    classifier_output_path = data_dir / "movie_windows_visual_classifier.json"
    active_output_path = data_dir / "movie_windows_visual.json"

    windows = load_json(windows_path, [])
    samples = load_json(samples_path, [])
    sample_by_index = {
        item.get("window_index"): item
        for item in samples
    }
    model_bundle = load_movie_frame_classifier(model_path)
    enriched = []

    for i, window in enumerate(windows):
        window_index = window.get("window_index", i)
        sample = sample_by_index.get(window_index)
        window_copy = dict(window)

        if not sample:
            window_copy["visual_context"] = {
                "window_visual_type": "missing_frames",
                "visual_summary": "No sampled frames available for classifier.",
                "source": "movie_frame_classifier",
            }
            enriched.append(window_copy)
            continue

        frame_results = []

        for frame in sample.get("frames", []):
            image_path = frame.get("path")

            if not image_path or not Path(image_path).exists():
                continue

            prediction = predict_movie_frame(image_path, model_bundle)
            frame_results.append(
                frame_result_from_prediction(
                    frame=frame,
                    prediction=prediction,
                    model_path=model_path,
                )
            )

        visual_context = summarize_classifier_window(frame_results)
        visual_context["frames"] = frame_results
        window_copy["visual_context"] = visual_context
        enriched.append(window_copy)

    save_json(classifier_output_path, enriched)

    if activate:
        save_json(active_output_path, enriched)

    print(f"Movie classifier windows saved: {classifier_output_path}")

    if activate:
        print(f"Active movie visual windows updated: {active_output_path}")

    return enriched
