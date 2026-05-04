import subprocess
from pathlib import Path


def split_video_into_chunks(
    video_path,
    output_dir="vod_chunks",
    chunk_seconds=1800,
    overwrite=False,
):
    video_path = Path(video_path)
    output_dir = Path(output_dir)

    if not video_path.exists():
        raise FileNotFoundError(f"Missing video: {video_path}")

    if chunk_seconds <= 0:
        raise ValueError("chunk_seconds must be greater than 0")

    output_dir.mkdir(parents=True, exist_ok=True)
    output_pattern = output_dir / f"{video_path.stem}_part_%03d{video_path.suffix}"

    before = set(output_dir.glob(f"{video_path.stem}_part_*{video_path.suffix}"))

    cmd = [
        "ffmpeg",
        "-y" if overwrite else "-n",
        "-i", str(video_path),
        "-map", "0",
        "-c", "copy",
        "-f", "segment",
        "-segment_time", str(int(chunk_seconds)),
        "-reset_timestamps", "1",
        str(output_pattern),
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )

    chunks = sorted(output_dir.glob(f"{video_path.stem}_part_*{video_path.suffix}"))
    created = [path for path in chunks if overwrite or path not in before]

    return {
        "command": cmd,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "output_dir": str(output_dir),
        "output_pattern": str(output_pattern),
        "chunks": [str(path) for path in chunks],
        "created_chunks": [str(path) for path in created],
    }
