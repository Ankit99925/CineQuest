import re

def clean_text(text):
    # split into lines first
    lines = text.split("\n")

    cleaned_lines = []

    for line in lines:
        # remove weird chars
        line = re.sub(r'[^a-zA-Z0-9\s.,!?]', '', line)

        # remove extra spaces
        line = re.sub(r'\s+', ' ', line).strip()

        if is_useful(line):
            cleaned_lines.append(line)

    return cleaned_lines


def is_useful(text):
    if len(text) < 12:
        return False

    # must contain real words
    if not re.search(r'[a-zA-Z]{3,}', text):
        return False

    # filter heavy garbage (too many symbols or numbers)
    if len(re.findall(r'[a-zA-Z]', text)) < len(text) * 0.5:
        return False

    return True

def is_objective_line(text):
    text_lower = text.lower()

    # strongest signal
    if "objective" in text_lower:
        return True

    # action words (gameplay instructions)
    action_words = ["use", "enter", "reach", "talk", "find", "go to"]

    return any(word in text_lower for word in action_words)
