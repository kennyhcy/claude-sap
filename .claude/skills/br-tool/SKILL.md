---
name: br-tool
description: Unified entry for BR work — query BR notes by exact BR number under $BR_FOLDER (incl. _Closed/), and the full download/sync pipeline from SharePoint (locate the BR folder, download all documents to workfolder/, convert to md via scripts/docx2md.py, merge only the WB incrementally into the BR note, save other docs as standalone mds). Also owns the note template and incremental sync-update rules. Use when the user asks to look up a BR, download/sync a BR ("download BR xxxx / sync BR xxxx"), or create/update a BR note. Content/topic/fuzzy search over BR notes is NOT this skill — use the kb-search skill (scope br).
---

# BR Tool

The unified BR entry point. Three operations, each independent:

1. **Query** — look up an existing BR note by exact BR number and return its path + content.
2. **Download & Sync** — fetch the BR's documents from SharePoint, convert to md, and merge the WB into the note.
3. **Note** — create/update the BR note (template + incremental sync rules).

## Env Vars

- `BR_FOLDER`: BR note vault folder.
- `SP_BR_SITE`: SharePoint site base URL (e.g. `https://bosch.sharepoint.com/sites/20032140`).
- `SP_BR_FOLDERS`: JSON array of top-level BR folder names under `Shared Documents/`, ordered by search priority (e.g. `["01_OPEN_BRs","05_DONE_BRs","10_CANCELLED_BRs"]`). A BR is looked up in these folders in order; the first folder containing `BXBRSWMS-<number>/` wins.

If a needed var is missing or empty, stop and ask the user to configure it — never guess a path or URL.

## Naming (mandatory)

Folder and md filename always use the short form `BR xxxx Title` (no `BXBRSWMS-` prefix). **Zero-pad the number to 4 digits** to match the SharePoint folder convention (BR 129 → `BR 0129 ...`, BR 42 → `BR 0042 ...`), keeping letter suffixes (e.g. `BR 2224a`); `br_id` in the metadata block uses the same zero-padded value. Jira keys (`BXBRSWMS-412`) are NOT zero-padded — pad only when building SharePoint paths and note names.

## Operation 1: Query (note lookup)

- **Exact lookup by BR number** (find-before-create, cache hit): a plain Glob on `$BR_FOLDER` (including `_Closed/`) for `BR <number>*` — not a search. Return the note's path and content.
- **Any content/topic/fuzzy search over BR notes** ("哪个 BR 做过 QM 配置", "find BRs about replenishment", historical similar cases): NOT this operation — use the `kb-search` skill (vector search, `--scope br`), which indexes `$BR_FOLDER` as part of its vault. Do not reimplement searching with Grep/Glob sweeps.
- Edge cases: a differently named folder with the same number exists → reuse it as cache, never create a duplicate; never overwrite.

## Operation 2: Download & Sync

Download the documents of a BR from the SharePoint BR Management site (folder `BXBRSWMS-<number>/`), convert them to md, and merge the WB incrementally into the BR note.

### Completeness Rule (mandatory)

"Download BR xxxx" means the **full pipeline**: locate → download **all** documents in the BR folder to `workfolder/` → convert each to md → **WB-only incremental merge into the BR note under `$BR_FOLDER`** + companion md files placed next to the note. All steps run in one invocation — never stop after download/conversion: intermediate files in `workfolder/` alone do NOT satisfy the request; the user expects the Obsidian vault (`$BR_FOLDER`) updated. If any step fails, report the failure explicitly and retry or ask, rather than declaring the task done.

### Multi-file Rule (mandatory)

A BR folder on SharePoint usually holds **more than one document** — the WB (Work Book) and optionally an FD (Functional Documentation), test docs, attachments, etc.

- **Download and convert ALL of them** — not just the WB.
- **File-type filter (mandatory, user rule 2026-11-25)**: only download **WB, FD, TD** documents. Other attachments (xlsx, pptx, txt, pdf-only annexes, images, zip, …) are skipped — do not download, do not convert, do not note them (mention them in one log line as "present but not downloaded"). The BR folder may contain only the WB — that is fine; no FD/TD is a normal case, not a failure.
- **Only the WB is merged into the BR note.** The note mirrors the WB structure (Scope/PR/PS map to WB sections); FD and other documents have their own structure and must NOT be folded into the note.
- Every non-WB document is saved as a **standalone md file** in the note's folder (next to the `BR <number> ....md` note), named after the original file, e.g. `BR 1649 FD.md`, `BR 1649 Test Protocol.md`. Prefix with `BR <number>` so vault search stays grouped.
- In the note's log block, append one line per non-WB document: `<now> : Saved SharePoint FD -> <note-folder>/<name>.md (standalone, not merged)`.
- Reference (optional): the note may mention the companion md in its Scope/PR text as a `[Comment]` pointer, but the content itself stays in the standalone file.

### Hard Constraints

- **Incremental, never delete**: content already in the note but absent from the new WB is kept; source differences are marked with `[Comment]` lines or log lines, never silently removed.
- SharePoint requires SSO: bare WebFetch/curl gets 403; use this skill's Edge scripts (`scripts/sp_fetch.ps1` / `sp_download.ps1`).
- Output files go to `workfolder/` (project output directory rule); the vault copies (WB merge + companion mds) go to `$BR_FOLDER`.

### SharePoint Access Mechanism

- Site: `https://bosch.sharepoint.com/sites/20032140`, list page `https://bosch.sharepoint.com/sites/20032140/Shared%20Documents/Forms/AllItems.aspx`.
- A BR lives in exactly one of the top-level BR folders (configured in `$SP_BR_FOLDERS`) — by BR status: open / done / cancelled. Sub-folder per BR: `BXBRSWMS-<number>/`.
- **BR number must be zero-padded to 4 digits** for all SharePoint paths (folder name and file URLs): BR 412 → `BXBRSWMS-0412`, BR 2211 → `BXBRSWMS-2211`.
- Same principle as the sap-note skill's get_sapnote.ps1: the HttpOnly SSO cookie of a dedicated Chromium profile; headless/windowed Edge with a dedicated profile is the only reliable channel.
- Dedicated profile: `%LOCALAPPDATA%\ClaudeSharePointProfile` (first use creates the login state via headless `--dump-dom`; if the page title is "Sign in" instead of the site name, the session expired — open the site in a windowed Edge for the user to log in once, then close it).

### Steps

#### 1. Locate the BR folder and files

1. Verify `BR_FOLDER`, `SP_BR_SITE`, `SP_BR_FOLDERS` are set via Bash.
2. For each folder name in `$SP_BR_FOLDERS` (in order), query the folder REST API with `scripts/sp_fetch.ps1 -Url "..."` (headless Edge --dump-dom):
   `.../_api/web/GetFolderByServerRelativeUrl(%27/sites/20032140/Shared%20Documents/<folder>/BXBRSWMS-0NNN%27)/Files` — and read the file paths from the XML dump (extract `GetFileByServerRelativePath(decodedurl='...')` values; unquote `%20`).
   Stop at the first folder where the sub-folder yields at least one `.docx`. Empty result in one folder is not an error — continue with the next folder (the BR may be done/cancelled and moved).
3. **Collect every document** in the sub-folder (WB + FD + others). The AllItems.aspx list page loads its file list asynchronously — its dumped DOM may contain no filenames at all even when files exist; prefer the REST API variant. Files may come as `.docx`, `.doc`, `.pdf` or `.txt` — accept all four. If the title line contains "Sign in", stop and ask the user to log in first.
   Edge profile conflict: if a windowed Edge is running on the same profile, headless start fails (exit=21); ask the user to close it first.
4. No docx in any configured folder or no sub-folder at all → report as-is and stop; never guess filenames.

#### 2. Download the documents

1. Target directory: `workfolder/` (project root, gitignored). Download **each** document.
2. Download with `scripts/sp_download.ps1 -Url "<download.aspx?SourceUrl=<URL-encoded file path>" -OutFile "workfolder/<name>"`. The script uses windowed Edge to trigger the download (lands in the profile Downloads dir or system Downloads folder, then moves it to OutFile and **closes the Edge window** — no leftover minimized browser). Run serially, one file at a time (the script enforces a global lock — parallel runs share one profile and conflict).
   - **SourceUrl encoding (verified 2026-11-25)**: URL-encode the file path **once** — space → `%20`, not `%2520` (double-encoding makes SharePoint respond "file not found" and the download times out). Use `sp_fetch.ps1`'s REST listing only for discovery; for the download URL build the path with single-encoded `%20` and keep dots/word chars literal (only `-` may stay unencoded; `_` → `%5F` is optional but harmless). Symptom "TIMEOUT: file did not appear in ... Downloads" right after a clean retry = re-check the encoding first.
3. Script behavior (2026-10 field fixes baked in):
   - Accepts `.docx`/`.doc`/`.pdf`/`.txt` — WB files are not always `.docx` (BR2064's WB was an OOXML file with a `.doc` extension).
   - Kills stale profile Edge instances before the run (a stale instance breaks the Preferences edit and swallows the download URL); closes the whole profile Edge tree in a `finally` block (found or timeout); a global lock file enforces serial execution.
   - Preferences edit: PS 5.1 `ConvertFrom-Json` fails on empty-string keys in `dual_engine.shared_cookie_data` — the script renames them to `_blank_` before parsing; writes UTF-8 without BOM. A "prefs edit skipped" warning is non-fatal (both Downloads dirs are monitored), but the download then relies on whatever `default_directory` persisted.
   - Deletes the landed copy after moving, so no `(n).docx` duplicates accumulate.
4. Troubleshooting order: expired profile session (windowed Edge login first) → stale same-name files in Downloads (clean `(n).docx` copies and retry) → insufficient permissions (report to user). Downloads are polled in both `%LOCALAPPDATA%\ClaudeSharePointProfile\Downloads` and `%USERPROFILE%\Downloads`.

#### 3. Convert to md (each document)

Use the skill's converter (python-docx; `pip install python-docx` if missing — use the **system python**, never the kb-search venv):

```bash
python -X utf8 "<skill dir>/scripts/docx2md.py" "workfolder/<name>.docx" "workfolder/<name>.md" "<MEDIA_PREFIX>" "<vault>/_attachments"
```

- `MEDIA_PREFIX`: `<TYPE>` prefixed by BR number, e.g. `BR1649FD`, `BR1649WB` — unique per document, so multiple BRs and docs never collide.
- `<vault>/_attachments`: the **global** `_attachments/` folder under `$BR_FOLDER`'s vault root (e.g. `.../Work Notes/_attachments/`). Extracted media lands there; create it if missing.
- `docx2md.py` preserves true document order (paragraphs and tables interleaved), maps `Heading n` styles to `#` levels, list styles to `- ` bullets, and tables to GFM pipe tables (blank line before the table + `|---|` separator after the header row — both are mandatory for GFM rendering).
- **Media handling (mandatory)**: images are extracted to the attachments folder and become Obsidian wiki-embeds `![[BR1649FD-1.png]]` at their original position (also inside table cells). Same image referenced twice is stored once and embedded twice (rId dedupe). Non-image OLE objects cannot be extracted — they become `[嵌入对象]` placeholders. If no attachments dir is given (legacy mode), images degrade to `[图片]` placeholders — always pass the two extra args in this flow.
- Known trap: a WB stored as `.doc` may actually be an OOXML zip whose `[Content_Types].xml` declares the `wordprocessingml.template.main+xml` content type — python-docx rejects it ("is not a Word file"). Fix by rewriting that string to `wordprocessingml.document.main+xml` in a copy of the zip, then convert.
- PDF/txt files need no docx conversion — the txt is already plain; for pdf, read it with the Read tool and note in the md that it was rendered from pdf.

Read the converted **WB** in full. Fixed WB sections: History / General information / Process requirements (Functional + Quality) / Product specification / Cut-over activities.

#### 4. Merge WB into the BR note; save other docs as companion mds

Glob `$BR_FOLDER` (including `_Closed/`) for `BR <number>*`. The note lives in a per-BR sub-folder `BR <number> <title>/`.

**Non-WB documents**: copy each converted md from `workfolder/` into the note's folder as a standalone file named `BR <number> <TYPE>.md` (TYPE from the original filename, e.g. `FD`). Never merge their content into the note.

**WB merge**: if the note is missing, create the skeleton per the Note operation's template below, then do a full fill (no existing content to protect).

When the note exists, compare the WB md against the note section by section and merge in the direction "WB → note", **append-only**. **Language rule (mandatory): never translate — the WB's original language is authoritative; merged WB content (requirement items, [Comment]s, table/form/FM names) goes into the note verbatim in the original language; do not paraphrase or render it in another language.** WB images become `[图片]`-style markers with a pointer to the workfolder md.

| WB section | Note target | Rule |
|---|---|---|
| History | ```log block | Append one line: `<now> : Synced SharePoint WB (v<version> <date> <author>) -> workfolder/<md path>`; WB version-history highlights go into the same or a following log line |
| General information | `# Scope` | Merge affected warehouses/systems/interfaces/classification into Scope; keep identical existing content, append WB additions with `（per SharePoint WB v<version>）` |
| Process requirements > Functional | `# Product Requirements (PR)` | Append WB-only items/Comments at the end of PR; keep matching content |
| Quality requirements | `# Product Requirements (PR)` | Merge as a subsection (`Quality requirements (from WB):`) at the end of PR |
| Product specification | `# Product Specification (PS)` | Same rule as PR: append WB-only [Prod. Req. n]/[Comment]/Reason; WB screenshot references become `[Comment]` lines pointing to the workfolder md/media |
| Cut-over activities | (no note section) | Substantive content → append as a note under PR or a log hint; empty template → ignore |

**Reverse difference (note has it, WB does not)**: keep untouched and add nearby:

```
[Comment] (sync <YYYY-MM-DD>) Only in the note, not in the latest WB — kept for reference.
```

**Conflict (both sides have it, content differs)**: keep the note's version and append `[Comment] (sync <date>) Differs from WB v<version>: WB says "<WB excerpt>", note kept / to be confirmed.`

After syncing: append a sync record to the log block (time, WB version, difference summary, plus one line per saved companion md), and return a summary (what was added, what was marked, note path, companion md paths, workfolder docx/md paths).

## Operation 3: Note (create/update)

### Language Rule (mandatory)

- **Never translate BR content.** The BR's original language (Jira summary/description/comments, WB docx, SharePoint documents) is the note's language — write PR/PS/Scope etc. in that original language, quoting text verbatim wherever possible.
- Do not paraphrase requirement items ([Cust. Req. n], [Prod. Req. n], [Acpt. Crit. n]) or table/form/FM names; keep original wording, only trim obvious boilerplate (page headers, "All versions on paper are copies only").
- Sections the BR does not provide content for (e.g. Analysis, written during analysis in the main session) may use whatever language the working conversation uses; but any quoted BR source text stays verbatim.

### Path Rules

Folder = `BR xxxx Title`, md file = folder name + `.md`:

```
$BR_FOLDER/BR xxxx Title/BR xxxx Title.md
```

Windows filename sanitizing: remove the forbidden characters `\ / : * ? " < > |` outright (no full-width replacement); trim leading/trailing spaces; keep apostrophes.

### Template

````markdown
<YYYY-MM-DD HH:mm>
```
title: <title>
br_id: <xxxx>
Function Consultant:
Developer:
Effort Estimation:
```
```log
<YYYY-MM-DD HH:mm> : Created.
<YYYY-MM-DD HH:mm> <author> : <reply body, appended in chronological order>
```
---
# Scope

<Condensed rewrite of the description; left empty at creation, filled during analysis (main session).>

---
# Product Requirements (PR)

<PR items from the description: [Cust. Req. n] + optional [Comment]; left empty at creation, filled during analysis (main session).>

---
# Analysis

<Analysis process and evidence; filled during analysis (main session), empty at creation.>

---
# Product Specification (PS)

<Final solution: [Prod. Req. n] items, English wording; filled during analysis (main session), empty at creation.>
````

Rules: first line is the creation timestamp; the metadata and log blocks use triple-backtick fences; log lines follow `YYYY-MM-DD HH:mm Author : body` (no author on the Created line); sections are separated by `---` in the fixed order above. Replies and work logs go into the log block only, never into the four sections.

### Steps

1. Verify `BR_FOLDER` is set via Bash; if not, error out — never guess a path.
2. Parse br_id and title; sanitize the title into a valid folder name.
3. Find before create: Glob `$BR_FOLDER` for `BR <number>*`.
   - Existing → return its path without overwriting (cache hit).
   - Missing → `mkdir -p "$BR_FOLDER/<folder>"`, write the md with the Write tool.
4. Return the note's absolute path.

### Sync Incremental Update Rules

When a caller (main session) compares a BR's latest data (with all comments) against this note, apply the following — defined here, the caller only passes the data in:

1. **Read old**: Read the full note (log block + body sections); missing note = new entry.
2. **Match**: compare recorded replies against incoming comments by author + date; unmatched ones are new. Compare raw date strings; when in doubt, treat as new and note it in the log.
3. **Append**: add new replies at the end of the log block, `YYYY-MM-DD HH:mm Author : body` (original time, body compressed to one line in its original language). Never modify existing log lines, body sections, or metadata.
4. **Status**: update a status-like metadata field if present; do not add one if absent.
5. **Open decision** (any one = open): (a) note missing; (b) new replies found; (c) last reply's author is not the current user (match against `$JIRA_USERNAME`; if authorship is unclear, treat as open and note it).
6. **fileAction**: created / updated / unchanged (no write when unchanged).
7. Only this entry's note file may be written; never write Jira/SAP.

## Scope / Red Lines

- This skill only queries/downloads/converts/syncs/creates notes; it does not analyze content (analysis happens in the main session) and never writes back to Jira/SharePoint.
- No SAP operations; never call MCP within its flow.
- If the docx contains sensitive customer data, keep it in `workfolder/` (gitignored); never send it out.
