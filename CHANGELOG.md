# Changelog

## [v1.9.1] - 2026-11-27

### Skills
- **jira-tool**: BR to-do judgment rules — empty sprint = hold; status×role stage ownership (PR/PS/Implement/Testing/Ready for Transport).
- **defect-tool**: summary tag semantics — GL overrides priority, BR-number = causal link, Tech = production repro.

## [v1.9.0] - 2026-11-26

### Skills
- New `jira-tool`: JQL search, issue read (comments/changelog/attachments), BR-note lookup by Jira key; write ops gated on user authorization.

## [v1.8.0] - 2026-11-24

### Skills
- New `maico-connect`: Outlook mail + Teams chats via MAICO cloud connectors (bundled `bin/maico.mjs`; `maico auth login` setup; write ops need user confirmation).

## [v1.7.1] - 2026-11-20

### Env vars / cleanup
- Removed `SKILLHUB_API_KEY` / `SKILLHUB_BASE_URL` (consumer skill deleted) from settings.json + example template; `JIRA_*` kept (docupedia uses `JIRA_TOKEN`, jira skills planned). `settings.local.json` stale permission entries (work-list/work-analyze/kb-qa) removed.
- Dangling references cleaned: CLAUDE.md, README, `skill-writer`, `abap-adt-write` (abaper/clerk/workflow mentions), both tool skills.

## [v1.7.0] - 2026-11-20

### Skills
- Removed `br-analyze` / `defect-analyze` / `br-jira-query`; new `br-tool` (merges `br-note` + `br-download`); new `defect-tool` (merges `defect-note` + `defect-download` + `defect-alm-query` read-only parts, ALM comment append dropped).
- Deleted `.claude/workflows/` (work-list / work-analyze / tr-check) and `.claude/agents/` (abaper / clerk); README restructured accordingly.

## [v1.6.6] - 2026-11-18

### Skills
- **defect-download**: images stored per-defect folder (`_attachments/` deprecated); ALM attachment download + comment parsing rules documented; log block now records defect history only, not tooling steps.
- **note-down**: writes directly once the user agreed to record; no draft re-confirmation.
- **skill-writer**: CHANGELOG entries must be terse (≤1 phrase ≤20 words per change, ≤5 phrases total); README sync made a mandatory step.

## [v1.6.4] - 2026-11-13

### Skills
- **note-down**: note layout changed to **one topic = one folder** — the md note and its image attachments live in the same topic subfolder of `$note_folder`; images are embedded as relative markdown links `![](filename.png)` (spaces/parens URL-encoded) instead of `![[...]]` wiki-embeds; the vault-global `_attachments/` folder is no longer used. Matches the migrated SAP EWM Knowledge vault convention (per-folder attachments, relative links).

### Env vars
- **`note_folder` retargeted**: now points to the new `Vaults\SAP EWM Knowledge` vault (was `Vaults\Work Notes\5.EWM Knowledge Base`); configure the new path in the settings.json `env` block — see README "Environment Variables".

## [v1.6.3] - 2026-11-11

### Env vars (⚠️ from now on, configure env vars via the settings.json env block — see README "Environment Variables")
- **Env var injection switched to `.claude/settings.json` `env` block**: the previous v1.6.2 mechanism ("Windows user-level environment variables only") left the skills unconfigured and is replaced. All env vars (Jira/ALM credentials, vault folders, `kb_vaults`/`kb_min_score`, SkillHub, proxy) live in the settings.json `env` block and are injected into every session at startup.
  - `.claude/settings.json` now holds credentials and local paths → added to `.gitignore` and untracked from the repo.
  - New `.claude/settings.example.json` template committed (placeholder values + the unchanged PreToolUse hook).
  - README: new "Environment Variables" section with the full variable table (21 vars + the MCP-side `SAP_*` exception); Quick Start step 3 and the directory-tree note updated. **Future env vars go here — the table in the README is the reference list.**
- Skills updated to match: removed "user-level environment variables / `setx`" wording from `br-jira-query`, `defect-alm-query`, `defect-download`, `br-download`, `note-down`, `docupedia-download` (+ `batch_grab.py` docstring), `kb-search` (SKILL.md + README + `kb_search.py` / `kb_setup.py` messages); skills now just say "read from environment variables" — the injection location is the config layer's concern, not the skill's. `skill-writer` env-var checklist item rewritten accordingly. `abap-adt-write` gained a clarification that `SAP_*` vars belong to the MCP server's own `.env`, not the Claude env block.

## [v1.6.2] - 2026-11-11

### Env / launcher
- **`.env.json` mechanism removed**: env vars are now configured exclusively as user-level environment variables (Windows user env vars / `setx`) — nothing is injected by a config file or the launcher anymore.
  - Deleted `.env.json` and the `.env.example.json` template; `.gitignore` entry removed.
  - `px_claude_sap.bat` / `px_cmd_here.bat` rewritten: no more PowerShell JSON injection block, they just launch `claude` / `cmd` directly.
  - References updated in `README.md` (directory tree, note, Quick Start steps 3 & 5), `skill-writer` (env-var checklist item), `note-down`, `docupedia-download` (SKILL.md + `batch_grab.py` docstring), `br-download`, `kb-search` (SKILL.md, README, `kb_search.py`, `kb_setup.py` hints).
  - `workfolder/run_grab_test.py` (one-off runner reading `.env.json`) deleted.

## [v1.6.1] - 2026-11-03

### Skills
- Removed `sap-ewm`, `sap-basic-data-query`, `sap-error-explain`, `sap-abc-reclassification` skills: their knowledge was converted into 8 notes in the EWM Knowledge Base vault (`$note_folder`: EWM Tables ×2, Internal Process ×2, QM Process, Cross Topics, Master Data, Others) and is now served via `kb-search`; real-time business data queries go straight to MCP with object verification (no preset table list anymore).
- Dangling references cleaned: `CLAUDE.md` (Conventions skills bullet), `README.md` (4 skills-table rows, counts corrected to 17, Convention #3), `.claude/agents/abaper.md` (skill-index row + rule 3 now requires `GetTable`/`GetStructure`/`SearchObject` verification before reading EWM tables), `abap-adt-write/SKILL.md` (multi-system `system` parameter explanation inlined instead of pointing at `sap-basic-data-query`).

## [v1.6.0] - 2026-11-03

### Skills
- New `note-down` skill: records verified, user-confirmed knowledge conclusions from the working conversation into an md note under `$note_folder` (EWM Knowledge Base vault subfolder). Flow: verify `$note_folder` → list the real folder structure → classify into one existing subfolder (no fit → `Others`; never create new subfolders) → find-before-create with an append-vs-new AskUserQuestion on topic match → draft shown to the user, written only after confirmation. Hard content rule: only conversation-verified AND user-confirmed conclusions; never fabricate technical objects or behavior; uncertain/doubtful points are omitted entirely (better to skip than to guess). Language follows the working conversation, technical object names verbatim.
- `CLAUDE.md`: new "Knowledge capture" rule — after answering an SAP-related question (any SAP topic), proactively suggest recording the conclusions via `note-down` into `$note_folder`; invocation only on user confirmation.

### Env vars (⚠️ update local `.env.json` accordingly)
- `note_folder` (new) — target directory for knowledge notes (currently the vault subfolder `5.EWM Knowledge Base`); see `.env.example.json`

## [v1.5.2] - 2026-11-03

### Skills
- `kb-search`: skill-side KB selection switched from `scripts/kb_sources.json` to env vars — `kb_vaults` (KB names; JSON array in `.env.json`, space-separated after launcher injection) and `kb_min_score` (similarity threshold; new default `0.2`, was `0.3`). The two config files (`kb_sources.json`, `kb_sources.example.json`) are deleted; resolution order is unchanged (`--kbs` / `--min-score` CLI flags > env vars > built-in defaults), and the no-selection fallback (default KB, else the single discovered KB) still applies. Rationale: one central `.env.json` per project instead of a per-skill-copy config file.

### Env vars (⚠️ update local `.env.json` accordingly)
- `kb_vaults` (new, JSON array of KB names, e.g. `["work-notes"]`) and `kb_min_score` (new, number, default `0.2`); `scripts/kb_sources.json` / `kb_sources.example.json` removed — see `.env.example.json`

## [v1.5.1] - 2026-11-03

### Skills
- `docupedia-download`: **ask-first rule for images** — image download is slow (attachment lookups + one request per image, all rate-limit spaced; an 11-image page took ~40 min in the 2026-11-03 field test), so the skill MUST ask the user with AskUserQuestion before every invocation whether to download images; text-only is the default. `batch_grab.py grab` gained `--no-images` (leaves `[Picture Download Fail]` markers at `ac:image` positions; verified offline). Placeholder unified to `[Picture Download Fail]` for every failure mode (attachment not found / download error / non-image response), all counted in the run's failure total. A later confirmed re-grab fills the images in (filenames stable per pageId).
- `docupedia-download`: image handling — `<ac:image>` blocks (page attachments via `ri:attachment`, external images via `ri:url`) were silently deleted by tag stripping, losing every image. Both `scripts/batch_grab.py` (new `ImageSaver` class, `clean_body(body, saver)`) and the SKILL.md single-page python now resolve each image (attachments via `GET /rest/api/content/<pageId>/child/attachment?filename=` → `_links.download` prefixed with `_links.base`; `ri:url` used directly with the same base prefix for relative paths), download with the Bearer `$JIRA_TOKEN` header to the vault's **global** `_attachments/` (parent of `$DOCUPEDIA_FOLDER`, matching `defect-download`/`br-download`), name them `Docupedia<pageId>-<n>.<ext>` (Content-Type ext, fallback `.png`; dedupe by URL), and embed in place as Obsidian wiki-embeds `![[Docupedia<pageId>-1.png]]`. UP-TO-DATE pages skip all image work; filenames are stable per pageId so version re-grabs overwrite in place. Image and attachment-API requests sleep `DOCUPEDIA_DELAY` (they count against the Confluence rate limit). Rate-limit backoff hardened after field test (2026-11-03): the 429 penalty window is ~2 min (even 20 s-spaced single requests keep failing), so `api_json` backoff raised 10/30/60 → 30/90/180 s and the image fetch retries 429s with the same backoff instead of failing on first hit.

## [v1.5.0] - 2026-11-02

### Skills
- New `defect-download` skill: full pipeline for "download defect xxxx" — fetch the defect from Bosch ALM 24 (description + all `dev-comments`, same curl/session mechanics as `defect-alm-query`: `-g`, `/tmp/alm_cookies.txt`, no `--insecure`), create the note folder `Defect <id> <title>/` under `$DEFECT_FOLDER` with a same-named md inside, and download every image referenced in the HTML (`<img src>` from description and comments; `data:` URIs decoded, session-cookie curl for URLs) to the vault's global `_attachments/` as `Defect<id>-<n>.<ext>`, embedding them at their original position as Obsidian wiki-embeds `![[Defect<id>-1.png]]`. Read-only toward ALM (never PUT/POST from this skill); comment appending stays in `defect-alm-query`. Reuses existing env vars (no new ones). Known issue at creation time: ALM 24 returns 500 "Repository ... not accessible" for all project-entity queries (server-side; domains/projects endpoints still answer) — the skill documents this failure mode as stop-and-report.

## [v1.4.0] - 2026-11-02

### Skills
- `br-download`: Multi-file Rule — a BR folder holds several documents (WB + FD + ...); all are downloaded and converted, but **only the WB is merged into the BR note**. Non-WB documents are saved as standalone `BR <number> <TYPE>.md` files next to the note (content never folded into the note; one log line each). Conversion switched from pandoc to the skill's own `scripts/docx2md.py` (python-docx, system python): preserves true document order (paragraphs/tables interleaved), GFM-safe tables (blank line before table + `|---|` header separator), and **extracts embedded images** to the vault's global `_attachments/` folder as `<BR><TYPE>-<n>.<ext>` (e.g. `BR1649FD-1.png`, rId-deduped), embedding them at their original position as Obsidian wiki-embeds `![[BR1649FD-1.png]]` (incl. table cells); non-image OLE objects degrade to `[嵌入对象]` placeholders. Completeness Rule added — "download BR xxxx / sync BR xxxx" mandates the full pipeline in one invocation (locate → download all → convert all → WB merge into the `$BR_FOLDER` note + companion mds); stopping after download/conversion no longer counts as done (field gaps 2026-11-02: BR 1649 FD was downloaded+converted but never merged, then wrongly merged into the note instead of kept standalone).
- `br-note` / `defect-note` / `kb-search`: de-duplicated note-search responsibility. Searching BR/defect notes by content/topic/fuzzy semantics is now exclusively the `kb-search` skill's job (vector search, `--scope br` / `--scope defects`; the KB vault indexes `$BR_FOLDER` and `$DEFECT_FOLDER`). The note skills keep only note creation plus exact find-before-create lookup by number (a Glob cache check, not a search); their descriptions and a new "Lookup vs Search (mandatory routing)" section redirect content searches to `kb-search`, and `kb-search` states its role as the single entry point for BR/defect note retrieval.
- `br-download`: `sp_download.ps1` hardened after field testing (2026-10-28, 5-BR batch sync). Edge window is now always closed after the run (`finally` block, found or timeout — no leftover minimized browser); stale profile Edge instances are killed before start (they broke the Preferences edit and swallowed the download URL); global lock file enforces serial execution (parallel runs share one profile and conflict); file filter accepts `.docx`/`.doc`/`.pdf`/`.txt` (BR2064's WB was an OOXML file with a `.doc` extension); landed copies are deleted after moving (no `(n).docx` accumulation); Preferences edit fixed — PS 5.1 `ConvertFrom-Json` fails on empty-string keys in `dual_engine.shared_cookie_data` (renamed to `_blank_` pre-parse) and the write is now UTF-8 without BOM. SKILL.md download/convert steps updated accordingly, incl. the python-docx fallback and the `wordprocessingml.template.main+xml` content-type trap.
- `sap-ewm`: added ERP↔EWM integration mapping tables to `references/ewm-common-tables.md` — `/SCWM/TMAPWHNUM` (ERP WM warehouse no. `whnumerp` 3-digit ↔ EWM warehouse no. `whnumwme` 4-digit, keyed by business system `erpbskey`) and `/SCWM/TMAPSTLOC` (ERP plant/storage location/logsys → EWM warehouse no. + availability group); plus the field-length trap that classic-WM `T320` (3-digit LGNUM) is unconfigured in this landscape and rejects 4-digit EWM warehouse numbers.
- `sap-ewm`: knowledge-type questions (concepts/process/config) must first be answered via the `kb-search` skill's local semantic search; the skill's MCP-verified `references/` are used to supplement/correct when KB misses or for real-time business data queries (table records, document status), which bypass KB and go straight to the data-query flow.
- `br-download` / `br-note`: BR number zero-padding rule — SharePoint paths and note folder/`br_id` use 4-digit zero-padded numbers (`BXBRSWMS-0412`, `BR 0129 ...`); Jira keys stay unpadded. Note merging now carries a mandatory language rule: never translate, WB/Jira original wording is merged verbatim.
- `br-download`: REST API variant documented for folder listing (`_api/web/GetFolderByServerRelativeUrl(...)/Files`) — the AllItems.aspx DOM loads its file list asynchronously and may contain no filenames; WB may come as `.docx`/`.pdf`/`.txt`; headless Edge fails (exit=21) when a windowed Edge holds the same profile.
- `br-note`: added Language Rule section (BR original language is the note language; requirement items and object names verbatim; Analysis sections exempt).

### Skills (carried over from earlier, unreleased)
- `kb-search` is now fully self-contained: all scripts (`kb_search.py`, `kb_setup.py`, `kb_test.py`, `kb_setup.bat`) live inside the skill folder while KB data (kb_config.json, index, model, venv) defaults to `~/.kb` with **no env vars**; setup is idempotent (`kb_setup.py` builds venv/model/index) and the model cache is pinned to `~/.kb/model/` so disk cleanup cannot wipe it.
- `br-jira-query`: added a cross-reference note pointing to the `br-download` skill for fetching the full BR source (WB docx); the skill itself never invokes it.
- `br-download`: SharePoint BR lookup is parameterized via the new env vars `SP_BR_SITE` and `SP_BR_FOLDERS` (JSON array, search priority e.g. `01_OPEN_BRs` -> `05_DONE_BRs` -> `10_CANCELLED_BRs`), so BRs are found regardless of their open/done/cancelled status.

### Env vars (⚠️ update local `.env.json` accordingly)
- `KB_FOLDER` removed (KB data folder now defaults to `~/.kb`; `--kb-folder` overrides per invocation); all project-side KB vars (`KB_VAULT`, `KB_INDEX_DIR`, `KB_EMBED_MODEL`, `KB_MODEL_FOLDER`, `KB_EXCLUDE_FOLDERS`) removed
- `SP_BR_SITE` (new) and `SP_BR_FOLDERS` (new) — see `.env.example.json`

## [v1.2.0] - 2026-10-22

### Skills (unified `br-` / `defect-` prefixes; all SKILL.md rewritten in English)

Renames:
- `obsidian-br` -> `br-note`, `obsidian-defect` -> `defect-note`, `obsidian-br-sync` -> `br-download`
- `obsidian-work-analyze` split into `br-analyze` (BR section paradigm: Scope/PR/Analysis/PS) + `defect-analyze` (Defect section paradigm: Issue/Analysis/Root cause/Solution); the original skill was removed
- `jira-query` -> `br-jira-query`, `alm-defect-query` -> `defect-alm-query`
- `docupedia-read` -> `docupedia-download`; SKILL.md rewritten (download/KB-save focus, env vars, rate-limit & children-macro traps); removed stale `scripts/__pycache__`

Rewrites (per the new `skill-writer` conventions: English, concise, no Obsidian wording):
- `br-note`, `defect-note`, `br-download`, `br-analyze`, `defect-analyze`: note folders referenced only via the env vars `BR_FOLDER` / `DEFECT_FOLDER` (notes are storage-agnostic)
- `br-jira-query`, `defect-alm-query`: renamed and rewritten per the same conventions
- `br-download`: wording fix in step 4 — note skeleton creation is described as "following the br-note skill's template" instead of "via the br-note skill" (layering rule: skills do not call other skills; behavior unchanged)
- De-Obsidian sweep (env-var-configured folders only, no tool-specific wording): `docupedia-download`, `sap-error-explain`, `kb-search` SKILL.md files; `work-list.js` / `work-analyze.js` descriptions & prompts; README (kb-search row, Quick Start env note)

New:
- Added `skill-writer`, a meta-skill for writing/rewriting skills: unifies skill format rules (English, concise, two-field frontmatter), naming rules (shared prefix per task type), and a mandatory sync checklist (CHANGELOG / env vars / gitignore / sample files / cross-references)
- Added `kb-search` + `kb/kb_search.py`: local vector semantic search & KB Q&A over the knowledge base root `$KB_VAULT` (local Qwen3 embedding, corpus stays local)

### Workflows
- `my-work.js` -> `work-list.js` (log-level note sync only) + new `work-analyze.js` (five-step BR/defect analysis); hardcoded skill paths updated for all renames (logic unchanged); `kb-qa.js` workflow removed (superseded by the `kb-search` skill)

### Docs
- CLAUDE.md and agent definitions (`abaper`, `clerk`) rewritten in English (concise, normative)
- README rewritten in English and aligned with the actual repository state (2 agents, 19 skills, 3 workflows; fixed stale skill list and `.mcp.example.json` filename)

### Env vars (⚠️ update local `.env.json` accordingly)
- `OBSIDIAN_BR_FOLDER` -> `BR_FOLDER`, `OBSIDIAN_DEFECT_FOLDER` -> `DEFECT_FOLDER`
- `OBSIDIAN_VAULT` -> `KB_VAULT` (storage-agnostic name; consumers: `kb/kb_search.py`, `kb-search` skill, README; local `.env.json` already renamed)
- `DOCUPEDIA_FOLDER` unchanged

### Other
- `.gitignore`: added `kb/.venv/`, `kb/index/`, `kb/__pycache__/`
- Cross-references updated for all renames: README skills table, `kb/kb_search.py` comment, `kb-search` / `sap-error-explain` SKILL.md

## [v1.1.0] - 2026-09-14

### Skills
- 新增 Jira(Track & Release) integration. jira-query. 使用环境变量 JIRA_BASE_URL, JIRA_USERNAME, JIRA_TOKEN
- 新增 MF ALM integration (skill alm-defect-query, 2026-10-21 由 alm-defects 更名), 实现读取 defect, 添加 comments 等操作. 使用环境变量 ALM_BASE_URL, ALM_CLIENT_ID, ALM_CLIENT_SECRET, ALM_DOMAIN, ALM_PROJECT, ALM_USER.
- 新增 docupedia-read, 读取 docupedia 内容, 转换为 md 文件 保存到 docupedia 目录.

### Workflows
- tr-ckeck: 读取 SAP 系统内部 TR 包含的 objects, 用于跨系统比较.
- kb-qa: (已改写为 skill obsidian-kb) 信息检索流程, 用户提出知识性问题, 先读取项目内 docupedia 内容, 再根据环境变量 OBSIDIAN_KB_FOLDER 读取 Obsidian 知识库目录 6.EWM Trade Docupedia, 未命中则通过网络搜索查找.
- my-work: (2026-10-21 改名并简化为 work-list) 工作检查. 拉取 Jira 未完成 BR 与 ALM 未 closed defect, log 级同步到 Obsidian 笔记 (只追加 log 行, 缺失则创建骨架); 章节分析与回写拆分到 work-analyze workflow.

### Other Tools
- 项目目录新增 .env.json 文件用于保存和管理本项目所使用的环境变量, 可替代操作系统上的用户层级环境变量配置. 必须使用 px_claude_sap.bat 启动 claude 才会注入.


## [v1.0.0] - 2026-09-14

### Skills（`.claude/skills/`）
- **合并 4 个 EWM skill 为单一 `sap-ewm`**：`sap-ewm-business-data-query`、`sap-ewm-replenishment`、`sap-ewm-physicalinventory`、`sap-ewm-qm-defect` -> `sap-ewm/`
  - SKILL.md 精简到约 30 行，只作索引与通用守则；四块流程细节全部下沉到 `references/`（5 个 reference 文件原样迁移，内容未改）
- **同步更新引用**：`abaper.md`（2 处）、`abap-test-verify`、`sap-abc-reclassification`、`CLAUDE.md`（工具节）、`README.md`（skills 清单 11 -> 8 个）

## [v0.1.0] - 2026-08-16

- **版本号**：v0.1.0
- **提交人**：HU Kenny (BD/PTD-I2D2) `<ukh1sgh@bosch.com>`
- **时间**：2026-08-16
- **提交信息**：补齐全模块顾问；skill 统一 `sap-XX-*` 命名；新增 Skill-Agent 索引同步规则；精简全量 agent 文档；新增 README

### Agents（`.claude/agents/`）
- **新增 5 个模块顾问**：`sap-mm-function-consultant`（采购/库存）、`sap-sd-function-consultant`（销售/交货/开票）、`sap-pp-function-consultant`（生产计划/BOM/MRP）、`sap-fi-function-consultant`（财务会计）、`sap-co-function-consultant`（管理会计）
- **重命名**：`ewm-function-consultant.md` -> `sap-ewm-function-consultant.md`（统一 `sap-` 前缀）
- **clerk.md 新增「Skill-Agent 索引同步规则」章节**：6 个子节
  - skill 归属判定（模块专属/跨模块通用/技术工具/业务数据查询四类）
  - 新增 skill 的强制同步动作
  - 重命名 / 删除同步（Grep 全量排查）
  - 索引与正文一致性自检清单
  - 不擅改 frontmatter
  - 新增 agent 的 skill 索引预置（与新增 skill 规则对称）
- **精简全量 agent 文档**（信息无损）：删冗余引导句、合并重复 SAP Note 提示、去重开篇自我介绍；abaper/tester/code-reviewer 的 🔴 授权红线一字保留
- **修正 EWM 顾问索引不一致**：补回漏挂的 `br-write-ps`；`sap-note` / `sap-note-search` 配对

### Skills（`.claude/skills/`）
- **新增**：`sap-basic-data-query`（SAP 系统通用知识库，跨模块共享）
- **重命名（统一 `sap-` 前缀）**：
  - `ewm-table-query/` -> `sap-ewm-business-data-query/`（SKILL.md + 2 个 references）
  - `ewm-qm-defect/` -> `sap-ewm-qm-defect/`（SKILL.md + 1 个 reference）
  - `ewm-replenishment/` -> `sap-ewm-replenishment/`（SKILL.md + 1 个 reference）
- 调整 `abap-adt-write` / `abap-test-verify` / `br-write-ps` / `sap-note` 等多个 SKILL.md 口径

### 根文件与配置
- **新增**：`README.md`（项目说明文档）
- **新增**：`px_claude_sap.bat`（替代 `px_claude_EWM.bat`，启动脚本改名适配全模块）
- **删除**：`CLAUDE - Copy.md`、`px_claude_EWM.bat`（废弃副本与旧名脚本）
- 修改 `.mcp.json.example.txt`、`.gitignore`、`CLAUDE.md`、`.claude/settings.json`

---

## [v0.02] - 2026-08-15

- **版本号**：0.02
- **提交人**：HU Kenny (BD/PTD-I2D2) `<ukh1sgh@bosch.com>`
- **时间**：2026-08-15
- **提交信息**：新增变更记录与 Git 指南；修正 mcp 示例路径

### 变更内容
- 新增 `CHANGELOG.md` - 变更记录文档
- 新增 `GIT-GUIDE.md` - 简明 Git 操作指南
- 修改 `.mcp.json.example.txt` - mcp 入口路径 `index.js` -> `dist\index.js`

---

## [Initial] - 88ba499

- **版本号**：0.01 - 88ba499
- **提交人**：HU Kenny (BD/PTD-I2D2) `<ukh1sgh@bosch.com>`
- **时间**：2026-08-14 23:03:16
- **提交信息**：Initial

建立项目骨架，共 49 个文件、净增 2118 行。

### Agents（`.claude/agents/`）
- `abaper.md` - ABAP 开发
- `clerk.md` - 文档撰写
- `code-reviewer.md` - 代码审查
- `ewm-function-consultant.md` - EWM 功能顾问
- `tester.md` - 测试验证

### Skills（`.claude/skills/`）
- `abap-adt-write/` - ABAP 对象创建/修改/激活
- `abap-code-review/` - ABAP 代码审查
- `abap-test-verify/` - ABAP 测试验证
- `br-write-ps/` - BR 文档 PS 部分
- `ewm-qm-defect/` - EWM 质量缺陷
- `ewm-replenishment/` - EWM 补货
- `ewm-table-query/` - EWM 表查询
- `mcp-adt-pitfalls/` - mcp-abap-adt 坑
- `sap-note-search/` - SAP Note 检索
- `sap-note/` - SAP Note 获取（含 `get_sapnote.ps1` + 24 个缓存 Note）

### 项目配置与根文件
- `.gitignore` - 忽略本地个人配置
- `.mcp.json.example.txt` - MCP 接入示例
- `CLAUDE.md` - 项目主指令
- `px_claude_EWM.bat` - Claude 启动脚本
- `px_cmd_here.bat` - 当前目录开 cmd

---

## 备注

- CHANGELOG.md 曾于 v0.02 后的「完善 git toolbox」提交（b8ce0d0, 2026-08-15）中误删，v0.1.0 据原版格式重建并补齐。
