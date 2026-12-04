# private/

Everything in this directory except this README is ignored by Git. The repository's origin is public, so local-only sensitive material goes here (or outside the repository entirely).

Belongs here:

- Full flash backups and any flash read-back. A backup of a board that ran Meshtastic or MeshCore holds its private keys, channel secrets and configuration.
- Raw serial captures. Boot logs can include chip identifiers and, from other firmware, configuration or messages.
- Device identity notes: MAC addresses, chip IDs, the serial adapter's serial number.
- Configuration exports and credentials of any kind.

Suggested layout (create as needed):

```text
private/
├── backups/<board>/<YYYY-MM-DD>-<label>/     # flash images + SHA-256 + notes
└── evidence/<experiment>/<YYYYMMDD-HHMMSS>-<variant>/   # serial logs, read-backs
```

Rules:

- Never copy files from here into tracked paths, issues, PRs or upstream reports. Promote only sanitized summaries: `RESULT` lines, checksums of synthetic test data, versions.
- Git ignoring this directory is not a backup. Keep a second copy of irreplaceable backups elsewhere, and treat that copy as sensitive too.
- A file that Git already tracks stays tracked even if it is later ignored. Check `git status` and the staged diff before committing.
