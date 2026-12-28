# Share an empty memory layout

**Only the empty template is intended for sharing.** Use an installed copy of Assi Local. The module needs only the Python standard library. It does not discover a profile, contact a network service, import memory, or change the source file.

```sh
assi-local --privacy template
```

Running `assi-local --privacy` without a subcommand prints the same JSON. The layout lists six categories and four tables. Records, revisions, metadata and forgotten keys are all empty. No current time, file location, record count or input identifier is included.

## Check a copy and discard every value

This optional step produces exactly the same empty JSON. Choose one explicit, local, regular file. Use a separate copy and keep it private. Avoid symbolic links, hard links and paths containing `..`. Never redirect output to the source file.

```sh
assi-local --privacy sanitize --json sample.json
assi-local --privacy sanitize --jsonl sample.jsonl
assi-local --privacy sanitize --sqlite-copy isolated-copy.sqlite3
```

Use a UTF-8 JSON object or array up to 16 MiB, or a UTF-8 JSON Lines file with one object per nonblank line and at most 1 MiB per line. The tool discards unknown fields too.

For SQLite, provide a closed, standalone snapshot. The tool checks the first 100 bytes and the file size without connecting to SQLite. It rejects the standard installed Assi database path and snapshots with WAL, SHM or journal sidecars. It cannot certify that a file is a copy or verify database integrity.

## Review a single snippet locally

```sh
assi-local --privacy preview --stdin < sample.txt
```

Redirect one UTF-8 plain-text snippet of up to 64 KiB. Suspicious lines containing contact details, account labels, paths, URLs or numbers become `[REDACTED]`. Credential markers, field headings and controls can mask the whole snippet. The preview may still expose names, unusual identifiers and identifying context. **Keep the preview local.** Unmasked text is visible on standard output.

A successful command exits with code 0. Invalid arguments and rejected input return code 2 with a generic message on standard error. Use `--help` for available options.
