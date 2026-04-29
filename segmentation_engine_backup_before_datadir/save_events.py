import json
import os


def save_events(events, data_dir):
    os.makedirs(data_dir, exist_ok=True)

    output_path = os.path.join(data_dir, "events.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(events, f, indent=4)

    print(f"Events saved: {output_path}")
