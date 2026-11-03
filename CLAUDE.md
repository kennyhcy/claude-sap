# Project: SAP Agent

## Overview

- A fully-informed agent for the SAP S/4 system.
- Connects to SAP S/4 HANA via mcp-abap-adt-b (instance depends on the environment).
- Tech stack: ABAP + TypeScript/MCP.
- Skills and workflows live under `.claude/`; output files go to `workfolder/` (gitignored).

## 🔍 Mandatory: kb-search first, before answering any user question

Before answering **any** user question — including routine/general ones — first search the local knowledge base via the `kb-search` skill. The KB vaults contain a large amount of the user's own notes (BR/defect notes, work logs, EWM knowledge base); many questions are already answered there. Only fall back to other sources (MCP, web, own reasoning) for what kb-search does not cover, and state which source each part of the answer comes from.

## 🔴 Mandatory: user authorization before code write

Any ABAP code creation/modification (`CreateObject` / `UpdateObjectSource` / `ActivateObject`) requires prior user approval. Without it: analyze, propose, or stand by — never execute. Tasks must be labeled「已授权可执行」or「未授权，仅分析不执行」.

Enforcement: the PreToolUse hook in `.claude/settings.json` intercepts these three tools and returns `ask` for user confirmation on every call, including in subagents.

## Conventions

- Layering: a skill performs a single basic operation and never calls other skills; a workflow only orchestrates steps; multi-skill operations become workflows.
- Skills: read the full SKILL.md before invoking; never rely on the injected description alone. EWM knowledge questions go through the `kb-search` skill first (the KB vault holds the EWM knowledge notes); real-time business data queries go straight to MCP and verify objects with `GetTable`/`SearchObject` first.
- Naming: skills for the same task type share one prefix; see the `skill-writer` skill when creating or modifying skills.
- No guessing technical objects: describe the business goal; reference table/field/class/FM names only after MCP verification.
- MCP data queries are the executing task's own responsibility (including `GetTableContents`).

Note: the user is a senior SAP consultant — answers must include technical details: tables, programs, classes, methods, views, transaction codes.

## 📝 Knowledge capture: suggest note-down after SAP answers

After analyzing and answering an **SAP-related question** (any SAP topic), proactively suggest recording the verified conclusions into `$note_folder` (EWM Knowledge Base) via the `note-down` skill. Only on user confirmation, invoke `note-down` to summarize and write the note. The recorded knowledge must be actually verified in the conversation and confirmed by the user — never fabricate conclusions; anything uncertain or doubtful is omitted entirely (宁可不记).
