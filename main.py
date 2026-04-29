import os
from pathlib import Path
from data_parser.text_parser import parse_txt_guide
from segmentation_engine.frame_extractor import extract_frames
from segmentation_engine.process_frames import process_frames, group_events
from segmentation_engine.save_events import save_events
from segmentation_engine.motion_detector import detect_motion, group_motion_events, save_motion_groups
from segmentation_engine.timeline_builder import build_timeline
from segmentation_engine.guide_matcher import match_timeline_to_guide
from segmentation_engine.mission_segment_builder import build_mission_segments
from segmentation_engine.mission_clip_extractor import cut_mission_clips
from segmentation_engine.shorts_detector import build_shorts_candidates
from segmentation_engine.shorts_clip_extractor import cut_shorts_clips
from utils.run_utils import create_run_dir

import argparse


def prepare_guide(guide_path, data_dir):
    if guide_path is None:
        return None

    guide_path = Path(guide_path)

    if guide_path.suffix.lower() == ".json":
        return str(guide_path)

    if guide_path.suffix.lower() == ".txt":
        output_path = Path(data_dir) / "guide.json"
        parse_txt_guide(guide_path, output_path)
        return str(output_path)

    raise ValueError("Guide must be a .json or .txt file")    


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["walkthrough", "shorts"], default="walkthrough")

    parser.add_argument("--video", required=True, help="Path to input video")
    parser.add_argument("--guide", default=None, help="Path to guide JSON or TXT")
    
    args = parser.parse_args()
    video_path = args.video
    guide_path = args.guide

    run_paths = create_run_dir(video_path)

    data_dir = run_paths["data_dir"]
    shorts_dir = run_paths["shorts_dir"]
    walkthrough_dir = run_paths["walkthrough_dir"]
    guide_path = prepare_guide(guide_path, data_dir)

    print(f"Run directory: {run_paths['run_dir']}")

    print(f"Mode: {args.mode}")

    frame_dir = os.path.join(data_dir, "ocr")

    print("Step 0: Extracting frames...")
    extract_frames(video_path, frame_dir)

    # Step 1
    data = process_frames(frame_dir)
    events = group_events(data)
    save_events(events, data_dir)

    # Step 2
    motion = detect_motion(video_path, interval=1)
    motion_groups = group_motion_events(motion)
    save_motion_groups(motion_groups, data_dir)

    # Step 3
    build_timeline(data_dir)

    # Step 4 (mode-based)
    if args.mode == "walkthrough":
        print("Matching guide...")
        if guide_path is None:
            raise ValueError("Walkthrough mode requires --guide path/to/guide.json")
        match_timeline_to_guide(guide_path, data_dir)

        print("Building mission segments...")
        build_mission_segments(data_dir)

        print("Cutting mission walkthrough clips...")
        cut_mission_clips(video_path, walkthrough_dir, data_dir)

    elif args.mode == "shorts":
        print("Detecting motion...")
        motion = detect_motion(video_path, interval=1)
        motion_groups = group_motion_events(motion)
        save_motion_groups(motion_groups, data_dir)

        print("Detecting audio...")
        # audio detector already saves internally
        from segmentation_engine.audio_detector import detect_audio_peaks, group_audio_events, save_audio_groups
        peaks = detect_audio_peaks(video_path)
        audio_groups = group_audio_events(peaks)
        save_audio_groups(audio_groups, data_dir)

        print("Processing OCR...")
        data = process_frames(frame_dir)
        events = group_events(data)
        save_events(events, data_dir)

        print("Building shorts candidates...")
        build_shorts_candidates(data_dir)

        print("Cutting shorts clips...")
        cut_shorts_clips(video_path, shorts_dir, data_dir)

    print("Done.")


if __name__ == "__main__":
    main()