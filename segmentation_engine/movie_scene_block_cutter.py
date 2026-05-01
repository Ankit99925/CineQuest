import json
import os
from segmentation_engine.clip_extractor import cut_clip


def cut_movie_scene_blocks(video_path, output_dir, data_dir):
    os.makedirs(output_dir, exist_ok=True)

    path = os.path.join(data_dir, "movie_scene_blocks.json")

    with open(path, "r", encoding="utf-8") as f:
        blocks = json.load(f)

    blocks = sorted(blocks, key=lambda x: x["safe_start"])

    for i, block in enumerate(blocks):
        start = int(block["safe_start"])
        end = int(block["safe_end"])

        if end <= start:
            continue

        filename = os.path.join(
            output_dir,
            f"movie_safe_{i}_{start}_{end}.mp4"
        )

        print(f"Cutting safe movie scene: {filename}")
        print(f"Estimated scene: {block.get('estimated_start')}–{block.get('estimated_end')}")
        print(f"Safe scene: {start}–{end}")

        cut_clip(video_path, start, end, filename)

    print(f"Movie safe clips saved to: {output_dir}")
