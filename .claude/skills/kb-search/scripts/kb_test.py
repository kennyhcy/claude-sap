#!/usr/bin/env python
"""kb_test.py — vector index test dialog for the kb-search skill (Flask + HTML5).

Single-file Web UI: type a query, it calls kb_search.py's search logic and
returns hit chunks (score/kb/path/heading chain/metadata/content preview).
Searches the KB set selected by the kb_vaults env var (same as the CLI).
For quickly eyeballing vector index quality; not intended for production use.

Run (using ~/.kb/.venv, created by setup):
  python kb_test.py [--port 5000]     # script in the skill's scripts/ folder; auto-restarts with ~/.kb/.venv if deps are missing
Then open http://127.0.0.1:5000 in a browser.

Dependency: flask (installed by kb_setup.py alongside fastembed into ~/.kb/.venv).
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

# --- Windows console UTF-8 ---
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Make kb_search.py (same folder, inside the skill) importable; it locates
# config/index/model via ~/.kb itself
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _reexec_with_kb_venv() -> None:
    """If the current interpreter lacks fastembed/onnxruntime, restart with ~/.kb/.venv when present.

    Dependencies live in the KB data folder's venv; guards against accidentally
    using the system python.
    """
    import importlib.util
    if importlib.util.find_spec("onnxruntime") is not None:
        return
    venv_py = Path.home() / ".kb" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not venv_py.exists():
        sys.stderr.write(f"ERROR: onnxruntime missing and KB venv not found at {venv_py}. Run kb_setup.py first.\n")
        sys.exit(2)
    if Path(sys.executable).resolve() == venv_py.resolve():
        sys.stderr.write("ERROR: KB venv python is missing onnxruntime — rerun kb_setup.py.\n")
        sys.exit(2)
    print(f"[kb_test] restarting with KB venv python: {venv_py}", file=sys.stderr)
    # subprocess instead of os.execv: execv argument re-assembly breaks when the Windows path contains spaces
    import subprocess
    subprocess.check_call([str(venv_py), "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.exit(0)


_reexec_with_kb_venv()

try:
    from flask import Flask, request, render_template_string
except ImportError:
    sys.stderr.write("ERROR: flask not installed. Run: pip install flask (in the KB venv)\n")
    sys.exit(2)

import kb_search  # noqa: E402  (same folder; config validated lazily via kb_search.ensure_ready())

# Validate the environment up front (global config, migration, KB selection) and
# warm the per-KB status used by the header. Incremental updates still run on
# each search (same as the CLI).
KBS = kb_search.ensure_ready()

app = Flask(__name__)

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>kb_search index test</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: "Segoe UI", system-ui, sans-serif; max-width: 960px;
         margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }
  h1 { font-size: 1.3rem; }
  .bar { display: flex; gap: .5rem; }
  input[type=text] { flex: 1; padding: .55rem .8rem; font-size: 1rem;
         border: 1px solid #8886; border-radius: .5rem; }
  button { padding: .55rem 1.2rem; font-size: 1rem; border: 0; border-radius: .5rem;
         cursor: pointer; background: #2563eb; color: #fff; }
  .meta { color: #888; font-size: .85rem; margin: .4rem 0 .2rem; }
  .hit { border: 1px solid #8884; border-radius: .5rem; padding: .6rem .9rem;
         margin: .7rem 0; overflow-wrap: anywhere; }
  .score { font-weight: 600; }
  pre { white-space: pre-wrap; margin: .3rem 0 0; font-size: .9rem;
        font-family: inherit; }
  .status { color: #888; font-size: .9rem; min-height: 1.2em; }
  .empty { color: #c00; }
</style>
</head>
<body>
<h1>kb_search vector index test</h1>
<p class="meta">model: {{ model }} &nbsp;|&nbsp; kbs: {{ kb_names }} &nbsp;|&nbsp; chunks: {{ n_chunks }} ({{ per_kb }}) &nbsp;|&nbsp; threshold: {{ min_score }}</p>
<form class="bar" onsubmit="event.preventDefault(); doSearch()">
  <input type="text" id="q" placeholder="Type a query (any language)…" autofocus>
  <button type="submit" id="btn">Search</button>
</form>
<p class="status" id="status"></p>
<div id="results"></div>
<script>
function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g,
    c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function doSearch() {
  const q = document.getElementById('q').value.trim();
  const status = document.getElementById('status');
  const box = document.getElementById('results');
  const btn = document.getElementById('btn');
  if (!q) return;
  status.textContent = 'searching…';
  box.innerHTML = '';
  btn.disabled = true;
  const t0 = performance.now();
  try {
    const r = await fetch('/api/search', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({q, k: 8})
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const hits = await r.json();
    const ms = Math.round(performance.now() - t0);
    if (!hits.length) { status.textContent = `NO HIT (${ms} ms)`; return; }
    status.textContent = `${hits.length} hits in ${ms} ms`;
    for (const h of hits) {
      const d = document.createElement('div');
      d.className = 'hit' + (h.score < {{ min_score }} ? ' empty' : '');
      const meta = [h.kb, h.rel, h.heading].filter(Boolean).map(escapeHtml).join(' | ') +
                   (h.meta_str ? ' | ' + escapeHtml(h.meta_str) : '');
      d.innerHTML = `<div class="meta">${meta}</div>` +
                    `<span class="score">${h.score.toFixed(3)}</span>` +
                    `<pre>${escapeHtml(h.text)}</pre>`;
      box.appendChild(d);
    }
  } catch (err) {
    status.textContent = `search failed: ${err.message}`;
  } finally {
    btn.disabled = false;
  }
}
document.getElementById('q').addEventListener('keydown', e => {
  if (e.key === 'Enter') { e.preventDefault(); doSearch(); }
});
</script>
</body>
</html>"""


@app.route("/", methods=["GET"])
def index():
    status = kb_search.kb_status()
    per_kb = ", ".join(f"{s['name']}: {s['n_chunks']}" for s in status)
    return render_template_string(
        PAGE, model=kb_search.MODEL_NAME,
        kb_names=", ".join(kb.name for kb in KBS),
        n_chunks=sum(s["n_chunks"] for s in status),
        per_kb=per_kb or "(no index loaded yet — run a search)",
        # red-flag line follows the skill-side threshold (kb_min_score env var), same as the CLI
        min_score=kb_search.SOURCES_MIN_SCORE if kb_search.SOURCES_MIN_SCORE is not None else kb_search.DEFAULT_MIN_SCORE,
    )


@app.route("/api/search", methods=["POST"])
def api_search():
    data = request.get_json(silent=True) or {}
    q = (data.get("q") or "").strip()
    k = max(1, min(int(data.get("k") or 8), 30))
    if not q:
        return []
    t0 = time.time()
    hits = kb_search.search(q, k=k, min_score=0.0)  # test page does not filter; low scores shown too
    ms = int((time.time() - t0) * 1000)
    print(f"[kb_test] {ms} ms  k={k}  {q!r}", file=sys.stderr)
    return [
        {
            "score": s,
            "kb": c.get("kb", ""),
            "rel": c["rel"],
            "heading": c.get("heading", ""),
            "meta_str": " ".join(
                f"{key}={c['meta'][key]}"
                for key in ("br_id", "defect_id", "page_id", "version", "type")
                if (c.get("meta") or {}).get(key)
            ),
            "text": c["text"][:1500],
        }
        for s, c, _kb in hits
    ]


def main() -> None:
    port = 5000
    for i, a in enumerate(sys.argv):
        if a == "--port" and i + 1 < len(sys.argv):
            port = int(sys.argv[i + 1])
    print(f"[kb_test] http://127.0.0.1:{port}  (Ctrl+C to stop)", file=sys.stderr)
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
