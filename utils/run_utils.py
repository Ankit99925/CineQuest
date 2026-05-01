from pathlib import Path
from datetime import datetime


def create_run_dir(video_path):
    video_name = Path(video_path).stem
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    run_dir = Path("outputs") / "runs" / f"{timestamp}_{video_name}"

    data_dir = run_dir / "data"
    shorts_dir = run_dir / "clips" / "shorts"
    walkthrough_dir = run_dir / "clips" / "walkthrough"
    movie_dir = run_dir / "clips" / "movie"

    data_dir.mkdir(parents=True, exist_ok=True)
    shorts_dir.mkdir(parents=True, exist_ok=True)
    walkthrough_dir.mkdir(parents=True, exist_ok=True)
    movie_dir.mkdir(parents=True, exist_ok=True)

    return {
        "run_dir": str(run_dir),
        "data_dir": str(data_dir),
        "shorts_dir": str(shorts_dir),
        "walkthrough_dir": str(walkthrough_dir),
        "movie_dir": str(movie_dir),
    }
