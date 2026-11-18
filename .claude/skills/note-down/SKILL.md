---
name: note-down
description: Summarize verified, user-confirmed knowledge conclusions from the current conversation into an md note and write it into the folder set by $note_folder (EWM Knowledge vault). One topic = one folder — the note and its image attachments live in the same topic subfolder, images embedded as relative markdown links. Before writing, lists the folder structure and classifies the knowledge into a subfolder (no fit → Others); topic-matched existing note → ask the user append-vs-new. Writes directly once the user agreed to record — no draft re-confirmation. Content rules are hard: only conversation-verified AND user-confirmed conclusions, never fabricated; uncertain or doubtful points are omitted entirely — better to skip than to guess. Use after an SAP question was analyzed/answered and the user agreed to record the conclusions (prompted per CLAUDE.md). Knowledge/search questions themselves are NOT this skill — use kb-search first.
---

# note-down — Record Verified Knowledge into $note_folder

Summarize knowledge conclusions explored and verified in the current conversation into an md note and write it into the folder set by the env var `note_folder`. This skill is a pure write flow (Bash ls/Read/Write only, no scripts).

## Env Vars

- `$note_folder` — target directory (environment variable, e.g. the `SAP EWM Knowledge` vault root; one topic = one folder inside it). Verify it is set and exists via Bash before anything else; missing → stop and ask the user. Never create a project-internal fallback directory and never guess the path.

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
   - Not found → choose a file name: flat md directly in the subfolder (matching the existing notes' style), Windows-forbidden characters `\ / : * ? " < > |` removed, trimmed.
5. **Write directly, no further confirmation**: once the user has agreed to record (this conversation's content rules already guarantee verification), write the note immediately — do NOT show a draft for re-confirmation and do NOT ask the user again. Show the target path and the written summary in the final report instead.
   - **File layout (one topic = one folder)**: the md note and its image attachments live in the same topic subfolder (vault convention `attachmentFolderPath: "./"`). Images referenced by the note are copied into that same subfolder and embedded as relative markdown links `![](filename.png)` (URL-encode spaces/parens) — **never** `![[...]]` wiki-embeds and never a vault-global `_attachments/` folder. Screenshot evidence the user provides during the conversation: ask the user to save it (or point to its current path), copy it into the target subfolder at write time, and reference it by relative path. Without an image, describe the evidence in text.
6. Return the absolute path of the written note.

## Sync Checklist (for the skill-writer flow, already applied at creation)

- CHANGELOG entry under the creation version; README skills-table row.
