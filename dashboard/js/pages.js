/*
 * The dashboard pages (WS08 tasks 3, 4b, 6, 7, 9, 10 and 11; hub plan 10.4).
 *
 * Each page is a function (layer, params, meta) returning a Promise of one
 * node. Pages read data only through the data layer (data.js) and text only
 * through t(); numbers arrive formatted by Python (hub.report), so every page
 * shows the values the Markdown and CSV reports show.
 *
 * Actions (levels, keys, settings, setup fixes, key removal) appear only when
 * layer.live is true; a static report never shows an action button.
 */
(function (root) {
  "use strict";

  const t = root.SaropaI18n.t;
  const ui = root.SaropaUi;
  const el = ui.el;
  const parts = root.SaropaComponents;
  // How often a live jobs page reads newer status, and redraws the elapsed time.
  const JOBS_REFRESH_MS = 3000;
  const ELAPSED_MS = 1000;

  // Numeric columns of every completeness table, in order (keys match hub.report.c5_views rows).
  const COUNT_COLUMNS = ["total", "present", "missing", "clean", "clean_pct", "hard", "soft", "identical_allowed"];

  // The badge tone of each quality level; the level's name is the word beside the color.
  const LEVEL_TONES = { missing: "warn", failed: "bad", translated: "info", blind_approved: "ok",
    native_approved: "ok", outdated: "warn", blocked: "bad" };
  // The badge tone of each configuration check severity (hub.configcheck.runner).
  const CONFIG_TONES = { critical: "bad", high: "bad", error: "bad", medium: "warn", low: "warn", warning: "warn" };

  /** The status of one completeness row as a badge: color, mark and word, by the shared tone rule. */
  function rowStatus(row) {
    const tone = parts.coverageTone(row);
    return ui.badge(tone, t("status." + tone));
  }

  /** A coverage meter's name with its status badge, so the bar's color never stands alone. */
  function meterName(node, row) {
    return el("span", null, [node, " ", rowStatus(row)]);
  }

  /** Column definitions for the completeness tables: first columns, the status, then the counts. */
  function countColumns(first, rows) {
    const counts = COUNT_COLUMNS.slice();
    // Shown only when a row has recorded English fallbacks, as in the Markdown and CSV reports.
    if (rows.some(function (r) { return r.english_fallback && r.english_fallback !== "0"; })) {
      counts.splice(counts.indexOf("missing") + 1, 0, "english_fallback");
    }
    // The status follows the row's name, where it is read first; it is text, not a number.
    const lead = [first[0], "status"].concat(first.slice(1));
    return lead.concat(counts).map(function (key) {
      return { key: key, label: t("col." + key), numeric: lead.indexOf(key) < 0 };
    });
  }

  /** The count cells of one row, with the clean share shown by the shared rule. */
  function countCells(row) {
    const out = {};
    // The optional column's cell is filled too; the table ignores it when not shown.
    COUNT_COLUMNS.concat("english_fallback").forEach(function (key) {
      out[key] = key === "clean_pct" ? ui.pct(row.clean_pct) : String(row[key]);
    });
    // Every completeness row states its status in words, not only through the row's color edge.
    out.status = rowStatus(row);
    // A clean row is the only one that may read 100%; mark it so the eye finds it.
    out._class = row.is_clean ? "row-clean" : null;
    return out;
  }

  /** One result tile for a count: its color only when the count is above zero, else muted. */
  function countTile(key, value, tone) {
    return { value: String(value), label: t("col." + key), tone: value ? tone : "muted" };
  }

  /** The headline tiles of one completeness totals row. */
  function totalTiles(totals) {
    return parts.tiles([countTile("total", totals.total, "info"), countTile("clean", totals.clean, "ok"),
      countTile("missing", totals.missing, "warn"), countTile("hard", totals.hard, "bad"),
      countTile("soft", totals.soft, "warn")]);
  }

  /** The audit-level empty or error message, or null when the audit has projects. */
  function auditState(meta) {
    if (meta.audit.state === "error") {
      return ui.message("error", t("state.audit_error"), meta.audit.error);
    }
    if (meta.audit.state === "empty") {
      return ui.message("empty", t("state.no_projects"));
    }
    return null;
  }

  /** Page header with the title and the time the data was generated. */
  function header(title, generatedAt) {
    return el("header", { class: "page-head" }, [
      // Level two: the shell's "Saropa Translate" is the one top heading of every screen.
      el("h2", { text: title }),
      generatedAt ? el("p", { class: "muted", text: t("meta.generated", { at: generatedAt }) }) : null
    ]);
  }

  /** Severity badge for a C2 finding (hard or soft). */
  function severityBadge(severity) {
    return ui.badge(severity === "hard" ? "bad" : "warn", t("severity." + severity));
  }

  /** Findings table (plan 8.4 columns). */
  function findingsTable(rows, withProject) {
    const keys = (withProject ? ["project"] : []).concat(["locale", "resource", "key", "check_id", "severity",
      "english", "value", "detail"]);
    const columns = keys.map(function (k) { return { key: k, label: t("col." + k) }; });
    return ui.table(columns, rows.map(function (r) {
      const row = Object.assign({}, r);
      row.severity = severityBadge(r.severity);
      // Values are shown verbatim, in their own element so long text wraps inside the cell.
      row.english = el("span", { class: "text-value", text: r.english });
      row.value = el("span", { class: "text-value", text: r.value });
      return row;
    }), t("section.findings"));
  }

  /** Findings-by-check table, or the "no findings" message. */
  function byCheck(rows) {
    if (!rows.length) {
      // Nothing found is a good status, so it is green rather than a neutral empty box.
      return ui.message("ok", t("none.findings"));
    }
    return ui.table([{ key: "check_id", label: t("col.check_id") }, { key: "severity", label: t("col.severity") },
      { key: "count", label: t("col.count"), numeric: true }], rows.map(function (r) {
      return { check_id: r.check_id, severity: severityBadge(r.severity), count: String(r.count) };
    }), t("section.by_check"));
  }

  /** Configuration findings (C8 shape), or the "none" message. */
  function configFindings(rows) {
    if (!rows || !rows.length) {
      return ui.message("ok", t("none.config"));
    }
    return ui.table(["rule_id", "severity", "evidence", "detail"].map(function (k) {
      return { key: k, label: t("col." + k) };
    }), rows.map(function (r) {
      // The severity was bare text; as a badge it carries color, mark and word like every status.
      return Object.assign({}, r, { evidence: r.evidence || "",
        severity: ui.badge(CONFIG_TONES[r.severity] || "muted", r.severity) });
    }),
    t("section.config"));
  }

  /** Quality level counts (C12) for the rows given; null when no levels exist. */
  function levelCounts(levels, rows, firstKey) {
    if (!levels) {
      return ui.message("empty", t("levels.none"));
    }
    if (!rows.length) {
      return ui.message("empty", t("levels.none_here"));
    }
    const columns = [{ key: firstKey, label: t("col." + firstKey) }].concat(levels.levels.map(function (lv) {
      return { key: lv, label: t("level." + lv), numeric: true };
    }));
    return ui.table(columns, rows.map(function (r) {
      const row = {};
      row[firstKey] = r[firstKey];
      levels.levels.forEach(function (lv) { row[lv] = String(r.counts[lv]); });
      return row;
    }), t("section.levels"));
  }

  // ---- Overview, Project, Language, Findings (task 3) ----

  /** Overview: every project with its completeness, findings and configuration findings. */
  function overview(layer, params, meta) {
    return layer.view("overview").then(function (view) {
      const state = auditState(meta);
      const page = [header(t("page.overview"), meta.generated_at), el("p", { class: "muted", text: t("rule.clean") })];
      if (state) {
        return el("div", null, page.concat([state]));
      }
      const columns = countColumns(["project", "locales"], view.projects).concat([{ key: "config_findings",
        label: t("col.config_findings"), numeric: true }]);
      const rows = view.projects.map(function (p) {
        return Object.assign(countCells(p), { project: ui.link(["project", p.name], p.name),
          locales: String(p.locales), config_findings: String(p.config_findings) });
      });
      rows.push(Object.assign(countCells(view.totals), { project: t("overview.all_projects"),
        locales: String(view.locales.length), config_findings: "", _class: "row-total" }));
      const languages = parts.coverage(view.languages, function (row) {
        return meterName(ui.link(["language", row.locale], row.locale), row);
      });
      return el("div", null, page.concat([
        totalTiles(view.totals),
        ui.section(t("section.projects"), ui.table(columns, rows, t("section.projects"))),
        ui.section(t("section.languages"), languages),
        el("p", { class: "muted", text: t("overview.live_only") })
      ]));
    });
  }

  /** Project page: per locale counts, findings by check, configuration findings, levels, key scan. */
  function project(layer, params, meta) {
    return Promise.all([layer.view("project", { name: params[0] }), layer.view("levels")]).then(function (got) {
      const view = got[0];
      const levels = got[1];
      const state = auditState(meta);
      if (state) {
        return el("div", null, [header(t("page.project", { name: params[0] || "" })), state]);
      }
      // A project name the audit does not hold: the page's not-found state.
      if (!view) {
        return el("div", null, [header(t("page.project", { name: params[0] || "" })),
          ui.message("empty", t("state.not_found_project"))]);
      }
      // The project last opened is the current one where no host names a window project.
      viewed = view.name;
      const rows = view.locales.map(function (r) {
        return Object.assign(countCells(r), { locale: ui.link(["language", r.locale], r.locale) });
      });
      rows.push(Object.assign(countCells(view.totals), { locale: t("project.all_locales"), _class: "row-total" }));
      const levelRows = levels ? levels.counts.filter(function (r) { return r.project === view.name; }) : [];
      return el("div", null, [
        header(t("page.project", { name: view.name }), view.generated_at),
        totalTiles(view.totals),
        ui.section(t("section.coverage"), parts.coverage(view.locales, function (r) {
          return meterName(ui.link(["language", r.locale], r.locale), r);
        })),
        ui.section(t("section.locales"), ui.table(countColumns(["locale"], view.locales), rows, t("section.locales"))),
        ui.section(t("section.by_check"), byCheck(view.by_check)),
        ui.section(t("section.config"), configFindings(view.config_findings)),
        ui.section(t("section.levels"), levelCounts(levels, levelRows, "locale")),
        ui.section(t("section.findings"), view.findings.length ? findingsTable(view.findings, false)
          : ui.message("ok", t("none.findings")))
      ]);
    });
  }

  /** Language page: one locale across projects. */
  function language(layer, params, meta) {
    return Promise.all([layer.view("language", { locale: params[0] }), layer.view("levels")]).then(function (got) {
      const view = got[0];
      const levels = got[1];
      const state = auditState(meta);
      if (state) {
        return el("div", null, [header(t("page.language", { locale: params[0] || "" })), state]);
      }
      if (!view) {
        return el("div", null, [header(t("page.language", { locale: params[0] || "" })),
          ui.message("empty", t("state.not_found_language"))]);
      }
      const rows = view.projects.map(function (r) {
        return Object.assign(countCells(r), { project: ui.link(["project", r.project], r.project) });
      });
      rows.push(Object.assign(countCells(view.totals), { project: t("overview.all_projects"), _class: "row-total" }));
      const levelRows = levels ? levels.counts.filter(function (r) { return r.locale === view.locale; }) : [];
      return el("div", null, [
        header(t("page.language", { locale: view.locale }), view.generated_at),
        totalTiles(view.totals),
        ui.section(t("section.coverage_projects"), parts.coverage(view.projects, function (r) {
          return meterName(ui.link(["project", r.project], r.project), r);
        })),
        ui.section(t("section.projects"), ui.table(countColumns(["project"], view.projects), rows, t("section.projects"))),
        ui.section(t("section.by_check"), byCheck(view.by_check)),
        ui.section(t("section.levels"), levelCounts(levels, levelRows, "project")),
        ui.section(t("section.findings"), view.findings.length ? findingsTable(view.findings, true)
          : ui.message("ok", t("none.findings")))
      ]);
    });
  }

  // The project last opened on its own page since this dashboard loaded ("" for none yet).
  let viewed = "";

  /**
   * The current project among names, or "" (all). The host's project (VS Code: the open window) wins
   * and is never replaced by browsing; a browser or static report has no host, so the project last
   * opened there is the current one.
   */
  function currentProject(names) {
    const host = root.document.documentElement.getAttribute("data-saropa-project") || "";
    const name = host || viewed;
    return names.indexOf(name) >= 0 ? name : "";
  }

  /**
   * Every project name a filter can offer: all audited projects (meta) and those in the page's own
   * rows, once each. Fix: the filters offered only projects with rows, so a current project with no
   * problems was not found and the page showed every project's rows instead of none.
   */
  function projectNames(meta, rows) {
    return Array.from(new Set((meta.projects || []).concat(rows))).sort();
  }

  // Columns each list of the "Also on the Problems screen" part shows; the same as hub.report.text_out
  // OTHER_COLUMNS, so the HTML, Markdown and CSV reports list the same fields.
  const OTHER_COLUMNS = {
    more_warnings: ["project", "locale", "resource", "key", "kind", "found_by", "english", "value", "detail"],
    missing_texts: ["project", "locale", "resource", "key", "english"],
    unused_texts: ["project", "resource", "key"],
    not_in_catalog: ["project", "resource", "key", "detail"]
  };

  /**
   * One list the Problems screen counts beyond the findings (R-P12): its rows as a table, or "None.", then a
   * neutral line for each project whose check did not record the list, so "not recorded" never reads as none.
   */
  function otherList(name, rows, gaps, projects) {
    const columns = OTHER_COLUMNS[name].map(function (key) { return { key: key, label: t("col." + key) }; });
    let body = null;
    if (rows.length) {
      body = ui.table(columns, rows.map(function (r) {
        const row = Object.assign({}, r);
        // Texts are shown verbatim, in their own element so long text wraps inside the cell.
        row.english = el("span", { class: "text-value", text: r.english });
        row.value = el("span", { class: "text-value", text: r.value });
        return row;
      }), t("other.list." + name));
    } else if (gaps.length < projects) {
      // "None." only when a shown project recorded the list; when none did, the lines below say so.
      body = ui.message("ok", t("none.other"));
    }
    const notes = gaps.map(function (gap) { return ui.message("empty", t("other.not_listed", { project: gap.project })); });
    return ui.section(t("other.list." + name), el("div", null, (body ? [body] : []).concat(notes)));
  }

  /**
   * The "Also on the Problems screen" part of the Findings page for the chosen project and language.
   * Fix (R-P12): the report listed only the validator findings, so it held fewer warnings than the Problems
   * screen and never said so. Rows without a language (unused texts) stay under any language filter.
   */
  function otherPart(other, chosen) {
    // An older bundle has no "other" view; nothing can be listed or named then.
    if (!other) {
      return null;
    }
    const sections = other.lists.map(function (name) {
      const rows = other.rows.filter(function (r) {
        return r.list === name && (!chosen.project || r.project === chosen.project)
          && (!chosen.locale || !r.locale || r.locale === chosen.locale);
      });
      const gaps = other.not_listed.filter(function (g) {
        return g.list === name && (!chosen.project || g.project === chosen.project);
      });
      // How many projects are shown: one when a project is chosen, else all of them.
      const shown = chosen.project ? 1 : other.projects.length;
      return otherList(name, rows, gaps, shown);
    });
    return ui.section(t("section.other"), el("div", null,
      [el("p", { class: "muted" }, ui.rich(t("other.intro")))].concat(sections)));
  }

  /** Findings page: the full list with filters by project, locale, severity and check. */
  function findings(layer, params, meta) {
    return layer.view("findings").then(function (view) {
      const state = auditState(meta);
      const page = [header(t("page.findings"), meta.generated_at)];
      if (state) {
        return el("div", null, page.concat([state]));
      }
      const names = projectNames(meta, view.filters.project);
      const chosen = { project: currentProject(names), locale: "", severity: "", check_id: "" };
      // data-anchor: the target of "[list above](here:other-list)" in the Also-on-Problems-screen intro.
      const holder = el("div", { dataset: { anchor: "other-list" } });
      const count = el("p", { class: "muted", role: "status" });
      // The other problems follow the project and language filters (severity and check are findings-only).
      const otherHolder = el("div");

      /** Re-render the table for the current filters. */
      function redraw() {
        const rows = view.findings.filter(function (r) {
          return Object.keys(chosen).every(function (k) { return !chosen[k] || r[k] === chosen[k]; });
        });
        count.textContent = t("findings.count", { count: rows.length, all: view.findings.length });
        holder.replaceChildren(rows.length ? findingsTable(rows, true) : ui.message("ok", t("none.findings")));
        const other = otherPart(view.other, chosen);
        otherHolder.replaceChildren.apply(otherHolder, other ? [other] : []);
      }

      const filters = el("div", { class: "filters" }, Object.keys(chosen).map(function (k) {
        const values = k === "project" ? names : view.filters[k];
        const options = [{ value: "", label: t("filter.all") }].concat(values.map(function (v) {
          return { value: v, label: k === "severity" ? t("severity." + v) : v };
        }));
        return ui.select(t("col." + k), options, chosen[k], function (value) { chosen[k] = value; redraw(); });
      }));
      redraw();
      // Tiles count the whole list; the line under the filters counts what is shown.
      const tiles = parts.tiles([["hard", "bad"], ["soft", "warn"]].map(function (pair) {
        return countTile(pair[0], view.findings.filter(function (r) { return r.severity === pair[0]; }).length, pair[1]);
      }));
      return el("div", null, page.concat([tiles, filters, count, holder, otherHolder]));
    });
  }

  // ---- Quality levels (task 6) ----

  /**
   * A failed action: the generic line, then each reason the hub gave (data.js failure() keeps the
   * daemon's error problems), so a refusal says why instead of only "failed". Reasons are untrusted
   * text and go in with textContent.
   */
  function failed(err, context) {
    // Every failed action is reported (console, and the host hook where one is set) under the site's own context,
    // then drawn by the caller in the card the person acted in (error audit G8).
    root.SaropaData.reportFailure(context || "dashboard action", err);
    const problems = (err && Array.isArray(err.problems)) ? err.problems : [];
    // A request the helper could not read or crashed on (not a refusal with its own reason): the raw words
    // alone said nothing to do, so one sentence names the fix and where it is.
    const broken = Boolean(err) && (err.code === "invalid" || err.code === "unavailable");
    return el("div", null, [ui.outcome("bad", t(err && err.code === "refused" ? "action.refused" : "action.failed"))]
      .concat(problems.map(function (p) { return el("p", { class: "detail", text: p }); }),
        broken ? [el("p", { class: "detail", text: t("action.restart_helper") })] : []));
  }

  /** Lines for the parts of an action the hub refused (each a reason), under its outcome. */
  function refusedLines(list) {
    return (Array.isArray(list) ? list : []).map(function (p) { return el("p", { class: "detail", text: String(p) }); });
  }

  /** Levels page: counts per project and locale; live pages add filters, a count preview and actions. */
  function levelsPage(layer, params, meta) {
    return layer.view("levels").then(function (view) {
      const page = [header(t("page.levels"), view ? view.generated_at : null)];
      if (!view) {
        return el("div", null, page.concat([ui.message("empty", t("levels.none"))]));
      }
      const columns = [{ key: "project", label: t("col.project") }, { key: "locale", label: t("col.locale") }]
        .concat(view.levels.map(function (lv) { return { key: lv, label: t("level." + lv), numeric: true }; }));
      const rows = view.counts.map(function (r) {
        const row = { project: r.project, locale: r.locale };
        view.levels.forEach(function (lv) { row[lv] = String(r.counts[lv]); });
        return row;
      });
      const totals = { project: t("overview.all_projects"), locale: "", _class: "row-total" };
      view.levels.forEach(function (lv) { totals[lv] = String(view.totals[lv]); });
      rows.push(totals);
      page.push(parts.tiles(view.levels.map(function (lv) {
        return { value: String(view.totals[lv]), label: t("level." + lv),
          tone: view.totals[lv] ? LEVEL_TONES[lv] || "muted" : "muted" };
      })));
      page.push(ui.section(t("section.levels"), ui.table(columns, rows, t("section.levels"))));
      // Static pages stop here: counts only, no action buttons (task 6 acceptance).
      if (!layer.live || !view.actions.length) {
        page.push(el("p", { class: "muted", text: t("levels.static_note") }));
        return el("div", null, page);
      }
      page.push(ui.section(t("levels.act_title"), levelActions(layer, view, meta)));
      return el("div", null, page);
    });
  }

  /** Live level controls: filters at every C12 scope, a selection, the count preview and the action. */
  function levelActions(layer, view, meta) {
    const names = projectNames(meta, view.strings.map(function (s) { return s.project; }));
    const filters = { project: currentProject(names), resource: "", key: "", locale: "", level: "" };
    const selected = new Set();
    const result = el("div", { class: "action-result" });
    const listHolder = el("div");

    /** Identity of one string (C12 unit: project, resource, key, locale). */
    function ident(s) {
      return [s.project, s.resource, s.key, s.locale].join("\u0000");
    }

    /** The request filters: the selection wins over the field filters when strings are ticked. */
    function scope() {
      if (selected.size) {
        const chosen = view.strings.filter(function (s) { return selected.has(ident(s)); });
        return { selection: chosen.map(function (s) {
          return { project: s.project, resource: s.resource, key: s.key, locale: s.locale };
        }) };
      }
      const out = {};
      Object.keys(filters).forEach(function (k) { if (filters[k]) { out[k] = filters[k]; } });
      return out;
    }

    /** Show the matching strings with a tick box each (the "selection" scope). */
    function drawList() {
      const rows = view.strings.filter(function (s) {
        return Object.keys(filters).every(function (k) {
          return !filters[k] || (k === "key" ? globMatch(filters[k], s.key) : s[k] === filters[k]);
        });
      });
      listHolder.replaceChildren(ui.table([{ key: "pick", label: t("col.pick") }, { key: "project", label: t("col.project") },
        { key: "locale", label: t("col.locale") }, { key: "resource", label: t("col.resource") },
        { key: "key", label: t("col.key") }, { key: "level", label: t("col.level") }], rows.map(function (s) {
        const box = el("input", { type: "checkbox", "aria-label": t("levels.pick", { key: s.key, locale: s.locale }),
          checked: selected.has(ident(s)), on: { change: function (event) {
            if (event.target.checked) { selected.add(ident(s)); } else { selected.delete(ident(s)); }
          } } });
        return { pick: box, project: s.project, locale: s.locale, resource: s.resource, key: s.key,
          level: ui.badge(LEVEL_TONES[s.level] || "muted", t("level." + s.level)) };
      }), t("levels.strings")));
    }

    /** Ask the hub for the count first; the action itself waits for a second click. */
    function startAction(action) {
      result.replaceChildren(ui.outcome("busy", t("action.counting")));
      layer.act({ kind: "levels.preview", action: action, filters: scope() }).then(function (preview) {
        const reason = el("input", { type: "text", class: "input", "aria-label": t("levels.reason") });
        const confirm = ui.button(t("levels.confirm", { action: t("action." + action), count: preview.affected }),
          function () {
            // C12: reject, block and unblock need a reason.
            if (preview.needs_reason && !reason.value.trim()) {
              result.appendChild(ui.outcome("bad", t("levels.reason_needed")));
              return;
            }
            layer.act({ kind: "levels.apply", action: action, filters: scope(), reason: reason.value.trim() })
              .then(function (done) {
                const refused = (done && done.refused) || [];
                const jobs = (done && done.jobs) || [];
                // The change is a job in the line now: say so and link there instead of claiming it is done.
                result.replaceChildren.apply(result, (done.affected ? [ui.outcome("ok",
                  t("levels.queued_change", { count: done.affected })), ui.link(["jobs"], t("jobs.open_activity"))]
                  : [ui.outcome("info", t("levels.nothing"))])
                  .concat(action === "queue" && jobs.length ? [ui.outcome("info", t("levels.queued_translation"))] : [])
                  .concat(refused.length ? [ui.outcome("bad", t("levels.refused", { count: refused.length }))] : [])
                  .concat(refusedLines(refused)));
              }, function (err) { result.replaceChildren(failed(err, "levels: apply the action")); })
                // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
                .then(undefined, function (err) { result.replaceChildren(failed(err, "levels: apply the action: show the answer")); });
          }, "primary");
        // replaceChildren turns null into the text "null", so the optional reason field is filtered out.
        result.replaceChildren.apply(result, [
          ui.outcome("info", t("levels.preview", { action: t("action." + action), affected: preview.affected,
            matched: preview.matched, blocked: preview.skipped_blocked })),
          preview.needs_reason ? el("label", { class: "field" }, [el("span", { text: t("levels.reason") }), reason]) : null,
          preview.affected ? confirm : ui.outcome("info", t("levels.nothing")),
          ui.button(t("action.cancel"), function () { result.replaceChildren(ui.outcome("info", t("action.cancelled"))); }, "secondary")
        ].filter(Boolean));
      }, function (err) { result.replaceChildren(failed(err, "levels: count what the action would change")); })
        // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
        .then(undefined, function (err) { result.replaceChildren(failed(err, "levels: count what the action would change: show the answer")); });
    }

    const distinct = function (field) {
      return Array.from(new Set(view.strings.map(function (s) { return s[field]; }))).sort();
    };
    const fields = el("div", { class: "filters" }, ["project", "locale", "resource", "level"].map(function (k) {
      // The project list also holds projects without strings, so the current one can be shown chosen.
      const values = k === "project" ? names : distinct(k);
      const options = [{ value: "", label: t("filter.all") }].concat(values.map(function (v) {
        return { value: v, label: k === "level" ? t("level." + v) : v };
      }));
      return ui.select(t("col." + k), options, filters[k], function (value) { filters[k] = value; selected.clear(); drawList(); });
    }).concat([el("label", { class: "field" }, [el("span", { text: t("levels.key_pattern") }),
      el("input", { type: "text", class: "input", on: { input: function (event) {
        filters.key = event.target.value.trim(); selected.clear(); drawList();
      } } })])]));
    const buttons = el("div", { class: "actions" }, view.actions.map(function (action) {
      return ui.button(t("action." + action), function () { startAction(action); });
    }));
    drawList();
    return [fields, buttons, result, listHolder];
  }

  /** Glob match for key patterns (* and ?), the same rule as Python fnmatchcase on the hub side. */
  function globMatch(pattern, text) {
    const source = pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
    return new RegExp("^" + source + "$").test(text);
  }

  // ---- Model choice (task 4b) ----

  /** One quality record's number: a floored share, "n of m", or the measured value. */
  function recordValue(r) {
    if (r.share !== null && r.share !== undefined) {
      return ui.pct(r.share);
    }
    if (r.value !== null && r.value !== undefined) {
      return String(r.value);
    }
    return t("models.n_of_m", { n: r.numerator, m: r.sample_size });
  }

  /**
   * A metric's label. The measured metrics have strings; a vendor benchmark name (FLORES, WMT) is data
   * from the WS17 store, shown as published rather than as a missing string.
   */
  function metricLabel(metric) {
    return root.SaropaI18n.has("metric." + metric) ? t("metric." + metric) : String(metric);
  }

  /** Model choice page: each model's expected quality from measured results only (C11). */
  function models(layer) {
    return layer.view("models").then(function (view) {
      const page = [header(t("page.models")), el("p", { class: "muted", text: t("models.rule") })];
      if (!view || !view.available) {
        return el("div", null, page.concat([ui.message("empty", t("models.unavailable"))]));
      }
      const result = el("div", { class: "action-result" });
      view.models.forEach(function (m) {
        const status = { measured: "ok", vendor_only: "info", not_tested: "muted" }[m.status_id] || "muted";
        const chosen = view.selection && view.selection.model === m.model_id;
        const body = [el("p", null, [ui.badge(status, t("models.status." + m.status_id)),
          chosen ? ui.badge("ok", t("models.selected", { version: view.selection.version || "" })) : null])];
        if (m.records.length) {
          body.push(ui.table(["locale", "version", "metric", "value", "sample_size", "test_id", "test_date", "domain", "judge",
            "source"].map(function (k) { return { key: k, label: t("col." + k), numeric: k === "sample_size" }; }),
          m.records.map(function (r) {
            return { locale: r.locale === "*" ? t("models.all_locales") : r.locale, version: r.model_tag || t("models.any_version"), metric: metricLabel(r.metric),
              value: r.approximate ? t("models.approximate", { value: recordValue(r) }) : recordValue(r), sample_size: r.sample_size ? String(r.sample_size) : t("models.no_sample"), test_id: r.test_id, test_date: r.test_date,
              domain: r.domain, judge: r.judge, source: r.vendor ? el("span", null, [ui.badge("info", t("models.vendor")), " ", r.source_ref || ""])
                : t("models.measured") };
          }), t("models.records")));
        } else {
          body.push(ui.message("empty", t("models.not_tested")));
        }
        // Live pages offer the choice of each version through a C15 change request.
        if (layer.live && m.versions.length) {
          body.push(el("div", { class: "actions" }, m.versions.map(function (v) {
            return ui.button(t("models.choose", { tag: v.tag }), function () {
              layer.act({ kind: "settings.change", request: { scope: "shared", path: "shared.model_selection",
                value: { model: m.model_id, version: v.tag }, reason: "" } }).then(function (res) {
                result.replaceChildren(settingsOutcome(res));
              }, function (err) { result.replaceChildren(failed(err, "models: choose a model version")); })
                // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
                .then(undefined, function (err) { result.replaceChildren(failed(err, "models: choose a model version: show the answer")); });
            });
          })));
        }
        page.push(ui.section(m.name, body));
      });
      page.push(result);
      return el("div", null, page);
    });
  }

  // ---- Configuration (tasks 7, 9, 11) ----

  /** The visible outcome of one C15 change request result ({status, problems}). */
  function settingsOutcome(res) {
    const kind = res && res.status === "applied" ? "ok" : (res && res.status === "unchanged" ? "info" : "bad");
    const lines = [ui.outcome(kind, t("settings.result." + ((res && res.status) || "failed")))];
    ((res && res.problems) || []).forEach(function (p) { lines.push(el("p", { class: "detail", text: p })); });
    return el("div", null, lines);
  }

  /** Send one C15 change request and show its result in holder. */
  function sendChange(layer, holder, scope, path, value, reason) {
    holder.replaceChildren(ui.outcome("busy", t("action.saving")));
    layer.act({ kind: "settings.change", request: { scope: scope, path: path, value: value, reason: reason || "" } })
      .then(function (res) { holder.replaceChildren(settingsOutcome(res)); },
        function (err) { holder.replaceChildren(failed(err, "settings: save a change")); })
      // A throw while drawing the result lands here, so the card shows it instead of staying on "saving".
      .then(undefined, function (err) { holder.replaceChildren(failed(err, "settings: show the saved result")); });
  }

  /** One settings section: its value, and on an editable live page a JSON editor with a reason. */
  function sectionEditor(layer, row, editable) {
    const shown = el("pre", { class: "value", text: JSON.stringify(row.value, null, 2) });
    const title = t("setting." + row.section);
    if (!editable) {
      return ui.section(title, shown);
    }
    const area = el("textarea", { class: "input", rows: "4", "aria-label": title,
      text: JSON.stringify(row.value, null, 2) });
    const reason = el("input", { type: "text", class: "input", "aria-label": t("settings.reason") });
    const holder = el("div", { class: "action-result" });
    const save = ui.button(t("action.save"), function () {
      let value;
      try {
        value = JSON.parse(area.value);
      } catch (err) {
        // Text that is not JSON never leaves the page; the user sees why.
        holder.replaceChildren(ui.outcome("bad", t("settings.not_json")));
        return;
      }
      sendChange(layer, holder, row.scope, row.path, value, reason.value.trim());
      // Secondary: this page repeats the editor per setting, and a page has one primary button.
    });
    return ui.section(title, [area, el("label", { class: "field" }, [el("span", { text: t("settings.reason") }), reason]),
      save, holder]);
  }

  /** Language picker (WS21 task 3): target languages and the UI language; choices come from data. */
  function languagePicker(layer, view) {
    const lang = view.languages;
    const holder = el("div", { class: "action-result" });
    const current = new Set(lang.value);
    const boxes = el("div", { class: "chips" }, lang.choices.map(function (loc) {
      return el("label", { class: "chip" }, [el("input", { type: "checkbox", checked: current.has(loc),
        disabled: !layer.live, on: { change: function (event) {
          if (event.target.checked) { current.add(loc); } else { current.delete(loc); }
        } } }), " ", loc]);
    }));
    const extra = el("input", { type: "text", class: "input", "aria-label": t("languages.add"),
      placeholder: t("languages.add_hint") });
    const body = [el("p", { class: "muted", text: t("languages.current", { list: lang.value.join(", ") || t("fmt.unset") }) }),
      boxes];
    if (layer.live) {
      body.push(el("label", { class: "field" }, [el("span", { text: t("languages.add") }), extra]),
        ui.button(t("action.save"), function () {
          const added = extra.value.split(",").map(function (s) { return s.trim(); }).filter(Boolean);
          const value = Array.from(current).concat(added.filter(function (s) { return !current.has(s); }));
          sendChange(layer, holder, lang.scope, lang.path, value, "");
        }, "primary"), holder);
    }
    const uiLoc = view.ui_locale;
    const options = [{ value: "", label: t("languages.ui_system") }].concat(uiLoc.choices.map(function (c) {
      return { value: c, label: c };
    }));
    const uiHolder = el("div", { class: "action-result" });
    const picker = layer.live ? ui.select(t("languages.ui"), options, uiLoc.value || "", function (value) {
      // Empty means "follow the system" (C15: null resets ui_locale).
      sendChange(layer, uiHolder, uiLoc.scope, uiLoc.path, value || null, "");
    }) : el("p", { text: t("languages.ui_current", { value: uiLoc.value || t("languages.ui_system") }) });
    return [ui.section(t("languages.targets"), body), ui.section(t("languages.ui"), [picker, uiHolder])];
  }

  /** API key rows (C13): present or absent only; replace and delete on live pages. Never shows a value. */
  function keysSection(layer, view) {
    if (!view.keys.length) {
      return ui.section(t("keys.title"), ui.message("empty", t(view.keys_available ? "keys.none" : "keys.unavailable")));
    }
    const holder = el("div", { class: "action-result" });
    const rows = view.keys.map(function (k) {
      const actions = el("div", { class: "actions" });
      /** The row's buttons for one status (the same choice as hub.report.config_views KEY_ACTIONS). */
      function drawActions(list) {
        actions.replaceChildren();
        if (!layer.live) {
          return;
        }
        list.forEach(function (action) {
          actions.appendChild(ui.button(t("keys.action." + action), function () { keyAction(layer, k, action, holder); },
            action === "delete" ? "secondary" : null));
        });
      }
      drawActions(k.actions);
      const status = el("span", null, [keyBadge(k.status)]);
      // A key action that succeeded shows the new status and its buttons (the answer carries the status, never the value).
      k.showStatus = function (value) {
        status.replaceChildren(keyBadge(value));
        drawActions(value === "present" ? ["replace", "delete"] : ["set"]);
      };
      return { engine: k.engine, status: status, actions: actions };
    });
    return ui.section(t("keys.title"), [el("p", { class: "muted", text: t("keys.rule") }),
      ui.table([{ key: "engine", label: t("col.engine") }, { key: "status", label: t("col.status") },
        { key: "actions", label: t("col.actions") }], rows, t("keys.title")), holder]);
  }

  /** The present/absent badge of one key row. */
  function keyBadge(value) {
    return ui.badge(value === "present" ? "ok" : "muted", t("keys.status." + (value === "present" ? "present" : "absent")));
  }

  /** Set, replace or delete one key. The input is a password field, never prefilled, cleared after use. */
  function keyAction(layer, row, action, holder) {
    if (action === "delete") {
      holder.replaceChildren(ui.outcome("info", t("keys.confirm_delete", { engine: row.engine })),
        ui.button(t("keys.action.delete"), function () {
          layer.act({ kind: "keys.delete", engine: row.engine }).then(function (res) {
            if (row.showStatus) { row.showStatus((res && res.status) || "absent"); }
            holder.replaceChildren(ui.outcome("ok", t("keys.deleted", { engine: row.engine })));
          }, function (err) { holder.replaceChildren(failed(err, "keys: delete a key")); })
            // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
            .then(undefined, function (err) { holder.replaceChildren(failed(err, "keys: delete a key: show the answer")); });
        }),  // blue default: the confirm step is the forward action; "danger" has no look (style guide 5.2)
        ui.button(t("action.cancel"), function () { holder.replaceChildren(ui.outcome("info", t("action.cancelled"))); }, "secondary"));
      return;
    }
    const input = el("input", { type: "password", class: "input", autocomplete: "new-password", spellcheck: "false",
      "aria-label": t("keys.value", { engine: row.engine }) });
    holder.replaceChildren(el("label", { class: "field" }, [el("span", { text: t("keys.value", { engine: row.engine }) }), input]),
      ui.button(t("action.save"), function () {
        const value = input.value;
        // Clear at once: the value leaves the page only inside this one request.
        input.value = "";
        if (!value) {
          holder.appendChild(ui.outcome("bad", t("keys.empty")));
          return;
        }
        layer.act({ kind: "keys.set", engine: row.engine, value: value }).then(function (res) {
          if (row.showStatus) { row.showStatus((res && res.status) || "present"); }
          holder.replaceChildren(ui.outcome("ok", t("keys.saved", { engine: row.engine })));
        }, function (err) { holder.replaceChildren(failed(err, "keys: save a key")); })
          // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
          .then(undefined, function (err) { holder.replaceChildren(failed(err, "keys: save a key: show the answer")); });
        // Secondary: the Configuration page's one primary is the language Save.
      }));
    input.focus();
  }

  /** Configuration page: languages, shared settings, keys, and every project's settings. */
  function config(layer) {
    return layer.view("config").then(function (view) {
      const page = [header(t("page.config"))];
      if (!view) {
        return el("div", null, page.concat([ui.message("empty", t("config.unavailable"))]));
      }
      if (view.error) {
        return el("div", null, page.concat([ui.message("error", t("config.error"), view.error)]));
      }
      if (!layer.live) {
        page.push(el("p", { class: "muted", text: t("config.static_note") }));
      }
      page.push.apply(page, languagePicker(layer, view));
      page.push(el("h2", { class: "group", text: t("config.shared") }));
      view.shared.forEach(function (row) { page.push(sectionEditor(layer, row, layer.live)); });
      page.push(keysSection(layer, view));
      page.push(el("h2", { class: "group", text: t("config.projects") }));
      if (!view.projects.length) {
        page.push(ui.message("empty", t("config.no_projects")));
      }
      view.projects.forEach(function (p) {
        const editable = layer.live && p.editable;
        const block = [el("h3", { text: p.name }), p.editable ? null
          : ui.message("info", t("config.read_only"), t("config.read_only_reason", { reason: p.editable_reason || "" }))];
        p.sections.forEach(function (row) {
          // The cloud opt-in shows its disclosure before the switch (WS20 task 7).
          if (row.section === "allow_cloud_engines") {
            block.push(el("p", { class: "muted", text: view.cloud_disclosure }));
          }
          block.push(sectionEditor(layer, row, editable));
        });
        block.push(ui.section(t("section.config"), configFindings(p.config_findings)));
        page.push(el("div", { class: "project-block" }, block));
      });
      return el("div", null, page);
    });
  }

  // ---- Agent requests (WS25, access level "ask") ----

  /** The one-line description of what an agent asks for; every part is untrusted text. */
  function proposalLabel(p) {
    const args = p.arguments || {};
    const project = p.project || "";
    const named = { project: project, key: String(args.key), locale: String(args.locale) };
    if (p.tool === "start_translation_job") {
      return t("proposals.tool.translate", { project: project,
        locales: Array.isArray(args.locales) ? args.locales.map(String).join(", ") : "" });
    }
    if (p.tool === "set_value") {
      return t(args.value === null ? "proposals.tool.remove_value" : "proposals.tool.set_value", named);
    }
    if (p.tool === "make_variants") {
      return t("proposals.tool.make_variants", { project: project });
    }
    if (p.tool === "remove_keys") {
      return t("proposals.tool.remove_keys", { project: project,
        count: Array.isArray(args.keys) ? args.keys.length : 0 });
    }
    return t("proposals.tool.other", { tool: String(p.tool), project: project });
  }

  /** The outcome line after a decision (the daemon's result record states). */
  function proposalOutcome(res) {
    const state = res && res.state;
    if (state === "queued") {
      return ui.outcome("ok", t("proposals.state.queued", { job: res.job_id || "" }));
    }
    if (state === "done" || state === "rejected") {
      return ui.outcome(state === "done" ? "ok" : "info", t("proposals.state." + state));
    }
    return el("div", null, [ui.outcome("bad", t("proposals.state.refused"))]
      .concat(refusedLines((res && res.problems) || [])));
  }

  /**
   * The agent requests card: each request an agent made at level "ask", with Approve and Reject.
   * The click is the user's approval; nothing is approved without it. Live pages only.
   */
  function proposalsCard(layer) {
    const body = el("div");
    let shownIds = null;
    // Requests decided on this page keep their outcome line until the page is left.
    const decided = new Map();

    function row(p) {
      const args = p.arguments || {};
      const result = el("div", { class: "action-result" });
      const details = [];
      if (typeof args.value === "string") {
        // The proposed value is shown in full: the user approves what they read.
        details.push(t("proposals.value", { value: args.value }));
      }
      details.push(t("proposals.by", { client: p.client || t("proposals.agent"), time: p.created_at || "" }));
      function decide(kind) {
        buttons.replaceChildren();
        result.replaceChildren(ui.outcome("busy", t("proposals.sending")));
        layer.act({ kind: kind, request_id: p.request_id }).then(function (res) {
          decided.set(p.request_id, true);
          result.replaceChildren(proposalOutcome(res));
        }, function (err) {
          result.replaceChildren(failed(err, "proposals: send a decision"));
        }).then(undefined, function (err) {
          // A throw while drawing the outcome is shown in the proposal's own result line.
          result.replaceChildren(failed(err, "proposals: show the decision"));
        });
      }
      const buttons = el("div", { class: "actions" }, [
        ui.button(t("proposals.approve"), function () { decide("proposals.approve"); }, "primary"),
        ui.button(t("proposals.reject"), function () { decide("proposals.reject"); }, "secondary")
      ]);
      return el("div", { class: "proposal" }, [el("p", { text: proposalLabel(p) }),
        el("p", { class: "muted", text: details.join(" - ") }), buttons, result]);
    }

    /** Read the waiting requests; the list is redrawn only when requests come or go. */
    function load() {
      return layer.act({ kind: "proposals.list" }).then(function (res) {
        const list = (res && Array.isArray(res.proposals) ? res.proposals : []).filter(function (p) {
          return p && typeof p.request_id === "string";
        });
        const ids = list.map(function (p) { return p.request_id; }).join("\u0000");
        if (ids === shownIds || decided.size) {
          // A decision's outcome stays on screen; the next visit shows the new list.
          return;
        }
        shownIds = ids;
        body.replaceChildren.apply(body, list.length
          ? [el("p", { class: "muted", text: t("proposals.intro") })].concat(list.map(row))
          : [ui.message("empty", t("proposals.none"))]);
      }, function (err) {
        // The line says the list is unavailable; the cause goes to the report (it had been dropped).
        root.SaropaData.reportFailure("proposals: read the waiting requests", err);
        body.replaceChildren(ui.message("empty", t("proposals.unavailable")));
      }).then(undefined, function (err) {
        // A throw while drawing the list is reported and shown in the same section.
        root.SaropaData.reportFailure("proposals: draw the waiting requests", err);
        body.replaceChildren(ui.message("empty", t("proposals.unavailable")));
      });
    }

    load();
    return { node: ui.section(t("proposals.title"), body), load: load };
  }

  // ---- Jobs, PC profile, setup, key scan (tasks 10 and 11) ----

  // Translation memory state to badge kind: working green, starting neutral, saving stopped amber, refused or stopped red.
  const MEMORY_KINDS = { ready: "ok", starting: "info", writes_stopped: "warn", refused: "bad", failed: "bad" };

  /**
   * The translation memory line under the job tiles (hub.report.ops_views.memory_view): a badge with the state's
   * words, the helper's details and how many translations wait to be saved. No line without a memory block.
   */
  function memoryLine(m) {
    if (!m) { return []; }
    const words = t("memory.state." + m.state);
    // The reason is the helper's technical English; it is set as text and shown as details.
    return [el("p", { role: "status" }, [ui.badge(MEMORY_KINDS[m.state] || "muted", t("memory.title")), " ", words]),
      m.reason ? el("p", { class: "detail", text: t("memory.reason", { reason: m.reason }) }) : null,
      m.queued ? el("p", { class: "muted", text: t("memory.queued", { count: m.queued }) }) : null]
      // replaceChildren would draw a null as the text "null".
      .filter(Boolean);
  }

  /**
   * Jobs and alerts: state tiles, one panel per job and the alerts as an activity log.
   * A live page reads the status again while it is open, so bars and states move.
   * Counts, shares and time elapsed are shown; the expected end belongs to the editor run bar (style guide 6.2).
   */
  function jobs(layer) {
    return layer.view("jobs").then(function (view) {
      const page = [header(t("page.jobs"), view && view.generated_at)];
      if (!view || !view.available) {
        return el("div", null, page.concat([ui.message("empty", t("jobs.unavailable"))]));
      }
      const asOf = el("p", { class: "muted" });
      const summary = el("div");
      const list = el("div");
      const alerts = el("div");
      const stale = el("div");
      const memory = el("div");
      // Panels are kept by job id, so a newer status changes them in place.
      const panels = new Map();
      let shownIds = null;
      let shownAlerts = null;

      /** Draw one status document into the page. */
      function show(next) {
        asOf.textContent = t("jobs.as_of", { at: next.generated_at });
        const states = ["running", "queued", "paused", "done", "failed", "stopped"];
        summary.replaceChildren(parts.tiles(states.map(function (state) {
          const count = next.jobs.filter(function (j) { return j.state === state; }).length;
          return { value: String(count), label: t("job." + state),
            tone: count ? parts.jobTone({ state: state, failed: 0 }) : "muted" };
        })));
        memory.replaceChildren.apply(memory, memoryLine(next.memory));
        // Activity plan surface 14: the browser's view of the jobs is Activity, in the same order as the editor's
        // Activity tab: running first, then waiting in run order, then ended, newest first.
        const rank = { running: 0, queued: 1, paused: 1 };
        const ordered = next.jobs.slice().sort(function (a, b) {
          const ra = a.state in rank ? rank[a.state] : 2;
          const rb = b.state in rank ? rank[b.state] : 2;
          if (ra !== rb) { return ra - rb; }
          if (ra === 1) { return (Number(a.position) || 0) - (Number(b.position) || 0); }
          return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
        });
        ordered.forEach(function (j) {
          if (panels.has(j.job_id)) {
            panels.get(j.job_id).update(j);
          } else {
            panels.set(j.job_id, parts.jobPanel(j, layer.live));
          }
        });
        // The list is rebuilt only when jobs come, go or move, so panels do not replay their entrance.
        const ids = ordered.map(function (j) { return j.job_id; }).join("\u0000");
        if (ids !== shownIds) {
          shownIds = ids;
          list.replaceChildren.apply(list, ordered.length
            ? ordered.map(function (j) { return panels.get(j.job_id).node; })
            : [ui.message("empty", t("jobs.none"))]);
        }
        const seen = JSON.stringify(next.alerts);
        if (seen !== shownAlerts) {
          shownAlerts = seen;
          if (!next.alerts.length) {
            alerts.replaceChildren(ui.message("ok", t("jobs.no_alerts")));
            return;
          }
          const log = parts.activityLog(t("jobs.alerts"), next.alerts.length);
          next.alerts.forEach(function (a) {
            const tone = a.severity === "error" ? "bad" : (a.severity === "warning" ? "warn" : "info");
            // Alert text is untrusted; the log sets it with textContent.
            log.add([t("alert." + a.severity), a.text, t("fmt.measured_at", { at: a.time || "" })].join(" - "), tone);
          });
          alerts.replaceChildren(log.node);
        }
      }

      show(view);
      // Agent requests wait for a click, so they come first; a static report has no buttons.
      const requests = layer.live ? proposalsCard(layer) : null;
      const node = el("div", null, page.concat([asOf, summary, memory, stale, requests ? requests.node : null,
        el("h2", { class: "group", text: t("jobs.title") }), list, ui.section(t("jobs.alerts"), alerts)]));
      if (layer.live) {
        // Both loops end by themselves once another page replaces this one.
        parts.every(node, ELAPSED_MS, function () {
          panels.forEach(function (panel) { panel.tick(); });
        });
        parts.every(node, JOBS_REFRESH_MS, function () {
          return layer.view("jobs").then(function (next) {
            if (!next || !next.available) {
              throw new Error("unavailable");
            }
            stale.replaceChildren();
            show(next);
            requests.load();
          }).catch(function (err) {
            // Reported (a refresh that keeps failing was invisible in the log); the card shows the note below.
            root.SaropaData.reportFailure("jobs: refresh the job list", err);
            // The older values stay on screen, with a visible note that they are older.
            // Fix (logging task 9): the warning had no fix (style guide 7.11); the sentence under it says what to do.
            stale.replaceChildren(ui.outcome("warn", t("jobs.refresh_failed")),
              el("p", { class: "detail", text: t("logs.refresh_fix") }));
          });
        });
      }
      return node;
    });
  }

  /** PC profile and setup gaps (C14), each value with its measured time. */
  function pc(layer) {
    return layer.view("pc").then(function (view) {
      const page = [header(t("page.pc"))];
      if (!view || view.state === "empty") {
        return el("div", null, page.concat([ui.message("empty", t("pc.empty"))]));
      }
      if (view.state === "error") {
        return el("div", null, page.concat([ui.message("error", t("pc.error"), view.problems.join("; "))]));
      }
      page.push(el("p", { class: "muted", text: t("pc.created", { at: view.created }) }));
      page.push(ui.section(t("pc.gaps"), view.gaps.length ? ui.table(["severity", "gap_id", "detail", "fix"].map(function (k) {
        return { key: k, label: t("col." + k) };
      }), view.gaps.map(function (g) {
        return { severity: ui.badge(g.severity === "error" ? "bad" : (g.severity === "warning" ? "warn" : "info"),
          t("alert." + g.severity)), gap_id: g.gap_id, detail: g.detail, fix: g.fix };
      }), t("pc.gaps")) : ui.message("ok", t("pc.no_gaps"))));
      view.sections.forEach(function (s) {
        const body = [el("p", { class: "muted", text: t("pc.section_meta", { at: s.measured || "", source: s.source || "" }) })];
        if (s.error) {
          body.push(ui.message("error", t("pc.probe_failed"), String(s.error)));
        }
        body.push(ui.table([{ key: "field", label: t("col.field") }, { key: "value", label: t("col.value") }],
          s.rows.map(function (r) {
            // A point-in-time value says when it was true (C14), so it never reads as current.
            // Fix (WS13): a list or object value (GPU devices, volumes) went to ui.table as a cell, which
            // treats any object as a DOM node, so the PC profile page failed to load; it is text now.
            const value = r.point_in_time ? t("pc.point_in_time", { value: ui.valueText(r.value), at: s.measured || "" })
              : ui.valueText(r.value);
            return { field: r.field, value: value };
          }), t("pc.section." + s.name)));
        page.push(ui.section(t("pc.section." + s.name), body));
      });
      return el("div", null, page);
    });
  }

  /** Setup page (C16): each item; a fix button only after its preview, and only for fixable items. */
  function setup(layer) {
    return layer.view("setup").then(function (view) {
      const page = [header(t("page.setup"))];
      if (!view || !view.available) {
        return el("div", null, page.concat([ui.message("empty", t("setup.unavailable"))]));
      }
      view.items.forEach(function (item) {
        // A neutral item (something could not be checked) is gray, never "ok" green.
        const kind = item.neutral ? "muted"
          : { ok: "ok", fixable: "warn", instructions: "bad", unknown: "muted" }[item.state] || "muted";
        const body = [el("p", null, [ui.badge(kind, item.state_label), item.needs_admin ? ui.badge("warn", t("setup.admin")) : null]),
          el("p", { text: item.text })];
        // What the check read, as plain lines under the sentence.
        (item.facts || []).forEach(function (line) { body.push(el("p", { class: "muted", text: line })); });
        if (item.download_bytes !== null) {
          body.push(el("p", { class: "muted", text: t("setup.download", { size: ui.bytes(item.download_bytes) }) }));
        }
        if (item.instructions.length) {
          body.push(el("ol", { class: "list" }, item.instructions.map(function (line) { return el("li", { text: line }); })));
        }
        if (item.fixable) {
          body.push(fixControls(layer, item));
        }
        page.push(ui.section(item.item_id, body, kind));
      });
      return el("div", null, page);
    });
  }

  /** Preview first, then the fix button (WS22: no fix acts without the click, and never before the preview). */
  function fixControls(layer, item) {
    const holder = el("div", { class: "action-result" });
    const previewList = el("ul", { class: "list" }, item.preview.map(function (line) { return el("li", { text: line }); }));
    // Static pages show what the fix would change, with no button.
    if (!layer.live) {
      return el("div", null, [el("p", { class: "muted", text: t("setup.would_change") }), previewList]);
    }
    holder.appendChild(ui.button(t("setup.show_preview"), function () {
      holder.replaceChildren(el("p", { class: "muted", text: t("setup.would_change") }), previewList,
        ui.button(t("setup.apply"), function () {
          holder.appendChild(ui.outcome("busy", t("action.working")));
          layer.act({ kind: "setup.apply", item_id: item.item_id, confirmed_by: "click" }).then(function (res) {
            holder.replaceChildren(ui.outcome(res && res.applied ? "ok" : "bad", res && res.text
              ? res.text : t(res && res.applied ? "setup.done" : "action.failed")));
          }, function (err) { holder.replaceChildren(failed(err, "setup: apply a fix")); })
            // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
            .then(undefined, function (err) { holder.replaceChildren(failed(err, "setup: apply a fix: show the answer")); });
          // Secondary: several setup items can be previewed at once, so none claims the primary.
        }),
        ui.button(t("action.cancel"), function () { holder.replaceChildren(ui.outcome("info", t("action.cancelled"))); }, "secondary"));
    }));
    return holder;
  }

  /** Key scan page (C17): per project and kind; "remove unused" with a preview on live pages. */
  function keyscan(layer, params, meta) {
    return layer.view("keyscan").then(function (view) {
      const page = [header(t("page.keyscan"), meta.generated_at)];
      const state = auditState(meta);
      if (state) {
        return el("div", null, page.concat([state]));
      }
      // Checked and unchecked projects both: an unchecked current project must not fall back to all.
      const names = projectNames(meta, view.projects.map(function (p) { return p.name; }).concat(view.unscanned));
      const chosen = { project: currentProject(names), kind: "" };
      const holder = el("div");

      /** Re-render for the current project and kind filters. */
      function redraw() {
        const blocks = [];
        view.projects.filter(function (p) { return !chosen.project || p.name === chosen.project; }).forEach(function (p) {
          const parts = [el("p", { class: "muted", text: t("keyscan.meta", { files: p.scanned_files === null || p.scanned_files === undefined
            ? t("fmt.unknown") : p.scanned_files, version: p.scanner_version || t("fmt.unknown") }) })];
          view.kinds.filter(function (k) { return !chosen.kind || k === chosen.kind; }).forEach(function (kind) {
            parts.push(el("h3", { text: t("keyscan.kind." + kind, { count: p.counts[kind] }) }));
            parts.push(p.kinds[kind].length ? kindTable(layer, p.name, kind, p.kinds[kind], kind === view.removable_kind)
              : ui.message("ok", t("keyscan.none")));
          });
          blocks.push(ui.section(p.name, parts));
        });
        if (!view.projects.length) {
          blocks.push(ui.message("empty", t("keyscan.no_scans")));
        }
        // With one project chosen, only that project's "not checked" note belongs here.
        const unscanned = view.unscanned.filter(function (n) { return !chosen.project || n === chosen.project; });
        if (unscanned.length) {
          blocks.push(el("p", { class: "muted", text: t("keyscan.unscanned", { list: unscanned.join(", ") }) }));
        }
        holder.replaceChildren.apply(holder, blocks);
      }

      const filters = el("div", { class: "filters" }, [
        ui.select(t("col.project"), [{ value: "", label: t("filter.all") }].concat(names.map(function (n) {
          return { value: n, label: n };
        })), chosen.project, function (v) { chosen.project = v; redraw(); }),
        ui.select(t("col.kind"), [{ value: "", label: t("filter.all") }].concat(view.kinds.map(function (k) {
          return { value: k, label: t("keyscan.kind_name." + k) };
        })), "", function (v) { chosen.kind = v; redraw(); })
      ]);
      redraw();
      return el("div", null, page.concat([filters, holder]));
    });
  }

  /** One C17 kind as a table; unused keys get a tick box and the remove action on live pages. */
  function kindTable(layer, projectName, kind, rows, removable) {
    const keys = Object.keys(rows[0]).filter(function (k) { return typeof rows[0][k] !== "object"; });
    const picked = new Set();
    const columns = (removable && layer.live ? [{ key: "pick", label: t("col.pick") }] : []).concat(keys.map(function (k) {
      return { key: k, label: t("col." + k), numeric: k === "line" };
    }));
    const table = ui.table(columns, rows.map(function (r) {
      const row = {};
      keys.forEach(function (k) { row[k] = r[k] === undefined ? "" : String(r[k]); });
      if (removable && layer.live) {
        row.pick = el("input", { type: "checkbox", "aria-label": t("keyscan.pick", { key: r.key }), on: { change: function (e) {
          if (e.target.checked) { picked.add(r.key); } else { picked.delete(r.key); }
        } } });
      }
      return row;
    }), t("keyscan.kind_name." + kind));
    // Only unused keys can be removed, only on live pages, and only after a preview (WS23 task 4).
    if (!removable || !layer.live) {
      return table;
    }
    const holder = el("div", { class: "action-result" });
    const start = ui.button(t("keyscan.preview_remove"), function () {
      if (!picked.size) {
        holder.replaceChildren(ui.outcome("bad", t("keyscan.pick_first")));
        return;
      }
      const chosen = Array.from(picked).sort();
      layer.act({ kind: "keyscan.preview_remove", project: projectName, keys: chosen }).then(function (preview) {
        const lines = (preview && preview.lines) || [];
        holder.replaceChildren(el("p", { class: "muted", text: t("keyscan.would_remove", { count: chosen.length }) }),
          el("ul", { class: "list" }, lines.map(function (l) { return el("li", { text: l }); })),
          ui.button(t("keyscan.remove"), function () {
            layer.act({ kind: "keyscan.remove", project: projectName, keys: chosen }).then(function (res) {
              const sources = (res && res.source_edits) || [];
              // The removal is a job in the line now: say so, link there, and keep what was not checked.
              holder.replaceChildren.apply(holder, [ui.outcome("ok", t("keyscan.queued", { count: chosen.length })),
                ui.link(["jobs"], t("jobs.open_activity"))]
                .concat(res && res.text ? [el("p", { class: "muted", text: res.text })] : [])
                .concat(sources.length ? [el("p", { class: "muted", text: t("keyscan.source_edits") }),
                  el("ul", { class: "list" }, sources.map(function (f) { return el("li", { text: f }); }))] : []));
            }, function (err) { holder.replaceChildren(failed(err, "keyscan: remove unused keys")); })
              // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
              .then(undefined, function (err) { holder.replaceChildren(failed(err, "keyscan: remove unused keys: show the answer")); });
          }),  // blue default: the confirm step is the forward action; "danger" has no look (style guide 5.2)
          ui.button(t("action.cancel"), function () { holder.replaceChildren(ui.outcome("info", t("action.cancelled"))); }, "secondary"));
      }, function (err) { holder.replaceChildren(failed(err, "keyscan: preview the removal")); })
        // A throw while drawing the answer lands here too, so the card shows it instead of staying on "working".
        .then(undefined, function (err) { holder.replaceChildren(failed(err, "keyscan: preview the removal: show the answer")); });
    });
    return el("div", null, [table, start, holder]);
  }

  // ---- Logs (owner: "log everything to \reports\ dated folder and files. those logs should be surfaced
  // in the web views") ----

  // How often an open log that is still running reads its new text.
  const LOG_TAIL_MS = 2000;
  // How often the list itself is read again, so a new run's log and a finished run's outcome appear.
  const LOGS_REFRESH_MS = 5000;
  // A log's outcome (log_layout.describe) to its status tone: failed red, done green, running blue.
  // "stopped" was a person's own Stop and "ended" means the process closed without writing a result (a
  // server log once its starter exits ends this way too), so both are neutral facts, never warnings.
  const LOG_TONES = { done: "ok", failed: "bad", running: "info", stopped: "muted", ended: "muted",
    unknown: "muted" };
  // The filter choices of the list: every log, or only the ones a person is looking for.
  const LOG_FILTERS = ["failed", "running"];

  /** The word for a log's outcome; an outcome the catalog does not know reads as "no result recorded". */
  function logOutcome(outcome) {
    return t("logs.outcome." + (Object.prototype.hasOwnProperty.call(LOG_TONES, outcome) ? outcome : "unknown"));
  }

  /** The status tone of a log's outcome; anything unrecognized is neutral gray (style guide 5.4). */
  function logTone(outcome) {
    return LOG_TONES[outcome] || "muted";
  }

  /**
   * The reader of one log, opened in place under its row (task 9: "click to read in place").
   * It reads the newest part first, then, while the log's outcome is "running", the new text every
   * LOG_TAIL_MS. Only the listing's id goes to the helper, never a path (logs_view.read refuses any
   * other id). onInfo receives each answer so the row's badge follows the log's outcome.
   */
  function logReader(layer, row, onInfo) {
    const text = el("pre", { class: "log-text", tabindex: "0", "aria-label": t("logs.text_label", { name: row.name }) });
    const note = el("div", { class: "action-result" });
    // Says the top of a long log is not shown; empty (and hidden by CSS) for a log read whole.
    const cutNote = el("p", { class: "log-path" });
    const node = el("div", { class: "log-reader" }, [
      el("p", { class: "log-path", text: t("logs.path", { path: row.path }), dataset: { anchor: "log-path" } }), note, cutNote, text
    ]);
    let offset = 0;
    // True until an answer says the log is no longer running; the first read always happens.
    let following = true;
    // One read at a time: a slow answer must not be appended twice by the next tick.
    let busy = false;

    /** The line above the text: following, the cause of a failure with its fix, or nothing. */
    function describe(got) {
      const lines = [];
      if (got.outcome === "running") {
        lines.push(ui.outcome("busy", t("logs.following")));
      } else if (got.outcome === "failed") {
        // A failed log is red, so its fix is said in the same place (style guide 7.11). The cause is
        // already on the row just above, so it is not repeated here (one fact once per card).
        lines.push(el("p", { class: "detail", text: t("logs.failed_fix") }));
      }
      if (!text.textContent) {
        lines.push(el("p", { class: "muted", text: t("logs.empty_file") }));
      }
      note.replaceChildren.apply(note, lines);
    }

    /** Read the text after the current offset and append it; called on open and on every tail tick. */
    function read() {
      if (busy || !following) {
        return Promise.resolve();
      }
      busy = true;
      return layer.view("log", { id: row.id, offset: String(offset) }).then(function (got) {
        busy = false;
        // A static report has no logs view; say where logs can be read instead of drawing nothing.
        if (!got) {
          following = false;
          note.replaceChildren(ui.message("empty", t("logs.static")));
          return;
        }
        // The first read shows only the newest part of a long log; say so, so nothing looks lost.
        if (offset === 0 && got.cut) {
          cutNote.replaceChildren.apply(cutNote, ui.rich(t("logs.cut")));
        }
        // Follow the end only when the reader is already at the end, so scrolling back is not interrupted.
        const atEnd = text.scrollTop + text.clientHeight >= text.scrollHeight - 4;
        if (got.text) {
          // A text node: log text is untrusted and never parsed as markup.
          text.appendChild(root.document.createTextNode(got.text));
        }
        offset = got.offset;
        following = got.outcome === "running";
        if (atEnd) {
          text.scrollTop = text.scrollHeight;
        }
        describe(got);
        onInfo(got);
      }).then(undefined, function (err) {
        // Covers a refused read and a throw while drawing it (the old second argument missed the latter).
        root.SaropaData.reportFailure("logs: read the log text", err);
        busy = false;
        following = false;
        // A read that failed says why (the helper's problems) and offers the one action that can clear it.
        const again = ui.button(t("logs.read_again"), function () {
          following = true;
          note.replaceChildren(ui.outcome("busy", t("state.loading")));
          read();
        }, "secondary");
        note.replaceChildren.apply(note, [ui.outcome("bad", t("logs.read_failed"))]
          .concat(refusedLines(err && err.problems)).concat([again]));
      });
    }

    read();
    // The loop ends by itself once the reader is closed or another page replaces this one.
    parts.every(node, LOG_TAIL_MS, read);
    return node;
  }

  /**
   * One row of the list: the outcome mark and word, what ran, its project, when it started and its size.
   * The head is a button that opens the reader under the row; update() moves the row to a newer listing.
   */
  function logRow(layer, row) {
    let current = row;
    const badge = el("span");
    const what = el("span", { class: "log-what" });
    const project = el("span", { class: "muted" });
    const started = el("span", { class: "muted" });
    const size = el("span", { class: "muted" });
    const cause = el("p", { class: "log-cause" });
    // The shared native list-item look (style guide 5.2: a list item is .list-btn), laid out as a row by .log-head.
    const head = el("button", { type: "button", class: "list-btn", "aria-expanded": "false" },
      [badge, what, project, started, size]);
    head.classList.add("log-head");
    const node = el("li", { class: "log-row" }, [head, cause]);
    let reader = null;

    /** Put the current listing row into the row's nodes; the outcome may change while a log runs. */
    function draw() {
      const tone = logTone(current.outcome);
      node.className = ["log-row", "tone-" + tone, current.outcome === "running" ? "log-running" : ""].join(" ").trim();
      badge.className = "badge badge-" + tone;
      badge.textContent = logOutcome(current.outcome);
      what.textContent = current.what || current.name;
      project.textContent = current.project || "";
      started.textContent = ui.clock(current.at);
      size.textContent = ui.kb(current.size);
      // A failed row names its cause right in the list, so the reason is visible without opening it, and
      // says how to read more (a red row always carries what to do, style guide 7.11).
      if (current.outcome !== "failed") {
        cause.textContent = "";
      } else {
        cause.textContent = current.cause ? t("logs.cause", { cause: current.cause }) : t("logs.failed_open");
      }
    }

    /** Open or close the reader under this row. */
    function toggle() {
      if (reader) {
        reader.remove();
        reader = null;
        head.setAttribute("aria-expanded", "false");
        return;
      }
      reader = logReader(layer, current, function (got) {
        // The reader's answer is newer than the list's, so the row's badge follows it.
        current = Object.assign({}, current, { outcome: got.outcome, cause: got.cause, size: got.size });
        draw();
      });
      node.appendChild(reader);
      head.setAttribute("aria-expanded", "true");
    }

    head.addEventListener("click", ui.guard("logs: open or close a log row", toggle, head));
    draw();
    return {
      node: node, toggle: toggle,
      update: function (next) { current = next; draw(); }
    };
  }

  /**
   * Logs page: every log of the dated reports folders (the helper's, each run's, the engines'), newest
   * first; a click reads one in place. Live only: a static report has no log files to read.
   */
  function logs(layer, params) {
    const page = [header(t("page.logs"))];
    // A static report cannot read files; say where logs can be read rather than showing an empty list.
    if (!layer.live) {
      return Promise.resolve(el("div", null, page.concat([ui.message("empty", t("logs.static"))])));
    }
    return layer.view("logs").then(function (view) {
      if (!view) {
        return el("div", null, page.concat([ui.message("empty", t("logs.static"))]));
      }
      const list = el("ul", { class: "log-list", "aria-label": t("page.logs"), dataset: { anchor: "log-list" } });
      const stale = el("div");
      const rows = new Map();
      const chosen = { filter: "" };
      let latest = view;

      /** Draw the newest listing: rows kept by id, so an open reader stays open while the list moves. */
      function show(next) {
        latest = next;
        const wanted = next.logs.filter(function (r) { return !chosen.filter || r.outcome === chosen.filter; });
        wanted.forEach(function (r) {
          if (rows.has(r.id)) {
            rows.get(r.id).update(r);
          } else {
            rows.set(r.id, logRow(layer, r));
          }
        });
        if (!next.logs.length) {
          // Empty: say where logs will appear (task 9), as neutral information.
          list.replaceChildren(el("li", null, [ui.message("empty", t("logs.none", { folder: next.hub_folder }))]));
          return;
        }
        if (!wanted.length) {
          // A filter that hides every row says so and names the way out (style guide 4: empty lists).
          list.replaceChildren(el("li", null, [ui.message("empty", t("logs.none_match"))]));
          return;
        }
        list.replaceChildren.apply(list, wanted.map(function (r) { return rows.get(r.id).node; }));
      }

      const filter = ui.select(t("logs.filter"), [{ value: "", label: t("filter.all") }].concat(LOG_FILTERS.map(function (f) {
        return { value: f, label: t("logs.filter." + f) };
      })), "", function (v) { chosen.filter = v; show(latest); });

      show(view);
      // A link from a job (#/logs/<id>) opens that log right away.
      const opened = params && params[0] ? rows.get(params[0]) : null;
      if (opened) {
        opened.toggle();
      }
      const node = el("div", null, page.concat([
        el("p", { class: "muted", text: t("logs.intro") }), el("div", { class: "filters" }, [filter]), stale, list
      ]));
      parts.every(node, LOGS_REFRESH_MS, function () {
        return layer.view("logs").then(function (next) {
          if (!next) {
            throw new Error("unavailable");
          }
          stale.replaceChildren();
          show(next);
        }).catch(function (err) {
          // Reported so a refresh that keeps failing leaves an entry; the note below is what the person sees.
          root.SaropaData.reportFailure("logs: refresh the log list", err);
          // The older rows stay, with a note that they are older and what to do about it (style guide 7.11).
          stale.replaceChildren(ui.outcome("warn", t("logs.refresh_failed")),
            el("p", { class: "detail", text: t("logs.refresh_fix") }));
        });
      });
      if (params && params[0] && !opened) {
        // The linked log is no longer among the newest: say so, and the list below is the way on.
        stale.replaceChildren(ui.message("empty", t("logs.not_listed")));
      }
      return node;
    });
  }

  // Route name to page function; the navigation lists these in this order.
  root.SaropaPages = {
    routes: {
      overview: overview, project: project, language: language, findings: findings, levels: levelsPage,
      models: models, config: config, jobs: jobs, pc: pc, setup: setup, keyscan: keyscan, logs: logs
    },
    nav: ["overview", "findings", "levels", "keyscan", "models", "config", "jobs", "logs", "pc", "setup"],
    // The shell names the current project under its heading with the same rule the filters use.
    current: currentProject,
    globMatch: globMatch
  };
})(typeof window !== "undefined" ? window : globalThis);
