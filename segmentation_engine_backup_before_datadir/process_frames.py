import cv2
import pytesseract
import os
from segmentation_engine.clean_text import clean_text, is_objective_line
from segmentation_engine.save_events import save_events
from segmentation_engine.guide_utils import load_guide, matches_guide

# folder where frames are saved

def extract_text(image_path):
    image = cv2.imread(image_path)

    if image is None:
        return ""

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)

    _, thresh = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY)
    thresh = cv2.medianBlur(thresh, 3)

    config = r'--oem 3 --psm 6'
    text = pytesseract.image_to_string(thresh, config=config)

    return text.strip()

def score_text(text):
    score = len(text)

    # reward useful words
    for word in ["objective", "use", "access", "enter", "talk", "find", "reach"]:
        if word in text.lower():
            score += 20

    # punish OCR garbage
    garbage_chars = sum(1 for c in text if not c.isalnum() and c not in " .,!?")
    digit_count = sum(1 for c in text if c.isdigit())

    score -= garbage_chars * 5
    score -= digit_count * 3

    return score

def frame_number(filename):
    return int(filename.split("_")[1].split(".")[0])

def process_frames(frame_dir):
    results = []
    last_text = ""
    try:
        guide = load_guide()
    except FileNotFoundError:
        guide = None

    files = [f for f in os.listdir(frame_dir) if f.endswith(".png")]
    files = sorted(files, key=frame_number)

    for file in files:
        path = os.path.join(frame_dir, file)

        raw_text = extract_text(path)
        lines = clean_text(raw_text)

        for line in lines:
            if (is_objective_line(line) or (guide is not None and matches_guide(line, guide))) and line != last_text:
                print(f"[{file}] -> {line}")

                results.append({
                    "frame": file,
                    "text": line
                })

                last_text = line

    return results

def group_events(results):
    grouped = []
    current_event = None

    for item in results:
        frame_num = int(item["frame"].split("_")[1].split(".")[0])
        text = item["text"]

        if current_event is None:
            current_event = {
                "start": frame_num,
                "end": frame_num,
                "text": text
            }
            continue

        if frame_num - current_event["end"] <= 2:
            current_event["end"] = frame_num

            # keep better/longer text
            if score_text(text) > score_text(current_event["text"]):
                current_event["text"] = text
        else:
            grouped.append(current_event)

            current_event = {
                "start": frame_num,
                "end": frame_num,
                "text": text
            }

    # IMPORTANT: append the last event
    if current_event is not None:
        grouped.append(current_event)

    return grouped


if __name__ == "__main__":
    data = process_frames()
    events = group_events(data)
    save_events(events)

    print("\n=== EVENTS ===")
    for e in events:
        print(e)

    print("\n=== CUTTING CLIPS ===")

    for i, e in enumerate(events):
        text_lower = e["text"].lower()

        if not is_objective_line(e["text"]):
            continue

        if "objective" not in text_lower and not text_lower.startswith(("use ", "enter ", "reach ", "talk ", "find ", "go to ")):
            continue

        start_time = max(0, e["start"] - 5)
        end_time = e["end"] + 8

        filename = f"clip_{i}_{e['start']}_{e['end']}.mp4"

