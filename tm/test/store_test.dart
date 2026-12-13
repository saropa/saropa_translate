/// The calls of tm/API.md version 1 against a real database file (WS12 tasks 2 and 7).
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show OrderingTerm;
import 'package:saropa_tm/saropa_tm.dart';
import 'package:test/test.dart';

import 'helpers.dart';

void main() {
  late Directory hub;
  late TmStore store;
  late TmDatabase db;

  setUp(() async {
    hub = tempHub();
    final opened = await openHub(hub);
    store = TmStore(opened);
    db = opened.db!;
  });

  /// A lookup request for [source] in [locale].
  Map<String, Object?> lookupRequest(String source,
          {String locale = 'de', String project = 'demo_app', String share = 'exact'}) =>
      {'source_sha256': textHash(source), 'context_key': 'default', 'locale': locale, 'project': project,
        'share': share};

  test('health', () async {
    expect(await store.health(), {
      'api': 1,
      'service_version': serviceVersion,
      'schema_version': currentSchemaVersion,
      'database_state': 'ready',
      'writes_allowed': true,
    });
  });

  group('put', () {
    test('creates, then the same value creates nothing', () async {
      expect(await store.put(putRequest()), {'id': 't1', 'created': true, 'supersedes_id': null});
      expect(await store.put(putRequest(key: 'other')), {'id': 't1', 'created': false, 'supersedes_id': null});
      // The second put still recorded its usage.
      final usages = await store.usages({'source_id': 's1'});
      expect((usages['usages']! as List).map((u) => (u as Map)['key']), ['other', 'selectedCount']);
    });

    test('a new value supersedes the current row', () async {
      await store.put(putRequest(value: '{count} gewählt', status: 'machine'));
      expect(await store.put(putRequest()), {'id': 't2', 'created': true, 'supersedes_id': 't1'});
      final rows = await db.select(db.translations).get();
      expect(rows.where((r) => r.isCurrent).map((r) => r.id), [2]);
      expect(rows.first.supersededBy, 2);
    });

    test('reviewed and manual rows are protected from machine and validated values', () async {
      await store.put(putRequest(status: 'reviewed'));
      for (final status in ['machine', 'validated']) {
        await expectLater(store.put(putRequest(value: '{count} gewählt', status: status)), throwsTmError('protected'));
      }
      expect((await store.put(putRequest(value: '{count} gewählt', status: 'manual')))['supersedes_id'], 't1');
    });

    test('refuses wrong hashes, statuses, levels and placeholders', () async {
      await expectLater(store.put(putRequest(overrides: {'value_sha256': textHash('x')})),
          throwsTmError('hash_mismatch'));
      await expectLater(store.put(putRequest(overrides: {'source_sha256': textHash('x')})),
          throwsTmError('hash_mismatch'));
      for (final status in ['bad', 'parked', 'unknown']) {
        await expectLater(store.put(putRequest(status: status)), throwsTmError('bad_status'));
      }
      await expectLater(store.put(putRequest(level: 'great')), throwsTmError('bad_request'));
      await expectLater(store.put(putRequest(value: '{anzahl} ausgewählt')), throwsTmError('placeholder_mismatch'));
      await expectLater(store.put(putRequest(value: 'ausgewählt')), throwsTmError('placeholder_mismatch'));
      await expectLater(store.put(putRequest(overrides: {'locale': null})), throwsTmError('bad_request'));
      await expectLater(store.put(putRequest(overrides: {'engine': 3})), throwsTmError('bad_request'));
      expect(await countRows(db), {'source_strings': 0, 'translations': 0});
    });

    test('plural values keep the source placeholder names', () async {
      const source = '{count, plural, one{{count} item} other{{count} items}}';
      const value = '{count, plural, one{1 Element} other{{count} Elemente}}';
      expect((await store.put(putRequest(source: source, value: value)))['created'], isTrue);
    });

    test('with a level, the event carries level_from and level_to (C12)', () async {
      await store.put(putRequest(value: '{count} gewählt', status: 'machine', level: 'translated'));
      await store.put(putRequest(status: 'reviewed', level: 'native_approved'));
      await store.put(putRequest(key: 'noLevel', source: 'Save', value: 'Speichern'));
      final events = await (db.select(db.events)..orderBy([(e) => OrderingTerm(expression: e.id)])).get();
      expect(events.map((e) => [e.kind, e.levelFrom, e.levelTo]), [
        ['create', 'missing', 'translated'],
        ['supersede', 'translated', 'native_approved'],
        ['create', null, null],
      ]);
      expect(events[1].valueHashBefore, textHash('{count} gewählt'));
      expect(events[1].actor, 'pipeline');
      final row = await (db.select(db.translations)..where((t) => t.id.equals(2))).getSingle();
      expect(row.level, 'native_approved');
    });
  });

  group('lookup', () {
    test('no source, then a hit with its fields', () async {
      expect(await store.lookup(lookupRequest('{count} selected')), {'hit': null, 'bad_value_hashes': <String>[]});
      await store.put(putRequest(level: 'translated'));
      final hit = (await store.lookup(lookupRequest('{count} selected')))['hit']! as Map<String, Object?>;
      expect(hit, {
        'id': 't1', 'source_id': 's1', 'context_key': 'default', 'locale': 'de', 'value': '{count} ausgewählt',
        'value_sha256': textHash('{count} ausgewählt'), 'status': 'validated', 'project': 'demo_app',
        'engine': 'ollama', 'model': 'demo-model', 'prompt_version': 'p4', 'validator_version': '3',
        'level': 'translated',
      });
    });

    test('a machine row is not a hit (plan 7.4 rule 1)', () async {
      await store.put(putRequest(status: 'machine'));
      expect((await store.lookup(lookupRequest('{count} selected')))['hit'], isNull);
    });

    test('share off returns only the asking project\'s rows (rule 6)', () async {
      await store.put(putRequest(project: 'app_a'));
      expect((await store.lookup(lookupRequest('{count} selected', project: 'app_b')))['hit'], isNotNull);
      expect((await store.lookup(lookupRequest('{count} selected', project: 'app_b', share: 'off')))['hit'], isNull);
      expect((await store.lookup(lookupRequest('{count} selected', project: 'app_a', share: 'off')))['hit'], isNotNull);
      await expectLater(store.lookup(lookupRequest('x', share: 'fuzzy')), throwsTmError('bad_request'));
    });
  });

  group('mark_bad', () {
    test('ends the hit, lists the hash, counts usages and blocks the value', () async {
      await store.put(putRequest());
      await store.put(putRequest(key: 'second'));
      await store.put(putRequest(locale: 'fr', value: '{count} sélectionnés'));
      expect(await store.markBad({'id': 't1', 'reason': 'wrong plural form', 'actor': 'reviewer'}),
          {'id': 't1', 'affected_usages': 2});
      final result = await store.lookup(lookupRequest('{count} selected'));
      expect(result['hit'], isNull);
      expect(result['bad_value_hashes'], [textHash('{count} ausgewählt')]);
      await expectLater(store.put(putRequest()), throwsTmError('value_marked_bad'));
      // Another locale is untouched.
      expect((await store.lookup(lookupRequest('{count} selected', locale: 'fr')))['hit'], isNotNull);
      final event = await (db.select(db.events)..where((e) => e.kind.equals('mark_bad'))).getSingle();
      expect([event.actor, event.reason, event.translationId], ['reviewer', 'wrong plural form', 1]);
    });

    test('unknown ids are not_found', () async {
      for (final id in ['t99', 's1', 'x', 't']) {
        await expectLater(store.markBad({'id': id, 'reason': 'r', 'actor': 'owner'}), throwsTmError('not_found'));
      }
    });
  });

  test('usages lists locale values per key', () async {
    await store.put(putRequest());
    await store.put(putRequest(locale: 'fr', value: '{count} sélectionnés'));
    expect(await store.usages({'source_id': 's1'}), {
      'usages': [
        {
          'project': 'demo_app', 'resource': 'lib/l10n/app_en.arb', 'key': 'selectedCount',
          'context_key': 'default', 'active': true,
          'locale_values': {'de': textHash('{count} ausgewählt'), 'fr': textHash('{count} sélectionnés')},
        },
      ],
    });
    await expectLater(store.usages({'source_id': 't1'}), throwsTmError('not_found'));
  });

  group('export', () {
    test('sorted JSONL per locale, bad rows kept, manifest updated', () async {
      await store.put(putRequest());
      await store.put(putRequest(source: 'Cancel', value: 'Abbrechen', key: 'cancel'));
      await store.put(putRequest(source: 'Cancel', value: 'Stornieren', key: 'cancel', status: 'machine',
          locale: 'fr'));
      await store.markBad({'id': 't3', 'reason': 'not French', 'actor': 'reviewer'});
      final out = Directory('${hub.path}/export');
      expect(await store.export({'out_dir': out.absolute.path}), {'files': ['de.jsonl', 'fr.jsonl'], 'rows': 3});
      final de = File('${out.path}/de.jsonl').readAsStringSync();
      expect(de.split('\n'), [
        '{"context":"default","engine":"ollama","model":"demo-model","prompt_version":"p4","source":"Cancel",'
            '"status":"validated","value":"Abbrechen"}',
        '{"context":"default","engine":"ollama","model":"demo-model","prompt_version":"p4",'
            '"source":"{count} selected","status":"validated","value":"{count} ausgewählt"}',
        '',
      ]);
      expect(File('${out.path}/fr.jsonl').readAsStringSync(), contains('"status":"bad"'));
      final manifest = Manifest.read(hub)!;
      expect(manifest.lastExport!['rows'], 3);
      expect(manifest.rows, {'source_strings': 2, 'translations': 3});
      // Same memory, same bytes (the task 5 round trip depends on it).
      await store.export({'out_dir': out.absolute.path});
      expect(File('${out.path}/de.jsonl').readAsStringSync(), de);
    });

    test('needs an absolute folder', () async {
      await expectLater(store.export({'out_dir': 'relative/path'}), throwsTmError('bad_request'));
    });
  });

  group('level_event', () {
    /// The first record of the levels.jsonl fixture (written by the hub's LevelStore).
    Map<String, Object?> record() =>
        jsonDecode(File('$fixtures/levels.jsonl').readAsLinesSync().first) as Map<String, Object?>;

    test('stores one level record once', () async {
      final rec = record();
      expect(await store.call('level_event', {'project': 'demo_app', 'record': rec}),
          {'id': rec['id'], 'created': true});
      expect(await store.call('level_event', {'project': 'demo_app', 'record': rec}),
          {'id': rec['id'], 'created': false});
      final rows = await db.select(db.events).get();
      expect(rows, hasLength(1));
      expect([rows.single.levelFrom, rows.single.levelTo, rows.single.project], ['missing', 'translated', 'demo_app']);
    });

    test('refuses a record that is not levels.v1', () async {
      await expectLater(store.call('level_event', {'project': 'demo_app', 'record': {'schema': 'x'}}),
          throwsTmError('bad_request'));
      await expectLater(store.call('level_event', {'project': 'demo_app'}), throwsTmError('bad_request'));
      await expectLater(store.call('level_event', {'record': record()}), throwsTmError('bad_request'));
      expect(await db.select(db.events).get(), isEmpty);
    });
  });

  test('unknown calls are not_found', () async {
    await expectLater(store.call('drop_everything', {}), throwsTmError('not_found'));
  });

  test('the manifest is readable by the Python settings guard shape', () {
    // hub.memory.tm_settings.read_manifest needs schema, database, rows (object) and user_version (int).
    final data = jsonDecode(File('${hub.path}/$manifestFileName').readAsStringSync()) as Map<String, Object?>;
    expect(data['schema'], 'tm-manifest.v1');
    expect(data['database'], isA<String>());
    expect(data['rows'], isA<Map<String, Object?>>());
    expect(data['user_version'], isA<int>());
  });
}
