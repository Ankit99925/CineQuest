import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_frame_classifier import (
    DEFAULT_CLASSIFIER_MODEL,
    classify_movie_windows_with_classifier,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name> or outputs/runs/<run_name>/data")
    parser.add_argument("--model", default=DEFAULT_CLASSIFIER_MODEL)
    parser.add_argument("--no-activate", action="store_true")
    args = parser.parse_args()

    path = Path(args.run_dir)
    data_dir = path if path.name == "data" else path / "data"

    if not data_dir.exists():
        print(f"Missing data dir: {data_dir}")
        raise SystemExit(1)

    classify_movie_windows_with_classifier(
        data_dir=data_dir,
        model_path=args.model,
        activate=not args.no_activate,
    )


if __name__ == "__main__":
    main()
