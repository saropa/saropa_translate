/// Import of WS09's interim quality-level history, `levels.jsonl` (WS12 task 7, contract C12).
///
/// Until the memory existed, `hub.memory.levels.LevelStore` appended C12
/// level changes to `<project>/.saropa/translate/levels.jsonl`. This moves
/// that history into `events`: one row per record, with the string identity,
/// `level_from`, `level_to`, actor kind and name, reason and the hashes, and
/// the whole record as JSON so fields without a column survive.
///
/// Loud and all-or-nothing: a line that is not a valid `levels.v1` record
/// stops the import with its line number and nothing is written. Re-running
/// is safe: a record whose id is already in `events` is skipped (the
/// unique `events_record_id` index), and the counts say so.
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart';

import 'schema.dart';
import 'store.dart';

/// The record schema `hub.memory.levels` writes.
const String levelsSchema = 'levels.v1';

/// `level_from` may also be `import` (a value brought in, C12 "import" row).
const String importLevel = 'import';

/// What an import did (or, for a dry run, would do).
class LevelsImportResult {
  /// Non-empty lines in the file.
  final int lines;

  /// Records written to `events` (zero for a dry run).
  final int imported;

  /// Records already present (same record id), not written again.
  final int skipped;

  /// Holds the counts.
  LevelsImportResult({required this.lines, required this.imported, required this.skipped});

  /// As JSON, for the command line.
  Map<String, Object?> toJson() => {'lines': lines, 'imported': imported, 'skipped': skipped};
}

/// A line of `levels.jsonl` that is not a valid record.
class LevelsImportError implements Exception {
  final String message;

  /// Holds the message (file and line number included).
  LevelsImportError(this.message);

  @override
  String toString() => message;
}

/// One parsed record and the events row it becomes.
class ParsedLevelRecord {
  ParsedLevelRecord(this.recordId, this.row);

  /// The record id (unique in `events`).
  final String recordId;

  /// The events row to insert.
  final EventsCompanion row;
}

/// Encode [value] as JSON with object keys sorted at every depth, the
/// form `_jsonl.append_record` writes, so stored records compare by text.
String _sortedJson(Object? value) {
  Object? sortKeys(Object? v) {
    if (v is Map<String, Object?>) {
      final keys = v.keys.toList()..sort();
      return {for (final k in keys) k: sortKeys(v[k])};
    }
    if (v is List<Object?>) {
      return v.map(sortKeys).toList();
    }
    return v;
  }

  return jsonEncode(sortKeys(value));
}

/// Validate one `levels.v1` record and build its events row; [where] names the
/// file and line (or the call) in an error. Shared by the file import and the
/// `level_event` call, so both accept exactly the same records.
ParsedLevelRecord parseLevelRecord(Object? data, String project, String where) {
  if (data is! Map<String, Object?>) {
    throw LevelsImportError('$where: not a JSON object');
  }
  // A required string field, or a loud error naming it.
  String need(String name) {
    final value = data[name];
    if (value is! String || value.isEmpty) {
      throw LevelsImportError('$where: $name must be a non-empty string');
    }
    return value;
  }

  // An optional string field (null or absent is null).
  String? maybe(String name) {
    final value = data[name];
    if (value != null && value is! String) {
      throw LevelsImportError('$where: $name must be a string or null');
    }
    return value as String?;
  }

  if (data['schema'] != levelsSchema) {
    throw LevelsImportError('$where: schema must be $levelsSchema');
  }
  final levelFrom = need('level_from');
  final levelTo = need('level_to');
  if (!qualityLevels.contains(levelFrom) && levelFrom != importLevel) {
    throw LevelsImportError('$where: unknown level_from $levelFrom');
  }
  if (!qualityLevels.contains(levelTo)) {
    throw LevelsImportError('$where: unknown level_to $levelTo');
  }
  final recordId = need('id');
  return ParsedLevelRecord(
    recordId,
    EventsCompanion.insert(
      at: need('time'),
      kind: need('action'),
      actor: need('actor_name'),
      reason: Value(maybe('reason')),
      levelFrom: Value(levelFrom),
      levelTo: Value(levelTo),
      actorKind: Value(need('actor_kind')),
      project: Value(project),
      resource: Value(need('resource')),
      stringKey: Value(need('key')),
      locale: Value(need('locale')),
      recordId: Value(recordId),
      findingId: Value(maybe('finding_id')),
      actionId: Value(maybe('action_id')),
      valueHashBefore: Value(maybe('value_hash_before')),
      valueHashAfter: Value(maybe('value_hash_after')),
      sourceHashBefore: Value(maybe('source_hash_before')),
      sourceHashAfter: Value(maybe('source_hash_after')),
      record: Value(_sortedJson(data)),
    ),
  );
}

/// Import [file] (one project's `levels.jsonl`) into [store] for [project].
///
/// With [dryRun], everything is parsed and counted and nothing is written:
/// the owner sees the counts before approving (plan 7.6 import rules).
Future<LevelsImportResult> importLevels(TmStore store, File file, {required String project,
    bool dryRun = false}) async {
  if (project.isEmpty) {
    throw LevelsImportError('project must be named');
  }
  final parsed = <ParsedLevelRecord>[];
  final seen = <String>{};
  final lines = file.readAsLinesSync();
  for (var i = 0; i < lines.length; i++) {
    // Blank lines carry nothing (a trailing newline, a merge); everything
    // else must be a record.
    if (lines[i].trim().isEmpty) {
      continue;
    }
    final where = '${file.path}:${i + 1}';
    final Object? data;
    try {
      data = jsonDecode(lines[i]);
    } on FormatException catch (error) {
      throw LevelsImportError('$where: not JSON (${error.message})');
    }
    final record = parseLevelRecord(data, project, where);
    // The same id twice in one file is a damaged file, not a re-run.
    if (!seen.add(record.recordId)) {
      throw LevelsImportError('$where: record id ${record.recordId} appears twice');
    }
    parsed.add(record);
  }
  final db = store.opened.db;
  if (db == null || !store.opened.writesAllowed) {
    throw LevelsImportError('the database does not accept writes: ${store.opened.reason}');
  }
  final existing = <String>{};
  // Look ids up in chunks: SQLite limits the number of bound variables.
  final ids = parsed.map((p) => p.recordId).toList();
  for (var start = 0; start < ids.length; start += 500) {
    final chunk = ids.sublist(start, start + 500 > ids.length ? ids.length : start + 500);
    final rows = await (db.selectOnly(db.events)
          ..addColumns([db.events.recordId])
          ..where(db.events.recordId.isIn(chunk)))
        .get();
    existing.addAll(rows.map((r) => r.read(db.events.recordId)!));
  }
  final fresh = parsed.where((p) => !existing.contains(p.recordId)).toList();
  if (!dryRun) {
    // One transaction: the history arrives whole or not at all.
    await db.batch((batch) => batch.insertAll(db.events, [for (final p in fresh) p.row]));
  }
  return LevelsImportResult(lines: parsed.length, imported: dryRun ? 0 : fresh.length, skipped: existing.length);
}
