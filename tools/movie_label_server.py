import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


LABELS = [
    "cutscene",
    "gameplay",
    "dialogue_gameplay",
    "menu",
    "loading_fade",
    "unclear",
]


def load_json(path, default=None):
    if not path.exists():
        return default if default is not None else {}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")

    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

    tmp_path.replace(path)


def html_page():
    labels_json = json.dumps(LABELS)

    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Cinequest Movie Labeler</title>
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
      gap: 16px;
      padding: 12px 16px;
      background: #1e1e1e;
      border-bottom: 1px solid #333;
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
      grid-template-columns: 1fr 360px;
      height: calc(100vh - 55px);
    }}
    .viewer {{
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      background: #050505;
    }}
    img {{
      max-width: 100%;
      max-height: 100%;
      object-fit: contain;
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
      margin: 14px 0;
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
  </style>
</head>
<body>
  <header>
    <strong>Cinequest Movie Labeler</strong>
    <span id="progress" class="progress"></span>
    <button onclick="prevItem()">Prev</button>
    <button onclick="nextItem()">Next</button>
    <button onclick="nextUnlabeled()">Next unlabeled</button>
  </header>
  <main>
    <div class="viewer">
      <img id="frame" alt="frame">
    </div>
    <aside>
      <div class="meta" id="meta"></div>
      <div class="label-grid" id="labels"></div>
      <textarea id="notes" placeholder="optional notes"></textarea>
      <p class="meta">
Keys:
1 cutscene
2 gameplay
3 dialogue gameplay
4 menu
5 loading/fade
6 unclear
ArrowLeft/ArrowRight navigate
U next unlabeled
      </p>
    </aside>
  </main>
<script>
const labelNames = {labels_json};
let items = [];
let labels = {{}};
let index = 0;

async function loadState() {{
  const res = await fetch('/api/state');
  const state = await res.json();
  items = state.items;
  labels = state.labels || {{}};
  renderLabelButtons();
  showItem(0);
}}

function renderLabelButtons() {{
  const root = document.getElementById('labels');
  root.innerHTML = '';
  labelNames.forEach((name, i) => {{
    const btn = document.createElement('button');
    btn.id = 'label-' + name;
    btn.textContent = `${{i + 1}}. ${{name}}`;
    btn.onclick = () => setLabel(name);
    root.appendChild(btn);
  }});
}}

function showItem(i) {{
  if (!items.length) {{
    document.getElementById('meta').textContent = 'No label items found. Run build_movie_label_dataset.py first.';
    return;
  }}
  index = Math.max(0, Math.min(items.length - 1, i));
  const item = items[index];
  const label = labels[item.item_id] || {{}};
  document.getElementById('frame').src = '/image?id=' + encodeURIComponent(item.item_id);
  document.getElementById('notes').value = label.notes || '';
  document.getElementById('progress').textContent = `${{index + 1}} / ${{items.length}} labeled ${{countLabeled()}}`;
  document.getElementById('meta').textContent =
    `id: ${{item.item_id}}\\n` +
    `timestamp: ${{item.timestamp}}\\n` +
    `source: ${{item.source}}\\n` +
    `scene_id: ${{item.scene_id || ''}}\\n` +
    `block: ${{item.block_safe_start || ''}}-${{item.block_safe_end || ''}}\\n` +
    `window: ${{item.window_index}} ${{item.window_start}}-${{item.window_end}}\\n` +
    `model_scene_type: ${{item.model_scene_type}}\\n` +
    `window_visual_type: ${{item.window_visual_type}}\\n` +
    `description: ${{item.model_description || ''}}\\n` +
    `current_label: ${{label.label || ''}}`;
  labelNames.forEach(name => {{
    const btn = document.getElementById('label-' + name);
    btn.classList.toggle('active', label.label === name);
  }});
}}

function countLabeled() {{
  return Object.values(labels).filter(x => x && x.label).length;
}}

async function setLabel(label) {{
  const item = items[index];
  const notes = document.getElementById('notes').value;
  const payload = {{ item_id: item.item_id, label, notes }};
  const res = await fetch('/api/label', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify(payload)
  }});
  labels = await res.json();
  nextItem();
}}

function prevItem() {{ showItem(index - 1); }}
function nextItem() {{ showItem(index + 1); }}
function nextUnlabeled() {{
  for (let i = index + 1; i < items.length; i++) {{
    if (!labels[items[i].item_id] || !labels[items[i].item_id].label) {{
      showItem(i);
      return;
    }}
  }}
}}

document.addEventListener('keydown', (event) => {{
  if (event.target.tagName === 'TEXTAREA') return;
  if (event.key === 'ArrowLeft') prevItem();
  if (event.key === 'ArrowRight') nextItem();
  if (event.key.toLowerCase() === 'u') nextUnlabeled();
  const n = Number(event.key);
  if (n >= 1 && n <= labelNames.length) setLabel(labelNames[n - 1]);
}});

loadState();
</script>
</body>
</html>
"""


class LabelServer(BaseHTTPRequestHandler):
    run_dir = None
    data_dir = None
    item_path = None
    label_path = None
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
            labels = load_json(self.label_path, {})
            self.send_json({
                "items": self.items,
                "labels": labels,
            })
            return

        if parsed.path == "/image":
            query = parse_qs(parsed.query)
            item_id = query.get("id", [""])[0]
            item = self.item_by_id.get(item_id)

            if not item:
                self.send_error(404, "Unknown item id")
                return

            image_path = Path(item.get("image_path", ""))

            if not image_path.is_absolute():
                if image_path.exists():
                    image_path = image_path.resolve()
                else:
                    image_path = self.run_dir / image_path

            if not image_path.exists():
                self.send_error(404, f"Missing image: {image_path}")
                return

            content_type = mimetypes.guess_type(str(image_path))[0] or "application/octet-stream"
            payload = image_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path != "/api/label":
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

        if label not in LABELS:
            self.send_error(400, "Unknown label")
            return

        labels = load_json(self.label_path, {})
        labels[item_id] = {
            "item_id": item_id,
            "label": label,
            "notes": data.get("notes", ""),
            "timestamp": self.item_by_id[item_id].get("timestamp"),
            "image_path": self.item_by_id[item_id].get("image_path"),
            "source": self.item_by_id[item_id].get("source"),
            "scene_id": self.item_by_id[item_id].get("scene_id"),
            "block_safe_start": self.item_by_id[item_id].get("block_safe_start"),
            "block_safe_end": self.item_by_id[item_id].get("block_safe_end"),
            "window_index": self.item_by_id[item_id].get("window_index"),
            "model_scene_type": self.item_by_id[item_id].get("model_scene_type"),
            "window_visual_type": self.item_by_id[item_id].get("window_visual_type"),
        }
        save_json(self.label_path, labels)
        self.send_json(labels)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", help="outputs/runs/<run_name>")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    data_dir = run_dir / "data"
    item_path = data_dir / "movie_label_items.json"
    label_path = data_dir / "movie_frame_labels.json"

    items = load_json(item_path, [])

    if not items:
        print(f"Missing or empty: {item_path}")
        print("Run tools/build_movie_label_dataset.py first.")
        return

    LabelServer.run_dir = run_dir
    LabelServer.data_dir = data_dir
    LabelServer.item_path = item_path
    LabelServer.label_path = label_path
    LabelServer.items = items
    LabelServer.item_by_id = {
        item.get("item_id"): item
        for item in items
    }

    server = ThreadingHTTPServer((args.host, args.port), LabelServer)
    url = f"http://{args.host}:{args.port}"
    print(f"Movie label server: {url}")
    print(f"Labels will be saved to: {label_path}")
    server.serve_forever()


if __name__ == "__main__":
    main()
