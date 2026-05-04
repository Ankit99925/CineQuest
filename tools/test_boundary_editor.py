import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from segmentation_engine.movie_boundary_editor import edit_movie_region_boundaries
from segmentation_engine.movie_scene_blocks_from_boundaries import build_movie_scene_blocks_from_boundaries

if len(sys.argv) < 3:
    print("Usage:")
    print("  python tools/test_boundary_editor.py outputs/runs/<run_name>/data guide.txt")
    sys.exit(1)

data_dir = sys.argv[1]
guide_path = sys.argv[2]

edit_movie_region_boundaries(data_dir, guide_path)
build_movie_scene_blocks_from_boundaries(
    data_dir,
    min_confidence=0.45,
)
