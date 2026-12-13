/// Opening `tm.sqlite` with the loud-failure rules of hub plan 7.6 (WS12 task 3).
///
/// The service refuses the file, and creates nothing, when:
///
/// * the file is missing while `tm.manifest.json` exists (the history is
///   somewhere else or lost; an empty file would hide that);
/// * the file cannot be opened or read as SQLite;
/// * `PRAGMA quick_check` does not answer `ok`;
/// * `PRAGMA user_version` is not a schema this service knows;
/// * the manifest itself is unreadable.
///
/// It opens with writes stopped when a table holds more than 1% fewer rows
/// than the manifest recorded (`writes_stopped`, the owner decides).
///
/// Every check runs on a read-only SQLite handle first, so a refused file is
/// never touched. A file on an older schema is copied to a backup before
/// Drift migrates it (invariant 4, backup before write).
library;

import 'dart:io';

import 'package:drift/native.dart';
import 'package:sqlite3/sqlite3.dart';

import 'files.dart';
import 'schema.dart';

/// `health`'s `database_state` values (tm/API.md).
enum DatabaseState {
  ready('ready'),
  refused('refused'),
  writesStopped('writes_stopped');

  /// The API spelling.
  final String api;

  /// Holds the API spelling.
  const DatabaseState(this.api);
}

/// The tables whose row counts the manifest records and the 1% check compares.
const List<String> countedTables = ['source_strings', 'translations'];

/// The result of [openTm]: a database to serve, or the reason it was refused.
class OpenedTm {
  /// The open database; null when [state] is refused.
  final TmDatabase? db;

  final DatabaseState state;

  /// Why the file was refused or writes stopped; null when ready.
  final String? reason;

  /// The database file.
  final File file;

  /// The hub folder holding the manifest and the service file.
  final Directory hubDir;

  /// `PRAGMA user_version` after opening (or as found, when refused).
  final int? schemaVersion;

  /// The backup written before a migration, if any.
  final File? backup;

  /// The manifest read at open (its `last_export` is carried forward).
  final Manifest? manifest;

  /// Holds the outcome.
  OpenedTm({required this.state, required this.file, required this.hubDir, this.db, this.reason,
      this.schemaVersion, this.backup, this.manifest});

  /// Whether `put`, `mark_bad` and imports may write.
  bool get writesAllowed => state == DatabaseState.ready;
}

/// What the read-only inspection found.
class _Inspection {
  final int userVersion;
  final Map<String, int> rows;
  _Inspection(this.userVersion, this.rows);
}

/// Open [database] for the service, applying every plan 7.6 check.
///
/// [hubDir] holds `tm.manifest.json`. Never throws for a bad file: the
/// result's [OpenedTm.state] says `refused` with the reason, so the service
/// can still answer `health` (tm/API.md `database_refused`).
Future<OpenedTm> openTm({required File database, required Directory hubDir}) async {
  // Refused results all have the same shape; one helper keeps them uniform.
  OpenedTm refuse(String reason, {int? version, Manifest? manifest}) => OpenedTm(
      state: DatabaseState.refused, file: database, hubDir: hubDir, reason: reason, schemaVersion: version,
      manifest: manifest);

  final Manifest? manifest;
  try {
    manifest = Manifest.read(hubDir);
  } on ManifestError catch (error) {
    return refuse(error.message);
  }
  final type = FileSystemEntity.typeSync(database.path);
  if (type == FileSystemEntityType.notFound) {
    // A manifest means a database existed: never start over with an empty one.
    if (manifest != null) {
      return refuse('database file is missing (${database.path}) but $manifestFileName records one; '
          'restore it or point the setting at it', manifest: manifest);
    }
    return _createFresh(database, hubDir);
  }
  if (type != FileSystemEntityType.file) {
    return refuse('database path is not a file: ${database.path}', manifest: manifest);
  }
  final _Inspection found;
  try {
    found = _inspect(database);
  } on _Refusal catch (refusal) {
    return refuse(refusal.reason, version: refusal.version, manifest: manifest);
  }
  final drop = _rowDrop(found.rows, manifest);
  if (drop != null && found.userVersion != currentSchemaVersion) {
    // A migration is a write; with writes stopped the file stays as it is.
    return refuse('$drop, and the file needs a schema migration; nothing was changed',
        version: found.userVersion, manifest: manifest);
  }
  File? backup;
  if (found.userVersion < currentSchemaVersion) {
    backup = _backup(database, found.userVersion);
  }
  final db = TmDatabase(NativeDatabase(database));
  // Drift opens lazily; the first statement runs the migration now, so a
  // failure surfaces here rather than in the first call.
  await db.customSelect('SELECT 1').get();
  final version = (await db.customSelect('PRAGMA user_version').getSingle()).read<int>('user_version');
  if (drop != null) {
    // Writes stop and the manifest keeps the old counts, so the next start
    // stops again until the owner decides (plan 7.6).
    return OpenedTm(state: DatabaseState.writesStopped, file: database, hubDir: hubDir, db: db,
        reason: drop, schemaVersion: version, manifest: manifest);
  }
  final opened = OpenedTm(state: DatabaseState.ready, file: database, hubDir: hubDir, db: db,
      schemaVersion: version, backup: backup, manifest: manifest);
  await writeManifest(opened);
  return opened;
}

/// A new empty database at the current schema, then its first manifest.
Future<OpenedTm> _createFresh(File database, Directory hubDir) async {
  database.parent.createSync(recursive: true);
  final db = TmDatabase(NativeDatabase(database));
  await db.customSelect('SELECT 1').get();
  final opened = OpenedTm(state: DatabaseState.ready, file: database, hubDir: hubDir, db: db,
      schemaVersion: currentSchemaVersion);
  await writeManifest(opened);
  return opened;
}

/// Thrown inside [_inspect] for a file that must be refused.
class _Refusal implements Exception {
  final String reason;
  final int? version;
  _Refusal(this.reason, [this.version]);
}

/// Read-only checks: readable, `quick_check`, known `user_version`, row counts.
_Inspection _inspect(File database) {
  final Database handle;
  try {
    handle = sqlite3.open(database.path, mode: OpenMode.readOnly);
  } on SqliteException catch (error) {
    throw _Refusal('database cannot be opened: ${error.message}');
  }
  try {
    final List<String> problems;
    try {
      problems = handle.select('PRAGMA quick_check').map((row) => row.values.first.toString()).toList();
    } on SqliteException catch (error) {
      // "file is not a database" and a damaged header land here.
      throw _Refusal('database cannot be read: ${error.message}');
    }
    if (problems.length != 1 || problems.first != 'ok') {
      throw _Refusal('PRAGMA quick_check failed: ${problems.take(3).join('; ')}');
    }
    final version = handle.select('PRAGMA user_version').first.values.first! as int;
    if (!knownSchemaVersions.contains(version)) {
      throw _Refusal('unknown schema: user_version $version, this service knows $knownSchemaVersions', version);
    }
    final rows = <String, int>{};
    for (final table in countedTables) {
      rows[table] = handle.select('SELECT COUNT(*) AS n FROM $table').first['n'] as int;
    }
    return _Inspection(version, rows);
  } on SqliteException catch (error) {
    // A known user_version without the expected tables is not our file.
    throw _Refusal('database does not hold the translation memory tables: ${error.message}');
  } finally {
    handle.close();
  }
}

/// The reason writes stop, or null: any counted table more than 1% below the manifest.
String? _rowDrop(Map<String, int> rows, Manifest? manifest) {
  if (manifest == null) {
    return null;
  }
  for (final table in countedTables) {
    final expected = manifest.rows[table];
    final actual = rows[table];
    // Integer form of actual < expected * 0.99, so no rounding decides it.
    if (expected != null && actual != null && actual * 100 < expected * 99) {
      return 'row count fell more than 1%: $table has $actual rows, $manifestFileName records $expected';
    }
  }
  return null;
}

/// Copy [database] to `<name>.v<version>.bak` (plus a time when one exists) before a migration.
File _backup(File database, int version) {
  var target = File('${database.path}.v$version.bak');
  if (target.existsSync()) {
    // Never overwrite an older backup: it may be the only good copy.
    final stamp = utcNow().replaceAll(':', '').replaceAll('-', '');
    target = File('${database.path}.v$version.$stamp.bak');
  }
  return database.copySync(target.path);
}

/// Row counts of the counted tables in an open database.
Future<Map<String, int>> countRows(TmDatabase db) async {
  final rows = <String, int>{};
  for (final table in countedTables) {
    rows[table] = (await db.customSelect('SELECT COUNT(*) AS n FROM $table').getSingle()).read<int>('n');
  }
  return rows;
}

/// Write `tm.manifest.json` for an open, writable database (after start and export).
Future<void> writeManifest(OpenedTm opened, {Map<String, Object?>? lastExport}) async {
  final db = opened.db;
  // Only a writable database records counts: a stopped one keeps the old
  // manifest so the drop is still visible at the next start.
  if (db == null || !opened.writesAllowed) {
    return;
  }
  Manifest.write(opened.hubDir,
      database: opened.file.path,
      rows: await countRows(db),
      userVersion: opened.schemaVersion ?? currentSchemaVersion,
      lastExport: lastExport ?? opened.manifest?.lastExport);
}
