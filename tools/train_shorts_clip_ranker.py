import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.shorts_clip_ranker import (
    DEFAULT_SHORTS_RANKER_MODEL,
    DEFAULT_SHORTS_RANKER_REPORT,
    train_shorts_clip_ranker,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--model-out", default=DEFAULT_SHORTS_RANKER_MODEL)
    parser.add_argument("--report-out", default=DEFAULT_SHORTS_RANKER_REPORT)
    parser.add_argument("--test-size", type=float, default=0.25)
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    report = train_shorts_clip_ranker(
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
    print(f"Label counts: {report['label_counts']}")
    print(f"Holdout accuracy: {report['accuracy']:.2%}")
    print("Confusion matrix labels: [bad, good]")

    for row in report["confusion_matrix"]:
        print("  ", row)


if __name__ == "__main__":
    main()
