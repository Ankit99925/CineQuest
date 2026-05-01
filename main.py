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
from segmentation_engine.clip_metadata import build_clip_metadata
from segmentation_engine.ai_clip_scorer import score_metadata
from segmentation_engine.whisper_transcriber import transcribe_video
from segmentation_engine.audio_detector import (
    detect_audio_peaks,
    group_audio_events,
    save_audio_groups
)
from segmentation_engine.movie_window_generator import build_movie_windows
from segmentation_engine.movie_scene_block_builder import build_movie_scene_blocks
from segmentation_engine.movie_scene_block_cutter import cut_movie_scene_blocks
from segmentation_engine.movie_frame_sampler import sample_movie_window_frames
from segmentation_engine.movie_vision_analyzer import analyze_movie_windows_with_vision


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
    parser.add_argument("--mode", choices=["walkthrough", "shorts", "movie"], default="walkthrough")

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
    movie_safe_dir = os.path.join(run_paths["run_dir"], "clips", "movie_safe")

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

        build_clip_metadata(data_dir, walkthrough_dir, "walkthrough")
        score_metadata(data_dir, "walkthrough")
        

    elif args.mode == "shorts":
        print("Detecting motion...")
        motion = detect_motion(video_path, interval=1)
        motion_groups = group_motion_events(motion)
        save_motion_groups(motion_groups, data_dir)

        print("Detecting audio...")
        # audio detector already saves internally 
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

        build_clip_metadata(data_dir, shorts_dir, "shorts")
        score_metadata(data_dir, "shorts")

    elif args.mode == "movie":
        if guide_path is None:
            raise ValueError("Movie/Story mode requires --guide path/to/guide.txt or guide.json")
        print("Detecting audio...")
        peaks = detect_audio_peaks(video_path)
        audio_groups = group_audio_events(peaks)
        save_audio_groups(audio_groups, data_dir)

        print("Transcribing with Whisper...")
        transcribe_video(video_path, data_dir, model_name="base")


        print("Building guide-aware movie windows...")
        build_movie_windows(data_dir, guide_path)

        print("Sampling movie window frames...")
        sample_movie_window_frames(video_path, data_dir, frames_per_window=3)

        print("Analyzing movie windows with vision...")
        analyze_movie_windows_with_vision(data_dir)

        print("Building metadata from movie visual windows...")
        build_clip_metadata(data_dir, movie_safe_dir, "movie")

        print("Scoring with AI...")
        score_metadata(data_dir, "movie")

        print("Building safe movie scene blocks...")
        build_movie_scene_blocks(
        data_dir,
        padding_before=6,
        padding_after=6,
        merge_gap=2,
        min_ai_score=7,
    )
        print("Cutting safe movie scene blocks...")
        cut_movie_scene_blocks(video_path, movie_safe_dir, data_dir)


    print("Done.")


if __name__ == "__main__":
    main()