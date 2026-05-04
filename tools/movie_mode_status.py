import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_mode_guidance import print_movie_mode_next_steps


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    parser.add_argument("--video", default="<source-video-path>")
    parser.add_argument("--movie-label-items-max", type=int, default=300)
    args = parser.parse_args()

    print_movie_mode_next_steps(
        video_path=args.video,
        run_dir=args.run_dir,
        max_label_items=args.movie_label_items_max,
    )


if __name__ == "__main__":
    main()
