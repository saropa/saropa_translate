/// Command line of the translation memory service.
///
///     dart run bin/saropa_tm.dart serve  --hub <folder> [--database <file>] [--port <n>]
///     dart run bin/saropa_tm.dart check  --hub <folder> [--database <file>]
///     dart run bin/saropa_tm.dart import-levels --hub <folder> [--database <file>]
///         --project <name> [--dry-run] <levels.jsonl>
///
/// `--hub` is the hub folder (`%LOCALAPPDATA%\saropa-translate` on the
/// owner's PC) holding `tm.manifest.json` and `tm.service.json`. The
/// database defaults to `tm.sqlite` in it; the hub passes the path that
/// `hub.memory.tm_settings` resolved.
///
/// Exit codes: 0 done, 1 refused or failed (the reason is printed), 2 usage.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:saropa_tm/saropa_tm.dart';

/// Usage text, printed on a usage error.
const String usage = '''
usage: saropa_tm serve  --hub <folder> [--database <file>] [--port <n>]
       saropa_tm check  --hub <folder> [--database <file>]
       saropa_tm import-levels --hub <folder> [--database <file>] --project <name> [--dry-run] <levels.jsonl>''';

/// A usage error: printed with [usage], exit code 2.
class UsageError implements Exception {
  final String message;
  UsageError(this.message);
}

/// Parsed command line: the command, `--name value` options, flags and positionals.
class Args {
  final String command;
  final Map<String, String> options = {};
  final Set<String> flags = {};
  final List<String> rest = [];

  /// Parse [argv]; options listed in [valued] take the next argument.
  Args(List<String> argv, {Set<String> valued = const {'hub', 'database', 'port', 'project'}})
      : command = argv.isEmpty ? '' : argv.first {
    for (var i = 1; i < argv.length; i++) {
      final arg = argv[i];
      if (arg.startsWith('--')) {
        final name = arg.substring(2);
        if (valued.contains(name)) {
          // A valued option without its value is a usage error, not an empty path.
          if (i + 1 >= argv.length) {
            throw UsageError('--$name needs a value');
          }
          options[name] = argv[++i];
        } else {
          flags.add(name);
        }
      } else {
        rest.add(arg);
      }
    }
  }

  /// The hub folder (required).
  Directory get hub {
    final path = options['hub'];
    if (path == null) {
      throw UsageError('--hub is required');
    }
    return Directory(path);
  }

  /// The database file: `--database`, else `tm.sqlite` in the hub folder.
  File get database => File(options['database'] ?? '${hub.path}${Platform.pathSeparator}tm.sqlite');
}

/// Run one command; returns the exit code.
Future<int> run(List<String> argv) async {
  final args = Args(argv);
  switch (args.command) {
    case 'check':
      final opened = await openTm(database: args.database, hubDir: args.hub);
      print(jsonEncode(await TmStore(opened).health()));
      if (opened.reason != null) {
        stderr.writeln(opened.reason);
      }
      await opened.db?.close();
      return opened.state == DatabaseState.ready ? 0 : 1;
    case 'import-levels':
      final project = args.options['project'];
      if (project == null || args.rest.length != 1) {
        throw UsageError('import-levels needs --project and one levels.jsonl path');
      }
      final opened = await openTm(database: args.database, hubDir: args.hub);
      try {
        final result = await importLevels(TmStore(opened), File(args.rest.single),
            project: project, dryRun: args.flags.contains('dry-run'));
        print(jsonEncode({...result.toJson(), 'dry_run': args.flags.contains('dry-run')}));
        return 0;
      } on LevelsImportError catch (error) {
        stderr.writeln(error.message);
        return 1;
      } finally {
        await opened.db?.close();
      }
    case 'serve':
      final port = int.tryParse(args.options['port'] ?? '0');
      if (port == null || port < 0 || port > 65535) {
        throw UsageError('--port must be 0-65535');
      }
      final opened = await openTm(database: args.database, hubDir: args.hub);
      // A refused database still serves health, so the hub can show why.
      if (opened.reason != null) {
        stderr.writeln('${opened.state.api}: ${opened.reason}');
      }
      final server = await TmServer.start(TmStore(opened), hubDir: args.hub, port: port);
      // The port is safe to print; the token stays in tm.service.json only.
      print('saropa_tm listening on 127.0.0.1:${server.port} (${opened.state.api})');
      final done = Completer<void>();
      // Ctrl+C (and SIGTERM where the platform has it) stop cleanly, removing tm.service.json.
      final signals = [ProcessSignal.sigint, if (!Platform.isWindows) ProcessSignal.sigterm];
      final subscriptions = [
        for (final signal in signals) signal.watch().listen((_) => done.isCompleted ? null : done.complete()),
      ];
      await done.future;
      for (final subscription in subscriptions) {
        await subscription.cancel();
      }
      await server.stop();
      return 0;
    default:
      throw UsageError(args.command.isEmpty ? 'no command' : 'unknown command ${args.command}');
  }
}

/// Entry point: run, map a usage error to exit code 2.
Future<void> main(List<String> argv) async {
  try {
    exitCode = await run(argv);
  } on UsageError catch (error) {
    stderr
      ..writeln(error.message)
      ..writeln(usage);
    exitCode = 2;
  }
}
