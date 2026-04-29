import json
import os
from segmentation_engine.clip_extractor import cut_clip


def load_movie_candidates(data_dir):
    path = os.path.join(data_dir, "movie_candidates.json")

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def cut_movie_clips(video_path, output_dir, data_dir):
    os.makedirs(output_dir, exist_ok=True)

    candidates = load_movie_candidates(data_dir)

    for i, item in enumerate(candidates):
        start_time = item["start"]
        end_time = item["end"]

        filename = os.path.join(
            output_dir,
            f"movie_{i}_{start_time}_{end_time}.mp4"
        )

        print(f"Cutting movie clip: {filename}")
        print(f"Reason: {item.get('text', '')}")

        cut_clip(video_path, start_time, end_time, filename)
