import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_scene_block_cutter import cut_movie_scene_blocks

if len(sys.argv) < 3:
    print("Usage:")
    print("  python tools/cut_from_blocks.py path/to/video.mp4 outputs/runs/<run_name> [safe|refined|legacy]")
    sys.exit(1)

video_path = sys.argv[1]
run_dir = Path(sys.argv[2])
block_type = sys.argv[3] if len(sys.argv) >= 4 else "safe"

data_dir = str(run_dir / "data")

if block_type == "refined":
    output_dir = str(run_dir / "clips" / "movie_refined")
    blocks_filename = "movie_scene_blocks_refined.json"
    filename_prefix = "movie_refined"
elif block_type == "legacy":
    output_dir = str(run_dir / "clips" / "movie_safe")
    blocks_filename = "movie_scene_blocks.json"
    filename_prefix = "movie_safe"
else:
    output_dir = str(run_dir / "clips" / "movie_safe")
    blocks_filename = "movie_scene_blocks_safe.json"
    filename_prefix = "movie_safe"

Path(output_dir).mkdir(parents=True, exist_ok=True)

cut_movie_scene_blocks(
    video_path,
    output_dir,
    data_dir,
    blocks_filename=blocks_filename,
    filename_prefix=filename_prefix,
)
