---
name: jira-tool
description: Unified entry for Jira work on rb-tracker.bosch.com (Tracker Req Mgmt) — JQL search issues, read one issue (fields, comments, changelog via expand=changelog, attachments), download attachment binaries to workfolder/, look up BR notes by Jira key; and — only on explicit user authorization — write ops (add comment / edit fields via PUT). Uses curl + Bearer $JIRA_TOKEN; parse with Python. Use when the user asks to search Jira, read a BXBRSWMS-xxx issue, fetch its attachments/history, or (authorized) comment/update an issue. Content/topic search over BR notes is NOT this skill — use kb-search (scope br).
---

# Jira Tool

The unified Jira entry point. Four operations, each independent:

1. **Search** — JQL query via `POST /search`, output a key/type/status/summary table.
2. **Read** — one issue in detail: fields, description, comments, changelog, attachment list; download attachments.
3. **Note** — map a Jira key to an existing BR note under `$BR_FOLDER` (find-before-create lookup).
4. **Write** — add a comment / edit fields; only on explicit user authorization.

## Env Vars

| Var | Meaning |
|---|---|
| `JIRA_BASE_URL` | API base incl. `/rest/api/2` (e.g. `https://rb-tracker.bosch.com/tracker-req-mgmt/rest/api/2`) |
| `JIRA_PROJECT` | project key scope (e.g. `BXBRSWMS`) |
| `JIRA_USERNAME` | current user's account (authorship/open-decision match) |
| `JIRA_TOKEN` | PAT, raw Bearer value (also valid on Docupedia) |
| `BR_FOLDER` | BR note vault folder (Operation 3) |

If a needed var is missing, stop and ask the user — never guess a URL.

## Hard Constraints (access mechanics, verified 2026-11-26)

1. Auth: `Authorization: Bearer $JIRA_TOKEN` header on every request. The PAT is the raw token — never wrap it in `Basic`/base64.
2. Instance is Jira Server/DC (not Cloud): user keys are short account names (`UKH1SGH`), `author.name` works; Cloud-style `accountId` fields are absent.
3. Parse JSON with Python (no jq on this machine); always prefix Python with `PYTHONIOENCODING=utf-8` (cp1252 console). Python is local parsing only, no network.
4. **Git Bash `/tmp` ≠ Python `/tmp`**: curl `-o /tmp/x.json` writes a Git-Bash-POSIX file that Windows Python cannot open by `/tmp/...`. Write temp files via `"$TEMP/..."` (curl expands it) and read them in Python with `os.path.join(os.environ['TEMP'], ...)`. Verified: curl to `/tmp` + Python open of `/tmp` → FileNotFoundError even though the file exists.
5. URL spaces must be `%20` in JQL; `+` is fine inside attachment URL filenames (the `content` value from the API is ready to use verbatim).
6. JSON responses from this instance are UTF-8 without a BOM; `open(..., encoding='utf-8')` suffices.

## Operation 1: Search (JQL)

```bash
curl -sS -m 30 -H "Authorization: Bearer $JIRA_TOKEN" -H "Accept: application/json" \
  "$JIRA_BASE_URL/search?jql=<url-encoded JQL>&maxResults=20&fields=summary,status,issuetype,assignee,created,updated" \
  -o "$TEMP/jira_search.json" -w "search: %{http_code}\n"
```

- Default JQL when the user gives only a project scope: `project = $JIRA_PROJECT ORDER BY updated DESC`.
- Parse `total` + each issue's `key` / `fields.issuetype.name` / `fields.status.name` / `fields.summary`; output a table.
- Free-text: `text ~ "..."` or `summary ~ "..."`; status filters like `status != Closed` follow the user's wording.
- Pagination: `startAt` param; large results — fetch in pages of 50 rather than raising `maxResults` blindly.

## Operation 2: Read (single issue)

### Fetch

```bash
KEY=BXBRSWMS-2353   # or whatever the user asked for
curl -sS -m 30 -H "Authorization: Bearer $JIRA_TOKEN" -H "Accept: application/json" \
  "$JIRA_BASE_URL/issue/$KEY?expand=changelog" \
  -o "$TEMP/jira_issue.json" -w "issue: %{http_code}\n"
```

### Report contents

From `fields`:

- **Core**: `summary`, `issuetype.name`, `status.name`, `assignee.name`, `reporter.name`, `created`, `updated`, `fixVersions[].name` (sprint/Fix Version is maintained here — e.g. `71_1355_RO_EWM_Trade_DE04_Willershausen`, `Sprint 3/2026`), `labels`.
- **Description**: `fields.description` — wiki markup text; render verbatim in original language, never translate.
- **Comments**: `fields.comment.total` + `comment.comments[]` → each has `author.name`, `created`, `body` (wiki markup). List chronologically: `Author, created — body`.
- **Changelog**: `changelog.histories[]` (independent `/changelog` sub-endpoint returns 404 — always use `expand=changelog`). Each history: `created`, `author.name`, `items[].field` + `fromString` → `toString`. Useful for status transitions, assignee changes, Fix Version updates.
- **Attachments**: `fields.attachment[]` → `id`, `filename`, `size`, `mimeType`, `content` (the ready-made download URL).

### Attachment download

1. Collect from `fields.attachment[]`; show a list (name, size) and download what the user asked for (or all when the user says "download attachments").
2. Target directory: `workfolder/` (project output dir, gitignored); sub-folder per issue when multiple issues are involved: `workfolder/<KEY>/`.
3. **Download by the `content` URL from the listing, not by `/attachment/<id>`** — verified: `GET $JIRA_BASE_URL/attachment/<id>/<filename>` → 404, while `GET <content>` (i.e. `.../secure/attachment/<id>/<filename>` with `+` kept as-is) → 200 binary. Auth header identical to API calls.
4. Verify each downloaded file is the expected type (e.g. `PK` magic for xlsx/docx, `%PDF`); a small HTML error page means the fetch failed — report, do not fabricate.

## Operation 3: Note (BR note lookup)

- **Exact lookup**: the user gives a Jira key (`BXBRSWMS-2353`) → extract the numeric part and Glob `$BR_FOLDER` (including `_Closed/`) for `BR <number>*` (zero-padded to 4 digits per br-tool's naming rule: 2353 → `BR 2353*`, 129 → `BR 0129*`). Return the note path + content.
- Note creation/sync of BR notes belongs to `br-tool` — this skill only locates the note for a Jira key; never create/overwrite from here.
- Content/topic search over BR notes → `kb-search` (scope br), not Grep sweeps.

## BR To-do Judgment (status × role)

When reporting BR issues, judge whether each one is an actionable to-do for the user instead of listing statuses raw. Two checks, both required:

1. **Sprint check first**: read the assigned sprint (Fix Version field, e.g. `Sprint 3/2026`). If it is empty → the BR is on hold, not a to-do; report it as hold/queued, regardless of status.
2. **Status × role check**: a BR stage is the to-do of exactly one role. Compare the role fields against `$JIRA_USERNAME` and decide:

| Status | Stage owner | To-do for |
|---|---|---|
| PR | user writes the requirement | the user |
| PS | Functional Consultant writes the design document | the user (as Functional Consultant) |
| Implement | Developer writes the code | the Developer — the Functional Consultant's work is done |
| Testing | Tester tests | the Tester |
| Ready for Transport | done, awaiting transport release | nobody — finished |

So from the Functional Consultant seat: PR / PS are to-dos; Implement / Testing mean the user's part is complete (wait, not act); Ready for Transport is closed out.

**Capability Consultant is special**: overall owner of the whole BR — no stage-specific deliverable, only monitors the BR through all stages until Closed.

Role-field note: `assignee` alone is not enough — the Functional/Developer/Capability Consultant role fields (cf 26473/26370/26472) must be read to decide ownership (the user's queries already cover all four).

## Operation 4: Write (explicit user authorization required)

Add a comment and/or edit fields on an issue. **Default is no write**: execute only when the user explicitly instructs it (e.g. "comment on BXBRSWMS-2353 and set status to ..."), and label the task 「已授权可执行」. Read ops never need this.

### Mechanics

1. POST/PUT with `Content-Type: application/json` + `Accept: application/json` + the Bearer header.
2. Jira Server/DC write endpoints typically require **XSRF**: include `X-Atlassian-Token: no-check` on POST/PUT calls.
3. Add comment: `POST $JIRA_BASE_URL/issue/<KEY>/comment` with body `{"body": "<text>"}` (wiki markup).
4. Edit fields: `PUT $JIRA_BASE_URL/issue/<KEY>` with body `{"fields": {"status": ...}}` — note status transitions usually require the transition id via `POST .../transitions` with `{"transition": {"id": "<id>"}}` instead of a direct field PUT. Read the transitions list first (`GET .../transitions`) and pick the matching one.
5. **Verify**: on 2xx, re-GET the issue and confirm the change; on failure report the error and stop — no destructive retries.
6. Post-write: if the issue maps to a BR note (Operation 3), append one log line per br-tool sync rules (`YYYY-MM-DD HH:mm <user> : Commented in Jira: <compressed body>`); update metadata only on changed values.

### Scope of writes (red lines)

- Only single-issue writes the user names: comment, `assignee`, status via transition, labels/fixVersions. No deletes, no bulk edits, no project/permission changes.

## Scope / Red Lines

- Operations 1–3 are read-only: GET requests only.
- No SAP operations; never call MCP within this skill's flow.
- Do not send issue content (may hold customer data) to external services; attachments stay in `workfolder/` / the vault.
