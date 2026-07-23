import json
import os

try:
    import joblib
except Exception:
    joblib = None


DEFAULT_SHORTS_MAX_DURATION = 179


def load_json(path):
    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_motion_events(data_dir):
    return load_json(os.path.join(data_dir, "motion_events.json"))
    

def load_audio_events(data_dir):
    return load_json(os.path.join(data_dir, "audio_events.json"))
    

def load_ocr_events(data_dir):
    return load_json(os.path.join(data_dir, "events.json"))


def load_transcript(data_dir):
    return load_json(os.path.join(data_dir, "transcript.json"))


def overlaps(a_start, a_end, b_start, b_end):
    return a_start <= b_end and b_start <= a_end


def clamp(value, low, high):
    return max(low, min(high, value))


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def text_score(text):
    if not text:
        return 0.0

    lower = text.lower()
    words = [w for w in lower.replace("\n", " ").split(" ") if w.strip()]
    score = min(len(words), 16) * 1.2

    if "?" in text:
        score += 5

    if "!" in text:
        score += 6

    strong_terms = [
        "boss",
        "fight",
        "kill",
        "dead",
        "death",
        "win",
        "lost",
        "escape",
        "found",
        "quest",
        "mission",
        "objective",
        "talk",
        "help",
        "save",
        "attack",
        "ambush",
        "betray",
        "secret",
        "reward",
        "level",
        "rare",
        "legendary",
    ]

    score += sum(4 for term in strong_terms if term in lower)
    return score


def normalize(value, scale):
    if scale <= 0:
        return 0.0

    return clamp(value / scale, 0.0, 1.0)


def percentile(values, ratio):
    values = sorted(v for v in values if v is not None)
    if not values:
        return 0.0

    index = int(round((len(values) - 1) * ratio))
    return float(values[index])


def merge_texts(existing, new_items, limit=8):
    seen = set(existing)
    merged = list(existing)

    for item in new_items:
        if item and item not in seen:
            merged.append(item)
            seen.add(item)

        if len(merged) >= limit:
            break

    return merged


def make_seed(source, start, end, score, reason, text=None, raw=None):
    start = max(0.0, safe_float(start))
    end = max(start, safe_float(end, start))

    return {
        "source": source,
        "start": start,
        "end": end,
        "score": round(float(score), 3),
        "reason": reason,
        "texts": [text] if text else [],
        "raw": raw or {},
    }


def build_evidence_seeds(data_dir):
    motion_events = load_motion_events(data_dir)
    audio_events = load_audio_events(data_dir)
    ocr_events = load_ocr_events(data_dir)
    transcript = load_transcript(data_dir)

    motion_scale = percentile(
        [safe_float(m.get("max_motion_score")) for m in motion_events],
        0.90,
    ) or 40.0
    audio_scale = percentile(
        [safe_float(a.get("max_audio_score")) for a in audio_events],
        0.90,
    ) or 1.0

    seeds = []

    for event in motion_events:
        strength = normalize(safe_float(event.get("max_motion_score")), motion_scale)
        score = 35 + strength * 35
        seeds.append(
            make_seed(
                source="motion",
                start=event.get("start", 0),
                end=event.get("end", event.get("start", 0)),
                score=score,
                reason="motion spike",
                raw=event,
            )
        )

    for event in audio_events:
        strength = normalize(safe_float(event.get("max_audio_score")), audio_scale)
        score = 30 + strength * 35
        seeds.append(
            make_seed(
                source="audio",
                start=event.get("start", 0),
                end=event.get("end", event.get("start", 0)),
                score=score,
                reason="audio spike",
                raw=event,
            )
        )

    for event in ocr_events:
        text = event.get("text", "")
        score = 20 + min(text_score(text), 35)
        seeds.append(
            make_seed(
                source="ocr",
                start=event.get("start", 0),
                end=event.get("end", event.get("start", 0)),
                score=score,
                reason="screen text",
                text=text,
                raw=event,
            )
        )

    for segment in transcript:
        text = segment.get("text", "")
        score = 15 + min(text_score(text), 30)
        if score < 24:
            continue

        seeds.append(
            make_seed(
                source="transcript",
                start=segment.get("start", 0),
                end=segment.get("end", segment.get("start", 0)),
                score=score,
                reason="spoken dialogue",
                text=text,
                raw=segment,
            )
        )

    return seeds


def candidate_from_seed(seed, before_buffer, after_buffer, min_duration, max_duration):
    start = max(0.0, seed["start"] - before_buffer)
    end = seed["end"] + after_buffer

    if end - start < min_duration:
        missing = min_duration - (end - start)
        start = max(0.0, start - missing * 0.45)
        end = end + missing * 0.55

    if end - start > max_duration:
        center = (seed["start"] + seed["end"]) / 2
        start = max(0.0, center - max_duration * 0.45)
        end = start + max_duration

    return {
        "start": round(start, 2),
        "end": round(end, 2),
        "evidence_start": seed["start"],
        "evidence_end": seed["end"],
        "sources": [seed["source"]],
        "reasons": [seed["reason"]],
        "source_scores": {seed["source"]: seed["score"]},
        "nearby_text": list(seed.get("texts", [])),
        "seeds": [seed],
    }


def merge_candidate(current, seed, before_buffer, after_buffer, max_duration, merge_gap):
    proposed_start = min(current["start"], max(0.0, seed["start"] - before_buffer))
    proposed_end = max(current["end"], seed["end"] + after_buffer)

    if seed["start"] - current["end"] > merge_gap:
        return None

    if proposed_end - proposed_start > max_duration:
        return None

    merged = dict(current)
    merged["start"] = round(proposed_start, 2)
    merged["end"] = round(proposed_end, 2)
    merged["evidence_start"] = min(current["evidence_start"], seed["start"])
    merged["evidence_end"] = max(current["evidence_end"], seed["end"])
    merged["sources"] = sorted(set(current["sources"] + [seed["source"]]))
    merged["reasons"] = sorted(set(current["reasons"] + [seed["reason"]]))
    merged["source_scores"] = dict(current["source_scores"])
    merged["source_scores"][seed["source"]] = max(
        merged["source_scores"].get(seed["source"], 0),
        seed["score"],
    )
    merged["nearby_text"] = merge_texts(current.get("nearby_text", []), seed.get("texts", []))
    merged["seeds"] = current["seeds"] + [seed]
    return merged


def build_candidate_windows(seeds, before_buffer, after_buffer, min_duration, max_duration, merge_gap):
    if not seeds:
        return []

    seeds = sorted(seeds, key=lambda item: (item["start"], item["end"]))
    candidates = []
    current = candidate_from_seed(
        seeds[0],
        before_buffer=before_buffer,
        after_buffer=after_buffer,
        min_duration=min_duration,
        max_duration=max_duration,
    )

    for seed in seeds[1:]:
        merged = merge_candidate(
            current,
            seed,
            before_buffer=before_buffer,
            after_buffer=after_buffer,
            max_duration=max_duration,
            merge_gap=merge_gap,
        )

        if merged is not None:
            current = merged
            continue

        candidates.append(current)
        current = candidate_from_seed(
            seed,
            before_buffer=before_buffer,
            after_buffer=after_buffer,
            min_duration=min_duration,
            max_duration=max_duration,
        )

    candidates.append(current)
    return candidates


def score_candidate(candidate, min_duration, max_duration):
    source_scores = candidate.get("source_scores", {})
    duration = candidate["end"] - candidate["start"]
    sources = set(candidate.get("sources", []))

    motion_score = source_scores.get("motion", 0)
    audio_score = source_scores.get("audio", 0)
    text_score_value = max(source_scores.get("ocr", 0), source_scores.get("transcript", 0))

    diversity_bonus = max(0, len(sources) - 1) * 12
    text_bonus = min(sum(text_score(t) for t in candidate.get("nearby_text", [])), 24)

    if min_duration <= duration <= max_duration:
        duration_score = 12
    else:
        duration_score = -12

    if 15 <= duration <= 40:
        duration_score += 8

    if duration > 75:
        duration_score -= min((duration - 75) * 0.18, 18)

    if (
        candidate.get("candidate_type") == "sequence"
        and 75 <= duration <= max_duration
        and ("transcript" in sources or "ocr" in sources)
    ):
        duration_score += 12

    final_score = (
        motion_score * 0.45
        + audio_score * 0.35
        + text_score_value * 0.25
        + diversity_bonus
        + text_bonus
        + duration_score
    )

    reason_bits = []
    if motion_score:
        reason_bits.append("motion")
    if audio_score:
        reason_bits.append("audio")
    if text_score_value:
        reason_bits.append("text")

    candidate["duration"] = round(duration, 2)
    candidate["motion_score"] = round(motion_score, 2)
    candidate["audio_score"] = round(audio_score, 2)
    candidate["ocr_boost"] = round(text_score_value + text_bonus, 2)
    candidate["final_score"] = round(final_score, 2)
    candidate["reason"] = "+".join(reason_bits) if reason_bits else "weak_evidence"
    candidate["type"] = "short_candidate"
    candidate.setdefault("candidate_type", "moment")
    return candidate


def merge_source_scores(items):
    merged = {}

    for item in items:
        for source, score in item.get("source_scores", {}).items():
            merged[source] = max(merged.get(source, 0), score)

    return merged


def combine_sequence(items, min_duration, max_duration):
    start = min(item["start"] for item in items)
    end = max(item["end"] for item in items)
    sources = sorted(set(source for item in items for source in item.get("sources", [])))
    reasons = sorted(set(reason for item in items for reason in item.get("reasons", [])))
    texts = []
    seeds = []

    for item in items:
        texts = merge_texts(texts, item.get("nearby_text", []))
        seeds.extend(item.get("seeds", []))

    candidate = {
        "start": round(start, 2),
        "end": round(end, 2),
        "evidence_start": min(item.get("evidence_start", item["start"]) for item in items),
        "evidence_end": max(item.get("evidence_end", item["end"]) for item in items),
        "sources": sources,
        "reasons": reasons,
        "source_scores": merge_source_scores(items),
        "nearby_text": texts,
        "seeds": seeds,
        "candidate_type": "sequence",
        "sequence_count": len(items),
        "sequence_children": [
            {
                "start": item.get("start"),
                "end": item.get("end"),
                "final_score": item.get("final_score"),
                "reason": item.get("reason"),
            }
            for item in items
        ],
    }
    candidate = score_candidate(candidate, min_duration, max_duration)
    best_child_score = max(safe_float(item.get("final_score")) for item in items)
    sequence_bonus = min(28, (len(items) - 1) * 9)
    candidate["final_score"] = round(
        max(safe_float(candidate.get("final_score")), best_child_score + sequence_bonus),
        2,
    )
    candidate["reason"] = f"sequence:{candidate.get('reason', 'mixed')}"
    return candidate


def build_sequence_candidates(candidates, min_duration, max_duration, context_gap):
    if not candidates:
        return []

    ordered = sorted(candidates, key=lambda item: (item["start"], item["end"]))
    sequences = []

    for start_index, first in enumerate(ordered):
        group = [first]
        current_end = first["end"]

        for item in ordered[start_index + 1:]:
            gap = item["start"] - current_end

            if gap > context_gap:
                break

            proposed_end = max(current_end, item["end"])

            if proposed_end - group[0]["start"] > max_duration:
                break

            group.append(item)
            current_end = proposed_end

            if len(group) >= 2:
                sequences.append(combine_sequence(group, min_duration, max_duration))

    unique = {}
    for sequence in sequences:
        key = (int(round(sequence["start"])), int(round(sequence["end"])))
        existing = unique.get(key)

        if existing is None or sequence.get("final_score", 0) > existing.get("final_score", 0):
            unique[key] = sequence

    return list(unique.values())


def shorts_feature_vector(candidate):
    sources = set(candidate.get("sources", []))
    duration = safe_float(candidate.get("duration"))
    final_score = safe_float(candidate.get("final_score"))
    motion_score = safe_float(candidate.get("motion_score"))
    audio_score = safe_float(candidate.get("audio_score"))
    ocr_score = safe_float(candidate.get("ocr_boost"))
    text_count = len(candidate.get("nearby_text", []))
    is_sequence = candidate.get("candidate_type") == "sequence"
    sequence_count = safe_float(candidate.get("sequence_count"), 1)

    return [
        duration,
        final_score,
        motion_score,
        audio_score,
        ocr_score,
        float("motion" in sources),
        float("audio" in sources),
        float("ocr" in sources),
        float("transcript" in sources),
        float(len(sources)),
        float(text_count),
        float(is_sequence),
        sequence_count,
    ]


def apply_shorts_ranker(candidates, model_path):
    if not model_path or not os.path.exists(model_path) or joblib is None:
        return candidates, False

    model = joblib.load(model_path)

    for candidate in candidates:
        features = [shorts_feature_vector(candidate)]

        if hasattr(model, "predict_proba"):
            probability = float(model.predict_proba(features)[0][1])
        else:
            probability = float(model.predict(features)[0])

        candidate["ranker_score"] = round(probability, 4)
        candidate["final_score_rule"] = candidate.get("final_score", 0)
        final_score = safe_float(candidate.get("final_score")) * 0.45 + probability * 100 * 0.55
        sources = set(candidate.get("sources", []))
        duration = safe_float(candidate.get("duration"))

        if (
            candidate.get("candidate_type") == "sequence"
            and 75 <= duration <= DEFAULT_SHORTS_MAX_DURATION
            and ("transcript" in sources or "ocr" in sources)
        ):
            final_score += 10

        if (
            50 <= duration <= 65
            and ("transcript" in sources or "ocr" in sources)
            and candidate.get("candidate_type") != "sequence"
        ):
            final_score -= 7

        candidate["final_score"] = round(final_score, 2)

    return candidates, True


def candidate_overlaps_existing(candidate, selected, min_gap):
    c_start = candidate["start"]
    c_end = candidate["end"]

    for chosen in selected:
        if overlaps(c_start - min_gap, c_end + min_gap, chosen["start"], chosen["end"]):
            return True

    return False


def select_candidates(candidates, max_candidates, min_gap, min_score, min_candidates=0):
    eligible = [
        candidate
        for candidate in candidates
        if candidate.get("final_score", 0) >= min_score
    ]
    ranked = sorted(eligible, key=lambda item: item["final_score"], reverse=True)
    ranked_all = sorted(candidates, key=lambda item: item["final_score"], reverse=True)
    selected = []
    rejected = []
    selected_keys = set()

    def candidate_key(candidate):
        return (
            round(safe_float(candidate.get("start")), 2),
            round(safe_float(candidate.get("end")), 2),
            candidate.get("candidate_type"),
        )

    def candidate_priority(candidate):
        score = safe_float(candidate.get("final_score"))
        duration = safe_float(candidate.get("duration"))
        sources = set(candidate.get("sources", []))

        if candidate.get("candidate_type") == "sequence":
            score += 8

            if "transcript" in sources or "ocr" in sources:
                score += 8

            if duration >= 90:
                score += 4

        return score

    def maybe_select(candidate, fallback=False):
        if candidate_overlaps_existing(candidate, selected, min_gap):
            rejected.append({
                "start": candidate["start"],
                "end": candidate["end"],
                "final_score": candidate["final_score"],
                "reason": "too close to stronger candidate",
            })
            return False

        if fallback:
            candidate["threshold_fallback"] = True

        selected_keys.add(candidate_key(candidate))
        selected.append(candidate)
        return True

    ranked = sorted(ranked, key=candidate_priority, reverse=True)
    ranked_all = sorted(ranked_all, key=candidate_priority, reverse=True)

    for candidate in ranked:
        maybe_select(candidate)

        if max_candidates is not None and len(selected) >= max_candidates:
            break

    if len(selected) < min_candidates:
        for candidate in ranked_all:
            if candidate_key(candidate) in selected_keys:
                continue

            if candidate.get("final_score", 0) >= min_score:
                continue

            maybe_select(candidate, fallback=True)

            if len(selected) >= min_candidates:
                break

            if max_candidates is not None and len(selected) >= max_candidates:
                break

    selected = sorted(selected, key=lambda item: item["start"])

    for i, candidate in enumerate(selected):
        start_label = int(round(candidate["start"]))
        end_label = int(round(candidate["end"]))
        candidate["id"] = f"short_{i:03d}"
        candidate["clip_filename"] = f"short_{i:03d}_{start_label}_{end_label}.mp4"

    return selected, rejected


def build_shorts_candidates(
    data_dir,
    min_duration=12,
    max_duration=DEFAULT_SHORTS_MAX_DURATION,
    preferred_duration=60,
    before_buffer=6,
    after_buffer=8,
    max_candidates=None,
    min_score=50,
    min_candidates=0,
    min_gap=20,
    merge_gap=5,
    context_gap=35,
    include_sequences=True,
    ranker_model_path="models/shorts_clip_ranker.joblib",
):
    max_duration = min(max_duration, DEFAULT_SHORTS_MAX_DURATION)
    window_max_duration = min(max_duration, preferred_duration)
    seeds = build_evidence_seeds(data_dir)
    windows = build_candidate_windows(
        seeds,
        before_buffer=before_buffer,
        after_buffer=after_buffer,
        min_duration=min_duration,
        max_duration=window_max_duration,
        merge_gap=merge_gap,
    )

    candidates = []
    for window in windows:
        candidates.append(score_candidate(window, min_duration, max_duration))

    if include_sequences:
        candidates.extend(
            build_sequence_candidates(
                candidates,
                min_duration=min_duration,
                max_duration=max_duration,
                context_gap=context_gap,
            )
        )

    candidates, ranker_applied = apply_shorts_ranker(candidates, ranker_model_path)
    candidates, rejected = select_candidates(
        candidates,
        max_candidates=max_candidates,
        min_gap=min_gap,
        min_score=min_score,
        min_candidates=min_candidates,
    )

    os.makedirs(data_dir, exist_ok=True)

    candidates_path = os.path.join(data_dir, "shorts_candidates.json")
    report_path = os.path.join(data_dir, "shorts_debug_report.json")

    with open(candidates_path, "w", encoding="utf-8") as f:
        json.dump(candidates, f, indent=4)

    report = {
        "seed_count": len(seeds),
        "window_count": len(windows),
        "selected_count": len(candidates),
        "rejected_count": len(rejected),
        "settings": {
            "min_duration": min_duration,
            "max_duration": max_duration,
            "preferred_duration": preferred_duration,
            "before_buffer": before_buffer,
            "after_buffer": after_buffer,
            "max_candidates": max_candidates,
            "min_score": min_score,
            "min_candidates": min_candidates,
            "min_gap": min_gap,
            "merge_gap": merge_gap,
            "context_gap": context_gap,
            "include_sequences": include_sequences,
            "ranker_model_path": ranker_model_path,
            "ranker_applied": ranker_applied,
        },
        "selected": [
            {
                "id": item.get("id"),
                "start": item.get("start"),
                "end": item.get("end"),
                "final_score": item.get("final_score"),
                "reason": item.get("reason"),
                "candidate_type": item.get("candidate_type"),
                "sequence_count": item.get("sequence_count"),
                "threshold_fallback": item.get("threshold_fallback", False),
                "ranker_score": item.get("ranker_score"),
                "sources": item.get("sources", []),
            }
            for item in candidates
        ],
        "rejected": rejected[:50],
    }

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)

    print(f"Shorts candidates saved: {candidates_path}")
    print(f"Shorts debug report saved: {report_path}")

    return candidates


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("data_dir")
    args = parser.parse_args()

    candidates = build_shorts_candidates(args.data_dir)

    print("\n=== SHORTS CANDIDATES ===")
    for c in candidates:
        print(c)
