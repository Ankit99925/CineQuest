import json
import os
import re
import subprocess
from pathlib import Path

import cv2
import pytesseract


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def clean_text(text):
    text = text.replace("\n", " ")
    text = re.sub(r"[^A-Za-z0-9 .,!?'\-:;]", " ", text)
    text = " ".join(text.split())
    return text.strip()


def english_word_ratio(text):
    words = re.findall(r"[A-Za-z']+", text.lower())

    if not words:
        return 0.0

    common_words = {
        "i", "you", "he", "she", "we", "they", "it", "me", "my", "your", "our",
        "the", "a", "an", "to", "of", "in", "on", "for", "with", "at", "from",
        "is", "are", "was", "were", "be", "been", "have", "has", "had", "do",
        "does", "did", "will", "would", "can", "could", "should", "may", "might",
        "not", "no", "yes", "what", "why", "where", "when", "how", "who",
        "this", "that", "these", "those", "there", "here", "now", "then",
        "get", "got", "go", "going", "come", "came", "give", "take", "make",
        "know", "think", "want", "need", "tell", "look", "see", "say", "said",
        "sorry", "please", "thanks", "thank", "all", "right", "let", "let's",
        "don't", "can't", "won't", "i'm", "i'll", "i've", "you're", "we're",
        "rest", "week", "time", "trouble", "money", "much", "little", "more"
    }

    hits = sum(1 for w in words if w in common_words)
    return hits / max(len(words), 1)


def has_too_much_ocr_noise(text):
    text = clean_text(text)

    if not text:
        return True

    chars = [c for c in text if not c.isspace()]
    if not chars:
        return True

    letters = sum(c.isalpha() for c in chars)
    digits = sum(c.isdigit() for c in chars)
    punctuation = sum((not c.isalnum()) for c in chars)

    if letters / max(len(chars), 1) < 0.50:
        return True

    if digits > letters * 0.35:
        return True

    if punctuation > letters * 0.55:
        return True

    words = re.findall(r"[A-Za-z']+", text)

    if len(words) < 3:
        return True

    short_words = [w for w in words if len(w) <= 2]
    if len(short_words) / max(len(words), 1) > 0.55:
        return True

    single_letters = [w for w in words if len(w) == 1]
    if len(single_letters) >= 4:
        return True

    if english_word_ratio(text) < 0.12 and len(words) < 8:
        return True

    return False


def looks_like_dialogue(text):
    text = clean_text(text)

    if has_too_much_ocr_noise(text):
        return False

    lower = text.lower()
    words = re.findall(r"[A-Za-z']+", lower)

    if len(words) < 3:
        return False

    ui_terms = [
        "settings", "configure", "display", "minimap", "camera", "normal",
        "horizontal", "vertical", "button", "press", "pause", "menu",
        "inventory", "map", "skip", "auto-save", "autosave", "loading",
        "difficulty", "brightness", "audio volume", "controls",
    ]

    if any(term in lower for term in ui_terms):
        return False

    dialogue_words = [
        "i", "you", "he", "she", "we", "they", "me", "my", "your",
        "what", "why", "where", "when", "how", "who",
        "please", "sorry", "don't", "can't", "won't",
        "i'm", "i'll", "you're", "we're",
        "got", "get", "give", "take", "come", "go", "look", "see",
        "tell", "know", "think", "want", "need",
        "all", "right", "let's", "stop", "wait", "help", "here", "there",
        "rest", "week", "time", "money", "trouble", "little", "more",
    ]

    has_dialogue_word = any(
        re.search(rf"\b{re.escape(word)}\b", lower)
        for word in dialogue_words
    )

    has_strong_punctuation = any(p in text for p in ["?", "!"])

    ratio = english_word_ratio(text)

    # Good normal dialogue:
    # "Please, give me a little more time!"
    if has_dialogue_word and ratio >= 0.12:
        return True

    # Shouting or questions can be useful even if OCR is imperfect:
    # "GET OUT OF HERE!"
    # "WHAT ARE YOU DOING?!"
    if has_strong_punctuation and (has_dialogue_word or ratio >= 0.18):
        return True

    # Longer sentence-like text with enough common English.
    if len(words) >= 6 and ratio >= 0.22:
        return True

    return False


def similar_text(a, b):
    a = clean_text(a).lower()
    b = clean_text(b).lower()

    if not a or not b:
        return False

    if a == b:
        return True

    short = min(len(a), len(b))
    long = max(len(a), len(b))

    if short / max(long, 1) < 0.60:
        return False

    common_words = set(a.split()) & set(b.split())
    total_words = set(a.split()) | set(b.split())

    if not total_words:
        return False

    return len(common_words) / len(total_words) >= 0.55


def normalize_dialogue_text(text):
    text = clean_text(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_frame(video_path, timestamp, output_path):
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", str(timestamp),
        "-i", video_path,
        "-frames:v", "1",
        "-vf", "scale=960:-1",
        "-q:v", "4",
        output_path,
    ]

    subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def ocr_text_regions(frame_path):
    """
    Universal OCR approach:
    - OCR the whole frame.
    - Use Tesseract word boxes/confidence.
    - Group detected words into lines.
    - Keep dialogue-like text only.
    - No fixed subtitle crop.
    """
    image = cv2.imread(frame_path)

    if image is None:
        return ""

    h, w = image.shape[:2]

    target_width = 960
    scale = target_width / w
    resized = cv2.resize(
        image,
        (target_width, int(h * scale)),
        interpolation=cv2.INTER_AREA
    )

    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

    # Enlarge slightly for OCR.
    gray = cv2.resize(
        gray,
        None,
        fx=1.4,
        fy=1.4,
        interpolation=cv2.INTER_CUBIC
    )

    # Light denoise.
    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    # Try normal OCR first.
    config = "--psm 11"
    data = pytesseract.image_to_data(
        gray,
        config=config,
        output_type=pytesseract.Output.DICT
    )

    lines = {}

    n = len(data.get("text", []))

    for i in range(n):
        word = clean_text(data["text"][i])

        if not word:
            continue

        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = -1

        # Keep low-ish threshold because game subtitles can be stylized.
        if conf < 20:
            continue

        block_num = data.get("block_num", [0])[i]
        par_num = data.get("par_num", [0])[i]
        line_num = data.get("line_num", [0])[i]

        key = (block_num, par_num, line_num)

        if key not in lines:
            lines[key] = []

        lines[key].append(word)

    candidates = []

    for words in lines.values():
        line = clean_text(" ".join(words))

        if not line:
            continue

        if looks_like_dialogue(line):
            candidates.append(line)

    # If word-box OCR found nothing, fallback to full-frame OCR.
    # Still no crop, just full-frame text.
    if not candidates:
        thresh = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            11
        )

        fallback_text = pytesseract.image_to_string(thresh, config="--psm 6")
        fallback_text = normalize_dialogue_text(fallback_text)

        if looks_like_dialogue(fallback_text):
            candidates.append(fallback_text)

    return clean_text(" ".join(candidates))


def group_ocr_samples(samples, min_chars=4):
    segments = []
    current = None

    for sample in samples:
        text = normalize_dialogue_text(sample["text"])
        t = sample["time"]

        if len(text) < min_chars:
            if current:
                current["end"] = t
                segments.append(current)
                current = None
            continue

        if current is None:
            current = {
                "start": t,
                "end": t + 1,
                "text": text,
                "source": "subtitle_ocr",
            }
            continue

        if similar_text(current["text"], text):
            current["end"] = t + 1

            if len(text) > len(current["text"]):
                current["text"] = text
        else:
            segments.append(current)
            current = {
                "start": t,
                "end": t + 1,
                "text": text,
                "source": "subtitle_ocr",
            }

    if current:
        segments.append(current)

    return segments


def filter_dialogue_segments(segments):
    cleaned = []

    for seg in segments:
        text = normalize_dialogue_text(seg.get("text", ""))

        if not looks_like_dialogue(text):
            continue

        new_seg = dict(seg)
        new_seg["text"] = text
        new_seg["source"] = "subtitle_ocr_clean"
        cleaned.append(new_seg)

    return cleaned


def build_subtitle_ocr_timeline(
    video_path,
    data_dir,
    sample_every=1.0,
    max_duration=None,
):
    """
    Extracts visible in-game English subtitles from gameplay VODs.

    Output:
      data/subtitle_timeline_raw.json
      data/subtitle_timeline.json
    """
    frames_dir = os.path.join(data_dir, "subtitle_ocr_frames")
    Path(frames_dir).mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    try:
        duration = float(result.stdout.strip())
    except Exception:
        raise RuntimeError("Could not determine video duration with ffprobe.")

    if max_duration:
        duration = min(duration, float(max_duration))

    samples = []

    t = 0.0
    index = 0

    while t < duration:
        frame_path = os.path.join(frames_dir, f"sub_{index:06d}.jpg")
        extract_frame(video_path, round(t, 2), frame_path)

        text = ocr_text_regions(frame_path)

        if text:
            print(f"OCR {round(t, 2)}s: {text}")

        samples.append({
            "time": round(t, 2),
            "text": text,
        })

        t += sample_every
        index += 1

    raw_segments = group_ocr_samples(samples)
    clean_segments = filter_dialogue_segments(raw_segments)

    raw_output_path = os.path.join(data_dir, "subtitle_timeline_raw.json")
    clean_output_path = os.path.join(data_dir, "subtitle_timeline.json")

    save_json(raw_output_path, raw_segments)
    save_json(clean_output_path, clean_segments)

    print(f"Raw subtitle OCR timeline saved: {raw_output_path}")
    print(f"Raw subtitle OCR segments: {len(raw_segments)}")
    print(f"Clean subtitle OCR timeline saved: {clean_output_path}")
    print(f"Clean subtitle OCR segments: {len(clean_segments)}")

    return clean_segments
