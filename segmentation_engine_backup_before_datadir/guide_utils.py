import json
import re

GUIDE_PATH = "/home/bhopali/cinequest/data/guide.json"


def normalize(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_guide():
    with open(GUIDE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def matches_guide(text, guide=None):
    if guide is None:
        guide = load_guide()

    text_norm = normalize(text)

    if not text_norm:
        return False

    # mission title match
    mission = normalize(guide.get("mission", ""))
    if mission and mission in text_norm:
        return True

    # keyword match
    for keyword in guide.get("keywords", []):
        keyword_norm = normalize(keyword)

        if keyword_norm and keyword_norm in text_norm:
            return True

    # step word match
    for step in guide.get("steps", []):
        step_norm = normalize(step)

        for word in step_norm.split():
            if len(word) > 4 and word in text_norm:
                return True

    return False
