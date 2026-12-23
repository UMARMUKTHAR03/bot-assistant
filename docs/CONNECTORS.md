# Plugins and skills

The hosted Oxygen catalog is an independent informational directory. Unavailable entries do not connect to their publishers, accept provider credentials, or imply endorsement. Only configured Oxygen tools operate on the hosted service. In a trusted loopback-only **local installation**, pick a supported service in Plugins. These optional read-only tools accept an existing provider access token locally. Use a short-lived credential scoped to the operation below. The browser sends it directly to the provider when you press **Connect and read** or **Refresh**. The result stays in the dialog and is not automatically added to a conversation.

| Service | Provider permission | Action |
| --- | --- | --- |
| Google Drive | `https://www.googleapis.com/auth/drive.metadata.readonly` | List up to ten file names |
| Gmail | `https://www.googleapis.com/auth/gmail.labels` | List mailbox labels |
| Google Calendar | `https://www.googleapis.com/auth/calendar.readonly` | List calendars |
| Outlook Email | Microsoft Graph delegated `Mail.ReadBasic` | List ten recent subject lines |
| GitHub | Fine-grained token with metadata read access to selected repositories | List ten recently updated repositories |

For Google, enable the corresponding API in a Google Cloud project and use its authorized OAuth client to issue an access token. For Microsoft, use a registered Entra client authorized for the delegated permission above. A provider or organization may require administrator consent. OAuth client registration, consent redirects, automatic refresh and revocation are not built in. Do not paste account passwords, refresh tokens, or client secrets. **Disconnect**, reloading, or closing this tab clears the in-memory credential. Revoke access in the provider’s account settings. Other directory entries marked unsupported have no provider access.

On a trusted loopback-only local installation, the settings dialog also supports a Slack incoming webhook. Create the webhook in your Slack app for a specific channel. The webhook grants posting permission. Configure it in model and API settings, then use the Slack plugin to send a message. Revoke the webhook from Slack when no longer needed.

**Plugins → Skills** installs editable instructions in your own database. Enabled instructions are appended to ordinary chat and call requests. Temporary chats exclude personalization. Skills cannot grant access to external services or run arbitrary code. Use **Run in new chat** to apply an installed skill to specific input.
