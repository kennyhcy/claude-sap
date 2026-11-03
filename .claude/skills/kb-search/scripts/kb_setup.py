#!/usr/bin/env python
"""kb_setup.py — KB data folder initialization script (pure stdlib, runs on system python).

Belongs to the kb-search skill together with kb_search.py/kb_test.py (scripts live
only in the skill's scripts/ folder, never in the KB data folder); everything it
generates goes into the KB data folder: default ~/.kb, override with --kb-folder.
Completed steps are skipped automatically, so re-running is safe; rerun after
machine migration to fill the gaps.

Layout created:
  ~/.kb/kb_config.json              # global: model + perf + output params
  ~/.kb/.venv/                      # venv (global)
  ~/.kb/model/                      # embedding model cache (global, shared by all KBs)
  ~/.kb/kbs/<name>/kb_config.json   # per-KB: vault + chunk/exclude/scope params
  ~/.kb/kbs/<name>/index/           # per-KB vector index

Steps:
  1. Config: generate the global kb_config.json (if absent), write model
  2. KB registration: create/complete kbs/<name>/kb_config.json with vault
  3. Model: interactive embedding model choice (written to the global config)
  4. venv: create .venv in the KB data folder and install fastembed numpy flask (via https_proxy)
  5. Model download: pre-fetch the chosen model into model/ (skipped if present)
  6. Index: call the skill's kb_search.py rebuild --kbs <name> to vectorize this KB's vault

Usage:
  python kb_setup.py --vault <path>                # non-interactive (AI tool / agent driven)
  python kb_setup.py --name sap-docs --vault <p>   # register/add another knowledge base
  python kb_setup.py                               # fully interactive
  python kb_setup.py --kb-folder <dir>             # KB data folder outside the default location
  python kb_setup.py --model <name>                # specify model directly (global)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

# Script folder = the skill's scripts/ folder (read-only source); generated artifacts
# always go into the KB data folder
SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_MODEL = "jinaai/jina-embeddings-v2-base-zh"
MODEL_CANDIDATES = [
    # (model, size, note) — sizes from the fastembed registry, shown during init
    (DEFAULT_MODEL, "~0.64GB", "中英混合, 8K 上下文"),
    ("Qwen/Qwen3-Embedding-0.6B-Q", "~1.1GB", "多语言最强, 32K 上下文"),
    ("BAAI/bge-small-zh-v1.5", "~0.09GB", "最小, 仅中文, 512 上下文"),
]

KB_NAME_RE_RULE = "lowercase kebab-case: a-z, 0-9, '-', 1-32 chars, must start with a letter/digit"


def resolve_kb_dir(cli_value: str | None) -> Path:
    """KB data folder: --kb-folder > default ~/.kb."""
    kb_path = Path(cli_value).resolve() if cli_value else Path.home() / ".kb"
    kb_path.mkdir(parents=True, exist_ok=True)
    return kb_path


KB_DIR = ""  # assigned in main() (after argparse)
CONFIG_FILE = KBS_DIR = MODEL_DIR = None  # ditto, derived from KB_DIR

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def venv_py() -> Path:
    venv = KB_DIR / ".venv"
    return venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"


def step_config(args) -> dict:
    """Generate/complete the global kb_config.json (model only; per-KB fields live elsewhere)."""
    if CONFIG_FILE.exists():
        cfg = json.load(open(CONFIG_FILE, encoding="utf-8"))
    else:
        cfg = {"model": DEFAULT_MODEL}
        json.dump(cfg, open(CONFIG_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"[setup] generated {CONFIG_FILE}")

    if args.model:
        cfg["model"] = args.model

    json.dump(cfg, open(CONFIG_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[setup] global config OK: model={cfg.get('model')}")
    return cfg


def step_kb_config(name: str, args) -> Path:
    """Create/complete kbs/<name>/kb_config.json. Existing KB: only update vault when --vault given."""
    kb_dir = KBS_DIR / name
    kb_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = kb_dir / "kb_config.json"

    if cfg_path.exists():
        cfg = json.load(open(cfg_path, encoding="utf-8"))
        existing_vault = cfg.get("vault") or ""
        if args.vault and existing_vault and Path(existing_vault).resolve() != Path(args.vault).resolve():
            print(f"[setup] ERROR: KB '{name}' already exists with vault: {existing_vault}")
            print(f"        refuse to re-point it to: {args.vault}")
            print(f"        register it under a different --name to add another knowledge base.")
            sys.exit(2)
        if args.vault:
            cfg["vault"] = args.vault
            json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"[setup] registering existing KB '{name}': vault={cfg.get('vault')}")
        return cfg_path

    cfg = {"name": name, "vault": ""}
    if args.vault:
        cfg["vault"] = args.vault
    if not cfg["vault"]:
        print(f"[setup] vault not set for KB '{name}'. Rerun with: kb_setup.py --name {name} --vault <dir>")
        sys.exit(2)
    json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[setup] created {cfg_path}")
    return cfg_path


def step_model_choice(cfg: dict, decided: bool = False) -> None:
    """Model choice (skipped when --model was given or the config already decided; non-interactive never prompts)."""
    if decided:
        print(f"[setup] model = {cfg.get('model')} (--model given)")
        return
    if not sys.stdin.isatty():
        return
    if cfg.get("model") and cfg["model"] != DEFAULT_MODEL:
        return  # already decided
    print("\n[setup] select embedding model (Enter for default):")
    for i, (m, size, note) in enumerate(MODEL_CANDIDATES, 1):
        tag = " (recommended)" if m == DEFAULT_MODEL else ""
        print(f"  {i}. {m}  {size}  {note}{tag}")
    # read with a timeout: a lying isatty() (background runner, IDE console) must not hang forever
    result: list[str] = []

    def _read():
        try:
            result.append(input("  choice [1]: ").strip())
        except EOFError:
            pass

    reader = threading.Thread(target=_read, daemon=True)
    reader.start()
    reader.join(timeout=30)
    choice = result[0] if result else ""
    if choice and choice.isdigit() and 1 <= int(choice) <= len(MODEL_CANDIDATES):
        cfg["model"] = MODEL_CANDIDATES[int(choice) - 1][0]
        json.dump(cfg, open(CONFIG_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[setup] model = {cfg.get('model')}")


def step_venv() -> None:
    """Create venv + install dependencies (skipped when present)."""
    if venv_py().exists():
        print("[setup] venv exists (.venv), skip")
        return
    print("[setup] creating venv ...")
    subprocess.check_call([sys.executable, "-m", "venv", str(KB_DIR / ".venv")])
    # pip installs dependencies (first network action); flask serves the kb_test.py test dialog
    env = dict(os.environ)
    subprocess.check_call([
        str(venv_py()), "-m", "pip", "install", "--quiet", "fastembed", "numpy", "flask",
    ], env=env)
    print("[setup] venv ready (fastembed + numpy + flask installed)")


def step_model_download(cfg: dict) -> None:
    """Pre-fetch the chosen model into model/ (skipped when the folder has content)."""
    has_model = MODEL_DIR.exists() and any(MODEL_DIR.iterdir())
    if has_model:
        print(f"[setup] model cache exists ({MODEL_DIR.name}/), skip download")
        return
    print(f"[setup] downloading model {cfg.get('model')} (via proxy, ~{dict((m, s) for m, s, _ in MODEL_CANDIDATES).get(cfg.get('model'), '1GB')}) ...")
    code = (
        "from fastembed import TextEmbedding;"
        f"TextEmbedding({cfg.get('model')!r}, cache_dir=r'{MODEL_DIR}');"
        "print('model cached')"
    )
    subprocess.check_call([str(venv_py()), "-c", code])
    print("[setup] model ready")


def step_index(name: str) -> None:
    """Index this KB's vault (skipped when its index already exists; incremental updates are automatic)."""
    state = KBS_DIR / name / "index" / "state.json"
    if state.exists():
        print(f"[setup] KB '{name}' index exists, skip rebuild (incremental updates are automatic)")
        return
    print(f"[setup] building index for KB '{name}' (CPU-bound, may take tens of minutes for large vaults) ...")
    subprocess.check_call([
        str(venv_py()), "-X", "utf8", str(SCRIPT_DIR / "kb_search.py"), "rebuild", "--kbs", name,
    ])
    print(f"[setup] index ready for KB '{name}'")


def main() -> None:
    global KB_DIR, CONFIG_FILE, KBS_DIR, MODEL_DIR
    ap = argparse.ArgumentParser(description="kb data folder initialization (config / venv / model / per-KB index)")
    ap.add_argument("--kb-folder", help="KB data directory (default: ~/.kb)")
    ap.add_argument("--name", default="default", help="knowledge-base name, lowercase kebab-case (default: default)")
    ap.add_argument("--vault", help="knowledge-base root directory (written to the KB's kb_config.json)")
    ap.add_argument("--model", help="embedding model name (written to the global kb_config.json)")
    args = ap.parse_args()

    if not (__import__("re").match(r"^[a-z0-9][a-z0-9-]{0,31}$", args.name)):
        print(f"[setup] ERROR: invalid KB name '{args.name}' ({KB_NAME_RE_RULE})")
        sys.exit(2)

    KB_DIR = resolve_kb_dir(args.kb_folder)
    CONFIG_FILE = KB_DIR / "kb_config.json"
    KBS_DIR = KB_DIR / "kbs"
    MODEL_DIR = KB_DIR / "model"
    print(f"[setup] KB dir = {KB_DIR}")

    # legacy single-KB layout (vault in the global config + ~/.kb/index) is migrated
    # to kbs/default by this shared helper before anything else touches the config
    sys.path.insert(0, str(SCRIPT_DIR))
    import kb_search
    kb_search.migrate_legacy()

    cfg = step_config(args)
    step_kb_config(args.name, args)
    step_model_choice(cfg, decided=bool(args.model))
    step_venv()
    step_model_download(cfg)
    step_index(args.name)

    print("\n[setup] all done. usage:")
    py = str(venv_py())
    print(f'  "{py}" -X utf8 "{SCRIPT_DIR / "kb_search.py"}" query "<question>" --k 8')
    print(f'  "{py}" -X utf8 "{SCRIPT_DIR / "kb_search.py"}" query "<question>" --kbs {args.name}')
    print(f'  "{py}" -X utf8 "{SCRIPT_DIR / "kb_test.py"}"   (open http://127.0.0.1:5000 in a browser to test the index)')
    sources = os.environ.get("kb_vaults", "").strip()
    if args.name not in sources.split():
        print(f'[setup] hint: add "{args.name}" to the kb_vaults env var (.env.json) to make this skill copy search it by default')


if __name__ == "__main__":
    main()
