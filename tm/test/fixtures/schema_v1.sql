-- Synthetic schema-1 translation memory (WS12 task 2): the tables exactly as
-- schema version 1 created them, plus a few rows. The migration test loads it
-- into a temporary file and opens it with the current service.
-- No real project content: every string here is made up.
CREATE TABLE "source_strings" ("id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "source_sha256" TEXT NOT NULL UNIQUE, "source_text" TEXT NOT NULL, "created_at" TEXT NOT NULL);
CREATE TABLE "translations" ("id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "source_id" INTEGER NOT NULL REFERENCES source_strings (id), "context_key" TEXT NOT NULL, "locale" TEXT NOT NULL, "value" TEXT NOT NULL, "value_sha256" TEXT NOT NULL, "status" TEXT NOT NULL, "project" TEXT NOT NULL, "engine" TEXT NULL, "model" TEXT NULL, "model_digest" TEXT NULL, "prompt_version" TEXT NULL, "placeholder_mode" TEXT NULL, "validator_version" TEXT NOT NULL, "is_current" INTEGER NOT NULL CHECK ("is_current" IN (0, 1)), "superseded_by" INTEGER NULL, "bad_reason" TEXT NULL, "created_at" TEXT NOT NULL);
CREATE TABLE "usages" ("project" TEXT NOT NULL, "resource" TEXT NOT NULL, "string_key" TEXT NOT NULL, "source_id" INTEGER NOT NULL REFERENCES source_strings (id), "context_key" TEXT NOT NULL, "active" INTEGER NOT NULL CHECK ("active" IN (0, 1)), "updated_at" TEXT NOT NULL, PRIMARY KEY ("project", "resource", "string_key"));
CREATE TABLE "usage_values" ("project" TEXT NOT NULL, "resource" TEXT NOT NULL, "string_key" TEXT NOT NULL, "locale" TEXT NOT NULL, "value_sha256" TEXT NOT NULL, PRIMARY KEY ("project", "resource", "string_key", "locale"));
CREATE TABLE "events" ("id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "at" TEXT NOT NULL, "translation_id" INTEGER NULL, "kind" TEXT NOT NULL, "actor" TEXT NOT NULL, "reason" TEXT NULL);
CREATE INDEX translations_lookup ON translations (source_id, context_key, locale);
INSERT INTO source_strings VALUES (1, 'sha256:19766ed6ccb2f4a32778eed80d1928d2c87a18d7c275ccb163ec6709d3eb2e27', 'Cancel', '2026-12-01T10:00:00Z');
INSERT INTO source_strings VALUES (2, 'sha256:529aacfdfd2b17bf9fe56ebad9a24339a2d1151327dd420c52c5f163aeb9acc6', '{count} selected', '2026-12-01T10:00:00Z');
INSERT INTO translations VALUES (1, 1, 'default', 'de', 'Stornieren', 'sha256:81a5f66b729680fe1ace31e8473fa64b9198cf5cb730edfa9cdf730cc8789c31', 'bad', 'demo_app', 'ollama', 'demo-model', NULL, 'p1', NULL, '1', 0, NULL, 'wrong meaning', '2026-12-01T10:00:00Z');
INSERT INTO translations VALUES (2, 1, 'default', 'de', 'Abbrechen', 'sha256:f7ff1178af202f6ffb67b9572c3fcf88059d030657e6e07447123f4e48c78e50', 'reviewed', 'demo_app', NULL, NULL, NULL, NULL, NULL, '1', 1, NULL, NULL, '2026-12-01T10:01:00Z');
INSERT INTO translations VALUES (3, 1, 'default', 'fr', 'Annuler', 'sha256:46ad3916f6a0979841df9c4ba6f5310d34434d95024912df97b2eba644d0a60d', 'validated', 'demo_app', 'ollama', 'demo-model', NULL, 'p1', 'masked', '1', 1, NULL, NULL, '2026-12-01T10:02:00Z');
INSERT INTO translations VALUES (4, 2, 'default', 'de', '{count} gewählt', 'sha256:42d96abbfed12949942fe3d6ddcf8dd030daf62f769cb34a1e3aee4e884571df', 'machine', 'demo_app', 'ollama', 'demo-model', NULL, 'p1', 'masked', '1', 0, 5, NULL, '2026-12-01T10:03:00Z');
INSERT INTO translations VALUES (5, 2, 'default', 'de', '{count} ausgewählt', 'sha256:f28f330203b02fb2ae5ecba31956cbe41f4cfded20d2c3797e629cd314920fd3', 'validated', 'demo_app', 'ollama', 'demo-model', NULL, 'p1', 'masked', '1', 1, NULL, NULL, '2026-12-01T10:04:00Z');
INSERT INTO usages VALUES ('demo_app', 'lib/l10n/app_en.arb', 'cancel', 1, 'default', 1, '2026-12-01T10:02:00Z');
INSERT INTO usages VALUES ('demo_app', 'lib/l10n/app_en.arb', 'selectedCount', 2, 'default', 1, '2026-12-01T10:04:00Z');
INSERT INTO usage_values VALUES ('demo_app', 'lib/l10n/app_en.arb', 'cancel', 'de', 'sha256:f7ff1178af202f6ffb67b9572c3fcf88059d030657e6e07447123f4e48c78e50');
INSERT INTO usage_values VALUES ('demo_app', 'lib/l10n/app_en.arb', 'cancel', 'fr', 'sha256:46ad3916f6a0979841df9c4ba6f5310d34434d95024912df97b2eba644d0a60d');
INSERT INTO usage_values VALUES ('demo_app', 'lib/l10n/app_en.arb', 'selectedCount', 'de', 'sha256:f28f330203b02fb2ae5ecba31956cbe41f4cfded20d2c3797e629cd314920fd3');
INSERT INTO events VALUES (1, '2026-12-01T10:00:00Z', 1, 'create', 'pipeline', NULL);
INSERT INTO events VALUES (2, '2026-12-01T10:00:30Z', 1, 'mark_bad', 'reviewer', 'wrong meaning');
INSERT INTO events VALUES (3, '2026-12-01T10:01:00Z', 2, 'create', 'reviewer', NULL);
INSERT INTO events VALUES (4, '2026-12-01T10:02:00Z', 3, 'create', 'pipeline', NULL);
INSERT INTO events VALUES (5, '2026-12-01T10:03:00Z', 4, 'create', 'pipeline', NULL);
INSERT INTO events VALUES (6, '2026-12-01T10:04:00Z', 5, 'supersede', 'pipeline', NULL);
PRAGMA user_version = 1;
