# kb-search — Self-contained Multi-KB Local Knowledge-Base Search (Vector RAG)

Self-contained local knowledge-base vector search skill supporting **multiple named
knowledge bases** on one machine, so different AI tools can share KBs or use exclusive
ones. **All scripts ship in the skill's `scripts/` subfolder** (search CLI, setup script,
one-click bat; config templates and this README sit at the skill root). Data lives in the
**KB data folder, defaulting to `~/.kb`** (`%USERPROFILE%\.kb`, no environment variables
needed): a global shared part (embedding model, venv, perf tuning) plus one folder per KB.

## Folder layout

```
.claude/skills/kb-search/          ← this skill (scripts live only in scripts/)
├── SKILL.md                       # agent usage rules
├── README.md                      # this file
└── scripts/
    ├── kb_search.py               # search CLI (multi-KB)
    ├── kb_setup.py                # setup / register additional KBs / migration re-run
    ├── kb_test.py                 # vector index test dialog (Flask + HTML5, browser UI)
    ├── kb_setup.bat               # Windows one-click setup (prompts for vault dir + KB name)
    ├── kb_config.example.json     # per-KB config template
    └── (no skill-side config file — the KB set comes from the kb_vaults / kb_min_score env vars)
```

```
~/.kb/                             ← KB data folder (default, created by setup)
├── kb_config.json                 # GLOBAL config: model + perf + output params (shared by all KBs)
├── .venv/                         # Python venv (global)
├── model/                         # embedding model cache (global — all KBs share one model; size by chosen model: jina ~0.64GB, qwen ~1.1GB, bge-small-zh ~0.09GB)
└── kbs/
    ├── default/                   # one folder per KB; folder name = KB name
    │   ├── kb_config.json         # per-KB config: vault (required) + chunk/exclude/scope params
    │   └── index/                 # per-KB index (state.json / chunks.jsonl / vectors.npz)
    └── <other-kb>/ ...
```

KB name rule: lowercase kebab-case, `^[a-z0-9][a-z0-9-]{0,31}$` (used directly as a
path component).

## Multiple knowledge bases

- **Register a KB**: `python scripts/kb_setup.py --name sap-docs --vault "C:\path\to\notes"`.
  Rerunning with the same `--name` updates that KB's vault only when `--vault` is given;
  re-pointing an existing KB name to a different vault is refused (register a new name instead).
- **Select KBs per skill copy**: the env vars `kb_vaults` (space-separated KB names,
  e.g. `work-notes sap-docs`; configured as a JSON array in the project's `.env.json`,
  injected by the launcher) and `kb_min_score` (similarity threshold, optional). Each AI
  tool's skill copy picks its own default set: shared KBs plus/minus exclusive ones. The
  CLI reads them automatically. `kb_min_score` sets this skill copy's similarity threshold
  for query hits (resolution order: CLI `--min-score` > env var > built-in default `0.2`).
- **Ad-hoc override**: `--kbs name1,name2` on `query` and `rebuild`. For `rebuild` the
  default is **all discovered KBs**.
- **Fallback when no selection exists**: the `default` KB if present; else the single
  discovered KB; otherwise an error listing the available names.
- **Merged results**: the query is embedded once; per-KB hits are merged and re-ranked by
  score (one model + one auto-computed chunking tier keeps scores comparable). Every hit
  is labeled with its source KB (`kb` field / `[kb]` in output lines). Note: mixing wildly
  different manual chunk params across KBs makes cross-KB `min_score` comparisons approximate.
- **Scope filtering**: `--scope` accepts `kb:slug` (filter within that one KB; the KB must
  be among the selected) or a plain `slug` (match in every selected KB that has it; KBs
  without the scope contribute no hits). Unknown `kb:slug` scopes error out and list all
  available `name:slug` values.
- **Migration**: a legacy single-vault install (`vault` key in the global config + `~/.kb/index`)
  is auto-migrated on the first run into `~/.kb/kbs/default/` — index content untouched,
  no rebuild triggered.

## Quick start

**Windows (easiest)**: double-click `scripts/kb_setup.bat` — it prompts for your
knowledge-base root directory (md files to be indexed) and an optional KB name
(empty = `default`), then runs the full setup.

**Command line / agent-driven:**

```bash
python scripts/kb_setup.py --vault "C:\path\to\your\notes"                # first KB (name: default)
python scripts/kb_setup.py --name sap-docs --vault "C:\path\to\other"    # add another KB
# To place the KB data folder elsewhere: add --kb-folder "D:\somewhere\.kb"
```

(Setup does, in order: generate/complete the global `~/.kb/kb_config.json` → register the
KB (`kbs/<name>/kb_config.json`) → pick embedding model → create `~/.kb/.venv` + install
`fastembed numpy flask` → download model → build this KB's index. Rerun anytime —
completed steps are skipped.)

Manual config if you prefer — global `~/.kb/kb_config.json`:

```json
{ "model": "jinaai/jina-embeddings-v2-base-zh" }
```

per-KB `~/.kb/kbs/<name>/kb_config.json` (copy `scripts/kb_config.example.json`):

```json
{
  "name": "my-kb",
  "vault": "C:/path/to/your/knowledge-base-root",
  "scope_aliases": {}
}
```

(`vault` is required per KB: every `.md` below it gets vectorized. All chunk params are
optional — auto-computed on first embedding and written back, user-set keys never
overwritten.)

## Configuration

**The scripts themselves contain no vault/model-specific config.** Global concerns
(model, perf, output params) live in `~/.kb/kb_config.json`; everything per-KB (vault,
chunking, excludes, aliases) lives in `~/.kb/kbs/<name>/kb_config.json`; the skill-side
selection lives in the `kb_vaults` / `kb_min_score` env vars (project `.env.json`).

**Global config (`~/.kb/kb_config.json`)**:

| Field | Default | Description |
|---|---|---|
| `model` | `jinaai/jina-embeddings-v2-base-zh` | fastembed embedding model name (shared by all KBs) |
| `chunk_preview` | `1200` | chunk preview limit in query output (chars) |
| `output_budget` | `12000` | total character budget for query output |
| `perf` | auto-computed | `intra_op_threads` / `batch_size` / `inter_op` / `cpu_mem_arena` — machine-global, speed only, never triggers a rebuild |

**Per-KB config (`~/.kb/kbs/<name>/kb_config.json`)**:

| Field | Default | Description |
|---|---|---|
| `name` | (folder name) | KB name |
| `vault` | (required) | knowledge-base root directory |
| `chunk_target` | `2000` | sections longer than this are split by paragraph (chars) |
| `chunk_min` | `200` | adjacent sections below this are merged (chars) |
| `overlap` | `320` | paragraph overlap when splitting (chars) |
| `embed_max_chars` | `1600` | embedding input truncation (chars, ≈800 tokens) |
| `exclude_dirs` | see example | directory names excluded from this KB's index |
| `scope_aliases` | `{}` | short scope aliases, e.g. `{"docupedia": "ewm-trade-docupedia"}` |

**Auto-tuning rules**: perf is computed on first embedding from the model context window
+ machine CPU/RAM (fingerprint-checked, recomputed on a new machine). Chunk params fill
into each KB's config the same way; keys explicitly set by the user are never overwritten.
Changes to chunk params or the global `model` are detected on the next query and trigger
an automatic full rebuild of the affected KB's index; output/exclude/alias fields take
effect immediately.

**scope (`--scope`) derivation**: scope name = vault top-level subdirectory with the
`N.`/`N-` numeric prefix stripped, lowercased and hyphenated (e.g.
`6.EWM Trade Docupedia` → `ewm-trade-docupedia`). Scopes are per-KB; cross-KB selection
uses the `kb:slug` / plain `slug` forms above.

**Chunk embedding context rule**: chunks with heading/meta get a
`<context> vault/file/heading/meta </context>` prefix before embedding; chunks with
neither heading nor meta (casual short notes / headingless short docs) get no prefix —
the path prefix would dominate ultra-short bodies and dilute semantic similarity,
causing misses. For chunks without context, empty `heading`/`meta` fields on short docs
are normal.

## AI-tool integration

**Claude Code (this skill)**: install this skill; set the `kb_vaults` env var (and
optionally `kb_min_score`) in the project's `.env.json` with the KB names this tool
should search. Nothing else to configure — scripts resolve `~/.kb`
themselves. If the KB data folder is missing or incomplete, the skill's initialization
flow runs `kb_setup.py` for you.

**Other tools / direct use**: call the CLI with the KB venv + skill script:

```bash
# Windows (Git Bash)
PYTHONIOENCODING=utf-8 "$HOME/.kb/.venv/Scripts/python.exe" -X utf8 "<skill dir>/scripts/kb_search.py" \
  query "how to configure the replenishment strategy" --k 8

# query options
#   --k N             number of results (default 8)
#   --min-score F     similarity threshold (default: kb_min_score env var or 0.2)
#   --files           list hit files only (dedupe key: kb + rel)
#   --json            machine-readable JSON output (each hit carries "kb")
#   --scope NAME      'kb:slug' = one KB only; plain 'slug' = across all selected KBs
#   --kbs NAME[,..]   KB selection override (default: kb_vaults env var)
#   --no-update       skip the per-KB incremental index update
#   rebuild           full rebuild; --kbs selects which KBs (default: all)
```

Incremental indexing is automatic on every query — each selected KB scans its own vault
and re-embeds only changed files (seconds-level each); no manual rebuild needed.

## Index test dialog

Browser UI to eyeball retrieval quality: type a query, get chunks with
score/kb/path/heading/preview. Searches the same KB set as the CLI (kb_vaults env var).

```bash
python "<skill dir>/scripts/kb_test.py" [--port 5000]   # auto-restarts with ~/.kb/.venv if deps are missing
# then open http://127.0.0.1:5000
```

(Low-score hits are shown too, to observe threshold effects; the server listens on
127.0.0.1 only — local testing.)

## Migration (copy to another machine)

1. Copy `~/.kb` (including `model/` to skip the model download (~0.1–1.1GB depending on the chosen model); the per-KB `kbs/` folders
   carry their configs and indexes) **and** this skill folder (scripts live only in `scripts/`).
2. Delete `~/.kb/.venv` if the target machine differs, then rerun `scripts/kb_setup.bat`
   (or `python scripts/kb_setup.py --name <name> --vault ...` per KB) — it recreates the
   venv and rebuilds missing indexes.

## Troubleshooting

- **fastembed won't install** (Python 3.14): recreate the venv with Python 3.12 —
  delete `~/.kb/.venv/`, then `py -3.12 -m venv .venv` and rerun setup.
- **Model download blocked by proxy**: set `model` in `~/.kb/kb_config.json` to
  `Qwen/Qwen3-Embedding-0.6B-Q` or `BAAI/bge-small-zh-v1.5`, delete `~/.kb/model/`, rerun setup.
- **OOM on large vault**: reduce `perf.batch_size` in `~/.kb/kb_config.json` (e.g. 4) and set `"computed": false` so auto-tuning won't overwrite it; no script change needed.
- **`kb_config.json not found` / no KBs found**: run `kb_setup.py --name <name> --vault <dir>` first.
- **`KB '<name>' not found`**: the name isn't under `~/.kb/kbs/` — register it via
  `kb_setup.py --name`, or fix the `kb_vaults` env var / pass `--kbs`.
- **`KB '<name>' has no index`**: run `kb_search.py rebuild --kbs <name>`.
- **Relevant hits missing / scores broadly low** (casual short-note corpora score lower
  overall): lower `kb_min_score` in `.env.json` (e.g. 0.15), or re-query with
  `--min-score 0` and judge hits by content relevance.
- Console prints garbled Chinese: always use `-X utf8` (and `PYTHONIOENCODING=utf-8`).

## Data boundary

- 100% local computation (fastembed/onnxruntime CPU). Corpus and embeddings never leave the machine.
- Only network action ever needed: the one-time model download (public weights, via your proxy).
