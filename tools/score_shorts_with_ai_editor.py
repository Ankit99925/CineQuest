import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.shorts_ai_editor import (
    DEFAULT_SHORTS_EDITOR_MODEL,
    score_shorts_candidates_with_ai_editor,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir")
    parser.add_argument("--video", required=True)
    parser.add_argument("--model", default=DEFAULT_SHORTS_EDITOR_MODEL)
    parser.add_argument("--frames", type=int, default=5)
    parser.add_argument("--image-width", type=int, default=768)
    parser.add_argument("--jpeg-quality", type=int, default=75)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--min-score", type=float, default=7)
    parser.add_argument("--keep-only", action="store_true")
    parser.add_argument("--apply-trim", action="store_true")
    args = parser.parse_args()

    data_dir = Path(args.run_dir) / "data"
    score_shorts_candidates_with_ai_editor(
        video_path=args.video,
        data_dir=data_dir,
        model=args.model,
        frames_per_clip=args.frames,
        image_width=args.image_width,
        jpeg_quality=args.jpeg_quality,
        timeout=args.timeout,
        keep_only=args.keep_only,
        min_score=args.min_score,
        apply_trim=args.apply_trim,
    )


if __name__ == "__main__":
    main()
