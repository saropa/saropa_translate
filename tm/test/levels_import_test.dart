/// Import of WS09's interim levels.jsonl history into events (WS12 task 7).
///
/// The fixture was written by the hub's own `hub.memory.levels.LevelStore`
/// (synthetic strings), so it has the exact record shape the hub produces.
library;

import 'dart:convert';
import 'dart:io';

import 'package:saropa_tm/saropa_tm.dart';
import 'package:test/test.dart';

import 'helpers.dart';

void main() {
  late Directory hub;
  late TmStore store;
  late TmDatabase db;
  final fixture = File('$fixtures/levels.jsonl');

  setUp(() async {
    hub = tempHub();
    final opened = await openHub(hub);
    store = TmStore(opened);
    db = opened.db!;
  });

  /// [lines] written to a temporary levels.jsonl.
  File levelsFile(List<String> lines) {
    final file = File('${hub.path}/levels.jsonl')..writeAsStringSync('${lines.join('\n')}\n');
    return file;
  }

  test('the imported history count equals the line count of the file', () async {
    final lineCount = fixture.readAsLinesSync().where((l) => l.trim().isNotEmpty).length;
    final result = await importLevels(store, fixture, project: 'demo_app');
    expect(result.lines, lineCount);
    expect(result.imported, lineCount);
    expect(result.skipped, 0);
    final events = await db.select(db.events).get();
    expect(events, hasLength(lineCount));
  });

  test('every record field lands in its column, and the record is kept whole', () async {
    await importLevels(store, fixture, project: 'demo_app');
    final records = fixture.readAsLinesSync().map((l) => jsonDecode(l) as Map<String, Object?>).toList();
    for (final record in records) {
      final row = await (db.select(db.events)..where((e) => e.recordId.equals(record['id']! as String))).getSingle();
      expect(row.project, 'demo_app');
      expect(row.at, record['time']);
      expect(row.kind, record['action']);
      expect(row.actor, record['actor_name']);
      expect(row.actorKind, record['actor_kind']);
      expect(row.levelFrom, record['level_from']);
      expect(row.levelTo, record['level_to']);
      expect([row.resource, row.stringKey, row.locale], [record['resource'], record['key'], record['locale']]);
      expect([row.reason, row.findingId, row.actionId], [record['reason'], record['finding_id'], record['action_id']]);
      expect([row.valueHashBefore, row.valueHashAfter, row.sourceHashBefore, row.sourceHashAfter],
          [record['value_hash_before'], record['value_hash_after'], record['source_hash_before'],
            record['source_hash_after']]);
      expect(jsonDecode(row.record!), record);
      expect(row.translationId, isNull);
    }
  });

  test('a second import skips every record', () async {
    await importLevels(store, fixture, project: 'demo_app');
    final again = await importLevels(store, fixture, project: 'demo_app');
    expect([again.imported, again.skipped], [0, again.lines]);
    expect(await db.select(db.events).get(), hasLength(again.lines));
  });

  test('a dry run counts and writes nothing', () async {
    final result = await importLevels(store, fixture, project: 'demo_app', dryRun: true);
    expect(result.lines, greaterThan(0));
    expect(result.imported, 0);
    expect(await db.select(db.events).get(), isEmpty);
  });

  test('one bad line stops the import with its line number and writes nothing', () async {
    final good = fixture.readAsLinesSync();
    final cases = <String, String>{
      '{not json': 'not JSON',
      '[1, 2]': 'not a JSON object',
      good.first.replaceFirst('"levels.v1"', '"levels.v9"'): 'schema must be',
      good.first.replaceFirst('"level_to":"translated"', '"level_to":"perfect"'): 'unknown level_to',
      good.first.replaceFirst('"level_from":"missing"', '"level_from":"import"').replaceFirst('"key":"cancel"', '"key":7'):
          'key must be',
      good.first: 'appears twice',
    };
    for (final entry in cases.entries) {
      final file = levelsFile([...good, entry.key]);
      await expectLater(importLevels(store, file, project: 'demo_app'),
          throwsA(isA<LevelsImportError>().having((e) => e.message, 'message',
              allOf(contains('levels.jsonl:${good.length + 1}'), contains(entry.value)))));
      expect(await db.select(db.events).get(), isEmpty, reason: entry.value);
    }
  });

  test('blank lines are ignored', () async {
    final good = fixture.readAsLinesSync();
    final result = await importLevels(store, levelsFile(['', ...good, '   ']), project: 'demo_app');
    expect(result.imported, good.length);
  });

  test('refused while writes are stopped', () async {
    final stopped = TmStore(OpenedTm(
        state: DatabaseState.writesStopped, file: dbFile(hub), hubDir: hub, db: db, reason: 'row count fell'));
    await expectLater(importLevels(stopped, fixture, project: 'demo_app'), throwsA(isA<LevelsImportError>()));
  });
}
