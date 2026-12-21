# Spec Delta

## ADDED Requirements

### Requirement: User-Selected Backup Directory Paths
The backup service SHALL accept any writable backup directory path through `OUTWALL_BACKUP_DIR`, including absolute paths, paths with spaces, and home-relative paths starting with `~`, so operators can write snapshots to a local folder or an operating-system-synced folder such as iCloud Drive.

#### Scenario: Home-relative backup directory is expanded
- **WHEN** settings set `OUTWALL_BACKUP_DIR` to `~/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups` with a writable test home directory
- **THEN** settings MUST resolve `~` to that home directory while keeping the spaces, and a snapshot MUST be written into the resolved directory

#### Scenario: Snapshot works in a backup directory path with spaces
- **WHEN** the configured backup directory path contains spaces and is writable
- **THEN** the backup service MUST create the directory if needed and write the verified single-file snapshot there without path splitting errors

#### Scenario: Unwritable or unavailable backup directory is isolated
- **WHEN** the configured backup directory cannot be created or written, such as an unavailable iCloud Drive folder
- **THEN** the worker MUST log the error, leave no partial final snapshot, keep existing snapshots, return without stopping, and retry on later polls
