/// Shared test helpers: temporary hub folders, fixture databases, request builders.
///
/// Every test works in a fresh folder under the system temp folder and
/// deletes it afterwards; nothing touches a real hub folder or database.
library;

import 'dart:io';

import 'package:saropa_tm/saropa_tm.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

/// The fixtures folder (tests run with tm/ as the working folder).
const String fixtures = 'test/fixtures';

/// A new temporary hub folder, deleted when the test ends.
Directory tempHub() {
  final dir = Directory.systemTemp.createTempSync('saropa_tm_test_');
  addTearDown(() {
    // Windows keeps a file locked while a handle is open; tests close first,
    // and a failed delete must not hide the test's own result.
    try {
      dir.deleteSync(recursive: true);
    } on FileSystemException {
      // Left for the OS temp cleanup.
    }
  });
  return dir;
}

/// `tm.sqlite` in [hub].
File dbFile(Directory hub) => File('${hub.path}${Platform.pathSeparator}tm.sqlite');

/// Build a database file at [target] from an SQL fixture (for example schema_v1.sql).
void loadSqlFixture(String name, File target) {
  final db = sqlite3.open(target.path);
  try {
    db.execute(File('$fixtures/$name').readAsStringSync());
  } finally {
    db.close();
  }
}

/// Open the hub's database and close it when the test ends.
Future<OpenedTm> openHub(Directory hub) async {
  final opened = await openTm(database: dbFile(hub), hubDir: hub);
  addTearDown(() async => opened.db?.close());
  return opened;
}

/// Names and sizes of every file in [dir], to prove a refusal created nothing.
Map<String, int> listing(Directory dir) => {
      for (final entity in dir.listSync(recursive: true))
        entity.path: entity is File ? entity.lengthSync() : -1,
    };

/// A complete, valid `put` request; [overrides] replace fields (null removes one).
Map<String, Object?> putRequest({String source = '{count} selected', String value = '{count} ausgewählt',
    String status = 'validated', String locale = 'de', String project = 'demo_app', String key = 'selectedCount',
    String? level, Map<String, Object?> overrides = const {}}) {
  final request = <String, Object?>{
    'source_text': source,
    'source_sha256': textHash(source),
    'context_key': 'default',
    'locale': locale,
    'value': value,
    'value_sha256': textHash(value),
    'status': status,
    'project': project,
    'resource': 'lib/l10n/app_en.arb',
    'key': key,
    'validator_version': '3',
    'actor': 'pipeline',
    'engine': 'ollama',
    'model': 'demo-model',
    'model_digest': null,
    'prompt_version': 'p4',
    'placeholder_mode': 'masked',
    'level': level,
  };
  overrides.forEach((k, v) => v == null ? request.remove(k) : request[k] = v);
  return request;
}

/// A matcher for a [TmError] with [code].
Matcher throwsTmError(String code) =>
    throwsA(isA<TmError>().having((e) => e.code, 'code', code));
