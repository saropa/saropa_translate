# Storage test

`translate.py profile_storage <folder> [<folder> ...] --json`

Prints the report the command already saves (`hub/storage.py`, `validate_report` accepts it) instead
of the tables. It writes test files into each folder and removes them, so it is a click.

Exit `0`; `2` usage (nothing on stdout).

Top level: `version` (1), `created` (local time, no zone), `platform`, `settings` (`size_mib`,
`max_seconds`, `random_reads`, `fsync_writes`, `model_gib`, `cache_gib`), `drives`, `candidates`,
`recommendation`, `notes` (strings), `saved_to` (absolute path of the saved report, added by `--json`).

Drive: `root`, `drive_type` (`fixed`, `removable`, `network`, `cdrom`, `ramdisk`, `unknown`),
`media` (`ssd`, `hdd`, `unknown`), `bus`, `product`, `filesystem`, `total_bytes`, `free_bytes`,
`sector_bytes` (integers or null).

Candidate: `folder`, `drive`, and exactly one of `skipped` (reason text) or `measure`. `measure`:
`probe_folder`, `cleanup_ok`, `seq_write` (`bytes`, `seconds`, `mb_per_s`, `time_limited`),
`seq_read` (adds `read_mode`, `possibly_cached`), `random_read` (`count`, `p50_ms`, `p95_ms`,
`block_bytes`, `iops`, `read_mode`, `possibly_cached`, `time_limited`), `fsync` (`count`, `p50_ms`,
`p95_ms`, `time_limited`); `error` when a phase failed (later phases then absent).

`recommendation`: `engines` and `cache`, each `{folder (string or null), reason}`, and `excluded`:
`{engines: [{folder, reason}], cache: [...]}`.

## Dry run

`translate.py profile_storage <folder> [<folder> ...] --dry-run --json`

Writes nothing and saves nothing. Top level: `version` (1), `dry_run` (true), `settings`
(`size_mib`, `max_seconds`, `fsync_writes`), `candidates` (`folder`, `drive`, and `skipped` when the
folder would not be written). Test Drive Speed runs it before it asks.

## Fixtures

`profile-storage.ok.json`, `profile-storage.skipped.json`, `profile-storage.preview.json`.
