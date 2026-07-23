import json
import os
import whisper


def transcribe_video(video_path, data_dir, model_name="base", language="en", task="transcribe"):
    output_path = os.path.join(data_dir, "transcript.json")

    print(f"Loading Whisper model: {model_name}")
    model = whisper.load_model(model_name)

    print(f"Transcribing audio... language={language or 'auto'} task={task}")
    options = {"task": task}

    if language:
        options["language"] = language

    result = model.transcribe(video_path, **options)

    segments = []

    for seg in result.get("segments", []):
        segments.append({
            "start": round(seg["start"], 2),
            "end": round(seg["end"], 2),
            "text": seg["text"].strip()
        })

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(segments, f, indent=4, ensure_ascii=False)

    print(f"Transcript saved: {output_path}")
    return segments
