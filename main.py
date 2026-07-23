import os
from pathlib import Path
from data_parser.text_parser import parse_txt_guide
from segmentation_engine.frame_extractor import extract_frames
from segmentation_engine.process_frames import process_frames, group_events
from segmentation_engine.save_events import save_events
from segmentation_engine.timeline_builder import build_timeline
from segmentation_engine.guide_matcher import match_timeline_to_guide
from segmentation_engine.mission_segment_builder import build_mission_segments
from segmentation_engine.mission_clip_extractor import cut_mission_clips
from segmentation_engine.shorts_detector import build_shorts_candidates
from segmentation_engine.shorts_clip_extractor import cut_shorts_clips
from segmentation_engine.shorts_ai_editor import (
    DEFAULT_SHORTS_EDITOR_MODEL,
    score_shorts_candidates_with_ai_editor,
)
from utils.run_utils import create_run_dir
from utils.video_chunker import split_video_into_chunks
from segmentation_engine.clip_metadata import build_clip_metadata
from segmentation_engine.ai_clip_scorer import score_metadata
from segmentation_engine.whisper_transcriber import transcribe_video
from segmentation_engine.audio_detector import (
    detect_audio_peaks,
    group_audio_events,
    save_audio_groups
)
from segmentation_engine.motion_detector import (
    detect_motion,
    group_motion_events,
    save_motion_groups,
)
from segmentation_engine.movie_window_generator import build_movie_windows
from segmentation_engine.movie_scene_block_cutter import cut_movie_scene_blocks
from segmentation_engine.movie_frame_sampler import sample_movie_window_frames
from segmentation_engine.movie_vision_analyzer import analyze_movie_windows_with_vision
from segmentation_engine.subtitle_ocr_timeline import build_subtitle_ocr_timeline
from segmentation_engine.movie_story_region_builder import build_movie_story_regions
from segmentation_engine.movie_boundary_editor import edit_movie_region_boundaries
from segmentation_engine.movie_scene_blocks_from_boundaries import build_movie_scene_blocks_from_boundaries
from segmentation_engine.movie_mode_guidance import print_movie_mode_next_steps
from segmentation_engine.movie_frame_classifier import (
    DEFAULT_CLASSIFIER_MODEL,
    classify_movie_windows_with_classifier,
)

import argparse
import shlex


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
    parser.add_argument("--movie-frames-per-window", type=int, default=None)
    parser.add_argument("--movie-window-size", type=float, default=None)
    parser.add_argument("--movie-window-step", type=float, default=None)
    parser.add_argument("--movie-label-items-max", type=int, default=300)
    parser.add_argument("--movie-safe-padding-before", type=float, default=None)
    parser.add_argument("--movie-safe-padding-after", type=float, default=20)
    parser.add_argument("--movie-refined-padding-before", type=float, default=2)
    parser.add_argument("--movie-refined-padding-after", type=float, default=3)
    parser.add_argument("--movie-vision-source", choices=["auto", "classifier", "vlm"], default="auto")
    parser.add_argument("--movie-classifier-model", default=DEFAULT_CLASSIFIER_MODEL)
    parser.add_argument("--movie-fast-classifier", action="store_true")
    parser.add_argument("--force-vision", action="store_true")
    parser.add_argument("--skip-movie-next-steps", action="store_true")
    parser.add_argument("--shorts-fast", action="store_true", help="Skip OCR/frame analysis; use motion + audio only.")
    parser.add_argument("--shorts-max-clips", type=int, default=None)
    parser.add_argument("--shorts-min-score", type=float, default=50)
    parser.add_argument("--shorts-min-candidates", type=int, default=None)
    parser.add_argument("--shorts-min-duration", type=float, default=12)
    parser.add_argument("--shorts-max-duration", type=float, default=179)
    parser.add_argument("--shorts-preferred-duration", type=float, default=60)
    parser.add_argument("--shorts-before-buffer", type=float, default=6)
    parser.add_argument("--shorts-after-buffer", type=float, default=8)
    parser.add_argument("--shorts-min-gap", type=float, default=20)
    parser.add_argument("--shorts-merge-gap", type=float, default=5)
    parser.add_argument("--shorts-context-gap", type=float, default=35)
    parser.add_argument("--no-shorts-sequences", action="store_true")
    parser.add_argument("--shorts-transcribe", action="store_true", help="Run Whisper before scoring Shorts candidates.")
    parser.add_argument("--shorts-whisper-model", default="base")
    parser.add_argument("--shorts-whisper-language", default="en", help="Whisper language code for Shorts transcripts; use empty string for auto.")
    parser.add_argument("--shorts-whisper-task", choices=["transcribe", "translate"], default="transcribe")
    parser.add_argument("--shorts-ai-score", action="store_true", help="Use local Ollama to score Shorts candidates.")
    parser.add_argument("--shorts-ai-editor", action="store_true", help="Use vision AI to judge shorts candidates before cutting.")
    parser.add_argument("--shorts-ai-editor-model", default=DEFAULT_SHORTS_EDITOR_MODEL)
    parser.add_argument("--shorts-ai-editor-frames", type=int, default=5)
    parser.add_argument("--shorts-ai-image-width", type=int, default=768)
    parser.add_argument("--shorts-ai-jpeg-quality", type=int, default=75)
    parser.add_argument("--shorts-ai-timeout", type=int, default=180)
    parser.add_argument("--shorts-ai-min-score", type=float, default=7)
    parser.add_argument("--shorts-ai-keep-only", action="store_true")
    parser.add_argument("--shorts-ai-apply-trim", action="store_true")
    parser.add_argument("--shorts-ranker-model", default="models/shorts_clip_ranker.joblib")
    parser.add_argument("--no-shorts-ranker", action="store_true")
    parser.add_argument("--split-only", action="store_true")
    parser.add_argument("--chunk-minutes", type=float, default=30)
    parser.add_argument("--chunk-output-dir", default="vod_chunks")
    parser.add_argument("--overwrite-chunks", action="store_true")
    
    args = parser.parse_args()
    video_path = args.video
    guide_path = args.guide

    if args.split_only:
        chunk_seconds = int(args.chunk_minutes * 60)
        print(f"Splitting video into {args.chunk_minutes:g}-minute chunks...")
        result = split_video_into_chunks(
            video_path=video_path,
            output_dir=args.chunk_output_dir,
            chunk_seconds=chunk_seconds,
            overwrite=args.overwrite_chunks,
        )

        if result["returncode"] != 0:
            print("Video split failed.")
            print(result["stderr"][-3000:])
            raise SystemExit(result["returncode"])

        print(f"Chunks folder: {result['output_dir']}")
        print(f"Chunks found: {len(result['chunks'])}")

        for chunk in result["chunks"]:
            print(f"  {chunk}")

        if result["chunks"]:
            first_chunk = result["chunks"][0]
            first_run = f"outputs/runs/manual_{Path(first_chunk).stem}"
            print("")
            print("Next label-data command for the first chunk:")
            print(
                "./venv/bin/python tools/build_movie_label_dataset.py "
                f"{shlex.quote(first_run)} --video {shlex.quote(first_chunk)} "
                "--every 5 --max-items 360 "
                "--no-existing-keyframes"
            )
            print("")
            print("Then label it:")
            print(f"./venv/bin/python tools/movie_label_server.py {shlex.quote(first_run)}")
            print("Browser: http://127.0.0.1:8765")

        print("Done.")
        return

    run_paths = create_run_dir(video_path)

    data_dir = run_paths["data_dir"]
    shorts_dir = run_paths["shorts_dir"]
    walkthrough_dir = run_paths["walkthrough_dir"]
    guide_path = prepare_guide(guide_path, data_dir)
    movie_safe_dir = os.path.join(run_paths["run_dir"], "clips", "movie_safe")
    movie_refined_dir = os.path.join(run_paths["run_dir"], "clips", "movie_refined")

    print(f"Run directory: {run_paths['run_dir']}")

    print(f"Mode: {args.mode}")

    frame_dir = os.path.join(data_dir, "ocr")

    fast_movie_classifier = args.mode == "movie" and args.movie_fast_classifier
    fast_shorts = args.mode == "shorts" and args.shorts_fast

    if fast_movie_classifier:
        if not os.path.exists(args.movie_classifier_model):
            raise FileNotFoundError(
                "Movie classifier model is missing. Train it first with:\n"
                "./venv/bin/python tools/train_movie_frame_classifier.py"
            )

        print(
            "Fast classifier Movie Mode: skipping OCR extraction, motion scan, "
            "audio, Whisper, subtitle OCR, VLM, text AI, and boundary LLM."
        )
    elif fast_shorts:
        print(
            "Fast Shorts Mode: skipping OCR extraction and timeline text. "
            "Using motion + audio evidence only."
        )
    else:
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
        shorts_max_duration = min(args.shorts_max_duration, 179)

        if args.shorts_max_duration > 179:
            print("Shorts max duration capped at 179s.")

        if fast_shorts:
            print("Detecting motion...")
            motion = detect_motion(video_path, interval=1)
            motion_groups = group_motion_events(motion)
            save_motion_groups(motion_groups, data_dir)

        print("Detecting audio...")
        peaks = detect_audio_peaks(video_path)
        audio_groups = group_audio_events(peaks)
        save_audio_groups(audio_groups, data_dir)

        if args.shorts_transcribe:
            print("Transcribing with Whisper for Shorts Mode...")
            transcribe_video(
                video_path,
                data_dir,
                model_name=args.shorts_whisper_model,
                language=args.shorts_whisper_language or None,
                task=args.shorts_whisper_task,
            )

        print("Building shorts candidates...")
        shorts_min_candidates = args.shorts_min_candidates

        if shorts_min_candidates is None:
            shorts_min_candidates = 8 if args.shorts_ai_editor else 0

        build_shorts_candidates(
            data_dir,
            min_duration=args.shorts_min_duration,
            max_duration=shorts_max_duration,
            preferred_duration=args.shorts_preferred_duration,
            before_buffer=args.shorts_before_buffer,
            after_buffer=args.shorts_after_buffer,
            max_candidates=args.shorts_max_clips,
            min_score=args.shorts_min_score,
            min_candidates=shorts_min_candidates,
            min_gap=args.shorts_min_gap,
            merge_gap=args.shorts_merge_gap,
            context_gap=args.shorts_context_gap,
            include_sequences=not args.no_shorts_sequences,
            ranker_model_path=None if args.no_shorts_ranker else args.shorts_ranker_model,
        )

        if args.shorts_ai_editor:
            print("Scoring shorts candidates with vision AI editor...")
            score_shorts_candidates_with_ai_editor(
                video_path=video_path,
                data_dir=data_dir,
                model=args.shorts_ai_editor_model,
                frames_per_clip=args.shorts_ai_editor_frames,
                image_width=args.shorts_ai_image_width,
                jpeg_quality=args.shorts_ai_jpeg_quality,
                timeout=args.shorts_ai_timeout,
                keep_only=args.shorts_ai_keep_only,
                min_score=args.shorts_ai_min_score,
                apply_trim=args.shorts_ai_apply_trim,
            )

        print("Cutting shorts clips...")
        cut_shorts_clips(video_path, shorts_dir, data_dir)

        build_clip_metadata(data_dir, shorts_dir, "shorts")

        if args.shorts_ai_score:
            print("Scoring shorts with AI...")
            score_metadata(data_dir, "shorts")
        else:
            print("Skipping Shorts AI scoring. Add --shorts-ai-score if you want local LLM ranking.")

    elif args.mode == "movie":
        if guide_path is None:
            raise ValueError("Movie/Story mode requires --guide path/to/guide.txt or guide.json")
        if not fast_movie_classifier:
            print("Detecting audio...")
            peaks = detect_audio_peaks(video_path)
            audio_groups = group_audio_events(peaks)
            save_audio_groups(audio_groups, data_dir)

            
            print("Transcribing with Whisper...")
            transcribe_video(video_path, data_dir, model_name="base")

            print("Building subtitle OCR timeline...")
            build_subtitle_ocr_timeline(
                video_path=video_path,
                data_dir=data_dir,
                sample_every=1.0,
                max_duration=None,
            )


        classifier_model_exists = os.path.exists(args.movie_classifier_model)
        planned_classifier = (
            fast_movie_classifier or
            args.movie_vision_source == "classifier"
            or (args.movie_vision_source == "auto" and classifier_model_exists)
        )
        movie_window_size = args.movie_window_size
        movie_window_step = args.movie_window_step
        movie_frames_per_window = args.movie_frames_per_window

        if movie_window_size is None:
            movie_window_size = 30 if planned_classifier else 45

        if movie_window_step is None:
            movie_window_step = 15 if planned_classifier else 30

        if movie_frames_per_window is None:
            movie_frames_per_window = 5 if planned_classifier else 3

        movie_safe_padding_before = args.movie_safe_padding_before

        if movie_safe_padding_before is None:
            movie_safe_padding_before = 20

        print("Building guide-aware movie windows...")
        build_movie_windows(
            data_dir,
            guide_path,
            video_path=video_path,
            window_size=movie_window_size,
            step=movie_window_step,
        )

        print("Sampling movie window frames...")
        sample_movie_window_frames(
            video_path,
            data_dir,
            frames_per_window=movie_frames_per_window,
        )

        use_classifier = (
            fast_movie_classifier or
            args.movie_vision_source == "classifier"
            or (args.movie_vision_source == "auto" and classifier_model_exists)
        )
        use_vlm = (
            args.movie_vision_source == "vlm"
            or (args.movie_vision_source == "auto" and not classifier_model_exists)
        )

        if args.movie_vision_source == "classifier" and not classifier_model_exists:
            raise FileNotFoundError(
                "Movie classifier model is missing. Train it first with:\n"
                "./venv/bin/python tools/train_movie_frame_classifier.py"
            )

        if use_classifier:
            print("Classifying movie windows with trained movie classifier...")
            classify_movie_windows_with_classifier(
                data_dir=data_dir,
                model_path=args.movie_classifier_model,
                activate=True,
            )

            if args.movie_vision_source == "auto":
                print("Skipping slow VLM vision because movie classifier model exists.")

        if use_vlm:
            print("Analyzing movie windows with vision...")
            analyze_movie_windows_with_vision(
                data_dir,
                force_reanalyze=args.force_vision,
            )

        print("Building metadata from movie visual windows...")
        build_clip_metadata(data_dir, movie_safe_dir, "movie")

        if use_classifier:
            print("Skipping slow text AI scorer and LLM boundary editor in classifier mode.")
        else:
            print("Scoring with AI...")
            score_metadata(data_dir, "movie")

            print("Building broad movie story regions...")
            build_movie_story_regions(data_dir)
            print("Editing movie region boundaries...")
            edit_movie_region_boundaries(data_dir, guide_path)

        print("Building movie scene blocks from evidence windows...")
        build_movie_scene_blocks_from_boundaries(
            data_dir,
            min_confidence=0.45,
            safe_padding_before=movie_safe_padding_before,
            safe_padding_after=args.movie_safe_padding_after,
            refined_padding_before=args.movie_refined_padding_before,
            refined_padding_after=args.movie_refined_padding_after,
        )

        print("Cutting safe movie scene blocks...")
        cut_movie_scene_blocks(
            video_path,
            movie_safe_dir,
            data_dir,
            blocks_filename="movie_scene_blocks_safe.json",
            filename_prefix="movie_safe",
        )

        print("Cutting refined movie scene blocks...")
        cut_movie_scene_blocks(
            video_path,
            movie_refined_dir,
            data_dir,
            blocks_filename="movie_scene_blocks_refined.json",
            filename_prefix="movie_refined",
        )

        if not args.skip_movie_next_steps:
            try:
                print_movie_mode_next_steps(
                    video_path=video_path,
                    run_dir=run_paths["run_dir"],
                    max_label_items=args.movie_label_items_max,
                )
            except Exception as exc:
                print(f"Movie next-step guidance failed: {exc}")

    print("Done.")


if __name__ == "__main__":
    main()
