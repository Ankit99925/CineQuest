"""Local proxy-based review UI for Episode Mode."""

import argparse
import json
import mimetypes
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from segmentation_engine.episode_pipeline import DEFAULT_LABELS, build_approved_timeline, export_episode


def load_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
    temporary.replace(path)


def page():
    labels = json.dumps(DEFAULT_LABELS)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Cinequest Episode Review</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#0d1117;color:#e6edf3;font:14px Arial,sans-serif}}
header{{height:54px;display:flex;align-items:center;gap:10px;padding:8px 14px;background:#161b22;border-bottom:1px solid #30363d}}
button,input,textarea,select{{background:#161b22;color:#e6edf3;border:1px solid #484f58;border-radius:5px;padding:7px}}
button{{cursor:pointer}} button.active{{background:#1f6feb}} button.keep{{background:#217a3c}} button.reject{{background:#8c2d2d}}
.app{{display:grid;grid-template-columns:300px minmax(400px,1fr) 380px;height:calc(100vh - 54px)}}
.list,.editor{{overflow:auto;padding:10px;border-right:1px solid #30363d}} .editor{{border-left:1px solid #30363d;border-right:0}}
.candidate{{width:100%;text-align:left;margin-bottom:6px;padding:8px}} .candidate.keep{{border-color:#3fb950}} .candidate.reject{{opacity:.55}}
.candidate small{{display:block;color:#8b949e;margin-top:3px}} .viewer{{padding:14px;overflow:auto}} video{{width:100%;max-height:58vh;background:#000}}
.row{{display:flex;gap:7px;align-items:center;margin:9px 0}} .row>*{{min-width:0}} .grow{{flex:1}}
label{{display:block;color:#9da7b3;margin-top:10px}} textarea{{width:100%;min-height:62px;resize:vertical}}
.tags{{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}} .tag{{font-size:12px}} .meta{{color:#9da7b3;line-height:1.45}}
.timeline-item{{display:flex;gap:4px;align-items:center;border-bottom:1px solid #30363d;padding:5px 0}}
#notice{{color:#7ee787}} @media(max-width:1000px){{.app{{grid-template-columns:230px 1fr}}.editor{{grid-column:1/-1;height:420px}}}}
</style></head>
<body><header><strong>Cinequest Episode Review</strong><span id="progress"></span><span id="duration"></span><span class="grow"></span><span id="notice"></span><button onclick="renderExport()">Export approved episode</button></header>
<div class="app"><aside class="list"><div class="row"><select id="filter" class="grow" onchange="drawList()"><option value="all">All</option><option>unreviewed</option><option>keep</option><option>maybe</option><option>reject</option></select><button onclick="nextUnreviewed()">Next</button></div><div id="candidates"></div></aside>
<main class="viewer"><video id="video" controls preload="metadata"></video><div class="row"><button onclick="jump(-5)">-5s</button><button onclick="playRange()">Play candidate</button><button onclick="jump(5)">+5s</button><span id="clock" class="meta"></span></div><h3 id="title"></h3><div id="description" class="meta"></div><h3>Approved episode timeline</h3><div id="timeline"></div><p class="meta">Only Keep items are exported. Maybe, Reject, and Unreviewed never enter the render.</p><h3>Three Shorts</h3><div id="shorts" class="meta"></div></main>
<aside class="editor"><div class="row"><button class="keep" onclick="setStatus('keep')">Keep</button><button onclick="setStatus('maybe')">Maybe</button><button class="reject" onclick="setStatus('reject')">Reject</button></div>
<label>Trim (seconds in source VOD)</label><div class="row"><input id="trimStart" type="number" step="0.1" class="grow"><button onclick="markStart()">Use player</button></div><div class="row"><input id="trimEnd" type="number" step="0.1" class="grow"><button onclick="markEnd()">Use player</button></div>
<label>Categories</label><div id="labels" class="tags"></div><div class="row"><input id="customLabel" class="grow" placeholder="custom category"><button onclick="addLabel()">Add</button></div>
<label><input id="shortWorthy" type="checkbox" onchange="saveFields()"> Short-worthy</label>
<label>Reviewer notes</label><textarea id="notes"></textarea><label>Narration suggestion / script</label><textarea id="narration"></textarea><label>Context card</label><textarea id="contextCard"></textarea>
<div class="row"><button onclick="saveFields()">Save</button><button onclick="splitAtPlayer()">Split note at player</button></div>
<h3>Evidence</h3><div id="evidence" class="meta"></div></aside></div>
<script>
const LABELS={labels}; let state=null; let index=0; let saveTimer=null;
const video=document.getElementById('video');
async function init(){{state=await (await fetch('/api/state')).json();video.src='/media/proxy';bindFields();draw();}}
function candidate(){{return state.candidates[index]}} function decision(){{return state.review.decisions[candidate().id]}}
function fmt(s){{s=Math.max(0,Number(s)||0);return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')}}
function bindFields(){{['trimStart','trimEnd','notes','narration','contextCard'].forEach(id=>document.getElementById(id).addEventListener('change',saveFields))}}
function draw(){{const c=candidate(),d=decision();document.getElementById('title').textContent=`${{c.id}} · ${{fmt(c.source_range.start)}}–${{fmt(c.source_range.end)}} · ${{d.status}}`;document.getElementById('description').textContent=c.description;document.getElementById('trimStart').value=d.trim_start;document.getElementById('trimEnd').value=d.trim_end;document.getElementById('notes').value=d.notes||'';document.getElementById('narration').value=d.narration||'';document.getElementById('contextCard').value=d.context_card||'';document.getElementById('shortWorthy').checked=!!d.short_worthy;document.getElementById('evidence').textContent=`Suggested: ${{c.decision_suggestion}} (${{c.decision_reason}})\nImportance: ${{c.importance}}  Confidence: ${{c.confidence}}\nGuide: ${{c.guide_match?.guide_step||'No match'}}\nTranscript: ${{c.transcript.text||'No transcript'}}\nSignals: ${{JSON.stringify(c.evidence)}}`;drawLabels();drawList();drawTimeline();video.currentTime=Number(d.trim_start);}}
function drawLabels(){{const root=document.getElementById('labels'),d=decision();root.innerHTML='';[...new Set([...LABELS,...(d.labels||[])])].forEach(label=>{{const b=document.createElement('button');b.textContent=label;b.className=(d.labels||[]).includes(label)?'tag active':'tag';b.onclick=()=>toggleLabel(label);root.appendChild(b)}})}}
function drawList(){{const root=document.getElementById('candidates'),filter=document.getElementById('filter').value;root.innerHTML='';let reviewed=0;state.candidates.forEach((c,i)=>{{const d=state.review.decisions[c.id];if(d.status!=='unreviewed')reviewed++;if(filter!=='all'&&d.status!==filter)return;const b=document.createElement('button');b.className=`candidate ${{d.status}}`;b.innerHTML=`${{c.id}} · ${{fmt(c.source_range.start)}} · ${{c.labels.join(', ')}}<small>${{d.status}} · importance ${{c.importance}}</small>`;b.onclick=()=>{{saveFields(false);index=i;draw()}};root.appendChild(b)}});document.getElementById('progress').textContent=`${{reviewed}} / ${{state.candidates.length}} reviewed`;}}
function drawTimeline(){{const root=document.getElementById('timeline');root.innerHTML='';const ids=state.review.episode_timeline||[];let total=0;ids.forEach((id,pos)=>{{const c=state.candidates.find(x=>x.id===id),d=state.review.decisions[id];if(!c||d.status!=='keep')return;total+=Math.max(0,d.trim_end-d.trim_start);const row=document.createElement('div');row.className='timeline-item';row.innerHTML=`<span class="grow">${{pos+1}}. ${{id}} (${{fmt(d.trim_end-d.trim_start)}})</span><button onclick="moveTimeline('${{id}}',-1)">↑</button><button onclick="moveTimeline('${{id}}',1)">↓</button>`;root.appendChild(row)}});document.getElementById('duration').textContent=`Episode ${{fmt(total)}}`;const ranked=ids.filter(id=>state.review.decisions[id]?.status==='keep'&&state.review.decisions[id]?.short_worthy).sort((a,b)=>state.by_id[b].importance-state.by_id[a].importance).slice(0,3);document.getElementById('shorts').textContent=ranked.length?ranked.join(', '):'Mark kept candidates as Short-worthy.';}}
function setStatus(status){{decision().status=status;const id=candidate().id,stateIds=state.review.episode_timeline;if(status==='keep'&&!stateIds.includes(id))stateIds.push(id);if(status!=='keep')state.review.episode_timeline=stateIds.filter(x=>x!==id);persist();draw()}}
function saveFields(redraw=true){{if(!state)return;const d=decision(),c=candidate();d.trim_start=Math.max(c.source_range.start,Math.min(c.source_range.end,Number(document.getElementById('trimStart').value)));d.trim_end=Math.max(d.trim_start,Math.min(c.source_range.end,Number(document.getElementById('trimEnd').value)));d.notes=document.getElementById('notes').value;d.narration=document.getElementById('narration').value;d.context_card=document.getElementById('contextCard').value;d.short_worthy=document.getElementById('shortWorthy').checked;persist();if(redraw)drawTimeline()}}
function toggleLabel(label){{const labels=new Set(decision().labels||[]);labels.has(label)?labels.delete(label):labels.add(label);decision().labels=[...labels];persist();drawLabels()}}
function addLabel(){{const input=document.getElementById('customLabel'),label=input.value.trim().toLowerCase().replace(/\s+/g,'_');if(label){{decision().labels=[...new Set([...(decision().labels||[]),label])];input.value='';persist();drawLabels()}}}}
function moveTimeline(id,delta){{const ids=state.review.episode_timeline,pos=ids.indexOf(id),to=Math.max(0,Math.min(ids.length-1,pos+delta));ids.splice(pos,1);ids.splice(to,0,id);persist();drawTimeline()}}
async function persist(){{clearTimeout(saveTimer);document.getElementById('notice').textContent='Saving…';saveTimer=setTimeout(async()=>{{const r=await fetch('/api/review',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(state.review)}});if(r.ok){{state.review=await r.json();document.getElementById('notice').textContent='Saved'}}else document.getElementById('notice').textContent='Save failed';}},180)}}
function playRange(){{video.currentTime=Number(decision().trim_start);video.play()}} function jump(x){{video.currentTime=Math.max(0,video.currentTime+x)}} function markStart(){{document.getElementById('trimStart').value=video.currentTime.toFixed(1);saveFields()}} function markEnd(){{document.getElementById('trimEnd').value=video.currentTime.toFixed(1);saveFields()}}
function splitAtPlayer(){{decision().notes=((decision().notes||'')+`\nSplit suggested at ${{video.currentTime.toFixed(1)}}s`).trim();document.getElementById('notes').value=decision().notes;persist()}}
function nextUnreviewed(){{const found=state.candidates.findIndex((c,i)=>i>index&&state.review.decisions[c.id].status==='unreviewed');index=found>=0?found:state.candidates.findIndex(c=>state.review.decisions[c.id].status==='unreviewed');if(index<0)index=0;draw()}}
async function renderExport(){{saveFields(false);document.getElementById('notice').textContent='Rendering from original…';const r=await fetch('/api/export',{{method:'POST'}}),body=await r.json();document.getElementById('notice').textContent=r.ok?`Exported: ${{body.output}}`:`Export failed: ${{body.error}}`;}}
video.addEventListener('timeupdate',()=>{{document.getElementById('clock').textContent=`${{fmt(video.currentTime)}} / ${{fmt(video.duration)}}`;if(state&&video.currentTime>=Number(decision().trim_end))video.pause()}});init();
</script></body></html>"""


def make_handler(run_dir):
    run_dir = Path(run_dir).resolve()
    data_dir = run_dir / "data"
    candidates_path = data_dir / "event_candidates.json"
    review_path = data_dir / "review_decisions.json"
    proxy_path = run_dir / "proxy" / "review.mp4"
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def send_json(self, value, status=200):
            body = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = urlparse(self.path).path
            if route == "/":
                body = page().encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            elif route == "/api/state":
                candidates = load_json(candidates_path, [])
                self.send_json({"candidates": candidates, "by_id": {c["id"]: c for c in candidates}, "review": load_json(review_path, {})})
            elif route == "/media/proxy":
                self.serve_range(proxy_path)
            else:
                self.send_error(404)

        def serve_range(self, path):
            if not path.exists():
                self.send_error(404); return
            size = path.stat().st_size
            start, end = 0, size - 1
            match = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if match:
                start = int(match.group(1)); end = int(match.group(2)) if match.group(2) else end
                end = min(end, size - 1); status = 206
            else:
                status = 200
            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if status == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with path.open("rb") as handle:
                handle.seek(start); remaining = length
                while remaining:
                    chunk = handle.read(min(1024 * 1024, remaining))
                    if not chunk: break
                    self.wfile.write(chunk); remaining -= len(chunk)

        def do_POST(self):
            route = urlparse(self.path).path
            if route == "/api/review":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    proposed = json.loads(self.rfile.read(length))
                    candidates = load_json(candidates_path, [])
                    valid_ids = {c["id"] for c in candidates}
                    if not isinstance(proposed.get("decisions"), dict): raise ValueError("decisions must be an object")
                    if set(proposed["decisions"]) - valid_ids: raise ValueError("unknown candidate id")
                    for decision in proposed["decisions"].values():
                        if decision.get("status") not in {"unreviewed", "keep", "maybe", "reject"}: raise ValueError("invalid status")
                    proposed["episode_timeline"] = [item for item in proposed.get("episode_timeline", []) if item in valid_ids]
                    proposed["updated_at"] = datetime.now(timezone.utc).isoformat()
                    with lock: save_json(review_path, proposed); build_approved_timeline(run_dir)
                    self.send_json(proposed)
                except Exception as exc:
                    self.send_json({"error": str(exc)}, 400)
            elif route == "/api/export":
                try:
                    output, shorts = export_episode(run_dir)
                    self.send_json({"output": str(output), "shorts": shorts})
                except Exception as exc:
                    self.send_json({"error": str(exc)}, 400)
            else:
                self.send_error(404)

        def log_message(self, fmt, *args):
            print(f"review: {fmt % args}")

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Review broad Episode Mode candidates")
    parser.add_argument("run_dir")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    run_dir = Path(args.run_dir)
    if not (run_dir / "data" / "event_candidates.json").exists():
        raise FileNotFoundError(f"Not an Episode Mode run: {run_dir}")
    server = ThreadingHTTPServer((args.host, args.port), make_handler(run_dir))
    print(f"Reviewing: {run_dir}")
    print(f"Open http://{args.host}:{args.port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__":
    main()
