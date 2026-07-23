import json
import os
import subprocess
from pathlib import Path


def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def ensure_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)


def extract_frame(video_path, timestamp, output_path):
    cmd = [
    "ffmpeg",
    "-y",
    "-ss", str(timestamp),
    "-i", video_path,
    "-frames:v", "1",
    "-vf", "scale=512:-1",
    "-q:v", "5",
    output_path
    ]

    subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False
    )


def sample_movie_window_frames(video_path, data_dir, frames_per_window=3):
    """
    Samples visual keyframes for each movie window.

    Output:
      data/movie_keyframes/window_000/start.jpg
      data/movie_keyframes/window_000/middle.jpg
      data/movie_keyframes/window_000/end.jpg

      data/movie_frame_samples.json
    """
    windows_path = os.path.join(data_dir, "movie_windows.json")
    windows = load_json(windows_path)

    keyframes_root = os.path.join(data_dir, "movie_keyframes")
    ensure_dir(keyframes_root)

    samples = []

    for i, win in enumerate(windows):
        start = float(win["start"])
        end = float(win["end"])
        duration = max(0.1, end - start)

        frames_per_window = max(1, int(frames_per_window or 1))

        # Avoid exact end frame because ffmpeg can fail if timestamp is too close to clip end.
        if frames_per_window <= 1:
            timestamps = [
                start + duration * 0.5,
            ]
            labels = ["middle"]
        elif frames_per_window == 2:
            timestamps = [
                start + duration * 0.35,
                end - min(2.0, duration * 0.15),
            ]
            labels = ["middle", "end"]
        elif frames_per_window == 3:
            timestamps = [
                start + min(2.0, duration * 0.15),
                start + duration * 0.5,
                end - min(2.0, duration * 0.15),
            ]
            labels = ["start", "middle", "end"]
        else:
            edge_margin = min(2.0, duration * 0.15)
            first = start + edge_margin
            last = end - edge_margin
            step = (last - first) / (frames_per_window - 1)
            timestamps = [
                first + step * frame_index
                for frame_index in range(frames_per_window)
            ]
            labels = [
                f"frame_{frame_index:02d}"
                for frame_index in range(frames_per_window)
            ]

        window_dir = os.path.join(keyframes_root, f"window_{i:03d}")
        ensure_dir(window_dir)

        frame_items = []

        for label, ts in zip(labels, timestamps):
            output_path = os.path.join(window_dir, f"{label}.jpg")
            extract_frame(video_path, round(ts, 2), output_path)

            frame_items.append({
                "label": label,
                "timestamp": round(ts, 2),
                "path": output_path
            })

        samples.append({
            "window_index": i,
            "start": win["start"],
            "end": win["end"],
            "frames": frame_items
        })

    output_path = os.path.join(data_dir, "movie_frame_samples.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(samples, f, indent=4, ensure_ascii=False)

    print(f"Movie frame samples saved: {output_path}")
    return samples
