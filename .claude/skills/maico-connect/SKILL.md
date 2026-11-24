---
name: maico-connect
description: Read and write Microsoft Outlook mail and Teams chats through the MAICO cloud connectors via the bundled maico CLI (bin/maico.mjs). Use when the user asks to search/read/send/reply/forward email, list mail folders, or find/read Teams chats and messages, or send Teams messages. Also covers first-time setup on a new machine (maico auth login browser flow).
---

# MAICO Connect (Outlook Mail & Teams)

Access the user's Outlook mailbox and Teams chats through the MAICO backend (https://maico.apac.bosch.com/api). The MAICO cloud service holds the Microsoft Graph OAuth authorization (granted once via the MAICO desktop app), so this skill works inside corporate networks where direct Graph/agent365 MCP access is blocked by Conditional Access. All calls go through the self-contained CLI in `bin/maico.mjs` (single bundled Node file, ~8 MB, needs only `node` on PATH).

## Setup (first use on a machine)

Credentials live in `~/.config/maico-cli/config.json` and are **per-user, per-machine** — they do not transfer with the skill folder. Check first, log in only if missing:

```bash
node "<skill dir>/bin/maico.mjs" auth whoami
```

If `No credential found`, run the device flow and follow the printed URL/code (browser sign-in with the MAICO account, i.e. the same account as the MAICO desktop app):

```bash
node "<skill dir>/bin/maico.mjs" auth login --no-browser --name "<device label>"
```

The user opens the printed `verification_uri`, enters the one-time `user_code`, and authorizes. On success the CLI stores the session and prints the signed-in user. Sessions expire eventually; the symptom is an auth error from `whoami`/`connection` commands — rerun `auth login`.

No CA certificates or proxy variables are needed: the MAICO backend is an internal Bosch host with a public-CA certificate. If HTTPS fails, check corporate proxy env vars (`http_proxy`/`https_proxy`) — Node fetch does not honor lowercase proxy vars; set `NODE_USE_ENV_PROXY=1` plus uppercase `HTTPS_PROXY` if a proxy is required.

## Connections and IDs

The two connector instances are identified by connection IDs (visible via `connection list`, matched here by connector title). They are stable per user account but were verified on this machine — re-verify with `connection list` on a new machine:

- **outlook-mail** — connectionId `b326818f-cb8a-4c2b-b228-4b1aa4b53c14` (connector `a9ca58fe-6e6a-4ad2-808a-1b5d2d609d05`, title = user email)
- **teams** — connectionId `970a5c35-3fe9-4a98-b7dc-311236b0931f` (connector `4f3520dc-dd2d-4003-9bb8-3e565fd341a0`)

```bash
node "<skill dir>/bin/maico.mjs" connection list          # verify IDs + logged-in state
node "<skill dir>/bin/maico.mjs" connection tools <id>    # live tool list with input schemas
```

## Invocation

```bash
node "<skill dir>/bin/maico.mjs" connection call <connectionId> <tool> --args '<JSON>'
```

- Output is a single JSON document on stdout; parse it (errors also come back as JSON).
- Read the full tool catalog — names, parameters (`*` = required), guards — in `references/tool-catalog.md` before composing calls; never guess parameter names (the backend validates strictly, `additionalProperties: false`).
- If unsure of a parameter's exact name/type, run `connection tools <id>` and read the live schema.

## Read operations (no confirmation needed)

Typical flow for mail: `outlook_mail_list_inbox` (top ≤ 50) or `outlook_mail_search` (query, e.g. from/sender or keyword) → `outlook_mail_read` (messageId, set `includeHeaders`/`includeAttachments` as needed) → `outlook_mail_list_attachments` / `outlook_mail_download_attachment` if required. Use `outlook_mail_list_folders` + `outlook_mail_list_messages` for non-inbox folders.

Typical flow for Teams: `teams_list_chats` / `teams_resolve_chat` (topic, participantNames) to get a chatId → `teams_list_chat_messages` or `teams_fetch` (single message) to read. `teams_list_unread_chats` / `teams_list_unread_messages` for unread only; `teams_get_chat_members` for participants.

## Write operations (user confirmation mandatory)

Sending, replying, forwarding, moving, deleting, and anything that posts to Teams **must not be called without showing the user the exact content and recipient and getting explicit approval** — same convention as ABAP writes. Two-layer guard:

- **Mail sends**: draft tools (`outlook_mail_draft`, `outlook_mail_create_reply_draft`, `outlook_mail_create_forward_draft`) then `outlook_mail_send_draft` with `confirmSend: true`; direct `outlook_mail_send`/`outlook_mail_reply`/`outlook_mail_forward` exist but keep the confirm step with the user.
- **Mail deletes/moves**: require `confirmDelete: true` / destination review.
- **Teams sends**: `teams_send_chat_message`, `teams_reply_to_message`, `teams_send_chat_message_with_file` — show the drafted text and target chat first.

## Limits

- Attachments: `outlook_mail_download_attachment` returns base64 in JSON — large attachments bloat context; prefer downloading to a file under the session `workfolder/` and reporting the path.
- Results come from the Microsoft Graph API behind the MAICO service; propagation of read state or folder changes may lag the desktop Outlook client.
- This skill does not manage the MAICO platform itself (workspaces, sessions, artifacts) — that is the maico-platform plugin's own skill, out of scope here.
