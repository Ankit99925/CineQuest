import sys
from pathlib import Path

from segmentation_engine.subtitle_ocr_timeline import build_subtitle_ocr_timeline


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python tools/test_subtitle_ocr.py path/to/video.mp4 [max_duration_seconds]")
        print("")
        print("Examples:")
        print("  python tools/test_subtitle_ocr.py yakuza_test.mp4")
        print("  python tools/test_subtitle_ocr.py yakuza_test.mp4 300")
        sys.exit(1)

    video_path = sys.argv[1]

    # Default: test first 5 minutes only.
    max_duration = 300

    if len(sys.argv) >= 3:
        max_duration = float(sys.argv[2])

    data_dir = "outputs/subtitle_ocr_test/data"
    Path(data_dir).mkdir(parents=True, exist_ok=True)

    print("Running universal subtitle OCR timeline test...")
    print(f"Video: {video_path}")
    print(f"Max duration: {max_duration}s")
    print(f"Output: {data_dir}/subtitle_timeline.json")

    build_subtitle_ocr_timeline(
        video_path=video_path,
        data_dir=data_dir,
        sample_every=1.0,
        max_duration=max_duration,
    )

    print("")
    print("Done.")
    print("Check:")
    print("  outputs/subtitle_ocr_test/data/subtitle_timeline.json")


if __name__ == "__main__":
    main()
