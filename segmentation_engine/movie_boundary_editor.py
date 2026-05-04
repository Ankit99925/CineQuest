import json
import os
import re
import requests


OLLAMA_URL = "http://localhost:11434/api/generate"
TEXT_MODEL = "llama3.1"


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else []

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def load_text(path):
    if not path or not os.path.exists(path):
        return ""

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def normalize_scene_type(scene_type):
    scene_type = (scene_type or "unclear").strip()
    allowed_types = {
        "cutscene_dialogue",
        "cinematic_story",
        "story_transition",
        "reject_walkthrough_gameplay",
        "unclear",
    }

    if scene_type in allowed_types:
        return scene_type

    for part in scene_type.split("|"):
        candidate = part.strip()
        if candidate in allowed_types:
            return candidate

    return "unclear"


def compact_text(text, max_chars=5000):
    text = text or ""
    text = " ".join(text.split())

    if len(text) <= max_chars:
        return text

    return text[:max_chars] + "...[TRUNCATED]"


def extract_json(content):
    try:
        return json.loads(content)
    except Exception:
        pass

    try:
        start = content.index("{")
        end = content.rindex("}") + 1
        return json.loads(content[start:end])
    except Exception:
        return None


def ask_boundary_ai(prompt):
    payload = {
        "model": TEXT_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.1,
            "num_predict": 900,
        },
    }

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=240)
        response.raise_for_status()
        content = response.json().get("response", "")
        parsed = extract_json(content)

        if parsed is None:
            return {
                "keep": False,
                "scenes": [],
                "reason": f"AI JSON parse failed: {content[:300]}",
            }

        return parsed

    except Exception as e:
        return {
            "keep": False,
            "scenes": [],
            "reason": f"AI boundary request failed: {e}",
        }



def build_timeline_evidence(region, metadata_items):
    """
    Build chronological per-window evidence inside a broad story region.

    This lets the boundary editor reason about scene continuity instead of guessing
    from one compressed region summary.
    """
    source_indexes = set(region.get("source_window_indexes", []))
    region_start = safe_float(region.get("region_start", 0))
    region_end = safe_float(region.get("region_end", region_start))

    timeline = []

    for item in metadata_items:
        item_window_index = item.get("window_index", item.get("clip_index"))
        item_start = safe_float(item.get("start", 0))
        item_end = safe_float(item.get("end", item_start))

        in_source_indexes = item_window_index in source_indexes
        overlaps_region = item_end >= region_start and item_start <= region_end

        if not in_source_indexes and not overlaps_region:
            continue

        visual = item.get("visual_context") or {}
        visual_type = (
            visual.get("window_visual_type")
            or visual.get("scene_type")
            or "unknown"
        )

        timeline.append({
            "window_index": item_window_index,
            "start": round(item_start, 2),
            "end": round(item_end, 2),
            "duration": round(item_end - item_start, 2),
            "ai_keep": item.get("ai_keep"),
            "ai_score": item.get("ai_score"),
            "merge_with_next": item.get(
                "ai_merge_with_next",
                item.get("merge_with_next")
            ),
            "visual_type": visual_type,
            "subtitle_text": compact_text(item.get("subtitle_text", ""), 700),
            "whisper_text": compact_text(item.get("whisper_text", ""), 500),
            "ai_reason": compact_text(item.get("ai_reason", ""), 500),
        })

    timeline = sorted(timeline, key=lambda x: safe_float(x.get("start", 0)))

    return timeline



def build_boundary_prompt(region, guide_text, timeline_evidence=None):
    region_id = region.get("region_id", "unknown")
    region_start = safe_float(region.get("region_start", 0))
    region_end = safe_float(region.get("region_end", region_start))
    duration = round(region_end - region_start, 2)

    subtitle_text = compact_text(region.get("subtitle_text", ""), 2500)
    whisper_text = compact_text(region.get("whisper_text", ""), 1800)
    transcript_text = compact_text(region.get("transcript_text", ""), 3500)
    ai_reasons = compact_text(" | ".join(region.get("ai_reasons", [])), 2000)
    visual_types = region.get("visual_types", [])
    window_sources = region.get("window_sources", [])

    guide_excerpt = compact_text(guide_text, 4500)

    timeline_evidence = timeline_evidence or []
    timeline_json = compact_text(
        json.dumps(timeline_evidence, ensure_ascii=False, indent=2),
        9000
    )

    return f"""
You are the Movie Mode boundary editor for a game-aware video editor.

Your job:
Given one BROAD story region, decide whether it contains Movie Mode content.
If yes, return the actual scene boundary or boundaries inside the region.

IMPORTANT:
- The region is NOT the final clip.
- It may contain extra walking, gameplay, menu, tutorial, objective text, or filler.
- It may contain multiple story scenes.
- Return multiple scenes if needed.
- Reject walking gameplay dialogue unless it is clearly a directed story/cinematic scene.
- Dialogue alone is NOT enough.
- For Movie Mode, prefer cutscenes, cinematic dialogue, locked-camera story scenes, major character conversations, story transitions, and guide-relevant scenes.
- Normal player-controlled walking, exploration, navigation, combat, tutorial, objective movement, and casual walk-and-talk are usually Walkthrough Mode, not Movie Mode.
- Use guide context, subtitle OCR, Whisper, and visual types together.
- Subtitle OCR may contain mistakes.
- Whisper may be wrong when audio language is Japanese.
- If unsure, keep only if the region likely contains a real story/cutscene, but choose safe broader boundaries.
BOUNDARY STRICTNESS:
- Do NOT return the full region as one scene unless the entire region is clearly one continuous cutscene/story scene.
- If the region contains walking gameplay, exploration, combat, menu/tutorial, or objective movement, exclude those parts from the scene boundaries.
- If you cannot identify a reasonable start/end for a Movie Mode scene, reject the region.
- Prefer returning no scenes over returning the whole broad region.
- A scene should usually be shorter than the broad region.
- If the region contains multiple story moments, split them into multiple scenes.
- Do not include long walking gameplay just because dialogue continues.
- For normal walk-and-talk gameplay, reject unless it visually behaves like a directed story scene.
- Avoid editor_start == region_start and editor_end == region_end unless the whole region is clearly a continuous cutscene.
- If the best answer would be the whole region but the visual evidence includes gameplay/walking/menu/tutorial, reject instead.
- Do not create scenes longer than 120 seconds unless clearly justified as one continuous cutscene.


Region:
- region_id: {region_id}
- region_start: {region_start}
- region_end: {region_end}
- duration: {duration}
- window_sources: {window_sources}
- visual_types: {visual_types}

Guide context:
{guide_excerpt}

Subtitle OCR evidence:
{subtitle_text}

Whisper evidence:
{whisper_text}

Combined text evidence:
{transcript_text}

Chronological timeline evidence:
{timeline_json}

Previous AI window reasons:
{ai_reasons}


SCENE GROUPING RULES:
- If multiple returned scenes are part of the same continuous cutscene, conversation, or story sequence, give them the same scene_group.
- Set continues_to_next=true when the scene should be merged with the next returned scene.
- Do not split one continuous cutscene/conversation into separate final clips.
- Return multiple scenes only when they are clearly separate story moments.
- Only use different scene_group values for truly separate story moments.
- Menu/settings/gameplay fiddling should not be grouped with real story scenes.


INTERACTIVE STORY RULES:
- Do not reject a scene only because the player may have control.
- Some games contain interactive cutscenes, QTEs, scripted walking, forced slow-walk story scenes, or limited-control story scenes.
- Keep player-controlled moments only when they are clearly directed story content, guide-relevant, cinematic, or part of a major character conversation.
- Reject ordinary free-roam walking, menu/settings, exploration, navigation, combat filler, and gameplay filler even if subtitles/dialogue exist.
- If a region mixes story-interactive content with ordinary gameplay/menu filler, return only the story-interactive part.
- The key question is not “does the player have control?” The key question is “is this directed story content useful for Movie Mode?”


TIMELINE CONTINUITY RULES:
- Use Chronological timeline evidence as the main source for deciding scene continuity.
- Do not decide boundaries from the compressed subtitle/visual summary alone.
- If consecutive windows show the same cutscene, conversation, or story sequence continuing, return one larger scene covering the whole sequence.
- Do not split one continuous story scene into short 20–30 second fragments.
- If a window is the beginning/middle/end of the same story sequence, include it in the same scene_group.
- If timeline evidence shows menu/settings/free-roam gameplay after the story moment ends, stop the scene before that part.
- If timeline evidence shows the story started before the first subtitle line, expand the scene start earlier.
- For movie_safe, missing the beginning/end of a real cutscene is worse than including some extra padding.

Return ONLY valid JSON.

Schema:
{{
  "region_id": "{region_id}",
  "keep": true,
  "reason": "short reason",
  "scenes": [
    {{
      "editor_start": 0.0,
      "editor_end": 0.0,
      "scene_type": "cutscene_dialogue",
      "scene_group": "scene_001",
      "continues_to_next": false,
      "confidence": 0.0,
      "reason": "why this boundary is chosen"
    }}
  ]
}}

Rules:
- editor_start/editor_end must be absolute timestamps in seconds.
- editor_start must be >= {region_start}.
- editor_end must be <= {region_end}.
- If rejecting, use:
  {{
    "region_id": "{region_id}",
    "keep": false,
    "reason": "why rejected",
    "scenes": []
  }}
- Do not return markdown.
- Do not explain outside JSON.
"""


def clamp_scene(scene, region_start, region_end):
    start = safe_float(scene.get("editor_start", region_start), region_start)
    end = safe_float(scene.get("editor_end", region_end), region_end)

    start = max(region_start, min(start, region_end))
    end = max(region_start, min(end, region_end))

    if end <= start:
        return None

    duration = end - start
    region_duration = max(region_end - region_start, 0.01)

    start_delta = abs(start - region_start)
    end_delta = abs(end - region_end)

    # Detect lazy "whole broad region = final scene" output.
    # This is proportional, not based on a fixed duration like 90s.
    almost_full_region = (
        start_delta <= max(1.0, region_duration * 0.02)
        and end_delta <= max(1.0, region_duration * 0.02)
    )

    confidence = safe_float(scene.get("confidence", 0))
    reason = (scene.get("reason", "") or "").lower()
    scene_type = normalize_scene_type(scene.get("scene_type", "unclear"))

    continuous_claim = any(word in reason for word in [
        "continuous",
        "entire",
        "whole",
        "full scene",
        "one scene",
        "single scene",
        "uninterrupted",
        "same conversation",
        "same cutscene",
    ])

    allowed_types = {
        "cutscene_dialogue",
        "cinematic_story",
        "story_transition",
    }

    # Reject lazy full-region output unless AI strongly justifies it.
    if almost_full_region:
        if scene_type not in allowed_types:
            return None

        if confidence < 0.80:
            return None

        if not continuous_claim:
            return None

    return {
        "editor_start": round(start, 2),
        "editor_end": round(end, 2),
        "duration": round(duration, 2),
        "scene_type": scene_type,
        "scene_group": scene.get("scene_group", ""),
        "continues_to_next": bool(scene.get("continues_to_next", False)),
        "confidence": confidence,
        "reason": scene.get("reason", ""),
    }


def region_is_likely_story(region):
    scores = [safe_float(score) for score in region.get("ai_scores", [])]
    visual_types = set(region.get("visual_types", []))

    if any(v in {"cutscene_dialogue", "cinematic_story", "story_transition"} for v in visual_types):
        return True

    if scores and max(scores) >= 7:
        return True

    return False


def make_fallback_scene(region, reason):
    region_start = safe_float(region.get("region_start", 0))
    region_end = safe_float(region.get("region_end", region_start))

    if region_end <= region_start:
        return None

    return {
        "editor_start": round(region_start, 2),
        "editor_end": round(region_end, 2),
        "duration": round(region_end - region_start, 2),
        "scene_type": "cinematic_story",
        "scene_group": "fallback_scene_001",
        "continues_to_next": False,
        "confidence": 0.55,
        "reason": reason,
        "source": "deterministic_boundary_fallback",
    }



def edit_movie_region_boundaries(data_dir, guide_path):
    regions_path = os.path.join(data_dir, "movie_story_regions.json")
    metadata_path = os.path.join(data_dir, "movie_metadata.json")
    output_path = os.path.join(data_dir, "movie_boundary_edits.json")

    regions = load_json(regions_path, [])
    metadata_items = load_json(metadata_path, [])
    guide_text = load_text(guide_path)

    edits = []

    for region in regions:
        region_id = region.get("region_id", "unknown")
        region_start = safe_float(region.get("region_start", 0))
        region_end = safe_float(region.get("region_end", region_start))

        print(f"Editing boundaries for {region_id}: {region_start}-{region_end}")

        timeline_evidence = build_timeline_evidence(region, metadata_items)
        prompt = build_boundary_prompt(region, guide_text, timeline_evidence)
        result = ask_boundary_ai(prompt)

        keep = bool(result.get("keep", False))
        scenes = []

        if keep:
            for scene in result.get("scenes", []):
                clamped = clamp_scene(scene, region_start, region_end)
                if clamped:
                    scenes.append(clamped)

        if not scenes and region_is_likely_story(region):
            fallback_reason = (
                "Boundary AI failed or returned no usable scenes; "
                "kept broad region for safe Pass 1 fallback. "
                f"AI reason: {result.get('reason', '')}"
            )
            fallback_scene = make_fallback_scene(region, fallback_reason)

            if fallback_scene:
                keep = True
                scenes.append(fallback_scene)

        # Safety: if AI says keep but returns no valid scenes and no fallback exists, reject.
        if keep and not scenes:
            keep = False

        edits.append({
            "region_id": region_id,
            "region_start": region_start,
            "region_end": region_end,
            "keep": keep,
            "reason": result.get("reason", ""),
            "scenes": scenes,
            "source_window_indexes": region.get("source_window_indexes", []),
            "window_sources": region.get("window_sources", []),
            "not_final_clip": True,
        })

    save_json(output_path, edits)

    print(f"Movie boundary edits saved: {output_path}")
    print(f"Boundary edit regions: {len(edits)}")

    return edits
