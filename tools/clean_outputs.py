import argparse
import json
import shutil
from pathlib import Path


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
MEDIA_DIR_NAMES = {
    "clips",
    "ocr",
    "shorts_ai_frames",
    "movie_frames",
    "movie_window_frames",
    "movie_label_frames",
    "frames",
    "keyframes",
}


def load_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def item_key(item, index):
    return item.get("clip_id") or item.get("id") or f"short_{index:03d}"


def path_size(path):
    path = Path(path)

    if not path.exists():
        return 0

    if path.is_file():
        return path.stat().st_size

    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def human_size(size):
    value = float(size)

    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if value < 1024 or unit == "TB":
            return f"{value:.1f}{unit}"
        value /= 1024

    return f"{value:.1f}TB"


def run_has_review_data(run_dir):
    data_dir = Path(run_dir) / "data"
    review_files = [
        "shorts_clip_reviews.json",
        "movie_clip_reviews.json",
        "movie_label_items.json",
        "movie_label_reviews.json",
    ]

    for filename in review_files:
        data = load_json(data_dir / filename, None)

        if data:
            return True

    return False


def collect_shorts_review_records(runs_root):
    records = []

    for run_dir in sorted(Path(runs_root).iterdir()) if Path(runs_root).exists() else []:
        data_dir = run_dir / "data"

        if not data_dir.exists():
            continue

        reviews = load_json(data_dir / "shorts_clip_reviews.json", {})

        if not reviews:
            continue

        candidates = load_json(data_dir / "shorts_candidates.json", [])
        metadata = load_json(data_dir / "shorts_metadata.json", [])
        items = {}

        for index, item in enumerate(candidates):
            items[item_key(item, index)] = dict(item)

        for index, item in enumerate(metadata):
            key = item_key(item, index)
            merged = dict(items.get(key, {}))
            merged.update(item)
            items[key] = merged

        for key, review in sorted(reviews.items()):
            candidate = items.get(key)

            if not candidate:
                continue

            records.append({
                "run_dir": str(run_dir),
                "clip_id": key,
                "label": review.get("label"),
                "tags": review.get("tags", []),
                "review": review,
                "candidate": candidate,
            })

    return records


def export_shorts_reviews(project_root, manifest_path):
    runs_root = Path(project_root) / "outputs" / "runs"
    records = collect_shorts_review_records(runs_root)
    manifest = {
        "description": "Generated Shorts review/candidate data preserved from outputs/runs for model training.",
        "records": records,
    }
    write_json(manifest_path, manifest)
    return manifest


def collect_media_paths(run_dir):
    run_dir = Path(run_dir)
    paths = []

    for path in run_dir.rglob("*"):
        if not path.exists():
            continue

        if path.is_dir() and path.name in MEDIA_DIR_NAMES:
            paths.append(path)

    for path in run_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
            paths.append(path)

    unique = []
    seen = set()

    for path in sorted(paths, key=lambda p: (len(p.parts), str(p))):
        resolved = str(path)

        if resolved in seen:
            continue

        if any(parent in path.parents for parent in unique if parent.is_dir()):
            continue

        unique.append(path)
        seen.add(resolved)

    return unique


def plan_cleanup(project_root, remove_unreviewed_runs=False):
    runs_root = Path(project_root) / "outputs" / "runs"
    actions = []

    if not runs_root.exists():
        return actions

    for run_dir in sorted(path for path in runs_root.iterdir() if path.is_dir()):
        has_reviews = run_has_review_data(run_dir)

        if remove_unreviewed_runs and not has_reviews:
            actions.append({
                "path": run_dir,
                "kind": "remove_run_without_reviews",
                "size": path_size(run_dir),
            })
            continue

        for path in collect_media_paths(run_dir):
            actions.append({
                "path": path,
                "kind": "remove_generated_media",
                "size": path_size(path),
            })

    return actions


def apply_actions(actions):
    for action in actions:
        path = Path(action["path"])

        if not path.exists():
            continue

        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--apply", action="store_true", help="Actually delete planned files. Without this, only prints a dry run.")
    parser.add_argument("--remove-unreviewed-runs", action="store_true")
    parser.add_argument("--skip-export", action="store_true")
    parser.add_argument(
        "--manifest-out",
        default="datasets/generated_reviews/shorts_reviews_manifest.json",
    )
    args = parser.parse_args()

    project_root = Path(args.project_root)
    manifest_path = project_root / args.manifest_out

    if not args.skip_export:
        records = collect_shorts_review_records(project_root / "outputs" / "runs")
        print(f"Shorts review records to preserve: {len(records)}")
        print(f"Review manifest: {manifest_path}")

        if args.apply:
            write_json(manifest_path, {
                "description": "Generated Shorts review/candidate data preserved from outputs/runs for model training.",
                "records": records,
            })
            print("Review manifest written.")
        else:
            print("Dry run: review manifest not written.")

    actions = plan_cleanup(project_root, args.remove_unreviewed_runs)
    total_size = sum(action["size"] for action in actions)

    print(f"Cleanup actions: {len(actions)}")
    print(f"Space reclaimable: {human_size(total_size)}")

    for action in sorted(actions, key=lambda row: row["size"], reverse=True)[:80]:
        print(f"{human_size(action['size']):>9}  {action['kind']}  {action['path']}")

    if len(actions) > 80:
        print(f"... {len(actions) - 80} more actions")

    if args.apply:
        apply_actions(actions)
        print("Cleanup applied.")
    else:
        print("Dry run only. Add --apply to write the manifest and delete generated media.")


if __name__ == "__main__":
    main()
