import json
import re



def normalize(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def score_match(text, guide):
    text = normalize(text)

    score = 0
    matched = []

    for keyword in guide.get("keywords", []):
        keyword_norm = normalize(keyword)

        if keyword_norm and keyword_norm in text:
            score += 3
            matched.append(keyword)

    for step in guide.get("steps", []):
        step_norm = normalize(step)

        for word in step_norm.split():
            if len(word) > 3 and word in text:
                score += 1
                matched.append(word)

    return score, list(set(matched))


def match_timeline_to_guide(guide_path, data_dir):
    guide = load_json(guide_path)
    timeline = load_json(os.path.join(data_dir, "events.json"))

    matches = []

    for event in timeline:
        score, matched_terms = score_match(event.get("text", ""), guide)

        result = {
            "start": event["start"],
            "end": event["end"],
            "text": event.get("text", ""),
            "mission": guide.get("mission", ""),
            "score": score,
            "matched_terms": matched_terms,
            "is_match": score >= 3
        }

        matches.append(result)

    # sort matches by score, highest first
    matches = sorted(matches, key=lambda x: x["score"], reverse=True)

    # keep only strong matches
    top_matches = [m for m in matches if m["score"] >= 3]

    # fallback: if nothing strong, take best 2 anyway
    if not top_matches:
        top_matches = matches[:2]

    with open(os.path.join(data_dir, "guide_matches.json"), "w", encoding="utf-8") as f:
        json.dump(top_matches, f, indent=4)

    print(f"Guide matches saved: {os.path.join(data_dir, "guide_matches.json")}")

    return top_matches


if __name__ == "__main__":
    matches = match_timeline_to_guide()

    print("\n=== GUIDE MATCHES ===")
    for m in matches:
        print(m)
