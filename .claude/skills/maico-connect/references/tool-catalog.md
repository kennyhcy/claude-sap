# Tool Catalog (verified 2026-11-24)

Live source of truth: `node bin/maico.mjs connection tools <connectionId>`. Parameters marked `*` are required. All write/send/delete tools listed here require user confirmation before invocation (see SKILL.md).

## outlook-mail (connectionId b326818f-cb8a-4c2b-b228-4b1aa4b53c14)

| Tool | Parameters (`*` required) | Notes |
|---|---|---|
| outlook_mail_list_inbox | top (1–50, default 10) | newest first |
| outlook_mail_list_messages | folderId, top, skip, filter | any folder |
| outlook_mail_search | query*, folderId, top | |
| outlook_mail_list_attachments | messageId*, top, nextPageLink | |
| outlook_mail_download_attachment | messageId*, attachmentId* | base64 in JSON |
| outlook_mail_read | messageId*, includeHeaders, includeHtml, includeAttachments, attachmentTop | |
| outlook_mail_send | to* (array), cc, bcc, subject*, body*, contentType, attachments | write |
| outlook_mail_reply | messageId*, comment*, confirmSend* | write |
| outlook_mail_forward | messageId*, to*, comment | write |
| outlook_mail_draft | to*, cc, bcc, subject*, body*, contentType, attachments | write (creates draft) |
| outlook_mail_add_attachment | messageId*, attachment* | write |
| outlook_mail_create_reply_draft | messageId*, replyAll, to | write (creates draft) |
| outlook_mail_create_forward_draft | messageId*, to | write (creates draft) |
| outlook_mail_send_draft | messageId*, confirmSend* | write |
| outlook_mail_mark_read_state | messageId*, isRead* | write |
| outlook_mail_move | messageId*, destinationId* | write |
| outlook_mail_delete_message | messageId*, permanent, confirmDelete* | write |
| outlook_mail_empty_deleted_items | confirmDelete* | write |
| outlook_mail_list_folders | — | read |
| outlook_mail_create_folder | displayName*, parentFolderId | write |
| outlook_mail_delete_folder | folderId*, confirmDelete* | write |
| outlook_mail_list_categories | — | read |
| outlook_mail_create_category | displayName*, color* | write |
| outlook_mail_delete_category | categoryId*, confirmDelete* | write |
| outlook_mail_set_categories | messageId*, categories* | write |

## teams (connectionId 970a5c35-3fe9-4a98-b7dc-311236b0931f)

| Tool | Parameters (`*` required) | Notes |
|---|---|---|
| teams_list_unread_chats | top, nextPageLink | read |
| teams_list_unread_messages | top, nextPageLink, chatId*, lastMessageReadDateTime, includeSystemEvents | read |
| teams_list_messages_since | since*, until, chatIds, mentionsOnly, maxChats, maxMessagesPerChat, includeOwnMessages, includeBotMessages, includeSystemEvents | read |
| teams_find_people | names*, maxChats | read |
| teams_create_chat | recipient*, membersAreInTenant* | write |
| teams_create_group_chat | memberIds*, topic, membersAreInTenant* | write |
| teams_list_chats | top, nextPageLink | read |
| teams_resolve_chat | topic, keywords, participantNames, includeSelfChat, top, nextPageLink | read |
| teams_get_chat_members | chatId* | read |
| teams_list_chat_messages | chatId*, top, nextPageLink, previewOnly, includeSystemEvents | read |
| teams_fetch | chatId*, messageId | read (single message) |
| teams_get_message_image | chatId*, messageId*, hostedContentId* | read |
| teams_validate_write_target | chatId, path | read (pre-send check) |
| teams_send_chat_message | chatId*, content*, contentType, mentions | write |
| teams_send_chat_message_with_file | chatId*, fileName, contentBase64, driveId, itemId, content, contentType, mentions | write |
| teams_reply_to_message | chatId*, messageId*, content*, contentType, mentions | write |
| teams_add_message_reaction | chatId*, messageId*, reactionType* | write |
