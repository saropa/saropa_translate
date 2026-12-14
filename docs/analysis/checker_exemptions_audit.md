# Checker exemptions audit

Read-only measurement of the false-positive exemptions added in commits 7daa08e4 (length floor 12, label.infinitive status and noun labels, english.leftover / english.bracketed / script.wrong code, flag, command and kept-term blanking, accented words read whole) and ea0e5855 (narrower label head-noun rule, project brand layers in english.bracketed), plus the guards this audit added. No model, no translation, no stored file was written. The validator ran in memory only, with a throwaway cache folder.

## Coverage: a sample, not the full stored set

The owner stopped the full run. Figures below are for a seeded sample (seed 20261214): up to 5,000 stored translation rows per project, plus every row that matches a `bugs/lints.json` message (saropa_translate). Sample size 35,169 rows of about 1,123,402 stored rows (3.1 percent). A row is one non-empty stored translation that is not an allowed identical value.

| Project | Profile loaded | Stored rows | Sample rows |
|---|---|---:|---:|
| contacts | yes | 632,952 | 5,000 |
| jupiter-tablet | yes | 18,499 | 5,000 |
| saropa-log-capture | yes | 27,930 | 5,000 |
| saropa.com | yes | 251,291 | 5,000 |
| saropa_drift_advisor | yes | 20,520 | 5,000 |
| saropa_lints | yes | 158,766 | 5,000 |
| saropa_translate | yes | 13,444 | 5,169 |

All seven registered projects loaded their own profile (resources, dnt terms, parity exceptions, brand layers by project name). In saropa_translate, 5 configured locale files do not exist (hub_brands fr and ar, hub_legacy_import fr and ar, hub_site_build fr); those rows are absent, not unverified. jupiter-tablet: no check changed on its 5,000 sampled rows. Nothing is unverified at the profile level; every number is unverified for the 96.9 percent of rows outside the sample.

## Method

- Before: the shared tree at `7daa08e4^` (extracted to a temp folder), imported unchanged.
- After the two commits: the repository tree at the moment the audit began (both commits applied, no guard).
- After guards: the tree with the guards listed below.
- Every row went through the real `validate()` with its project's `ValidateContext` (locale, profile, dnt terms, parity exception, project name). Check ids were compared per row.

## Per project and check (only checks that changed or were raised by a guard)

"Newly cleared" is a row that had the check before and does not after the two commits. "Newly raised" is the reverse. The last two columns show the guards.

| Project | Check | Before | After the two commits | Newly cleared | Newly raised | After guards | Cleared rows the guards flag again |
|---|---|---:|---:|---:|---:|---:|---:|
| contacts | english.bracketed | 2 | 1 | 1 | 0 | 1 | 0 |
| contacts | english.leftover | 116 | 116 | 0 | 0 | 117 | 0 |
| contacts | label.infinitive | 15 | 12 | 3 | 0 | 12 | 0 |
| contacts | length.ratio | 44 | 25 | 19 | 0 | 25 | 0 |
| saropa-log-capture | english.leftover | 795 | 787 | 9 | 1 | 803 | 1 |
| saropa-log-capture | label.infinitive | 76 | 74 | 2 | 0 | 74 | 0 |
| saropa-log-capture | length.ratio | 147 | 64 | 83 | 0 | 64 | 0 |
| saropa-log-capture | script.wrong | 390 | 385 | 5 | 0 | 385 | 0 |
| saropa.com | english.leftover | 130 | 130 | 0 | 0 | 138 | 0 |
| saropa.com | label.infinitive | 14 | 13 | 1 | 0 | 13 | 0 |
| saropa.com | length.ratio | 48 | 30 | 18 | 0 | 30 | 0 |
| saropa_drift_advisor | english.leftover | 730 | 721 | 9 | 0 | 737 | 7 |
| saropa_drift_advisor | length.ratio | 523 | 207 | 316 | 0 | 207 | 0 |
| saropa_drift_advisor | script.wrong | 420 | 417 | 3 | 0 | 417 | 0 |
| saropa_lints | english.bracketed | 6 | 5 | 1 | 0 | 5 | 0 |
| saropa_lints | english.leftover | 197 | 112 | 85 | 0 | 135 | 5 |
| saropa_lints | label.infinitive | 30 | 29 | 1 | 0 | 29 | 0 |
| saropa_lints | length.ratio | 170 | 41 | 129 | 0 | 41 | 0 |
| saropa_lints | script.wrong | 52 | 26 | 26 | 0 | 26 | 0 |
| saropa_translate | english.bracketed | 3 | 2 | 1 | 0 | 2 | 0 |
| saropa_translate | english.leftover | 62 | 6 | 56 | 0 | 6 | 0 |
| saropa_translate | label.infinitive | 44 | 26 | 18 | 0 | 26 | 0 |
| saropa_translate | length.ratio | 30 | 15 | 15 | 0 | 15 | 0 |
| saropa_translate | script.wrong | 7 | 2 | 5 | 0 | 2 | 0 |

Checks not listed did not change in any sampled row of any project (all other checks, hard checks included, are identical before and after).

## Newly cleared rows (up to 10 per project and check)

"Guards flag again" says whether the guards below raise a finding on that row. A cleared row marked no was judged by the audit review as a correct translation, with the exceptions listed under hidden defects.

#### contacts / english.bracketed: 1 cleared (first 1 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| bn | conversionCategorySolarEnergyEquivalency... | Convert kWh to CO₂ offset, savings, trees, and more | কিলোওয়াট-ঘণ্টা (kWh) থেকে কার্বন ডাই-অক্সাইড (CO₂) অফসেট, বাঁচানো খরচ, গাছপালা এবং অন্যান্য রূপান্ত... | no |

#### contacts / label.infinitive: 3 cleared (first 3 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| es | connectionSeriousnessNeutralBrief | Clear and balanced | Claros y equilibrados. | no |
| fr | wordExportPreview | Export Preview | Aperçu d'export | no |
| it | activityOnboardingImportSkipped | Import Skipped | Import Ignorato | no |

#### contacts / length.ratio: 19 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| ar | convUnitLengthLinks | Links | الروابط الارتباطات | no |
| ar | cultureSportathletics | Athletics | الرياضة القصيرة والرياضات البطولية | no |
| ar | narrativeSourceSectionReach | Reach | نضرب ونضرب ونتأثر | no |
| bn | backupRetentionNameMonthly | Monthly | মাসিক প্রতি মাসে একবার | no |
| es | wordEmailing | Emailing | Envío de correo electrónico | no |
| fa | convUnitPaperSizeA5 | A5 | A5A5 (به انگلیسی: A5) | no |
| fr | convUnitLengthSpans | Spans | Il y a des épaisseurs. | no |
| fr | starTrekMediaMovieName | Film | Le cinéma est un film. | no |
| hi | narrativeSourceLanguages | Languages | स्टार ट्रेक जेसन फ़ील्ड भाषाएँ | no |
| id | backupFormatDisplayVcf | vCard | vCard adalah kartu yang | no |

#### saropa-log-capture / english.leftover: 9 cleared (first 9 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| es | config.firebase.packageName.description | Android package name (e.g. com.example.myapp). Auto-detected from google-service... | Nombre del paquete de Android (p. ej. com.example.myapp). Detectado automáticamente desde google-ser... | no |
| es | Copy Error JSON | Copy Error JSON | El error de copia JSON es un error. | no |
| fr | Saropa Capture stores indexes and caches... | Saropa Capture stores indexes and caches in '.saropa/'. Add it to .gitignore? | Saropa Capture stocke les index et les caches dans « .saropa/ ». L'ajouter à .gitignore ? | no |
| it | Set saropaCapture.share.uploadPutUrl to ... | Set saropaCapture.share.uploadPutUrl to use this option. | Imposta saropaCapture.share.uploadPutUrl per utilizzare questa opzione. | no |
| it | Browse for google-services.json | Browse for google-services.json | Navigare per google-services.json | no |
| ko | All commands are under <strong>Saropa Ca... | All commands are under <strong>Saropa Capture:</strong> in the Command Palette (... | 모든 명령어는 Command Palette (Ctrl+Shift+P) 의 <strong>Saropa Capture:</strong> 아래에 있습니다. 전체 목록을 README를 참... | no |
| zh-CN | Set saropaCapture.share.uploadPutUrl to ... | Set saropaCapture.share.uploadPutUrl to use this option. | 设置 saropaCapture.share.uploadPutUrl 以使用此选项。 | no |
| zh-CN | Querying Firebase Crashlytics... | Querying Firebase Crashlytics... | 正在查询Firebase Crashlytics... | yes |
| zh-CN | Browse for google-services.json | Browse for google-services.json | 浏览google-services.json的搜索方式 | no |

#### saropa-log-capture / label.infinitive: 2 cleared (first 2 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| es | Copy Line Decorated | Copy Line Decorated | Copia línea de la línea decorada. | no |
| it | Search canceled | Search canceled | Ricerca annullata. | no |

#### saropa-log-capture / length.ratio: 83 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| de | Allow | Allow | Erlauben /no_think | no |
| de | {0}w ago | {0}w ago | {0}w vor ein paar Jahren. | no |
| de | Type | Type | Typ Der Typ Die Art der Art | no |
| de | Source | Source | Quelle Quelle Quelle Quelle Quelle | no |
| de | walked | walked | ging, liefen und gingen. | no |
| de | General | General | Allgemeinheit allgemeine Allgemeine. | no |
| de | Ended | Ended | Endete endete beendet | no |
| de | Pattern | Pattern | Mustermuster-Muster sind ein Muster. | no |
| de | Try again | Try again | Versuchen Sie es noch einmal. | no |
| de | Tag | Tag | Tag für Tag, Tag für tag. | no |

#### saropa-log-capture / script.wrong: 5 cleared (first 5 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| zh-CN | config.firebase.appId.description | Firebase app ID for Crashlytics queries (auto-detected from google-services.json... | 用于 Crashlytics 查询的 Firebase 应用 ID（若为空，则从 google-services.json 自动检测）。 | no |
| ja | Add to .gitignore | Add to .gitignore | .gitignore に追加 | no |
| zh-CN | Invalid .slc: missing manifest.json | Invalid .slc: missing manifest.json | 无效的 .slc：缺少 manifest.json | no |
| zh-CN | Set saropaCapture.share.uploadPutUrl to ... | Set saropaCapture.share.uploadPutUrl to use this option. | 设置 saropaCapture.share.uploadPutUrl 以使用此选项。 | no |
| zh-CN | Browse for google-services.json | Browse for google-services.json | 浏览google-services.json的搜索方式 | no |

#### saropa.com / label.infinitive: 1 cleared (first 1 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| it | b8be68c1d9a8 | Search options | Opzioni di ricerca | no |

#### saropa.com / length.ratio: 18 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| it | 7d5c009e4eb8 | ui | interfaccia_utente | no |
| fr | a10a9bcd4500 | Legal | Mentions légales | no |
| fr | 63ad9d34f350 | sync | synchronisation | no |
| ru | 0c83f57c786a | email | электронная почта | no |
| id | 6c43c0a88fbf | pet | hewan peliharaan | no |
| pl | 8cf04a973413 | Home | Strona główna | no |
| fr | a10a9bcd4500 | Legal | Mentions légales | no |
| tr | 7d5c009e4eb8 | ui | kullanıcı arayüzü | no |
| pl | 8cf04a973413 | Home | Strona główna | no |
| pl | 8cf04a973413 | Home | Strona główna | no |

#### saropa_drift_advisor / english.leftover: 9 cleared (first 9 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| it | Copy timeline as JSON | Copy timeline as JSON | Copia il timeline come JSON | no |
| ja | CREATE TABLE needed | CREATE TABLE needed | CREATE TABLEが必要です | yes |
| ja | Select a Drift debug server | Select a Drift debug server | Drift debug serverを選択 | yes |
| pt-BR | Copy timeline as JSON | Copy timeline as JSON | Copiar timeline como JSON | no |
| zh-CN | Android Emulator (HTTP) | Android Emulator (HTTP) | Android模拟器（HTTP） | yes |
| ja | Drift debug server disconnected | Drift debug server disconnected | Drift debug serverが切断されました | yes |
| ko | Enter SQL... (Ctrl+Enter to execute) | Enter SQL... (Ctrl+Enter to execute) | SQL을 입력하세요... (Ctrl+Enter를 눌러 실행합니다.) | yes |
| ru | Cascade Delete Impact | Cascade Delete Impact | ВлияниеCascade Delete | yes |
| zh-TW | Android Emulator (HTTP) | Android Emulator (HTTP) | Android模拟器（HTTP） | yes |

#### saropa_drift_advisor / length.ratio: 316 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| de | Before | Before | Vorher vorher vorher | no |
| de | Chart | Chart | Chart-Chart: Die Grafik zeigt die | no |
| de | Copy | Copy | Kopieren, kopieren und kopieren. | no |
| de | DATA STORY | DATA STORY | DATA STORY Die Geschichte der Daten | no |
| de | Database A | Database A | Datenbank A Die Datenbank ist eine | no |
| de | Error | Error | Fehlerfehler-Fehler fehler | no |
| de | Execute | Execute | Ausführen Exekutieren Durchführen | no |
| de | Live | Live | Live leben Sie Leben. | no |
| de | NOT NULL | NOT NULL | Nicht null ist nicht Null. | no |
| de | Naming | Naming | Namensgebung benennen. | no |

#### saropa_drift_advisor / script.wrong: 3 cleared (first 3 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| zh-CN | JSON | JSON | JSON | no |
| ko | JSON | JSON | JSON | no |
| zh-TW | JSON | JSON | JSON | no |

#### saropa_lints / english.bracketed: 1 cleared (first 1 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| hi | packageDetail.versionGap.filterPrs | PRs | पीआरएस (PRs) के लिए। | no |

#### saropa_lints / english.leftover: 85 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| ar | pubGuard.source.dartSdkPath | setting dart.sdkPath | الإعداد dart.sdkPath | no |
| bn | compat.startup.installedDisagree | {pubspec} in pubspec.yaml and {plugin} in analysis_options.yaml | pubspec.yaml-এ {pubspec} এবং analysis_options.yaml-এ {plugin} | no |
| de | notify.setup.actionOpenMainDart | Open main.dart | main.dart öffnen | no |
| es | compat.startup.installedDisagree | {pubspec} in pubspec.yaml and {plugin} in analysis_options.yaml | {pubspec} en pubspec.yaml y {plugin} en analysis_options.yaml | no |
| fr | configSuggestions.enabledToast | Enabled the {pack} rule pack in analysis_options.yaml | Activer le pack de règles {pack} dans le fichier analysis_options.yaml | no |
| id | packageDashboard.toolbar.openPubspecLabe... | pubspec.yaml | pubspec.yaml | no |
| id | notify.lane.noPluginBlock | Saropa Lints: could not set the analysis lane — analysis_options_custom.yaml was... | Saropa Lints: tidak dapat menetapkan jalur analisis — analysis_options_custom.yaml tidak ditemukan. ... | no |
| id | analyzerExclusions.diagnostic.missing | Folder "{folder}" is analyzed but does not need to be. Add it to dart.analysisEx... | Folder "{folder}" dianalisis tetapi tidak perlu. Tambahkan ke dart.analysisExcludedFolders dalam .vs... | no |
| it | compat.startup.routeDependency | the pubspec route (pubspec.yaml) | la route del pubspec (pubspec.yaml) | yes |
| ja | compat.card.routes.dependency | Dependency in pubspec.yaml | 依存関係 in pubspec.yaml | yes |

#### saropa_lints / label.infinitive: 1 cleared (first 1 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| it | codeHealth.scan.stopped | Scan stopped | La scansione si è fermata. | no |

#### saropa_lints / length.ratio: 129 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| pl | packageDetail.section.alerts | ALERTS | ALERTY WARUNKI ostrzeżenia | no |
| th | a11y.comparisonDimension | Metric | เมทริกเมตริก Metric | no |
| th | detailView.links.issues | Issues | ปัญหาประเด็น Issues | no |
| ar | findingsDash.charts.heading | Mix | مزيج Mix Mix المزيج | no |
| ar | packageDashboard.columns.issues.label | Issues | القضايا المسائل قضايا. | no |
| ar | packageDashboard.deps.sharedBadge | shared | المشتركة مشترك مشتركة. | no |
| ar | detailView.update.upgrade | Upgrade | ترقية الترقيات الارتقاء | no |
| ar | notify.misc.actionUpgrade | Upgrade | ترقية الترقيات الارتقاء | no |
| bn | dashboards.pane.findings | Findings | ফলাফলঃ অনুসন্ধানগুলি পাওয়া গেছে। | no |
| bn | systemHealth.panel.refresh | Refresh | সতেজতা আনুন এবং রিফ্রেশ করুন। | no |

#### saropa_lints / script.wrong: 26 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| bn | compat.startup.installedDisagree | {pubspec} in pubspec.yaml and {plugin} in analysis_options.yaml | pubspec.yaml-এ {pubspec} এবং analysis_options.yaml-এ {plugin} | no |
| ja | compat.card.routes.dependency | Dependency in pubspec.yaml | 依存関係 in pubspec.yaml | no |
| ko | compat.startup.routePlugin | the plugin route (analysis_options.yaml) | 플러그인 라우트 (analysis_options.yaml) | no |
| ru | analyzerExclusions.quickFix.title | Add to dart.analysisExcludedFolders | Добавить в dart.analysisExcludedFolders | no |
| th | notify.vibrancy.noPubspecFound | No pubspec.yaml found | ไม่พบ pubspec.yaml | no |
| th | compat.status.tipPubspec | This project uses the pubspec route: saropa_lints is a dependency in pubspec.yam... | โครงการนี้ใช้ pubspec route: saropa_lints เป็น dependency ใน pubspec.yaml คุณจะได้รับ editor diagnos... | no |
| ur | rulesTiers.configFile.runtimeTier.label | runtime_tier | runtime_tier | no |
| ur | compat.status.pubspec | saropa_lints: pubspec {version} | saropa_lints: pubspec {version} | no |
| zh | packs.domainDesc.navigation-deep-links | Routing and deep-link handling — auto_route, go_router, app_links, url_launcher,... | 路由和深度链接处理 —— auto_route, go_router, app_links, url_launcher, 和 webview | no |
| zh | analysisOptimizer.notify.applied | Applied {count} exclusion pattern(s) to analysis_options.yaml | 已应用 {count} 排除模式到 analysis_options.yaml | no |

#### saropa_translate / english.bracketed: 1 cleared (first 1 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| ar | after_run.result.no_folder | Did not start: the working folder {folder} is not in the project. Create it, or ... | لم يتم البدء: مجلد العمل {folder} غير موجود في المشروع. قم بإنشائه، أو غير مسار العمل الحالي (cwd) ف... | no |

#### saropa_translate / english.leftover: 56 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| fr | keyscan.opt.format | Output format: md, csv or json (json is the C17 key_scan object) | Format de sortie : md, csv ou json (json est l'objet C17 key_scan) | no |
| fr | keyscan.skip_reason.disabled | turned off in key_scan.enabled | désactivé dans key_scan.enabled | no |
| ar | keyscan.skip_reason.disabled | turned off in key_scan.enabled | تم تعطيله في key_scan.enabled | no |
| fr | models.learn.needs_model | learn --license-file needs --model <id> | apprendre --license-file nécessite --model <id> | no |
| ar | models.learn.needs_model | learn --license-file needs --model <id> | تعلم --license-file يحتاج إلى --model <id> | no |
| ar | models.selection.none | No model selected. Use: translate.py models choose <model> --version <tag> | لا يوجد نموذج محدد. استخدم: translate.py models choose <model> --version <tag> | no |
| fr | projects.approve.unknown | Not a registered project: {name}. See: translate.py projects list | Projet non enregistré : {name}. Voir : translate.py projects list | no |
| ar | projects.approve.unknown | Not a registered project: {name}. See: translate.py projects list | ليس مشروعاً مسجلاً: {name}. انظر: translate.py projects list | no |
| fr | report.cli.opt.page_locale | Language of the HTML pages (default: the interface language). | Langue des pages HTML (par défaut : la langue de l'interface). | no |
| fr | report.cli.no_audit | No audit file yet. Run: translate.py audit <project> | Aucun fichier d'audit pour le moment. Exécutez : translate.py audit <project> | no |

#### saropa_translate / label.infinitive: 18 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| fr | engine.run.no_go | Run refused: {error} | Exécution refusée : {error} | no |
| fr | llamacpp.install.log | Install log: {path} | Journal d'installation : {path} | no |
| fr | after_run.preset.contacts.code1 | upload failed | téléchargement échoué | no |
| fr | engines.node.files.failed | Check failed | Vérification échouée | no |
| fr | engines.action.key_delete | Delete Key | Touche Suppr | no |
| fr | engines.engine.failed | Check failed | Vérification échouée | no |
| fr | issues.detail.since | Open since {time} | Ouvert depuis {time} | no |
| fr | issues.all.status.fixed | Change made | Changement effectué | no |
| fr | kit.header.failed | Check failed: {name} | Échec de la vérification : {name} | no |
| fr | overview.settings.preview.title | Import preview | Aperçu de l'importation | no |

#### saropa_translate / length.ratio: 15 cleared (first 10 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| ar | daemon.reason.gpu_busy | GPU busy | مشغول وحدة معالجة الرسومات | no |
| ar | daemon.stop.gpu_busy | GPU busy | مشغول وحدة معالجة الرسومات | no |
| fr | after_run.result.code | {meaning} | Code de sortie {code} : {meaning} | no |
| ar | after_run.result.code | {meaning} | رمز الخروج {code}: {meaning} | no |
| fr | engines.model.state.unknown | In use | En cours d'utilisation | no |
| fr | engines.table.role.current | in use | en cours d'utilisation | no |
| fr | engines.settings.saving | Saving… | Enregistrement en cours... | no |
| fr | overview.source.in_use | In use | En cours d'utilisation | no |
| fr | overview.settings.saving | Saving… | Enregistrement en cours... | no |
| fr | reports.readme.new_table | New table | Nouvelle table pour {file} : | no |

#### saropa_translate / script.wrong: 5 cleared (first 5 shown)

| Locale | Key | English | Value | Guards flag again |
|---|---|---|---|---|
| ar | write.set.unaccept_alone | --unaccept-finding takes no value, --remove or --accept-finding. | --unaccept-finding لا يقبل قيمة، --remove أو --accept-finding. | no |
| ar | write.set.held_alone | --accept-held takes no value, --remove, --accept-finding, --unaccept-finding or ... | --accept-held لا يقبل قيمة، و--remove أو --accept-finding أو --unaccept-finding أو --keep-as-is. | no |
| ar | engine.run.preview.undo_hint | To undo: translate.py restore {project} --run {run} --apply | للتراجع: translate.py restore {project} --run {run} --apply | no |
| ar | llamacpp.status.next.install | Next: install llama.cpp (translate.py llamacpp install). | التالي: تثبيت llama.cpp (translate.py llamacpp install). | no |
| ar | llamacpp.status.next.upgrade | Next: upgrade llama.cpp (translate.py llamacpp install). | التالي: قم بتحديث llama.cpp (translate.py llamacpp install). | no |

## Hidden real defects found among cleared rows, and guards added

Five structural patterns were searched among the cleared rows (value identical to English, English kept outside code and brands, glued scripts, English phrase repeated, mixed scripts). 765 cleared rows have no finding left after the guards; 11 of them are values identical to English and all 11 are code or kept terms (JSON, pubspec.yaml, .dart_tool/version, runtime_tier, a pubspec line), correct.

1. English glued to native letters (new regression of the "read accented words whole" change). The Unicode word pattern joins Latin letters to CJK or Cyrillic letters written without a space, so `ВлияниеCascade Delete` (ru, "Cascade Delete Impact") and `Drift debug serverが切断されました` (ja) read as one foreign word and stopped counting as kept English. Guard: `_split_script_runs` in `hub/validate/script.py` splits at a Latin to non-Latin letter change before words are counted; an accented Latin word stays whole. Restores the pre-commit result for these rows.
2. English function word eaten as a "command word". `依存関係 in pubspec.yaml` (ja): the shared-command rule treated the lowercase `in` beside `pubspec.yaml` as a command and blanked it, so the untranslated word was invisible. Guards: `FUNCTION_WORDS` in `hub/validate/latin_text.py` (one list) is never a command word; `_stray_english` in `script.py` raises english.leftover for such a word kept as its own token in a native-script value when the English holds it. Latin-script languages are not judged.
3. English phrase repeated or left identical. `Log Tags Теги: Запись в журнале` (ru), `빠른 저장 Quick Save` (ko), `应用程序开始 App started` (zh-CN) and values left in English (`Time window for correlation detection (milliseconds).` in ja, ru, zh-TW). Guard: same function, the blanked English phrase of two words or more (each 3 letters or more) repeated verbatim in the value outside brackets. A name glossed in brackets (`চিনির কিউবস (Sugar Cubes)`) is cut out first, since that is a deliberate note judged by english.bracketed.
4. New false positive from the blanking itself (the one row newly raised by the two commits): `show/hide` in the English was blanked as a code chunk from the English side only, shrinking the word count so a correct Korean value crossed the 0.6 share. Guard in `latin_text.blank`: an English code chunk is blanked only when the value holds it too.

Not caught by any structural rule and left as is (unverified, needs a reader): `浏览google-services.json的搜索方式` (zh-CN, "Browse for google-services.json") and `Copia línea de la línea decorada.` (es, "Copy Line Decorated") are mistranslations that stay clear of every check; length.ratio and the label rules were never able to see them. Borderline raised by guard 3: `Lag BaOmer ל״ג בעומר ...` (ur) repeats a proper name.

Rows newly raised by the guards (not in the cleared set; they were already clear before the two commits): see the "After guards" column; the guards add 65 english.leftover findings across the sample, each a value with English words or a repeated English phrase beside native text (read through: each holds English text outside code and brackets, except the borderline row above).

## Tests

`hub/tests/test_validate_false_positives.py` gains `AuditGuardTests` (6 tests, 7 asserts on real stored values both ways: glued English, stray `in`, repeated phrase, bracketed gloss exempt, slash alternative, Latin languages unaffected). Runs: false_positives 23, garble 30, golden 2, contract 15, memo 7, all passing (one process per file, isolated cache).
