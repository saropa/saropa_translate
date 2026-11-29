import 'package:demo/l10n/app_localizations.dart';

// AppLocalizations.of(context).commentedOut is in a comment: not a use.
/* Nested /* block */ comment: l10n.alsoCommented */
Widget build(BuildContext context) {
  final l10n = AppLocalizations.of(context)!;
  final a = AppLocalizations.of(context).greeting;
  final b = l10n.farewell('Ada');
  final c = context.l10n.missingKey;
  final s = r'l10n.notAKey $notInterpolated';
  final d = lookup('status' + state);
  final e = lookup('voiceLex$index');
  final f = lookup('plain' 'Key');
  final g = myLoc.customKey;
  final h = l10n.localeName;
  return Text('$a $b $c $s $d $e $f $g $h');
}
