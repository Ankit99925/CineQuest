"""Cinequest Episode Mode command line entry point."""

import argparse
import shlex

from segmentation_engine.episode_pipeline import analyze_episode, export_episode


def main():
    parser = argparse.ArgumentParser(description="Human-assisted Gameplay VOD Condenser")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser("analyze", help="Create/reuse shared Episode analysis")
    analyze.add_argument("--video", required=True)
    analyze.add_argument("--guide", required=True)
    analyze.add_argument("--run-dir", default=None)
    analyze.add_argument("--proxy-height", type=int, choices=[360, 480], default=480)
    analyze.add_argument("--whisper-model", choices=["base", "small"], default="base")
    analyze.add_argument("--language", default="", help="Whisper language code; blank auto-detects")
    analyze.add_argument("--window-seconds", type=int, default=45)

    export = subparsers.add_parser("export", help="Render only approved timeline clips")
    export.add_argument("run_dir")
    export.add_argument("--output", default=None)

    args = parser.parse_args()
    if args.command == "analyze":
        run_dir = analyze_episode(
            args.video, args.guide, run_dir=args.run_dir,
            proxy_height=args.proxy_height, whisper_model=args.whisper_model,
            language=args.language or None, window_seconds=args.window_seconds,
        )
        print("\nReview broad candidates:")
        print(f"./venv/bin/python tools/episode_review_server.py {shlex.quote(str(run_dir))}")
        print("Browser: http://127.0.0.1:8765")
        print("Nothing is exported unless you explicitly mark it Keep.")
    else:
        output, shorts = export_episode(args.run_dir, args.output)
        print(f"Episode exported: {output}")
        print(f"Short candidates selected from the same analysis: {len(shorts)}")


if __name__ == "__main__":
    main()
