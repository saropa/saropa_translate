/// Schema creation and migration from every earlier version's fixture (WS12 tasks 2 and 7).
library;

import 'dart:io';

import 'package:saropa_tm/saropa_tm.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

import 'helpers.dart';

/// `PRAGMA table_info` of every table and the index definitions: what a
/// reader sees. A migrated file must look exactly like a new one.
Map<String, Object?> shape(File file) {
  final db = sqlite3.open(file.path, mode: OpenMode.readOnly);
  try {
    final tables = db
        .select("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        .map((r) => r['name'] as String);
    return {
      for (final table in tables)
        table: db
            .select('PRAGMA table_info("$table")')
            .map((r) => '${r['name']} ${r['type']} notnull=${r['notnull']} pk=${r['pk']}')
            .toList(),
      'indexes': db
          .select("SELECT name, tbl_name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL ORDER BY name")
          .map((r) => '${r['name']} on ${r['tbl_name']}')
          .toList(),
      'user_version': db.select('PRAGMA user_version').first.values.first,
    };
  } finally {
    db.close();
  }
}

void main() {
  test('a new file gets the current schema and a manifest', () async {
    final hub = tempHub();
    final opened = await openHub(hub);
    expect(opened.state, DatabaseState.ready);
    expect(opened.schemaVersion, currentSchemaVersion);
    final manifest = Manifest.read(hub)!;
    expect(manifest.rows, {'source_strings': 0, 'translations': 0});
    expect(manifest.userVersion, currentSchemaVersion);
    expect(manifest.database, dbFile(hub).path);
  });

  test('every known version except the newest has a fixture', () {
    // A new schema version must ship the fixture of the version before it.
    for (final version in knownSchemaVersions.where((v) => v < currentSchemaVersion)) {
      expect(File('$fixtures/schema_v$version.sql').existsSync(), isTrue, reason: 'schema_v$version.sql');
    }
  });

  group('from schema 1', () {
    late Directory hub;
    late OpenedTm opened;

    setUp(() async {
      hub = tempHub();
      loadSqlFixture('schema_v1.sql', dbFile(hub));
      opened = await openHub(hub);
    });

    test('ends at the current version with the same shape as a new file', () async {
      expect(opened.state, DatabaseState.ready);
      expect(opened.schemaVersion, currentSchemaVersion);
      await opened.db!.close();
      final fresh = tempHub();
      await (await openHub(fresh)).db!.close();
      expect(shape(dbFile(hub)), shape(dbFile(fresh)));
    });

    test('keeps every row and fills the new columns with null', () async {
      final db = opened.db!;
      expect(await countRows(db), {'source_strings': 2, 'translations': 5});
      final events = await db.select(db.events).get();
      expect(events, hasLength(6));
      expect(events.every((e) => e.levelFrom == null && e.recordId == null), isTrue);
      final rows = await db.select(db.translations).get();
      expect(rows.every((r) => r.level == null), isTrue);
    });

    test('writes a backup of the schema-1 file before migrating', () {
      final backup = opened.backup!;
      expect(backup.path, endsWith('tm.sqlite.v1.bak'));
      final db = sqlite3.open(backup.path, mode: OpenMode.readOnly);
      addTearDown(db.close);
      expect(db.select('PRAGMA user_version').first.values.first, 1);
      expect(db.select('SELECT COUNT(*) AS n FROM translations').first['n'], 5);
    });

    test('the migrated data answers lookups', () async {
      final store = TmStore(opened);
      final result = await store.lookup({
        'source_sha256': textHash('Cancel'),
        'context_key': 'default',
        'locale': 'de',
        'project': 'other_app',
        'share': 'exact',
      });
      final hit = result['hit']! as Map<String, Object?>;
      expect(hit['value'], 'Abbrechen');
      expect(hit['status'], 'reviewed');
      expect(hit['level'], isNull);
      expect(result['bad_value_hashes'], [textHash('Stornieren')]);
    });

    test('a second open migrates nothing and writes no second backup', () async {
      await opened.db!.close();
      final again = await openHub(hub);
      expect(again.state, DatabaseState.ready);
      expect(again.backup, isNull);
      expect(hub.listSync().whereType<File>().where((f) => f.path.endsWith('.bak')), hasLength(1));
    });
  });
}
