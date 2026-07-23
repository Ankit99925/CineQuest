"""Low-resource, human-in-the-loop Episode Mode pipeline.

Analysis artifacts are immutable inputs to review.  Nothing in this module
removes footage: only candidates explicitly marked ``keep`` are exportable.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
from array import array
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = "1.0"
DEFAULT_LABELS = [
    "story",
    "progression",
    "action",
    "boss",
    "funny",
    "emotional",
    "discovery",
    "filler",
    "repeated_attempt",
    "short_worthy",
]


def _load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
    temporary.replace(path)


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_signature(video_path):
    path = Path(video_path).expanduser().resolve()
    stat = path.stat()
    # Hashing a multi-hour VOD would itself be an expensive extra pass. Size,
    # nanosecond mtime and canonical path are enough for cache invalidation here.
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def analysis_key(video_path, guide_path, settings):
    identity = {
        "source": source_signature(video_path),
        "guide_sha256": _sha256_file(guide_path),
        "settings": settings,
        "schema_version": SCHEMA_VERSION,
    }
    encoded = json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), identity


def default_episode_run_dir(video_path, key):
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(video_path).stem).strip("_")
    safe_stem = safe_stem[:80] or "vod"
    return Path("outputs") / "episode_runs" / f"{safe_stem}_{key[:12]}"


def probe_video(video_path):
    command = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=index,codec_type,width,height",
        "-of", "json", str(video_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    payload = json.loads(result.stdout)
    return {
        "duration": float(payload.get("format", {}).get("duration") or 0),
        "streams": payload.get("streams", []),
        "has_audio": any(s.get("codec_type") == "audio" for s in payload.get("streams", [])),
    }


def create_proxy(video_path, proxy_path, height=480):
    proxy_path = Path(proxy_path)
    proxy_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", f"scale=-2:{int(height)}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "29",
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
        str(proxy_path),
    ]
    subprocess.run(command, check=True)
    return proxy_path


def detect_audio_groups_streaming(video_path, sample_rate=16000, seconds_per_bucket=1):
    """Return loud-audio groups without loading the VOD audio into RAM."""
    command = [
        "ffmpeg", "-v", "error", "-i", str(video_path), "-vn",
        "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "pipe:1",
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    samples_per_bucket = int(sample_rate * seconds_per_bucket)
    bytes_per_bucket = samples_per_bucket * 2
    energies = []
    assert process.stdout is not None

    while True:
        raw = process.stdout.read(bytes_per_bucket)
        if not raw:
            break
        usable = raw[: len(raw) - (len(raw) % 2)]
        values = array("h")
        values.frombytes(usable)
        if not values:
            continue
        rms = math.sqrt(sum(float(value) * value for value in values) / len(values))
        energies.append(rms)

    return_code = process.wait()
    if return_code != 0:
        raise subprocess.CalledProcessError(return_code, command)
    if not energies:
        return []

    ordered = sorted(energies)
    median = ordered[len(ordered) // 2]
    upper = ordered[min(len(ordered) - 1, int(len(ordered) * 0.85))]
    threshold = max(median * 1.6, upper * 0.9, 250.0)
    groups = []
    current = None

    for index, rms in enumerate(energies):
        if rms < threshold:
            continue
        start = index * seconds_per_bucket
        end = start + seconds_per_bucket
        if current and start - current["end"] <= 2:
            current["end"] = end
            current["max_audio_score"] = max(current["max_audio_score"], round(rms, 2))
        else:
            if current:
                groups.append(current)
            current = {
                "start": float(start), "end": float(end), "type": "audio",
                "max_audio_score": round(rms, 2),
            }
    if current:
        groups.append(current)
    return groups


def _overlaps(start, end, item):
    return float(item.get("end", item.get("start", 0))) >= start and float(item.get("start", 0)) <= end


def _words(text):
    return set(re.findall(r"[a-z0-9]{4,}", (text or "").lower()))


def _guide_sections(guide):
    if isinstance(guide, list):
        raw = guide
    else:
        raw = guide.get("steps", [])
    return [{"index": i, "text": str(text), "words": _words(str(text))} for i, text in enumerate(raw)]


def _best_guide_match(text, sections):
    tokens = _words(text)
    if not tokens:
        return None
    matches = []
    for section in sections:
        common = tokens & section["words"]
        if common:
            matches.append((len(common), section, sorted(common)))
    if not matches:
        return None
    count, section, terms = max(matches, key=lambda item: item[0])
    confidence = min(1.0, count / 5.0)
    return {
        "guide_step_index": section["index"],
        "guide_step": section["text"],
        "matched_terms": terms[:12],
        "confidence": round(confidence, 3),
    }


def build_event_candidates(duration, transcript, motion_events, audio_events, guide, window_seconds=45):
    """Build broad, full-coverage review windows from shared evidence."""
    sections = _guide_sections(guide)
    candidates = []
    cursor = 0.0
    index = 0

    while cursor < duration:
        end = min(duration, cursor + window_seconds)
        transcript_hits = [item for item in transcript if _overlaps(cursor, end, item)]
        motion_hits = [item for item in motion_events if _overlaps(cursor, end, item)]
        audio_hits = [item for item in audio_events if _overlaps(cursor, end, item)]
        text = " ".join(str(item.get("text", "")).strip() for item in transcript_hits).strip()
        guide_match = _best_guide_match(text, sections)
        motion_strength = max([float(item.get("max_motion_score", 0)) for item in motion_hits] or [0.0])
        audio_strength = max([float(item.get("max_audio_score", 0)) for item in audio_hits] or [0.0])
        speech_seconds = sum(max(0, min(end, float(item.get("end", end))) - max(cursor, float(item.get("start", cursor)))) for item in transcript_hits)
        speech_ratio = min(1.0, speech_seconds / max(1.0, end - cursor))

        labels = []
        reasons = []
        if guide_match and guide_match["confidence"] >= 0.2:
            labels.append("progression")
            reasons.append("transcript overlaps a guide step")
        if speech_ratio >= 0.22 or len(text) >= 100:
            labels.append("story")
            reasons.append("sustained dialogue")
        if motion_hits and (audio_hits or motion_strength >= 40):
            labels.append("action")
            reasons.append("motion and/or loud audio")
        discovery_terms = {"found", "discover", "discovered", "reward", "complete", "completed", "level"}
        if _words(text) & discovery_terms:
            labels.append("discovery")
            reasons.append("discovery or reward language")
        short_worthy = "action" in labels and (speech_ratio > 0.05 or len(audio_hits) > 0)
        if short_worthy:
            labels.append("short_worthy")
        if not labels:
            labels.append("filler")
            reasons.append("weak automatic evidence; human review required")

        importance = 20.0 + speech_ratio * 35.0 + min(len(motion_hits), 3) * 8.0 + min(len(audio_hits), 3) * 5.0
        if guide_match:
            importance += guide_match["confidence"] * 25.0
        importance = round(min(100.0, importance), 1)
        description_bits = []
        if text:
            description_bits.append(f"Dialogue: {text[:220]}")
        if motion_hits:
            description_bits.append("visual activity detected")
        if audio_hits:
            description_bits.append("audio peak detected")
        description = "; ".join(description_bits) or "Low-evidence coverage window"

        candidates.append({
            "id": f"event_{index:04d}",
            "source_range": {"start": round(cursor, 3), "end": round(end, 3)},
            "suggested_range": {"start": round(cursor, 3), "end": round(end, 3)},
            "duration": round(end - cursor, 3),
            "labels": labels,
            "short_worthy": short_worthy,
            "importance": importance,
            "confidence": round(min(0.9, 0.25 + len(labels) * 0.12 + (0.15 if text else 0)), 2),
            "description": description,
            "decision_suggestion": "keep" if importance >= 65 else ("maybe" if importance >= 38 else "review"),
            "decision_reason": "; ".join(reasons),
            "transcript": {"text": text, "segment_count": len(transcript_hits)},
            "subtitle_ocr": {"text": "", "status": "not_run_in_vertical_slice"},
            "guide_match": guide_match,
            "evidence": {
                "motion_group_count": len(motion_hits),
                "max_motion_score": round(motion_strength, 2),
                "audio_group_count": len(audio_hits),
                "max_audio_score": round(audio_strength, 2),
                "speech_ratio": round(speech_ratio, 3),
            },
            "duplicate_of": None,
            "ai": {"model": None, "status": "not_run", "raw": None},
        })
        index += 1
        cursor = end
    return candidates


def initial_review(candidates, analysis_key_value):
    return {
        "schema_version": SCHEMA_VERSION,
        "analysis_key": analysis_key_value,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "decisions": {
            candidate["id"]: {
                "status": "unreviewed",
                "trim_start": candidate["source_range"]["start"],
                "trim_end": candidate["source_range"]["end"],
                "labels": list(candidate["labels"]),
                "short_worthy": bool(candidate["short_worthy"]),
                "notes": "",
                "narration": "",
                "context_card": "",
            }
            for candidate in candidates
        },
        "episode_timeline": [],
        "shorts": [],
    }


def analyze_episode(video_path, guide_path, run_dir=None, proxy_height=480, whisper_model="base", language=None, window_seconds=45):
    video_path = Path(video_path).expanduser().resolve()
    guide_path = Path(guide_path).expanduser().resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"Missing VOD: {video_path}")
    if not guide_path.exists():
        raise FileNotFoundError(f"Episode Mode requires a gameplay guide: {guide_path}")

    settings = {
        "proxy_height": int(proxy_height), "whisper_model": whisper_model,
        "language": language, "window_seconds": int(window_seconds),
    }
    key, identity = analysis_key(video_path, guide_path, settings)
    run_dir = Path(run_dir) if run_dir else default_episode_run_dir(video_path, key)
    data_dir = run_dir / "data"
    proxy_path = run_dir / "proxy" / "review.mp4"
    data_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = data_dir / "analysis_manifest.json"
    candidates_path = data_dir / "event_candidates.json"
    review_path = data_dir / "review_decisions.json"

    manifest = _load_json(manifest_path, {})
    if manifest.get("analysis_key") == key and candidates_path.exists() and proxy_path.exists():
        print(f"Episode analysis cache hit: {run_dir}")
        if not review_path.exists():
            _save_json(review_path, initial_review(_load_json(candidates_path, []), key))
        return run_dir

    info = probe_video(video_path)
    print(f"Creating {proxy_height}p review proxy...")
    create_proxy(video_path, proxy_path, proxy_height)

    transcript_path = data_dir / "transcript.json"
    print(f"Transcribing proxy with Whisper {whisper_model} (language={language or 'auto'})...")
    from segmentation_engine.whisper_transcriber import transcribe_video
    transcript = transcribe_video(str(proxy_path), str(data_dir), model_name=whisper_model, language=language)

    print("Scanning proxy motion...")
    from segmentation_engine.motion_detector import detect_motion, group_motion_events
    motion_events = group_motion_events(detect_motion(str(proxy_path), interval=1))
    _save_json(data_dir / "motion_events.json", motion_events)

    print("Scanning audio with bounded memory...")
    audio_events = detect_audio_groups_streaming(proxy_path) if info["has_audio"] else []
    _save_json(data_dir / "audio_events.json", audio_events)

    if guide_path.suffix.lower() == ".txt":
        from data_parser.text_parser import parse_txt_guide
        parsed_guide_path = data_dir / "guide.json"
        parse_txt_guide(guide_path, parsed_guide_path)
        guide = _load_json(parsed_guide_path, {})
    else:
        guide = _load_json(guide_path, {})
        _save_json(data_dir / "guide.json", guide)

    candidates = build_event_candidates(
        info["duration"], transcript, motion_events, audio_events, guide,
        window_seconds=window_seconds,
    )
    _save_json(candidates_path, candidates)
    if not review_path.exists():
        _save_json(review_path, initial_review(candidates, key))

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "analysis_key": key,
        "created_at": datetime.now(timezone.utc).isoformat(),
        **identity,
        "video": info,
        "artifacts": {
            "proxy": str(proxy_path), "transcript": str(transcript_path),
            "motion_events": str(data_dir / "motion_events.json"),
            "audio_events": str(data_dir / "audio_events.json"),
            "event_candidates": str(candidates_path), "review_decisions": str(review_path),
        },
    }
    _save_json(manifest_path, manifest)
    print(f"Episode analysis ready: {run_dir}")
    return run_dir


def build_approved_timeline(run_dir):
    run_dir = Path(run_dir)
    candidates = _load_json(run_dir / "data" / "event_candidates.json", [])
    review = _load_json(run_dir / "data" / "review_decisions.json", {})
    by_id = {item["id"]: item for item in candidates}
    decisions = review.get("decisions", {})
    requested_order = review.get("episode_timeline", [])
    kept = [candidate_id for candidate_id, decision in decisions.items() if decision.get("status") == "keep"]
    ordered_ids = [candidate_id for candidate_id in requested_order if candidate_id in kept]
    ordered_ids.extend(candidate_id for candidate_id in kept if candidate_id not in ordered_ids)
    timeline = []
    for candidate_id in ordered_ids:
        candidate = by_id.get(candidate_id)
        decision = decisions.get(candidate_id, {})
        if not candidate:
            continue
        low = float(candidate["source_range"]["start"])
        high = float(candidate["source_range"]["end"])
        start = max(low, min(high, float(decision.get("trim_start", low))))
        end = max(start, min(high, float(decision.get("trim_end", high))))
        if end - start < 0.1:
            continue
        timeline.append({
            "candidate_id": candidate_id, "start": round(start, 3), "end": round(end, 3),
            "duration": round(end - start, 3), "labels": decision.get("labels", candidate.get("labels", [])),
            "narration": decision.get("narration", ""), "context_card": decision.get("context_card", ""),
        })
    _save_json(run_dir / "data" / "episode_timeline.json", timeline)

    shorts = [item for item in timeline if decisions.get(item["candidate_id"], {}).get("short_worthy")]
    shorts.sort(key=lambda item: by_id[item["candidate_id"]].get("importance", 0), reverse=True)
    shorts = shorts[:3]
    _save_json(run_dir / "data" / "short_candidates.json", shorts)
    return timeline, shorts


def export_episode(run_dir, output_path=None):
    run_dir = Path(run_dir)
    manifest = _load_json(run_dir / "data" / "analysis_manifest.json", {})
    source = manifest.get("source", {}).get("path")
    if not source:
        raise ValueError("Analysis manifest does not contain the source VOD path")
    timeline, shorts = build_approved_timeline(run_dir)
    if not timeline:
        raise ValueError("Nothing is approved. Mark at least one candidate Keep before export.")
    output_path = Path(output_path) if output_path else run_dir / "exports" / "rough_episode.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    has_audio = bool(manifest.get("video", {}).get("has_audio"))
    filters = []
    concat_inputs = []
    for index, item in enumerate(timeline):
        filters.append(f"[0:v]trim=start={item['start']}:end={item['end']},setpts=PTS-STARTPTS[v{index}]")
        concat_inputs.append(f"[v{index}]")
        if has_audio:
            filters.append(f"[0:a]atrim=start={item['start']}:end={item['end']},asetpts=PTS-STARTPTS[a{index}]")
            concat_inputs.append(f"[a{index}]")
    filters.append("".join(concat_inputs) + f"concat=n={len(timeline)}:v=1:a={1 if has_audio else 0}[vout]" + ("[aout]" if has_audio else ""))
    command = [
        "ffmpeg", "-y", "-i", str(source), "-filter_complex", ";".join(filters),
        "-map", "[vout]",
    ]
    if has_audio:
        command += ["-map", "[aout]"]
    command += ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]
    if has_audio:
        command += ["-c:a", "aac", "-b:a", "192k"]
    command += ["-movflags", "+faststart", str(output_path)]
    subprocess.run(command, check=True)
    _save_json(run_dir / "data" / "last_export.json", {
        "created_at": datetime.now(timezone.utc).isoformat(), "output": str(output_path),
        "timeline": timeline, "shorts": shorts,
    })
    return output_path, shorts
