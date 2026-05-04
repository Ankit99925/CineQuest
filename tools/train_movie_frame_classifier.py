import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_frame_classifier import (
    DEFAULT_CLASSIFIER_MODEL,
    DEFAULT_CLASSIFIER_REPORT,
    train_movie_frame_classifier,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--model-out", default=DEFAULT_CLASSIFIER_MODEL)
    parser.add_argument("--report-out", default=DEFAULT_CLASSIFIER_REPORT)
    parser.add_argument("--test-size", type=float, default=0.2)
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    report = train_movie_frame_classifier(
        project_root=args.project_root,
        model_path=args.model_out,
        report_path=args.report_out,
        test_size=args.test_size,
        random_state=args.random_state,
    )

    print(f"Model saved: {report['model_path']}")
    print(f"Report saved: {args.report_out}")
    print(f"Examples used: {report['examples_used']}")
    print(f"Train/test: {report['train_count']}/{report['test_count']}")
    print(f"Training counts: {report['training_counts']}")
    print(f"Label counts: {report['label_counts']}")
    print(f"Holdout accuracy: {report['accuracy']:.2%}")
    print("Confusion matrix labels:", report["confusion_matrix"]["labels"])

    for row in report["confusion_matrix"]["matrix"]:
        print("  ", row)


if __name__ == "__main__":
    main()
