/// Loud failure (hub plan 7.6, WS12 task 3): a bad file is refused and nothing is created.
library;

import 'dart:io';
import 'dart:typed_data';

import 'package:saropa_tm/saropa_tm.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

import 'helpers.dart';

/// Open [hub] expecting a refusal; the folder must be unchanged afterwards.
Future<OpenedTm> expectRefused(Directory hub, Pattern reason) async {
  final before = listing(hub);
  final opened = await openTm(database: dbFile(hub), hubDir: hub);
  expect(opened.state, DatabaseState.refused);
  expect(opened.db, isNull);
  expect(opened.reason, contains(reason));
  expect(listing(hub), before, reason: 'a refused open must create or change nothing');
  return opened;
}

/// A valid manifest for the hub's database with [rows].
void writeManifest(Directory hub, Map<String, int> rows, {int version = currentSchemaVersion}) =>
    Manifest.write(hub, database: dbFile(hub).path, rows: rows, userVersion: version);

/// A current-schema database holding [sources] source strings and one translation each.
Future<void> seed(Directory hub, int sources) async {
  final opened = await openTm(database: dbFile(hub), hubDir: hub);
  final store = TmStore(opened);
  for (var i = 0; i < sources; i++) {
    await store.put(putRequest(source: 'String $i', value: 'Zeichenkette $i', key: 'k$i'));
  }
  await opened.db!.close();
}

void main() {
  test('missing file while a manifest exists', () async {
    final hub = tempHub();
    writeManifest(hub, {'source_strings': 10, 'translations': 10});
    await expectRefused(hub, 'missing');
  });

  test('missing file without a manifest is a first start, not an error', () async {
    final hub = tempHub();
    final opened = await openHub(hub);
    expect(opened.state, DatabaseState.ready);
    expect(dbFile(hub).existsSync(), isTrue);
  });

  test('the database path is a folder', () async {
    final hub = tempHub();
    dbFile(hub).createSync();
    dbFile(hub).deleteSync();
    Directory(dbFile(hub).path).createSync();
    await expectRefused(hub, 'not a file');
  });

  test('the file is not SQLite', () async {
    final hub = tempHub();
    dbFile(hub).writeAsStringSync('this is not a database, it is a text file long enough to fill a header.' * 20);
    await expectRefused(hub, 'cannot be read');
  });

  test('a damaged page fails quick_check', () async {
    final hub = tempHub();
    await seed(hub, 400);
    File('${hub.path}/$manifestFileName').deleteSync();
    // Overwrite the middle of page 3 (a table or index b-tree page) with
    // garbage; the header and page 1 stay valid, so SQLite opens the file
    // and only an integrity check notices.
    final file = dbFile(hub);
    final bytes = file.readAsBytesSync();
    final pageSize = ByteData.sublistView(bytes, 16, 18).getUint16(0);
    for (var i = pageSize * 2 + 8; i < pageSize * 3 - 8; i++) {
      bytes[i] = 0xA5;
    }
    file.writeAsBytesSync(bytes);
    await expectRefused(hub, RegExp('quick_check|cannot be read|tables'));
  });

  test('an unknown user_version', () async {
    final hub = tempHub();
    await seed(hub, 1);
    final db = sqlite3.open(dbFile(hub).path)..execute('PRAGMA user_version = 99');
    db.close();
    await expectRefused(hub, 'unknown schema: user_version 99');
  });

  test('another program\'s SQLite file (user_version 0)', () async {
    final hub = tempHub();
    final db = sqlite3.open(dbFile(hub).path)..execute('CREATE TABLE notes (body TEXT)');
    db.close();
    await expectRefused(hub, 'user_version 0');
  });

  test('a known user_version without the tables', () async {
    final hub = tempHub();
    final db = sqlite3.open(dbFile(hub).path)
      ..execute('CREATE TABLE notes (body TEXT)')
      ..execute('PRAGMA user_version = 2');
    db.close();
    await expectRefused(hub, 'tables');
  });

  test('an unreadable manifest', () async {
    final hub = tempHub();
    await seed(hub, 1);
    File('${hub.path}/$manifestFileName').writeAsStringSync('{not json');
    await expectRefused(hub, manifestFileName);
  });

  group('row count', () {
    test('more than 1% below the manifest stops writes and keeps the manifest', () async {
      final hub = tempHub();
      await seed(hub, 100);
      writeManifest(hub, {'source_strings': 102, 'translations': 100});
      final manifestBefore = File('${hub.path}/$manifestFileName').readAsStringSync();
      final opened = await openHub(hub);
      expect(opened.state, DatabaseState.writesStopped);
      expect(opened.reason, contains('source_strings has 100 rows'));
      final store = TmStore(opened);
      expect((await store.health())['database_state'], 'writes_stopped');
      expect((await store.health())['writes_allowed'], isFalse);
      await expectLater(store.put(putRequest(source: 'new', value: 'neu', key: 'n')), throwsTmError('writes_stopped'));
      await expectLater(store.markBad({'id': 't1', 'reason': 'x', 'actor': 'owner'}), throwsTmError('writes_stopped'));
      // Reads still work: the owner can look before deciding.
      final lookup = await store.lookup({'source_sha256': textHash('String 1'), 'context_key': 'default',
          'locale': 'de', 'project': 'demo_app', 'share': 'exact'});
      expect(lookup['hit'], isNotNull);
      expect(File('${hub.path}/$manifestFileName').readAsStringSync(), manifestBefore);
    });

    test('exactly 1% below is still ready', () async {
      final hub = tempHub();
      await seed(hub, 99);
      writeManifest(hub, {'source_strings': 100, 'translations': 100});
      expect((await openHub(hub)).state, DatabaseState.ready);
    });

    test('a drop on an old schema is refused without migrating', () async {
      final hub = tempHub();
      loadSqlFixture('schema_v1.sql', dbFile(hub));
      writeManifest(hub, {'source_strings': 50, 'translations': 50}, version: 1);
      await expectRefused(hub, 'needs a schema migration');
    });
  });

  test('a refused database answers health and refuses every other call', () async {
    final hub = tempHub();
    writeManifest(hub, {'source_strings': 1});
    final store = TmStore(await openTm(database: dbFile(hub), hubDir: hub));
    final health = await store.health();
    expect(health['database_state'], 'refused');
    expect(health['writes_allowed'], isFalse);
    await expectLater(store.call('lookup', {}), throwsTmError('database_refused'));
    await expectLater(store.call('put', putRequest()), throwsTmError('database_refused'));
    await expectLater(store.call('usages', {'source_id': 's1'}), throwsTmError('database_refused'));
    expect(dbFile(hub).existsSync(), isFalse);
  });
}
