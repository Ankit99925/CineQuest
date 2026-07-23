import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


POSITIVE_LABELS = {"upload_ready", "usable_with_edit"}
ACTION_TAGS = {"action", "combat", "fight", "bossfight", "boss"}
DIALOGUE_TAGS = {"dialogue", "conversation", "cutscene_dialogue"}
CAPTION_TAGS = {
    "funny": "WAIT FOR IT",
    "action": "THIS GOT WILD",
    "combat": "THIS FIGHT GOT WILD",
    "dramatic": "THIS SCENE HIT HARD",
    "dialogue": "HE REALLY SAID THAT",
    "surprise": "DID NOT EXPECT THAT",
    "fail": "THAT WENT BAD FAST",
    "skill": "CLEAN PLAY",
    "satisfying": "SO SATISFYING",
}
IGNORE_TAGS = {
    "needs_trim",
    "too_long",
    "bad_start",
    "bad_end",
    "bad_audio",
    "needs_caption",
}
BAD_CAPTION_PHRASES = {
    "",
    "short caption/hook text or empty",
    "short caption",
    "hook text",
}
DEFAULT_ACTION_TARGET_DURATION = 75.0
ENGLISH_ALLOWED_RE = re.compile(r"[^A-Za-z0-9\s.,!?'\-\"():;%&$#/@+]")
ENGLISH_LETTER_RE = re.compile(r"[A-Za-z]")
UNICODE_REPLACEMENTS = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2026": "...",
}


def load_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def sanitize_filename(value):
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", value or "")
    value = value.strip("._")
    return value[:80] or "short"


def item_key(item, index):
    return item.get("clip_id") or item.get("id") or f"short_{index:03d}"


def item_tags(item):
    return {str(tag).lower() for tag in item.get("review", {}).get("tags", [])}


def item_duration(item):
    candidate = item.get("candidate", {})
    duration = safe_float(candidate.get("duration"))

    if duration > 0:
        return duration

    return max(0.0, safe_float(candidate.get("end")) - safe_float(candidate.get("start")))


def collect_items(run_dir):
    run_dir = Path(run_dir)
    clips_dir = run_dir / "clips" / "shorts"
    data_dir = run_dir / "data"
    candidates = load_json(data_dir / "shorts_candidates.json", [])
    metadata = load_json(data_dir / "shorts_metadata.json", [])
    reviews = load_json(data_dir / "shorts_clip_reviews.json", {})

    metadata_by_id = {}

    for index, item in enumerate(metadata):
        metadata_by_id[item_key(item, index)] = item

    items = []

    for index, candidate in enumerate(candidates):
        key = item_key(candidate, index)
        merged = dict(candidate)
        merged.update(metadata_by_id.get(key, {}))
        review = reviews.get(key, {})
        clip_path = find_clip(clips_dir, key, candidate, index)

        items.append({
            "item_id": key,
            "index": index,
            "candidate": merged,
            "review": review,
            "clip_path": clip_path,
        })

    return items


def load_transcript(run_dir):
    return load_json(Path(run_dir) / "data" / "transcript.json", [])


def find_clip(clips_dir, item_id, candidate, index):
    clip_filename = candidate.get("clip_filename")

    if clip_filename:
        path = clips_dir / clip_filename

        if path.exists():
            return path

    matches = sorted(clips_dir.glob(f"{item_id}_*.mp4"))

    if matches:
        return matches[0]

    clips = sorted(clips_dir.glob("*.mp4"))

    if index < len(clips):
        return clips[index]

    return None


def choose_caption(item, source="context", subtitle_segments=None):
    candidate = item["candidate"]
    review = item["review"]
    tags = [tag for tag in review.get("tags", []) if tag not in IGNORE_TAGS]
    notes = (review.get("notes") or "").strip()
    ai_caption = (candidate.get("ai_editor_caption") or "").strip()

    if ai_caption.lower() in BAD_CAPTION_PHRASES:
        ai_caption = ""

    if source == "none":
        return ""

    if source == "notes":
        return clean_caption(notes)

    if source == "tags":
        return caption_from_tags(tags)

    if source == "ai":
        return clean_caption(ai_caption)

    if source == "context":
        return caption_from_subtitles(subtitle_segments or [])

    return (
        caption_from_subtitles(subtitle_segments or [])
        or clean_caption(ai_caption)
        or caption_from_tags(tags)
    )


def clean_caption(text):
    text = " ".join((text or "").replace("\n", " ").split())

    if not text:
        return ""

    text = text[:70].strip()

    if len(text) < 6:
        return ""

    return text.upper()


def caption_from_tags(tags):
    for tag in tags:
        if tag in CAPTION_TAGS:
            return CAPTION_TAGS[tag]

    return ""


def caption_from_subtitles(subtitle_segments):
    for segment in subtitle_segments:
        text = clean_subtitle_text(segment.get("text", ""), "english")

        if not text:
            continue

        if len(text) < 8 or len(text) > 58:
            continue

        lower = text.lower()

        if lower in {"thank you", "okay", "yeah", "right", "come on"}:
            continue

        return clean_caption(text)

    return ""


def write_caption_file(output_dir, item_id, caption):
    caption_dir = output_dir / "_caption_text"
    caption_dir.mkdir(parents=True, exist_ok=True)
    path = caption_dir / f"{sanitize_filename(item_id)}.txt"
    path.write_text(caption, encoding="utf-8")
    return path


def clean_subtitle_text(text, subtitle_language="english"):
    for old, new in UNICODE_REPLACEMENTS.items():
        text = (text or "").replace(old, new)

    text = " ".join((text or "").replace("\n", " ").split())
    text = text.replace("{", "(").replace("}", ")")

    if subtitle_language == "raw":
        return text.strip()

    if not ENGLISH_LETTER_RE.search(text):
        return ""

    text = ENGLISH_ALLOWED_RE.sub(" ", text)
    text = " ".join(text.split()).strip()

    if not ENGLISH_LETTER_RE.search(text):
        return ""

    return text


def wrap_subtitle_text(text, line_width=28, max_lines=2, subtitle_language="english"):
    text = clean_subtitle_text(text, subtitle_language)

    if not text:
        return ""

    words = text.split()
    lines = []
    current = []

    for word in words:
        proposed = " ".join(current + [word])

        if current and len(proposed) > line_width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)

        if len(lines) >= max_lines:
            break

    if current and len(lines) < max_lines:
        lines.append(" ".join(current))

    return r"\N".join(lines[:max_lines])


def seconds_to_ass_time(value):
    value = max(0.0, safe_float(value))
    hours = int(value // 3600)
    minutes = int((value % 3600) // 60)
    seconds = value % 60
    return f"{hours}:{minutes:02d}:{seconds:05.2f}"


def remap_transcript_segments(transcript, clip_start, clip_end, pieces=None, subtitle_language="english"):
    segments = []

    if pieces is None:
        pieces = [{
            "source_start": 0.0,
            "source_end": max(0.0, clip_end - clip_start),
            "timeline_start": 0.0,
        }]

    for piece in pieces:
        piece_abs_start = clip_start + safe_float(piece["source_start"])
        piece_abs_end = clip_start + safe_float(piece["source_end"])
        piece_timeline_start = safe_float(piece.get("timeline_start"))

        for row in transcript:
            start = safe_float(row.get("start"))
            end = safe_float(row.get("end"), start)

            if end <= piece_abs_start or start >= piece_abs_end:
                continue

            text = clean_subtitle_text(row.get("text", ""), subtitle_language)

            if len(text) < 2:
                continue

            rel_start = piece_timeline_start + max(start, piece_abs_start) - piece_abs_start
            rel_end = piece_timeline_start + min(end, piece_abs_end) - piece_abs_start

            if rel_end - rel_start < 0.55:
                rel_end = rel_start + 0.95

            segments.append({
                "start": round(rel_start, 2),
                "end": round(rel_end, 2),
                "text": text,
            })

    segments.sort(key=lambda row: (row["start"], row["end"]))
    return segments


def should_add_subtitles(item, subtitle_mode, subtitle_segments):
    if not subtitle_segments or subtitle_mode == "none":
        return False

    tags = item_tags(item)
    candidate = item["candidate"]

    if subtitle_mode == "always":
        return True

    if subtitle_mode == "dialogue":
        return bool(tags & DIALOGUE_TAGS)

    return bool(tags & DIALOGUE_TAGS)


def write_subtitle_file(output_dir, item_id, subtitle_segments, subtitle_language="english"):
    subtitle_dir = output_dir / "_subtitle_ass"
    subtitle_dir.mkdir(parents=True, exist_ok=True)
    path = subtitle_dir / f"{sanitize_filename(item_id)}.ass"
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Dialogue,DejaVu Sans,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,1,5,0,2,70,70,230,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for segment in subtitle_segments:
        text = wrap_subtitle_text(segment.get("text", ""), subtitle_language=subtitle_language)

        if not text:
            continue

        lines.append(
            "Dialogue: 0,"
            f"{seconds_to_ass_time(segment['start'])},"
            f"{seconds_to_ass_time(segment['end'])},"
            f"Dialogue,,0,0,0,,{text}"
        )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def find_font():
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]

    for candidate in candidates:
        if Path(candidate).exists():
            return candidate

    return None


def filter_path(path):
    return str(path).replace("\\", "\\\\").replace("'", r"\'")


def build_video_filter(caption_file=None, subtitle_file=None, layout="crop"):
    if layout == "fit":
        base = (
            "split=2[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "gblur=sigma=24[bg];"
            "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
            "setsar=1"
        )
    else:
        base = (
            "scale='if(gte(a,9/16),-2,1080)':"
            "'if(gte(a,9/16),1920,-2)',"
            "crop=1080:1920,"
            "setsar=1"
        )

    filters = [base]

    if subtitle_file:
        filters.append(f"ass='{filter_path(subtitle_file)}'")

    if not caption_file:
        return ",".join(filters)

    font = find_font()
    font_part = f":fontfile={font}" if font else ""
    filters.append(
        "drawtext="
        f"textfile='{filter_path(caption_file)}'"
        f"{font_part}"
        ":fontcolor=white"
        ":fontsize=58"
        ":line_spacing=12"
        ":box=1"
        ":boxcolor=black@0.62"
        ":boxborderw=26"
        ":x=(w-text_w)/2"
        ":y=130"
    )
    return ",".join(filters)


def export_clip(
    input_path,
    output_path,
    caption_file=None,
    subtitle_file=None,
    layout="crop",
    trim_start=0.0,
    trim_end=0.0,
    crf=20,
    preset="veryfast",
):
    command = ["ffmpeg", "-y"]

    if trim_start > 0:
        command.extend(["-ss", str(trim_start)])

    command.extend(["-i", str(input_path)])

    if trim_end > 0:
        duration = probe_duration(input_path)
        trimmed_duration = max(0.1, duration - trim_start - trim_end)
        command.extend(["-t", str(trimmed_duration)])

    command.extend([
        "-vf",
        build_video_filter(caption_file, subtitle_file, layout),
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(output_path),
    ])
    subprocess.run(command, check=True)


def cut_source_clip(video_path, output_path, start, end):
    duration = max(0.1, safe_float(end) - safe_float(start))
    command = [
        "ffmpeg",
        "-y",
        "-ss",
        str(max(0.0, safe_float(start))),
        "-i",
        str(video_path),
        "-t",
        str(duration),
        "-c",
        "copy",
        str(output_path),
    ]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def probe_duration(path):
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return safe_float(result.stdout.strip(), 0.0)


def has_text_evidence(item):
    tags = item_tags(item)
    candidate = item.get("candidate", {})

    if tags & DIALOGUE_TAGS:
        return True

    if "transcript" in candidate.get("sources", []):
        return True

    if candidate.get("nearby_text"):
        return True

    for seed in candidate.get("seeds", []):
        if seed.get("source") == "transcript":
            return True

    return False


def is_action_clip(item):
    return bool(item_tags(item) & ACTION_TAGS)


def choose_layout(item, requested_layout="auto", use_subtitles=False):
    if requested_layout != "auto":
        return requested_layout

    duration = item_duration(item)
    candidate = item.get("candidate", {})

    if use_subtitles or has_text_evidence(item):
        return "fit"

    if is_action_clip(item) and (duration >= 90 or candidate.get("candidate_type") == "sequence"):
        return "fit"

    return "crop"


def clamp(value, low, high):
    return max(low, min(high, value))


def merge_windows(windows, merge_gap=1.5):
    if not windows:
        return []

    windows = sorted(windows, key=lambda row: (row["start"], row["end"]))
    merged = [dict(windows[0])]

    for window in windows[1:]:
        current = merged[-1]

        if window["start"] <= current["end"] + merge_gap:
            current["end"] = max(current["end"], window["end"])
            current["score"] = max(current["score"], window["score"])
            current["sources"] = sorted(set(current["sources"]) | set(window["sources"]))
            continue

        merged.append(dict(window))

    return merged


def action_compile_plan(
    item,
    clip_duration,
    target_duration=DEFAULT_ACTION_TARGET_DURATION,
    segment_before=2.0,
    segment_after=4.0,
    merge_gap=1.5,
    min_segment=4.0,
):
    candidate = item["candidate"]
    clip_start = safe_float(candidate.get("start"))
    windows = []

    for seed in candidate.get("seeds", []):
        source = seed.get("source")

        if source not in {"motion", "audio"}:
            continue

        seed_start = safe_float(seed.get("start")) - clip_start
        seed_end = safe_float(seed.get("end"), seed_start + clip_start) - clip_start
        center = clamp((seed_start + seed_end) / 2, 0.0, clip_duration)
        start = clamp(seed_start - segment_before, 0.0, clip_duration)
        end = clamp(seed_end + segment_after, 0.0, clip_duration)

        if end - start < min_segment:
            start = clamp(center - min_segment / 2, 0.0, clip_duration)
            end = clamp(start + min_segment, 0.0, clip_duration)

        windows.append({
            "start": round(start, 2),
            "end": round(end, 2),
            "score": safe_float(seed.get("score")),
            "sources": [source],
        })

    windows = merge_windows(windows, merge_gap)
    windows = sorted(windows, key=lambda row: row["score"], reverse=True)
    selected = []
    selected_duration = 0.0

    for window in windows:
        remaining = target_duration - selected_duration

        if remaining < min_segment:
            break

        segment = dict(window)
        duration = segment["end"] - segment["start"]

        if duration > remaining:
            segment["end"] = round(segment["start"] + remaining, 2)
            duration = remaining

        if duration < min_segment:
            continue

        selected.append(segment)
        selected_duration += duration

    selected = merge_windows(sorted(selected, key=lambda row: row["start"]), merge_gap)
    total_duration = sum(max(0.0, row["end"] - row["start"]) for row in selected)

    if not selected or total_duration >= clip_duration * 0.86:
        return None

    timeline = 0.0

    for segment in selected:
        segment["timeline_start"] = round(timeline, 2)
        segment["source_start"] = segment["start"]
        segment["source_end"] = segment["end"]
        timeline += segment["end"] - segment["start"]

    return selected


def should_action_compile(item, enabled, duration, threshold, compile_mixed=False):
    if not enabled or duration < threshold:
        return False

    if has_text_evidence(item) and not compile_mixed:
        return False

    return is_action_clip(item)


def export_action_compilation(
    clip_path,
    output_path,
    plan,
    caption_file=None,
    subtitle_file=None,
    layout="crop",
):
    with tempfile.TemporaryDirectory(prefix="shorts_action_", dir=output_path.parent) as tmp:
        tmp_dir = Path(tmp)
        segment_paths = []

        for index, segment in enumerate(plan):
            segment_path = tmp_dir / f"segment_{index:03d}.mp4"
            command = [
                "ffmpeg",
                "-y",
                "-ss",
                str(segment["start"]),
                "-i",
                str(clip_path),
                "-t",
                str(max(0.1, segment["end"] - segment["start"])),
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                str(segment_path),
            ]
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            segment_paths.append(segment_path)

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{path}'" for path in segment_paths) + "\n",
            encoding="utf-8",
        )
        concat_path = tmp_dir / "compiled_source.mp4"
        concat_command = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(concat_path),
        ]
        subprocess.run(concat_command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        export_clip(
            input_path=concat_path,
            output_path=output_path,
            caption_file=caption_file,
            subtitle_file=subtitle_file,
            layout=layout,
        )


def should_export(item, include_maybe=False):
    label = item["review"].get("label")

    if label in POSITIVE_LABELS:
        return True

    if include_maybe and label == "maybe":
        return True

    return False


def export_reviewed_shorts(
    run_dir,
    source_video=None,
    output_dir=None,
    include_maybe=False,
    caption_source="none",
    subtitle_mode="none",
    subtitle_language="english",
    layout="auto",
    action_compile=False,
    action_compile_over=170.0,
    action_target_duration=DEFAULT_ACTION_TARGET_DURATION,
    action_compile_mixed=False,
    trim_start=0.0,
    trim_end=0.0,
    limit=None,
    only_ids=None,
    dry_run=False,
):
    run_dir = Path(run_dir)
    output_dir = Path(output_dir) if output_dir else run_dir / "clips" / "shorts_edited"
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
    items = [item for item in collect_items(run_dir) if should_export(item, include_maybe)]
    if only_ids:
        wanted = set(only_ids)
        items = [item for item in items if item["item_id"] in wanted]
    transcript = load_transcript(run_dir)
    exported = []
    skipped = []
    temp_dirs = []

    if limit is not None:
        items = items[:limit]

    for item in items:
        clip_path = item["clip_path"]

        if not clip_path or not clip_path.exists():
            if not source_video:
                skipped.append({
                    "item_id": item["item_id"],
                    "reason": "missing source clip; pass --video ORIGINAL_VOD.mp4 to rebuild from timestamps",
                })
                continue

            clip_start = safe_float(item["candidate"].get("start"))
            clip_end = safe_float(item["candidate"].get("end"), clip_start + item_duration(item))

            if dry_run:
                clip_path = Path(source_video)
            else:
                tmp = tempfile.TemporaryDirectory(prefix="shorts_source_", dir=output_dir)
                temp_dirs.append(tmp)
                clip_path = Path(tmp.name) / f"{item['item_id']}_source.mp4"
                cut_source_clip(source_video, clip_path, clip_start, clip_end)

        duration = item_duration(item) or probe_duration(clip_path)
        clip_start = safe_float(item["candidate"].get("start"))
        clip_end = safe_float(item["candidate"].get("end"), clip_start + duration)
        compile_plan = None

        if should_action_compile(
            item,
            action_compile,
            duration,
            action_compile_over,
            action_compile_mixed,
        ):
            compile_plan = action_compile_plan(
                item=item,
                clip_duration=duration,
                target_duration=action_target_duration,
            )

        subtitle_pieces = compile_plan if compile_plan else None
        subtitle_segments = remap_transcript_segments(
            transcript,
            clip_start,
            clip_end,
            subtitle_pieces,
            subtitle_language,
        )
        use_subtitles = should_add_subtitles(item, subtitle_mode, subtitle_segments)
        selected_layout = choose_layout(item, layout, use_subtitles)
        caption = choose_caption(item, caption_source, subtitle_segments)
        caption_file = write_caption_file(output_dir, item["item_id"], caption) if caption and not dry_run else None
        subtitle_file = None

        if use_subtitles and not dry_run:
            subtitle_file = write_subtitle_file(
                output_dir,
                item["item_id"],
                subtitle_segments,
                subtitle_language,
            )

        label = item["review"].get("label") or "reviewed"
        tag_part = "_".join(item["review"].get("tags", [])[:3])
        compile_part = "_compiled" if compile_plan else ""
        output_name = sanitize_filename(f"edited_{item['item_id']}_{label}_{tag_part}{compile_part}") + ".mp4"
        output_path = output_dir / output_name

        action = "Would export" if dry_run else "Exporting"
        print(f"{action} {item['item_id']} -> {output_path}")
        print(
            f"  label={label} tags={item['review'].get('tags', [])} "
            f"caption={caption!r} layout={selected_layout} "
            f"subtitles={'on' if use_subtitles else 'off'}({len(subtitle_segments)})"
        )

        if compile_plan:
            total = sum(row["end"] - row["start"] for row in compile_plan)
            print(f"  action_compile={len(compile_plan)} segments, {total:.1f}s")

        if not dry_run:
            if compile_plan:
                export_action_compilation(
                    clip_path=clip_path,
                    output_path=output_path,
                    plan=compile_plan,
                    caption_file=caption_file,
                    subtitle_file=subtitle_file,
                    layout=selected_layout,
                )
            else:
                export_clip(
                    input_path=clip_path,
                    output_path=output_path,
                    caption_file=caption_file,
                    subtitle_file=subtitle_file,
                    layout=selected_layout,
                    trim_start=trim_start,
                    trim_end=trim_end,
                )

        exported.append({
            "item_id": item["item_id"],
            "source": str(clip_path),
            "output": str(output_path),
            "label": label,
            "tags": item["review"].get("tags", []),
            "caption": caption,
            "layout": selected_layout,
            "subtitles": use_subtitles,
            "subtitle_count": len(subtitle_segments) if use_subtitles else 0,
            "action_compile": compile_plan or [],
        })

    manifest = {
        "run_dir": str(run_dir),
        "output_dir": str(output_dir),
        "exported": exported,
        "skipped": skipped,
    }

    manifest_path = output_dir / "edited_shorts_manifest.json"
    if dry_run:
        print(f"Dry run: manifest not written. Planned path: {manifest_path}")
    else:
        manifest_path.write_text(json.dumps(manifest, indent=4, ensure_ascii=False), encoding="utf-8")
        print(f"Manifest saved: {manifest_path}")
    print(f"Exported: {len(exported)}")
    print(f"Skipped: {len(skipped)}")

    for tmp in temp_dirs:
        tmp.cleanup()

    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir")
    parser.add_argument("--video", default=None, help="Original source video, used when run clips were cleaned.")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--include-maybe", action="store_true")
    parser.add_argument("--caption-source", choices=["auto", "context", "notes", "tags", "ai", "none"], default="none")
    parser.add_argument("--subtitles", choices=["auto", "always", "dialogue", "none"], default="none")
    parser.add_argument("--subtitle-language", choices=["english", "raw"], default="english")
    parser.add_argument("--layout", choices=["auto", "crop", "fit"], default="auto")
    parser.add_argument("--action-compile", action="store_true")
    parser.add_argument("--action-compile-over", type=float, default=170.0)
    parser.add_argument("--action-target-duration", type=float, default=DEFAULT_ACTION_TARGET_DURATION)
    parser.add_argument("--action-compile-mixed", action="store_true")
    parser.add_argument("--trim-start", type=float, default=0.0)
    parser.add_argument("--trim-end", type=float, default=0.0)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only", nargs="*", default=None, help="Export only these clip ids, e.g. short_002")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    export_reviewed_shorts(
        run_dir=args.run_dir,
        source_video=args.video,
        output_dir=args.output_dir,
        include_maybe=args.include_maybe,
        caption_source=args.caption_source,
        subtitle_mode=args.subtitles,
        subtitle_language=args.subtitle_language,
        layout=args.layout,
        action_compile=args.action_compile,
        action_compile_over=args.action_compile_over,
        action_target_duration=args.action_target_duration,
        action_compile_mixed=args.action_compile_mixed,
        trim_start=args.trim_start,
        trim_end=args.trim_end,
        limit=args.limit,
        only_ids=args.only,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
