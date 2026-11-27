# Data migration and recovery

## Work on copies

Use a new data directory for migration testing and keep the original hosted export, donor SQLite and Navigator export. The supplied donor source ZIPs contain code, so owner records must come from their respective systems.

| Source | Input | Result |
| --- | --- | --- |
| Hosted hub | v1 JSON export with records and payloads | Preview creates, updates, skips and rejects. Unrecognized workspace records remain archived. Legacy project keys become aliases. |
| Google Tasks | Tasks Mirror CSV/TSV, including List ID and original account label | Dated Google-owned task snapshots. Local planning overlays preserve priority, lane and separate estimate. |
| Task Bridge | A:J or A:M draft queue CSV/TSV with blank G:I | Reviewable local command drafts. A processed row must be reconciled at its source. |
| Noera Navigator | Version 3 workspace backup JSON from the profile holding originals | Knowledge topics, linkable notes, book/page fields, paper progress, original topic/record IDs and broken-link warnings. |
| Nebula Local 0.20.0 | Copied runtime directory with state.sqlite3 and optional owner-identity.json and identity-history | Mapped project/world scopes and native donor memory/creative revisions, plus documents, conversation and identity. Source database retained separately for unsupported tables. |

For hosted, Tasks and Navigator files, use Inbox & handoffs → Preview import. Compare the current and proposed values. Select explicit rows, including any new project mappings they require, then apply. Selected rows apply in deterministic order and each outcome appears in the operation result. Replaying an already-identical row is a skip. Stale or conflicting rows require another review. Managed office imports preserve original source values and use the donor’s already-net minutes to avoid a second subtraction. Uncertain or open historical time is kept for manual review. Legacy manual time remains inspectable among archived imports.

For the donor, stop its writers before making the input copy. Use its consistent SQLite backup command or preserve its actual closed data folder, including its owner identity then and its history. Its code directory and its actual user data home can differ. Run these examples in PowerShell or Command Prompt from the extracted release directory.

~~~powershell
py -3 app.py donor-preview "C:\Example\Copies\Nebula old"
py -3 app.py donor-copy "C:\Example\Copies\Nebula old" "C:\Example\NebulaExecutiveDesk\data-review"
.\start-nebula.cmd --data-root "C:\Example\NebulaExecutiveDesk\data-review"
~~~

Donor copy preview reports mapped and unmapped table counts and the presence of owner identity. It cannot reconcile unrelated records against an already-populated workspace. Review the new standalone destination before opening it as your active desk. The retained donor SQLite copy is an archive. Keep a separate protected copy if that history matters.

## Back up and restore

~~~powershell
.\backup-nebula.cmd --data-root "C:\Example\NebulaExecutiveDesk\data" "C:\Example\Backups\Desk-2026-11-26.zip"
py -3 app.py restore "C:\Example\Backups\Desk-2026-11-26.zip" "C:\Example\Restore\desk-review"
.\start-nebula.cmd --data-root "C:\Example\Restore\desk-review"
~~~

The backup uses SQLite's online backup API to capture a coherent database with clock, receipts, record revisions, active policy and imported text. It includes a digest, counts and sanitized config. The Windows token and desktop client secret are excluded. If the donor migration retained a separate SQLite archive, include that archive in the protected source copies you keep independently of the portable desk backup. Put backups on a separate protected device if recovery from drive loss is required. Restore opens a new directory only and verifies the database SHA-256, integrity and counts. Re-enter optional Drive credentials and file mappings as needed.

## Upgrade and rollback

For schema 1 backups, run the following into a new path that does not exist.

~~~powershell
py -3 app.py upgrade "C:\Example\Backups\Desk-before.zip" "C:\Example\NebulaExecutiveDesk\data-v2"
.\start-nebula.cmd --data-root "C:\Example\NebulaExecutiveDesk\data-v2"
~~~

Version 1.0.0 starts schema 2, never upgrades an older working database in place, and accepts a schema-2 backup directly. Review projects, notes, receipts, task identity and clock totals on the copy. Approve the config pointer switch once the result matches. For rollback, open the untouched old release with the untouched old data or a restore of its own backup. Back up the new workspace before rolling back so post-upgrade changes can be reconciled.

Windows timestamps are saved in UTC. Browser formatting applies America/Chicago including CST and CDT. Internal office value is derived from integer elapsed milliseconds at $45/hour. Installed model weights, Chrome browser-profile state, owner Drive files and external Tasks are outside the backup.
