import json
import shlex
from collections import Counter
from pathlib import Path


DEFAULT_CLASSIFIER_MODEL = "models/movie_frame_classifier.joblib"
DEFAULT_CLASSIFIER_REPORT = "models/movie_frame_classifier_report.json"

MOVIE_LABELS = [
    "cutscene",
    "gameplay",
    "dialogue_gameplay",
    "menu",
    "loading_fade",
    "unclear",
]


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


def save_text(path, lines):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def normalize_path(path):
    return str(Path(path).as_posix())


def command_line(parts):
    return " ".join(shlex.quote(str(part)) for part in parts)


def visual_items_from_run(data_dir):
    visual_path = Path(data_dir) / "movie_windows_visual.json"
    visual_items = load_json(visual_path, [])

    items = []

    for window in visual_items:
        window_index = window.get("window_index")
        window_part = "unknown" if window_index is None else f"{int(window_index):04d}"
        visual_context = window.get("visual_context") or {}

        for frame in visual_context.get("frames", []):
            frame_path = frame.get("path")

            if not frame_path:
                continue

            items.append({
                "item_id": f"window_{window_part}_{frame.get('label', 'frame')}",
                "timestamp": safe_float(frame.get("timestamp", window.get("start", 0))),
                "image_path": normalize_path(frame_path),
                "source": "movie_windows_visual",
                "window_index": window_index,
                "window_start": window.get("start"),
                "window_end": window.get("end"),
                "frame_label": frame.get("label"),
                "model_scene_type": frame.get("scene_type"),
                "model_is_cutscene_like": frame.get("is_cutscene_like"),
                "model_is_gameplay": frame.get("is_gameplay"),
                "model_is_menu": frame.get("is_menu"),
                "model_is_black_or_fade": frame.get("is_black_or_fade"),
                "model_description": frame.get("description", ""),
                "window_visual_type": visual_context.get("window_visual_type"),
            })

    return items


def sample_items_evenly(items, max_items):
    if max_items is None or max_items <= 0 or len(items) <= max_items:
        return items

    if max_items == 1:
        return [items[len(items) // 2]]

    step = (len(items) - 1) / (max_items - 1)
    selected = []
    used = set()

    for i in range(max_items):
        index = round(i * step)

        if index in used:
            continue

        selected.append(items[index])
        used.add(index)

    return selected


def dedupe_items(items):
    seen = set()
    deduped = []

    sorted_items = sorted(
        items,
        key=lambda x: (safe_float(x.get("timestamp", 0)), x.get("item_id", "")),
    )

    for item in sorted_items:
        key = item.get("image_path")

        if not key or key in seen:
            continue

        seen.add(key)
        deduped.append(item)

    return deduped


def prepare_movie_label_items(run_dir, max_items=300, refresh=False):
    run_dir = Path(run_dir)
    data_dir = run_dir / "data"
    output_path = data_dir / "movie_label_items.json"

    existing_items = load_json(output_path, [])

    if existing_items and not refresh:
        return {
            "created": False,
            "path": str(output_path),
            "count": len(existing_items),
        }

    items = visual_items_from_run(data_dir)
    items = dedupe_items(items)
    items = sample_items_evenly(items, max_items)

    save_json(output_path, items)

    return {
        "created": True,
        "path": str(output_path),
        "count": len(items),
    }


def label_counts_from_labels(labels):
    counts = Counter()

    for label_item in labels.values():
        label = label_item.get("label", "unclear")

        if label not in MOVIE_LABELS:
            label = "unclear"

        counts[label] += 1

    return counts


def summarize_blocks(data_dir, filename):
    blocks = load_json(Path(data_dir) / filename, [])
    total_duration = sum(safe_float(block.get("duration", 0)) for block in blocks)
    longest = max((safe_float(block.get("duration", 0)) for block in blocks), default=0.0)

    return {
        "count": len(blocks),
        "total_duration": round(total_duration, 2),
        "longest_duration": round(longest, 2),
    }


def summarize_clip_reviews(data_dir):
    reviews = load_json(Path(data_dir) / "movie_clip_reviews.json", {})
    counts = Counter()

    for review in reviews.values():
        counts[review.get("label", "unclear")] += 1

    return {
        "review_count": len(reviews),
        "counts": dict(counts),
    }


def summarize_current_run(run_dir):
    run_dir = Path(run_dir)
    data_dir = run_dir / "data"

    label_items = load_json(data_dir / "movie_label_items.json", [])
    labels = load_json(data_dir / "movie_frame_labels.json", {})
    counts = label_counts_from_labels(labels)

    labeled_count = len(labels)
    item_count = len(label_items)

    return {
        "run_dir": str(run_dir),
        "label_item_count": item_count,
        "labeled_count": labeled_count,
        "unlabeled_count": max(0, item_count - labeled_count),
        "label_counts": dict(counts),
        "safe_blocks": summarize_blocks(data_dir, "movie_scene_blocks_safe.json"),
        "refined_blocks": summarize_blocks(data_dir, "movie_scene_blocks_refined.json"),
        "clip_reviews": summarize_clip_reviews(data_dir),
    }


def find_project_run_dirs(project_root):
    runs_root = Path(project_root) / "outputs" / "runs"

    if not runs_root.exists():
        return []

    return [
        path
        for path in sorted(runs_root.iterdir())
        if (path / "data").exists()
    ]


def summarize_project_dataset(project_root="."):
    label_counts = Counter()
    labeled_runs = 0
    total_label_items = 0
    dense_refinement_labels = 0

    for run_dir in find_project_run_dirs(project_root):
        data_dir = run_dir / "data"
        labels = load_json(data_dir / "movie_frame_labels.json", {})
        label_items = load_json(data_dir / "movie_label_items.json", [])

        if labels:
            labeled_runs += 1

        total_label_items += len(label_items)
        label_counts.update(label_counts_from_labels(labels))

        items_by_id = {
            item.get("item_id"): item
            for item in label_items
        }

        for item_id in labels:
            item = items_by_id.get(item_id, {})

            if item.get("source") == "movie_block_refinement_sample":
                dense_refinement_labels += 1

    return {
        "labeled_runs": labeled_runs,
        "total_labels": sum(label_counts.values()),
        "total_label_items": total_label_items,
        "dense_refinement_labels": dense_refinement_labels,
        "label_counts": dict(label_counts),
    }


def summarize_classifier(project_root="."):
    project_root = Path(project_root)
    model_path = project_root / DEFAULT_CLASSIFIER_MODEL
    report_path = project_root / DEFAULT_CLASSIFIER_REPORT
    report = load_json(report_path, {})

    return {
        "model_exists": model_path.exists(),
        "model_path": str(model_path),
        "report_exists": report_path.exists(),
        "report_path": str(report_path),
        "accuracy": report.get("accuracy"),
        "examples_used": report.get("examples_used"),
        "training_counts": report.get("training_counts", {}),
        "label_counts": report.get("label_counts", {}),
    }


def automation_readiness(project_stats):
    counts = Counter(project_stats.get("label_counts", {}))
    total = project_stats.get("total_labels", 0)
    runs = project_stats.get("labeled_runs", 0)
    cutscene = counts["cutscene"]
    gameplay = counts["gameplay"] + counts["dialogue_gameplay"]
    menu = counts["menu"]
    loading = counts["loading_fade"]

    if total == 0:
        return {
            "stage": "stage_0_no_labels",
            "title": "No automation trust yet",
            "summary": (
                "Run Movie Mode, then label frames. The local VLM is only a weak "
                "helper until your labels exist."
            ),
            "next_target": "First target: 1 labeled VOD and about 200-300 labels.",
        }

    if runs < 3 or total < 500 or cutscene < 150 or gameplay < 100:
        return {
            "stage": "stage_1_human_guided",
            "title": "Human-guided only",
            "summary": (
                "Labels can improve this VOD and similar reruns, but this is not "
                "universal yet."
            ),
            "next_target": (
                "Next target: 3 labeled VODs, 500+ labels, at least 150 cutscene "
                "labels, and at least 100 gameplay/dialogue-gameplay labels."
            ),
        }

    if runs < 5 or total < 1000 or menu < 30 or loading < 20:
        return {
            "stage": "stage_2_train_first_classifier",
            "title": "Ready to train first classifier",
            "summary": (
                "This is the point where Movie Mode can start making better "
                "judgement automatically after we train and plug in a small "
                "classifier from your labels."
            ),
            "next_target": (
                "Next target before trusting unattended runs: 5+ labeled VODs, "
                "1000+ labels, menu/loading examples, and a holdout test."
            ),
        }

    return {
        "stage": "stage_3_validate_before_unattended",
        "title": "Enough data for serious validation",
        "summary": (
            "The dataset is large enough to test automation seriously. Trust it "
            "only after a held-out VOD reaches about 85-90% frame accuracy and "
            "misses fewer than about 5% of true cutscene frames."
        ),
        "next_target": (
            "Next target: train/evaluate the classifier, then use dense review "
            "only on low-confidence blocks."
        ),
    }


def build_commands(video_path, run_dir):
    run_dir = Path(run_dir).as_posix()

    return {
        "label_server": command_line([
            "./venv/bin/python",
            "tools/movie_label_server.py",
            run_dir,
        ]),
        "clip_review_server": command_line([
            "./venv/bin/python",
            "tools/movie_clip_review_server.py",
            run_dir,
            "--type",
            "safe",
        ]),
        "apply_labels": command_line([
            "./venv/bin/python",
            "tools/apply_movie_frame_labels.py",
            run_dir,
        ]),
        "rebuild_blocks": command_line([
            "./venv/bin/python",
            "tools/rebuild_movie_blocks.py",
            run_dir,
        ]),
        "cut_safe": command_line([
            "./venv/bin/python",
            "tools/cut_from_blocks.py",
            video_path,
            run_dir,
            "safe",
        ]),
        "cut_refined": command_line([
            "./venv/bin/python",
            "tools/cut_from_blocks.py",
            video_path,
            run_dir,
            "refined",
        ]),
        "evaluate_labels": command_line([
            "./venv/bin/python",
            "tools/evaluate_movie_frame_labels.py",
            run_dir,
        ]),
        "train_classifier": command_line([
            "./venv/bin/python",
            "tools/train_movie_frame_classifier.py",
        ]),
        "dense_label_example": command_line([
            "./venv/bin/python",
            "tools/build_movie_block_label_dataset.py",
            video_path,
            run_dir,
            "--scene-id",
            "movie_scene_003",
            "--every",
            "5",
        ]),
    }


def format_counts(counts):
    if not counts:
        return "none"

    parts = [
        f"{label}:{counts.get(label, 0)}"
        for label in MOVIE_LABELS
        if counts.get(label, 0)
    ]

    for label, count in sorted(counts.items()):
        if label in MOVIE_LABELS or not count:
            continue

        parts.append(f"{label}:{count}")

    return ", ".join(parts) if parts else "none"


def build_next_steps_report(video_path, run_dir, max_label_items=300):
    label_queue = prepare_movie_label_items(
        run_dir=run_dir,
        max_items=max_label_items,
        refresh=False,
    )
    current = summarize_current_run(run_dir)
    project_root = Path(__file__).resolve().parents[1]
    project = summarize_project_dataset(project_root)
    classifier = summarize_classifier(project_root)
    readiness = automation_readiness(project)
    commands = build_commands(video_path, run_dir)

    return {
        "run_dir": str(run_dir),
        "video_path": str(video_path),
        "label_queue": label_queue,
        "current_run": current,
        "project_dataset": project,
        "classifier": classifier,
        "automation_readiness": readiness,
        "commands": commands,
    }


def format_next_steps(report):
    current = report["current_run"]
    project = report["project_dataset"]
    classifier = report["classifier"]
    readiness = report["automation_readiness"]
    commands = report["commands"]
    label_queue = report["label_queue"]

    safe = current["safe_blocks"]
    refined = current["refined_blocks"]
    clip_reviews = current["clip_reviews"]
    label_item_count = current["label_item_count"]
    labeled_count = current["labeled_count"]
    unlabeled_count = current["unlabeled_count"]

    lines = [
        "",
        "Movie Mode Next Steps",
        f"Run: {report['run_dir']}",
        (
            f"Safe clips: {safe['count']} clips, "
            f"{safe['total_duration']:.1f}s total, "
            f"longest {safe['longest_duration']:.1f}s"
        ),
        (
            f"Refined clips: {refined['count']} clips, "
            f"{refined['total_duration']:.1f}s total, "
            f"longest {refined['longest_duration']:.1f}s"
        ),
        (
            f"Label queue: {label_item_count} frames "
            f"({'created' if label_queue['created'] else 'already existed'})"
        ),
        (
            f"Current run labels: {labeled_count}/{label_item_count} "
            f"({unlabeled_count} left)"
        ),
        f"Current run label mix: {format_counts(current['label_counts'])}",
        (
            f"Clip reviews: {clip_reviews['review_count']} "
            f"({format_counts(clip_reviews['counts'])})"
        ),
        "",
        "Do this next:",
    ]

    if safe["count"] > 0:
        if clip_reviews["review_count"] < safe["count"]:
            lines.extend([
                f"1. Review final safe clips: {commands['clip_review_server']}",
                "   Browser: http://127.0.0.1:8766",
            ])
            next_number = 2
        else:
            lines.extend([
                "1. Clip review complete for current safe clips.",
            ])
            next_number = 2
    else:
        next_number = 1

    if labeled_count < label_item_count:
        lines.extend([
            f"{next_number}. Label frames if you need more frame evidence: {commands['label_server']}",
            "   Browser: http://127.0.0.1:8765",
            f"{next_number + 1}. Apply labels: {commands['apply_labels']}",
            f"{next_number + 2}. Check labels vs model: {commands['evaluate_labels']}",
            f"{next_number + 3}. Rebuild blocks: {commands['rebuild_blocks']}",
            f"{next_number + 4}. Cut safe clips: {commands['cut_safe']}",
            f"{next_number + 5}. Cut refined clips: {commands['cut_refined']}",
        ])
    else:
        lines.extend([
            f"{next_number}. Apply labels: {commands['apply_labels']}",
            f"{next_number + 1}. Check labels vs model: {commands['evaluate_labels']}",
            f"{next_number + 2}. Rebuild blocks: {commands['rebuild_blocks']}",
            f"{next_number + 3}. Cut safe clips: {commands['cut_safe']}",
            f"{next_number + 4}. Cut refined clips: {commands['cut_refined']}",
        ])

    lines.extend([
        "",
        "For a clip that still has 30-60s gameplay inside it:",
        f"  {commands['dense_label_example']}",
        "Then label the new frames, apply labels, rebuild, and cut again.",
        "",
        "Automation Readiness",
        f"Project labels: {project['total_labels']} across {project['labeled_runs']} labeled runs",
        f"Project label mix: {format_counts(project['label_counts'])}",
        f"Status: {'First classifier trained' if classifier['model_exists'] else readiness['title']}",
        (
            "Movie Mode now has a trained local judgement layer from your labels."
            if classifier["model_exists"]
            else readiness["summary"]
        ),
        readiness["next_target"],
        "",
    ])

    lines.append("Classifier")

    if classifier["model_exists"]:
        accuracy = classifier.get("accuracy")
        accuracy_text = f"{accuracy:.2%}" if isinstance(accuracy, (int, float)) else "unknown"
        lines.extend([
            f"Model: {classifier['model_path']}",
            f"Holdout accuracy: {accuracy_text}",
            "Main Movie Mode auto will use this classifier and skip slow VLM vision.",
            "Use --movie-fast-classifier to also skip Whisper/OCR/text evidence.",
            "Force old VLM only with: --movie-vision-source vlm",
        ])
    else:
        lines.extend([
            "Model: missing",
            f"Train it now: {commands['train_classifier']}",
            "After training, main Movie Mode auto will use it instead of slow VLM vision.",
        ])

    lines.extend([
        "",
        "Reality check: labels alone do not make the run smarter.",
        "The trained classifier is the first automatic judgement layer from your labels.",
    ])

    return lines


def write_next_steps_report(report):
    data_dir = Path(report["run_dir"]) / "data"
    json_path = data_dir / "movie_mode_next_steps.json"
    text_path = data_dir / "movie_mode_next_steps.txt"
    lines = format_next_steps(report)

    save_json(json_path, report)
    save_text(text_path, lines)

    return {
        "json_path": str(json_path),
        "text_path": str(text_path),
        "lines": lines,
    }


def print_movie_mode_next_steps(video_path, run_dir, max_label_items=300):
    report = build_next_steps_report(
        video_path=video_path,
        run_dir=run_dir,
        max_label_items=max_label_items,
    )
    output = write_next_steps_report(report)

    for line in output["lines"]:
        print(line)

    print(f"Saved next steps: {output['text_path']}")
    print(f"Saved next steps JSON: {output['json_path']}")
