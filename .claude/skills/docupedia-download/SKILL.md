---
name: docupedia-download
description: Download Bosch intranet Docupedia (Confluence) pages and save them as md knowledge-base files under $DOCUPEDIA_FOLDER. MUST ask the user before every invocation whether to download images (slow — attachment lookups + image downloads add minutes of rate-limit spacing); default is text-only with [Picture Download Fail] markers, images only after explicit confirmation (then extracted to the vault's global _attachments/ as Docupedia<pageId>-<n>.<ext> wiki-embeds). Bare WebFetch/curl gets 401 — must call the Confluence REST API with Bearer $JIRA_TOKEN (the Jira PAT is valid on the Docupedia domain). Rate limiting and children-macro index pages are known traps (see body). Use when the user asks to read/grab/sync a Docupedia page (URL, title, or page ID) or batch-download a page tree.
---

# Docupedia (Confluence) Download → $DOCUPEDIA_FOLDER

Flow: REST API fetch page → extract images (only if the user opted in) + strip XHTML to text → save as `$DOCUPEDIA_FOLDER/<title>.md` → report path + content summary to the user.

## Images: Ask First (mandatory)

Before EVERY invocation (single page or batch), **ask the user with AskUserQuestion whether to download images**, and warn that image download makes the whole run much slower (each page = attachment lookups + one request per image, all rate-limit spaced; a 11-image page took ~40 min in the 2026-11 field test).

- **User confirms** → download images to the vault's global `_attachments/` and embed as wiki-embeds (see Image Handling below).
- **User declines / no answer** → text-only: skip all image work, leave one `[Picture Download Fail]` marker at each `ac:image` position (the bundled script: `batch_grab.py grab <ids.txt> --no-images`). Text-only is the default speed for batch grabs.
- A later confirmed re-grab of the same page (newer version) fills the images in — filenames are stable per pageId.

## Env Vars

Check before any call; stop and ask the user if unset:

- `$JIRA_TOKEN` (Bearer) — valid on `inside-docupedia.bosch.com` Confluence REST API (same intranet SSO/PAT system, verified). Never decode, never Basic auth.
- `$DOCUPEDIA_FOLDER` — output directory (environment variable, currently the knowledge-base subdirectory `6.EWM Trade Docupedia`). Never create a project-internal docupedia/ directory; verify the directory exists before writing.

## Forbidden

- **WebFetch**: blocked by domain safety check ("Unable to verify if domain is safe to fetch").
- **Bare curl of page URLs**: 401 + JS prompt page (SSO; no login state, no content).

## Locating a Page

- URL given → extract the numeric page ID from `/pages/<pageId>/<title>`.
- Only title/number given (e.g. BR number `WH-GR-01-01`) → search by title first:

```bash
curl -s -H "Authorization: Bearer $JIRA_TOKEN" -H "Accept: application/json" \
  "https://inside-docupedia.bosch.com/confluence/rest/api/content?spaceKey=<SPACE>&title=<URL-encoded title>&expand=version"
```

## ⚠️ Index-Page Trap: children macro (mandatory reading for batch grabs)

- Some pages have a tiny body (a few hundred chars) containing only `<ac:structured-macro ac:name="children">` — all real content lives in child pages; grabbing the page alone is worthless. Example: SAPEWM's STEP BY STEP GUIDELINES body is only 329 chars.
- Detect index pages: `len(body) < 600` AND contains `ac:structured-macro` + `children`.
- List child pages: `GET /rest/api/content/<pageId>/child/page?limit=200` → `results[]` (with `id`, `title`).
- **Recurse to leaves**: a child may itself be an index page (e.g. WH-TI-01 ERP Connection has 13 system-environment children); index depth is not always 2. If a child returns `size: 0` it is a leaf — grab its body.
- Branches like Archiving may return `size: 0` with no pages at all — normal.

## Rate Limiting — the certain trap of batch grabs

- Confluence rate-limits hard: **serial requests with 3–4 s spacing** are usually safe; unspaced bursts hit roughly every 20 requests. Error shapes: HTTP 200 with body `{"message": "Rate limit exceeded."}` (no `title`/`results` fields — check before parsing) or a plain HTTP 429.
- 2026-11 field test: the penalty window is long — after a 429, **even 20 s-spaced single requests keep getting 429 for ~2 minutes**. On hit: back off 30/90/180 s (the bundled script's `api_json` and image `fetch` both implement this). A few failures per batch are expected — collect failed IDs and rerun at the end with a larger `DOCUPEDIA_DELAY`.

## Batch Grab (use the bundled script)

For multiple pages prefer `scripts/batch_grab.py` (rate-limit backoff retry, per-pageId JSON cache for resume, version-compare skip, image extraction):

```bash
# 1. Recursively list the child-page tree (index pages marked); confirm the leaf list
python <skill_dir>/scripts/batch_grab.py tree <pageId> > tree.txt

# 2. Extract leaf pageIds into ids.txt (one per line); batch-grab to disk
python <skill_dir>/scripts/batch_grab.py grab ids.txt              # with images (user opted in)
python <skill_dir>/scripts/batch_grab.py grab ids.txt --no-images  # text-only, [Picture Download Fail] markers
```

- JSON cached per pageId under `$TMP/docupedia_page_<id>.json`; reruns resume; API error responses are never cached.
- Env var: `DOCUPEDIA_DELAY` (request spacing in seconds, default 4; increase if still rate-limited).
- Save rules identical to the section below.

## Image Handling (mandatory — do not strip `<ac:image>` away)

storage XHTML embeds images as `<ac:image>` blocks containing either a page attachment (`<ri:attachment ri:filename="...">`) or an external URL (`<ri:url ri:value="...">`). Stripping tags without handling them deletes every image silently. The bundled `batch_grab.py` implements the full logic (its `ImageSaver` class + `clean_body(body, saver)`); the single-page python below mirrors it. Rules (same mechanics as the defect-tool skill's Download operation, image step):

1. **Resolution** — per `ac:image` block, in document order:
   - `ri:attachment` → look up the download link via the attachment API (Bearer `$JIRA_TOKEN`, same rate-limit spacing):
     `GET /rest/api/content/<pageId>/child/attachment?filename=<name>` → `results[0]._links.download` (relative, prefix with `data['_links']['base']`).
   - `ri:url` → use the value directly; if it starts with `/`, prefix the base (`https://inside-docupedia.bosch.com/confluence`).
   - Unresolvable block → `[Picture Download Fail]` placeholder in the md (failure detail to console), continue the page.
2. **Download**: `urllib.request` (or curl in the single-page flow) with the Bearer header; binary write to disk. HTTP 429 → back off 30/90/180 s and retry (the penalty window is ~2 min — single quick retries keep failing). Non-image response (HTML/JSON error body) or final failure → `[Picture Download Fail]` placeholder, log the detail to console, continue — never abort the page. Every failed image counts in the run's failure total.
3. **Naming**: `Docupedia<pageId>-<n>.<ext>` (e.g. `Docupedia1049782819-1.png`), `n` in document order; ext from Content-Type (`image/png`→`.png`, `image/jpeg`→`.jpg`, …) else from the URL path, fallback `.png`. **Dedupe by URL**: identical URL saved once, embedded twice.
4. **Location**: the vault's **global** `_attachments/` folder under `$DOCUPEDIA_FOLDER`'s parent directory (e.g. `$DOCUPEDIA_FOLDER` = `.../Work Notes/6.EWM Trade Docupedia` → `.../Work Notes/_attachments/`). Create it if missing. The KB directory itself stays pure md.
5. **Embed**: replace the `ac:image` position in the md with an Obsidian wiki-embed `![[Docupedia<pageId>-1.png]]`.
6. **UP-TO-DATE pages download nothing**: if the version check says the saved md is current, skip all image work entirely. Filenames are stable per pageId, so a re-grab of a newer version overwrites the same names.
7. **Rate limiting counts image requests too** — sleep `DOCUPEDIA_DELAY` before each download (attachment lookups and image fetches both); the batch script's image fetch additionally retries 429s with the 30/90/180 s backoff.

## Single-Page Fetch (curl, Git Bash)

```bash
curl -s --max-time 60 -H "Authorization: Bearer $JIRA_TOKEN" -H "Accept: application/json" \
  "https://inside-docupedia.bosch.com/confluence/rest/api/content/<pageId>?expand=body.storage,version,space" \
  -o "$TMP/docupedia_page.json"
```

expand: `body.storage` (XHTML body, required), `version` (number/date), `space` (for the KB header).

## Parse & Save (single step)

⚠️ Git Bash `/tmp` is an MSYS path invisible to Windows Python — use `$TMP` (Windows temp) and `os.environ['TMP']` in Python.

storage is XHTML; handle `ac:image` first (same logic as batch_grab.py's `ImageSaver`), then strip tags and write the KB md:

```bash
python -c "
import json, re, html, os, time, urllib.request, urllib.parse, datetime
p = os.path.join(os.environ['TMP'], 'docupedia_page.json')
data = json.load(open(p, encoding='utf-8'))
body = data['body']['storage']['value']
API = 'https://inside-docupedia.bosch.com/confluence/rest/api/content'
BASE = data.get('_links', {}).get('base') or 'https://inside-docupedia.bosch.com/confluence'
TOK = 'Bearer ' + os.environ['JIRA_TOKEN']
DELAY = 4  # image requests count against the rate limit too
out_dir = os.environ.get('DOCUPEDIA_FOLDER', '')
if not out_dir:
    raise SystemExit('ERROR: DOCUPEDIA_FOLDER not set')
att_dir = os.path.join(os.path.dirname(out_dir.rstrip('/\\\\')), '_attachments')

title = data['title']
fname = re.sub(r'[\\\\/:*?\"<>|()]+', '', title).strip().replace(' ', '-') + '.md'
out = os.path.join(out_dir, fname)
new_ver = int(data['version']['number'])
if os.path.exists(out):
    m = re.search(r'Version: (\d+)', open(out, encoding='utf-8').read())
    if m and int(m.group(1)) >= new_ver:
        print('UP-TO-DATE: v%s already latest, untouched %s' % (m.group(1), out))
        raise SystemExit

saved, counter, failures = {}, 0, 0
def fetch(url):
    global counter, failures
    if url in saved:
        return saved[url]
    name = '[Picture Download Fail]'
    try:
        time.sleep(DELAY)
        req = urllib.request.Request(url, headers={'Authorization': TOK, 'Accept': '*/*'})
        with urllib.request.urlopen(req, timeout=60) as resp:
            ct = (resp.headers.get('Content-Type') or '').split(';')[0].strip()
            blob = resp.read()
        exts = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/svg+xml': '.svg'}
        if ct.startswith('image') and blob:
            ext = exts.get(ct) or '.png'
            counter += 1
            name = 'Docupedia%s-%d%s' % (data['id'], counter, ext)
            os.makedirs(att_dir, exist_ok=True)
            open(os.path.join(att_dir, name), 'wb').write(blob)
    except Exception:
        pass
    saved[url] = name
    return name

def resolve_url(block):
    a = re.search(r'<ri:attachment[^>]*ri:filename=\"([^\"]*)\"', block)
    if a:
        fn = html.unescape(a.group(1))
        req = urllib.request.Request('%s/%s/child/attachment?filename=%s' % (API, data['id'], urllib.parse.quote(fn)),
                                     headers={'Authorization': TOK, 'Accept': 'application/json'})
        time.sleep(DELAY)
        with urllib.request.urlopen(req, timeout=60) as resp:
            r = json.load(resp).get('results') or []
        dl = r[0].get('_links', {}).get('download') if r else None
        if dl:
            return BASE + dl
        failures += 1
        print('img FAIL: attachment not found: %s' % fn)
        return '[Picture Download Fail]'
    u = re.search(r'<ri:url[^>]*ri:value=\"([^\"]*)\"', block)
    if u:
        url = html.unescape(u.group(1))
        return (BASE + url) if url.startswith('/') else url
    failures += 1
    print('img FAIL: unknown ac:image block')
    return '[Picture Download Fail]'

body = body.replace('</td>', ' | ').replace('</th>', ' | ')   # table cell separator
body = re.sub(r'<br\s*/?>', '\n', body)
body = re.sub(r'</(p|div|tr|li|h1|h2|h3|h4|table|ul|ol)>', '\n', body)
# ac:link (Confluence internal links): extract link text, drop URL, else the whole block vanishes with tag stripping
def _link_text(m):
    t = re.search(r'<!\[CDATA\[(.*?)\]\]>', m.group(0), re.S)
    if t:
        return t.group(1)
    t = re.search(r'ri:content-title=\"([^\"]*)\"', m.group(0))
    return html.unescape(t.group(1)) if t else ''
body = re.sub(r'<ac:link[^>]*>.*?</ac:link>', _link_text, body, flags=re.S)
# ac:image: download and embed in place; failures leave placeholders, never abort the page
def _img(m):
    url = resolve_url(m.group(0))
    if url.startswith('['):
        return url
    name = fetch(url)
    return ('![[%s]]' % name) if not name.startswith('[') else name
body = re.sub(r'<ac:image\b[^>]*(?:/>|>.*?</ac:image>)', _img, body, flags=re.S)
body = re.sub(r'<[^>]+>', '', body)
body = html.unescape(body)
body = re.sub(r'\n{3,}', '\n\n', body).strip()

header = ('# ' + title + '\n\n'
          '- Source page: https://inside-docupedia.bosch.com/confluence/pages/viewpage.action?pageId=' + data['id'] + '\n'
          '- Page ID: ' + data['id'] + ' | Space: ' + data.get('space',{}).get('key','') + ' | Version: ' + str(new_ver) + '\n'
          '- Page updated: ' + data['version']['when'][:10] + ' | Grabbed: ' + datetime.date.today().isoformat() + '\n\n')
os.makedirs(out_dir, exist_ok=True)
open(out, 'w', encoding='utf-8').write(header + body + '\n')
print('SAVED v%d: %s (%d images, %d failed)' % (new_ver, out, counter, failures))
print('=' * 60)
print(body)
"
```

## KB Rules

- **Location**: the `$DOCUPEDIA_FOLDER` directory (env-var configured; the CLAUDE.md `workfolder/` output rule does not apply).
- **Filename**: page title sanitized (strip `\ / : * ? " < > | ( )`, spaces → `-`), e.g. `WH-GR-01-01-Inbound-Delivery-Creation-automatic.md`.
- **md structure**: H1 = page title; header list records the source-page URL (`viewpage.action?pageId=` form, click back to the original), Page ID, Space, version, page-updated date, grabbed date; body follows. Images (when the user opted in) are referenced as Obsidian wiki-embeds pointing at the global `_attachments/` folder; text-only grabs carry `[Picture Download Fail]` markers at the image positions — the KB directory itself contains only md files.
- **Version compare**: when a same-name file exists, compare versions — overwrite only if the remote is newer; otherwise touch nothing and report UP-TO-DATE (a version-skip also skips all image downloads). Files are stably reused by page title; no manual inventory needed.
- **After saving**: report the md path + version to the user with a content summary (summary in the reply, never written into the md).

## Parsing Notes

- `title`, `version.number`, `version.when` sit at the JSON top level; the body is `body.storage.value`.
- storage tables carry no separators — insert ` | ` at `</td>`/`</th>` before stripping tags, else columns fuse.
- Bodies contain `&nbsp;` entities and BOM control chars (`﻿`); residue after `html.unescape` is normal.
- Trailing "Related BR" links point to T&R issues (e.g. `WH-GR-01-01`); issue details need Jira access (no dedicated skill yet).

## SAPEWM Space Page Tree (field-tested)

Branch structure and numbering under the GUIDELINES index page (pageId 1049782819), a starting point for lookups:

| Branch | Numbering | Pages | Notes |
|---|---|---|---|
| Goods Receipt | WH-GR-01~04 | 17 | 01 pre-receipt / 02 unloading / 03 putaway / 04 posting & closing |
| Goods Issue | WH-GI-01~05 | 29 | 01 GI creation / 02 picking / 03 packing / 04 loading / 05 posting cancellation |
| Internal Processes | WH-IP-01~03 | 24 | 01 replenishment / 02 KTS production / 03 physical inventory |
| Supporting Functions | WH-SF-01~08 | 13 | stock transfers/QM/serial numbers/batches/GTS/SLED |
| Master Data & Structure | WH-MD | 3 | Material Master / Warehouse Structure / DG |
| Forms and Labels | WH-FL | 2 | |
| Technical Interface | WH-TI | 2+13 | WH-TI-01 ERP Connection has 13 system-environment children (BT/HC/MA/PT production systems) |
| Performance Management | WH-PM | 3 | |
| Authorization Concept | WH-AC | 1 | |
| Archiving | — | 0 | empty branch |
| Automation Technology | WH-AT | 6 | Autostore App series + VLM |

- The same prefix may have duplicate numbers (WH-MD-01 twice: Dangerous Goods and Material Master); titles differentiate filenames, no conflict on disk.
- Page titles with punctuation are normal (e.g. `WH-GI-02-07 Pick, Pack, Pass`); the sanitize rule handles them.
