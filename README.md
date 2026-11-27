# Nebula Executive Desk

Bladed Bolt Local is the Windows edition of the Nebula Executive Desk. Run `start-nebula.cmd` to open the desk in your browser. The app runs on your PC and keeps its working records in a local data directory.

- [Windows setup](README_START_HERE.md)
- [Release notes](RELEASE_NOTES.md)
- [Backups, upgrades, and rollback](DATA_MIGRATION_AND_RECOVERY.md)
- [Source attribution](ATTRIBUTION.md)

## How updates reach the desk

Develop and review source changes in GitHub. Package an approved version as a complete Windows ZIP, then transfer the ZIP to the PC. Back up the current desk, extract the new release beside the previous version, and test against a copy of your data before switching.

Keep personal settings, live records, backups, and credentials outside the source checkout.

The public source omits owner-specific document links and guide provenance paths. Existing local installations and their records retain those references.
