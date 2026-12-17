# Changelog

## 0.2.1

- Tested optional extraction on Windows with Ollama 0.40.22 and Qwen2.5 1.5B. Added a repeatable check with fictional data.
- Check rent and period against the alert. Remove unsupported links and leave uncertain bills, deposits and commute times unknown. Review remains mandatory before import.
- Allow up to four minutes for a response on slow starts. Explain missing models, connection failures and timeouts separately. Users can stop waiting without saving anything.
- Put AI extraction at the top of Import when enabled. Ask before replacing existing preview text.

## 0.2.0

### Using RoomAgent

- Start from the Windows launcher or pass `--open` to open the dashboard in a browser.
- Search by room, area or notes. Filter by match status and see the number of results.
- Edit a listing without losing its enquiry, reply or viewing. Save an edited draft before recording a manual send.
- See viewing appointments and busy times together. Edit an existing appointment with its current time and duration filled in.
- Import a UTF-8 file, correct a reported row and retry. Download a backup containing the whole workspace.
- Choose from eight currency labels. Fresh workspaces have no preset preferred or excluded areas.

### Fixes

- Saved non-ASCII text reopens correctly on Windows. UTC works without a time zone database.
- Weekly rent uses decimal arithmetic. Area filters distinguish similar postcodes such as EH5 and EH50.
- Import checks recognise duplicate headers, invalid columns, ragged rows and malformed links. Duplicate detection preserves case in link paths and queries.
- Busy times are checked against existing viewings as well as the reverse.
- Unsaved dialog changes trigger a warning on close. The server rejects stale browser edits, checks for changes to the workspace file between saves and rolls back failed writes.
- Buttons have visible keyboard focus and listing-specific names. Errors are announced within the active dialog.

### For contributors

- Separated the local workspace from HTTP handling. Added rule and integration tests, a contribution guide, a bug report template and a cross-platform GitHub Actions workflow.
- Preserved the original MIT licence. The [upgrade guide](README.md#back-up-or-upgrade) explains how to try an existing v0.1 workspace safely.
