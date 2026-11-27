# Optional Google Drive setup

1. In a Google Cloud project you control, enable Drive API, configure the OAuth consent audience, and create an **OAuth client of type Desktop app**. If the consent screen is in testing, add the intended Google account as a test user. Google Workspace policies and OAuth verification rules may limit authorization. The primary instructions are Google's [desktop OAuth guide](https://developers.google.com/identity/protocols/oauth2/native-app) and [Drive scope list](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).
2. Copy config.example.json to config.json next to app.py. Configure the Desktop client ID and client secret from your downloaded credential file. Keep the config file private. OAuth refresh tokens are held separately in the current Windows user's Credential Manager. The app uses a short-lived loopback callback with state validation and PKCE. The Google Cloud Desktop client secret is a client application field, not the stored refresh token.
3. Set drive.enabled to true and add explicitly named accounts. Under folders, use Google folder IDs and optionally project/world IDs. Use the same scope ID that appears in the project's record revision history or the browser Context select option value. An empty scope maps sources to Shared desk. An empty folders array allows bounded discovery across the authorized user's Drive, so prefer concrete folders when the search boundary matters.

Example Drive section for config.json

~~~json
"drive": {
  "enabled": true,
  "refresh_minutes": 15,
  "cache_cap_bytes": 5368709120,
  "accounts": [
    {
      "label": "Personal",
      "client_id": "REPLACE_WITH_DESKTOP_CLIENT.apps.googleusercontent.com",
      "client_secret": "REPLACE_IN_PRIVATE_CONFIG",
      "folders": [{"id": "GOOGLE_FOLDER_ID", "scope": ""}]
    }
  ]
}
~~~

4. Restart Bladed Bolt, open **Connections & settings**, then click **Authorize** for the account and follow the Google link. Select the intended Google account. Return to the desk and refresh status. A mapping is bound to the Google-returned account principal. Use distinct labels for different actual accounts. ChatGPT's connections cannot be reused.
5. When authorized, the app polls while the windowed application server is running. The default is every 15 minutes, with bounded retries after network failure. The manual Refresh button requests the same worker. It reads Google change checkpoints and reconciles the selected folder trees each cycle so moves and revocations can be detected. Prior cached content is available while offline and the Connections view shows an error or stale state. There is no scheduled service.
6. **Disconnect** requests Google revocation and removes the Windows credential. Cached snapshots remain local. If remote revocation fails, revoke the application in your Google account settings. To stop reads without revoking, set drive.enabled to false and restart.

## Scope and cache boundaries

The adapter needs read-only access to existing arbitrary files in owner-selected folders. Google grants drive.readonly at account level. Folder mappings narrow the app's enumeration and caching, rather than Google consent itself. This app performs no Drive write. Do not authorize an account if that consent scope is too broad for the use. Context Vault imports remain available.

Docs export as plain text. Sheets export as first-sheet CSV. Slides export as PPTX and the adapter extracts slide text. Drive binaries are limited to supported UTF-8 text types and filenames. Shortcuts are marked unsupported and can be mapped through their original location. PDFs, images and arbitrary binary Office files are outside extraction scope. A cache file is limited to 1 MiB before extraction. The configured cache cap limits active text for each account and is separate from historical snapshots/backups on disk. An account refresh caps discovery at 600 files and each mapped tree at 100 folders. A scoped mapping may target a shared-drive folder the account can access. A partial search is surfaced as an error.

Google references for [change checkpoints](https://developers.google.com/workspace/drive/api/guides/manage-changes) and [export formats](https://developers.google.com/workspace/drive/api/guides/ref-export-formats).
