import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def load_engagement(gamevibe_dir):
    path = Path(gamevibe_dir) / "3. Annotations" / "Processed" / "Processed_Engagement.npy"
    return np.load(path, allow_pickle=True).item()


def session_number(session_name):
    return int(str(session_name).split("-")[-1])


def find_video(gamevibe_dir, session_name, game_name):
    session_idx = session_number(session_name)
    path = (
        Path(gamevibe_dir)
        / "1. Stimuli"
        / f"Session {session_idx}"
        / f"{session_idx}_{game_name}.mp4"
    )

    if path.exists():
        return path

    matches = sorted(
        (
            Path(gamevibe_dir)
            / "1. Stimuli"
            / f"Session {session_idx}"
        ).glob(f"{session_idx}_*{game_name}*.mp4")
    )

    return matches[0] if matches else None


def average_trace(participant_data, game_name):
    traces = []

    for games in participant_data.values():
        trace = games.get(game_name)

        if trace is None:
            continue

        values = np.asarray(trace, dtype=np.float32)

        if values.size:
            traces.append(values)

    if not traces:
        return None

    min_len = min(len(trace) for trace in traces)

    if min_len <= 0:
        return None

    stacked = np.stack([trace[:min_len] for trace in traces], axis=0)
    return stacked.mean(axis=0)


def get_video_duration(video_path):
    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        return 0

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    return frame_count / fps if fps else 0


def percentile(values, ratio):
    values = sorted(values)

    if not values:
        return 0.0

    index = min(len(values) - 1, max(0, int(round((len(values) - 1) * ratio))))
    return float(values[index])


def extract_window_visual_features(video_path, start, end, sample_every=1.0):
    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        raise ValueError(f"Could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    timestamps = list(np.arange(start, end, sample_every))

    if not timestamps or timestamps[-1] < end - 0.1:
        timestamps.append(max(start, end - 0.1))

    prev_gray = None
    motion_scores = []
    brightness_scores = []
    edge_scores = []

    for timestamp in timestamps:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(timestamp * fps))
        ok, frame = cap.read()

        if not ok:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (320, 180), interpolation=cv2.INTER_AREA)
        small_float = small.astype("float32") / 255.0
        edges = cv2.Canny(small, 70, 150)

        brightness_scores.append(float(small_float.mean()))
        edge_scores.append(float((edges > 0).mean()))

        if prev_gray is not None:
            diff = cv2.absdiff(prev_gray, small)
            motion_scores.append(float(diff.mean()))

        prev_gray = small

    cap.release()

    if not motion_scores:
        motion_scores = [0.0]

    if not brightness_scores:
        brightness_scores = [0.0]

    if not edge_scores:
        edge_scores = [0.0]

    return {
        "duration": round(end - start, 3),
        "sampled_frames": len(brightness_scores),
        "motion_mean_raw": round(safe_float(sum(motion_scores) / len(motion_scores)), 3),
        "motion_p95_raw": round(percentile(motion_scores, 0.95), 3),
        "motion_max_raw": round(max(motion_scores), 3),
        "brightness_mean": round(safe_float(sum(brightness_scores) / len(brightness_scores)), 3),
        "edge_mean": round(safe_float(sum(edge_scores) / len(edge_scores)), 3),
        "edge_p95": round(percentile(edge_scores, 0.95), 3),
    }


def window_label(trace, start, end, high_quantile, low_quantile):
    start_i = max(0, int(round(start)))
    end_i = min(len(trace), max(start_i + 1, int(round(end))))
    values = trace[start_i:end_i]

    if len(values) == 0:
        return None

    mean_value = float(values.mean())
    peak_value = float(values.max())
    rise_value = float(values[-1] - values[0]) if len(values) > 1 else 0.0

    if peak_value >= high_quantile or mean_value >= high_quantile or rise_value >= 0.25:
        return 1, mean_value, peak_value, rise_value

    if mean_value <= low_quantile or peak_value <= low_quantile or rise_value <= -0.15:
        return 0, mean_value, peak_value, rise_value

    return None


def candidate_from_features(features, start, end, engagement_mean, engagement_peak, engagement_rise):
    duration = end - start
    motion_raw = safe_float(features.get("motion_p95_raw"))
    motion_score = min(70.0, max(0.0, 35.0 + motion_raw * 0.55))
    audio_score = 45.0 if motion_raw >= 25 else 0.0

    if motion_raw >= 45:
        audio_score = 60.0

    duration_score = 12.0 if 8 <= duration <= 179 else -12.0

    if 15 <= duration <= 60:
        duration_score += 8.0

    final_score = motion_score * 0.45 + audio_score * 0.35 + duration_score

    sources = ["motion", "gamevibe_engagement"]

    if audio_score > 0:
        sources.append("audio")

    return {
        "start": round(start, 2),
        "end": round(end, 2),
        "duration": round(duration, 2),
        "final_score": round(final_score, 2),
        "motion_score": round(motion_score, 2),
        "audio_score": round(audio_score, 2),
        "ocr_boost": 0,
        "sources": sources,
        "nearby_text": [],
        "candidate_type": "gamevibe_window",
        "sequence_count": 1,
        "gamevibe_engagement_mean": round(engagement_mean, 4),
        "gamevibe_engagement_peak": round(engagement_peak, 4),
        "gamevibe_engagement_rise": round(engagement_rise, 4),
    }


def import_gamevibe(
    gamevibe_dir,
    output_path,
    window_size=20,
    step=10,
    high_percentile=0.80,
    low_percentile=0.25,
    max_records=None,
    max_positive=None,
    max_negative=None,
    sample_every=1.0,
):
    gamevibe_dir = Path(gamevibe_dir)
    engagement = load_engagement(gamevibe_dir)
    records = []
    skipped = []

    for session_name, participant_data in engagement.items():
        game_names = sorted({
            game_name
            for games in participant_data.values()
            for game_name in games.keys()
        })

        for game_name in game_names:
            trace = average_trace(participant_data, game_name)

            if trace is None or len(trace) < window_size:
                skipped.append({
                    "session": session_name,
                    "game": game_name,
                    "reason": "missing_or_short_trace",
                })
                continue

            video_path = find_video(gamevibe_dir, session_name, game_name)

            if not video_path:
                skipped.append({
                    "session": session_name,
                    "game": game_name,
                    "reason": "missing_video",
                })
                continue

            video_duration = get_video_duration(video_path)
            max_time = min(video_duration, len(trace))
            high_q = float(np.quantile(trace, high_percentile))
            low_q = float(np.quantile(trace, low_percentile))

            for start in np.arange(0, max_time - window_size + 0.01, step):
                end = min(start + window_size, max_time)
                label = window_label(trace, start, end, high_q, low_q)

                if label is None:
                    continue

                target, mean_value, peak_value, rise_value = label

                positive_count = sum(1 for item in records if item["target"] == 1)
                negative_count = sum(1 for item in records if item["target"] == 0)

                if target == 1 and max_positive is not None and positive_count >= max_positive:
                    continue

                if target == 0 and max_negative is not None and negative_count >= max_negative:
                    continue

                print(
                    f"Importing GameVibe {session_name}/{game_name} "
                    f"{start:.0f}-{end:.0f}s target={target}..."
                )

                try:
                    features = extract_window_visual_features(
                        video_path,
                        start=start,
                        end=end,
                        sample_every=sample_every,
                    )
                    candidate = candidate_from_features(
                        features,
                        start=start,
                        end=end,
                        engagement_mean=mean_value,
                        engagement_peak=peak_value,
                        engagement_rise=rise_value,
                    )
                except Exception as exc:
                    skipped.append({
                        "session": session_name,
                        "game": game_name,
                        "start": float(start),
                        "end": float(end),
                        "reason": str(exc),
                    })
                    continue

                records.append({
                    "clip_id": f"gamevibe_{session_name}_{game_name}_{int(start)}_{int(end)}",
                    "path": str(video_path),
                    "session": session_name,
                    "game": game_name,
                    "start": round(float(start), 2),
                    "end": round(float(end), 2),
                    "label": "high_engagement" if target == 1 else "low_engagement",
                    "target": target,
                    "features": features,
                    "candidate": candidate,
                })

                positive_count = sum(1 for item in records if item["target"] == 1)
                negative_count = sum(1 for item in records if item["target"] == 0)

                if (
                    max_positive is not None
                    and max_negative is not None
                    and positive_count >= max_positive
                    and negative_count >= max_negative
                ):
                    manifest = build_manifest(gamevibe_dir, records, skipped)
                    save_json(output_path, manifest)
                    return manifest

                if max_records is not None and len(records) >= max_records:
                    manifest = build_manifest(gamevibe_dir, records, skipped)
                    save_json(output_path, manifest)
                    return manifest

    manifest = build_manifest(gamevibe_dir, records, skipped)
    save_json(output_path, manifest)
    return manifest


def build_manifest(gamevibe_dir, records, skipped):
    return {
        "dataset_dir": str(gamevibe_dir),
        "records": records,
        "skipped": skipped,
        "summary": {
            "records": len(records),
            "skipped": len(skipped),
            "positive": sum(1 for item in records if item["target"] == 1),
            "negative": sum(1 for item in records if item["target"] == 0),
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gamevibe_dir", default="datasets/gameVibe", nargs="?")
    parser.add_argument("--output", default="datasets/gameVibe/gamevibe_manifest.json")
    parser.add_argument("--window-size", type=float, default=20)
    parser.add_argument("--step", type=float, default=10)
    parser.add_argument("--high-percentile", type=float, default=0.80)
    parser.add_argument("--low-percentile", type=float, default=0.25)
    parser.add_argument("--max-records", type=int, default=None)
    parser.add_argument("--max-positive", type=int, default=None)
    parser.add_argument("--max-negative", type=int, default=None)
    parser.add_argument("--sample-every", type=float, default=1.0)
    args = parser.parse_args()

    manifest = import_gamevibe(
        gamevibe_dir=args.gamevibe_dir,
        output_path=args.output,
        window_size=args.window_size,
        step=args.step,
        high_percentile=args.high_percentile,
        low_percentile=args.low_percentile,
        max_records=args.max_records,
        max_positive=args.max_positive,
        max_negative=args.max_negative,
        sample_every=args.sample_every,
    )

    print(f"Manifest saved: {args.output}")
    print(f"Records: {manifest['summary']['records']}")
    print(f"Positive: {manifest['summary']['positive']}")
    print(f"Negative: {manifest['summary']['negative']}")
    print(f"Skipped: {manifest['summary']['skipped']}")


if __name__ == "__main__":
    main()
