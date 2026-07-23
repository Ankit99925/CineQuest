import argparse
import json
import mimetypes
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


REVIEW_LABELS = [
    "upload_ready",
    "usable_with_edit",
    "maybe",
    "not_interesting",
    "bad_clip",
    "too_much_dead_air",
    "menu_loading",
    "broken_file",
]

REVIEW_TAGS = [
    "funny",
    "action",
    "combat",
    "fail",
    "dramatic",
    "dialogue",
    "surprise",
    "skill",
    "discovery",
    "weird",
    "satisfying",
    "rage",
    "needs_trim",
    "too_long",
    "bad_start",
    "bad_end",
    "incomplete",
    "needs_context",
    "good_moment_bad_cut",
    "action_cut_off",
    "cutscene",
    "bad_audio",
    "needs_caption",
    "good_hook",
    "good_payoff",
]


def load_json(path, default=None):
    path = Path(path)

    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")

    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

    tmp_path.replace(path)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def item_key(item, index):
    return (
        item.get("clip_id")
        or item.get("id")
        or f"short_{index:03d}"
    )


def find_clip_file(clips_dir, item, index):
    clip_filename = item.get("clip_filename")

    if clip_filename:
        path = clips_dir / clip_filename

        if path.exists():
            return path

    clip_id = item_key(item, index)
    matches = sorted(clips_dir.glob(f"{clip_id}_*.mp4"))

    if matches:
        return matches[0]

    all_clips = sorted(clips_dir.glob("*.mp4"))

    if index < len(all_clips):
        return all_clips[index]

    return None


def collect_items(run_dir):
    run_dir = Path(run_dir)
    data_dir = run_dir / "data"
    clips_dir = run_dir / "clips" / "shorts"
    candidates = load_json(data_dir / "shorts_candidates.json", [])
    metadata = load_json(data_dir / "shorts_metadata.json", [])
    metadata_by_id = {}

    for i, item in enumerate(metadata):
        metadata_by_id[item_key(item, i)] = item

    items = []

    for i, candidate in enumerate(candidates):
        key = item_key(candidate, i)
        merged = dict(candidate)
        merged.update(metadata_by_id.get(key, {}))
        clip_file = find_clip_file(clips_dir, merged, i)

        items.append({
            "item_id": key,
            "clip_index": i,
            "clip_path": str(clip_file) if clip_file else None,
            "clip_exists": bool(clip_file and clip_file.exists()),
            "start": merged.get("start"),
            "end": merged.get("end"),
            "duration": merged.get("duration"),
            "reason": merged.get("reason"),
            "candidate_type": merged.get("candidate_type"),
            "sequence_count": merged.get("sequence_count"),
            "final_score": merged.get("final_score"),
            "ranker_score": merged.get("ranker_score"),
            "ai_editor_keep": merged.get("ai_editor_keep"),
            "ai_editor_score": merged.get("ai_editor_score"),
            "ai_editor_type": merged.get("ai_editor_type"),
            "ai_editor_reason": merged.get("ai_editor_reason"),
            "ai_editor_problem": merged.get("ai_editor_problem"),
            "ai_editor_caption": merged.get("ai_editor_caption"),
            "ai_editor_plan": merged.get("ai_editor_plan"),
            "sources": merged.get("sources", []),
            "nearby_text": merged.get("nearby_text", []),
            "transcript_text": merged.get("transcript_text", ""),
        })

    return sorted(items, key=lambda item: safe_float(item.get("start")))


def summarize_reviews(reviews):
    label_counts = Counter()
    tag_counts = Counter()

    for review in reviews.values():
        label_counts[review.get("label") or "unreviewed"] += 1

        for tag in review.get("tags", []):
            tag_counts[tag] += 1

    return {
        "review_count": len(reviews),
        "label_counts": dict(label_counts),
        "tag_counts": dict(tag_counts),
    }


def html_page():
    labels_json = json.dumps(REVIEW_LABELS)
    tags_json = json.dumps(REVIEW_TAGS)

    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Shorts Clip Review</title>
  <style>
    body {{ margin: 0; background: #101214; color: #e8ecef; font-family: Arial, sans-serif; }}
    .app {{ display: grid; grid-template-columns: minmax(0, 1fr) 360px; min-height: 100vh; }}
    .player {{ padding: 18px; }}
    video {{ width: 100%; max-height: 72vh; background: #000; }}
    .bar {{ display: flex; gap: 8px; align-items: center; margin-top: 10px; }}
    button {{ background: #252b31; color: #f2f5f7; border: 1px solid #3c4650; border-radius: 6px; padding: 8px 10px; cursor: pointer; }}
    button.active {{ background: #1f6feb; border-color: #58a6ff; }}
    button.good {{ background: #1f6b3a; border-color: #2ea043; }}
    button.bad {{ background: #6b2626; border-color: #f85149; }}
    input[type=range] {{ flex: 1; }}
    aside {{ border-left: 1px solid #30363d; padding: 16px; overflow-y: auto; }}
    .meta {{ color: #aeb8c2; font-size: 13px; line-height: 1.45; }}
    .labels, .tags {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }}
    .tag {{ font-size: 12px; padding: 7px 8px; }}
    textarea {{ width: 100%; min-height: 84px; background: #0b0d0f; color: #f2f5f7; border: 1px solid #3c4650; border-radius: 6px; padding: 8px; box-sizing: border-box; }}
    .list {{ margin-top: 12px; display: grid; gap: 6px; }}
    .row {{ text-align: left; font-size: 12px; }}
    .row.reviewed {{ border-color: #2ea043; }}
  </style>
</head>
<body>
<div class="app">
  <main class="player">
    <video id="video" controls></video>
    <div class="bar">
      <button onclick="prevClip()">Prev</button>
      <button onclick="togglePlay()">Play</button>
      <button onclick="nextClip()">Next</button>
      <input id="seek" type="range" min="0" max="1000" value="0">
      <span id="time">0:00 / 0:00</span>
    </div>
  </main>
  <aside>
    <h2 id="title">Shorts Review</h2>
    <div id="meta" class="meta"></div>
    <h3>Label</h3>
    <div id="labels" class="labels"></div>
    <h3>Tags</h3>
    <div id="tags" class="tags"></div>
    <h3>Notes</h3>
    <textarea id="notes" placeholder="What makes it upload-worthy or bad?"></textarea>
    <div class="bar">
      <button class="good" onclick="saveReview()">Save</button>
      <button onclick="nextUnreviewed()">Next unreviewed</button>
    </div>
    <div id="saveStatus" class="meta">Autosave ready</div>
    <div id="summary" class="meta"></div>
    <div id="clipList" class="list"></div>
  </aside>
</div>
<script>
const LABELS = {labels_json};
const TAGS = {tags_json};
let state = null;
let index = 0;
let currentLabel = null;
let currentTags = new Set();
let autosaveTimer = null;
let dirty = false;

async function loadState() {{
  state = await (await fetch('/api/state')).json();
  index = Math.min(index, Math.max(state.items.length - 1, 0));
  render();
}}

function item() {{ return state.items[index]; }}

function reviewFor(id) {{ return state.reviews[id] || {{}}; }}

function render() {{
  const it = item();
  if (!it) return;
  const review = reviewFor(it.item_id);
  currentLabel = review.label || null;
  currentTags = new Set(review.tags || []);
  document.getElementById('title').textContent = `${{index + 1}} / ${{state.items.length}}  ${{it.item_id}}`;
  document.getElementById('video').src = `/clip?id=${{encodeURIComponent(it.item_id)}}`;
  document.getElementById('notes').value = review.notes || '';
  document.getElementById('meta').innerHTML =
    `Time: ${{it.start}} - ${{it.end}} (${{Number(it.duration || 0).toFixed(1)}}s)<br>` +
    `Score: ${{it.final_score ?? ''}} Ranker: ${{it.ranker_score ?? ''}}<br>` +
    `AI editor: ${{it.ai_editor_score ?? ''}} ${{it.ai_editor_type || ''}} ${{it.ai_editor_keep === true ? 'keep' : ''}}<br>` +
    `AI reason: ${{it.ai_editor_reason || it.ai_editor_problem || ''}}<br>` +
    `AI caption: ${{it.ai_editor_caption || ''}}<br>` +
    `Type: ${{it.candidate_type || ''}} ${{it.sequence_count ? '(' + it.sequence_count + ')' : ''}}<br>` +
    `Reason: ${{it.reason || ''}}<br>` +
    `Sources: ${{(it.sources || []).join(', ')}}<br>` +
    `Text: ${{(it.nearby_text || []).join(' | ')}}`;
  renderLabels();
  renderTags();
  renderSummary();
  renderList();
}}

function setSaveStatus(text) {{
  document.getElementById('saveStatus').textContent = text;
}}

function markDirty() {{
  dirty = true;
  setSaveStatus('Unsaved changes...');
  clearTimeout(autosaveTimer);
  autosaveTimer = setTimeout(() => saveReview({{silent: true}}), 500);
}}

function renderLabels() {{
  const root = document.getElementById('labels');
  root.innerHTML = '';
  LABELS.forEach((label, i) => {{
    const btn = document.createElement('button');
    btn.textContent = `${{i + 1}}. ${{label}}`;
    btn.className = currentLabel === label ? 'active' : '';
    btn.onclick = () => {{ currentLabel = label; renderLabels(); markDirty(); }};
    root.appendChild(btn);
  }});
}}

function renderTags() {{
  const root = document.getElementById('tags');
  root.innerHTML = '';
  TAGS.forEach(tag => {{
    const btn = document.createElement('button');
    btn.textContent = tag;
    btn.className = currentTags.has(tag) ? 'tag active' : 'tag';
    btn.onclick = () => {{
      if (currentTags.has(tag)) currentTags.delete(tag);
      else currentTags.add(tag);
      renderTags();
      markDirty();
    }};
    root.appendChild(btn);
  }});
}}

function renderSummary() {{
  document.getElementById('summary').textContent =
    `Reviewed: ${{state.summary.review_count}} | Labels: ${{JSON.stringify(state.summary.label_counts)}}`;
}}

function renderList() {{
  const root = document.getElementById('clipList');
  root.innerHTML = '';
  state.items.forEach((it, i) => {{
    const btn = document.createElement('button');
    btn.className = 'row' + (state.reviews[it.item_id] ? ' reviewed' : '');
    btn.textContent = `${{i + 1}}. ${{it.start}}-${{it.end}}  ${{state.reviews[it.item_id]?.label || 'unreviewed'}}`;
    btn.onclick = () => {{ index = i; render(); }};
    root.appendChild(btn);
  }});
}}

async function saveReview(options = {{}}) {{
  const it = item();
  if (!it) return;
  setSaveStatus('Saving...');
  await fetch('/api/review', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{
      item_id: it.item_id,
      label: currentLabel || 'maybe',
      tags: Array.from(currentTags),
      notes: document.getElementById('notes').value,
    }})
  }});
  dirty = false;
  setSaveStatus('Saved');

  if (options.silent) {{
    state.reviews[it.item_id] = {{
      label: currentLabel || 'maybe',
      tags: Array.from(currentTags),
      notes: document.getElementById('notes').value,
    }};
    state.summary = summarizeClientReviews();
    renderSummary();
    renderList();
  }} else {{
    await loadState();
  }}
}}

function summarizeClientReviews() {{
  const labelCounts = {{}};
  const tagCounts = {{}};
  Object.values(state.reviews).forEach(review => {{
    const label = review.label || 'unreviewed';
    labelCounts[label] = (labelCounts[label] || 0) + 1;
    (review.tags || []).forEach(tag => tagCounts[tag] = (tagCounts[tag] || 0) + 1);
  }});
  return {{
    review_count: Object.keys(state.reviews).length,
    label_counts: labelCounts,
    tag_counts: tagCounts,
  }};
}}

function prevClip() {{ index = Math.max(0, index - 1); render(); }}
function nextClip() {{ index = Math.min(state.items.length - 1, index + 1); render(); }}
function nextUnreviewed() {{
  const next = state.items.findIndex((it, i) => i > index && !state.reviews[it.item_id]);
  index = next >= 0 ? next : index;
  render();
}}
function togglePlay() {{
  const video = document.getElementById('video');
  if (video.paused) video.play(); else video.pause();
}}

document.getElementById('notes').addEventListener('input', markDirty);

const video = document.getElementById('video');
const seek = document.getElementById('seek');
video.addEventListener('timeupdate', () => {{
  seek.value = video.duration ? Math.round(video.currentTime / video.duration * 1000) : 0;
  document.getElementById('time').textContent =
    `${{Math.floor(video.currentTime / 60)}}:${{String(Math.floor(video.currentTime % 60)).padStart(2, '0')}} / ` +
    `${{Math.floor((video.duration || 0) / 60)}}:${{String(Math.floor((video.duration || 0) % 60)).padStart(2, '0')}}`;
}});
seek.addEventListener('input', () => {{
  if (video.duration) video.currentTime = Number(seek.value) / 1000 * video.duration;
}});
function isTypingTarget(target) {{
  const tag = (target?.tagName || '').toLowerCase();
  return tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable;
}}
document.addEventListener('keydown', e => {{
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {{
    e.preventDefault();
    saveReview();
    return;
  }}

  if (isTypingTarget(e.target)) return;

  const n = Number(e.key);
  if (n >= 1 && n <= LABELS.length) {{ currentLabel = LABELS[n - 1]; renderLabels(); markDirty(); }}
  if (e.key === 'ArrowLeft') prevClip();
  if (e.key === 'ArrowRight') nextClip();
  if (e.key === ' ') {{ e.preventDefault(); togglePlay(); }}
}});
loadState();
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    run_dir = None
    data_dir = None
    reviews_path = None

    def send_json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/":
            body = html_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/state":
            reviews = load_json(self.reviews_path, {})
            items = collect_items(self.run_dir)
            self.send_json({
                "items": items,
                "reviews": reviews,
                "summary": summarize_reviews(reviews),
            })
            return

        if parsed.path == "/clip":
            query = parse_qs(parsed.query)
            item_id = query.get("id", [""])[0]
            items = {item["item_id"]: item for item in collect_items(self.run_dir)}
            item = items.get(item_id)

            if not item or not item.get("clip_path"):
                self.send_error(404)
                return

            self.serve_file(Path(item["clip_path"]))
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path != "/api/review":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        item_id = payload.get("item_id")

        if not item_id:
            self.send_error(400, "Missing item_id")
            return

        reviews = load_json(self.reviews_path, {})
        reviews[item_id] = {
            "label": payload.get("label") or "maybe",
            "tags": [tag for tag in payload.get("tags", []) if tag in REVIEW_TAGS],
            "notes": payload.get("notes", ""),
        }
        save_json(self.reviews_path, reviews)
        self.send_json({"ok": True, "summary": summarize_reviews(reviews)})

    def serve_file(self, path):
        if not path.exists():
            self.send_error(404)
            return

        file_size = path.stat().st_size
        range_header = self.headers.get("Range")
        start = 0
        end = file_size - 1

        if range_header:
            units, _, range_value = range_header.partition("=")

            if units == "bytes":
                start_text, _, end_text = range_value.partition("-")
                start = int(start_text) if start_text else 0
                end = int(end_text) if end_text else file_size - 1

        start = max(0, min(start, file_size - 1))
        end = max(start, min(end, file_size - 1))
        length = end - start + 1
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"

        self.send_response(206 if range_header else 200)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))

        if range_header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")

        self.end_headers()

        with path.open("rb") as f:
            f.seek(start)
            remaining = length

            while remaining > 0:
                chunk = f.read(min(1024 * 1024, remaining))

                if not chunk:
                    break

                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    break

                remaining -= len(chunk)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    data_dir = run_dir / "data"

    Handler.run_dir = run_dir
    Handler.data_dir = data_dir
    Handler.reviews_path = data_dir / "shorts_clip_reviews.json"

    items = collect_items(run_dir)

    print(f"Shorts clip review server: http://{args.host}:{args.port}")
    print(f"Clips: {len(items)}")
    print(f"Reviews will be saved to: {Handler.reviews_path}")

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
