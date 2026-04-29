import cv2
import json
import os


def detect_motion(video_path, interval=1):
    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        print("Error: Cannot open video")
        return []

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_interval = int(fps * interval)

    prev_gray = None
    motion_events = []

    frame_count = 0
    second = 0

    while True:
        ret, frame = cap.read()

        if not ret:
            break

        if frame_count % frame_interval == 0:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.resize(gray, (320, 180))

            if prev_gray is not None:
                diff = cv2.absdiff(prev_gray, gray)
                motion_score = diff.mean()
                is_high_motion = bool(motion_score >= 35)
                if is_high_motion:
                    print(f"HIGH MOTION at {second}s: {motion_score:.2f}")

                motion_events.append({
                    "second": second,
                    "motion_score": round(float(motion_score), 2),
                    "high_motion": is_high_motion
                })

            prev_gray = gray
            second += interval

        frame_count += 1

    cap.release()
    return motion_events

def group_motion_events(motion_events):
    grouped = []
    current = None

    for item in motion_events:
        if not item["high_motion"]:
            continue

        second = item["second"]
        score = item["motion_score"]

        if current is None:
            current = {
                "start": second,
                "end": second,
                "type": "motion",
                "max_motion_score": score
            }
            continue

        if second - current["end"] <= 2:
            current["end"] = second
            current["max_motion_score"] = max(current["max_motion_score"], score)
        else:
            grouped.append(current)
            current = {
                "start": second,
                "end": second,
                "type": "motion",
                "max_motion_score": score
            }

    if current is not None:
        grouped.append(current)

    return grouped

def save_motion_groups(groups, data_dir):
    path = os.path.join(data_dir, "motion_events.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(groups, f, indent=4)

    print(f"Motion events saved: {path}")


