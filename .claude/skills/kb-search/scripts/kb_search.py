#!/usr/bin/env python
"""kb_search.py — multi-KB local vector RAG search CLI (self-contained, ships with the kb-search skill).

The script ships inside the skill's scripts/ folder; KB data lives in ~/.kb:
a GLOBAL config (~/.kb/kb_config.json: model + perf + output params, shared) and one
folder per knowledge base under ~/.kb/kbs/<name>/ (kb_config.json: vault + chunking +
exclude_dirs + scope_aliases, plus its own index/). The model cache (~/.kb/model) and
venv are global — all KBs share one embedding model. The skill copy selects its default
KB set via scripts/kb_sources.json (next to this script); --kbs overrides ad hoc.
The scripts contain no vault/model-specific config — change model, tuning, or vaults
only in the config files; skill copies distributed to other tools need no update.
100% local computation (fastembed/onnxruntime CPU); the corpus never leaves the machine.

Usage:
  python kb_search.py query "how to configure replenishment" [--k 8] [--min-score 0.3] [--files] [--json]
                            [--scope NAME | KB:NAME] [--kbs NAME[,NAME...]] [--no-update]
  python kb_search.py rebuild [--kbs NAME[,NAME...]]   (default: all discovered KBs)
For initialization (venv/model/index) use kb_setup.py in the same folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

# --- Windows console UTF-8 (cp1252 crashes on CJK output) ---
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent

# --- Global paths: KB root defaults to ~/.kb; model cache is global (shared by all KBs) ---
KB_DIR = Path.home() / ".kb"
CONFIG_FILE = KB_DIR / "kb_config.json"
KBS_DIR = KB_DIR / "kbs"
# Model cache dir (fastembed defaults to %TEMP%, which storage sense/disk cleanup
# wipes; pin it to ~/.kb/model)
MODEL_CACHE = str(KB_DIR / "model")

DEFAULT_MODEL = "jinaai/jina-embeddings-v2-base-zh"

# Embedding model name: global config "model" (shared by all KBs), resolved lazily
# so that importing this module without a config (e.g. from kb_setup) stays safe
MODEL_NAME = None

# KB name rule: lowercase kebab-case, 1-32 chars (used directly as a path component)
KB_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

# Skill-side min_score from kb_sources.json (set by load_sources_file(), None when unset)
SOURCES_MIN_SCORE: float | None = None

# Per-KB config fields (moved out of the legacy single config by migration)
PER_KB_FIELDS = ("vault", "chunk_target", "chunk_min", "overlap", "embed_max_chars",
                 "exclude_dirs", "scope_aliases")

# --- Tunables: global config override, built-in generic defaults otherwise ---
# Perf params are auto-computed by ensure_perf() on first embedding (model window +
# machine CPU/RAM) and written back to the global config; fields the user explicitly
# set are never overwritten. Chunk params are per-KB (auto-filled the same way).

# Runtime perf params (speed only, no effect on vectors, no rebuild); updated by ensure_perf()
PERF_KEYS = ("intra_op_threads", "batch_size", "inter_op", "cpu_mem_arena")
PERF = {"intra_op_threads": 2, "batch_size": 4, "inter_op": 1, "cpu_mem_arena": False}  # conservative defaults

# Output params (no effect on the index, take effect immediately; global — multi-KB
# output is one merged list with one budget)
CHUNK_PREVIEW = 1200  # chunk preview limit in query output (chars)
OUTPUT_BUDGET = 12000  # total character budget for query output

# Default similarity threshold when neither --min-score nor the skill-side
# kb_sources.json "min_score" key provides one (skill copy may tune it for its corpus)
DEFAULT_MIN_SCORE = 0.3

# Query embedding is never truncated (queries are short); chunk embeddings use
# the per-KB embed_max_chars. This constant is only a fallback for callers
# without a KB context.
EMBED_DEFAULT_MAX_CHARS = 1600

EMBED_MODEL = None  # lazy singleton (global, shared by all KBs)


# ============================ KB config ============================

@dataclass
class KBConfig:
    name: str
    vault: str
    kb_dir: Path            # ~/.kb/kbs/<name>
    index_dir: Path         # kb_dir / "index"
    exclude_dirs: set = field(default_factory=set)
    chunk_target: int = 2000   # sections longer than this are split by paragraph (chars)
    chunk_min: int = 200       # adjacent sections below this are merged (chars)
    overlap: int = 320         # paragraph overlap when splitting (chars)
    embed_max_chars: int = 1600  # embedding input truncation (chars)
    scopes: dict = field(default_factory=dict)  # slug -> subdir name (aliases merged in)

    @property
    def state_file(self) -> Path: return self.index_dir / "state.json"
    @property
    def chunks_file(self) -> Path: return self.index_dir / "chunks.jsonl"
    @property
    def vectors_file(self) -> Path: return self.index_dir / "vectors.npz"

    def idx_params(self) -> list:
        return [self.chunk_target, self.chunk_min, self.overlap, self.embed_max_chars]


def migrate_legacy() -> None:
    """One-time migration of the legacy single-KB layout to ~/.kb/kbs/default (idempotent).

    Legacy shape: ~/.kb/kb_config.json holds a 'vault' key; the index sits in ~/.kb/index.
    New shape: global config keeps only model/perf/output params; per-KB fields move to
    kbs/default/kb_config.json; the index moves to kbs/default/index. Skipped when
    ~/.kb/kbs already exists. Pure stdlib — kb_setup.py (system python) imports this.
    """
    if KBS_DIR.exists():
        return
    if not CONFIG_FILE.exists():
        return  # nothing to migrate; ensure_ready() reports the missing config
    try:
        cfg = json.load(open(CONFIG_FILE, encoding="utf-8"))
    except Exception:
        return
    if not cfg.get("vault"):
        return  # already new-shape (or empty); nothing to do

    kb_dir = KBS_DIR / "default"
    kb_dir.mkdir(parents=True, exist_ok=True)

    # move the legacy index if present; never overwrite an existing target
    old_index = KB_DIR / "index"
    new_index = kb_dir / "index"
    if old_index.exists() and not new_index.exists():
        shutil.move(str(old_index), str(new_index))
    elif old_index.exists():
        print(f"[migrate] WARNING: {new_index} already exists; legacy {old_index} left in place", file=sys.stderr)

    # per-KB config: move the per-KB fields out of the legacy config
    kb_cfg = {"name": "default"}
    for k in PER_KB_FIELDS:
        if k in cfg:
            kb_cfg[k] = cfg[k]
    json.dump(kb_cfg, open(kb_dir / "kb_config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    # slim the global config in place (keep unrecognized keys — forward-safe)
    keep = {k: v for k, v in cfg.items() if k not in PER_KB_FIELDS}
    json.dump(keep, open(CONFIG_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[migrate] legacy single-KB layout moved to {kb_dir}", file=sys.stderr)


def discover_kbs() -> dict:
    """Scan ~/.kb/kbs/*/kb_config.json -> {name: KBConfig}. Invalid folder names are skipped with a warning."""
    kbs: dict[str, KBConfig] = {}
    if not KBS_DIR.is_dir():
        return kbs
    for d in sorted(KBS_DIR.iterdir()):
        if not d.is_dir() or not (d / "kb_config.json").is_file():
            continue
        name = d.name
        if not KB_NAME_RE.match(name):
            print(f"[skip] invalid KB folder name: {name}", file=sys.stderr)
            continue
        try:
            cfg = json.load(open(d / "kb_config.json", encoding="utf-8"))
        except Exception as e:
            print(f"[skip] unreadable KB config for '{name}': {e}", file=sys.stderr)
            continue
        kbs[name] = KBConfig(
            name=name,
            vault=cfg.get("vault") or "",
            kb_dir=d,
            index_dir=d / "index",
            exclude_dirs=set(cfg.get("exclude_dirs") or [
                "_attachments", "_template", ".obsidian", ".claude", ".claudian",
                ".trash", "node_modules", ".venv",
            ]),
            chunk_target=int(cfg.get("chunk_target", 2000)),
            chunk_min=int(cfg.get("chunk_min", 200)),
            overlap=int(cfg.get("overlap", 320)),
            embed_max_chars=int(cfg.get("embed_max_chars", 1600)),
        )
        kbs[name].scopes = derive_scopes(kbs[name])
    return kbs


def derive_scopes(kb: KBConfig) -> dict:
    """vault top-level dir -> scope name: strip 'N.'/'N-' numeric prefix, lowercase-hyphenate;
    merge optional scope_aliases from the KB config."""
    scopes = {}
    try:
        entries = sorted(p for p in Path(kb.vault).iterdir() if p.is_dir())
    except OSError:
        return scopes
    for p in entries:
        if p.name in kb.exclude_dirs or p.name.startswith("."):
            continue
        name = re.sub(r"^\d+[.\-_ ]\s*", "", p.name).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if slug:
            scopes.setdefault(slug, p.name)
    # optional per-KB config "scope_aliases": {"short": "<scope name or subdir name>"} adds short aliases
    kb_cfg_path = kb.kb_dir / "kb_config.json"
    try:
        aliases = json.load(open(kb_cfg_path, encoding="utf-8")).get("scope_aliases") or {}
    except Exception:
        aliases = {}
    for alias, target in aliases.items():
        if target in scopes:
            scopes[alias] = scopes[target]
        elif target in scopes.values():
            scopes[alias] = target
    return scopes


def load_sources_file() -> list | None:
    """Read scripts/kb_sources.json (next to this script): {"kbs": [...], "min_score": F} or a bare array.
    Returns the KB names (None when absent or unset); exits 2 on malformed content.
    The optional "min_score" key is stored in SOURCES_MIN_SCORE (None when unset)."""
    global SOURCES_MIN_SCORE
    SOURCES_MIN_SCORE = None
    path = SCRIPT_DIR / "kb_sources.json"
    if not path.exists():
        return None
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        sys.stderr.write(f"ERROR: {path} is not valid JSON: {e}\n")
        sys.exit(2)
    if isinstance(data, dict) and data.get("min_score") is not None:
        try:
            SOURCES_MIN_SCORE = float(data["min_score"])
        except (TypeError, ValueError):
            sys.stderr.write(f"ERROR: {path}: 'min_score' must be a number\n")
            sys.exit(2)
    names = data.get("kbs") if isinstance(data, dict) else data
    if names is None or names == []:
        return None
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        sys.stderr.write(f"ERROR: {path}: 'kbs' must be a list of KB names\n")
        sys.exit(2)
    # dedupe, keep order
    seen, out = set(), []
    for n in names:
        n = n.strip()
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def select_kbs(arg: str | None = None, all_mode: bool = False) -> list:
    """Resolve the KB set: --kbs > kb_sources.json > fallback. Exits 2 with clear messages."""
    discovered = discover_kbs()
    if not discovered:
        sys.stderr.write(f"ERROR: no knowledge bases found under {KBS_DIR}. "
                         f"Run kb_setup.py --name <name> --vault <dir> first.\n")
        sys.exit(2)

    if all_mode:
        return list(discovered.values())

    if arg:
        names = [n.strip() for n in arg.split(",") if n.strip()]
    else:
        names = load_sources_file()
    if not names:
        # fallback: default KB if present, else the single discovered KB
        if "default" in discovered:
            names = ["default"]
        elif len(discovered) == 1:
            names = list(discovered)
        else:
            sys.stderr.write(f"ERROR: no KB selection. Available KBs: {', '.join(discovered)}. "
                             f"Set them in {SCRIPT_DIR / 'kb_sources.json'} (see kb_sources.example.json) "
                             f"or pass --kbs <name[,name...]>\n")
            sys.exit(2)

    missing = [n for n in names if n not in discovered]
    if missing:
        sys.stderr.write(f"ERROR: KB '{missing[0]}' not found. Available KBs: {', '.join(discovered)} "
                         f"(set them in {SCRIPT_DIR / 'kb_sources.json'} via kb_setup.py --name, or pass --kbs)\n")
        sys.exit(2)

    kbs = [discovered[n] for n in names]
    for kb in kbs:
        if not kb.vault:
            sys.stderr.write(f"ERROR: KB '{kb.name}': 'vault' is empty in {kb.kb_dir / 'kb_config.json'}\n")
            sys.exit(2)
        if not Path(kb.vault).is_dir():
            sys.stderr.write(f"ERROR: KB '{kb.name}': vault directory does not exist: {kb.vault}\n")
            sys.exit(2)
    return kbs


def ensure_ready() -> list:
    """Validate the environment (global config, migration, KB selection); returns the selected KBs.
    Called from main() and by embedder reusers like kb_test.py. Importing this module never exits."""
    if not CONFIG_FILE.exists():
        sys.stderr.write(f"ERROR: {CONFIG_FILE} not found. Run kb_setup.py first (see skill README).\n")
        sys.exit(2)
    try:
        json.load(open(CONFIG_FILE, encoding="utf-8"))
    except Exception as e:
        sys.stderr.write(f"ERROR: {CONFIG_FILE} is not valid JSON: {e}\n")
        sys.exit(2)
    migrate_legacy()
    return select_kbs()


# ============================ Global config / perf ============================

def load_global_config() -> dict:
    try:
        return json.load(open(CONFIG_FILE, encoding="utf-8"))
    except Exception:
        return {}


def resolve_model_name() -> str:
    """Resolve the embedding model name from the global config (cached)."""
    global MODEL_NAME
    if MODEL_NAME is None:
        MODEL_NAME = load_global_config().get("model") or DEFAULT_MODEL
    return MODEL_NAME


def apply_global_params(cfg: dict) -> None:
    """Apply the global output params (single source: global config with built-in defaults)."""
    global CHUNK_PREVIEW, OUTPUT_BUDGET
    CHUNK_PREVIEW = int(cfg.get("chunk_preview", 1200))
    OUTPUT_BUDGET = int(cfg.get("output_budget", 12000))


# --- Perf auto-tuning: computed from model window + machine CPU/RAM, written back to the
#     global config (machine-global, never per-KB); chunk params fill into per-KB configs.
#     Incremental re-embedding reuses it; recomputed automatically on a new machine
#     (fingerprint mismatch). User-set fields are never overwritten. ---

_DESC_SEQ_RE = re.compile(r"(\d{3,5})\s*(?:input tokens|tokens? (?:input )?truncat)", re.I)


def hw_fingerprint() -> str:
    logical = os.cpu_count() or 2
    return f"cores={logical},ram_gb={round(hw_total_gb())}"


def hw_total_gb() -> float:
    """Physical RAM in GB (pure stdlib; falls back to 8GB on failure)."""
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.ullTotalPhys / (1 << 30)
        return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / (1 << 30)
    except Exception:
        return 8.0


def model_meta(model_name: str) -> dict:
    """fastembed built-in supported-models metadata (local JSON, no network)."""
    try:
        from fastembed import TextEmbedding
        for m in TextEmbedding.list_supported_models():
            if isinstance(m, dict) and m.get("model") == model_name:
                return m
    except Exception:
        pass
    return {}


def compute_perf() -> dict:
    """Compute chunking & runtime params from model window/size + CPU/RAM (with safety margin)."""
    meta = model_meta(resolve_model_name())
    size_gb = float(meta.get("size_in_GB") or 0)
    # model window: e.g. "8192 input tokens truncation" from description; fallback 512 if absent
    seq_max = 512
    dm = _DESC_SEQ_RE.search(meta.get("description") or "")
    if dm:
        seq_max = int(dm.group(1))

    total_gb = hw_total_gb()
    logical = os.cpu_count() or 2
    physical = max(1, logical // 2)  # no stdlib way to get physical cores on Windows; assume HT
    avail_gb = total_gb - 2.0 - size_gb  # margin for OS + resident apps

    # chunking: model window x memory tier (attention buffers are O(seq^2), tier includes safety factor)
    mem_cap = 512 if avail_gb < 6 else 1024 if avail_gb < 12 else 2048 if avail_gb < 24 else 4096
    seq_tokens = min(seq_max, mem_cap)
    embed_max_chars = seq_tokens * 2          # 1 token ~ 2 chars (empirical, CJK-heavy)
    chunk_target = int(embed_max_chars * 1.25)  # section split target slightly above embed truncation
    chunk_min = max(200, embed_max_chars // 8)
    overlap = embed_max_chars // 5

    # runtime: per-sample attention peak ~ 0.15GB x (seq/800); batch = available / peak
    unit_gb = 0.15 * (seq_tokens / 800)
    batch_size = max(2, min(32, int(avail_gb / unit_gb)))
    return {
        "chunk_target": chunk_target,
        "chunk_min": chunk_min,
        "overlap": overlap,
        "embed_max_chars": embed_max_chars,
        "perf": {
            "intra_op_threads": physical,
            "batch_size": batch_size,
            "inter_op": 1,
            "cpu_mem_arena": avail_gb > 6,
            "hw_fingerprint": hw_fingerprint(),
            "computed": True,
            "computed_at": time.strftime("%Y-%m-%d %H:%M %z"),
        },
    }


def ensure_perf(kb: KBConfig | None = None) -> None:
    """Ensure the global perf/output params are valid; optionally fill missing chunk params into the KB config.

    - perf present and fingerprint matches -> reuse (zero cost)
    - perf.computed is false (user-managed) -> respect user values, only refresh fingerprint/missing keys
    - chunk params: when kb is given and its config lacks any key, write the computed value
      (keys explicitly set in the KB config are never overwritten)
    """
    cfg = load_global_config()
    perf = cfg.get("perf") or {}
    fp = hw_fingerprint()
    need_write = False
    if perf.get("hw_fingerprint") != fp or not all(k in perf for k in PERF_KEYS):
        computed = compute_perf()
        if perf and perf.get("computed") is False:
            # user-managed: take fingerprint and missing keys only, keep values
            for k in PERF_KEYS:
                perf.setdefault(k, computed["perf"][k])
            perf["hw_fingerprint"] = fp
        else:
            perf = computed["perf"]
        cfg["perf"] = perf
        need_write = True
    if "chunk_preview" not in cfg:
        cfg["chunk_preview"] = CHUNK_PREVIEW
        need_write = True
    if "output_budget" not in cfg:
        cfg["output_budget"] = OUTPUT_BUDGET
        need_write = True
    if need_write:
        json.dump(cfg, open(CONFIG_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"  [perf] params written to {CONFIG_FILE.name}: "
              f"threads={perf.get('intra_op_threads')} batch={perf.get('batch_size')} "
              f"arena={perf.get('cpu_mem_arena')}", file=sys.stderr)

    # fill missing chunk params into the KB config (user-set keys are never overwritten)
    if kb is not None:
        kb_cfg_path = kb.kb_dir / "kb_config.json"
        try:
            kb_cfg = json.load(open(kb_cfg_path, encoding="utf-8"))
        except Exception:
            kb_cfg = {}
        missing = [k for k in ("chunk_target", "chunk_min", "overlap", "embed_max_chars")
                   if k not in kb_cfg]
        if missing:
            computed = compute_perf()
            for k in missing:
                kb_cfg[k] = computed[k]
                setattr(kb, k, int(computed[k]))
            json.dump(kb_cfg, open(kb_cfg_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    fresh = load_global_config()
    apply_global_params(fresh)
    p = fresh.get("perf") or {}
    for k in PERF_KEYS:
        if k in p:
            PERF[k] = p[k]


# ============================ Parsing / chunking ============================

META_BLOCK_RE = re.compile(r"^```[ \t]*\n(.*?)```", re.S)
KV_LINE_RE = re.compile(r"^\s*([A-Za-z_][\w ]*):\s*(.+)$")
HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
WIKI_EMBED_RE = re.compile(r"!\[\[([^\]]+)\]\]")
WIKI_LINK_RE = re.compile(r"\[\[([^\]\|]+)(?:\|[^\]]*)?\]\]")
DOCUPEDIA_PAGEID_RE = re.compile(r"Page ID:\s*(\d+)\s*\|\s*Space:\s*(\S+)\s*\|\s*Version:\s*(\d+)")


def clean_text(text: str) -> str:
    """Strip image embeds; keep link text for wiki links."""
    text = WIKI_EMBED_RE.sub("", text)
    text = WIKI_LINK_RE.sub(r"\1", text)
    return text


def parse_metadata_block(text: str) -> tuple[dict, str]:
    """Extract key-value metadata from an untagged ``` block at doc start (BR/Defect note format).

    Returns (metadata dict, remaining text with the block removed). Bare code
    blocks that are not key-value are kept as-is.
    """
    m = META_BLOCK_RE.match(text.lstrip("﻿ \n"))
    if not m:
        return {}, text
    body = m.group(1)
    kvs = {}
    for line in body.splitlines():
        km = KV_LINE_RE.match(line)
        if km:
            kvs[km.group(1).strip().lower().replace(" ", "_")] = km.group(2).strip()
    # require >= 2 kv pairs to treat as a metadata block, otherwise keep as a plain code block
    if len(kvs) < 2:
        return {}, text
    rest = text[: m.start()] + text[m.end():]
    return kvs, rest


def parse_docupedia_header(text: str) -> tuple[dict, str]:
    """Extract the Docupedia metadata header (source page/Page ID/Version); returns (meta, text sans header)."""
    meta = {}
    pm = DOCUPEDIA_PAGEID_RE.search(text)
    if pm:
        meta["page_id"] = pm.group(1)
        meta["space"] = pm.group(2)
        meta["version"] = pm.group(3)
        # header ends at the first blank line
        end = text.find("\n\n", pm.start())
        if end > 0 and "源页面" in text[:end]:
            text = text[end + 2:]
    return meta, text


def iter_sections(text: str):
    """Split by heading levels; yields (heading_chain, section_text)."""
    chain: list[tuple[int, str]] = []
    buf: list[str] = []
    buf_heading: list[tuple[int, str]] = []

    collected = []
    for line in text.splitlines():
        hm = HEADING_RE.match(line)
        if hm:
            if buf:
                collected.append((" > ".join(h for _, h in buf_heading), "\n".join(buf).strip()))
                buf = []
            level = len(hm.group(1))
            title = hm.group(2).strip()
            chain = [c for c in chain if c[0] < level]
            chain.append((level, title))
            buf_heading = list(chain)
            buf.append(line)
        else:
            buf.append(line)
    if buf:
        collected.append((" > ".join(h for _, h in buf_heading), "\n".join(buf).strip()))
    yield from (c for c in collected if c[1])


def split_long_section(text: str, target: int, overlap: int) -> list[str]:
    """Split an over-long section by paragraph with overlap."""
    if len(text) <= target:
        return [text]
    paras = re.split(r"\n\s*\n", text)
    parts: list[str] = []
    cur = ""
    for p in paras:
        if cur and len(cur) + len(p) > target:
            parts.append(cur)
            cur = cur[-overlap:] + "\n\n" + p if overlap else p
        else:
            cur = cur + "\n\n" + p if cur else p
    if cur:
        parts.append(cur)
    return parts


def chunk_file(kb: KBConfig, path: Path, rel: str) -> list[dict]:
    """One md file -> chunk list. Each chunk: {text, path, rel, vault, heading, meta}."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        # read fails on OneDrive on-demand files not yet materialized locally; skip
        print(f"  [skip] read failed: {rel} ({e})", file=sys.stderr)
        return []
    if not raw.strip():
        return []

    meta: dict = {}
    kvs, text = parse_metadata_block(raw)
    meta.update(kvs)
    dmeta, text = parse_docupedia_header(text)
    meta.update(dmeta)
    text = clean_text(text)

    vault_name = kb.name

    chunks: list[dict] = []
    for heading, sec in iter_sections(text):
        for piece in split_long_section(sec, kb.chunk_target, kb.overlap):
            chunks.append({
                "text": piece,
                "heading": heading,
                "path": str(path),
                "rel": rel.replace(os.sep, "/"),
                "vault": vault_name,
                "meta": meta,
            })

    # ```log blocks become whole chunks (type=log)
    for lm in re.finditer(r"```log\n(.*?)```", raw, re.S):
        log_body = lm.group(1).strip()
        if log_body:
            chunks.append({
                "text": log_body,
                "heading": "log",
                "path": str(path),
                "rel": rel.replace(os.sep, "/"),
                "vault": vault_name,
                "meta": dict(meta, type="log"),
            })

    # short docs without headings (iter_sections yields nothing) -> single whole-doc chunk
    if not chunks and text.strip():
        chunks.append({
            "text": text.strip(),
            "heading": "",
            "path": str(path),
            "rel": rel.replace(os.sep, "/"),
            "vault": vault_name,
            "meta": meta,
        })
    return chunks


def chunk_context(c: dict) -> str:
    """Context prefix prepended before embedding.

    Chunks with neither heading nor meta (casual short notes / headingless short
    docs) get no prefix: a vault/file path prefix dominates ultra-short bodies
    and dilutes semantic similarity below min_score, causing misses (measured:
    bare text 0.48 vs 0.20 with context, default threshold 0.35). Long docs
    with heading/meta are unaffected.
    """
    if not c["heading"] and not c.get("meta"):
        return c["text"]
    lines = [f"vault: {c['vault']}", f"file: {c['rel']}"]
    if c["heading"]:
        lines.append(f"heading: {c['heading']}")
    m = c.get("meta") or {}
    for key in ("br_id", "defect_id", "page_id", "version", "tags", "type"):
        if m.get(key):
            lines.append(f"{key}: {m[key]}")
    return "<context>\n" + "\n".join(lines) + "\n</context>\n\n" + c["text"]


def chunk_hash(c: dict) -> str:
    return hashlib.sha256(chunk_context(c).encode("utf-8")).hexdigest()[:16]


# ============================ File scanning ============================

def iter_md_files(kb: KBConfig) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(kb.vault):
        dirnames[:] = [d for d in dirnames if d not in kb.exclude_dirs]
        for fn in filenames:
            if fn.lower().endswith(".md"):
                files.append(Path(dirpath) / fn)
    return files


def fingerprint(path: Path) -> dict:
    st = path.stat()
    return {"mtime": st.st_mtime, "size": st.st_size}


def content_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def scan_changes(kb: KBConfig, state: dict) -> tuple[list[Path], list[str]]:
    """Compare against state.json; returns (changed files, removed rels)."""
    changed, removed = [], []
    seen_rels = set()
    for path in iter_md_files(kb):
        rel = str(path).replace("\\", "/")
        seen_rels.add(rel)
        fp = fingerprint(path)
        old = state.get("files", {}).get(rel)
        if old and old.get("mtime") == fp["mtime"] and old.get("size") == fp["size"]:
            continue
        # mtime/size changed -> confirm via hash (OneDrive touches mtime without content change)
        try:
            sha = content_sha(path)
        except OSError:
            print(f"  [skip] unreadable: {rel}", file=sys.stderr)
            continue
        if old and old.get("sha") == sha:
            state["files"][rel] = {**fp, "sha": sha}
            continue
        changed.append(path)
        state["files"][rel] = {**fp, "sha": sha}
    removed = [rel for rel in state.get("files", {}) if rel not in seen_rels]
    for rel in removed:
        state["files"].pop(rel, None)
    return changed, removed


# ============================ Indexing ============================

def get_model():
    global EMBED_MODEL
    if EMBED_MODEL is None:
        ensure_perf()  # no KB context: global perf params only
        model_name = resolve_model_name()
        import onnxruntime as _ort
        from fastembed import TextEmbedding
        # threads/arena are computed per machine by ensure_perf() into the global config
        # (conservative defaults otherwise): arena fragmentation is acceptable on
        # RAM-rich machines, auto-disabled on tight ones
        so = _ort.SessionOptions()
        so.intra_op_num_threads = PERF["intra_op_threads"]
        so.inter_op_num_threads = PERF["inter_op"]
        so.enable_cpu_mem_arena = PERF["cpu_mem_arena"]
        so.log_severity_level = 3
        EMBED_MODEL = TextEmbedding(model_name, cache_dir=MODEL_CACHE)
        EMBED_MODEL.model.model = _ort.InferenceSession(
            str(EMBED_MODEL.model.model._model_path), sess_options=so
        )
    return EMBED_MODEL


def embed_texts(texts: list[str], max_chars: int | None = None) -> "np.ndarray":
    """Embed texts; chunk-embedding paths pass the per-KB embed_max_chars, query embedding passes None."""
    import numpy as np
    model = get_model()
    if max_chars is not None:
        texts = [t[:max_chars] for t in texts]
    # batch_size computed from RAM/sequence length by ensure_perf() (PERF["batch_size"])
    vecs = np.stack([np.asarray(v, dtype=np.float32) for v in model.embed(texts, batch_size=PERF["batch_size"])])
    n = np.linalg.norm(vecs, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return vecs / n


def build_full(kb: KBConfig) -> None:
    import numpy as np
    ensure_perf(kb)  # compute/validate perf params and fill per-KB chunk params before first embedding
    t0 = time.time()
    kb.index_dir.mkdir(parents=True, exist_ok=True)
    state = {"model": resolve_model_name(), "idx_params": kb.idx_params(), "files": {}}
    all_chunks: list[dict] = []
    files = iter_md_files(kb)
    print(f"[{kb.name}] Indexing {len(files)} md files ...")
    for path in files:
        rel = str(path).replace("\\", "/")
        fp = fingerprint(path)
        try:
            state["files"][rel] = {**fp, "sha": content_sha(path)}
        except OSError:
            print(f"  [skip] unreadable: {rel}", file=sys.stderr)
            continue
        all_chunks.extend(chunk_file(kb, path, rel))
    print(f"[{kb.name}] {len(all_chunks)} chunks, embedding ...")
    if all_chunks:
        vecs = embed_texts([chunk_context(c) for c in all_chunks], max_chars=kb.embed_max_chars)
        np.savez_compressed(kb.vectors_file, vectors=vecs)
        with open(kb.chunks_file, "w", encoding="utf-8") as f:
            for c in all_chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    state["built_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state["n_chunks"] = len(all_chunks)
    json.dump(state, open(kb.state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[{kb.name}] Done: {len(all_chunks)} chunks in {time.time()-t0:.1f}s -> {kb.index_dir}")
    STATUS[kb.name] = {"n_chunks": len(all_chunks), "vault": kb.vault,
                       "built_at": state["built_at"]}


def incremental(kb: KBConfig, allow_rebuild: bool = True) -> None:
    """Incremental index update for one KB (called automatically before each query)."""
    import numpy as np
    if not (kb.state_file.exists() and kb.chunks_file.exists() and kb.vectors_file.exists()):
        sys.stderr.write(f"ERROR: KB '{kb.name}' has no index ({kb.index_dir}). "
                         f"Run: kb_search.py rebuild --kbs {kb.name}\n")
        sys.exit(2)
    state = json.load(open(kb.state_file, encoding="utf-8"))
    # legacy state (chunk_params instead of idx_params): treat as mismatch, one full rebuild to normalize
    if state.get("model") != resolve_model_name() or state.get("idx_params") != kb.idx_params():
        if not allow_rebuild:
            sys.stderr.write(f"ERROR: KB '{kb.name}': model/index params changed but update is disabled; "
                             f"run: kb_search.py rebuild --kbs {kb.name}\n")
            sys.exit(2)
        print(f"[{kb.name}] model/index params changed, full rebuild ...", file=sys.stderr)
        build_full(kb)
        return
    changed, removed = scan_changes(kb, state)
    if not changed and not removed:
        STATUS[kb.name] = {"n_chunks": state.get("n_chunks", 0), "vault": kb.vault,
                           "built_at": state.get("built_at", "")}
        return
    print(f"[{kb.name}] [incr] {len(changed)} changed, {len(removed)} removed", file=sys.stderr)
    chunks = [json.loads(l) for l in open(kb.chunks_file, encoding="utf-8")]
    changed_set = {str(p).replace("\\", "/") for p in changed}
    removed_set = set(removed)
    # keep: unchanged and not removed
    kept = [c for c in chunks if c["rel"] not in removed_set and c["rel"] not in changed_set]
    kept_keys = {chunk_hash(c) for c in kept}
    # re-chunk changed files, embed only new chunks
    new_chunks: list[dict] = []
    to_embed: list[dict] = []
    for path in changed:
        rel = str(path).replace("\\", "/")
        for c in chunk_file(kb, path, rel):
            new_chunks.append(c)
            if chunk_hash(c) not in kept_keys:
                to_embed.append(c)
    if to_embed:
        vecs_new = embed_texts([chunk_context(c) for c in to_embed], max_chars=kb.embed_max_chars)
        emb_map = {chunk_hash(c): v for c, v in zip(to_embed, vecs_new)}
    else:
        emb_map = {}
    # old vectors: read row-wise
    old_vecs = np.load(kb.vectors_file)["vectors"]
    all_chunks, all_vecs = [], []
    for c, v in zip(chunks, old_vecs):
        if c["rel"] in removed_set or c["rel"] in changed_set:
            continue
        all_chunks.append(c)
        all_vecs.append(v)
    for c in new_chunks:
        all_chunks.append(c)
        h = chunk_hash(c)
        all_vecs.append(emb_map[h] if h in emb_map else np.zeros(old_vecs.shape[1], dtype=np.float32))
    if all_vecs:
        vecs = np.stack(all_vecs)
        # non-embedded new chunks (hash present in kept but vector lost) cannot recur;
        # kept chunks always have their vector in old_vecs
        np.savez_compressed(kb.vectors_file, vectors=vecs)
        with open(kb.chunks_file, "w", encoding="utf-8") as f:
            for c in all_chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    state["n_chunks"] = len(all_chunks)
    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    json.dump(state, open(kb.state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    STATUS[kb.name] = {"n_chunks": len(all_chunks), "vault": kb.vault,
                       "built_at": state.get("built_at", "")}


# ============================ Query ============================

# index status per KB (read by embedder reusers like kb_test.py via kb_status(); filled by
# incremental()/build_full()/load_index())
STATUS: dict = {}


def load_index(kb: KBConfig) -> tuple:
    import numpy as np
    if not (kb.chunks_file.exists() and kb.vectors_file.exists()):
        sys.stderr.write(f"ERROR: KB '{kb.name}' has no index ({kb.index_dir}). "
                         f"Run: kb_search.py rebuild --kbs {kb.name}\n")
        sys.exit(2)
    chunks = [json.loads(l) for l in open(kb.chunks_file, encoding="utf-8")]
    vecs = np.load(kb.vectors_file)["vectors"]
    if kb.name not in STATUS:
        st = {}
        try:
            st = json.load(open(kb.state_file, encoding="utf-8"))
        except Exception:
            pass
        STATUS[kb.name] = {"n_chunks": len(chunks), "vault": kb.vault,
                           "built_at": st.get("built_at", "")}
    return chunks, vecs


def kb_status() -> list[dict]:
    """Per-KB index status (name/vault/n_chunks/built_at) for embedder reusers."""
    return [{"name": n, **info} for n, info in STATUS.items()]


def search_kb(kb: KBConfig, qv: "np.ndarray", k: int, min_score: float, scope: str | None) -> list:
    """Single-KB core search: cosine over this KB's vectors, optional scope filter, min_score filter."""
    import numpy as np
    chunks, vecs = load_index(kb)
    if not chunks:
        return []
    sims = vecs @ qv
    order = np.argsort(-sims)

    prefix = ""
    if scope:
        if scope not in kb.scopes:
            return None  # sentinel: unknown scope for this KB (caller decides how to report)
        prefix = kb.scopes[scope]
    results = []
    for i in order:
        c = chunks[int(i)]
        if prefix and not c["rel"].replace("/", os.sep).startswith(prefix) and prefix not in c["rel"]:
            continue
        results.append((float(sims[int(i)]), c))
        if len(results) >= k:
            break
    return [(s, c) for s, c in results if s >= min_score]


def search(query: str, k: int = 8, min_score: float | None = None, scope: str | None = None,
           kbs: list | None = None, no_update: bool = False) -> list:
    """Multi-KB search: query embedded once, per-KB results merged and re-ranked by score.

    Returns [(score, chunk, kb_name), ...]. chunk dicts carry an extra "kb" key.
    scope: "kb:slug" filters within that KB only (must be among the selected KBs);
    a plain "slug" applies in every selected KB that has it (unknown slugs are
    ignored for cross-KB unions; use "kb:slug" form to get strict validation).
    no_update: skip the per-KB incremental index update (index is used as-is).
    min_score: None resolves to the skill-side kb_sources.json "min_score" key,
    falling back to DEFAULT_MIN_SCORE (CLI flag > kb_sources.json > default).
    """
    if min_score is None:
        if SOURCES_MIN_SCORE is None and (SCRIPT_DIR / "kb_sources.json").exists():
            load_sources_file()
        min_score = SOURCES_MIN_SCORE if SOURCES_MIN_SCORE is not None else DEFAULT_MIN_SCORE
    if kbs is None:
        kbs = select_kbs()
    if not kbs:
        sys.stderr.write("ERROR: no KBs selected\n")
        sys.exit(2)
    ensure_perf(kbs[0])

    # scope parsing: "kb:slug" targets one KB; plain slug applies across all selected KBs
    kb_scope: tuple[str, str] | None = None
    plain_scope = None
    if scope and ":" in scope:
        kb_name, _, slug = scope.partition(":")
        kb_name, slug = kb_name.strip(), slug.strip()
        if not any(b.name == kb_name for b in kbs):
            sys.stderr.write(f"ERROR: scope prefix '{kb_name}' is not among the selected KBs: "
                             f"{', '.join(b.name for b in kbs)}\n")
            sys.exit(2)
        if not slug:
            sys.stderr.write(f"ERROR: empty scope after prefix '{kb_name}:'\n")
            sys.exit(2)
        kb_scope = (kb_name, slug)
    else:
        plain_scope = scope or None

    qv = embed_texts([query])[0]  # query embedding: no truncation (queries are short)

    merged: list[tuple[float, dict]] = []
    for kb in kbs:
        incremental(kb, allow_rebuild=not no_update)
        this_scope = slug if (kb_scope and kb_scope[0] == kb.name) else plain_scope
        if this_scope and this_scope not in kb.scopes:
            # strict validation for the kb:slug form; plain slugs skip KBs without the scope
            avail = ", ".join(f"{b.name}:{s}" for b in kbs for s in sorted(b.scopes))
            sys.stderr.write(f"ERROR: unknown scope '{this_scope}' for KB '{kb.name}'. Available: {avail or '(none)'}\n")
            sys.exit(2)
        res = search_kb(kb, qv, k, min_score, this_scope)
        for s, c in res:
            c = {**c, "kb": kb.name}
            merged.append((s, c))

    merged.sort(key=lambda t: -t[0])
    return [(s, c, c["kb"]) for s, c in merged[:k]]


def do_query(query: str, k: int, min_score: float, files_only: bool, as_json: bool,
             scope: str | None, kbs_arg: str | None, no_update: bool) -> None:
    kbs = select_kbs(kbs_arg)
    apply_global_params(load_global_config())
    results = search(query, k=k, min_score=min_score, scope=scope, kbs=kbs, no_update=no_update)

    if as_json:
        print(json.dumps([{
            "score": round(s, 4), "kb": c["kb"], "file": c["path"], "rel": c["rel"],
            "heading": c["heading"], "meta": c.get("meta"), "text": c["text"],
        } for s, c, _kb in results], ensure_ascii=False, indent=1))
        return

    if not results:
        print("NO HIT (below min-score)")
        return

    if files_only:
        seen = set()
        for s, c, _kb in results:
            key = (c["kb"], c["rel"])
            if key not in seen:
                seen.add(key)
                print(f"{s:.3f}  [{c['kb']}]  {c['path']}")
        return

    budget = OUTPUT_BUDGET
    for n, (s, c, _kb) in enumerate(results, 1):
        meta = c.get("meta") or {}
        metaline = " ".join(f"{kk}={meta[kk]}" for kk in ("br_id", "defect_id", "page_id", "version", "type") if meta.get(kk))
        head = f"[{n}] score={s:.3f} | {c['kb']} | {c['rel']}"
        if c["heading"]:
            head += f" | {c['heading']}"
        if metaline:
            head += f" | {metaline}"
        preview = c["text"][:CHUNK_PREVIEW] + (" …[truncated]" if len(c["text"]) > CHUNK_PREVIEW else "")
        block = head + "\n" + preview + "\n"
        if budget - len(block) < 0:
            print(f"[{n}] score={s:.3f} | {c['kb']} | {c['rel']} | {c['heading']}  (over output budget, use Read on the file)")
            continue
        budget -= len(block)
        print(block)


def main() -> None:
    ap = argparse.ArgumentParser(description="Local vector RAG search over multiple knowledge bases")
    sub = ap.add_subparsers(dest="cmd", required=True)
    qp = sub.add_parser("query", help="semantic search across the selected KBs")
    qp.add_argument("query")
    qp.add_argument("--k", type=int, default=8)
    qp.add_argument("--min-score", type=float, default=None,
                    help="similarity threshold (default: kb_sources.json 'min_score' or 0.3)")
    qp.add_argument("--files", action="store_true", help="list hit files only")
    qp.add_argument("--json", action="store_true", help="JSON output")
    qp.add_argument("--scope", default=None,
                    help="filter by vault subdirectory: 'kb:slug' targets one KB, plain 'slug' applies across all selected KBs")
    qp.add_argument("--kbs", default=None, help="comma-separated KB names (overrides scripts/kb_sources.json)")
    qp.add_argument("--no-update", action="store_true", help="skip the per-KB incremental index update")
    rp = sub.add_parser("rebuild", help="(re)build indexes (default: all discovered KBs)")
    rp.add_argument("--kbs", default=None, help="comma-separated KB names (default: all)")
    rp.add_argument("--full", action="store_true", help="kept for compatibility (rebuild is always full)")
    args = ap.parse_args()

    if args.cmd == "rebuild":
        kbs = select_kbs(args.kbs, all_mode=args.kbs is None)
        apply_global_params(load_global_config())
        for kb in kbs:
            build_full(kb)
    elif args.cmd == "query":
        do_query(args.query, args.k, args.min_score, args.files, args.json,
                 args.scope, args.kbs, args.no_update)


if __name__ == "__main__":
    main()
