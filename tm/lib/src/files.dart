/// The two small JSON files the service keeps in the hub folder (tm/API.md):
/// `tm.manifest.json` (row counts the loud-failure check compares against)
/// and `tm.service.json` (port and per-start token for the Python client).
///
/// Field names and schema strings must match the Python readers:
/// `hub.memory.tm_settings` (manifest) and `hub.memory.tm_client` (service file).
library;

import 'dart:convert';
import 'dart:io';

/// File names and schema ids, each in one place.
const String manifestFileName = 'tm.manifest.json';
const String manifestSchema = 'tm-manifest.v1';
const String serviceFileName = 'tm.service.json';
const String serviceSchema = 'tm-service.v1';

/// The API version this service speaks (tm/API.md title).
const int apiVersion = 1;

/// The service's own version, shown by `health`.
const String serviceVersion = '0.1.0';

/// ISO 8601 UTC time to the second, the form the Python side writes.
String utcNow() {
  final now = DateTime.now().toUtc();
  // Drop the milliseconds so the text matches Python's `...T10:00:00Z`.
  return '${now.toIso8601String().split('.').first}Z';
}

/// Write [data] as JSON to [file] through a temporary file and a rename, so
/// a reader never sees half a file and a crash leaves the old file whole.
void writeJsonAtomic(File file, Map<String, Object?> data) {
  final temp = File('${file.path}.tmp');
  temp.writeAsStringSync('${const JsonEncoder.withIndent('  ').convert(data)}\n', flush: true);
  temp.renameSync(file.path);
}

/// What `tm.manifest.json` says; null fields were absent.
class Manifest {
  /// The database path the manifest was written for.
  final String database;

  /// Row count per table at the last start or export.
  final Map<String, int> rows;

  /// `PRAGMA user_version` at that time.
  final int? userVersion;

  /// The last export (`at`, `rows`), kept across starts.
  final Map<String, Object?>? lastExport;

  /// Holds the parsed fields.
  Manifest({required this.database, required this.rows, this.userVersion, this.lastExport});

  /// The manifest in [hubDir], null when there is none (a first start).
  ///
  /// A manifest that exists but cannot be read is an error, not "no
  /// manifest": treating it as absent would let a missing database be
  /// created empty over the history (plan 7.6, incident C10).
  static Manifest? read(Directory hubDir) {
    final file = File('${hubDir.path}${Platform.pathSeparator}$manifestFileName');
    if (!file.existsSync()) {
      return null;
    }
    final Object? data;
    try {
      data = jsonDecode(file.readAsStringSync());
    } on Object catch (error) {
      throw ManifestError('$manifestFileName cannot be read: $error');
    }
    if (data is! Map<String, Object?> || data['schema'] != manifestSchema || data['database'] is! String) {
      throw ManifestError('$manifestFileName: schema must be $manifestSchema with a database path');
    }
    final rows = <String, int>{};
    final rawRows = data['rows'];
    // Rows may be absent in a manifest written before the first export; any
    // value present must be a whole number, or the 1% check would guess.
    if (rawRows != null) {
      if (rawRows is! Map<String, Object?>) {
        throw ManifestError('$manifestFileName: rows must be an object');
      }
      for (final entry in rawRows.entries) {
        final count = entry.value;
        if (count is! int || count < 0) {
          throw ManifestError('$manifestFileName: rows.${entry.key} must be a whole number');
        }
        rows[entry.key] = count;
      }
    }
    final version = data['user_version'];
    final lastExport = data['last_export'];
    return Manifest(
      database: data['database']! as String,
      rows: rows,
      userVersion: version is int ? version : null,
      lastExport: lastExport is Map<String, Object?> ? lastExport : null,
    );
  }

  /// Write a manifest for [database] with [rows] to [hubDir].
  static void write(Directory hubDir, {required String database, required Map<String, int> rows,
      required int userVersion, Map<String, Object?>? lastExport}) {
    writeJsonAtomic(File('${hubDir.path}${Platform.pathSeparator}$manifestFileName'), {
      'schema': manifestSchema,
      'database': database,
      'rows': rows,
      'user_version': userVersion,
      'updated_at': utcNow(),
      // Only written once an export happened, as in tm/API.md's example.
      if (lastExport != null) 'last_export': lastExport,
    });
  }
}

/// A manifest that exists but is not a valid `tm-manifest.v1` file.
class ManifestError implements Exception {
  /// What is wrong, naming the file.
  final String message;

  /// Holds the message.
  ManifestError(this.message);

  @override
  String toString() => message;
}

/// Path of `tm.service.json` in [hubDir].
File serviceFile(Directory hubDir) => File('${hubDir.path}${Platform.pathSeparator}$serviceFileName');

/// Write `tm.service.json` once the server listens (tm/API.md "Discovery").
///
/// The token is in this file, so it relies on the hub folder being readable
/// only by the logged-on user (LOCAL-VERIFY on Windows, tm/API.md).
void writeServiceFile(Directory hubDir, {required int port, required String token}) {
  writeJsonAtomic(serviceFile(hubDir), {
    'schema': serviceSchema,
    'api': apiVersion,
    'port': port,
    'token': token,
    'pid': pid,
    'started_at': utcNow(),
  });
}
