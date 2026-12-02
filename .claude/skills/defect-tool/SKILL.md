---
name: defect-tool
description: Unified entry for defect work — query Bosch ALM 24 defects via curl (login session, list assigned-to-me, read one defect with description and all dev-comments), download a defect into the vault (note folder + md with all images as wiki-embeds), look up an existing defect note by exact defect number under $DEFECT_FOLDER, and — only on explicit user authorization — reply to a defect / change its status or owner (Operation 4). Also owns the note template and incremental sync-update rules. Use when the user asks for open defects, a specific defect, to download/sync a defect, to create/find a defect note, or to reply/close a defect on ALM. Content/topic/fuzzy search over defect notes is NOT this skill — use the kb-search skill (scope defects).
---

# Defect Tool

The unified defect entry point. Four operations, each independent:

1. **Query** — read defects from Bosch ALM (OpenText ALM 24) via curl with a session cookie.
2. **Download** — fetch a defect with full HTML content into a vault note folder + md, with all images.
3. **Note** — look up an existing defect note by exact defect number (template + incremental sync rules).
4. **Reply / Update** — ALM write (append comment, change status/owner); only on explicit user authorization.

## Env Vars

All required (read from environment variables); if any is missing, stop and ask the user:

| Var | Meaning |
|---|---|
| `ALM_BASE_URL` | e.g. `https://otalm24.de.bosch.com/qcbin` |
| `ALM_CLIENT_ID` | OAuth2 API key (`apikey-...`) |
| `ALM_CLIENT_SECRET` | matching secret |
| `ALM_DOMAIN` | ALM domain |
| `ALM_PROJECT` | project name |
| `ALM_USER` | current user's ALM account, for "assigned to me" queries |
| `DEFECT_FOLDER` | vault defect folder |

Never guess a path or URL.

## Hard Constraints (ALM access mechanics)

1. curl always needs `-g`: query strings contain `{...}` braces.
2. URL spaces must be `%20`; literal spaces fail.
3. No `--insecure`: local curl uses Windows schannel and trusts the Bosch internal CA. Do not use Python requests (missing Bosch CA).
4. Comments live in the `dev-comments` field; there is no `/comments` endpoint (404). `dev-comments` is HTML.
5. The title field is `name` (`summary` is usually empty).
6. Parse JSON with Python (no jq on this machine). Always prefix Python commands with `PYTHONIOENCODING=utf-8` (cp1252 console). Python is local parsing only, no network. Python accesses `/tmp` via its real path `%TEMP%`.
7. Cookie file: `/tmp/alm_cookies.txt` (Git Bash `/tmp` = TEMP).

## Operation 1: Query (ALM read)

### Login

```bash
curl -sS --max-time 30 -c /tmp/alm_cookies.txt -o /dev/null -w "login: %{http_code}\n" \
  -X POST "$ALM_BASE_URL/rest/oauth2/login" \
  -H "Content-Type: application/json" \
  -d "{\"clientId\":\"$ALM_CLIENT_ID\",\"secret\":\"$ALM_CLIENT_SECRET\"}"
```

Continue only on `login: 200`; 401 = bad credentials, confirm the API key with the user.

### List query

Defects assigned to the current user, not closed:

```bash
curl -sS -g --max-time 60 -b /tmp/alm_cookies.txt \
  "$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects?query={owner[$ALM_USER];status[Not%20Closed]}&page-size=50" \
  -H "Accept: application/json" -o /tmp/alm_my_defects.json
```

Output a table of ID, status, priority, title.

### Single defect

```bash
curl -sS -g --max-time 60 -b /tmp/alm_cookies.txt \
  "$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<ID>" \
  -H "Accept: application/json" -o /tmp/alm_defect.json
```

Output title (`name`), readable-text version of `description` (HTML to text, structure kept; include `detected-by`, `owner`, `status`, `priority`, `creation-time`), and all comments parsed from `dev-comments` HTML. Each comment has the fixed pattern `<b>Name <ID>, date:</b> body` (OTALM 24 uses `<strong>Name, date:</strong>` — support both); split on it and list author/date/body in order, restoring HTML entities.

### Parsing

Values sit in `Fields[]` as `Name`/`values[0].value` pairs. `customfield_*`-style noise: skip fields not needed for the report.

### Summary tag semantics (urgency judgment)

When listing defects, interpret these summary (title) tags and rank urgency accordingly, before the raw priority:

- **`GL` prefix** — go-live related, must-be-done. Overrides the priority scale: urgency class GL beats non-GL. A **GL-marked Low ranks above a non-GL High**. These directly affect the sprint go-live if unresolved.
- **BR number in the summary** (e.g. `BR2353 ...`) — the defect was introduced by that BR. Strong causal link only; judge urgency by its priority as usual, no extra boost.
- **`Tech` prefix** — reproduction of an issue found in the production system. Production code has passed testing and usually has a workaround, so these are rarely urgent even when analysis is long-running; judge urgency by priority as usual.

Combined ordering: GL-tagged defects first (any priority), then the rest and Tech defects ordered by priority.

## Operation 2: Download

Fetch a defect from ALM 24 with full HTML content, create the vault note folder + md, and save all images.

### Completeness Rule (mandatory)

"Download defect xxxx" means the **full pipeline in one invocation**: fetch defect → create folder + note md → extract and download all images → embed them in the md. Stopping after the md without images does not count as done. If any step fails, report the failure explicitly rather than declaring the task done.

### Read-only red line

This operation is strictly read-only against ALM: never PUT/POST any defect data back. ALM writes exist only in Operation 4 (Reply / Update) and require explicit user authorization.

### Steps

#### 1. Login and fetch the defect

Login as above, then:

```bash
curl -sS -g --max-time 60 -b /tmp/alm_cookies.txt \
  "$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<ID>" \
  -H "Accept: application/json" -o /tmp/alm_defect.json -w "get: %{http_code}\n"
```

- **500 "Repository of project ... doesn't exist or is not accessible"** = server-side outage (fields/domains endpoints may still answer). Retry once after a fresh login; if it persists, report it and stop — do not fabricate content.
- Parse with Python: values sit in `Fields[]` as `Name`/`values[0].value`. Needed fields: `id`, `name` (title), `description` (HTML), `dev-comments` (HTML), `status`, `priority`, `owner`, `detected-by`, `creation-time`.

#### 2. Create the note folder and md

1. Sanitize `name` into a filename: remove `\ / : * ? " < > |`, trim ends, keep internal spaces, apostrophes, underscores, hyphens. Number stays as-is (letter suffixes allowed); keep the rest of the title verbatim (no translation, no case changes, underscores/colons preserved).
2. Find before create: Glob `$DEFECT_FOLDER` (including `_Closed/`) for `Defect <id>*`.
   - Existing folder → reuse it (cache hit), never overwrite the md; skip to image sync.
   - Missing → create `<DEFECT_FOLDER>/Defect <id> <title>/` and write the same-named md inside:

````markdown
<YYYY-MM-DD HH:mm>
```
title: <sanitized title, identical to the folder name>
defect_id: "<id>"
System:
Warehouse:
Data:
Assigned: <owner>
Status: <status>
Priority: <priority>
Target sprint:
```
```log
<YYYY-MM-DD HH:mm> : Defect downloaded from ALM by <user>.
```
---
# Issue

<description rendered to readable text, verbatim in original language>

---
# Comments

<d: author — body, chronological; blank-line separated>
````

- First line = creation timestamp (Bash `date +"%F %R"`); metadata in a triple-backtick block (not YAML frontmatter), `defect_id` double-quoted; fill known fields from ALM data, leave the rest blank.
- HTML → text: strip tags, restore entities, keep line structure (`<br>`/`<p>` → newlines); never translate.
- Each comment: split `dev-comments` HTML on the comment-header pattern; OTALM 24 uses `<strong>Name, date:</strong>` (older exports use `<b>Name <ID>, date:</b>`) — support both; render as `Name, date — body`.
- Log lines follow `YYYY-MM-DD HH:mm Author : body`; replies and work logs go into the log block only.

#### 3. Download images and embed

1. Collect every `<img src="...">` from **both** `description` and `dev-comments` HTML.
2. Image srcs are `file://[IMAGE_BASE_PATH_PLACEHOLDER]<RichContentImage_...>` placeholders, not real URLs — the binaries are ALM **attachments**. For each image name: download from `$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<id>/attachments/<image-name>` with `curl -sS -g -b /tmp/alm_cookies.txt` and **no `Accept: application/octet-stream` header** (with that header the server answers 500; without it, 200 image binary). Downloading by attachment **id** also fails (500) — always use the file name.
3. Naming: `Defect<id>-<RichContentImage-name>` + `.png` (e.g. `Defect7207-RichContentImage_684741291_1.PNG.png`); dedupe identical srcs (one file, embed twice).
4. **Save into the defect's own note folder** (same directory as the md). In the md replace each `<img>` position with an Obsidian wiki-embed `![[Defect<id>-RichContentImage_xxx.png]]` (works inside table cells too).
5. Never embed images as external URLs — ALM content requires the session; the vault copy is the only durable reference. Non-image response → keep a `[image not downloadable: <name>]` placeholder, log it, and continue.

#### 4. Log semantics

The `log` block records the **defect's handling history** — when it was downloaded, who analyzed it, when/who fixed it — NOT the mechanical steps of note creation. Do not log image downloads, embedding counts, or other tooling details. On creation write a single `<now> : Defect downloaded from ALM by <user>.` line; later milestones (analysis, fix, assignment) get their own lines as they happen. Return a summary: note path, image count, any placeholders left.

### Edge Cases

- Images inside `<td>` cells: keep the embed at the cell's position in the rendered table/text.
- `dev-comments` with no comments → omit the `# Comments` section content (keep the heading empty).
- ALM dates (`dd.MM.yyyy` or `yyyy-MM-dd`) pass through verbatim in comment headers; never normalize inside the Issue/Comments body.
- Sensitive customer data stays in the vault/workfolder; never send it to external services.

## Operation 3: Note (lookup/template/sync)

### Lookup vs Search (mandatory routing)

- **Exact lookup by defect number** (find-before-create, cache hit): a plain Glob on `$DEFECT_FOLDER` (including `_Closed/`) for `Defect <number>*` — not a search. Return the note's path and content.
- **Any content/topic/fuzzy search over defect notes** ("有没有处理过类似 dump 的 defect", historical similar cases): NOT this operation — use the `kb-search` skill (vector search, `--scope defects`), which indexes `$DEFECT_FOLDER` as part of its vault. Do not reimplement searching with Grep/Glob sweeps.

### Path Rules

Target folder: `$DEFECT_FOLDER`. **One defect = one folder** — the note md and its image attachments live in the same folder (vault convention; the old global `_attachments/` folder is deprecated):

```
$DEFECT_FOLDER/Defect xxxx Title/Defect xxxx Title.md
```

A same-name/same-number file or folder exists → inform and stop; never overwrite.

### Sync Incremental Update Rules

When a caller (main session) compares a defect's latest data (with all dev-comments) against this note, apply the following — defined here, the caller only passes the data in:

1. **Read old**: Read the full note (log block + Issue/Analysis/Root cause/Solution); missing note = new entry.
2. **Match**: compare recorded replies against incoming comments by author + date; normalize ALM date formats to YYYY-MM-DD when comparing; when in doubt, treat as new and note it in the log.
3. **Append**: add new replies at the end of the log block, `YYYY-MM-DD HH:mm Author : body` (normalized time, body compressed to one line in its original language). Never modify existing log lines, body sections, or metadata.
4. **Status**: update metadata fields (Target sprint/Assigned etc.) only on explicit new values; otherwise leave untouched.
5. **Open decision** (any one = open): (a) note missing; (b) new replies found; (c) the `<ID>` in the last reply's signature is not `$ALM_USER`.
6. **fileAction**: created / updated / unchanged (no write when unchanged).
7. Only this entry's note file may be written; never write ALM/SAP.

## Operation 4: Reply / Update (ALM write — explicit user authorization required)

Append a reply comment to a defect and/or change its fields (`status`, `owner`, …). **Default is no write**: only execute when the user explicitly instructs it (e.g. "回复 7xxx 并置 Fixed"), and label the task 「已授权可执行」.

### Mechanics (verified on OTALM 24)

1. **Login** as in Operation 1. All write requests must carry the header `X-XSRF-TOKEN: <value of the XSRF-TOKEN cookie>` — take the value from `/tmp/alm_cookies.txt` after login. Header name must have the `X-` prefix: plain `XSRF-TOKEN` header → 401.
2. **dev-comments is whole-field replace semantics**: before any PUT, **GET the defect fresh** and keep its `dev-comments` HTML verbatim, appending the new comment block before `</body></html>`. Never PUT only the new comment — that overwrites and loses all history.
3. **PUT body** (one PUT can change several fields):

```json
{"Fields": [
  {"Name": "dev-comments", "values": [{"value": "<merged HTML>"}]},
  {"Name": "status", "values": [{"value": "Fixed"}]},
  {"Name": "owner", "values": [{"value": "<user>"}]}
]}
```

```bash
XSRF=$(grep XSRF-TOKEN /tmp/alm_cookies.txt | awk '{print $NF}')
curl -sS --max-time 60 -b /tmp/alm_cookies.txt \
  -X PUT "$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<ID>" \
  -H "Content-Type: application/json" -H "Accept: application/json" \
  -H "X-XSRF-TOKEN: $XSRF" \
  --data-binary @/tmp/alm_put.json -w "put: %{http_code}\n"
```

4. **Verify**: on 200, check the response body — `status`/`owner` updated and old + new comments all present in `dev-comments`.
5. **On failure**: report the error and stop; no destructive retries.

### Comment format (mandatory — matches what the ALM UI produces)

Every appended comment **must start with the separator line**, then the author header, then the body. Without the separator the new comment visually merges with the previous one in the ALM UI (verified defect 7216, 2026-11-24).

One-line body (inline after the header):

```html
<div align="left" style="min-height:10pt">
<span dir="ltr" style="font-size:8pt"><strong>________________________________________</strong></span><span dir="ltr" style="font-size:8pt"><br /></span><span dir="ltr" style="font-size:8pt;font-family:'arial';color:#271782"><strong><user>, <MM/DD/YYYY>:</strong></span><span dir="ltr" style="font-size:8pt">&nbsp;<body text, one line></span>
</div>
```

Multi-paragraph body: leave `&nbsp;` empty after the header and put each paragraph in its own

```html
<p><span dir="ltr" style="font-size:8pt">paragraph</span></p>
```

following the header `<div>`. Format details: separator is 40 underscores inside `<strong>`; author color `#271782`; 8pt arial; date format `MM/DD/YYYY`.

### Post-write sync (vault)

After a successful PUT, update the defect's vault note (Operation 3 rules): metadata (`Status:`/`Assigned:` etc. only on changed values) and append one log line `YYYY-MM-DD HH:mm <user> : Replied in ALM and set status to <status>: <compressed comment body>` (mention owner change when it happened).

### Scope of writes (red lines)

- Only PUT a single defect object; only the fields `dev-comments`, `status`, `owner` (plus other single defect fields when the user names them). No deletes, no batch writes, no writes to other ALM entity types.

## Scope / Red Lines

- Query/Download/Note are read-only against ALM: GET requests and the POST login only. ALM writes are allowed **only** through Operation 4 and only on explicit user authorization.
- No SAP operations; never call MCP within this skill's flow.
