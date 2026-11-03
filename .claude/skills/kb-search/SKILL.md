---
name: kb-search
description: Semantic search and QA over local multi-KB vector indexes (data in ~/.kb, one shared embedding model + venv, per-KB configs and indexes; corpus never leaves the machine). Runs the skill's scripts/kb_search.py CLI (auto incremental update, multi-KB hits merged by score and labeled with source KB; flags --kbs/--scope/--json/--files). Falls back to Grep/Glob keyword search, then web search. Full initialization via scripts/kb_setup.py (venv, model download, indexing) when ~/.kb is missing or incomplete. Which KBs this skill copy searches is set via the env vars kb_vaults (KB names) and kb_min_score (threshold, default 0.2), configured in .env.json. Use when the user asks knowledge questions (concepts, processes, configuration, why), looks for historical similar BR/Defect cases, needs cross-KB fuzzy search, or asks to set up local KB retrieval. Exact strings (table names, br_id, error numbers, T-codes) are faster via Grep directly.
---

# kb-search — Local Multi-KB Semantic Search and QA

Pipeline: vector search via the kb-search CLI (all selected KBs, hits merged and ranked by score) → Grep/Glob exact-match fallback → web search, degrading stepwise.

All scripts ship in this skill's `scripts/` subfolder (`kb_setup.py` / `kb_search.py` / `kb_test.py`; scripts live only there). Data lives in the **KB data folder, default `~/.kb`** (i.e. `%USERPROFILE%\.kb`, no environment variables needed) — shared by multiple AI tools of the same user:

- **Global shared**: `~/.kb/kb_config.json` (model + perf + output params), `~/.kb/model/` (embedding model, one copy for all KBs), `~/.kb/.venv/`.
- **Per KB**: `~/.kb/kbs/<name>/` (`kb_config.json`: vault + chunking/exclude_dirs/scope_aliases; `index/`: that KB's vector index).

**Which KBs this skill copy searches**: the env vars `kb_vaults` (space-separated KB names, e.g. `work-notes sap-docs`; configured as a JSON array in `.env.json`, injected by the launcher) and `kb_min_score` (similarity threshold, default `0.2`) — different AI tools on one machine can each pick their own shared+exclusive mix; the CLI reads them on startup, `--kbs` overrides ad hoc. KB names are lowercase kebab-case. **The scripts contain no vault/model-specific content** — switch models in the global config, tune chunking in the KB's config (chunk/model changes trigger an automatic full rebuild of that KB on the next query); skill copies distributed to other tools need no update. Installation, migration, troubleshooting, and all tunable fields: see `README.md` in the same folder.

## Precheck

1. KB data folder ready: `~/.kb/kb_config.json` exists (global, holds the model).
2. Each selected KB ready: `~/.kb/kbs/<name>/kb_config.json` exists with non-empty `vault`; `~/.kb/kbs/<name>/index/state.json` exists; venv at `~/.kb/.venv/`.
3. **If any check fails → go to Initialization**.

## Initialization

Two entry points:
- **Automatic**: precheck fails (`~/.kb` missing or selected KBs incomplete);
- **Explicit**: user argument `initial` / `初始化` enters unconditionally (even when KBs are ready — the user wants to create/register a new KB).

All initialization info **must be collected in a single AskUserQuestion call**; every item must be answered by the user — never substitute defaults on your own.

Prep before asking (not asked):
- If `~/.kb/kbs/` already has KBs, put their names into the KB-name question's option descriptions for reference.

One AskUserQuestion with all questions (max 4, exactly enough):
1. **Vault path**: the directory to index. AskUserQuestion has no free-text input; the actual path must be given by the user in their answer (options only hold guides like "enter full path manually"). Must come from the user; never substitute the current directory.
2. **KB name**: must be answered by the user (lowercase kebab-case; uppercase/spaces convert to lowercase hyphens, e.g. "Work Notes" → `work-notes`; free input allowed). **Never steer the user toward `default`** — use `default` only if the user explicitly types it.
3. **Model choice** (globally shared; skip if a deployment exists and the global config already fixes the model): present three candidates with sizes, recommend jina:
   | Candidate | Size | Notes |
   |---|---|---|
   | `jinaai/jina-embeddings-v2-base-zh` (recommended) | ~0.64GB | mixed Chinese/English, 8K context |
   | `Qwen/Qwen3-Embedding-0.6B-Q` | ~1.1GB | strongest multilingual, 32K context |
   | `BAAI/bge-small-zh-v1.5` | ~0.09GB | smallest, Chinese only, 512 context |
4. **Cost confirmation + min_score threshold** (state in an option description; execute only after user confirms): create venv + install deps, download the chosen model (size per table above, via `$https_proxy`, first time only, shared by all KBs), full-vault indexing (can take tens of minutes). In the same question, also have the user confirm or adjust the **min_score threshold** (default `0.2`): query hits scoring below it are filtered out; corpora of casual short notes score lower overall, so a lower value (e.g. `0.15`) is safer there. The user's answer is the final value — tell the user to update `kb_min_score` in `.env.json`.

After all answers are in, if the vault path is still missing (user only picked a guide option without typing a path), ask one follow-up for the missing item only — never substitute a default.

**Verify the vault before executing**: `ls` the directory, count files, give a time estimate.
Analyze the vault's folders and file types — md files are best, then txt and other text or source files. **If it contains images/videos or dot-hidden folders**, ask the user whether to vectorize them too.
**Intranet downloads need a proxy**: check `$http_proxy` / `$https_proxy`.

**Mandatory parameter verification before execution**: cross-check every `kb_setup.py` parameter against the user's actual answers — `--name` must come from the user's answer to the KB-name question (converted to kebab-case per the rule above), `--vault` from the user-provided path, `--model` from the user's model choice. **If any parameter does not match the user's answer, do not execute.**

5. **Execute** (after user confirmation):
   ```bash
   python "<skill dir>/scripts/kb_setup.py" --name <kb-name> --vault "<vault dir>" --model "<chosen model>"
   # To place the KB data folder elsewhere add: --kb-folder <dir>
   ```
   Run with run_in_background; report progress while running; existing model download is skipped; completed steps are skipped.
6. **Wrap-up**: no environment variables to configure; run one smoke query (e.g. `query "test" --k 1 --files`).
7. Migration scenario (`~/.kb` already carries `model/` or `kbs/`): run the same command; missing steps are filled in automatically.

## Invocation

Always use the KB venv python full path + `-X utf8` (a Windows console with cp1252 crashes on Chinese output; the scripts already guard against this, this is double insurance); scripts come from this skill's `scripts/` folder (resolve against this skill's base directory):

```bash
PYTHONIOENCODING=utf-8 "$HOME/.kb/.venv/Scripts/python.exe" -X utf8 "<skill dir>/scripts/kb_search.py" query "<query text>" --k 8
```

- Pass the query as argv directly (never via stdin/temp files; quote paths containing spaces)
- Incremental update is automatic: before every query the script scans each selected KB for changes and re-embeds them (seconds per KB); no manual rebuild
- Optional flags: `--k N` (hits, default 8), `--min-score F` (similarity threshold; default `0.2`, configurable via the `kb_min_score` env var in `.env.json`, CLI flag takes precedence), `--files` (list hit files only), `--json` (machine-readable), `--kbs NAME[,NAME…]` (ad-hoc KB override), `--no-update` (skip incremental update), `--scope` (filter: `kb:slug` filters within that one KB, bare `slug` matches across all selected KBs and unions the hits; a wrong value errors out and lists all available `name:slug` values; short aliases are configured in the KB config's `scope_aliases`)
- Scope names derive automatically from each KB vault's top-level subdirectories (strip the `N.` numeric prefix, lowercase, hyphenate)
- Query Chinese questions with the Chinese sentence as-is (the model is cross-lingual); if needed add one English keyword query to improve recall
- Visual index-quality testing: `"$HOME/.kb/.venv/Scripts/python.exe" -X utf8 "<skill dir>/scripts/kb_test.py"` (Flask dialog, http://127.0.0.1:5000)

## Using results

- Output format: `[n] score | kb | relative path | heading chain | br_id/page_id etc. metadata` + chunk content preview (~1200 chars); `kb` is the source KB name — **answers must state which KB each hit came from**
- **Chunks are locators only**: before answering, Read the hit source file to verify the full text; never conclude from chunk content alone — a high score alone is not a hit
- Docupedia hits: note page_id/version; chunks with `type=log` come from the note's synced history log block
- Output budget is 12KB; beyond that list paths only — use Read on those files to fill in

## Fallback chain

1. **kb-search CLI vector search** — one command covers all selected KBs;
2. **Low-score re-query with `--min-score 0`** — before leaving the CLI level, re-query once with `--min-score 0` when any of these holds: NO HIT, notably few hits (e.g. <3), or scores broadly low (most hits below the threshold). Judge the re-query results by content relevance (score alone is not decisive); keep only substantively matching hits. If relevance is still insufficient, continue to the next level;
3. **Grep/Glob exact fallback** — when the CLI misses (even after the `--min-score 0` re-query / hits do not substantively match the question), keyword-search the relevant KB vaults with Chinese/English synonym sets (e.g. 收货/Goods Receipt/GR, 补货/Replenishment, 盘点/Physical Inventory). If relevance is still insufficient, degrade honestly — rather degrade than force a fit;
4. **Web search** — only when both local levels miss.

## Answer conventions

- Answer in the language of the user's question.
- Base answers on document content; state which document (and which KB) each piece of information comes from; documents carry version numbers/page dates in their headers — note them when the answer may be version-dependent.
- When documents conflict, list the conflict and give a tendency judgment.
- Explicitly say "not covered by the knowledge base" for parts the documents do not cover; never fabricate; mark reasonable inferences from documents as inference.
- For SAP technical object names (tables/fields/classes/FMs), cite only names that explicitly appear in the documents; never guess.
- Open the answer with one source line: `kb-search (~/.kb multi-KB vector search: work-notes, sap-docs)` (list the actual selected KBs) or `web search (local KBs missed)`.

### Web search layer

- WebSearch first; use WebFetch to open and verify result pages when needed.
- Prefer authoritative sources (help.sap.com, SAP Community, other official material); cross-verify across multiple sources; never conclude from a single result.
- End with a "Sources:" list of the URLs actually used; state honestly when no reliable answer is found.

## Audience: SAP expert consultant

Answers must include technical detail — name tables, programs, classes, methods, views, transaction codes.

## Data boundary

- 100% local computation (fastembed/onnxruntime CPU); the corpus never leaves the machine
- The only network action ever: the first-time model download (public weights, via `$https_proxy`); offline afterwards
- Model cache is fixed at `~/.kb/model/` (size by chosen model: jina ~0.64GB / qwen ~1.1GB / bge-small-zh ~0.09GB; one global copy shared by all KBs) — the scripts set cache_dir explicitly; never rely on fastembed's default `%TEMP%\fastembed_cache` (gets deleted by Storage Sense/disk cleanup)
