# Episode Mode: audit, schema, and implementation roadmap

## Repository audit

The current `main.py` is a sequential mode dispatcher. All modes begin by making a timestamped run folder. The normal path extracts OCR frames, groups OCR events, scans motion, and builds an objective-oriented timeline. Walkthrough then matches OCR text to one guide and cuts mission segments. Shorts adds audio peaks, optionally Whisper and local AI, builds signal-centered windows, ranks them, and cuts every selected candidate. Movie adds Whisper, subtitle OCR, guide-aware sliding windows, sampled frames, a classifier or VLM, optional text/LLM scoring, deterministic scene blocks, and safe/refined clip cuts.

Relevant reusable files:

- `segmentation_engine/whisper_transcriber.py`: useful transcript adapter; Episode Mode changes the default from forced English to language auto-detection.
- `motion_detector.py` and the evidence aggregation in `shorts_detector.py`: useful broad activity signals. The old audio detector loads the entire track into memory, so Episode Mode uses a streaming equivalent.
- `subtitle_ocr_timeline.py`, `frame_extractor.py`, and `process_frames.py`: reusable later on selected change keyframes, not on every window.
- `guide_utils.py`, `guide_matcher.py`, and `data_parser/text_parser.py`: reusable guide parsing/matching foundations. The present matcher is keyword-based and should remain advisory.
- `clip_metadata.py`, Shorts scoring/review data, and Movie label datasets: useful feature and training-data sources after migration to stable candidate IDs.
- `movie_clip_review_server.py` and `shorts_clip_review_server.py`: proved that a dependency-free local review server is practical; the Episode UI uses the same pattern but streams one proxy instead of pre-cut clips.
- FFmpeg cutters, run folders, and the CLI conventions remain useful. Episode Mode uses one final filter/concat render directly from the original VOD.

Existing run results explain the quality ceiling. In the reviewed Yakuza Movie run, all four generated scenes were labeled `too_short_start`; its classifier also merged long runs into blocks of 280–790 seconds. In the reviewed Kingdom Come Shorts run, 21 candidates yielded ten `menu_loading` labels, only one `usable_with_edit`, and repeated notes that dialogue/cutscenes ended early. Motion, audio, transcript, and classifier evidence is finding activity, but candidate selection currently turns uncertain evidence directly into cuts.

## Reuse and isolation boundary

Keep Movie and Walkthrough callable as legacy/experimental modes, but do not feed their scene blocks or mission clips directly into Episode exports. Isolate these irreversible stages:

- `mission_segment_builder.py` → `mission_clip_extractor.py`
- Movie VLM/classifier decisions → story-region/boundary builders → scene-block cutters
- Shorts automatic selection → immediate clip cutting
- the current all-frame OCR path for long VODs
- simultaneous Whisper/Ollama execution and the 7B-dependent scorers

Their outputs can instead be imported later as evidence attached to a shared candidate. Human review status is the sole gate to an output timeline.

## Smallest shared-candidate refactor

The implemented vertical slice adds `segmentation_engine/episode_pipeline.py`, a dedicated `episode.py` command, and `tools/episode_review_server.py`. It leaves the dirty legacy dispatcher untouched. One stable analysis key covers source path/size/mtime, guide content, schema version, and analysis settings. The run owns a proxy and immutable evidence/candidates plus a separate mutable review document.

The first candidate generator intentionally creates full-coverage 45-second windows. This is conservative: weak windows are labeled `filler` suggestions but are never deleted, so poor Japanese transcription cannot make story footage disappear. Later signal-derived boundary refinement can split/merge these windows without changing the review contract.

## Candidate JSON schema (v1)

`data/event_candidates.json` is an array of immutable analysis records:

```json
{
  "id": "event_0007",
  "source_range": {"start": 315.0, "end": 360.0},
  "suggested_range": {"start": 315.0, "end": 360.0},
  "duration": 45.0,
  "labels": ["story", "progression"],
  "short_worthy": false,
  "importance": 74.2,
  "confidence": 0.61,
  "description": "Dialogue: ...; visual activity detected",
  "decision_suggestion": "keep",
  "decision_reason": "sustained dialogue; transcript overlaps a guide step",
  "transcript": {"text": "...", "segment_count": 8},
  "subtitle_ocr": {"text": "", "status": "not_run_in_vertical_slice"},
  "guide_match": {"guide_step_index": 12, "guide_step": "...", "matched_terms": ["captain"], "confidence": 0.4},
  "evidence": {"motion_group_count": 1, "max_motion_score": 44.0, "audio_group_count": 2, "max_audio_score": 910.0, "speech_ratio": 0.52},
  "duplicate_of": null,
  "ai": {"model": null, "status": "not_run", "raw": null}
}
```

`data/review_decisions.json` is mutable and suitable for future supervised training:

```json
{
  "schema_version": "1.0",
  "analysis_key": "...",
  "updated_at": "...",
  "decisions": {
    "event_0007": {
      "status": "keep",
      "trim_start": 319.4,
      "trim_end": 351.2,
      "labels": ["story", "emotional"],
      "short_worthy": true,
      "notes": "Strong reveal; remove entrance walk",
      "narration": "We finally found the captain.",
      "context_card": "After searching the lower city..."
    }
  },
  "episode_timeline": ["event_0007"],
  "shorts": []
}
```

Generated `episode_timeline.json` and `short_candidates.json` are derived views, never sources of truth.

## Phased plan

1. **Vertical slice (implemented):** cached 360p/480p proxy, auto-language Whisper base/small, bounded-memory audio, proxy motion, broad full-coverage candidates, guide hints, proxy review, Keep/Maybe/Reject, trims/categories/Short toggle/reordering, JSON persistence, three shared Short selections, and one FFmpeg render from the source.
2. **Candidate quality:** change-point thumbnails, selected-keyframe OCR, menu/loading/idle detectors, transcript/OCR fusion, overlap-aware split/merge, retry clusters, and import of useful Movie/Shorts evidence. Keep every detector advisory.
3. **Episode planner:** sequential 2B–4B quantized text model over compact candidate JSON, guide-order/missing-event report, target-duration budget, narration/context/title/chapter suggestions. Run it after Whisper has unloaded and store prompts/responses.
4. **Review UX:** waveform/timeline bands, thumbnail strip, real split/merge records, drag/drop ordering, proxy preview render, vertical crop controls, keyboard workflow, undo/history, and explicit suspicious-removal approval for Clean Session.
5. **Additional outputs:** Highlight Reel and Clean Session become alternate timelines over the same candidate/review store; Shorts performs vertical framing/render only for the three approved shared candidates. Legacy Movie/Walkthrough remain evidence producers until their value is demonstrated.

## Commands

```bash
./venv/bin/python episode.py analyze --video test_video.mp4 --guide guide.txt
./venv/bin/python tools/episode_review_server.py outputs/episode_runs/<run>
./venv/bin/python episode.py export outputs/episode_runs/<run>
```

Use `--proxy-height 360`, `--whisper-model base`, and blank `--language` for the lowest-resource default. Repeating the same analyze command reuses the stable run instead of creating a timestamped duplicate.
