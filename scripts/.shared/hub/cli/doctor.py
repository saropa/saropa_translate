"""``doctor --config <project>``: configuration check of one project (WS07 task 6, calls WS06).

Runs every registered configuration rule (contract C8,
``hub.configcheck.run``) over the project's tree, read only, and prints
the findings most severe first; ``--json`` prints them as C5
``config_findings``. The text output first names the rule-made English
locales (WS24: spelling rules, no model), when the project has any, and
(WS27 task 9) each region variety made from its base, with the base, and
each region tag equal to its base; both are information, not findings, so
the JSON and the exit code ignore them. Exit 1 when any finding is
reported, so a publish script can stop on it.
"""
from __future__ import annotations

from hub import project_config
from hub.l10n import t
from hub.settings import registry
from hub.locale_tags import language_of
from hub.variants import varieties
from hub.variants.generate import rule_made_locales

from . import _common
from . import audit as audit_cmd

NAME = "doctor"
HELP = "cli.doctor.help"
# Rule id of the note for a crashed rule; same id the health settings check uses, so the Issues tab words it the same.
CHECK_FAILED = "settings.check_failed"


def configure(parser) -> None:
    """``--config <project>`` (registered name or folder) and ``--json``."""
    parser.add_argument("--config", required=True, metavar="PROJECT", help=t("audit.opt.project"))
    parser.add_argument("--json", action="store_true", help=t("cli.doctor.opt.json"))


def _config(target):
    """The project's config, or None when it cannot be read.

    An absent or invalid config is not reported here: the findings below are
    where configuration problems belong, and the lines it feeds are only information.
    """
    try:
        return project_config.load(target.root, target.name, fallback=target.hub_config)
    except project_config.ConfigError:
        return None


def _rule_locales(config) -> tuple[str, ...]:
    """The project's rule-made English locales; empty without a readable config."""
    return rule_made_locales(config) if config is not None else ()


def _variety_lines(config) -> list[str]:
    """One line per base-covered region tag the engines skip (WS27 task 9; WS24 open item 6).

    Only active languages (``varieties.engine_skip_pairs``), so the lines
    name exactly what a run leaves to ``variants``: a variety-made tag with
    its base, and a tag equal to its base (neutral information).
    """
    if config is None:
        return []
    by_name = {r.name: r for r in config.resources}
    lines: list[str] = []
    for name, tag in varieties.engine_skip_pairs(config):
        res = by_name[name]
        base = varieties.base_for(config, language_of(tag))
        bare = varieties.bare_tag(res, language_of(tag))
        # Same-as-base tags hold the base itself; variety-made tags are derived from it.
        key = ("cli.doctor.same_as_base" if varieties.classify(config, res, tag) == varieties.SAME_AS_BASE
               else "cli.doctor.variety_made")
        lines.append(t(key, resource=name, locale=tag, bare=bare, base=base))
    return lines


def run(args) -> int:
    """Check one project's configuration; 0 clean, 1 findings or unreadable root, 2 unknown project."""
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.config, root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    crashed: list[tuple[str, str]] = []
    try:
        # Fix: failures makes one raising rule one note instead of ending the command with its exception.
        found = audit_cmd.doctor_findings(target.root, target.name, failures=crashed)
    except FileNotFoundError:
        _common.err(t("cli.doctor.no_root", project=target.name))
        return _common.FAILED
    # A rule that failed in both its predicate and its run is said once. A crash is never a clean
    # result, so it counts as a finding for the exit code.
    seen: dict[str, str] = {}
    for rule_id, error in crashed:
        seen.setdefault(rule_id, error)
    found += [{"rule_id": CHECK_FAILED, "severity": "high", "evidence": rule_id, "audit_ref": None,
               "detail": t("cli.doctor.rule_failed", rule=rule_id, error=error)} for rule_id, error in seen.items()]
    if args.json:
        _common.print_json(found)
        return _common.FAILED if found else _common.OK
    config = _config(target)
    locales = _rule_locales(config)
    # Said before the verdict, so a clean result is still the last line read.
    if locales:
        print(t("cli.doctor.rule_locales", project=target.name, locales=", ".join(locales)))
    # WS27: which region tags variants makes from their base, so a skipped tag is never a surprise.
    for line in _variety_lines(config):
        print(line)
    if not found:
        print(t("cli.doctor.clean", project=target.name))
    else:
        for item in found:
            print(t("cli.doctor.line", severity=item["severity"], rule=item["rule_id"],
                    evidence=item["evidence"], detail=item["detail"]))
        print(t("cli.doctor.count", project=target.name, count=len(found)))
    return _common.FAILED if found else _common.OK
