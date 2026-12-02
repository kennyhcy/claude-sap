# SAP Agent

An agent with full knowledge of the SAP S/4 HANA system. Connected to SAP S/4 HANA via [mcp-abap-adt-b](https://github.com/kennyhcy/mcp-abap-adt-b), it provides business Q&A, configuration guidance, business data queries, ABAP development, and BR/defect work through built-in skills.

* **Tech stack**: ABAP + TypeScript/MCP
* **Runtime**: Claude Code (CLI / Desktop / Web / IDE extension)
* **MCP connection**: [mcp-abap-adt-b](https://github.com/kennyhcy/mcp-abap-adt-b) stdio, started via `node dist/index.js`; see `.mcp.example.json` for a connection example

\---

## Directory Structure

```
claude-sap/
├── .claude/
│   ├── skills/          # 11 skills (each with SKILL.md + optional references/, scripts/)
│   └── settings.json    # PreToolUse hook: SAP write-operation tools force "ask" interception
├── CLAUDE.md            # Project master instructions (routing, conventions, authorization red lines)
├── CHANGELOG.md         # Change log
├── .mcp.example.json    # MCP connection example (copy to .mcp.json)
├── .systems.example.json# SAP system connection template (copy to .systems.json)
├── .gitignore
├── px_claude_sap.bat    # Claude launcher script
├── px_cmd_here.bat      # Open cmd in current directory
└── git-toolbox.bat      # Git utility script
```

> The output directory `workfolder/` is gitignored; all runtime output files go there and are not version-controlled. Local-only config files (`.mcp.json`, `.systems.json`, `.claude/settings.json`) are also gitignored; commit only their `*.example.json` counterparts. All env vars (Jira/ALM credentials, `$BR_FOLDER`/`$DEFECT_FOLDER`/`$DOCUPEDIA_FOLDER`/`$note_folder`, `kb_vaults`/`kb_min_score`, proxy, etc.) are injected via the `env` block of `.claude/settings.json` (gitignored, contains credentials) — the full list is in the [Environment Variables](#environment-variables) section.

\---

## Skills (11)

Skills serving the same task type share one prefix (`br-*` / `defect-*` / `sap-*` / `kb-*`); a skill performs one basic operation and never calls other skills.

|Category|Skill|Description|
|-|-|-|
|BR/defect work|`br-tool`|Unified BR entry: query BR notes by exact number, download/sync BR docs from SharePoint (convert to md, WB-only incremental merge into the note, companion mds), note template & sync rules|
|BR/defect work|`defect-tool`|Unified defect entry: query ALM 24 defects (read-only), download a defect into the vault (note folder + md + images as wiki-embeds), note lookup/template & sync rules, summary tag urgency judgment (GL/BR-number/Tech)|
|BR/defect work|`jira-tool`|Unified Jira entry: JQL search, read a BXBRSWMS-xxx issue (fields/comments/changelog/attachments), download attachments, BR-note lookup by Jira key, BR to-do judgment (sprint hold + status×role stage ownership); write ops need user authorization|
|Integration|`docupedia-download`|Download Docupedia pages and save them as KB md files (embedded images extracted to `_attachments/` as wiki-embeds)|
|SAP knowledge/query|`sap-note` / `sap-note-search`|SAP Note / KBA full-text read (get_sapnote.ps1) and keyword search|
|SAP knowledge/query|`abap-adt-write`|mcp-abap-adt write tool practice (Create/Update/Activate)|
|Knowledge base|`kb-search`|Local vector semantic search & KB Q&A over the local knowledge base (KB data folder defaults to `~/.kb`)|
|Knowledge base|`note-down`|Summarize conversation-verified, user-confirmed SAP knowledge into an md note under `$note_folder` (classify → find-before-create → write; writes directly once the user agreed to record)|
|Communication|`maico-connect`|Outlook mail & Teams chats read/write via MAICO cloud connectors (bundled `bin/maico.mjs`, `maico auth login` first-use setup; writes need user confirmation)|
|Meta skill|`skill-writer`|Conventions & sync checklist for writing/rewriting skills|

\---

## Core Conventions

1. **🔴 Code create/modify requires prior user authorization**: any `CreateObject` / `UpdateObjectSource` / `ActivateObject` on the SAP system must be approved by the user first. The PreToolUse hook in `.claude/settings.json` forces `ask` for these three tools.
2. **No guessing technical objects**: prompts describe business goals, never unverified table/field/class/FM names; verify via MCP first when a concrete object must be referenced.
3. **Read the full SKILL.md before invoking a skill**: never infer its rules from the injected description alone. EWM knowledge questions go through `kb-search` first; real-time business data queries go straight to MCP and verify objects before use.
4. **Layering**: a skill performs one basic operation (no skill-to-skill calls).

See [`CLAUDE.md`](CLAUDE.md) for details.

\---

## Quick Start

1. Install Claude Code (CLI / Desktop / IDE extension, any one).
2. Copy `.mcp.example.json` to `.mcp.json` and change the `args` path to the absolute path of your local mcp-abap-adt `dist/index.js`.
3. Copy `.claude/settings.example.json` to `.claude/settings.json` and fill in the env values (Jira/ALM tokens, knowledge-base folders `$BR_FOLDER`/`$DEFECT_FOLDER`/`$DOCUPEDIA_FOLDER`/`$note_folder`, and the kb-search vars `kb_vaults`/`kb_min_score`). The kb-search data folder itself defaults to `~/.kb` with no env var. The full variable list is in the [Environment Variables](#environment-variables) section.
4. Make sure you are logged on to SAP S/4 HANA (mcp-abap-adt connection config in `.systems.json`).
5. Run `px_claude_sap.bat` (or start Claude Code in the project directory). Env vars are injected by Claude Code from the settings.json `env` block at startup.
6. Ask questions in the conversation; the main Claude routes automatically to the proper skill.

\---

## Environment Variables

All env vars are configured in the `env` block of `.claude/settings.json` (gitignored — it holds credentials and local paths; copy `.claude/settings.example.json` as the starting template). Claude Code injects them into every session at startup; skills and scripts read them as plain environment variables and do not care where they were injected from. **When adding or renaming a variable: update `.claude/settings.example.json` and this table.**

| Variable | Purpose | Used by | Example |
|-|-|-|-|
| `HTTPS_PROXY` / `HTTP_PROXY` | Local proxy for web access | global (settings.json `env`) | `http://127.0.0.1:3128` |
| `JIRA_BASE_URL` | Jira API base URL incl. `/rest/api/2` | `jira-tool` | `https://rb-tracker.bosch.com/tracker-req-mgmt/rest/api/2` |
| `JIRA_PROJECT` | Jira project key (scope limit) | `jira-tool` | `BXBRSWMS` |
| `JIRA_USERNAME` | Current user's Jira account (authorship match) | `jira-tool` | `UKH1SGH` |
| `JIRA_TOKEN` | Jira PAT (raw Bearer; also valid on Docupedia) | `jira-tool`, `docupedia-download` | `xxx` |
| `ALM_BASE_URL` | Bosch ALM 24 base URL | `defect-tool` | `https://otalm24.de.bosch.com/qcbin` |
| `ALM_CLIENT_ID` | ALM OAuth2 API key (`apikey-...`) | `defect-tool` | `apikey-xxx` |
| `ALM_CLIENT_SECRET` | ALM API key secret | `defect-tool` | `xxx` |
| `ALM_DOMAIN` | ALM domain | `defect-tool` | `GS` |
| `ALM_PROJECT` | ALM project name | `defect-tool` | `SWMS_SPRINT_TESTING` |
| `ALM_USER` | Current user's ALM account (assigned-to-me / open-decision) | `defect-tool` | `UKH1SGH` |
| `BR_FOLDER` | BR note vault folder | `br-tool` | `C:\path\to\vault\1.BXBRSWMS` |
| `DEFECT_FOLDER` | Defect note vault folder | `defect-tool` | `C:\path\to\vault\2.Defects` |
| `DOCUPEDIA_FOLDER` | Docupedia md output folder | `docupedia-download` | `C:\path\to\vault\6.EWM Trade Docupedia` |
| `note_folder` | EWM knowledge note output folder (one topic = one folder, note + images co-located) | `note-down` | `C:\path\to\vault\SAP Knowledge\SAP EWM Knowledge` |
| `SP_BR_SITE` | SharePoint BR Management site base URL | `br-tool` | `https://bosch.sharepoint.com/sites/20032140` |
| `SP_BR_FOLDERS` | Top-level BR folder names by search priority | `br-tool` | `["01_OPEN_BRs","05_DONE_BRs","10_CANCELLED_BRs"]` |
| `kb_vaults` | KB names this skill copy searches by default | `kb-search` | `["work-notes"]` |
| `kb_min_score` | kb-search similarity threshold | `kb-search` | `0.2` |

Not in this table: `SAP_URL_<SYSTEM>` / `SAP_USERNAME_<SYSTEM>` / `SAP_PASSWORD_<SYSTEM>` / `SAP_CLIENT_<SYSTEM>` / `SAP_DEFAULT_SYSTEM` belong to the mcp-abap-adt-b server's own `.env` (see `.mcp.example.json`), not to the Claude settings.json env block.

\---

## Git Operations

See [`git-toolbox.bat`](git-toolbox.bat) for the project's Git utility commands.
