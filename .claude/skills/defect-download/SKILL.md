---
name: defect-download
description: Full pipeline for "download defect xxxx / sync defect xxxx" — fetch the defect from Bosch ALM 24 (description + all dev-comments), create the note folder `Defect <id> <title>/` under $DEFECT_FOLDER with a same-named md inside, and download every image referenced in the HTML into the defect's own note folder (one defect = one folder, note + images co-located; the global `_attachments/` folder is deprecated), embedding them as Obsidian wiki-embeds. Use when the user asks to download a defect or needs the original description/comment content with images.
---

# Defect Download & Note Creation

Fetch a defect from ALM 24 with full HTML content, create the vault note folder + md, and save all images.

## Completeness Rule (mandatory)

"Download defect xxxx" means the **full pipeline in one invocation**: fetch defect → create folder + note md → extract and download all images → embed them in the md. Stopping after the md without images does not count as done. If any step fails, report the failure explicitly rather than declaring the task done.

## Env Vars

`ALM_BASE_URL`, `ALM_CLIENT_ID`, `ALM_CLIENT_SECRET`, `ALM_DOMAIN`, `ALM_PROJECT`, `DEFECT_FOLDER` (vault defect folder). **Images live in the defect's own note folder** (one defect = one folder, note + images co-located per the vault convention) — the old global `<vault root>/_attachments/` folder is deprecated and must NOT be used.

If any var is missing or empty, stop and ask the user — never guess a path or URL.

## Hard Constraints (same mechanics as defect-alm-query)

1. curl always needs `-g` (query strings contain `{...}` braces); URL spaces are `%20`.
2. No `--insecure` and no Python `requests` (Bosch internal CA); curl with Windows schannel only.
3. Cookie file `/tmp/alm_cookies.txt` (Git Bash `/tmp` = `%TEMP%`); Python parsing with `PYTHONIOENCODING=utf-8`, local only.
4. `dev-comments` is HTML inside the `dev-comments` field; the title field is `name`.
5. Read-only pipeline: never PUT/POST anything back to ALM. Comments are appended via defect-alm-query's own flow, never from here.
6. No SAP operations; no other skills called from this skill.

## Steps

### 1. Login and fetch the defect

```bash
curl -sS --max-time 30 -c /tmp/alm_cookies.txt -o /dev/null -w "login: %{http_code}\n" \
  -X POST "$ALM_BASE_URL/rest/oauth2/login" \
  -H "Content-Type: application/json" \
  -d "{\"clientId\":\"$ALM_CLIENT_ID\",\"secret\":\"$ALM_CLIENT_SECRET\"}"
```

Continue only on `login: 200`. Then:

```bash
curl -sS -g --max-time 60 -b /tmp/alm_cookies.txt \
  "$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<ID>" \
  -H "Accept: application/json" -o /tmp/alm_defect.json -w "get: %{http_code}\n"
```

- **500 "Repository of project ... doesn't exist or is not accessible"** = server-side outage (fields/domains endpoints may still answer). Retry once after a fresh login; if it persists, report it and stop — do not fabricate content.
- Parse with Python: values sit in `Fields[]` as `Name`/`values[0].value`. Needed fields: `id`, `name` (title), `description` (HTML), `dev-comments` (HTML), `status`, `priority`, `owner`, `detected-by`, `creation-time`.

### 2. Create the note folder and md

1. Sanitize `name` into a filename: remove `\ / : * ? " < > |`, trim ends, keep internal spaces, apostrophes, underscores, hyphens. Number stays as-is.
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

- First line = creation timestamp (Bash `date +"%F %R"`); metadata in a triple-backtick block, `defect_id` double-quoted.
- HTML → text: strip tags, restore entities, keep line structure (`<br>`/`<p>` → newlines); never translate.
- Each comment: split `dev-comments` HTML on the comment-header pattern; OTALM 24 uses `<strong>Name, date:</strong>` (older exports use `<b>Name <ID>, date:</b>`) — support both; render as `Name, date — body`.

### 3. Download images and embed

1. Collect every `<img src="...">` from **both** `description` and `dev-comments` HTML.
2. Image srcs are `file://[IMAGE_BASE_PATH_PLACEHOLDER]<RichContentImage_...>` placeholders, not real URLs — the binaries are ALM **attachments**. For each image name: download from `$ALM_BASE_URL/rest/domains/$ALM_DOMAIN/projects/$ALM_PROJECT/defects/<id>/attachments/<image-name>` with `curl -sS -g -b /tmp/alm_cookies.txt` and **no `Accept: application/octet-stream` header** (with that header the server answers 500; without it, 200 image binary). Downloading by attachment **id** also fails (500) — always use the file name.
3. Naming: `Defect<id>-<RichContentImage-name>` + `.png` (e.g. `Defect7207-RichContentImage_684741291_1.PNG.png`); dedupe identical srcs (one file, embed twice).
4. **Save into the defect's own note folder** (same directory as the md). In the md replace each `<img>` position with an Obsidian wiki-embed `![[Defect<id>-RichContentImage_xxx.png]]` (works inside table cells too).
5. Never embed images as external URLs — ALM content requires the session; the vault copy is the only durable reference. Non-image response → keep a `[image not downloadable: <name>]` placeholder, log it, and continue.

### 4. Log semantics

The `log` block records the **defect's handling history** — when it was downloaded, who analyzed it, when/who fixed it — NOT the mechanical steps of note creation. Do not log image downloads, embedding counts, or other tooling details. On creation write a single `<now> : Defect downloaded from ALM by <user>.` line; later milestones (analysis, fix, assignment) get their own lines as they happen. Return a summary: note path, image count, any placeholders left.

## Edge Cases

- Images inside `<td>` cells: keep the embed at the cell's position in the rendered table/text.
- `dev-comments` with no comments → omit the `# Comments` section content (keep the heading empty).
- ALM dates (`dd.MM.yyyy` or `yyyy-MM-dd`) pass through verbatim in comment headers; never normalize inside the Issue/Comments body.
- Sensitive customer data stays in the vault/workfolder; never send it to external services.
