/// The translation memory schema (WS12 task 2) and its migrations (task 7).
///
/// Drift owns the file: `PRAGMA user_version` is [TmDatabase.schemaVersion].
/// Python and the extension open it read-only and accept only the versions
/// in `tm_client.READER_SCHEMA_VERSIONS` (scripts/.shared/hub/memory/tm_client.py),
/// so a migration that changes what readers see adds its number there in the
/// same change.
///
/// Versions:
///
/// * 1 (task 2): source strings, translations, usages, per-locale usage
///   values and an append-only events table.
/// * 2 (task 7, contract C12): `translations.level` next to `status`, and the
///   quality-level history on `events` (`level_from`, `level_to`, actor kind,
///   string identity, the C12 record fields, and the original `levels.jsonl`
///   record so an imported history round-trips).
///
/// The table shapes come from `tm/API.md` (the hub plan section 7.3 that it
/// cites is a local-only file; the API's records are the contract here).
library;

import 'package:drift/drift.dart';

part 'schema.g.dart';

/// The newest schema; equals `PRAGMA user_version` after [TmDatabase] opens.
const int currentSchemaVersion = 2;

/// Every version this service can open and migrate from. A file with any
/// other `user_version` is refused (plan 7.6 loud failure), never guessed at.
const List<int> knownSchemaVersions = [1, 2];

/// One English source text, stored once and found by its hash.
///
/// Why a table of its own: many projects use the same English string, and
/// usages and translations point at it by id.
@DataClassName('SourceStringRow')
class SourceStrings extends Table {
  /// Row id; the API shows it as `s<id>`.
  IntColumn get id => integer().autoIncrement()();

  /// `sha256:<hex>` of the exact UTF-8 source text; unique.
  TextColumn get sourceSha256 => text().unique()();

  /// The English (US English) text itself.
  TextColumn get sourceText => text()();

  /// ISO 8601 UTC time of the first put.
  TextColumn get createdAt => text()();
}

/// One value for (source, context, locale). Old values stay as superseded
/// rows; at most one row per (source, context, locale) is current.
@DataClassName('TranslationRow')
@TableIndex(name: 'translations_lookup', columns: {#sourceId, #contextKey, #locale})
class Translations extends Table {
  /// Row id; the API shows it as `t<id>`.
  IntColumn get id => integer().autoIncrement()();

  /// The source string this value translates.
  IntColumn get sourceId => integer().references(SourceStrings, #id)();

  /// Disambiguates one English text used with different meanings.
  TextColumn get contextKey => text()();

  /// Target locale (BCP 47 as the hub writes it).
  TextColumn get locale => text()();

  /// The translated text.
  TextColumn get value => text()();

  /// `sha256:<hex>` of [value]; the idempotency key of `put`.
  TextColumn get valueSha256 => text()();

  /// `machine`, `validated`, `reviewed`, `manual`, `bad` or `parked`.
  TextColumn get status => text()();

  /// The project that wrote the value (for `share: off` lookups).
  TextColumn get project => text()();

  /// Provenance fields from `put`; null when the writer had none.
  TextColumn get engine => text().nullable()();
  TextColumn get model => text().nullable()();
  TextColumn get modelDigest => text().nullable()();
  TextColumn get promptVersion => text().nullable()();
  TextColumn get placeholderMode => text().nullable()();

  /// The hub validator version that passed the value.
  TextColumn get validatorVersion => text()();

  /// True for the one live row of (source, context, locale).
  BoolColumn get isCurrent => boolean()();

  /// The row that replaced this one, when superseded.
  IntColumn get supersededBy => integer().nullable()();

  /// Why the value was marked bad (`mark_bad`), else null.
  TextColumn get badReason => text().nullable()();

  /// ISO 8601 UTC time the row was written.
  TextColumn get createdAt => text()();

  /// Contract C12 quality level (schema 2); null when the writer gave none.
  TextColumn get level => text().nullable()();
}

/// Where a source string is used: one row per (project, resource, key).
@DataClassName('UsageRow')
class Usages extends Table {
  TextColumn get project => text()();

  /// Project-relative resource path, for example `lib/l10n/app_en.arb`.
  TextColumn get resource => text()();

  /// The key inside the resource.
  TextColumn get stringKey => text()();

  /// The source string the key holds now.
  IntColumn get sourceId => integer().references(SourceStrings, #id)();

  TextColumn get contextKey => text()();

  /// False once the key no longer exists in the project (kept for history).
  BoolColumn get active => boolean()();

  /// ISO 8601 UTC time of the last put for this usage.
  TextColumn get updatedAt => text()();

  @override
  Set<Column<Object>> get primaryKey => {project, resource, stringKey};
}

/// The value hash each usage holds per locale (what `mark_bad` counts).
@DataClassName('UsageValueRow')
class UsageValues extends Table {
  TextColumn get project => text()();
  TextColumn get resource => text()();
  TextColumn get stringKey => text()();
  TextColumn get locale => text()();

  /// `sha256:<hex>` of the value the project holds for this locale.
  TextColumn get valueSha256 => text()();

  @override
  Set<Column<Object>> get primaryKey => {project, resource, stringKey, locale};
}

/// Append-only history: every create, supersede and bad mark (schema 1),
/// plus every C12 quality-level change (schema 2). Never updated or deleted.
@DataClassName('EventRow')
@TableIndex(name: 'events_record_id', columns: {#recordId}, unique: true)
@TableIndex(name: 'events_string', columns: {#project, #resource, #stringKey, #locale})
class Events extends Table {
  IntColumn get id => integer().autoIncrement()();

  /// ISO 8601 UTC time of the change.
  TextColumn get at => text()();

  /// The translation row concerned; null for an imported level record that
  /// names a string, not a memory row.
  IntColumn get translationId => integer().nullable()();

  /// `create`, `supersede`, `mark_bad`, or a C12 action (`write`, `fail`, ...).
  TextColumn get kind => text()();

  /// Who acted: a role, a reviewer label or an engine and model; never a
  /// person's real name (tm/API.md `mark_bad`).
  TextColumn get actor => text()();

  TextColumn get reason => text().nullable()();

  // ----- schema 2 (task 7, contract C12) -----

  TextColumn get levelFrom => text().nullable()();
  TextColumn get levelTo => text().nullable()();

  /// C12 actor kind (`engine`, `validator`, `owner`, ...).
  TextColumn get actorKind => text().nullable()();

  /// String identity of a level record (C12 "String").
  TextColumn get project => text().nullable()();
  TextColumn get resource => text().nullable()();
  TextColumn get stringKey => text().nullable()();
  TextColumn get locale => text().nullable()();

  /// The `levels.jsonl` record id; unique, so an import runs twice safely.
  TextColumn get recordId => text().nullable()();
  TextColumn get findingId => text().nullable()();

  /// The `actions` row of a bulk action (plan 8.5).
  TextColumn get actionId => text().nullable()();
  TextColumn get valueHashBefore => text().nullable()();
  TextColumn get valueHashAfter => text().nullable()();
  TextColumn get sourceHashBefore => text().nullable()();
  TextColumn get sourceHashAfter => text().nullable()();

  /// The imported record as one JSON object with sorted keys, so fields this
  /// table has no column for (for example the WS27 base hashes) are kept.
  TextColumn get record => text().nullable()();
}

/// The Drift database over one `tm.sqlite` file.
@DriftDatabase(tables: [SourceStrings, Translations, Usages, UsageValues, Events])
class TmDatabase extends _$TmDatabase {
  /// Wraps an executor that [TmOpener] built after its loud-failure checks.
  TmDatabase(super.e);

  @override
  int get schemaVersion => currentSchemaVersion;

  @override
  MigrationStrategy get migration => MigrationStrategy(
        // A new file: every table and index at the current version.
        onCreate: (m) => m.createAll(),
        onUpgrade: (m, from, to) async {
          // 1 -> 2 (task 7): the C12 level column and the level history fields.
          // Each step adds columns only, so a schema-1 reader that selects its
          // own columns by name still works on the file (B-ro readers).
          if (from < 2) {
            await m.addColumn(translations, translations.level);
            for (final column in [
              events.levelFrom,
              events.levelTo,
              events.actorKind,
              events.project,
              events.resource,
              events.stringKey,
              events.locale,
              events.recordId,
              events.findingId,
              events.actionId,
              events.valueHashBefore,
              events.valueHashAfter,
              events.sourceHashBefore,
              events.sourceHashAfter,
              events.record,
            ]) {
              await m.addColumn(events, column);
            }
            await m.create(eventsRecordId);
            await m.create(eventsString);
          }
        },
        beforeOpen: (details) async {
          // Foreign keys are off by default in SQLite; the usage and
          // translation rows must point at real source strings.
          await customStatement('PRAGMA foreign_keys = ON');
        },
      );
}
