import argparse
import json
import mimetypes
import re
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


REVIEW_LABELS = [
    "good",
    "good_extra_start",
    "good_extra_end",
    "too_short_start",
    "too_short_end",
    "too_much_gameplay",
    "split_same_scene",
    "bad_refine",
    "not_movie_scene",
    "broken_file",
    "unclear",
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


def block_key(block_type, scene_id):
    return f"{block_type}:{scene_id}"


def clip_sort_key(item):
    return (
        item.get("block_type", ""),
        safe_float(item.get("safe_start", 0)),
        item.get("scene_id", ""),
    )


def parse_clip_filename(path):
    match = re.search(r"_(\d+)_(-?\d+)_(-?\d+)\.mp4$", path.name)

    if not match:
        return None

    return {
        "clip_index": int(match.group(1)),
        "clip_start": float(match.group(2)),
        "clip_end": float(match.group(3)),
    }


def collect_clip_items(run_dir, block_type="safe"):
    run_dir = Path(run_dir)
    data_dir = run_dir / "data"

    if block_type == "refined":
        blocks_path = data_dir / "movie_scene_blocks_refined.json"
        clip_dir = run_dir / "clips" / "movie_refined"
    else:
        blocks_path = data_dir / "movie_scene_blocks_safe.json"
        clip_dir = run_dir / "clips" / "movie_safe"

    blocks = load_json(blocks_path, [])
    clip_files = sorted(clip_dir.glob("*.mp4"))
    clips_by_index = {}

    for clip_file in clip_files:
        parsed = parse_clip_filename(clip_file)

        if parsed:
            clips_by_index[parsed["clip_index"]] = clip_file

    items = []

    for index, block in enumerate(blocks):
        scene_id = block.get("scene_id") or f"movie_scene_{index:03d}"
        clip_file = clips_by_index.get(index)

        if clip_file is None and index < len(clip_files):
            clip_file = clip_files[index]

        items.append({
            "item_id": block_key(block_type, scene_id),
            "block_type": block_type,
            "scene_id": scene_id,
            "clip_index": index,
            "clip_path": str(clip_file) if clip_file else None,
            "clip_exists": bool(clip_file and clip_file.exists()),
            "safe_start": block.get("safe_start"),
            "safe_end": block.get("safe_end"),
            "estimated_start": block.get("estimated_start"),
            "estimated_end": block.get("estimated_end"),
            "duration": block.get("duration"),
            "source": block.get("source"),
            "refinement_status": block.get("refinement_status"),
            "source_window_indexes": block.get("source_window_indexes", []),
            "evidence_types": block.get("evidence_types", []),
            "visual_types": block.get("visual_types", []),
            "classifier_window_count": block.get("classifier_window_count", 0),
            "merge_reason": block.get("merge_reason"),
            "block": block,
        })

    return sorted(items, key=clip_sort_key)


def summarize_reviews(reviews):
    counts = Counter()

    for review in reviews.values():
        label = review.get("label") or "unclear"
        counts[label] += 1

    return dict(counts)


def html_page():
    labels_json = json.dumps(REVIEW_LABELS)

    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Cinequest Movie Clip Review</title>
  <style>
    body {{
      margin: 0;
      font-family: Arial, sans-serif;
      background: #111;
      color: #eee;
    }}
    header {{
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 10px 14px;
      background: #1e1e1e;
      border-bottom: 1px solid #333;
      min-height: 38px;
    }}
    button {{
      padding: 8px 10px;
      border: 1px solid #555;
      background: #242424;
      color: #eee;
      cursor: pointer;
    }}
    button.active {{
      background: #0f766e;
      border-color: #14b8a6;
    }}
    main {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) 390px;
      height: calc(100vh - 59px);
    }}
    .viewer {{
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      background: #050505;
      padding: 12px;
    }}
    video {{
      width: 100%;
      max-height: 100%;
      background: #000;
    }}
    aside {{
      border-left: 1px solid #333;
      padding: 14px;
      overflow: auto;
      background: #181818;
    }}
    .label-grid {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 8px;
      margin: 12px 0;
    }}
    textarea {{
      width: 100%;
      height: 90px;
      box-sizing: border-box;
      background: #0b0b0b;
      color: #eee;
      border: 1px solid #444;
      padding: 8px;
    }}
    .meta {{
      color: #bbb;
      font-size: 13px;
      line-height: 1.45;
      white-space: pre-wrap;
    }}
    .progress {{
      color: #a7f3d0;
    }}
    .small {{
      color: #999;
      font-size: 12px;
    }}
  </style>
</head>
<body>
  <header>
    <strong>Cinequest Clip Review</strong>
    <span id="progress" class="progress"></span>
    <button onclick="prevItem()">Prev</button>
    <button onclick="nextItem()">Next</button>
    <button onclick="nextUnreviewed()">Next unreviewed</button>
  </header>
  <main>
    <div class="viewer">
      <video id="clip" controls autoplay muted></video>
    </div>
    <aside>
      <div class="meta" id="meta"></div>
      <div class="label-grid" id="labels"></div>
      <textarea id="notes" placeholder="optional notes, e.g. end +4s, too much gameplay 0:20-0:50"></textarea>
      <p class="meta">
Keys:
1 good
2 good extra start
3 good extra end
4 too short start
5 too short end
6 too much gameplay
7 split same scene
8 bad refine
9 not movie scene
0 broken file
U next unreviewed
ArrowLeft/ArrowRight navigate
      </p>
      <p class="small">
Use good only when you would accept the clip as a movie scene.
Use good_extra_start/end when it is usable but needs small manual shaving.
      </p>
    </aside>
  </main>
<script>
const labelNames = {labels_json};
let items = [];
let reviews = {{}};
let index = 0;

async function loadState() {{
  const res = await fetch('/api/state');
  const state = await res.json();
  items = state.items || [];
  reviews = state.reviews || {{}};
  renderLabelButtons();
  showItem(0);
}}

function renderLabelButtons() {{
  const root = document.getElementById('labels');
  root.innerHTML = '';
  labelNames.forEach((name, i) => {{
    const btn = document.createElement('button');
    btn.id = 'label-' + name;
    btn.textContent = `${{shortcutFor(i)}}. ${{name}}`;
    btn.onclick = () => setLabel(name);
    root.appendChild(btn);
  }});
}}

function shortcutFor(i) {{
  if (i === 9) return '0';
  if (i < 9) return String(i + 1);
  return '-';
}}

function countReviewed() {{
  return Object.values(reviews).filter(x => x && x.label).length;
}}

function showItem(i) {{
  if (!items.length) {{
    document.getElementById('meta').textContent = 'No movie clips found. Cut movie_safe or movie_refined clips first.';
    document.getElementById('clip').removeAttribute('src');
    return;
  }}

  index = Math.max(0, Math.min(items.length - 1, i));
  const item = items[index];
  const review = reviews[item.item_id] || {{}};
  const video = document.getElementById('clip');

  if (item.clip_exists) {{
    video.src = '/clip?id=' + encodeURIComponent(item.item_id);
    video.load();
    video.play().catch(() => {{}});
  }} else {{
    video.removeAttribute('src');
    video.load();
  }}

  document.getElementById('notes').value = review.notes || '';
  document.getElementById('progress').textContent =
    `${{index + 1}} / ${{items.length}} reviewed ${{countReviewed()}}`;

  document.getElementById('meta').textContent =
    `id: ${{item.item_id}}\\n` +
    `scene_id: ${{item.scene_id}}\\n` +
    `type: ${{item.block_type}}\\n` +
    `clip: ${{item.clip_path || 'missing'}}\\n` +
    `safe: ${{item.safe_start}}-${{item.safe_end}}\\n` +
    `estimated: ${{item.estimated_start}}-${{item.estimated_end}}\\n` +
    `duration: ${{item.duration}}\\n` +
    `source: ${{item.source || ''}}\\n` +
    `refinement: ${{item.refinement_status || ''}}\\n` +
    `classifier_windows: ${{item.classifier_window_count || 0}}\\n` +
    `merge_reason: ${{item.merge_reason || ''}}\\n` +
    `current_review: ${{review.label || ''}}`;

  labelNames.forEach(name => {{
    const btn = document.getElementById('label-' + name);
    btn.classList.toggle('active', review.label === name);
  }});
}}

async function setLabel(label) {{
  const item = items[index];
  const notes = document.getElementById('notes').value;
  const payload = {{ item_id: item.item_id, label, notes }};
  const res = await fetch('/api/review', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify(payload)
  }});
  reviews = await res.json();
  nextItem();
}}

function prevItem() {{ showItem(index - 1); }}
function nextItem() {{ showItem(index + 1); }}
function nextUnreviewed() {{
  for (let i = index + 1; i < items.length; i++) {{
    if (!reviews[items[i].item_id] || !reviews[items[i].item_id].label) {{
      showItem(i);
      return;
    }}
  }}
}}

document.addEventListener('keydown', (event) => {{
  if (event.target.tagName === 'TEXTAREA') return;
  if (event.key === 'ArrowLeft') prevItem();
  if (event.key === 'ArrowRight') nextItem();
  if (event.key.toLowerCase() === 'u') nextUnreviewed();

  if (event.key === '0') {{
    setLabel(labelNames[9]);
    return;
  }}

  const n = Number(event.key);
  if (n >= 1 && n <= 9) setLabel(labelNames[n - 1]);
}});

loadState();
</script>
</body>
</html>
"""


class ClipReviewServer(BaseHTTPRequestHandler):
    run_dir = None
    data_dir = None
    review_path = None
    summary_path = None
    items = []
    item_by_id = {}

    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_text(self, text, status=200, content_type="text/html; charset=utf-8"):
        payload = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/":
            self.send_text(html_page())
            return

        if parsed.path == "/api/state":
            reviews = load_json(self.review_path, {})
            self.send_json({
                "items": self.items,
                "reviews": reviews,
                "summary": summarize_reviews(reviews),
            })
            return

        if parsed.path == "/clip":
            query = parse_qs(parsed.query)
            item_id = query.get("id", [""])[0]
            item = self.item_by_id.get(item_id)

            if not item:
                self.send_error(404, "Unknown item id")
                return

            clip_path = Path(item.get("clip_path") or "")

            if not clip_path.is_absolute():
                clip_path = self.run_dir / clip_path

            if not clip_path.exists():
                self.send_error(404, f"Missing clip: {clip_path}")
                return

            content_type = mimetypes.guess_type(str(clip_path))[0] or "video/mp4"
            payload = clip_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path != "/api/review":
            self.send_error(404, "Not found")
            return

        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length)

        try:
            data = json.loads(payload.decode("utf-8"))
        except Exception:
            self.send_error(400, "Invalid JSON")
            return

        item_id = data.get("item_id")
        label = data.get("label")

        if item_id not in self.item_by_id:
            self.send_error(400, "Unknown item id")
            return

        if label not in REVIEW_LABELS:
            self.send_error(400, "Unknown review label")
            return

        item = self.item_by_id[item_id]
        reviews = load_json(self.review_path, {})
        reviews[item_id] = {
            "item_id": item_id,
            "label": label,
            "notes": data.get("notes", ""),
            "block_type": item.get("block_type"),
            "scene_id": item.get("scene_id"),
            "clip_path": item.get("clip_path"),
            "safe_start": item.get("safe_start"),
            "safe_end": item.get("safe_end"),
            "estimated_start": item.get("estimated_start"),
            "estimated_end": item.get("estimated_end"),
            "duration": item.get("duration"),
            "source": item.get("source"),
            "refinement_status": item.get("refinement_status"),
        }
        save_json(self.review_path, reviews)
        save_json(self.summary_path, {
            "review_count": len(reviews),
            "total_items": len(self.items),
            "counts": summarize_reviews(reviews),
        })
        self.send_json(reviews)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    parser.add_argument("--type", choices=["safe", "refined", "both"], default="safe")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    data_dir = run_dir / "data"

    if args.type == "both":
        items = collect_clip_items(run_dir, "safe") + collect_clip_items(run_dir, "refined")
    else:
        items = collect_clip_items(run_dir, args.type)

    if not items:
        print(f"No movie clips found for review in: {run_dir}")
        print("Run tools/cut_from_blocks.py first.")
        return

    review_path = data_dir / "movie_clip_reviews.json"
    summary_path = data_dir / "movie_clip_review_summary.json"

    ClipReviewServer.run_dir = run_dir
    ClipReviewServer.data_dir = data_dir
    ClipReviewServer.review_path = review_path
    ClipReviewServer.summary_path = summary_path
    ClipReviewServer.items = items
    ClipReviewServer.item_by_id = {
        item.get("item_id"): item
        for item in items
    }

    server = ThreadingHTTPServer((args.host, args.port), ClipReviewServer)
    url = f"http://{args.host}:{args.port}"
    print(f"Movie clip review server: {url}")
    print(f"Reviewing: {args.type}")
    print(f"Clips: {len(items)}")
    print(f"Reviews will be saved to: {review_path}")
    server.serve_forever()


if __name__ == "__main__":
    main()
