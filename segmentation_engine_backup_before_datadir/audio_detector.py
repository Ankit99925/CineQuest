import librosa
import json
import numpy as np



def detect_audio_peaks(video_path, threshold_ratio=1.5):
    print("Loading audio...")
    y, sr = librosa.load(video_path, sr=None)

    print("Calculating energy...")
    frame_length = 2048
    hop_length = 512

    energy = np.array([
        sum(abs(y[i:i+frame_length]**2))
        for i in range(0, len(y), hop_length)
    ])

    times = librosa.frames_to_time(
        range(len(energy)),
        sr=sr,
        hop_length=hop_length
    )

    avg_energy = np.mean(energy)
    threshold = avg_energy * threshold_ratio

    events = []

    for i, e in enumerate(energy):
        if e > threshold:
            events.append({
                "time": float(times[i]),
                "audio_score": float(e)
            })

    print(f"Detected {len(events)} audio peaks")

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(events, f, indent=4)

    print(f"Audio events saved: {OUTPUT_PATH}")
    return events

def group_audio_events(events, max_gap=1.0):
    grouped = []
    current = None

    for event in events:
        time = event["time"]
        score = event["audio_score"]

        if current is None:
            current = {
                "start": time,
                "end": time,
                "type": "audio",
                "max_audio_score": score
            }
            continue

        if time - current["end"] <= max_gap:
            current["end"] = time
            current["max_audio_score"] = max(current["max_audio_score"], score)
        else:
            grouped.append(current)
            current = {
                "start": time,
                "end": time,
                "type": "audio",
                "max_audio_score": score
            }

    if current is not None:
        grouped.append(current)

    return grouped

def save_audio_groups(groups):
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(groups, f, indent=4)

    print(f"Audio groups saved: {OUTPUT_PATH}")


if __name__ == "__main__":
    peaks = detect_audio_peaks()
    groups = group_audio_events(peaks)

    save_audio_groups(groups)

    print("\n=== AUDIO GROUPS ===")
    for g in groups:
        print(g)