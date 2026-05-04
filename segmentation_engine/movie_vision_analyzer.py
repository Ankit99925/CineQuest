import base64
import json
import os
import requests


VISION_MODEL = "qwen2.5vl:3b"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"


def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def image_to_base64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def ask_vision(image_path, prompt):
    with open(image_path, "rb") as f:
        image_bytes = f.read()

    image_b64 = base64.b64encode(image_bytes).decode("utf-8")

    payload = {
        "model": VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [image_b64],
            }
        ],
        "stream": False,
    }

    try:
        response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=300)
        response.raise_for_status()

        data = response.json()
        content = data.get("message", {}).get("content", "")

        try:
            return json.loads(content)
        except Exception:
            try:
                start = content.index("{")
                end = content.rindex("}") + 1
                return json.loads(content[start:end])
            except Exception:
                return {
                    "scene_type": "unclear",
                    "is_cutscene_like": False,
                    "is_gameplay": False,
                    "is_menu": False,
                    "is_black_or_fade": False,
                    "has_dialogue_subtitle": False,
                    "has_object_interaction": False,
                    "description": f"Vision parse failed: {content[:200]}",
                }

    except Exception as e:
        print(f"Vision request failed for {image_path}: {e}")
        return {
            "scene_type": "vision_error",
            "is_cutscene_like": False,
            "is_gameplay": False,
            "is_menu": False,
            "is_black_or_fade": False,
            "has_dialogue_subtitle": False,
            "has_object_interaction": False,
            "description": f"VISION_TIMEOUT_OR_ERROR: {e}",
        }


def build_frame_prompt(window, frame_info):
    return f"""
You are analyzing one frame from gameplay footage for a Movie/Story Mode extractor.

Window time:
Start: {window.get("start")}
End: {window.get("end")}

Frame:
Label: {frame_info.get("label")}
Timestamp: {frame_info.get("timestamp")}

Classify what is visible in this frame.

Important:
- Do NOT decide final clip timestamps.
- Only describe the visual evidence.
- Be strict about menu/inventory/map/loading/fade.
- If the screen is black, mostly black, fading, loading, or transition-like, mark is_black_or_fade=true.
- If this looks like player-controlled walking/exploration/combat, mark is_gameplay=true.
- If this looks like a cinematic/dialogue/cutscene/NPC conversation, mark is_cutscene_like=true.
- If an object interaction prompt or single interaction moment is visible, mark has_object_interaction=true.

Return ONLY valid JSON:
{{
  "scene_type": "cutscene_dialogue",
  "is_cutscene_like": false,
  "is_gameplay": false,
  "is_menu": false,
  "is_black_or_fade": false,
  "has_dialogue_subtitle": false,
  "has_object_interaction": false,
  "camera_context": "cinematic | first_person | third_person | menu | unclear",
  "description": "short visual description"
}}
"""


def summarize_window_visuals(frame_results):
    scene_types = [r.get("scene_type", "unclear") for r in frame_results]

    cutscene_votes = sum(1 for r in frame_results if r.get("is_cutscene_like"))
    gameplay_votes = sum(1 for r in frame_results if r.get("is_gameplay"))
    menu_votes = sum(1 for r in frame_results if r.get("is_menu"))
    black_votes = sum(1 for r in frame_results if r.get("is_black_or_fade"))
    object_votes = sum(1 for r in frame_results if r.get("has_object_interaction"))

    descriptions = [
        r.get("description", "")
        for r in frame_results
        if r.get("description")
    ]

    if menu_votes >= 2:
        window_type = "menu_inventory_map"
    elif black_votes >= 1:
        window_type = "black_fade_loading"
    elif cutscene_votes >= 1:
        window_type = "cutscene_dialogue"
    elif gameplay_votes >= 1:
        window_type = "gameplay_or_exploration"
    elif object_votes >= 1 and cutscene_votes == 0:
        window_type = "object_interaction"
    else:
        window_type = "unclear"

    return {
        "window_visual_type": window_type,
        "cutscene_votes": cutscene_votes,
        "gameplay_votes": gameplay_votes,
        "menu_votes": menu_votes,
        "black_fade_votes": black_votes,
        "object_interaction_votes": object_votes,
        "scene_types": scene_types,
        "visual_summary": " | ".join(descriptions[:5])
    }


def analyze_movie_windows_with_vision(data_dir, force_reanalyze=False):
    windows_path = os.path.join(data_dir, "movie_windows.json")
    samples_path = os.path.join(data_dir, "movie_frame_samples.json")
    output_path = os.path.join(data_dir, "movie_windows_visual.json")

    windows = load_json(windows_path)
    samples = load_json(samples_path)
    existing = load_json(output_path)

    sample_by_index = {
        item["window_index"]: item
        for item in samples
    }

    existing_by_index = {
        item.get("window_index"): item
        for item in existing
        if item.get("visual_context")
    }

    enriched = []

    for i, win in enumerate(windows):
        window_index = win.get("window_index", i)

        if not force_reanalyze and window_index in existing_by_index:
            print(f"Vision cached movie window {i}.")
            enriched.append(existing_by_index[window_index])
            continue

        print(f"Vision analyzing movie window {i}...")

        sample = sample_by_index.get(window_index)

        if not sample:
            win["visual_context"] = {
                "window_visual_type": "missing_frames",
                "visual_summary": "No sampled frames available."
            }
            enriched.append(win)
            save_json(output_path, enriched)
            continue

        frame_results = []

        for frame in sample.get("frames", []):
            if not os.path.exists(frame["path"]):
                continue

            prompt = build_frame_prompt(win, frame)
            result = ask_vision(frame["path"], prompt)

            result["label"] = frame["label"]
            result["timestamp"] = frame["timestamp"]
            result["path"] = frame["path"]

            frame_results.append(result)

        visual_context = summarize_window_visuals(frame_results)
        visual_context["frames"] = frame_results

        win["visual_context"] = visual_context
        enriched.append(win)
        save_json(output_path, enriched)

    save_json(output_path, enriched)

    print(f"Movie visual windows saved: {output_path}")
    return enriched
