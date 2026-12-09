# Chrome side panel WebSocket

Uses the shared Web UI namespace with session authentication and CSRF. A
connection may attach one existing chat to the Chrome tab shared by the
sidebar. Attachment requires the chat's Chrome Browser location and current
Browser tool access. Result delivery requires the same socket, chat, share,
and pending operation. Disconnect or detach releases the share and settles
pending requests. No credential or code exchange is involved.
