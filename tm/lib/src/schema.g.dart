// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'schema.dart';

// ignore_for_file: type=lint
class $SourceStringsTable extends SourceStrings
    with TableInfo<$SourceStringsTable, SourceStringRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $SourceStringsTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
    'id',
    aliasedName,
    false,
    hasAutoIncrement: true,
    type: DriftSqlType.int,
    requiredDuringInsert: false,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'PRIMARY KEY AUTOINCREMENT',
    ),
  );
  static const VerificationMeta _sourceSha256Meta = const VerificationMeta(
    'sourceSha256',
  );
  @override
  late final GeneratedColumn<String> sourceSha256 = GeneratedColumn<String>(
    'source_sha256',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
    defaultConstraints: GeneratedColumn.constraintIsAlways('UNIQUE'),
  );
  static const VerificationMeta _sourceTextMeta = const VerificationMeta(
    'sourceText',
  );
  @override
  late final GeneratedColumn<String> sourceText = GeneratedColumn<String>(
    'source_text',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _createdAtMeta = const VerificationMeta(
    'createdAt',
  );
  @override
  late final GeneratedColumn<String> createdAt = GeneratedColumn<String>(
    'created_at',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  @override
  List<GeneratedColumn> get $columns => [
    id,
    sourceSha256,
    sourceText,
    createdAt,
  ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'source_strings';
  @override
  VerificationContext validateIntegrity(
    Insertable<SourceStringRow> instance, {
    bool isInserting = false,
  }) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('source_sha256')) {
      context.handle(
        _sourceSha256Meta,
        sourceSha256.isAcceptableOrUnknown(
          data['source_sha256']!,
          _sourceSha256Meta,
        ),
      );
    } else if (isInserting) {
      context.missing(_sourceSha256Meta);
    }
    if (data.containsKey('source_text')) {
      context.handle(
        _sourceTextMeta,
        sourceText.isAcceptableOrUnknown(data['source_text']!, _sourceTextMeta),
      );
    } else if (isInserting) {
      context.missing(_sourceTextMeta);
    }
    if (data.containsKey('created_at')) {
      context.handle(
        _createdAtMeta,
        createdAt.isAcceptableOrUnknown(data['created_at']!, _createdAtMeta),
      );
    } else if (isInserting) {
      context.missing(_createdAtMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  SourceStringRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return SourceStringRow(
      id: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}id'],
      )!,
      sourceSha256: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}source_sha256'],
      )!,
      sourceText: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}source_text'],
      )!,
      createdAt: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}created_at'],
      )!,
    );
  }

  @override
  $SourceStringsTable createAlias(String alias) {
    return $SourceStringsTable(attachedDatabase, alias);
  }
}

class SourceStringRow extends DataClass implements Insertable<SourceStringRow> {
  /// Row id; the API shows it as `s<id>`.
  final int id;

  /// `sha256:<hex>` of the exact UTF-8 source text; unique.
  final String sourceSha256;

  /// The English (US English) text itself.
  final String sourceText;

  /// ISO 8601 UTC time of the first put.
  final String createdAt;
  const SourceStringRow({
    required this.id,
    required this.sourceSha256,
    required this.sourceText,
    required this.createdAt,
  });
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    map['source_sha256'] = Variable<String>(sourceSha256);
    map['source_text'] = Variable<String>(sourceText);
    map['created_at'] = Variable<String>(createdAt);
    return map;
  }

  SourceStringsCompanion toCompanion(bool nullToAbsent) {
    return SourceStringsCompanion(
      id: Value(id),
      sourceSha256: Value(sourceSha256),
      sourceText: Value(sourceText),
      createdAt: Value(createdAt),
    );
  }

  factory SourceStringRow.fromJson(
    Map<String, dynamic> json, {
    ValueSerializer? serializer,
  }) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return SourceStringRow(
      id: serializer.fromJson<int>(json['id']),
      sourceSha256: serializer.fromJson<String>(json['sourceSha256']),
      sourceText: serializer.fromJson<String>(json['sourceText']),
      createdAt: serializer.fromJson<String>(json['createdAt']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'sourceSha256': serializer.toJson<String>(sourceSha256),
      'sourceText': serializer.toJson<String>(sourceText),
      'createdAt': serializer.toJson<String>(createdAt),
    };
  }

  SourceStringRow copyWith({
    int? id,
    String? sourceSha256,
    String? sourceText,
    String? createdAt,
  }) => SourceStringRow(
    id: id ?? this.id,
    sourceSha256: sourceSha256 ?? this.sourceSha256,
    sourceText: sourceText ?? this.sourceText,
    createdAt: createdAt ?? this.createdAt,
  );
  SourceStringRow copyWithCompanion(SourceStringsCompanion data) {
    return SourceStringRow(
      id: data.id.present ? data.id.value : this.id,
      sourceSha256: data.sourceSha256.present
          ? data.sourceSha256.value
          : this.sourceSha256,
      sourceText: data.sourceText.present
          ? data.sourceText.value
          : this.sourceText,
      createdAt: data.createdAt.present ? data.createdAt.value : this.createdAt,
    );
  }

  @override
  String toString() {
    return (StringBuffer('SourceStringRow(')
          ..write('id: $id, ')
          ..write('sourceSha256: $sourceSha256, ')
          ..write('sourceText: $sourceText, ')
          ..write('createdAt: $createdAt')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(id, sourceSha256, sourceText, createdAt);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is SourceStringRow &&
          other.id == this.id &&
          other.sourceSha256 == this.sourceSha256 &&
          other.sourceText == this.sourceText &&
          other.createdAt == this.createdAt);
}

class SourceStringsCompanion extends UpdateCompanion<SourceStringRow> {
  final Value<int> id;
  final Value<String> sourceSha256;
  final Value<String> sourceText;
  final Value<String> createdAt;
  const SourceStringsCompanion({
    this.id = const Value.absent(),
    this.sourceSha256 = const Value.absent(),
    this.sourceText = const Value.absent(),
    this.createdAt = const Value.absent(),
  });
  SourceStringsCompanion.insert({
    this.id = const Value.absent(),
    required String sourceSha256,
    required String sourceText,
    required String createdAt,
  }) : sourceSha256 = Value(sourceSha256),
       sourceText = Value(sourceText),
       createdAt = Value(createdAt);
  static Insertable<SourceStringRow> custom({
    Expression<int>? id,
    Expression<String>? sourceSha256,
    Expression<String>? sourceText,
    Expression<String>? createdAt,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (sourceSha256 != null) 'source_sha256': sourceSha256,
      if (sourceText != null) 'source_text': sourceText,
      if (createdAt != null) 'created_at': createdAt,
    });
  }

  SourceStringsCompanion copyWith({
    Value<int>? id,
    Value<String>? sourceSha256,
    Value<String>? sourceText,
    Value<String>? createdAt,
  }) {
    return SourceStringsCompanion(
      id: id ?? this.id,
      sourceSha256: sourceSha256 ?? this.sourceSha256,
      sourceText: sourceText ?? this.sourceText,
      createdAt: createdAt ?? this.createdAt,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (sourceSha256.present) {
      map['source_sha256'] = Variable<String>(sourceSha256.value);
    }
    if (sourceText.present) {
      map['source_text'] = Variable<String>(sourceText.value);
    }
    if (createdAt.present) {
      map['created_at'] = Variable<String>(createdAt.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('SourceStringsCompanion(')
          ..write('id: $id, ')
          ..write('sourceSha256: $sourceSha256, ')
          ..write('sourceText: $sourceText, ')
          ..write('createdAt: $createdAt')
          ..write(')'))
        .toString();
  }
}

class $TranslationsTable extends Translations
    with TableInfo<$TranslationsTable, TranslationRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $TranslationsTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
    'id',
    aliasedName,
    false,
    hasAutoIncrement: true,
    type: DriftSqlType.int,
    requiredDuringInsert: false,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'PRIMARY KEY AUTOINCREMENT',
    ),
  );
  static const VerificationMeta _sourceIdMeta = const VerificationMeta(
    'sourceId',
  );
  @override
  late final GeneratedColumn<int> sourceId = GeneratedColumn<int>(
    'source_id',
    aliasedName,
    false,
    type: DriftSqlType.int,
    requiredDuringInsert: true,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'REFERENCES source_strings (id)',
    ),
  );
  static const VerificationMeta _contextKeyMeta = const VerificationMeta(
    'contextKey',
  );
  @override
  late final GeneratedColumn<String> contextKey = GeneratedColumn<String>(
    'context_key',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _localeMeta = const VerificationMeta('locale');
  @override
  late final GeneratedColumn<String> locale = GeneratedColumn<String>(
    'locale',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _valueMeta = const VerificationMeta('value');
  @override
  late final GeneratedColumn<String> value = GeneratedColumn<String>(
    'value',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _valueSha256Meta = const VerificationMeta(
    'valueSha256',
  );
  @override
  late final GeneratedColumn<String> valueSha256 = GeneratedColumn<String>(
    'value_sha256',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _statusMeta = const VerificationMeta('status');
  @override
  late final GeneratedColumn<String> status = GeneratedColumn<String>(
    'status',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _projectMeta = const VerificationMeta(
    'project',
  );
  @override
  late final GeneratedColumn<String> project = GeneratedColumn<String>(
    'project',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _engineMeta = const VerificationMeta('engine');
  @override
  late final GeneratedColumn<String> engine = GeneratedColumn<String>(
    'engine',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _modelMeta = const VerificationMeta('model');
  @override
  late final GeneratedColumn<String> model = GeneratedColumn<String>(
    'model',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _modelDigestMeta = const VerificationMeta(
    'modelDigest',
  );
  @override
  late final GeneratedColumn<String> modelDigest = GeneratedColumn<String>(
    'model_digest',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _promptVersionMeta = const VerificationMeta(
    'promptVersion',
  );
  @override
  late final GeneratedColumn<String> promptVersion = GeneratedColumn<String>(
    'prompt_version',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _placeholderModeMeta = const VerificationMeta(
    'placeholderMode',
  );
  @override
  late final GeneratedColumn<String> placeholderMode = GeneratedColumn<String>(
    'placeholder_mode',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _validatorVersionMeta = const VerificationMeta(
    'validatorVersion',
  );
  @override
  late final GeneratedColumn<String> validatorVersion = GeneratedColumn<String>(
    'validator_version',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _isCurrentMeta = const VerificationMeta(
    'isCurrent',
  );
  @override
  late final GeneratedColumn<bool> isCurrent = GeneratedColumn<bool>(
    'is_current',
    aliasedName,
    false,
    type: DriftSqlType.bool,
    requiredDuringInsert: true,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'CHECK ("is_current" IN (0, 1))',
    ),
  );
  static const VerificationMeta _supersededByMeta = const VerificationMeta(
    'supersededBy',
  );
  @override
  late final GeneratedColumn<int> supersededBy = GeneratedColumn<int>(
    'superseded_by',
    aliasedName,
    true,
    type: DriftSqlType.int,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _badReasonMeta = const VerificationMeta(
    'badReason',
  );
  @override
  late final GeneratedColumn<String> badReason = GeneratedColumn<String>(
    'bad_reason',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _createdAtMeta = const VerificationMeta(
    'createdAt',
  );
  @override
  late final GeneratedColumn<String> createdAt = GeneratedColumn<String>(
    'created_at',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _levelMeta = const VerificationMeta('level');
  @override
  late final GeneratedColumn<String> level = GeneratedColumn<String>(
    'level',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  @override
  List<GeneratedColumn> get $columns => [
    id,
    sourceId,
    contextKey,
    locale,
    value,
    valueSha256,
    status,
    project,
    engine,
    model,
    modelDigest,
    promptVersion,
    placeholderMode,
    validatorVersion,
    isCurrent,
    supersededBy,
    badReason,
    createdAt,
    level,
  ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'translations';
  @override
  VerificationContext validateIntegrity(
    Insertable<TranslationRow> instance, {
    bool isInserting = false,
  }) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('source_id')) {
      context.handle(
        _sourceIdMeta,
        sourceId.isAcceptableOrUnknown(data['source_id']!, _sourceIdMeta),
      );
    } else if (isInserting) {
      context.missing(_sourceIdMeta);
    }
    if (data.containsKey('context_key')) {
      context.handle(
        _contextKeyMeta,
        contextKey.isAcceptableOrUnknown(data['context_key']!, _contextKeyMeta),
      );
    } else if (isInserting) {
      context.missing(_contextKeyMeta);
    }
    if (data.containsKey('locale')) {
      context.handle(
        _localeMeta,
        locale.isAcceptableOrUnknown(data['locale']!, _localeMeta),
      );
    } else if (isInserting) {
      context.missing(_localeMeta);
    }
    if (data.containsKey('value')) {
      context.handle(
        _valueMeta,
        value.isAcceptableOrUnknown(data['value']!, _valueMeta),
      );
    } else if (isInserting) {
      context.missing(_valueMeta);
    }
    if (data.containsKey('value_sha256')) {
      context.handle(
        _valueSha256Meta,
        valueSha256.isAcceptableOrUnknown(
          data['value_sha256']!,
          _valueSha256Meta,
        ),
      );
    } else if (isInserting) {
      context.missing(_valueSha256Meta);
    }
    if (data.containsKey('status')) {
      context.handle(
        _statusMeta,
        status.isAcceptableOrUnknown(data['status']!, _statusMeta),
      );
    } else if (isInserting) {
      context.missing(_statusMeta);
    }
    if (data.containsKey('project')) {
      context.handle(
        _projectMeta,
        project.isAcceptableOrUnknown(data['project']!, _projectMeta),
      );
    } else if (isInserting) {
      context.missing(_projectMeta);
    }
    if (data.containsKey('engine')) {
      context.handle(
        _engineMeta,
        engine.isAcceptableOrUnknown(data['engine']!, _engineMeta),
      );
    }
    if (data.containsKey('model')) {
      context.handle(
        _modelMeta,
        model.isAcceptableOrUnknown(data['model']!, _modelMeta),
      );
    }
    if (data.containsKey('model_digest')) {
      context.handle(
        _modelDigestMeta,
        modelDigest.isAcceptableOrUnknown(
          data['model_digest']!,
          _modelDigestMeta,
        ),
      );
    }
    if (data.containsKey('prompt_version')) {
      context.handle(
        _promptVersionMeta,
        promptVersion.isAcceptableOrUnknown(
          data['prompt_version']!,
          _promptVersionMeta,
        ),
      );
    }
    if (data.containsKey('placeholder_mode')) {
      context.handle(
        _placeholderModeMeta,
        placeholderMode.isAcceptableOrUnknown(
          data['placeholder_mode']!,
          _placeholderModeMeta,
        ),
      );
    }
    if (data.containsKey('validator_version')) {
      context.handle(
        _validatorVersionMeta,
        validatorVersion.isAcceptableOrUnknown(
          data['validator_version']!,
          _validatorVersionMeta,
        ),
      );
    } else if (isInserting) {
      context.missing(_validatorVersionMeta);
    }
    if (data.containsKey('is_current')) {
      context.handle(
        _isCurrentMeta,
        isCurrent.isAcceptableOrUnknown(data['is_current']!, _isCurrentMeta),
      );
    } else if (isInserting) {
      context.missing(_isCurrentMeta);
    }
    if (data.containsKey('superseded_by')) {
      context.handle(
        _supersededByMeta,
        supersededBy.isAcceptableOrUnknown(
          data['superseded_by']!,
          _supersededByMeta,
        ),
      );
    }
    if (data.containsKey('bad_reason')) {
      context.handle(
        _badReasonMeta,
        badReason.isAcceptableOrUnknown(data['bad_reason']!, _badReasonMeta),
      );
    }
    if (data.containsKey('created_at')) {
      context.handle(
        _createdAtMeta,
        createdAt.isAcceptableOrUnknown(data['created_at']!, _createdAtMeta),
      );
    } else if (isInserting) {
      context.missing(_createdAtMeta);
    }
    if (data.containsKey('level')) {
      context.handle(
        _levelMeta,
        level.isAcceptableOrUnknown(data['level']!, _levelMeta),
      );
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  TranslationRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return TranslationRow(
      id: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}id'],
      )!,
      sourceId: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}source_id'],
      )!,
      contextKey: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}context_key'],
      )!,
      locale: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}locale'],
      )!,
      value: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}value'],
      )!,
      valueSha256: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}value_sha256'],
      )!,
      status: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}status'],
      )!,
      project: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}project'],
      )!,
      engine: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}engine'],
      ),
      model: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}model'],
      ),
      modelDigest: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}model_digest'],
      ),
      promptVersion: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}prompt_version'],
      ),
      placeholderMode: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}placeholder_mode'],
      ),
      validatorVersion: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}validator_version'],
      )!,
      isCurrent: attachedDatabase.typeMapping.read(
        DriftSqlType.bool,
        data['${effectivePrefix}is_current'],
      )!,
      supersededBy: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}superseded_by'],
      ),
      badReason: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}bad_reason'],
      ),
      createdAt: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}created_at'],
      )!,
      level: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}level'],
      ),
    );
  }

  @override
  $TranslationsTable createAlias(String alias) {
    return $TranslationsTable(attachedDatabase, alias);
  }
}

class TranslationRow extends DataClass implements Insertable<TranslationRow> {
  /// Row id; the API shows it as `t<id>`.
  final int id;

  /// The source string this value translates.
  final int sourceId;

  /// Disambiguates one English text used with different meanings.
  final String contextKey;

  /// Target locale (BCP 47 as the hub writes it).
  final String locale;

  /// The translated text.
  final String value;

  /// `sha256:<hex>` of [value]; the idempotency key of `put`.
  final String valueSha256;

  /// `machine`, `validated`, `reviewed`, `manual`, `bad` or `parked`.
  final String status;

  /// The project that wrote the value (for `share: off` lookups).
  final String project;

  /// Provenance fields from `put`; null when the writer had none.
  final String? engine;
  final String? model;
  final String? modelDigest;
  final String? promptVersion;
  final String? placeholderMode;

  /// The hub validator version that passed the value.
  final String validatorVersion;

  /// True for the one live row of (source, context, locale).
  final bool isCurrent;

  /// The row that replaced this one, when superseded.
  final int? supersededBy;

  /// Why the value was marked bad (`mark_bad`), else null.
  final String? badReason;

  /// ISO 8601 UTC time the row was written.
  final String createdAt;

  /// Contract C12 quality level (schema 2); null when the writer gave none.
  final String? level;
  const TranslationRow({
    required this.id,
    required this.sourceId,
    required this.contextKey,
    required this.locale,
    required this.value,
    required this.valueSha256,
    required this.status,
    required this.project,
    this.engine,
    this.model,
    this.modelDigest,
    this.promptVersion,
    this.placeholderMode,
    required this.validatorVersion,
    required this.isCurrent,
    this.supersededBy,
    this.badReason,
    required this.createdAt,
    this.level,
  });
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    map['source_id'] = Variable<int>(sourceId);
    map['context_key'] = Variable<String>(contextKey);
    map['locale'] = Variable<String>(locale);
    map['value'] = Variable<String>(value);
    map['value_sha256'] = Variable<String>(valueSha256);
    map['status'] = Variable<String>(status);
    map['project'] = Variable<String>(project);
    if (!nullToAbsent || engine != null) {
      map['engine'] = Variable<String>(engine);
    }
    if (!nullToAbsent || model != null) {
      map['model'] = Variable<String>(model);
    }
    if (!nullToAbsent || modelDigest != null) {
      map['model_digest'] = Variable<String>(modelDigest);
    }
    if (!nullToAbsent || promptVersion != null) {
      map['prompt_version'] = Variable<String>(promptVersion);
    }
    if (!nullToAbsent || placeholderMode != null) {
      map['placeholder_mode'] = Variable<String>(placeholderMode);
    }
    map['validator_version'] = Variable<String>(validatorVersion);
    map['is_current'] = Variable<bool>(isCurrent);
    if (!nullToAbsent || supersededBy != null) {
      map['superseded_by'] = Variable<int>(supersededBy);
    }
    if (!nullToAbsent || badReason != null) {
      map['bad_reason'] = Variable<String>(badReason);
    }
    map['created_at'] = Variable<String>(createdAt);
    if (!nullToAbsent || level != null) {
      map['level'] = Variable<String>(level);
    }
    return map;
  }

  TranslationsCompanion toCompanion(bool nullToAbsent) {
    return TranslationsCompanion(
      id: Value(id),
      sourceId: Value(sourceId),
      contextKey: Value(contextKey),
      locale: Value(locale),
      value: Value(value),
      valueSha256: Value(valueSha256),
      status: Value(status),
      project: Value(project),
      engine: engine == null && nullToAbsent
          ? const Value.absent()
          : Value(engine),
      model: model == null && nullToAbsent
          ? const Value.absent()
          : Value(model),
      modelDigest: modelDigest == null && nullToAbsent
          ? const Value.absent()
          : Value(modelDigest),
      promptVersion: promptVersion == null && nullToAbsent
          ? const Value.absent()
          : Value(promptVersion),
      placeholderMode: placeholderMode == null && nullToAbsent
          ? const Value.absent()
          : Value(placeholderMode),
      validatorVersion: Value(validatorVersion),
      isCurrent: Value(isCurrent),
      supersededBy: supersededBy == null && nullToAbsent
          ? const Value.absent()
          : Value(supersededBy),
      badReason: badReason == null && nullToAbsent
          ? const Value.absent()
          : Value(badReason),
      createdAt: Value(createdAt),
      level: level == null && nullToAbsent
          ? const Value.absent()
          : Value(level),
    );
  }

  factory TranslationRow.fromJson(
    Map<String, dynamic> json, {
    ValueSerializer? serializer,
  }) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return TranslationRow(
      id: serializer.fromJson<int>(json['id']),
      sourceId: serializer.fromJson<int>(json['sourceId']),
      contextKey: serializer.fromJson<String>(json['contextKey']),
      locale: serializer.fromJson<String>(json['locale']),
      value: serializer.fromJson<String>(json['value']),
      valueSha256: serializer.fromJson<String>(json['valueSha256']),
      status: serializer.fromJson<String>(json['status']),
      project: serializer.fromJson<String>(json['project']),
      engine: serializer.fromJson<String?>(json['engine']),
      model: serializer.fromJson<String?>(json['model']),
      modelDigest: serializer.fromJson<String?>(json['modelDigest']),
      promptVersion: serializer.fromJson<String?>(json['promptVersion']),
      placeholderMode: serializer.fromJson<String?>(json['placeholderMode']),
      validatorVersion: serializer.fromJson<String>(json['validatorVersion']),
      isCurrent: serializer.fromJson<bool>(json['isCurrent']),
      supersededBy: serializer.fromJson<int?>(json['supersededBy']),
      badReason: serializer.fromJson<String?>(json['badReason']),
      createdAt: serializer.fromJson<String>(json['createdAt']),
      level: serializer.fromJson<String?>(json['level']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'sourceId': serializer.toJson<int>(sourceId),
      'contextKey': serializer.toJson<String>(contextKey),
      'locale': serializer.toJson<String>(locale),
      'value': serializer.toJson<String>(value),
      'valueSha256': serializer.toJson<String>(valueSha256),
      'status': serializer.toJson<String>(status),
      'project': serializer.toJson<String>(project),
      'engine': serializer.toJson<String?>(engine),
      'model': serializer.toJson<String?>(model),
      'modelDigest': serializer.toJson<String?>(modelDigest),
      'promptVersion': serializer.toJson<String?>(promptVersion),
      'placeholderMode': serializer.toJson<String?>(placeholderMode),
      'validatorVersion': serializer.toJson<String>(validatorVersion),
      'isCurrent': serializer.toJson<bool>(isCurrent),
      'supersededBy': serializer.toJson<int?>(supersededBy),
      'badReason': serializer.toJson<String?>(badReason),
      'createdAt': serializer.toJson<String>(createdAt),
      'level': serializer.toJson<String?>(level),
    };
  }

  TranslationRow copyWith({
    int? id,
    int? sourceId,
    String? contextKey,
    String? locale,
    String? value,
    String? valueSha256,
    String? status,
    String? project,
    Value<String?> engine = const Value.absent(),
    Value<String?> model = const Value.absent(),
    Value<String?> modelDigest = const Value.absent(),
    Value<String?> promptVersion = const Value.absent(),
    Value<String?> placeholderMode = const Value.absent(),
    String? validatorVersion,
    bool? isCurrent,
    Value<int?> supersededBy = const Value.absent(),
    Value<String?> badReason = const Value.absent(),
    String? createdAt,
    Value<String?> level = const Value.absent(),
  }) => TranslationRow(
    id: id ?? this.id,
    sourceId: sourceId ?? this.sourceId,
    contextKey: contextKey ?? this.contextKey,
    locale: locale ?? this.locale,
    value: value ?? this.value,
    valueSha256: valueSha256 ?? this.valueSha256,
    status: status ?? this.status,
    project: project ?? this.project,
    engine: engine.present ? engine.value : this.engine,
    model: model.present ? model.value : this.model,
    modelDigest: modelDigest.present ? modelDigest.value : this.modelDigest,
    promptVersion: promptVersion.present
        ? promptVersion.value
        : this.promptVersion,
    placeholderMode: placeholderMode.present
        ? placeholderMode.value
        : this.placeholderMode,
    validatorVersion: validatorVersion ?? this.validatorVersion,
    isCurrent: isCurrent ?? this.isCurrent,
    supersededBy: supersededBy.present ? supersededBy.value : this.supersededBy,
    badReason: badReason.present ? badReason.value : this.badReason,
    createdAt: createdAt ?? this.createdAt,
    level: level.present ? level.value : this.level,
  );
  TranslationRow copyWithCompanion(TranslationsCompanion data) {
    return TranslationRow(
      id: data.id.present ? data.id.value : this.id,
      sourceId: data.sourceId.present ? data.sourceId.value : this.sourceId,
      contextKey: data.contextKey.present
          ? data.contextKey.value
          : this.contextKey,
      locale: data.locale.present ? data.locale.value : this.locale,
      value: data.value.present ? data.value.value : this.value,
      valueSha256: data.valueSha256.present
          ? data.valueSha256.value
          : this.valueSha256,
      status: data.status.present ? data.status.value : this.status,
      project: data.project.present ? data.project.value : this.project,
      engine: data.engine.present ? data.engine.value : this.engine,
      model: data.model.present ? data.model.value : this.model,
      modelDigest: data.modelDigest.present
          ? data.modelDigest.value
          : this.modelDigest,
      promptVersion: data.promptVersion.present
          ? data.promptVersion.value
          : this.promptVersion,
      placeholderMode: data.placeholderMode.present
          ? data.placeholderMode.value
          : this.placeholderMode,
      validatorVersion: data.validatorVersion.present
          ? data.validatorVersion.value
          : this.validatorVersion,
      isCurrent: data.isCurrent.present ? data.isCurrent.value : this.isCurrent,
      supersededBy: data.supersededBy.present
          ? data.supersededBy.value
          : this.supersededBy,
      badReason: data.badReason.present ? data.badReason.value : this.badReason,
      createdAt: data.createdAt.present ? data.createdAt.value : this.createdAt,
      level: data.level.present ? data.level.value : this.level,
    );
  }

  @override
  String toString() {
    return (StringBuffer('TranslationRow(')
          ..write('id: $id, ')
          ..write('sourceId: $sourceId, ')
          ..write('contextKey: $contextKey, ')
          ..write('locale: $locale, ')
          ..write('value: $value, ')
          ..write('valueSha256: $valueSha256, ')
          ..write('status: $status, ')
          ..write('project: $project, ')
          ..write('engine: $engine, ')
          ..write('model: $model, ')
          ..write('modelDigest: $modelDigest, ')
          ..write('promptVersion: $promptVersion, ')
          ..write('placeholderMode: $placeholderMode, ')
          ..write('validatorVersion: $validatorVersion, ')
          ..write('isCurrent: $isCurrent, ')
          ..write('supersededBy: $supersededBy, ')
          ..write('badReason: $badReason, ')
          ..write('createdAt: $createdAt, ')
          ..write('level: $level')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
    id,
    sourceId,
    contextKey,
    locale,
    value,
    valueSha256,
    status,
    project,
    engine,
    model,
    modelDigest,
    promptVersion,
    placeholderMode,
    validatorVersion,
    isCurrent,
    supersededBy,
    badReason,
    createdAt,
    level,
  );
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is TranslationRow &&
          other.id == this.id &&
          other.sourceId == this.sourceId &&
          other.contextKey == this.contextKey &&
          other.locale == this.locale &&
          other.value == this.value &&
          other.valueSha256 == this.valueSha256 &&
          other.status == this.status &&
          other.project == this.project &&
          other.engine == this.engine &&
          other.model == this.model &&
          other.modelDigest == this.modelDigest &&
          other.promptVersion == this.promptVersion &&
          other.placeholderMode == this.placeholderMode &&
          other.validatorVersion == this.validatorVersion &&
          other.isCurrent == this.isCurrent &&
          other.supersededBy == this.supersededBy &&
          other.badReason == this.badReason &&
          other.createdAt == this.createdAt &&
          other.level == this.level);
}

class TranslationsCompanion extends UpdateCompanion<TranslationRow> {
  final Value<int> id;
  final Value<int> sourceId;
  final Value<String> contextKey;
  final Value<String> locale;
  final Value<String> value;
  final Value<String> valueSha256;
  final Value<String> status;
  final Value<String> project;
  final Value<String?> engine;
  final Value<String?> model;
  final Value<String?> modelDigest;
  final Value<String?> promptVersion;
  final Value<String?> placeholderMode;
  final Value<String> validatorVersion;
  final Value<bool> isCurrent;
  final Value<int?> supersededBy;
  final Value<String?> badReason;
  final Value<String> createdAt;
  final Value<String?> level;
  const TranslationsCompanion({
    this.id = const Value.absent(),
    this.sourceId = const Value.absent(),
    this.contextKey = const Value.absent(),
    this.locale = const Value.absent(),
    this.value = const Value.absent(),
    this.valueSha256 = const Value.absent(),
    this.status = const Value.absent(),
    this.project = const Value.absent(),
    this.engine = const Value.absent(),
    this.model = const Value.absent(),
    this.modelDigest = const Value.absent(),
    this.promptVersion = const Value.absent(),
    this.placeholderMode = const Value.absent(),
    this.validatorVersion = const Value.absent(),
    this.isCurrent = const Value.absent(),
    this.supersededBy = const Value.absent(),
    this.badReason = const Value.absent(),
    this.createdAt = const Value.absent(),
    this.level = const Value.absent(),
  });
  TranslationsCompanion.insert({
    this.id = const Value.absent(),
    required int sourceId,
    required String contextKey,
    required String locale,
    required String value,
    required String valueSha256,
    required String status,
    required String project,
    this.engine = const Value.absent(),
    this.model = const Value.absent(),
    this.modelDigest = const Value.absent(),
    this.promptVersion = const Value.absent(),
    this.placeholderMode = const Value.absent(),
    required String validatorVersion,
    required bool isCurrent,
    this.supersededBy = const Value.absent(),
    this.badReason = const Value.absent(),
    required String createdAt,
    this.level = const Value.absent(),
  }) : sourceId = Value(sourceId),
       contextKey = Value(contextKey),
       locale = Value(locale),
       value = Value(value),
       valueSha256 = Value(valueSha256),
       status = Value(status),
       project = Value(project),
       validatorVersion = Value(validatorVersion),
       isCurrent = Value(isCurrent),
       createdAt = Value(createdAt);
  static Insertable<TranslationRow> custom({
    Expression<int>? id,
    Expression<int>? sourceId,
    Expression<String>? contextKey,
    Expression<String>? locale,
    Expression<String>? value,
    Expression<String>? valueSha256,
    Expression<String>? status,
    Expression<String>? project,
    Expression<String>? engine,
    Expression<String>? model,
    Expression<String>? modelDigest,
    Expression<String>? promptVersion,
    Expression<String>? placeholderMode,
    Expression<String>? validatorVersion,
    Expression<bool>? isCurrent,
    Expression<int>? supersededBy,
    Expression<String>? badReason,
    Expression<String>? createdAt,
    Expression<String>? level,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (sourceId != null) 'source_id': sourceId,
      if (contextKey != null) 'context_key': contextKey,
      if (locale != null) 'locale': locale,
      if (value != null) 'value': value,
      if (valueSha256 != null) 'value_sha256': valueSha256,
      if (status != null) 'status': status,
      if (project != null) 'project': project,
      if (engine != null) 'engine': engine,
      if (model != null) 'model': model,
      if (modelDigest != null) 'model_digest': modelDigest,
      if (promptVersion != null) 'prompt_version': promptVersion,
      if (placeholderMode != null) 'placeholder_mode': placeholderMode,
      if (validatorVersion != null) 'validator_version': validatorVersion,
      if (isCurrent != null) 'is_current': isCurrent,
      if (supersededBy != null) 'superseded_by': supersededBy,
      if (badReason != null) 'bad_reason': badReason,
      if (createdAt != null) 'created_at': createdAt,
      if (level != null) 'level': level,
    });
  }

  TranslationsCompanion copyWith({
    Value<int>? id,
    Value<int>? sourceId,
    Value<String>? contextKey,
    Value<String>? locale,
    Value<String>? value,
    Value<String>? valueSha256,
    Value<String>? status,
    Value<String>? project,
    Value<String?>? engine,
    Value<String?>? model,
    Value<String?>? modelDigest,
    Value<String?>? promptVersion,
    Value<String?>? placeholderMode,
    Value<String>? validatorVersion,
    Value<bool>? isCurrent,
    Value<int?>? supersededBy,
    Value<String?>? badReason,
    Value<String>? createdAt,
    Value<String?>? level,
  }) {
    return TranslationsCompanion(
      id: id ?? this.id,
      sourceId: sourceId ?? this.sourceId,
      contextKey: contextKey ?? this.contextKey,
      locale: locale ?? this.locale,
      value: value ?? this.value,
      valueSha256: valueSha256 ?? this.valueSha256,
      status: status ?? this.status,
      project: project ?? this.project,
      engine: engine ?? this.engine,
      model: model ?? this.model,
      modelDigest: modelDigest ?? this.modelDigest,
      promptVersion: promptVersion ?? this.promptVersion,
      placeholderMode: placeholderMode ?? this.placeholderMode,
      validatorVersion: validatorVersion ?? this.validatorVersion,
      isCurrent: isCurrent ?? this.isCurrent,
      supersededBy: supersededBy ?? this.supersededBy,
      badReason: badReason ?? this.badReason,
      createdAt: createdAt ?? this.createdAt,
      level: level ?? this.level,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (sourceId.present) {
      map['source_id'] = Variable<int>(sourceId.value);
    }
    if (contextKey.present) {
      map['context_key'] = Variable<String>(contextKey.value);
    }
    if (locale.present) {
      map['locale'] = Variable<String>(locale.value);
    }
    if (value.present) {
      map['value'] = Variable<String>(value.value);
    }
    if (valueSha256.present) {
      map['value_sha256'] = Variable<String>(valueSha256.value);
    }
    if (status.present) {
      map['status'] = Variable<String>(status.value);
    }
    if (project.present) {
      map['project'] = Variable<String>(project.value);
    }
    if (engine.present) {
      map['engine'] = Variable<String>(engine.value);
    }
    if (model.present) {
      map['model'] = Variable<String>(model.value);
    }
    if (modelDigest.present) {
      map['model_digest'] = Variable<String>(modelDigest.value);
    }
    if (promptVersion.present) {
      map['prompt_version'] = Variable<String>(promptVersion.value);
    }
    if (placeholderMode.present) {
      map['placeholder_mode'] = Variable<String>(placeholderMode.value);
    }
    if (validatorVersion.present) {
      map['validator_version'] = Variable<String>(validatorVersion.value);
    }
    if (isCurrent.present) {
      map['is_current'] = Variable<bool>(isCurrent.value);
    }
    if (supersededBy.present) {
      map['superseded_by'] = Variable<int>(supersededBy.value);
    }
    if (badReason.present) {
      map['bad_reason'] = Variable<String>(badReason.value);
    }
    if (createdAt.present) {
      map['created_at'] = Variable<String>(createdAt.value);
    }
    if (level.present) {
      map['level'] = Variable<String>(level.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('TranslationsCompanion(')
          ..write('id: $id, ')
          ..write('sourceId: $sourceId, ')
          ..write('contextKey: $contextKey, ')
          ..write('locale: $locale, ')
          ..write('value: $value, ')
          ..write('valueSha256: $valueSha256, ')
          ..write('status: $status, ')
          ..write('project: $project, ')
          ..write('engine: $engine, ')
          ..write('model: $model, ')
          ..write('modelDigest: $modelDigest, ')
          ..write('promptVersion: $promptVersion, ')
          ..write('placeholderMode: $placeholderMode, ')
          ..write('validatorVersion: $validatorVersion, ')
          ..write('isCurrent: $isCurrent, ')
          ..write('supersededBy: $supersededBy, ')
          ..write('badReason: $badReason, ')
          ..write('createdAt: $createdAt, ')
          ..write('level: $level')
          ..write(')'))
        .toString();
  }
}

class $UsagesTable extends Usages with TableInfo<$UsagesTable, UsageRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $UsagesTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _projectMeta = const VerificationMeta(
    'project',
  );
  @override
  late final GeneratedColumn<String> project = GeneratedColumn<String>(
    'project',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _resourceMeta = const VerificationMeta(
    'resource',
  );
  @override
  late final GeneratedColumn<String> resource = GeneratedColumn<String>(
    'resource',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _stringKeyMeta = const VerificationMeta(
    'stringKey',
  );
  @override
  late final GeneratedColumn<String> stringKey = GeneratedColumn<String>(
    'string_key',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _sourceIdMeta = const VerificationMeta(
    'sourceId',
  );
  @override
  late final GeneratedColumn<int> sourceId = GeneratedColumn<int>(
    'source_id',
    aliasedName,
    false,
    type: DriftSqlType.int,
    requiredDuringInsert: true,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'REFERENCES source_strings (id)',
    ),
  );
  static const VerificationMeta _contextKeyMeta = const VerificationMeta(
    'contextKey',
  );
  @override
  late final GeneratedColumn<String> contextKey = GeneratedColumn<String>(
    'context_key',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _activeMeta = const VerificationMeta('active');
  @override
  late final GeneratedColumn<bool> active = GeneratedColumn<bool>(
    'active',
    aliasedName,
    false,
    type: DriftSqlType.bool,
    requiredDuringInsert: true,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'CHECK ("active" IN (0, 1))',
    ),
  );
  static const VerificationMeta _updatedAtMeta = const VerificationMeta(
    'updatedAt',
  );
  @override
  late final GeneratedColumn<String> updatedAt = GeneratedColumn<String>(
    'updated_at',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  @override
  List<GeneratedColumn> get $columns => [
    project,
    resource,
    stringKey,
    sourceId,
    contextKey,
    active,
    updatedAt,
  ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'usages';
  @override
  VerificationContext validateIntegrity(
    Insertable<UsageRow> instance, {
    bool isInserting = false,
  }) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('project')) {
      context.handle(
        _projectMeta,
        project.isAcceptableOrUnknown(data['project']!, _projectMeta),
      );
    } else if (isInserting) {
      context.missing(_projectMeta);
    }
    if (data.containsKey('resource')) {
      context.handle(
        _resourceMeta,
        resource.isAcceptableOrUnknown(data['resource']!, _resourceMeta),
      );
    } else if (isInserting) {
      context.missing(_resourceMeta);
    }
    if (data.containsKey('string_key')) {
      context.handle(
        _stringKeyMeta,
        stringKey.isAcceptableOrUnknown(data['string_key']!, _stringKeyMeta),
      );
    } else if (isInserting) {
      context.missing(_stringKeyMeta);
    }
    if (data.containsKey('source_id')) {
      context.handle(
        _sourceIdMeta,
        sourceId.isAcceptableOrUnknown(data['source_id']!, _sourceIdMeta),
      );
    } else if (isInserting) {
      context.missing(_sourceIdMeta);
    }
    if (data.containsKey('context_key')) {
      context.handle(
        _contextKeyMeta,
        contextKey.isAcceptableOrUnknown(data['context_key']!, _contextKeyMeta),
      );
    } else if (isInserting) {
      context.missing(_contextKeyMeta);
    }
    if (data.containsKey('active')) {
      context.handle(
        _activeMeta,
        active.isAcceptableOrUnknown(data['active']!, _activeMeta),
      );
    } else if (isInserting) {
      context.missing(_activeMeta);
    }
    if (data.containsKey('updated_at')) {
      context.handle(
        _updatedAtMeta,
        updatedAt.isAcceptableOrUnknown(data['updated_at']!, _updatedAtMeta),
      );
    } else if (isInserting) {
      context.missing(_updatedAtMeta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {project, resource, stringKey};
  @override
  UsageRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return UsageRow(
      project: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}project'],
      )!,
      resource: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}resource'],
      )!,
      stringKey: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}string_key'],
      )!,
      sourceId: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}source_id'],
      )!,
      contextKey: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}context_key'],
      )!,
      active: attachedDatabase.typeMapping.read(
        DriftSqlType.bool,
        data['${effectivePrefix}active'],
      )!,
      updatedAt: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}updated_at'],
      )!,
    );
  }

  @override
  $UsagesTable createAlias(String alias) {
    return $UsagesTable(attachedDatabase, alias);
  }
}

class UsageRow extends DataClass implements Insertable<UsageRow> {
  final String project;

  /// Project-relative resource path, for example `lib/l10n/app_en.arb`.
  final String resource;

  /// The key inside the resource.
  final String stringKey;

  /// The source string the key holds now.
  final int sourceId;
  final String contextKey;

  /// False once the key no longer exists in the project (kept for history).
  final bool active;

  /// ISO 8601 UTC time of the last put for this usage.
  final String updatedAt;
  const UsageRow({
    required this.project,
    required this.resource,
    required this.stringKey,
    required this.sourceId,
    required this.contextKey,
    required this.active,
    required this.updatedAt,
  });
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['project'] = Variable<String>(project);
    map['resource'] = Variable<String>(resource);
    map['string_key'] = Variable<String>(stringKey);
    map['source_id'] = Variable<int>(sourceId);
    map['context_key'] = Variable<String>(contextKey);
    map['active'] = Variable<bool>(active);
    map['updated_at'] = Variable<String>(updatedAt);
    return map;
  }

  UsagesCompanion toCompanion(bool nullToAbsent) {
    return UsagesCompanion(
      project: Value(project),
      resource: Value(resource),
      stringKey: Value(stringKey),
      sourceId: Value(sourceId),
      contextKey: Value(contextKey),
      active: Value(active),
      updatedAt: Value(updatedAt),
    );
  }

  factory UsageRow.fromJson(
    Map<String, dynamic> json, {
    ValueSerializer? serializer,
  }) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return UsageRow(
      project: serializer.fromJson<String>(json['project']),
      resource: serializer.fromJson<String>(json['resource']),
      stringKey: serializer.fromJson<String>(json['stringKey']),
      sourceId: serializer.fromJson<int>(json['sourceId']),
      contextKey: serializer.fromJson<String>(json['contextKey']),
      active: serializer.fromJson<bool>(json['active']),
      updatedAt: serializer.fromJson<String>(json['updatedAt']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'project': serializer.toJson<String>(project),
      'resource': serializer.toJson<String>(resource),
      'stringKey': serializer.toJson<String>(stringKey),
      'sourceId': serializer.toJson<int>(sourceId),
      'contextKey': serializer.toJson<String>(contextKey),
      'active': serializer.toJson<bool>(active),
      'updatedAt': serializer.toJson<String>(updatedAt),
    };
  }

  UsageRow copyWith({
    String? project,
    String? resource,
    String? stringKey,
    int? sourceId,
    String? contextKey,
    bool? active,
    String? updatedAt,
  }) => UsageRow(
    project: project ?? this.project,
    resource: resource ?? this.resource,
    stringKey: stringKey ?? this.stringKey,
    sourceId: sourceId ?? this.sourceId,
    contextKey: contextKey ?? this.contextKey,
    active: active ?? this.active,
    updatedAt: updatedAt ?? this.updatedAt,
  );
  UsageRow copyWithCompanion(UsagesCompanion data) {
    return UsageRow(
      project: data.project.present ? data.project.value : this.project,
      resource: data.resource.present ? data.resource.value : this.resource,
      stringKey: data.stringKey.present ? data.stringKey.value : this.stringKey,
      sourceId: data.sourceId.present ? data.sourceId.value : this.sourceId,
      contextKey: data.contextKey.present
          ? data.contextKey.value
          : this.contextKey,
      active: data.active.present ? data.active.value : this.active,
      updatedAt: data.updatedAt.present ? data.updatedAt.value : this.updatedAt,
    );
  }

  @override
  String toString() {
    return (StringBuffer('UsageRow(')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('sourceId: $sourceId, ')
          ..write('contextKey: $contextKey, ')
          ..write('active: $active, ')
          ..write('updatedAt: $updatedAt')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hash(
    project,
    resource,
    stringKey,
    sourceId,
    contextKey,
    active,
    updatedAt,
  );
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is UsageRow &&
          other.project == this.project &&
          other.resource == this.resource &&
          other.stringKey == this.stringKey &&
          other.sourceId == this.sourceId &&
          other.contextKey == this.contextKey &&
          other.active == this.active &&
          other.updatedAt == this.updatedAt);
}

class UsagesCompanion extends UpdateCompanion<UsageRow> {
  final Value<String> project;
  final Value<String> resource;
  final Value<String> stringKey;
  final Value<int> sourceId;
  final Value<String> contextKey;
  final Value<bool> active;
  final Value<String> updatedAt;
  final Value<int> rowid;
  const UsagesCompanion({
    this.project = const Value.absent(),
    this.resource = const Value.absent(),
    this.stringKey = const Value.absent(),
    this.sourceId = const Value.absent(),
    this.contextKey = const Value.absent(),
    this.active = const Value.absent(),
    this.updatedAt = const Value.absent(),
    this.rowid = const Value.absent(),
  });
  UsagesCompanion.insert({
    required String project,
    required String resource,
    required String stringKey,
    required int sourceId,
    required String contextKey,
    required bool active,
    required String updatedAt,
    this.rowid = const Value.absent(),
  }) : project = Value(project),
       resource = Value(resource),
       stringKey = Value(stringKey),
       sourceId = Value(sourceId),
       contextKey = Value(contextKey),
       active = Value(active),
       updatedAt = Value(updatedAt);
  static Insertable<UsageRow> custom({
    Expression<String>? project,
    Expression<String>? resource,
    Expression<String>? stringKey,
    Expression<int>? sourceId,
    Expression<String>? contextKey,
    Expression<bool>? active,
    Expression<String>? updatedAt,
    Expression<int>? rowid,
  }) {
    return RawValuesInsertable({
      if (project != null) 'project': project,
      if (resource != null) 'resource': resource,
      if (stringKey != null) 'string_key': stringKey,
      if (sourceId != null) 'source_id': sourceId,
      if (contextKey != null) 'context_key': contextKey,
      if (active != null) 'active': active,
      if (updatedAt != null) 'updated_at': updatedAt,
      if (rowid != null) 'rowid': rowid,
    });
  }

  UsagesCompanion copyWith({
    Value<String>? project,
    Value<String>? resource,
    Value<String>? stringKey,
    Value<int>? sourceId,
    Value<String>? contextKey,
    Value<bool>? active,
    Value<String>? updatedAt,
    Value<int>? rowid,
  }) {
    return UsagesCompanion(
      project: project ?? this.project,
      resource: resource ?? this.resource,
      stringKey: stringKey ?? this.stringKey,
      sourceId: sourceId ?? this.sourceId,
      contextKey: contextKey ?? this.contextKey,
      active: active ?? this.active,
      updatedAt: updatedAt ?? this.updatedAt,
      rowid: rowid ?? this.rowid,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (project.present) {
      map['project'] = Variable<String>(project.value);
    }
    if (resource.present) {
      map['resource'] = Variable<String>(resource.value);
    }
    if (stringKey.present) {
      map['string_key'] = Variable<String>(stringKey.value);
    }
    if (sourceId.present) {
      map['source_id'] = Variable<int>(sourceId.value);
    }
    if (contextKey.present) {
      map['context_key'] = Variable<String>(contextKey.value);
    }
    if (active.present) {
      map['active'] = Variable<bool>(active.value);
    }
    if (updatedAt.present) {
      map['updated_at'] = Variable<String>(updatedAt.value);
    }
    if (rowid.present) {
      map['rowid'] = Variable<int>(rowid.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('UsagesCompanion(')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('sourceId: $sourceId, ')
          ..write('contextKey: $contextKey, ')
          ..write('active: $active, ')
          ..write('updatedAt: $updatedAt, ')
          ..write('rowid: $rowid')
          ..write(')'))
        .toString();
  }
}

class $UsageValuesTable extends UsageValues
    with TableInfo<$UsageValuesTable, UsageValueRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $UsageValuesTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _projectMeta = const VerificationMeta(
    'project',
  );
  @override
  late final GeneratedColumn<String> project = GeneratedColumn<String>(
    'project',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _resourceMeta = const VerificationMeta(
    'resource',
  );
  @override
  late final GeneratedColumn<String> resource = GeneratedColumn<String>(
    'resource',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _stringKeyMeta = const VerificationMeta(
    'stringKey',
  );
  @override
  late final GeneratedColumn<String> stringKey = GeneratedColumn<String>(
    'string_key',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _localeMeta = const VerificationMeta('locale');
  @override
  late final GeneratedColumn<String> locale = GeneratedColumn<String>(
    'locale',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _valueSha256Meta = const VerificationMeta(
    'valueSha256',
  );
  @override
  late final GeneratedColumn<String> valueSha256 = GeneratedColumn<String>(
    'value_sha256',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  @override
  List<GeneratedColumn> get $columns => [
    project,
    resource,
    stringKey,
    locale,
    valueSha256,
  ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'usage_values';
  @override
  VerificationContext validateIntegrity(
    Insertable<UsageValueRow> instance, {
    bool isInserting = false,
  }) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('project')) {
      context.handle(
        _projectMeta,
        project.isAcceptableOrUnknown(data['project']!, _projectMeta),
      );
    } else if (isInserting) {
      context.missing(_projectMeta);
    }
    if (data.containsKey('resource')) {
      context.handle(
        _resourceMeta,
        resource.isAcceptableOrUnknown(data['resource']!, _resourceMeta),
      );
    } else if (isInserting) {
      context.missing(_resourceMeta);
    }
    if (data.containsKey('string_key')) {
      context.handle(
        _stringKeyMeta,
        stringKey.isAcceptableOrUnknown(data['string_key']!, _stringKeyMeta),
      );
    } else if (isInserting) {
      context.missing(_stringKeyMeta);
    }
    if (data.containsKey('locale')) {
      context.handle(
        _localeMeta,
        locale.isAcceptableOrUnknown(data['locale']!, _localeMeta),
      );
    } else if (isInserting) {
      context.missing(_localeMeta);
    }
    if (data.containsKey('value_sha256')) {
      context.handle(
        _valueSha256Meta,
        valueSha256.isAcceptableOrUnknown(
          data['value_sha256']!,
          _valueSha256Meta,
        ),
      );
    } else if (isInserting) {
      context.missing(_valueSha256Meta);
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {
    project,
    resource,
    stringKey,
    locale,
  };
  @override
  UsageValueRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return UsageValueRow(
      project: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}project'],
      )!,
      resource: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}resource'],
      )!,
      stringKey: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}string_key'],
      )!,
      locale: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}locale'],
      )!,
      valueSha256: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}value_sha256'],
      )!,
    );
  }

  @override
  $UsageValuesTable createAlias(String alias) {
    return $UsageValuesTable(attachedDatabase, alias);
  }
}

class UsageValueRow extends DataClass implements Insertable<UsageValueRow> {
  final String project;
  final String resource;
  final String stringKey;
  final String locale;

  /// `sha256:<hex>` of the value the project holds for this locale.
  final String valueSha256;
  const UsageValueRow({
    required this.project,
    required this.resource,
    required this.stringKey,
    required this.locale,
    required this.valueSha256,
  });
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['project'] = Variable<String>(project);
    map['resource'] = Variable<String>(resource);
    map['string_key'] = Variable<String>(stringKey);
    map['locale'] = Variable<String>(locale);
    map['value_sha256'] = Variable<String>(valueSha256);
    return map;
  }

  UsageValuesCompanion toCompanion(bool nullToAbsent) {
    return UsageValuesCompanion(
      project: Value(project),
      resource: Value(resource),
      stringKey: Value(stringKey),
      locale: Value(locale),
      valueSha256: Value(valueSha256),
    );
  }

  factory UsageValueRow.fromJson(
    Map<String, dynamic> json, {
    ValueSerializer? serializer,
  }) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return UsageValueRow(
      project: serializer.fromJson<String>(json['project']),
      resource: serializer.fromJson<String>(json['resource']),
      stringKey: serializer.fromJson<String>(json['stringKey']),
      locale: serializer.fromJson<String>(json['locale']),
      valueSha256: serializer.fromJson<String>(json['valueSha256']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'project': serializer.toJson<String>(project),
      'resource': serializer.toJson<String>(resource),
      'stringKey': serializer.toJson<String>(stringKey),
      'locale': serializer.toJson<String>(locale),
      'valueSha256': serializer.toJson<String>(valueSha256),
    };
  }

  UsageValueRow copyWith({
    String? project,
    String? resource,
    String? stringKey,
    String? locale,
    String? valueSha256,
  }) => UsageValueRow(
    project: project ?? this.project,
    resource: resource ?? this.resource,
    stringKey: stringKey ?? this.stringKey,
    locale: locale ?? this.locale,
    valueSha256: valueSha256 ?? this.valueSha256,
  );
  UsageValueRow copyWithCompanion(UsageValuesCompanion data) {
    return UsageValueRow(
      project: data.project.present ? data.project.value : this.project,
      resource: data.resource.present ? data.resource.value : this.resource,
      stringKey: data.stringKey.present ? data.stringKey.value : this.stringKey,
      locale: data.locale.present ? data.locale.value : this.locale,
      valueSha256: data.valueSha256.present
          ? data.valueSha256.value
          : this.valueSha256,
    );
  }

  @override
  String toString() {
    return (StringBuffer('UsageValueRow(')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('locale: $locale, ')
          ..write('valueSha256: $valueSha256')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode =>
      Object.hash(project, resource, stringKey, locale, valueSha256);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is UsageValueRow &&
          other.project == this.project &&
          other.resource == this.resource &&
          other.stringKey == this.stringKey &&
          other.locale == this.locale &&
          other.valueSha256 == this.valueSha256);
}

class UsageValuesCompanion extends UpdateCompanion<UsageValueRow> {
  final Value<String> project;
  final Value<String> resource;
  final Value<String> stringKey;
  final Value<String> locale;
  final Value<String> valueSha256;
  final Value<int> rowid;
  const UsageValuesCompanion({
    this.project = const Value.absent(),
    this.resource = const Value.absent(),
    this.stringKey = const Value.absent(),
    this.locale = const Value.absent(),
    this.valueSha256 = const Value.absent(),
    this.rowid = const Value.absent(),
  });
  UsageValuesCompanion.insert({
    required String project,
    required String resource,
    required String stringKey,
    required String locale,
    required String valueSha256,
    this.rowid = const Value.absent(),
  }) : project = Value(project),
       resource = Value(resource),
       stringKey = Value(stringKey),
       locale = Value(locale),
       valueSha256 = Value(valueSha256);
  static Insertable<UsageValueRow> custom({
    Expression<String>? project,
    Expression<String>? resource,
    Expression<String>? stringKey,
    Expression<String>? locale,
    Expression<String>? valueSha256,
    Expression<int>? rowid,
  }) {
    return RawValuesInsertable({
      if (project != null) 'project': project,
      if (resource != null) 'resource': resource,
      if (stringKey != null) 'string_key': stringKey,
      if (locale != null) 'locale': locale,
      if (valueSha256 != null) 'value_sha256': valueSha256,
      if (rowid != null) 'rowid': rowid,
    });
  }

  UsageValuesCompanion copyWith({
    Value<String>? project,
    Value<String>? resource,
    Value<String>? stringKey,
    Value<String>? locale,
    Value<String>? valueSha256,
    Value<int>? rowid,
  }) {
    return UsageValuesCompanion(
      project: project ?? this.project,
      resource: resource ?? this.resource,
      stringKey: stringKey ?? this.stringKey,
      locale: locale ?? this.locale,
      valueSha256: valueSha256 ?? this.valueSha256,
      rowid: rowid ?? this.rowid,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (project.present) {
      map['project'] = Variable<String>(project.value);
    }
    if (resource.present) {
      map['resource'] = Variable<String>(resource.value);
    }
    if (stringKey.present) {
      map['string_key'] = Variable<String>(stringKey.value);
    }
    if (locale.present) {
      map['locale'] = Variable<String>(locale.value);
    }
    if (valueSha256.present) {
      map['value_sha256'] = Variable<String>(valueSha256.value);
    }
    if (rowid.present) {
      map['rowid'] = Variable<int>(rowid.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('UsageValuesCompanion(')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('locale: $locale, ')
          ..write('valueSha256: $valueSha256, ')
          ..write('rowid: $rowid')
          ..write(')'))
        .toString();
  }
}

class $EventsTable extends Events with TableInfo<$EventsTable, EventRow> {
  @override
  final GeneratedDatabase attachedDatabase;
  final String? _alias;
  $EventsTable(this.attachedDatabase, [this._alias]);
  static const VerificationMeta _idMeta = const VerificationMeta('id');
  @override
  late final GeneratedColumn<int> id = GeneratedColumn<int>(
    'id',
    aliasedName,
    false,
    hasAutoIncrement: true,
    type: DriftSqlType.int,
    requiredDuringInsert: false,
    defaultConstraints: GeneratedColumn.constraintIsAlways(
      'PRIMARY KEY AUTOINCREMENT',
    ),
  );
  static const VerificationMeta _atMeta = const VerificationMeta('at');
  @override
  late final GeneratedColumn<String> at = GeneratedColumn<String>(
    'at',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _translationIdMeta = const VerificationMeta(
    'translationId',
  );
  @override
  late final GeneratedColumn<int> translationId = GeneratedColumn<int>(
    'translation_id',
    aliasedName,
    true,
    type: DriftSqlType.int,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _kindMeta = const VerificationMeta('kind');
  @override
  late final GeneratedColumn<String> kind = GeneratedColumn<String>(
    'kind',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _actorMeta = const VerificationMeta('actor');
  @override
  late final GeneratedColumn<String> actor = GeneratedColumn<String>(
    'actor',
    aliasedName,
    false,
    type: DriftSqlType.string,
    requiredDuringInsert: true,
  );
  static const VerificationMeta _reasonMeta = const VerificationMeta('reason');
  @override
  late final GeneratedColumn<String> reason = GeneratedColumn<String>(
    'reason',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _levelFromMeta = const VerificationMeta(
    'levelFrom',
  );
  @override
  late final GeneratedColumn<String> levelFrom = GeneratedColumn<String>(
    'level_from',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _levelToMeta = const VerificationMeta(
    'levelTo',
  );
  @override
  late final GeneratedColumn<String> levelTo = GeneratedColumn<String>(
    'level_to',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _actorKindMeta = const VerificationMeta(
    'actorKind',
  );
  @override
  late final GeneratedColumn<String> actorKind = GeneratedColumn<String>(
    'actor_kind',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _projectMeta = const VerificationMeta(
    'project',
  );
  @override
  late final GeneratedColumn<String> project = GeneratedColumn<String>(
    'project',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _resourceMeta = const VerificationMeta(
    'resource',
  );
  @override
  late final GeneratedColumn<String> resource = GeneratedColumn<String>(
    'resource',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _stringKeyMeta = const VerificationMeta(
    'stringKey',
  );
  @override
  late final GeneratedColumn<String> stringKey = GeneratedColumn<String>(
    'string_key',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _localeMeta = const VerificationMeta('locale');
  @override
  late final GeneratedColumn<String> locale = GeneratedColumn<String>(
    'locale',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _recordIdMeta = const VerificationMeta(
    'recordId',
  );
  @override
  late final GeneratedColumn<String> recordId = GeneratedColumn<String>(
    'record_id',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _findingIdMeta = const VerificationMeta(
    'findingId',
  );
  @override
  late final GeneratedColumn<String> findingId = GeneratedColumn<String>(
    'finding_id',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _actionIdMeta = const VerificationMeta(
    'actionId',
  );
  @override
  late final GeneratedColumn<String> actionId = GeneratedColumn<String>(
    'action_id',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _valueHashBeforeMeta = const VerificationMeta(
    'valueHashBefore',
  );
  @override
  late final GeneratedColumn<String> valueHashBefore = GeneratedColumn<String>(
    'value_hash_before',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _valueHashAfterMeta = const VerificationMeta(
    'valueHashAfter',
  );
  @override
  late final GeneratedColumn<String> valueHashAfter = GeneratedColumn<String>(
    'value_hash_after',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _sourceHashBeforeMeta = const VerificationMeta(
    'sourceHashBefore',
  );
  @override
  late final GeneratedColumn<String> sourceHashBefore = GeneratedColumn<String>(
    'source_hash_before',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _sourceHashAfterMeta = const VerificationMeta(
    'sourceHashAfter',
  );
  @override
  late final GeneratedColumn<String> sourceHashAfter = GeneratedColumn<String>(
    'source_hash_after',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  static const VerificationMeta _recordMeta = const VerificationMeta('record');
  @override
  late final GeneratedColumn<String> record = GeneratedColumn<String>(
    'record',
    aliasedName,
    true,
    type: DriftSqlType.string,
    requiredDuringInsert: false,
  );
  @override
  List<GeneratedColumn> get $columns => [
    id,
    at,
    translationId,
    kind,
    actor,
    reason,
    levelFrom,
    levelTo,
    actorKind,
    project,
    resource,
    stringKey,
    locale,
    recordId,
    findingId,
    actionId,
    valueHashBefore,
    valueHashAfter,
    sourceHashBefore,
    sourceHashAfter,
    record,
  ];
  @override
  String get aliasedName => _alias ?? actualTableName;
  @override
  String get actualTableName => $name;
  static const String $name = 'events';
  @override
  VerificationContext validateIntegrity(
    Insertable<EventRow> instance, {
    bool isInserting = false,
  }) {
    final context = VerificationContext();
    final data = instance.toColumns(true);
    if (data.containsKey('id')) {
      context.handle(_idMeta, id.isAcceptableOrUnknown(data['id']!, _idMeta));
    }
    if (data.containsKey('at')) {
      context.handle(_atMeta, at.isAcceptableOrUnknown(data['at']!, _atMeta));
    } else if (isInserting) {
      context.missing(_atMeta);
    }
    if (data.containsKey('translation_id')) {
      context.handle(
        _translationIdMeta,
        translationId.isAcceptableOrUnknown(
          data['translation_id']!,
          _translationIdMeta,
        ),
      );
    }
    if (data.containsKey('kind')) {
      context.handle(
        _kindMeta,
        kind.isAcceptableOrUnknown(data['kind']!, _kindMeta),
      );
    } else if (isInserting) {
      context.missing(_kindMeta);
    }
    if (data.containsKey('actor')) {
      context.handle(
        _actorMeta,
        actor.isAcceptableOrUnknown(data['actor']!, _actorMeta),
      );
    } else if (isInserting) {
      context.missing(_actorMeta);
    }
    if (data.containsKey('reason')) {
      context.handle(
        _reasonMeta,
        reason.isAcceptableOrUnknown(data['reason']!, _reasonMeta),
      );
    }
    if (data.containsKey('level_from')) {
      context.handle(
        _levelFromMeta,
        levelFrom.isAcceptableOrUnknown(data['level_from']!, _levelFromMeta),
      );
    }
    if (data.containsKey('level_to')) {
      context.handle(
        _levelToMeta,
        levelTo.isAcceptableOrUnknown(data['level_to']!, _levelToMeta),
      );
    }
    if (data.containsKey('actor_kind')) {
      context.handle(
        _actorKindMeta,
        actorKind.isAcceptableOrUnknown(data['actor_kind']!, _actorKindMeta),
      );
    }
    if (data.containsKey('project')) {
      context.handle(
        _projectMeta,
        project.isAcceptableOrUnknown(data['project']!, _projectMeta),
      );
    }
    if (data.containsKey('resource')) {
      context.handle(
        _resourceMeta,
        resource.isAcceptableOrUnknown(data['resource']!, _resourceMeta),
      );
    }
    if (data.containsKey('string_key')) {
      context.handle(
        _stringKeyMeta,
        stringKey.isAcceptableOrUnknown(data['string_key']!, _stringKeyMeta),
      );
    }
    if (data.containsKey('locale')) {
      context.handle(
        _localeMeta,
        locale.isAcceptableOrUnknown(data['locale']!, _localeMeta),
      );
    }
    if (data.containsKey('record_id')) {
      context.handle(
        _recordIdMeta,
        recordId.isAcceptableOrUnknown(data['record_id']!, _recordIdMeta),
      );
    }
    if (data.containsKey('finding_id')) {
      context.handle(
        _findingIdMeta,
        findingId.isAcceptableOrUnknown(data['finding_id']!, _findingIdMeta),
      );
    }
    if (data.containsKey('action_id')) {
      context.handle(
        _actionIdMeta,
        actionId.isAcceptableOrUnknown(data['action_id']!, _actionIdMeta),
      );
    }
    if (data.containsKey('value_hash_before')) {
      context.handle(
        _valueHashBeforeMeta,
        valueHashBefore.isAcceptableOrUnknown(
          data['value_hash_before']!,
          _valueHashBeforeMeta,
        ),
      );
    }
    if (data.containsKey('value_hash_after')) {
      context.handle(
        _valueHashAfterMeta,
        valueHashAfter.isAcceptableOrUnknown(
          data['value_hash_after']!,
          _valueHashAfterMeta,
        ),
      );
    }
    if (data.containsKey('source_hash_before')) {
      context.handle(
        _sourceHashBeforeMeta,
        sourceHashBefore.isAcceptableOrUnknown(
          data['source_hash_before']!,
          _sourceHashBeforeMeta,
        ),
      );
    }
    if (data.containsKey('source_hash_after')) {
      context.handle(
        _sourceHashAfterMeta,
        sourceHashAfter.isAcceptableOrUnknown(
          data['source_hash_after']!,
          _sourceHashAfterMeta,
        ),
      );
    }
    if (data.containsKey('record')) {
      context.handle(
        _recordMeta,
        record.isAcceptableOrUnknown(data['record']!, _recordMeta),
      );
    }
    return context;
  }

  @override
  Set<GeneratedColumn> get $primaryKey => {id};
  @override
  EventRow map(Map<String, dynamic> data, {String? tablePrefix}) {
    final effectivePrefix = tablePrefix != null ? '$tablePrefix.' : '';
    return EventRow(
      id: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}id'],
      )!,
      at: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}at'],
      )!,
      translationId: attachedDatabase.typeMapping.read(
        DriftSqlType.int,
        data['${effectivePrefix}translation_id'],
      ),
      kind: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}kind'],
      )!,
      actor: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}actor'],
      )!,
      reason: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}reason'],
      ),
      levelFrom: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}level_from'],
      ),
      levelTo: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}level_to'],
      ),
      actorKind: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}actor_kind'],
      ),
      project: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}project'],
      ),
      resource: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}resource'],
      ),
      stringKey: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}string_key'],
      ),
      locale: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}locale'],
      ),
      recordId: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}record_id'],
      ),
      findingId: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}finding_id'],
      ),
      actionId: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}action_id'],
      ),
      valueHashBefore: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}value_hash_before'],
      ),
      valueHashAfter: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}value_hash_after'],
      ),
      sourceHashBefore: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}source_hash_before'],
      ),
      sourceHashAfter: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}source_hash_after'],
      ),
      record: attachedDatabase.typeMapping.read(
        DriftSqlType.string,
        data['${effectivePrefix}record'],
      ),
    );
  }

  @override
  $EventsTable createAlias(String alias) {
    return $EventsTable(attachedDatabase, alias);
  }
}

class EventRow extends DataClass implements Insertable<EventRow> {
  final int id;

  /// ISO 8601 UTC time of the change.
  final String at;

  /// The translation row concerned; null for an imported level record that
  /// names a string, not a memory row.
  final int? translationId;

  /// `create`, `supersede`, `mark_bad`, or a C12 action (`write`, `fail`, ...).
  final String kind;

  /// Who acted: a role, a reviewer label or an engine and model; never a
  /// person's real name (tm/API.md `mark_bad`).
  final String actor;
  final String? reason;
  final String? levelFrom;
  final String? levelTo;

  /// C12 actor kind (`engine`, `validator`, `owner`, ...).
  final String? actorKind;

  /// String identity of a level record (C12 "String").
  final String? project;
  final String? resource;
  final String? stringKey;
  final String? locale;

  /// The `levels.jsonl` record id; unique, so an import runs twice safely.
  final String? recordId;
  final String? findingId;

  /// The `actions` row of a bulk action (plan 8.5).
  final String? actionId;
  final String? valueHashBefore;
  final String? valueHashAfter;
  final String? sourceHashBefore;
  final String? sourceHashAfter;

  /// The imported record as one JSON object with sorted keys, so fields this
  /// table has no column for (for example the WS27 base hashes) are kept.
  final String? record;
  const EventRow({
    required this.id,
    required this.at,
    this.translationId,
    required this.kind,
    required this.actor,
    this.reason,
    this.levelFrom,
    this.levelTo,
    this.actorKind,
    this.project,
    this.resource,
    this.stringKey,
    this.locale,
    this.recordId,
    this.findingId,
    this.actionId,
    this.valueHashBefore,
    this.valueHashAfter,
    this.sourceHashBefore,
    this.sourceHashAfter,
    this.record,
  });
  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    map['id'] = Variable<int>(id);
    map['at'] = Variable<String>(at);
    if (!nullToAbsent || translationId != null) {
      map['translation_id'] = Variable<int>(translationId);
    }
    map['kind'] = Variable<String>(kind);
    map['actor'] = Variable<String>(actor);
    if (!nullToAbsent || reason != null) {
      map['reason'] = Variable<String>(reason);
    }
    if (!nullToAbsent || levelFrom != null) {
      map['level_from'] = Variable<String>(levelFrom);
    }
    if (!nullToAbsent || levelTo != null) {
      map['level_to'] = Variable<String>(levelTo);
    }
    if (!nullToAbsent || actorKind != null) {
      map['actor_kind'] = Variable<String>(actorKind);
    }
    if (!nullToAbsent || project != null) {
      map['project'] = Variable<String>(project);
    }
    if (!nullToAbsent || resource != null) {
      map['resource'] = Variable<String>(resource);
    }
    if (!nullToAbsent || stringKey != null) {
      map['string_key'] = Variable<String>(stringKey);
    }
    if (!nullToAbsent || locale != null) {
      map['locale'] = Variable<String>(locale);
    }
    if (!nullToAbsent || recordId != null) {
      map['record_id'] = Variable<String>(recordId);
    }
    if (!nullToAbsent || findingId != null) {
      map['finding_id'] = Variable<String>(findingId);
    }
    if (!nullToAbsent || actionId != null) {
      map['action_id'] = Variable<String>(actionId);
    }
    if (!nullToAbsent || valueHashBefore != null) {
      map['value_hash_before'] = Variable<String>(valueHashBefore);
    }
    if (!nullToAbsent || valueHashAfter != null) {
      map['value_hash_after'] = Variable<String>(valueHashAfter);
    }
    if (!nullToAbsent || sourceHashBefore != null) {
      map['source_hash_before'] = Variable<String>(sourceHashBefore);
    }
    if (!nullToAbsent || sourceHashAfter != null) {
      map['source_hash_after'] = Variable<String>(sourceHashAfter);
    }
    if (!nullToAbsent || record != null) {
      map['record'] = Variable<String>(record);
    }
    return map;
  }

  EventsCompanion toCompanion(bool nullToAbsent) {
    return EventsCompanion(
      id: Value(id),
      at: Value(at),
      translationId: translationId == null && nullToAbsent
          ? const Value.absent()
          : Value(translationId),
      kind: Value(kind),
      actor: Value(actor),
      reason: reason == null && nullToAbsent
          ? const Value.absent()
          : Value(reason),
      levelFrom: levelFrom == null && nullToAbsent
          ? const Value.absent()
          : Value(levelFrom),
      levelTo: levelTo == null && nullToAbsent
          ? const Value.absent()
          : Value(levelTo),
      actorKind: actorKind == null && nullToAbsent
          ? const Value.absent()
          : Value(actorKind),
      project: project == null && nullToAbsent
          ? const Value.absent()
          : Value(project),
      resource: resource == null && nullToAbsent
          ? const Value.absent()
          : Value(resource),
      stringKey: stringKey == null && nullToAbsent
          ? const Value.absent()
          : Value(stringKey),
      locale: locale == null && nullToAbsent
          ? const Value.absent()
          : Value(locale),
      recordId: recordId == null && nullToAbsent
          ? const Value.absent()
          : Value(recordId),
      findingId: findingId == null && nullToAbsent
          ? const Value.absent()
          : Value(findingId),
      actionId: actionId == null && nullToAbsent
          ? const Value.absent()
          : Value(actionId),
      valueHashBefore: valueHashBefore == null && nullToAbsent
          ? const Value.absent()
          : Value(valueHashBefore),
      valueHashAfter: valueHashAfter == null && nullToAbsent
          ? const Value.absent()
          : Value(valueHashAfter),
      sourceHashBefore: sourceHashBefore == null && nullToAbsent
          ? const Value.absent()
          : Value(sourceHashBefore),
      sourceHashAfter: sourceHashAfter == null && nullToAbsent
          ? const Value.absent()
          : Value(sourceHashAfter),
      record: record == null && nullToAbsent
          ? const Value.absent()
          : Value(record),
    );
  }

  factory EventRow.fromJson(
    Map<String, dynamic> json, {
    ValueSerializer? serializer,
  }) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return EventRow(
      id: serializer.fromJson<int>(json['id']),
      at: serializer.fromJson<String>(json['at']),
      translationId: serializer.fromJson<int?>(json['translationId']),
      kind: serializer.fromJson<String>(json['kind']),
      actor: serializer.fromJson<String>(json['actor']),
      reason: serializer.fromJson<String?>(json['reason']),
      levelFrom: serializer.fromJson<String?>(json['levelFrom']),
      levelTo: serializer.fromJson<String?>(json['levelTo']),
      actorKind: serializer.fromJson<String?>(json['actorKind']),
      project: serializer.fromJson<String?>(json['project']),
      resource: serializer.fromJson<String?>(json['resource']),
      stringKey: serializer.fromJson<String?>(json['stringKey']),
      locale: serializer.fromJson<String?>(json['locale']),
      recordId: serializer.fromJson<String?>(json['recordId']),
      findingId: serializer.fromJson<String?>(json['findingId']),
      actionId: serializer.fromJson<String?>(json['actionId']),
      valueHashBefore: serializer.fromJson<String?>(json['valueHashBefore']),
      valueHashAfter: serializer.fromJson<String?>(json['valueHashAfter']),
      sourceHashBefore: serializer.fromJson<String?>(json['sourceHashBefore']),
      sourceHashAfter: serializer.fromJson<String?>(json['sourceHashAfter']),
      record: serializer.fromJson<String?>(json['record']),
    );
  }
  @override
  Map<String, dynamic> toJson({ValueSerializer? serializer}) {
    serializer ??= driftRuntimeOptions.defaultSerializer;
    return <String, dynamic>{
      'id': serializer.toJson<int>(id),
      'at': serializer.toJson<String>(at),
      'translationId': serializer.toJson<int?>(translationId),
      'kind': serializer.toJson<String>(kind),
      'actor': serializer.toJson<String>(actor),
      'reason': serializer.toJson<String?>(reason),
      'levelFrom': serializer.toJson<String?>(levelFrom),
      'levelTo': serializer.toJson<String?>(levelTo),
      'actorKind': serializer.toJson<String?>(actorKind),
      'project': serializer.toJson<String?>(project),
      'resource': serializer.toJson<String?>(resource),
      'stringKey': serializer.toJson<String?>(stringKey),
      'locale': serializer.toJson<String?>(locale),
      'recordId': serializer.toJson<String?>(recordId),
      'findingId': serializer.toJson<String?>(findingId),
      'actionId': serializer.toJson<String?>(actionId),
      'valueHashBefore': serializer.toJson<String?>(valueHashBefore),
      'valueHashAfter': serializer.toJson<String?>(valueHashAfter),
      'sourceHashBefore': serializer.toJson<String?>(sourceHashBefore),
      'sourceHashAfter': serializer.toJson<String?>(sourceHashAfter),
      'record': serializer.toJson<String?>(record),
    };
  }

  EventRow copyWith({
    int? id,
    String? at,
    Value<int?> translationId = const Value.absent(),
    String? kind,
    String? actor,
    Value<String?> reason = const Value.absent(),
    Value<String?> levelFrom = const Value.absent(),
    Value<String?> levelTo = const Value.absent(),
    Value<String?> actorKind = const Value.absent(),
    Value<String?> project = const Value.absent(),
    Value<String?> resource = const Value.absent(),
    Value<String?> stringKey = const Value.absent(),
    Value<String?> locale = const Value.absent(),
    Value<String?> recordId = const Value.absent(),
    Value<String?> findingId = const Value.absent(),
    Value<String?> actionId = const Value.absent(),
    Value<String?> valueHashBefore = const Value.absent(),
    Value<String?> valueHashAfter = const Value.absent(),
    Value<String?> sourceHashBefore = const Value.absent(),
    Value<String?> sourceHashAfter = const Value.absent(),
    Value<String?> record = const Value.absent(),
  }) => EventRow(
    id: id ?? this.id,
    at: at ?? this.at,
    translationId: translationId.present
        ? translationId.value
        : this.translationId,
    kind: kind ?? this.kind,
    actor: actor ?? this.actor,
    reason: reason.present ? reason.value : this.reason,
    levelFrom: levelFrom.present ? levelFrom.value : this.levelFrom,
    levelTo: levelTo.present ? levelTo.value : this.levelTo,
    actorKind: actorKind.present ? actorKind.value : this.actorKind,
    project: project.present ? project.value : this.project,
    resource: resource.present ? resource.value : this.resource,
    stringKey: stringKey.present ? stringKey.value : this.stringKey,
    locale: locale.present ? locale.value : this.locale,
    recordId: recordId.present ? recordId.value : this.recordId,
    findingId: findingId.present ? findingId.value : this.findingId,
    actionId: actionId.present ? actionId.value : this.actionId,
    valueHashBefore: valueHashBefore.present
        ? valueHashBefore.value
        : this.valueHashBefore,
    valueHashAfter: valueHashAfter.present
        ? valueHashAfter.value
        : this.valueHashAfter,
    sourceHashBefore: sourceHashBefore.present
        ? sourceHashBefore.value
        : this.sourceHashBefore,
    sourceHashAfter: sourceHashAfter.present
        ? sourceHashAfter.value
        : this.sourceHashAfter,
    record: record.present ? record.value : this.record,
  );
  EventRow copyWithCompanion(EventsCompanion data) {
    return EventRow(
      id: data.id.present ? data.id.value : this.id,
      at: data.at.present ? data.at.value : this.at,
      translationId: data.translationId.present
          ? data.translationId.value
          : this.translationId,
      kind: data.kind.present ? data.kind.value : this.kind,
      actor: data.actor.present ? data.actor.value : this.actor,
      reason: data.reason.present ? data.reason.value : this.reason,
      levelFrom: data.levelFrom.present ? data.levelFrom.value : this.levelFrom,
      levelTo: data.levelTo.present ? data.levelTo.value : this.levelTo,
      actorKind: data.actorKind.present ? data.actorKind.value : this.actorKind,
      project: data.project.present ? data.project.value : this.project,
      resource: data.resource.present ? data.resource.value : this.resource,
      stringKey: data.stringKey.present ? data.stringKey.value : this.stringKey,
      locale: data.locale.present ? data.locale.value : this.locale,
      recordId: data.recordId.present ? data.recordId.value : this.recordId,
      findingId: data.findingId.present ? data.findingId.value : this.findingId,
      actionId: data.actionId.present ? data.actionId.value : this.actionId,
      valueHashBefore: data.valueHashBefore.present
          ? data.valueHashBefore.value
          : this.valueHashBefore,
      valueHashAfter: data.valueHashAfter.present
          ? data.valueHashAfter.value
          : this.valueHashAfter,
      sourceHashBefore: data.sourceHashBefore.present
          ? data.sourceHashBefore.value
          : this.sourceHashBefore,
      sourceHashAfter: data.sourceHashAfter.present
          ? data.sourceHashAfter.value
          : this.sourceHashAfter,
      record: data.record.present ? data.record.value : this.record,
    );
  }

  @override
  String toString() {
    return (StringBuffer('EventRow(')
          ..write('id: $id, ')
          ..write('at: $at, ')
          ..write('translationId: $translationId, ')
          ..write('kind: $kind, ')
          ..write('actor: $actor, ')
          ..write('reason: $reason, ')
          ..write('levelFrom: $levelFrom, ')
          ..write('levelTo: $levelTo, ')
          ..write('actorKind: $actorKind, ')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('locale: $locale, ')
          ..write('recordId: $recordId, ')
          ..write('findingId: $findingId, ')
          ..write('actionId: $actionId, ')
          ..write('valueHashBefore: $valueHashBefore, ')
          ..write('valueHashAfter: $valueHashAfter, ')
          ..write('sourceHashBefore: $sourceHashBefore, ')
          ..write('sourceHashAfter: $sourceHashAfter, ')
          ..write('record: $record')
          ..write(')'))
        .toString();
  }

  @override
  int get hashCode => Object.hashAll([
    id,
    at,
    translationId,
    kind,
    actor,
    reason,
    levelFrom,
    levelTo,
    actorKind,
    project,
    resource,
    stringKey,
    locale,
    recordId,
    findingId,
    actionId,
    valueHashBefore,
    valueHashAfter,
    sourceHashBefore,
    sourceHashAfter,
    record,
  ]);
  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      (other is EventRow &&
          other.id == this.id &&
          other.at == this.at &&
          other.translationId == this.translationId &&
          other.kind == this.kind &&
          other.actor == this.actor &&
          other.reason == this.reason &&
          other.levelFrom == this.levelFrom &&
          other.levelTo == this.levelTo &&
          other.actorKind == this.actorKind &&
          other.project == this.project &&
          other.resource == this.resource &&
          other.stringKey == this.stringKey &&
          other.locale == this.locale &&
          other.recordId == this.recordId &&
          other.findingId == this.findingId &&
          other.actionId == this.actionId &&
          other.valueHashBefore == this.valueHashBefore &&
          other.valueHashAfter == this.valueHashAfter &&
          other.sourceHashBefore == this.sourceHashBefore &&
          other.sourceHashAfter == this.sourceHashAfter &&
          other.record == this.record);
}

class EventsCompanion extends UpdateCompanion<EventRow> {
  final Value<int> id;
  final Value<String> at;
  final Value<int?> translationId;
  final Value<String> kind;
  final Value<String> actor;
  final Value<String?> reason;
  final Value<String?> levelFrom;
  final Value<String?> levelTo;
  final Value<String?> actorKind;
  final Value<String?> project;
  final Value<String?> resource;
  final Value<String?> stringKey;
  final Value<String?> locale;
  final Value<String?> recordId;
  final Value<String?> findingId;
  final Value<String?> actionId;
  final Value<String?> valueHashBefore;
  final Value<String?> valueHashAfter;
  final Value<String?> sourceHashBefore;
  final Value<String?> sourceHashAfter;
  final Value<String?> record;
  const EventsCompanion({
    this.id = const Value.absent(),
    this.at = const Value.absent(),
    this.translationId = const Value.absent(),
    this.kind = const Value.absent(),
    this.actor = const Value.absent(),
    this.reason = const Value.absent(),
    this.levelFrom = const Value.absent(),
    this.levelTo = const Value.absent(),
    this.actorKind = const Value.absent(),
    this.project = const Value.absent(),
    this.resource = const Value.absent(),
    this.stringKey = const Value.absent(),
    this.locale = const Value.absent(),
    this.recordId = const Value.absent(),
    this.findingId = const Value.absent(),
    this.actionId = const Value.absent(),
    this.valueHashBefore = const Value.absent(),
    this.valueHashAfter = const Value.absent(),
    this.sourceHashBefore = const Value.absent(),
    this.sourceHashAfter = const Value.absent(),
    this.record = const Value.absent(),
  });
  EventsCompanion.insert({
    this.id = const Value.absent(),
    required String at,
    this.translationId = const Value.absent(),
    required String kind,
    required String actor,
    this.reason = const Value.absent(),
    this.levelFrom = const Value.absent(),
    this.levelTo = const Value.absent(),
    this.actorKind = const Value.absent(),
    this.project = const Value.absent(),
    this.resource = const Value.absent(),
    this.stringKey = const Value.absent(),
    this.locale = const Value.absent(),
    this.recordId = const Value.absent(),
    this.findingId = const Value.absent(),
    this.actionId = const Value.absent(),
    this.valueHashBefore = const Value.absent(),
    this.valueHashAfter = const Value.absent(),
    this.sourceHashBefore = const Value.absent(),
    this.sourceHashAfter = const Value.absent(),
    this.record = const Value.absent(),
  }) : at = Value(at),
       kind = Value(kind),
       actor = Value(actor);
  static Insertable<EventRow> custom({
    Expression<int>? id,
    Expression<String>? at,
    Expression<int>? translationId,
    Expression<String>? kind,
    Expression<String>? actor,
    Expression<String>? reason,
    Expression<String>? levelFrom,
    Expression<String>? levelTo,
    Expression<String>? actorKind,
    Expression<String>? project,
    Expression<String>? resource,
    Expression<String>? stringKey,
    Expression<String>? locale,
    Expression<String>? recordId,
    Expression<String>? findingId,
    Expression<String>? actionId,
    Expression<String>? valueHashBefore,
    Expression<String>? valueHashAfter,
    Expression<String>? sourceHashBefore,
    Expression<String>? sourceHashAfter,
    Expression<String>? record,
  }) {
    return RawValuesInsertable({
      if (id != null) 'id': id,
      if (at != null) 'at': at,
      if (translationId != null) 'translation_id': translationId,
      if (kind != null) 'kind': kind,
      if (actor != null) 'actor': actor,
      if (reason != null) 'reason': reason,
      if (levelFrom != null) 'level_from': levelFrom,
      if (levelTo != null) 'level_to': levelTo,
      if (actorKind != null) 'actor_kind': actorKind,
      if (project != null) 'project': project,
      if (resource != null) 'resource': resource,
      if (stringKey != null) 'string_key': stringKey,
      if (locale != null) 'locale': locale,
      if (recordId != null) 'record_id': recordId,
      if (findingId != null) 'finding_id': findingId,
      if (actionId != null) 'action_id': actionId,
      if (valueHashBefore != null) 'value_hash_before': valueHashBefore,
      if (valueHashAfter != null) 'value_hash_after': valueHashAfter,
      if (sourceHashBefore != null) 'source_hash_before': sourceHashBefore,
      if (sourceHashAfter != null) 'source_hash_after': sourceHashAfter,
      if (record != null) 'record': record,
    });
  }

  EventsCompanion copyWith({
    Value<int>? id,
    Value<String>? at,
    Value<int?>? translationId,
    Value<String>? kind,
    Value<String>? actor,
    Value<String?>? reason,
    Value<String?>? levelFrom,
    Value<String?>? levelTo,
    Value<String?>? actorKind,
    Value<String?>? project,
    Value<String?>? resource,
    Value<String?>? stringKey,
    Value<String?>? locale,
    Value<String?>? recordId,
    Value<String?>? findingId,
    Value<String?>? actionId,
    Value<String?>? valueHashBefore,
    Value<String?>? valueHashAfter,
    Value<String?>? sourceHashBefore,
    Value<String?>? sourceHashAfter,
    Value<String?>? record,
  }) {
    return EventsCompanion(
      id: id ?? this.id,
      at: at ?? this.at,
      translationId: translationId ?? this.translationId,
      kind: kind ?? this.kind,
      actor: actor ?? this.actor,
      reason: reason ?? this.reason,
      levelFrom: levelFrom ?? this.levelFrom,
      levelTo: levelTo ?? this.levelTo,
      actorKind: actorKind ?? this.actorKind,
      project: project ?? this.project,
      resource: resource ?? this.resource,
      stringKey: stringKey ?? this.stringKey,
      locale: locale ?? this.locale,
      recordId: recordId ?? this.recordId,
      findingId: findingId ?? this.findingId,
      actionId: actionId ?? this.actionId,
      valueHashBefore: valueHashBefore ?? this.valueHashBefore,
      valueHashAfter: valueHashAfter ?? this.valueHashAfter,
      sourceHashBefore: sourceHashBefore ?? this.sourceHashBefore,
      sourceHashAfter: sourceHashAfter ?? this.sourceHashAfter,
      record: record ?? this.record,
    );
  }

  @override
  Map<String, Expression> toColumns(bool nullToAbsent) {
    final map = <String, Expression>{};
    if (id.present) {
      map['id'] = Variable<int>(id.value);
    }
    if (at.present) {
      map['at'] = Variable<String>(at.value);
    }
    if (translationId.present) {
      map['translation_id'] = Variable<int>(translationId.value);
    }
    if (kind.present) {
      map['kind'] = Variable<String>(kind.value);
    }
    if (actor.present) {
      map['actor'] = Variable<String>(actor.value);
    }
    if (reason.present) {
      map['reason'] = Variable<String>(reason.value);
    }
    if (levelFrom.present) {
      map['level_from'] = Variable<String>(levelFrom.value);
    }
    if (levelTo.present) {
      map['level_to'] = Variable<String>(levelTo.value);
    }
    if (actorKind.present) {
      map['actor_kind'] = Variable<String>(actorKind.value);
    }
    if (project.present) {
      map['project'] = Variable<String>(project.value);
    }
    if (resource.present) {
      map['resource'] = Variable<String>(resource.value);
    }
    if (stringKey.present) {
      map['string_key'] = Variable<String>(stringKey.value);
    }
    if (locale.present) {
      map['locale'] = Variable<String>(locale.value);
    }
    if (recordId.present) {
      map['record_id'] = Variable<String>(recordId.value);
    }
    if (findingId.present) {
      map['finding_id'] = Variable<String>(findingId.value);
    }
    if (actionId.present) {
      map['action_id'] = Variable<String>(actionId.value);
    }
    if (valueHashBefore.present) {
      map['value_hash_before'] = Variable<String>(valueHashBefore.value);
    }
    if (valueHashAfter.present) {
      map['value_hash_after'] = Variable<String>(valueHashAfter.value);
    }
    if (sourceHashBefore.present) {
      map['source_hash_before'] = Variable<String>(sourceHashBefore.value);
    }
    if (sourceHashAfter.present) {
      map['source_hash_after'] = Variable<String>(sourceHashAfter.value);
    }
    if (record.present) {
      map['record'] = Variable<String>(record.value);
    }
    return map;
  }

  @override
  String toString() {
    return (StringBuffer('EventsCompanion(')
          ..write('id: $id, ')
          ..write('at: $at, ')
          ..write('translationId: $translationId, ')
          ..write('kind: $kind, ')
          ..write('actor: $actor, ')
          ..write('reason: $reason, ')
          ..write('levelFrom: $levelFrom, ')
          ..write('levelTo: $levelTo, ')
          ..write('actorKind: $actorKind, ')
          ..write('project: $project, ')
          ..write('resource: $resource, ')
          ..write('stringKey: $stringKey, ')
          ..write('locale: $locale, ')
          ..write('recordId: $recordId, ')
          ..write('findingId: $findingId, ')
          ..write('actionId: $actionId, ')
          ..write('valueHashBefore: $valueHashBefore, ')
          ..write('valueHashAfter: $valueHashAfter, ')
          ..write('sourceHashBefore: $sourceHashBefore, ')
          ..write('sourceHashAfter: $sourceHashAfter, ')
          ..write('record: $record')
          ..write(')'))
        .toString();
  }
}

abstract class _$TmDatabase extends GeneratedDatabase {
  _$TmDatabase(QueryExecutor e) : super(e);
  $TmDatabaseManager get managers => $TmDatabaseManager(this);
  late final $SourceStringsTable sourceStrings = $SourceStringsTable(this);
  late final $TranslationsTable translations = $TranslationsTable(this);
  late final $UsagesTable usages = $UsagesTable(this);
  late final $UsageValuesTable usageValues = $UsageValuesTable(this);
  late final $EventsTable events = $EventsTable(this);
  late final Index translationsLookup = Index(
    'translations_lookup',
    'CREATE INDEX translations_lookup ON translations (source_id, context_key, locale)',
  );
  late final Index eventsRecordId = Index(
    'events_record_id',
    'CREATE UNIQUE INDEX events_record_id ON events (record_id)',
  );
  late final Index eventsString = Index(
    'events_string',
    'CREATE INDEX events_string ON events (project, resource, string_key, locale)',
  );
  @override
  Iterable<TableInfo<Table, Object?>> get allTables =>
      allSchemaEntities.whereType<TableInfo<Table, Object?>>();
  @override
  List<DatabaseSchemaEntity> get allSchemaEntities => [
    sourceStrings,
    translations,
    usages,
    usageValues,
    events,
    translationsLookup,
    eventsRecordId,
    eventsString,
  ];
  @override
  DriftDatabaseOptions get options =>
      const DriftDatabaseOptions(storeDateTimeAsText: true);
}

typedef $$SourceStringsTableCreateCompanionBuilder =
    SourceStringsCompanion Function({
      Value<int> id,
      required String sourceSha256,
      required String sourceText,
      required String createdAt,
    });
typedef $$SourceStringsTableUpdateCompanionBuilder =
    SourceStringsCompanion Function({
      Value<int> id,
      Value<String> sourceSha256,
      Value<String> sourceText,
      Value<String> createdAt,
    });

final class $$SourceStringsTableReferences
    extends BaseReferences<_$TmDatabase, $SourceStringsTable, SourceStringRow> {
  $$SourceStringsTableReferences(
    super.$_db,
    super.$_table,
    super.$_typedResult,
  );

  static MultiTypedResultKey<$TranslationsTable, List<TranslationRow>>
  _translationsRefsTable(_$TmDatabase db) => MultiTypedResultKey.fromTable(
    db.translations,
    aliasName: 'source_strings__id__translations__source_id',
  );

  $$TranslationsTableProcessedTableManager get translationsRefs {
    final manager = $$TranslationsTableTableManager(
      $_db,
      $_db.translations,
    ).filter((f) => f.sourceId.id.sqlEquals($_itemColumn<int>('id')!));

    final cache = $_typedResult.readTableOrNull(_translationsRefsTable($_db));
    return ProcessedTableManager(
      manager.$state.copyWith(prefetchedData: cache),
    );
  }

  static MultiTypedResultKey<$UsagesTable, List<UsageRow>> _usagesRefsTable(
    _$TmDatabase db,
  ) => MultiTypedResultKey.fromTable(
    db.usages,
    aliasName: 'source_strings__id__usages__source_id',
  );

  $$UsagesTableProcessedTableManager get usagesRefs {
    final manager = $$UsagesTableTableManager(
      $_db,
      $_db.usages,
    ).filter((f) => f.sourceId.id.sqlEquals($_itemColumn<int>('id')!));

    final cache = $_typedResult.readTableOrNull(_usagesRefsTable($_db));
    return ProcessedTableManager(
      manager.$state.copyWith(prefetchedData: cache),
    );
  }
}

class $$SourceStringsTableFilterComposer
    extends Composer<_$TmDatabase, $SourceStringsTable> {
  $$SourceStringsTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get sourceSha256 => $composableBuilder(
    column: $table.sourceSha256,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get sourceText => $composableBuilder(
    column: $table.sourceText,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get createdAt => $composableBuilder(
    column: $table.createdAt,
    builder: (column) => ColumnFilters(column),
  );

  Expression<bool> translationsRefs(
    Expression<bool> Function($$TranslationsTableFilterComposer f) f,
  ) {
    final $$TranslationsTableFilterComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.id,
      referencedTable: $db.translations,
      getReferencedColumn: (t) => t.sourceId,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$TranslationsTableFilterComposer(
            $db: $db,
            $table: $db.translations,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return f(composer);
  }

  Expression<bool> usagesRefs(
    Expression<bool> Function($$UsagesTableFilterComposer f) f,
  ) {
    final $$UsagesTableFilterComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.id,
      referencedTable: $db.usages,
      getReferencedColumn: (t) => t.sourceId,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$UsagesTableFilterComposer(
            $db: $db,
            $table: $db.usages,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return f(composer);
  }
}

class $$SourceStringsTableOrderingComposer
    extends Composer<_$TmDatabase, $SourceStringsTable> {
  $$SourceStringsTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get sourceSha256 => $composableBuilder(
    column: $table.sourceSha256,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get sourceText => $composableBuilder(
    column: $table.sourceText,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get createdAt => $composableBuilder(
    column: $table.createdAt,
    builder: (column) => ColumnOrderings(column),
  );
}

class $$SourceStringsTableAnnotationComposer
    extends Composer<_$TmDatabase, $SourceStringsTable> {
  $$SourceStringsTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<String> get sourceSha256 => $composableBuilder(
    column: $table.sourceSha256,
    builder: (column) => column,
  );

  GeneratedColumn<String> get sourceText => $composableBuilder(
    column: $table.sourceText,
    builder: (column) => column,
  );

  GeneratedColumn<String> get createdAt =>
      $composableBuilder(column: $table.createdAt, builder: (column) => column);

  Expression<T> translationsRefs<T extends Object>(
    Expression<T> Function($$TranslationsTableAnnotationComposer a) f,
  ) {
    final $$TranslationsTableAnnotationComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.id,
      referencedTable: $db.translations,
      getReferencedColumn: (t) => t.sourceId,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$TranslationsTableAnnotationComposer(
            $db: $db,
            $table: $db.translations,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return f(composer);
  }

  Expression<T> usagesRefs<T extends Object>(
    Expression<T> Function($$UsagesTableAnnotationComposer a) f,
  ) {
    final $$UsagesTableAnnotationComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.id,
      referencedTable: $db.usages,
      getReferencedColumn: (t) => t.sourceId,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$UsagesTableAnnotationComposer(
            $db: $db,
            $table: $db.usages,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return f(composer);
  }
}

class $$SourceStringsTableTableManager
    extends
        RootTableManager<
          _$TmDatabase,
          $SourceStringsTable,
          SourceStringRow,
          $$SourceStringsTableFilterComposer,
          $$SourceStringsTableOrderingComposer,
          $$SourceStringsTableAnnotationComposer,
          $$SourceStringsTableCreateCompanionBuilder,
          $$SourceStringsTableUpdateCompanionBuilder,
          (SourceStringRow, $$SourceStringsTableReferences),
          SourceStringRow,
          PrefetchHooks Function({bool translationsRefs, bool usagesRefs})
        > {
  $$SourceStringsTableTableManager(_$TmDatabase db, $SourceStringsTable table)
    : super(
        TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$SourceStringsTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$SourceStringsTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$SourceStringsTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                Value<String> sourceSha256 = const Value.absent(),
                Value<String> sourceText = const Value.absent(),
                Value<String> createdAt = const Value.absent(),
              }) => SourceStringsCompanion(
                id: id,
                sourceSha256: sourceSha256,
                sourceText: sourceText,
                createdAt: createdAt,
              ),
          createCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                required String sourceSha256,
                required String sourceText,
                required String createdAt,
              }) => SourceStringsCompanion.insert(
                id: id,
                sourceSha256: sourceSha256,
                sourceText: sourceText,
                createdAt: createdAt,
              ),
          withReferenceMapper: (p0) => p0
              .map(
                (e) => (
                  e.readTable<$SourceStringsTable, SourceStringRow>(table),
                  $$SourceStringsTableReferences(db, table, e),
                ),
              )
              .toList(),
          prefetchHooksCallback:
              ({translationsRefs = false, usagesRefs = false}) {
                return PrefetchHooks(
                  db: db,
                  explicitlyWatchedTables: [
                    if (translationsRefs) db.translations,
                    if (usagesRefs) db.usages,
                  ],
                  addJoins: null,
                  getPrefetchedDataCallback: (items) async {
                    return [
                      if (translationsRefs)
                        await $_getPrefetchedDataByColumns<
                          SourceStringRow,
                          $SourceStringsTable,
                          TranslationRow,
                          $TranslationsTable
                        >(
                          currentTable: table,
                          referencedTable: $$SourceStringsTableReferences
                              ._translationsRefsTable(db),
                          managerFromTypedResult: (p0) =>
                              $$SourceStringsTableReferences(
                                db,
                                table,
                                p0,
                              ).translationsRefs,
                          currentColumn: 'id',
                          referencedColumn: 'source_id',
                          typedResults: items,
                        ),
                      if (usagesRefs)
                        await $_getPrefetchedDataByColumns<
                          SourceStringRow,
                          $SourceStringsTable,
                          UsageRow,
                          $UsagesTable
                        >(
                          currentTable: table,
                          referencedTable: $$SourceStringsTableReferences
                              ._usagesRefsTable(db),
                          managerFromTypedResult: (p0) =>
                              $$SourceStringsTableReferences(
                                db,
                                table,
                                p0,
                              ).usagesRefs,
                          currentColumn: 'id',
                          referencedColumn: 'source_id',
                          typedResults: items,
                        ),
                    ];
                  },
                );
              },
        ),
      );
}

typedef $$SourceStringsTableProcessedTableManager =
    ProcessedTableManager<
      _$TmDatabase,
      $SourceStringsTable,
      SourceStringRow,
      $$SourceStringsTableFilterComposer,
      $$SourceStringsTableOrderingComposer,
      $$SourceStringsTableAnnotationComposer,
      $$SourceStringsTableCreateCompanionBuilder,
      $$SourceStringsTableUpdateCompanionBuilder,
      (SourceStringRow, $$SourceStringsTableReferences),
      SourceStringRow,
      PrefetchHooks Function({bool translationsRefs, bool usagesRefs})
    >;
typedef $$TranslationsTableCreateCompanionBuilder =
    TranslationsCompanion Function({
      Value<int> id,
      required int sourceId,
      required String contextKey,
      required String locale,
      required String value,
      required String valueSha256,
      required String status,
      required String project,
      Value<String?> engine,
      Value<String?> model,
      Value<String?> modelDigest,
      Value<String?> promptVersion,
      Value<String?> placeholderMode,
      required String validatorVersion,
      required bool isCurrent,
      Value<int?> supersededBy,
      Value<String?> badReason,
      required String createdAt,
      Value<String?> level,
    });
typedef $$TranslationsTableUpdateCompanionBuilder =
    TranslationsCompanion Function({
      Value<int> id,
      Value<int> sourceId,
      Value<String> contextKey,
      Value<String> locale,
      Value<String> value,
      Value<String> valueSha256,
      Value<String> status,
      Value<String> project,
      Value<String?> engine,
      Value<String?> model,
      Value<String?> modelDigest,
      Value<String?> promptVersion,
      Value<String?> placeholderMode,
      Value<String> validatorVersion,
      Value<bool> isCurrent,
      Value<int?> supersededBy,
      Value<String?> badReason,
      Value<String> createdAt,
      Value<String?> level,
    });

final class $$TranslationsTableReferences
    extends BaseReferences<_$TmDatabase, $TranslationsTable, TranslationRow> {
  $$TranslationsTableReferences(super.$_db, super.$_table, super.$_typedResult);

  static $SourceStringsTable _sourceIdTable(_$TmDatabase db) => db.sourceStrings
      .createAlias('translations__source_id__source_strings__id');

  $$SourceStringsTableProcessedTableManager get sourceId {
    final $_column = $_itemColumn<int>('source_id')!;

    final manager = $$SourceStringsTableTableManager(
      $_db,
      $_db.sourceStrings,
    ).filter((f) => f.id.sqlEquals($_column));
    final item = $_typedResult.readTableOrNull(_sourceIdTable($_db));
    if (item == null) return manager;
    return ProcessedTableManager(
      manager.$state.copyWith(prefetchedData: [item]),
    );
  }
}

class $$TranslationsTableFilterComposer
    extends Composer<_$TmDatabase, $TranslationsTable> {
  $$TranslationsTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get value => $composableBuilder(
    column: $table.value,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get status => $composableBuilder(
    column: $table.status,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get engine => $composableBuilder(
    column: $table.engine,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get model => $composableBuilder(
    column: $table.model,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get modelDigest => $composableBuilder(
    column: $table.modelDigest,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get promptVersion => $composableBuilder(
    column: $table.promptVersion,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get placeholderMode => $composableBuilder(
    column: $table.placeholderMode,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get validatorVersion => $composableBuilder(
    column: $table.validatorVersion,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<bool> get isCurrent => $composableBuilder(
    column: $table.isCurrent,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<int> get supersededBy => $composableBuilder(
    column: $table.supersededBy,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get badReason => $composableBuilder(
    column: $table.badReason,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get createdAt => $composableBuilder(
    column: $table.createdAt,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get level => $composableBuilder(
    column: $table.level,
    builder: (column) => ColumnFilters(column),
  );

  $$SourceStringsTableFilterComposer get sourceId {
    final $$SourceStringsTableFilterComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableFilterComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$TranslationsTableOrderingComposer
    extends Composer<_$TmDatabase, $TranslationsTable> {
  $$TranslationsTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get value => $composableBuilder(
    column: $table.value,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get status => $composableBuilder(
    column: $table.status,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get engine => $composableBuilder(
    column: $table.engine,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get model => $composableBuilder(
    column: $table.model,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get modelDigest => $composableBuilder(
    column: $table.modelDigest,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get promptVersion => $composableBuilder(
    column: $table.promptVersion,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get placeholderMode => $composableBuilder(
    column: $table.placeholderMode,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get validatorVersion => $composableBuilder(
    column: $table.validatorVersion,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<bool> get isCurrent => $composableBuilder(
    column: $table.isCurrent,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<int> get supersededBy => $composableBuilder(
    column: $table.supersededBy,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get badReason => $composableBuilder(
    column: $table.badReason,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get createdAt => $composableBuilder(
    column: $table.createdAt,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get level => $composableBuilder(
    column: $table.level,
    builder: (column) => ColumnOrderings(column),
  );

  $$SourceStringsTableOrderingComposer get sourceId {
    final $$SourceStringsTableOrderingComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableOrderingComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$TranslationsTableAnnotationComposer
    extends Composer<_$TmDatabase, $TranslationsTable> {
  $$TranslationsTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => column,
  );

  GeneratedColumn<String> get locale =>
      $composableBuilder(column: $table.locale, builder: (column) => column);

  GeneratedColumn<String> get value =>
      $composableBuilder(column: $table.value, builder: (column) => column);

  GeneratedColumn<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => column,
  );

  GeneratedColumn<String> get status =>
      $composableBuilder(column: $table.status, builder: (column) => column);

  GeneratedColumn<String> get project =>
      $composableBuilder(column: $table.project, builder: (column) => column);

  GeneratedColumn<String> get engine =>
      $composableBuilder(column: $table.engine, builder: (column) => column);

  GeneratedColumn<String> get model =>
      $composableBuilder(column: $table.model, builder: (column) => column);

  GeneratedColumn<String> get modelDigest => $composableBuilder(
    column: $table.modelDigest,
    builder: (column) => column,
  );

  GeneratedColumn<String> get promptVersion => $composableBuilder(
    column: $table.promptVersion,
    builder: (column) => column,
  );

  GeneratedColumn<String> get placeholderMode => $composableBuilder(
    column: $table.placeholderMode,
    builder: (column) => column,
  );

  GeneratedColumn<String> get validatorVersion => $composableBuilder(
    column: $table.validatorVersion,
    builder: (column) => column,
  );

  GeneratedColumn<bool> get isCurrent =>
      $composableBuilder(column: $table.isCurrent, builder: (column) => column);

  GeneratedColumn<int> get supersededBy => $composableBuilder(
    column: $table.supersededBy,
    builder: (column) => column,
  );

  GeneratedColumn<String> get badReason =>
      $composableBuilder(column: $table.badReason, builder: (column) => column);

  GeneratedColumn<String> get createdAt =>
      $composableBuilder(column: $table.createdAt, builder: (column) => column);

  GeneratedColumn<String> get level =>
      $composableBuilder(column: $table.level, builder: (column) => column);

  $$SourceStringsTableAnnotationComposer get sourceId {
    final $$SourceStringsTableAnnotationComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableAnnotationComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$TranslationsTableTableManager
    extends
        RootTableManager<
          _$TmDatabase,
          $TranslationsTable,
          TranslationRow,
          $$TranslationsTableFilterComposer,
          $$TranslationsTableOrderingComposer,
          $$TranslationsTableAnnotationComposer,
          $$TranslationsTableCreateCompanionBuilder,
          $$TranslationsTableUpdateCompanionBuilder,
          (TranslationRow, $$TranslationsTableReferences),
          TranslationRow,
          PrefetchHooks Function({bool sourceId})
        > {
  $$TranslationsTableTableManager(_$TmDatabase db, $TranslationsTable table)
    : super(
        TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$TranslationsTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$TranslationsTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$TranslationsTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                Value<int> sourceId = const Value.absent(),
                Value<String> contextKey = const Value.absent(),
                Value<String> locale = const Value.absent(),
                Value<String> value = const Value.absent(),
                Value<String> valueSha256 = const Value.absent(),
                Value<String> status = const Value.absent(),
                Value<String> project = const Value.absent(),
                Value<String?> engine = const Value.absent(),
                Value<String?> model = const Value.absent(),
                Value<String?> modelDigest = const Value.absent(),
                Value<String?> promptVersion = const Value.absent(),
                Value<String?> placeholderMode = const Value.absent(),
                Value<String> validatorVersion = const Value.absent(),
                Value<bool> isCurrent = const Value.absent(),
                Value<int?> supersededBy = const Value.absent(),
                Value<String?> badReason = const Value.absent(),
                Value<String> createdAt = const Value.absent(),
                Value<String?> level = const Value.absent(),
              }) => TranslationsCompanion(
                id: id,
                sourceId: sourceId,
                contextKey: contextKey,
                locale: locale,
                value: value,
                valueSha256: valueSha256,
                status: status,
                project: project,
                engine: engine,
                model: model,
                modelDigest: modelDigest,
                promptVersion: promptVersion,
                placeholderMode: placeholderMode,
                validatorVersion: validatorVersion,
                isCurrent: isCurrent,
                supersededBy: supersededBy,
                badReason: badReason,
                createdAt: createdAt,
                level: level,
              ),
          createCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                required int sourceId,
                required String contextKey,
                required String locale,
                required String value,
                required String valueSha256,
                required String status,
                required String project,
                Value<String?> engine = const Value.absent(),
                Value<String?> model = const Value.absent(),
                Value<String?> modelDigest = const Value.absent(),
                Value<String?> promptVersion = const Value.absent(),
                Value<String?> placeholderMode = const Value.absent(),
                required String validatorVersion,
                required bool isCurrent,
                Value<int?> supersededBy = const Value.absent(),
                Value<String?> badReason = const Value.absent(),
                required String createdAt,
                Value<String?> level = const Value.absent(),
              }) => TranslationsCompanion.insert(
                id: id,
                sourceId: sourceId,
                contextKey: contextKey,
                locale: locale,
                value: value,
                valueSha256: valueSha256,
                status: status,
                project: project,
                engine: engine,
                model: model,
                modelDigest: modelDigest,
                promptVersion: promptVersion,
                placeholderMode: placeholderMode,
                validatorVersion: validatorVersion,
                isCurrent: isCurrent,
                supersededBy: supersededBy,
                badReason: badReason,
                createdAt: createdAt,
                level: level,
              ),
          withReferenceMapper: (p0) => p0
              .map(
                (e) => (
                  e.readTable<$TranslationsTable, TranslationRow>(table),
                  $$TranslationsTableReferences(db, table, e),
                ),
              )
              .toList(),
          prefetchHooksCallback: ({sourceId = false}) {
            return PrefetchHooks(
              db: db,
              explicitlyWatchedTables: [],
              addJoins:
                  <
                    T extends TableManagerState<
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic
                    >
                  >(state) {
                    if (sourceId) {
                      state =
                          state.withJoin(
                                currentTable: table,
                                currentColumn: table.sourceId,
                                referencedTable: $$TranslationsTableReferences
                                    ._sourceIdTable(db),
                                referencedColumn: $$TranslationsTableReferences
                                    ._sourceIdTable(db)
                                    .id,
                              )
                              as T;
                    }

                    return state;
                  },
              getPrefetchedDataCallback: (items) async {
                return [];
              },
            );
          },
        ),
      );
}

typedef $$TranslationsTableProcessedTableManager =
    ProcessedTableManager<
      _$TmDatabase,
      $TranslationsTable,
      TranslationRow,
      $$TranslationsTableFilterComposer,
      $$TranslationsTableOrderingComposer,
      $$TranslationsTableAnnotationComposer,
      $$TranslationsTableCreateCompanionBuilder,
      $$TranslationsTableUpdateCompanionBuilder,
      (TranslationRow, $$TranslationsTableReferences),
      TranslationRow,
      PrefetchHooks Function({bool sourceId})
    >;
typedef $$UsagesTableCreateCompanionBuilder =
    UsagesCompanion Function({
      required String project,
      required String resource,
      required String stringKey,
      required int sourceId,
      required String contextKey,
      required bool active,
      required String updatedAt,
      Value<int> rowid,
    });
typedef $$UsagesTableUpdateCompanionBuilder =
    UsagesCompanion Function({
      Value<String> project,
      Value<String> resource,
      Value<String> stringKey,
      Value<int> sourceId,
      Value<String> contextKey,
      Value<bool> active,
      Value<String> updatedAt,
      Value<int> rowid,
    });

final class $$UsagesTableReferences
    extends BaseReferences<_$TmDatabase, $UsagesTable, UsageRow> {
  $$UsagesTableReferences(super.$_db, super.$_table, super.$_typedResult);

  static $SourceStringsTable _sourceIdTable(_$TmDatabase db) =>
      db.sourceStrings.createAlias('usages__source_id__source_strings__id');

  $$SourceStringsTableProcessedTableManager get sourceId {
    final $_column = $_itemColumn<int>('source_id')!;

    final manager = $$SourceStringsTableTableManager(
      $_db,
      $_db.sourceStrings,
    ).filter((f) => f.id.sqlEquals($_column));
    final item = $_typedResult.readTableOrNull(_sourceIdTable($_db));
    if (item == null) return manager;
    return ProcessedTableManager(
      manager.$state.copyWith(prefetchedData: [item]),
    );
  }
}

class $$UsagesTableFilterComposer extends Composer<_$TmDatabase, $UsagesTable> {
  $$UsagesTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<bool> get active => $composableBuilder(
    column: $table.active,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get updatedAt => $composableBuilder(
    column: $table.updatedAt,
    builder: (column) => ColumnFilters(column),
  );

  $$SourceStringsTableFilterComposer get sourceId {
    final $$SourceStringsTableFilterComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableFilterComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$UsagesTableOrderingComposer
    extends Composer<_$TmDatabase, $UsagesTable> {
  $$UsagesTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<bool> get active => $composableBuilder(
    column: $table.active,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get updatedAt => $composableBuilder(
    column: $table.updatedAt,
    builder: (column) => ColumnOrderings(column),
  );

  $$SourceStringsTableOrderingComposer get sourceId {
    final $$SourceStringsTableOrderingComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableOrderingComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$UsagesTableAnnotationComposer
    extends Composer<_$TmDatabase, $UsagesTable> {
  $$UsagesTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<String> get project =>
      $composableBuilder(column: $table.project, builder: (column) => column);

  GeneratedColumn<String> get resource =>
      $composableBuilder(column: $table.resource, builder: (column) => column);

  GeneratedColumn<String> get stringKey =>
      $composableBuilder(column: $table.stringKey, builder: (column) => column);

  GeneratedColumn<String> get contextKey => $composableBuilder(
    column: $table.contextKey,
    builder: (column) => column,
  );

  GeneratedColumn<bool> get active =>
      $composableBuilder(column: $table.active, builder: (column) => column);

  GeneratedColumn<String> get updatedAt =>
      $composableBuilder(column: $table.updatedAt, builder: (column) => column);

  $$SourceStringsTableAnnotationComposer get sourceId {
    final $$SourceStringsTableAnnotationComposer composer = $composerBuilder(
      composer: this,
      getCurrentColumn: (t) => t.sourceId,
      referencedTable: $db.sourceStrings,
      getReferencedColumn: (t) => t.id,
      builder:
          (
            joinBuilder, {
            $addJoinBuilderToRootComposer,
            $removeJoinBuilderFromRootComposer,
          }) => $$SourceStringsTableAnnotationComposer(
            $db: $db,
            $table: $db.sourceStrings,
            $addJoinBuilderToRootComposer: $addJoinBuilderToRootComposer,
            joinBuilder: joinBuilder,
            $removeJoinBuilderFromRootComposer:
                $removeJoinBuilderFromRootComposer,
          ),
    );
    return composer;
  }
}

class $$UsagesTableTableManager
    extends
        RootTableManager<
          _$TmDatabase,
          $UsagesTable,
          UsageRow,
          $$UsagesTableFilterComposer,
          $$UsagesTableOrderingComposer,
          $$UsagesTableAnnotationComposer,
          $$UsagesTableCreateCompanionBuilder,
          $$UsagesTableUpdateCompanionBuilder,
          (UsageRow, $$UsagesTableReferences),
          UsageRow,
          PrefetchHooks Function({bool sourceId})
        > {
  $$UsagesTableTableManager(_$TmDatabase db, $UsagesTable table)
    : super(
        TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$UsagesTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$UsagesTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$UsagesTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback:
              ({
                Value<String> project = const Value.absent(),
                Value<String> resource = const Value.absent(),
                Value<String> stringKey = const Value.absent(),
                Value<int> sourceId = const Value.absent(),
                Value<String> contextKey = const Value.absent(),
                Value<bool> active = const Value.absent(),
                Value<String> updatedAt = const Value.absent(),
                Value<int> rowid = const Value.absent(),
              }) => UsagesCompanion(
                project: project,
                resource: resource,
                stringKey: stringKey,
                sourceId: sourceId,
                contextKey: contextKey,
                active: active,
                updatedAt: updatedAt,
                rowid: rowid,
              ),
          createCompanionCallback:
              ({
                required String project,
                required String resource,
                required String stringKey,
                required int sourceId,
                required String contextKey,
                required bool active,
                required String updatedAt,
                Value<int> rowid = const Value.absent(),
              }) => UsagesCompanion.insert(
                project: project,
                resource: resource,
                stringKey: stringKey,
                sourceId: sourceId,
                contextKey: contextKey,
                active: active,
                updatedAt: updatedAt,
                rowid: rowid,
              ),
          withReferenceMapper: (p0) => p0
              .map(
                (e) => (
                  e.readTable<$UsagesTable, UsageRow>(table),
                  $$UsagesTableReferences(db, table, e),
                ),
              )
              .toList(),
          prefetchHooksCallback: ({sourceId = false}) {
            return PrefetchHooks(
              db: db,
              explicitlyWatchedTables: [],
              addJoins:
                  <
                    T extends TableManagerState<
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic,
                      dynamic
                    >
                  >(state) {
                    if (sourceId) {
                      state =
                          state.withJoin(
                                currentTable: table,
                                currentColumn: table.sourceId,
                                referencedTable: $$UsagesTableReferences
                                    ._sourceIdTable(db),
                                referencedColumn: $$UsagesTableReferences
                                    ._sourceIdTable(db)
                                    .id,
                              )
                              as T;
                    }

                    return state;
                  },
              getPrefetchedDataCallback: (items) async {
                return [];
              },
            );
          },
        ),
      );
}

typedef $$UsagesTableProcessedTableManager =
    ProcessedTableManager<
      _$TmDatabase,
      $UsagesTable,
      UsageRow,
      $$UsagesTableFilterComposer,
      $$UsagesTableOrderingComposer,
      $$UsagesTableAnnotationComposer,
      $$UsagesTableCreateCompanionBuilder,
      $$UsagesTableUpdateCompanionBuilder,
      (UsageRow, $$UsagesTableReferences),
      UsageRow,
      PrefetchHooks Function({bool sourceId})
    >;
typedef $$UsageValuesTableCreateCompanionBuilder =
    UsageValuesCompanion Function({
      required String project,
      required String resource,
      required String stringKey,
      required String locale,
      required String valueSha256,
      Value<int> rowid,
    });
typedef $$UsageValuesTableUpdateCompanionBuilder =
    UsageValuesCompanion Function({
      Value<String> project,
      Value<String> resource,
      Value<String> stringKey,
      Value<String> locale,
      Value<String> valueSha256,
      Value<int> rowid,
    });

class $$UsageValuesTableFilterComposer
    extends Composer<_$TmDatabase, $UsageValuesTable> {
  $$UsageValuesTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => ColumnFilters(column),
  );
}

class $$UsageValuesTableOrderingComposer
    extends Composer<_$TmDatabase, $UsageValuesTable> {
  $$UsageValuesTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => ColumnOrderings(column),
  );
}

class $$UsageValuesTableAnnotationComposer
    extends Composer<_$TmDatabase, $UsageValuesTable> {
  $$UsageValuesTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<String> get project =>
      $composableBuilder(column: $table.project, builder: (column) => column);

  GeneratedColumn<String> get resource =>
      $composableBuilder(column: $table.resource, builder: (column) => column);

  GeneratedColumn<String> get stringKey =>
      $composableBuilder(column: $table.stringKey, builder: (column) => column);

  GeneratedColumn<String> get locale =>
      $composableBuilder(column: $table.locale, builder: (column) => column);

  GeneratedColumn<String> get valueSha256 => $composableBuilder(
    column: $table.valueSha256,
    builder: (column) => column,
  );
}

class $$UsageValuesTableTableManager
    extends
        RootTableManager<
          _$TmDatabase,
          $UsageValuesTable,
          UsageValueRow,
          $$UsageValuesTableFilterComposer,
          $$UsageValuesTableOrderingComposer,
          $$UsageValuesTableAnnotationComposer,
          $$UsageValuesTableCreateCompanionBuilder,
          $$UsageValuesTableUpdateCompanionBuilder,
          (
            UsageValueRow,
            BaseReferences<_$TmDatabase, $UsageValuesTable, UsageValueRow>,
          ),
          UsageValueRow,
          PrefetchHooks Function()
        > {
  $$UsageValuesTableTableManager(_$TmDatabase db, $UsageValuesTable table)
    : super(
        TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$UsageValuesTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$UsageValuesTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$UsageValuesTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback:
              ({
                Value<String> project = const Value.absent(),
                Value<String> resource = const Value.absent(),
                Value<String> stringKey = const Value.absent(),
                Value<String> locale = const Value.absent(),
                Value<String> valueSha256 = const Value.absent(),
                Value<int> rowid = const Value.absent(),
              }) => UsageValuesCompanion(
                project: project,
                resource: resource,
                stringKey: stringKey,
                locale: locale,
                valueSha256: valueSha256,
                rowid: rowid,
              ),
          createCompanionCallback:
              ({
                required String project,
                required String resource,
                required String stringKey,
                required String locale,
                required String valueSha256,
                Value<int> rowid = const Value.absent(),
              }) => UsageValuesCompanion.insert(
                project: project,
                resource: resource,
                stringKey: stringKey,
                locale: locale,
                valueSha256: valueSha256,
                rowid: rowid,
              ),
          withReferenceMapper: (p0) => p0
              .map(
                (e) => (
                  e.readTable<$UsageValuesTable, UsageValueRow>(table),
                  BaseReferences<
                    _$TmDatabase,
                    $UsageValuesTable,
                    UsageValueRow
                  >(db, table, e),
                ),
              )
              .toList(),
          prefetchHooksCallback: null,
        ),
      );
}

typedef $$UsageValuesTableProcessedTableManager =
    ProcessedTableManager<
      _$TmDatabase,
      $UsageValuesTable,
      UsageValueRow,
      $$UsageValuesTableFilterComposer,
      $$UsageValuesTableOrderingComposer,
      $$UsageValuesTableAnnotationComposer,
      $$UsageValuesTableCreateCompanionBuilder,
      $$UsageValuesTableUpdateCompanionBuilder,
      (
        UsageValueRow,
        BaseReferences<_$TmDatabase, $UsageValuesTable, UsageValueRow>,
      ),
      UsageValueRow,
      PrefetchHooks Function()
    >;
typedef $$EventsTableCreateCompanionBuilder =
    EventsCompanion Function({
      Value<int> id,
      required String at,
      Value<int?> translationId,
      required String kind,
      required String actor,
      Value<String?> reason,
      Value<String?> levelFrom,
      Value<String?> levelTo,
      Value<String?> actorKind,
      Value<String?> project,
      Value<String?> resource,
      Value<String?> stringKey,
      Value<String?> locale,
      Value<String?> recordId,
      Value<String?> findingId,
      Value<String?> actionId,
      Value<String?> valueHashBefore,
      Value<String?> valueHashAfter,
      Value<String?> sourceHashBefore,
      Value<String?> sourceHashAfter,
      Value<String?> record,
    });
typedef $$EventsTableUpdateCompanionBuilder =
    EventsCompanion Function({
      Value<int> id,
      Value<String> at,
      Value<int?> translationId,
      Value<String> kind,
      Value<String> actor,
      Value<String?> reason,
      Value<String?> levelFrom,
      Value<String?> levelTo,
      Value<String?> actorKind,
      Value<String?> project,
      Value<String?> resource,
      Value<String?> stringKey,
      Value<String?> locale,
      Value<String?> recordId,
      Value<String?> findingId,
      Value<String?> actionId,
      Value<String?> valueHashBefore,
      Value<String?> valueHashAfter,
      Value<String?> sourceHashBefore,
      Value<String?> sourceHashAfter,
      Value<String?> record,
    });

class $$EventsTableFilterComposer extends Composer<_$TmDatabase, $EventsTable> {
  $$EventsTableFilterComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnFilters<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get at => $composableBuilder(
    column: $table.at,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<int> get translationId => $composableBuilder(
    column: $table.translationId,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get kind => $composableBuilder(
    column: $table.kind,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get actor => $composableBuilder(
    column: $table.actor,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get reason => $composableBuilder(
    column: $table.reason,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get levelFrom => $composableBuilder(
    column: $table.levelFrom,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get levelTo => $composableBuilder(
    column: $table.levelTo,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get actorKind => $composableBuilder(
    column: $table.actorKind,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get recordId => $composableBuilder(
    column: $table.recordId,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get findingId => $composableBuilder(
    column: $table.findingId,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get actionId => $composableBuilder(
    column: $table.actionId,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get valueHashBefore => $composableBuilder(
    column: $table.valueHashBefore,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get valueHashAfter => $composableBuilder(
    column: $table.valueHashAfter,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get sourceHashBefore => $composableBuilder(
    column: $table.sourceHashBefore,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get sourceHashAfter => $composableBuilder(
    column: $table.sourceHashAfter,
    builder: (column) => ColumnFilters(column),
  );

  ColumnFilters<String> get record => $composableBuilder(
    column: $table.record,
    builder: (column) => ColumnFilters(column),
  );
}

class $$EventsTableOrderingComposer
    extends Composer<_$TmDatabase, $EventsTable> {
  $$EventsTableOrderingComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  ColumnOrderings<int> get id => $composableBuilder(
    column: $table.id,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get at => $composableBuilder(
    column: $table.at,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<int> get translationId => $composableBuilder(
    column: $table.translationId,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get kind => $composableBuilder(
    column: $table.kind,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get actor => $composableBuilder(
    column: $table.actor,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get reason => $composableBuilder(
    column: $table.reason,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get levelFrom => $composableBuilder(
    column: $table.levelFrom,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get levelTo => $composableBuilder(
    column: $table.levelTo,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get actorKind => $composableBuilder(
    column: $table.actorKind,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get project => $composableBuilder(
    column: $table.project,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get resource => $composableBuilder(
    column: $table.resource,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get stringKey => $composableBuilder(
    column: $table.stringKey,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get locale => $composableBuilder(
    column: $table.locale,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get recordId => $composableBuilder(
    column: $table.recordId,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get findingId => $composableBuilder(
    column: $table.findingId,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get actionId => $composableBuilder(
    column: $table.actionId,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get valueHashBefore => $composableBuilder(
    column: $table.valueHashBefore,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get valueHashAfter => $composableBuilder(
    column: $table.valueHashAfter,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get sourceHashBefore => $composableBuilder(
    column: $table.sourceHashBefore,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get sourceHashAfter => $composableBuilder(
    column: $table.sourceHashAfter,
    builder: (column) => ColumnOrderings(column),
  );

  ColumnOrderings<String> get record => $composableBuilder(
    column: $table.record,
    builder: (column) => ColumnOrderings(column),
  );
}

class $$EventsTableAnnotationComposer
    extends Composer<_$TmDatabase, $EventsTable> {
  $$EventsTableAnnotationComposer({
    required super.$db,
    required super.$table,
    super.joinBuilder,
    super.$addJoinBuilderToRootComposer,
    super.$removeJoinBuilderFromRootComposer,
  });
  GeneratedColumn<int> get id =>
      $composableBuilder(column: $table.id, builder: (column) => column);

  GeneratedColumn<String> get at =>
      $composableBuilder(column: $table.at, builder: (column) => column);

  GeneratedColumn<int> get translationId => $composableBuilder(
    column: $table.translationId,
    builder: (column) => column,
  );

  GeneratedColumn<String> get kind =>
      $composableBuilder(column: $table.kind, builder: (column) => column);

  GeneratedColumn<String> get actor =>
      $composableBuilder(column: $table.actor, builder: (column) => column);

  GeneratedColumn<String> get reason =>
      $composableBuilder(column: $table.reason, builder: (column) => column);

  GeneratedColumn<String> get levelFrom =>
      $composableBuilder(column: $table.levelFrom, builder: (column) => column);

  GeneratedColumn<String> get levelTo =>
      $composableBuilder(column: $table.levelTo, builder: (column) => column);

  GeneratedColumn<String> get actorKind =>
      $composableBuilder(column: $table.actorKind, builder: (column) => column);

  GeneratedColumn<String> get project =>
      $composableBuilder(column: $table.project, builder: (column) => column);

  GeneratedColumn<String> get resource =>
      $composableBuilder(column: $table.resource, builder: (column) => column);

  GeneratedColumn<String> get stringKey =>
      $composableBuilder(column: $table.stringKey, builder: (column) => column);

  GeneratedColumn<String> get locale =>
      $composableBuilder(column: $table.locale, builder: (column) => column);

  GeneratedColumn<String> get recordId =>
      $composableBuilder(column: $table.recordId, builder: (column) => column);

  GeneratedColumn<String> get findingId =>
      $composableBuilder(column: $table.findingId, builder: (column) => column);

  GeneratedColumn<String> get actionId =>
      $composableBuilder(column: $table.actionId, builder: (column) => column);

  GeneratedColumn<String> get valueHashBefore => $composableBuilder(
    column: $table.valueHashBefore,
    builder: (column) => column,
  );

  GeneratedColumn<String> get valueHashAfter => $composableBuilder(
    column: $table.valueHashAfter,
    builder: (column) => column,
  );

  GeneratedColumn<String> get sourceHashBefore => $composableBuilder(
    column: $table.sourceHashBefore,
    builder: (column) => column,
  );

  GeneratedColumn<String> get sourceHashAfter => $composableBuilder(
    column: $table.sourceHashAfter,
    builder: (column) => column,
  );

  GeneratedColumn<String> get record =>
      $composableBuilder(column: $table.record, builder: (column) => column);
}

class $$EventsTableTableManager
    extends
        RootTableManager<
          _$TmDatabase,
          $EventsTable,
          EventRow,
          $$EventsTableFilterComposer,
          $$EventsTableOrderingComposer,
          $$EventsTableAnnotationComposer,
          $$EventsTableCreateCompanionBuilder,
          $$EventsTableUpdateCompanionBuilder,
          (EventRow, BaseReferences<_$TmDatabase, $EventsTable, EventRow>),
          EventRow,
          PrefetchHooks Function()
        > {
  $$EventsTableTableManager(_$TmDatabase db, $EventsTable table)
    : super(
        TableManagerState(
          db: db,
          table: table,
          createFilteringComposer: () =>
              $$EventsTableFilterComposer($db: db, $table: table),
          createOrderingComposer: () =>
              $$EventsTableOrderingComposer($db: db, $table: table),
          createComputedFieldComposer: () =>
              $$EventsTableAnnotationComposer($db: db, $table: table),
          updateCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                Value<String> at = const Value.absent(),
                Value<int?> translationId = const Value.absent(),
                Value<String> kind = const Value.absent(),
                Value<String> actor = const Value.absent(),
                Value<String?> reason = const Value.absent(),
                Value<String?> levelFrom = const Value.absent(),
                Value<String?> levelTo = const Value.absent(),
                Value<String?> actorKind = const Value.absent(),
                Value<String?> project = const Value.absent(),
                Value<String?> resource = const Value.absent(),
                Value<String?> stringKey = const Value.absent(),
                Value<String?> locale = const Value.absent(),
                Value<String?> recordId = const Value.absent(),
                Value<String?> findingId = const Value.absent(),
                Value<String?> actionId = const Value.absent(),
                Value<String?> valueHashBefore = const Value.absent(),
                Value<String?> valueHashAfter = const Value.absent(),
                Value<String?> sourceHashBefore = const Value.absent(),
                Value<String?> sourceHashAfter = const Value.absent(),
                Value<String?> record = const Value.absent(),
              }) => EventsCompanion(
                id: id,
                at: at,
                translationId: translationId,
                kind: kind,
                actor: actor,
                reason: reason,
                levelFrom: levelFrom,
                levelTo: levelTo,
                actorKind: actorKind,
                project: project,
                resource: resource,
                stringKey: stringKey,
                locale: locale,
                recordId: recordId,
                findingId: findingId,
                actionId: actionId,
                valueHashBefore: valueHashBefore,
                valueHashAfter: valueHashAfter,
                sourceHashBefore: sourceHashBefore,
                sourceHashAfter: sourceHashAfter,
                record: record,
              ),
          createCompanionCallback:
              ({
                Value<int> id = const Value.absent(),
                required String at,
                Value<int?> translationId = const Value.absent(),
                required String kind,
                required String actor,
                Value<String?> reason = const Value.absent(),
                Value<String?> levelFrom = const Value.absent(),
                Value<String?> levelTo = const Value.absent(),
                Value<String?> actorKind = const Value.absent(),
                Value<String?> project = const Value.absent(),
                Value<String?> resource = const Value.absent(),
                Value<String?> stringKey = const Value.absent(),
                Value<String?> locale = const Value.absent(),
                Value<String?> recordId = const Value.absent(),
                Value<String?> findingId = const Value.absent(),
                Value<String?> actionId = const Value.absent(),
                Value<String?> valueHashBefore = const Value.absent(),
                Value<String?> valueHashAfter = const Value.absent(),
                Value<String?> sourceHashBefore = const Value.absent(),
                Value<String?> sourceHashAfter = const Value.absent(),
                Value<String?> record = const Value.absent(),
              }) => EventsCompanion.insert(
                id: id,
                at: at,
                translationId: translationId,
                kind: kind,
                actor: actor,
                reason: reason,
                levelFrom: levelFrom,
                levelTo: levelTo,
                actorKind: actorKind,
                project: project,
                resource: resource,
                stringKey: stringKey,
                locale: locale,
                recordId: recordId,
                findingId: findingId,
                actionId: actionId,
                valueHashBefore: valueHashBefore,
                valueHashAfter: valueHashAfter,
                sourceHashBefore: sourceHashBefore,
                sourceHashAfter: sourceHashAfter,
                record: record,
              ),
          withReferenceMapper: (p0) => p0
              .map(
                (e) => (
                  e.readTable<$EventsTable, EventRow>(table),
                  BaseReferences<_$TmDatabase, $EventsTable, EventRow>(
                    db,
                    table,
                    e,
                  ),
                ),
              )
              .toList(),
          prefetchHooksCallback: null,
        ),
      );
}

typedef $$EventsTableProcessedTableManager =
    ProcessedTableManager<
      _$TmDatabase,
      $EventsTable,
      EventRow,
      $$EventsTableFilterComposer,
      $$EventsTableOrderingComposer,
      $$EventsTableAnnotationComposer,
      $$EventsTableCreateCompanionBuilder,
      $$EventsTableUpdateCompanionBuilder,
      (EventRow, BaseReferences<_$TmDatabase, $EventsTable, EventRow>),
      EventRow,
      PrefetchHooks Function()
    >;

class $TmDatabaseManager {
  final _$TmDatabase _db;
  $TmDatabaseManager(this._db);
  $$SourceStringsTableTableManager get sourceStrings =>
      $$SourceStringsTableTableManager(_db, _db.sourceStrings);
  $$TranslationsTableTableManager get translations =>
      $$TranslationsTableTableManager(_db, _db.translations);
  $$UsagesTableTableManager get usages =>
      $$UsagesTableTableManager(_db, _db.usages);
  $$UsageValuesTableTableManager get usageValues =>
      $$UsageValuesTableTableManager(_db, _db.usageValues);
  $$EventsTableTableManager get events =>
      $$EventsTableTableManager(_db, _db.events);
}
