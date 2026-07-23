import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_scene_blocks_from_boundaries import (
    build_movie_scene_blocks_from_boundaries,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name> or outputs/runs/<run_name>/data")
    parser.add_argument("--safe-padding-before", type=float, default=20)
    parser.add_argument("--safe-padding-after", type=float, default=20)
    parser.add_argument("--refined-padding-before", type=float, default=2)
    parser.add_argument("--refined-padding-after", type=float, default=3)
    parser.add_argument(
        "--allow-sparse-refinement",
        action="store_true",
        help="Allow sparse frame evidence to trim refined clips. Usually unsafe.",
    )
    args = parser.parse_args()

    path = Path(args.run_dir)
    data_dir = path if path.name == "data" else path / "data"

    if not data_dir.exists():
        print(f"Missing data dir: {data_dir}")
        sys.exit(1)

    build_movie_scene_blocks_from_boundaries(
        str(data_dir),
        safe_padding_before=args.safe_padding_before,
        safe_padding_after=args.safe_padding_after,
        refined_padding_before=args.refined_padding_before,
        refined_padding_after=args.refined_padding_after,
        allow_sparse_refinement=args.allow_sparse_refinement,
    )


if __name__ == "__main__":
    main()
