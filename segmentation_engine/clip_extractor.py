import subprocess
import os


def cut_clip(video_path, start_time, end_time, output_name):

    output_path = output_name

    command = [
        "ffmpeg",
        "-y",
        "-ss", str(start_time),
        "-to", str(end_time),
        "-i", video_path,
        "-c", "copy",
        output_path
    ]

    subprocess.run(command, check=True)
    print(f"Clip saved: {output_path}")


