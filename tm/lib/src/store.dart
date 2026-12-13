/// The six calls of tm/API.md version 1 over an open database (WS12 tasks 2 and 7).
///
/// Each call takes the JSON request object and returns the JSON result
/// object, or throws [TmError] with the API's error code and HTTP status. The
/// HTTP layer (`server.dart`) only adds the envelope; tests call the store
/// directly with the same objects.
///
/// Rules (tm/API.md and plan 7.4, mirrored by the Python test fake
/// `scripts/.shared/hub/tests/_tmclient_fake.py`):
///
/// * one current row per (source, context, locale);
/// * the same value again creates nothing (idempotent by value hash);
/// * a `reviewed` or `manual` row is replaced only by `reviewed` or `manual`;
/// * a value marked `bad` is never a hit and never stored again;
/// * `share: off` limits hits to the asking project's own rows;
/// * every create, supersede and bad mark writes an `events` row, carrying
///   `level_from` and `level_to` when the put names a C12 level.
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart';

import 'files.dart';
import 'hashes.dart';
import 'levels_import.dart';
import 'opener.dart';
import 'schema.dart';

/// Statuses `put` accepts; `bad` goes through `mark_bad`, `parked` is set only
/// by corruption handling.
const Set<String> writableStatuses = {'machine', 'validated', 'reviewed', 'manual'};

/// Statuses a `lookup` may return as a hit (plan 7.4 rule 1).
const Set<String> reusableStatuses = {'validated', 'reviewed', 'manual'};

/// Statuses only a value of the same group may replace.
const Set<String> protectedStatuses = {'reviewed', 'manual'};

/// Contract C12 quality levels (hub/validate/levels.py `LEVELS`).
const Set<String> qualityLevels = {
  'missing', 'failed', 'translated', 'blind_approved', 'native_approved', 'blocked', 'outdated', //
};

/// The level a string has before its first value (C12).
const String initialLevel = 'missing';

/// An API error: [code] and [status] as in the tm/API.md error table.
class TmError implements Exception {
  final String code;
  final int status;
  final String message;

  /// Holds the code, HTTP status and message.
  TmError(this.code, this.status, this.message);

  /// A missing or mistyped request field.
  factory TmError.badRequest(String message) => TmError('bad_request', 400, message);

  @override
  String toString() => '$code: $message';
}

/// Ids are opaque to clients: `s<n>` for sources, `t<n>` for translations.
String _sourceId(int id) => 's$id';
String _translationId(int id) => 't$id';

/// The row number inside an API id with [prefix], or a 404.
int _parseId(String id, String prefix) {
  final match = RegExp('^$prefix([0-9]{1,18})\$').firstMatch(id);
  if (match == null) {
    throw TmError('not_found', 404, 'unknown id $id');
  }
  return int.parse(match.group(1)!);
}

/// Placeholder names (`{name}`, `{name, plural, ...}`) in [text], as a set.
///
/// The service-side schema guard of plan 7.2: a value must use the same
/// names as its source. Names only, not counts or order: plural branches and
/// word order legitimately repeat or move them. The Python validators run the
/// full checks before any put; this guard catches a writer that skipped them.
Set<String> placeholderNames(String text) =>
    RegExp(r'\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]').allMatches(text).map((m) => m.group(1)!).toSet();

/// Field readers that answer `bad_request` for a missing or mistyped field.
class _Fields {
  final Map<String, Object?> data;
  _Fields(this.data);

  /// A required non-empty string.
  String text(String name) {
    final value = data[name];
    if (value is! String || value.isEmpty) {
      throw TmError.badRequest('$name must be a non-empty string');
    }
    return value;
  }

  /// An optional string (null or absent reads as null).
  String? optional(String name) {
    final value = data[name];
    if (value != null && value is! String) {
      throw TmError.badRequest('$name must be a string or null');
    }
    return value as String?;
  }

  /// A required `sha256:<hex>` hash.
  String hash(String name) {
    final value = data[name];
    if (!isHash(value)) {
      throw TmError.badRequest('$name must be sha256:<64 lowercase hex>');
    }
    return value! as String;
  }
}

/// Every call name of API version 1.
const Set<String> _calls = {'health', 'lookup', 'put', 'mark_bad', 'usages', 'export', 'level_event'};

/// The calls over one opened database.
class TmStore {
  /// The open result: database, state and folders.
  final OpenedTm opened;

  /// The last export, carried into each manifest write.
  Map<String, Object?>? _lastExport;

  /// Serve [opened]; a refused database answers only `health`.
  TmStore(this.opened) : _lastExport = opened.manifest?.lastExport;

  /// The database, or `database_refused` (tm/API.md: only `health` answers).
  TmDatabase get _db {
    final db = opened.db;
    if (db == null) {
      throw TmError('database_refused', 503, opened.reason ?? 'database refused');
    }
    return db;
  }

  /// Refuse a write while the database is stopped or refused.
  void _requireWrites() {
    _db; // A refused database answers database_refused first.
    if (!opened.writesAllowed) {
      throw TmError('writes_stopped', 423, opened.reason ?? 'writes are stopped');
    }
  }

  /// Dispatch one call by its API name.
  Future<Map<String, Object?>> call(String name, Map<String, Object?> payload) async {
    // A refused database answers only health (tm/API.md), before any field
    // check, so the client sees the real reason and not a request error.
    if (name != 'health' && _calls.contains(name) && opened.db == null) {
      throw TmError('database_refused', 503, opened.reason ?? 'database refused');
    }
    return await switch (name) {
      'health' => health(),
      'lookup' => lookup(payload),
      'put' => put(payload),
      'mark_bad' => markBad(payload),
      'usages' => usages(payload),
      'export' => export(payload),
      'level_event' => levelEvent(payload),
      _ => throw TmError('not_found', 404, 'unknown call $name'),
    };
  }

  /// `health`: versions and the database state. Always answers.
  Future<Map<String, Object?>> health() async => {
        'api': apiVersion,
        'service_version': serviceVersion,
        'schema_version': opened.schemaVersion,
        'database_state': opened.state.api,
        'writes_allowed': opened.writesAllowed,
      };

  /// The source row for [hash], or null.
  Future<SourceStringRow?> _source(String hash) =>
      (_db.select(_db.sourceStrings)..where((s) => s.sourceSha256.equals(hash))).getSingleOrNull();

  /// The current row of (source, context, locale), or null.
  Future<TranslationRow?> _current(int sourceId, String contextKey, String locale) =>
      (_db.select(_db.translations)
            ..where((t) =>
                t.sourceId.equals(sourceId) &
                t.contextKey.equals(contextKey) &
                t.locale.equals(locale) &
                t.isCurrent.equals(true)))
          .getSingleOrNull();

  /// Hashes of every value marked bad for (source, locale), sorted.
  Future<List<String>> _badHashes(int sourceId, String locale) async {
    final rows = await (_db.selectOnly(_db.translations, distinct: true)
          ..addColumns([_db.translations.valueSha256])
          ..where(_db.translations.sourceId.equals(sourceId) &
              _db.translations.locale.equals(locale) &
              _db.translations.status.equals('bad')))
        .get();
    return rows.map((r) => r.read(_db.translations.valueSha256)!).toList()..sort();
  }

  /// A translation row as the API's `hit` record.
  Map<String, Object?> _public(TranslationRow row) => {
        'id': _translationId(row.id),
        'source_id': _sourceId(row.sourceId),
        'context_key': row.contextKey,
        'locale': row.locale,
        'value': row.value,
        'value_sha256': row.valueSha256,
        'status': row.status,
        'project': row.project,
        'engine': row.engine,
        'model': row.model,
        'prompt_version': row.promptVersion,
        'validator_version': row.validatorVersion,
        'level': row.level,
      };

  /// `lookup`: the exact hit and the bad value hashes.
  Future<Map<String, Object?>> lookup(Map<String, Object?> payload) async {
    final f = _Fields(payload);
    final hash = f.hash('source_sha256');
    final contextKey = f.text('context_key');
    final locale = f.text('locale');
    final project = f.text('project');
    final share = f.text('share');
    if (share != 'exact' && share != 'off') {
      throw TmError.badRequest('share must be exact or off');
    }
    final source = await _source(hash);
    if (source == null) {
      return {'hit': null, 'bad_value_hashes': <String>[]};
    }
    final row = await _current(source.id, contextKey, locale);
    // Only reusable statuses are hits; share off keeps other projects' rows out (rule 6).
    final usable = row != null &&
        reusableStatuses.contains(row.status) &&
        (share == 'exact' || row.project == project);
    return {
      'hit': usable ? _public(row) : null,
      'bad_value_hashes': await _badHashes(source.id, locale),
    };
  }

  /// `put`: store one value under the API's rules; returns id, created, supersedes_id.
  Future<Map<String, Object?>> put(Map<String, Object?> payload) async {
    final f = _Fields(payload);
    final sourceText = f.text('source_text');
    final sourceHash = f.hash('source_sha256');
    final contextKey = f.text('context_key');
    final locale = f.text('locale');
    final value = f.text('value');
    final valueHash = f.hash('value_sha256');
    final status = f.text('status');
    final project = f.text('project');
    final resource = f.text('resource');
    final key = f.text('key');
    final validatorVersion = f.text('validator_version');
    final actor = f.text('actor');
    final level = f.optional('level');
    if (textHash(sourceText) != sourceHash || textHash(value) != valueHash) {
      throw TmError('hash_mismatch', 400, 'a hash does not match its text');
    }
    if (!writableStatuses.contains(status)) {
      throw TmError('bad_status', 400, 'put cannot write status $status');
    }
    if (level != null && !qualityLevels.contains(level)) {
      throw TmError.badRequest('level must be one of ${qualityLevels.join(', ')}');
    }
    final sourceNames = placeholderNames(sourceText);
    final valueNames = placeholderNames(value);
    if (sourceNames.length != valueNames.length || !sourceNames.containsAll(valueNames)) {
      throw TmError('placeholder_mismatch', 400,
          'placeholders differ: source ${sourceNames.toList()..sort()}, value ${valueNames.toList()..sort()}');
    }
    _requireWrites();
    final db = _db;
    final now = utcNow();
    return db.transaction(() async {
      var source = await _source(sourceHash);
      source ??= await db.into(db.sourceStrings).insertReturning(
          SourceStringsCompanion.insert(sourceSha256: sourceHash, sourceText: sourceText, createdAt: now));
      if ((await _badHashes(source.id, locale)).contains(valueHash)) {
        throw TmError('value_marked_bad', 409, 'this value is marked bad for this source and locale');
      }
      final current = await _current(source.id, contextKey, locale);
      // Same value: nothing new, but the usage is still recorded (idempotent put).
      if (current != null && current.valueSha256 == valueHash) {
        await _use(source.id, project, resource, key, contextKey, locale, valueHash, now);
        return {'id': _translationId(current.id), 'created': false, 'supersedes_id': null};
      }
      if (current != null && protectedStatuses.contains(current.status) && !protectedStatuses.contains(status)) {
        throw TmError('protected', 409, 'row ${_translationId(current.id)} is ${current.status}');
      }
      final row = await db.into(db.translations).insertReturning(TranslationsCompanion.insert(
            sourceId: source.id,
            contextKey: contextKey,
            locale: locale,
            value: value,
            valueSha256: valueHash,
            status: status,
            project: project,
            engine: Value(f.optional('engine')),
            model: Value(f.optional('model')),
            modelDigest: Value(f.optional('model_digest')),
            promptVersion: Value(f.optional('prompt_version')),
            placeholderMode: Value(f.optional('placeholder_mode')),
            validatorVersion: validatorVersion,
            isCurrent: true,
            createdAt: now,
            level: Value(level),
          ));
      if (current != null) {
        await (db.update(db.translations)..where((t) => t.id.equals(current.id)))
            .write(TranslationsCompanion(isCurrent: const Value(false), supersededBy: Value(row.id)));
      }
      await _use(source.id, project, resource, key, contextKey, locale, valueHash, now);
      // C12 history only when the writer named a level; the level before is
      // the replaced row's, or "missing" for a first value.
      await db.into(db.events).insert(EventsCompanion.insert(
            at: now,
            translationId: Value(row.id),
            kind: current == null ? 'create' : 'supersede',
            actor: actor,
            levelFrom: Value(level == null ? null : (current?.level ?? initialLevel)),
            levelTo: Value(level),
            project: Value(project),
            resource: Value(resource),
            stringKey: Value(key),
            locale: Value(locale),
            valueHashBefore: Value(current?.valueSha256),
            valueHashAfter: Value(valueHash),
          ));
      return {
        'id': _translationId(row.id),
        'created': true,
        'supersedes_id': current == null ? null : _translationId(current.id),
      };
    });
  }

  /// Record or refresh the usage (project, resource, key) and its value for [locale].
  Future<void> _use(int sourceId, String project, String resource, String key, String contextKey, String locale,
      String valueHash, String now) async {
    final db = _db;
    await db.into(db.usages).insertOnConflictUpdate(UsagesCompanion.insert(
        project: project,
        resource: resource,
        stringKey: key,
        sourceId: sourceId,
        contextKey: contextKey,
        active: true,
        updatedAt: now));
    await db.into(db.usageValues).insertOnConflictUpdate(UsageValuesCompanion.insert(
        project: project, resource: resource, stringKey: key, locale: locale, valueSha256: valueHash));
  }

  /// `mark_bad`: mark a row bad and count the usages that hold its value now.
  Future<Map<String, Object?>> markBad(Map<String, Object?> payload) async {
    final f = _Fields(payload);
    final id = _parseId(f.text('id'), 't');
    final reason = f.text('reason');
    final actor = f.text('actor');
    _requireWrites();
    final db = _db;
    return db.transaction(() async {
      final row = await (db.select(db.translations)..where((t) => t.id.equals(id))).getSingleOrNull();
      if (row == null) {
        throw TmError('not_found', 404, 'unknown id ${_translationId(id)}');
      }
      // A bad row is never current, so the next lookup for it has no hit (rule 5).
      await (db.update(db.translations)..where((t) => t.id.equals(id))).write(
          TranslationsCompanion(status: const Value('bad'), isCurrent: const Value(false), badReason: Value(reason)));
      await db.into(db.events).insert(EventsCompanion.insert(
          at: utcNow(),
          translationId: Value(id),
          kind: 'mark_bad',
          actor: actor,
          reason: Value(reason),
          locale: Value(row.locale),
          valueHashBefore: Value(row.valueSha256)));
      final affected = await db.customSelect(
        'SELECT COUNT(*) AS n FROM usage_values v JOIN usages u '
        'ON u.project = v.project AND u.resource = v.resource AND u.string_key = v.string_key '
        'WHERE u.source_id = ? AND v.locale = ? AND v.value_sha256 = ?',
        variables: [Variable.withInt(row.sourceId), Variable.withString(row.locale), Variable.withString(row.valueSha256)],
      ).getSingle();
      return {'id': _translationId(id), 'affected_usages': affected.read<int>('n')};
    });
  }

  /// `usages`: every usage of one source id with its value hash per locale.
  Future<Map<String, Object?>> usages(Map<String, Object?> payload) async {
    final sourceId = _parseId(_Fields(payload).text('source_id'), 's');
    final db = _db;
    final rows = await (db.select(db.usages)
          ..where((u) => u.sourceId.equals(sourceId))
          ..orderBy([(u) => OrderingTerm(expression: u.project), (u) => OrderingTerm(expression: u.resource),
            (u) => OrderingTerm(expression: u.stringKey)]))
        .get();
    final result = <Map<String, Object?>>[];
    for (final usage in rows) {
      final values = await (db.select(db.usageValues)
            ..where((v) =>
                v.project.equals(usage.project) &
                v.resource.equals(usage.resource) &
                v.stringKey.equals(usage.stringKey))
            ..orderBy([(v) => OrderingTerm(expression: v.locale)]))
          .get();
      result.add({
        'project': usage.project,
        'resource': usage.resource,
        'key': usage.stringKey,
        'context_key': usage.contextKey,
        'active': usage.active,
        'locale_values': {for (final v in values) v.locale: v.valueSha256},
      });
    }
    return {'usages': result};
  }

  /// `level_event`: one C12 level record from the hub's `LevelStore`, stored in `events`.
  ///
  /// Additive to API version 1 (a client that never sends it is unaffected).
  /// The record is a `levels.v1` object exactly as `levels.jsonl` holds it and
  /// is checked like an imported line (`parseLevelRecord`). Idempotent by
  /// record id, so a record queued twice by the hub is stored once.
  Future<Map<String, Object?>> levelEvent(Map<String, Object?> payload) async {
    final project = _Fields(payload).text('project');
    final ParsedLevelRecord parsed;
    try {
      parsed = parseLevelRecord(payload['record'], project, 'level_event');
    } on LevelsImportError catch (error) {
      throw TmError.badRequest(error.message);
    }
    _requireWrites();
    final db = _db;
    return db.transaction(() async {
      final existing = await (db.select(db.events)..where((e) => e.recordId.equals(parsed.recordId))).getSingleOrNull();
      if (existing != null) {
        return {'id': parsed.recordId, 'created': false};
      }
      await db.into(db.events).insert(parsed.row);
      return {'id': parsed.recordId, 'created': true};
    });
  }

  /// `export`: sorted JSONL per locale into an absolute folder, then the manifest.
  ///
  /// Exports current rows and bad rows (a rebuild must keep the bad marks,
  /// plan 7.4 rule 5). Fields per line, per plan 7.6: source, context, value,
  /// status, engine, model, prompt_version. Lines are sorted, keys sorted, so
  /// the same memory always gives the same bytes (task 5 round trip).
  Future<Map<String, Object?>> export(Map<String, Object?> payload) async {
    final outPath = _Fields(payload).text('out_dir');
    final outDir = Directory(outPath);
    if (!outDir.isAbsolute) {
      throw TmError.badRequest('out_dir must be an absolute path');
    }
    final db = _db;
    final rows = await db.customSelect(
      'SELECT s.source_text, t.context_key, t.locale, t.value, t.status, t.engine, t.model, t.prompt_version '
      'FROM translations t JOIN source_strings s ON s.id = t.source_id '
      "WHERE t.is_current = 1 OR t.status = 'bad'",
    ).get();
    final byLocale = <String, List<String>>{};
    for (final row in rows) {
      // Keys in sorted order (the map literal is written sorted).
      final line = jsonEncode({
        'context': row.read<String>('context_key'),
        'engine': row.readNullable<String>('engine'),
        'model': row.readNullable<String>('model'),
        'prompt_version': row.readNullable<String>('prompt_version'),
        'source': row.read<String>('source_text'),
        'status': row.read<String>('status'),
        'value': row.read<String>('value'),
      });
      byLocale.putIfAbsent(row.read<String>('locale'), () => []).add(line);
    }
    outDir.createSync(recursive: true);
    final files = <String>[];
    for (final locale in byLocale.keys.toList()..sort()) {
      final name = '$locale.jsonl';
      final lines = byLocale[locale]!..sort();
      final file = File('${outDir.path}${Platform.pathSeparator}$name');
      final temp = File('${file.path}.tmp');
      // LF line ends and a final newline: the data repository diffs by line.
      temp.writeAsBytesSync(utf8.encode('${lines.join('\n')}\n'), flush: true);
      temp.renameSync(file.path);
      files.add(name);
    }
    _lastExport = {'at': utcNow(), 'rows': rows.length};
    await writeManifest(opened, lastExport: _lastExport);
    return {'files': files, 'rows': rows.length};
  }
}
