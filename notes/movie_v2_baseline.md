# Movie Mode V2 Baseline

Date: 2026-05-01

## Goal

Movie Mode should prioritize recall.

Success condition:
- All real cutscenes/story scenes must be present.
- False positives are acceptable.
- Cutscenes starting/ending in the middle are not acceptable.

## Current result

Test VOD length:
- ~15 minutes

Known real cutscenes:
- 3

Output:
- 7 movie_safe clips
- all 3 real cutscenes were captured
- some false positives remained
- some good clips had extra padding/garbage
- one cutscene had about 1.4 minutes of leading garbage, but the full cutscene was still included

Conclusion:
- This is the first working high-recall Movie Mode baseline.

## Active Movie Mode flow

guide.txt / guide.json
+ transcript.json
+ sampled visual frame context
→ movie_windows.json
→ movie_windows_visual.json
→ movie_metadata.json
→ movie_scene_blocks.json
→ clips/movie_safe/

## Current active files

segmentation_engine/movie_window_generator.py
segmentation_engine/movie_frame_sampler.py
segmentation_engine/movie_vision_analyzer.py
segmentation_engine/movie_scene_block_builder.py
segmentation_engine/movie_scene_block_cutter.py
segmentation_engine/ai_clip_scorer.py
segmentation_engine/clip_metadata.py
segmentation_engine/whisper_transcriber.py
main.py

## Old archived/unused Movie Mode files

segmentation_engine/legacy/movie_detector.py
segmentation_engine/legacy/movie_clip_extractor.py
segmentation_engine/legacy/ai_final_cutter.py

## Current output folder

clips/movie_safe/

Old outputs ignored:
- clips/movie/
- clips/movie_ai/

## Current model setup

Text judge:
- llama3.1

Vision:
- qwen2.5vl:3b
- 1 sampled frame per movie window
- resized frames

Reason:
- qwen2.5vl:7b failed due to memory/resource limits.

## Current scene block settings

Approx current target settings:

padding_before = 6 to 8
padding_after = 6 to 8
merge_gap = 2 to 4
min_ai_score = 7

Important:
- AI adjusted timestamps are not used for final cuts.
- AI is used for keep/reject/merge judgment.
- Code applies consistent padding and cuts movie_safe clips.

## Known weaknesses

- False positives from random dialogue.
- False positives from black screen/object interaction.
- Some scenes have too much leading/trailing garbage.
- Current vision is weak because only one frame per window is used.
- Merge logic is still mostly time-gap based.

## Next improvement target

Improve movie_scene_block_builder.py carefully:

1. Reject standalone black/fade windows unless they bridge strong story scenes.
2. Reject weak one-line dialogue/object barks.
3. Prevent weak windows from merging into strong cutscenes when they add large leading garbage.
4. Keep recall high: do not lose real cutscenes.
