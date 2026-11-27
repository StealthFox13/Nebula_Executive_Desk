# Bladed Bolt Local 1.0.0

Bladed Bolt Local is a single-owner Windows application for the Nebula Executive Desk. It starts a Python server at a loopback address and opens your browser. Projects, notes, office time, task review, memory and paper compendia work with Drive and Ollama disabled.

## Start on Windows

1. Extract the entire ZIP into a folder of your choice. Keep the files together. The proposed release folder is C:\Example\NebulaExecutiveDesk\releases\1.0.0.
2. Use Python 3.11 or newer. The release has no pip, Node, frontend build or CDN runtime dependencies. A fresh computer may need an internet connection to get Python. Ollama and the model are separate, optional installations with their own first-install downloads.
3. Run **start-nebula.cmd**. The console prints the actual loopback address. Leave it open while working. Ctrl+C stops the desk. Closing a tab does not clock you out.
4. To choose a custom data folder, copy config.example.json to config.json next to app.py and set its data_root value to "C:\\Example\\NebulaExecutiveDesk\\data". A configured unavailable drive stops startup. Without config.json the app uses %LOCALAPPDATA%\BladedBoltLocal\data. Data can sit outside the release directory so replacing code does not replace state.
5. Run **diagnose-nebula.cmd** for Python, Windows, SQLite, free space, database integrity and observed Ollama model tags. Run **backup-nebula.cmd** for a local portable snapshot. Supply --config or --data-root consistently across all three launchers if you override the defaults.
6. Run **py -3 verify_release.py** from the extracted directory to verify the payload against SHA256SUMS.json.

The browser works without internet after setup. Local assets are inside the ZIP. The program uses 127.0.0.1 only. The requested port defaults to 7789. If a listener already owns it, the launcher reports a newly assigned loopback port. Keep runtime SQLite off file-sync folders. Preserve your existing source files and Ollama model storage.

## Use the desk

- **Areas & projects / Worlds**. Create records, choose a classification and area, set sort order, and archive or restore. Old titles stay in the alias history. Select the current context from the header.
- **Context Vault / Nebula Chat**. Import UTF-8 TXT or Markdown up to 128 KiB per file. Select source and memory references for the current project. Expand or close chat without losing the browser draft. Select an installed model and send. A completed answer keeps its reference IDs and revisions with the conversation.
- **Tasks & planning**. Import a dated Tasks Mirror CSV/TSV using the original Google account label. Priorities and lanes are local planning controls. Create Task Bridge commands in **Inbox & handoffs**, review each command, then select records for A:M export. Treat preview commands and any QROW reference as potentially consequential if later pasted into the running Apps Script.
- **Time & value**. Clock in, start or end breaks, then clock out. Use additional minutes only for non-working time outside recorded breaks. Notes and deductions can be corrected with history. Time is displayed in Central Time. The dollar amount is internal office value at $45/hour.
- **Knowledge**. Save topics, references and paper progress. Browse the Navigator guide catalog and download printable HTML for a guide session, a saved topic or the index. Open HTML in your browser and print or save as PDF. Import existing Navigator topics and notes from the version 3 JSON backup.
- **Connections & settings**. Check Ollama, Drive and Navigator readiness. For Navigator, configure a local allowed_root and a relative HTML entry_file in config.json. The button opens the existing app as a separate file URL with its original browser storage behavior.
- **Third Brain Protocol**. Reference metadata starts at 2.0.0-rc.1, review_candidate. The working policy is provisional in a new workspace. Admitting a different policy is an explicit local decision. Existing donor policies can be carried forward by the copy migration.
- **Static Collective Systems**. Fractal Memory and Storyship have direct interfaces. Studio, Librarian and Dream use the Advanced command panel inside a World. A record reaches canon only through explicit author approval.

## Set up Google Drive only if you need it

See DRIVE_SETUP.md for the Desktop OAuth client, account and folder mapping, authorization and disconnect. Google Tasks and the Bridge Sheet remain external authorities. This release has Task Bridge exports and snapshot imports. It does not submit commands or install Apps Script.

## Recovery and verification

See DATA_MIGRATION_AND_RECOVERY.md for hosted JSON, Navigator and donor SQLite/identity migration, backup, restore, schema upgrades and rollback. Read VERIFICATION_REPORT.md for real Windows, browser and Ollama evidence and pending live checks. ATTRIBUTION.md identifies the supplied assets and adapted components. The executable package belongs in local storage. Keep durable release notes, decisions and handoffs in the project's designated records.
