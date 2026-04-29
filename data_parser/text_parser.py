import argparse
import json
import re
from pathlib import Path


def clean_line(line):
    return re.sub(r"\s+", " ", line).strip()


def parse_txt_guide(input_path, output_path):
    input_path = Path(input_path)
    output_path = Path(output_path)

    raw = input_path.read_text(encoding="utf-8", errors="ignore")

    lines = [clean_line(line) for line in raw.splitlines()]
    lines = [line for line in lines if len(line) > 20]

    keywords = set()
    for line in lines:
        for word in re.findall(r"[A-Za-z]{5,}", line.lower()):
            keywords.add(word)

    guide = {
        "source": str(input_path),
        "mission": input_path.stem,
        "type": "guide",
        "keywords": sorted(list(keywords))[:100],
        "steps": lines[:300]
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(guide, indent=4), encoding="utf-8")

    print(f"Parsed guide saved to: {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Path to raw guide txt file")
    parser.add_argument("--output", default="data/guide.json", help="Path to output guide json")

    args = parser.parse_args()

    parse_txt_guide(args.input, args.output)
