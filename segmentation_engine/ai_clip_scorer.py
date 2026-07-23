import json
import os
import requests

MODEL = "llama3.1"
OLLAMA_URL = "http://localhost:11434/api/generate"


def ask_ollama(prompt):
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json"
    }

    response = requests.post(OLLAMA_URL, json=payload, timeout=120)
    response.raise_for_status()

    data = response.json()
    return data.get("response", "")

def load_guide_context(data_dir):
    guide_path = os.path.join(data_dir, "guide.json")

    if not os.path.exists(guide_path):
        return "No guide context available."

    with open(guide_path, "r", encoding="utf-8") as f:
        guide = json.load(f)

    return json.dumps(guide, ensure_ascii=False)[:6000]


def build_prompt(item, guide_context):
    if item.get("mode") == "shorts":
        return build_shorts_prompt(item)

    start = item.get("start")
    end = item.get("end")
    visual_context = item.get("visual_context", {})

    return f"""
You are an AI video editor helping extract Movie/Story Mode scenes from gameplay footage.

IMPORTANT GOAL:
The goal is NOT to create final tight edits.
The goal is to identify complete story/cutscene/dialogue scene blocks for later human review.

False positives are acceptable.
Missing or cutting real cutscenes is NOT acceptable.

Clip metadata:
Mode: {item.get("mode")}
Start: {start}
End: {end}
Duration: {item.get("duration")}
OCR/Text: {item.get("text") or "No OCR text"}
Transcript: {item.get("transcript_text") or "No dialogue detected"}
Audio score: {item.get("audio_score")}
Motion score: {item.get("motion_score")}
Rule score: {item.get("final_score")}

Guide context:
{guide_context}

Transcript dialogue:
{item.get("transcript_text") or "No dialogue detected"}

Visual context:
{json.dumps(visual_context, ensure_ascii=False)}

CORE JUDGMENT RULES:
- Use the guide as the REQUIRED story context.
- Use the transcript as the PRIMARY video evidence.
- Judge whether this clip may contain part of a story scene, cutscene, important dialogue, quest dialogue, or scene transition.
- For Movie Mode, prioritize catching full story/cutscene/dialogue scenes.
- If this clip may be part of a larger cutscene or story scene, keep it.
- If this clip seems like the beginning, middle, or end of a cutscene, keep it.
- If dialogue connects to the guide/story/quest progression, keep it.
- If the clip has meaningful character interaction, keep it.
- If unsure but it may contain a cutscene, story dialogue, or a larger story scene, keep it.

REJECTION RULES:
- Reject only when it is clearly filler.
- Reject random walking with no story/dialogue value.
- Reject menu, inventory, map, settings, loading-only screens.
- Reject clear repeated Whisper hallucination.
- Reject one-line object interaction barks unless they may connect to a larger cutscene/story moment.
- Reject trivial lines that do not connect to story, guide, quest, character interaction, or scene progression.
- Do NOT reject a clip only because it has extra gameplay padding.
- Do NOT reject a clip only because the start/end is not perfect.

TIMESTAMP RULES:
- Do NOT make tight timestamp edits.
- Your role is keep/reject/merge judgment, not final trimming.
- Keep adjusted_start equal to the original Start unless there is an obvious error.
- Keep adjusted_end equal to the original End unless there is an obvious error.
- Never shorten a clip aggressively.
- Never cut off active dialogue or cutscene content.
- Prefer extra padding over missing story content.

MERGE RULES:
- Set merge_with_next=true if this clip likely continues into the next scene/window.
- Set merge_with_next=true if the clip feels incomplete.
- Set merge_with_next=true if dialogue/story seems to continue.
- Set merge_with_next=true if this looks like a cutscene fragment rather than a full scene.
- Set merge_with_next=false if the clip feels like a complete independent scene.

SCORING RULES:
- Score 8–10: strong story/cutscene/dialogue scene or likely important guide-related scene.
- Score 6–7: possible story scene, uncertain but worth keeping for review.
- Score 3–5: weak, probably filler, but may have minor relevance.
- Score 0–2: clear filler, hallucination, menu, random gameplay, or meaningless transcript.
- For this high-recall Movie Mode, keep=true is allowed for score 6 or higher.
- If unsure but it may contain real story/cutscene content, use keep=true with score 6 or 7.

VISUAL RULES:
- Use visual context to distinguish full cutscene/dialogue scenes from gameplay, menus, black screens, and object interaction.
- If visual_context.window_visual_type is cutscene_dialogue, favor keeping.
- If visual_context.window_visual_type is menu_inventory_map, reject unless transcript clearly proves a story cutscene.
- If visual_context.window_visual_type is object_interaction, keep only if transcript/guide suggests it begins or ends a larger story scene.
- If visual_context shows black/fade/loading, treat it as possible scene transition, not automatically filler.
- If visual evidence and transcript disagree, mark reason clearly.
- If visual_context.window_visual_type is black_fade_loading and the transcript is weak, vague, or short, reject it as a standalone clip.
- Keep black/fade/loading only when it clearly bridges two strong story/cutscene windows.
- Do not keep a black/fade/loading window by itself just because it may be a transition.
- Do NOT keep a window only because subtitles/dialogue exist.
- Reject walk-and-talk gameplay unless it is clearly a directed story scene or major character interaction.
- Dialogue during normal player-controlled walking, exploration, navigation, combat, tutorial, or objective movement is usually Walkthrough Mode, not Movie Mode.
- For Movie Mode, prefer cinematic scenes, cutscenes, locked-camera dialogue, major character conversations, and story transitions.
- If visual context says gameplay/walking and the text is casual/objective/progression dialogue, reject or score low.
- Dialogue alone is NOT enough for Movie Mode.
- Reject normal walking/exploration gameplay even if subtitles/dialogue exist.
- Reject walk-and-talk gameplay unless it is clearly a directed story scene, cutscene, locked-camera dialogue, or major character interaction.
- If visual context says gameplay/walking/navigation and the text is casual/objective/progression dialogue, score low.
- Walking gameplay with dialogue usually belongs to Walkthrough Mode, not Movie Mode.
- Movie Mode should prioritize cinematic cutscenes, story transitions, locked-camera dialogue, major character conversations, and guide-relevant story scenes.

Return ONLY valid JSON:
{{
  "keep": true,
  "score": 0,
  "category": "movie",
  "scene_type": "cutscene_dialogue",
  "adjusted_start": {start},
  "adjusted_end": {end},
  "merge_with_next": false,
  "reason": "short reason"
}}
"""


def build_shorts_prompt(item):
    start = item.get("start")
    end = item.get("end")

    return f"""
You are an AI video editor judging gameplay clips for Shorts Mode.

GOAL:
Find clips that could become short-form videos after editing.
This is NOT Movie Mode. The clip does not need to preserve full story continuity.

Clip metadata:
Start: {start}
End: {end}
Duration: {item.get("duration")}
Reason: {item.get("reason")}
Sources: {item.get("window_sources") or item.get("sources") or []}
OCR/Text: {item.get("text") or "No OCR text"}
Nearby text: {item.get("nearby_text") or []}
Transcript: {item.get("transcript_text") or "No dialogue detected"}
Audio score: {item.get("audio_score")}
Motion score: {item.get("motion_score")}
Rule score: {item.get("final_score")}

KEEP RULES:
- Keep high-energy combat, escapes, fails, wins, funny surprises, big reactions, dramatic dialogue, rare discoveries, boss moments, or clear payoff moments.
- Keep clips with strong audio plus motion even if they are not cutscenes.
- Keep clips with dialogue only if it has a hook, joke, conflict, reveal, or emotional payoff.
- Extra padding is acceptable because another editing pass can trim it.

REJECT RULES:
- Reject menus, inventory, maps, loading-only screens, long walking, quiet setup, repeated filler, and clips with no clear hook.
- Reject pure objective text unless something interesting is happening around it.
- Reject if the candidate would require too much context to make sense as a short.

SCORING:
- 8-10: strong short candidate, likely worth editing.
- 6-7: possible candidate, review manually.
- 3-5: weak, probably skip.
- 0-2: clear reject.

Return ONLY valid JSON:
{{
  "keep": true,
  "score": 0,
  "category": "shorts",
  "scene_type": "combat|funny|dramatic|dialogue|discovery|fail|other",
  "adjusted_start": {start},
  "adjusted_end": {end},
  "merge_with_next": false,
  "reason": "short reason"
}}
"""


def safe_json_parse(text):
    try:
        return json.loads(text)
    except Exception:
        try:
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except Exception:
            return {
                "keep": False,
                "score": 0,
                "category": "unknown",
                "adjusted_start": None,
                "adjusted_end": None,
                "merge_with_next": False,
                "reason": f"AI parse failed: {text[:200]}"
            }


def score_metadata(data_dir, mode):
    path = os.path.join(data_dir, f"{mode}_metadata.json")

    with open(path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    guide_context = load_guide_context(data_dir)    

    for item in metadata:
        print(f"AI judging {mode} clip {item.get('clip_index')}...")

        prompt = build_prompt(item, guide_context)
        response = ask_ollama(prompt)
        ai = safe_json_parse(response)

        raw_score = ai.get("score", 0)

        try:
            raw_score = float(raw_score)
        except Exception:
            raw_score = 0

        # normalize weird scores like 80 → 8, 60 → 6
        if raw_score > 10:
            raw_score = raw_score / 10

        # clamp to 0–10
        raw_score = max(0, min(10, raw_score))

        item["ai_keep"] = ai.get("keep")
        item["ai_score"] = round(raw_score, 1)
        item["ai_category"] = ai.get("category")
        item["ai_adjusted_start"] = ai.get("adjusted_start")
        item["ai_adjusted_end"] = ai.get("adjusted_end")
        item["ai_merge_with_next"] = ai.get("merge_with_next")
        item["merge_with_next"] = ai.get("merge_with_next")
        item["ai_reason"] = ai.get("reason")

    with open(path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=4)

    print(f"AI scores saved: {path}")
    return metadata
