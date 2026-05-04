import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_scene_block_cutter import cut_movie_scene_blocks
from segmentation_engine.movie_scene_blocks_from_boundaries import (
    build_movie_scene_blocks_from_boundaries,
)


def main():
    if len(sys.argv) < 3:
        print("Usage:")
        print("  python tools/refine_movie_blocks.py path/to/video.mp4 outputs/runs/<run_name> [sample_every_seconds]")
        sys.exit(1)

    video_path = sys.argv[1]
    run_dir = Path(sys.argv[2])
    sample_every = float(sys.argv[3]) if len(sys.argv) >= 4 else 3.0

    data_dir = str(run_dir / "data")
    output_dir = str(run_dir / "clips" / "movie_refined")
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    build_movie_scene_blocks_from_boundaries(
        data_dir,
        video_path=video_path,
        dense_refinement=True,
        dense_sample_every=sample_every,
    )

    cut_movie_scene_blocks(
        video_path,
        output_dir,
        data_dir,
        blocks_filename="movie_scene_blocks_refined.json",
        filename_prefix="movie_refined",
    )


if __name__ == "__main__":
    main()
