---
name: note-down
description: Summarize verified, user-confirmed knowledge conclusions from the current conversation into an md note and write it into the folder set by $note_folder (EWM Knowledge Base vault subfolder). Before writing, lists the folder structure and classifies the knowledge into a subfolder (no fit → Others); topic-matched existing note → ask the user append-vs-new. Content rules are hard: only conversation-verified AND user-confirmed conclusions, never fabricated; uncertain or doubtful points are omitted entirely — better to skip than to guess. Use after an SAP question was analyzed/answered and the user agreed to record the conclusions (prompted per CLAUDE.md). Knowledge/search questions themselves are NOT this skill — use kb-search first.
---

# note-down — Record Verified Knowledge into $note_folder

Summarize knowledge conclusions explored and verified in the current conversation into an md note and write it into the folder set by the env var `note_folder`. This skill is a pure write flow (Bash ls/Read/Write only, no scripts).

## Env Vars

- `$note_folder` — target directory (configured in `.env.json`, e.g. the vault's `5.EWM Knowledge Base` subfolder). Verify it is set and exists via Bash before anything else; missing → stop and ask the user. Never create a project-internal fallback directory and never guess the path.

## Content Rules (mandatory — the hard requirement)

- **Only knowledge that was actually verified in this conversation AND explicitly confirmed by the user may be written**: MCP-verified technical objects (tables/fields/classes/FMs/T-codes), read SAP Notes, reproduced error behavior, confirmed test results.
- **Never fabricate**: no invented conclusions, no unverified table/FM/class/program names, no assumed system behavior. Quote technical object names exactly as they were verified.
- **Uncertain or doubtful points are omitted entirely — better to skip than to record a guess** (宁可不记). If the user says "not sure about X" or evidence was indirect, leave X out; mark clearly inferred relationships as inference only when the user accepted them.
- If after filtering nothing verified remains, say so and write nothing.

## Language Rule

The note is written in the language of the working conversation; technical object names (tables, FMs, classes, T-codes, SAP Note numbers) stay verbatim in their original form.

## Steps

1. Verify `$note_folder` exists.
2. List the structure: top-level subdirectories of `$note_folder` and the file names inside each (one `ls` sweep) — classification is grounded in this real structure, not assumed categories.
3. Classify the knowledge into **one** subfolder. None of them fits → `Others`. Never create a new subfolder on your own.
4. **Find before create**: Glob `*` in the chosen subfolder for an existing note on the same topic.
   - Topic-matched note found → **ask the user with AskUserQuestion: append to the existing note (dated addition at the end, existing content never modified) or create a new file**. Never append or overwrite silently.
   - Not found → propose a file name: flat md directly in the subfolder (matching the existing notes' style), Windows-forbidden characters `\ / : * ? " < > |` removed, trimmed.
5. **Draft first, write after confirmation**: show the md draft (title `#` heading, sections as the content warrants) together with the target path to the user and write only after the user confirms both draft and placement. Wiki-embeds `![[...]]` only for images that already exist in the vault's global `_attachments/`; otherwise describe the evidence in text.
6. Return the absolute path of the written note.

## Sync Checklist (for the skill-writer flow, already applied at creation)

- CHANGELOG entry under the creation version; `note_folder` placeholder in `.env.example.json`; README skills-table row.
