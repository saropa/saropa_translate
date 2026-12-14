/*
 * The live plural and placeholder preview (WOW 5; contract C-D render). A tab mounts it under a
 * translation's edit field (Problems, Review). It shows the translation filled in with sample
 * values once per plural form the language needs ("1 Kontakt", "2 Kontakte"), marks a missing or
 * broken form in red, says what happened to each placeholder, and updates while the user types.
 *
 *   const preview = SaropaPluralPreview.create(ctx, {locale, english, value, samples?, delay?});
 *   node.appendChild(preview.node);
 *   preview.update({value: newText});   // merged into the last spec; debounced
 *   preview.destroy();
 *
 * ctx is the tab's context from host.js: the preview calls ctx.service("render", request) and uses
 * ctx.kit for icons and the skeleton. Every word comes from strings/pluralPreview.en.json.
 *
 * Rules kept (style guide): text goes in with textContent only; no style attribute; colors only
 * through css classes; rows are updated in place (keyed by form) so the list never flashes; the last
 * result stays visible while the next one is made; a reply for an older text is dropped.
 */
(function (root) {
  "use strict";

  const i18n = root.SaropaI18n;
  // Typing pauses this long before a request goes out, so a fast typist sends one request, not ten.
  const DEFAULT_DELAY_MS = 150;
  // Plural category names CLDR uses; anything else from the reply is an exact "=N" selector.
  const CATEGORIES = ["zero", "one", "two", "few", "many", "other"];
  // Status -> [codicon, tone, string key]. Missing and broken are both red (WOW plan 5).
  const STATUS = {
    ok: ["pass", "ok", "pluralPreview.status.ok"],
    missing: ["circle-slash", "bad", "pluralPreview.status.missing"],
    wrong: ["error", "bad", "pluralPreview.status.wrong"]
  };
  // Placeholder status -> [tone, string key]. Lost and renamed break the app; extra is a warning.
  const MARKS = {
    ok: ["ok", "pluralPreview.placeholder.ok"],
    lost: ["bad", "pluralPreview.placeholder.lost"],
    renamed: ["bad", "pluralPreview.placeholder.renamed"],
    extra: ["warn", "pluralPreview.placeholder.extra"]
  };
  // Validator check ids -> plain problem line. A prefix ends with "."; the first match wins.
  const PROBLEMS = [
    ["empty", "pluralPreview.problem.empty"],
    ["icu.categories_extra", "pluralPreview.problem.extra_form"],
    ["icu.categories", "pluralPreview.problem.forms_missing"],
    ["icu.hash_count", "pluralPreview.problem.number"],
    // Listed before the "icu." prefix, which would call this a layout difference.
    ["icu.selector_overlap", "pluralPreview.problem.same_form"],
    // Also before "icu.": an "=N" text the app shows for other numbers too, with its own fix.
    ["icu.exact_form_shared", "pluralPreview.problem.exact_shared"],
    ["icu.", "pluralPreview.problem.structure"],
    ["parity.", "pluralPreview.problem.placeholders"],
    ["brace.", "pluralPreview.problem.placeholders"],
    ["dnt.count", "pluralPreview.problem.kept_word"],
    ["english.leftover", "pluralPreview.problem.english_left"],
    ["script.wrong", "pluralPreview.problem.alphabet"],
    ["length.ratio", "pluralPreview.problem.length"],
    ["loop.repeat", "pluralPreview.problem.repeats"],
    // The two broken forms of the same fault read the same.
    ["loop.echo", "pluralPreview.problem.repeats"],
    ["loop.run", "pluralPreview.problem.repeats"],
    ["loop.adjacent", "pluralPreview.problem.repeats"]
  ];
  // Error reason keys from the reply -> the screen's own line.
  const REASONS = {
    "render.error.bad_request": "pluralPreview.error.bad_request",
    "render.error.english_unreadable": "pluralPreview.error.english_unreadable"
  };

  /** A string from the merged catalog. */
  function t(key, params) {
    return i18n.t(key, params);
  }

  /** The visible name of one form: "One", "Few", or "Exactly 0" for an "=0" selector. */
  function formLabel(category) {
    if (CATEGORIES.indexOf(category) >= 0) {
      return t("pluralPreview.form." + category);
    }
    // Anything else is "=N": the app shows it only for exactly that number.
    return t("pluralPreview.form.exact", { number: String(category).replace(/^=/, "") });
  }

  /** The plain line for one finding; unknown checks fall back by how serious they are. */
  function problemKey(found) {
    const id = String((found && found.check_id) || "");
    for (let i = 0; i < PROBLEMS.length; i += 1) {
      const pattern = PROBLEMS[i][0];
      // A pattern ending in "." is a family prefix; anything else must match the whole id.
      if (pattern.charAt(pattern.length - 1) === "." ? id.indexOf(pattern) === 0 : id === pattern) {
        return PROBLEMS[i][1];
      }
    }
    return found && found.severity === "hard" ? "pluralPreview.problem.other_broken" : "pluralPreview.problem.other_warning";
  }

  /** True when two specs ask for the same reply (no request needed). */
  function sameRequest(a, b) {
    return Boolean(a && b) && a.locale === b.locale && a.english === b.english && a.value === b.value &&
      JSON.stringify(a.samples || {}) === JSON.stringify(b.samples || {}) && a.profile === b.profile;
  }

  /**
   * Build one preview. spec: {locale, english, value, samples?, profile?, delay?}. Returns
   * {node, update(partialSpec), destroy(), reply()} where reply() is the last reply shown (for tests
   * and for a tab that wants to say "fix the red forms first").
   */
  function create(ctx, spec) {
    const kit = ctx.kit;
    const el = kit.el;
    let current = Object.assign({ samples: {} }, spec || {});
    let shownFor = null;
    let lastReply = null;
    let seq = 0;
    let timer = null;
    let destroyed = false;
    const rows = {};

    const status = el("p", { class: "pp-status", role: "status" });
    const list = el("ul", { class: "pp-forms", "aria-label": t("pluralPreview.forms_label") });
    const marks = el("div", { class: "pp-marks", hidden: true });
    const problems = el("ul", { class: "pp-problems", hidden: true });
    const skeleton = kit.skeleton("list", 2);
    // The fix of a preview that could not be made: ask again. Hidden unless the request itself failed.
    const retry = kit.button({ label: t("pluralPreview.retry"), kind: "secondary", busyOnClick: false, onClick: function () {
      // Forget the last request, or an unchanged text would not be sent a second time.
      shownFor = null;
      send();
    } });
    retry.hidden = true;
    const node = el("section", { class: "pp", "aria-label": t("pluralPreview.title") }, [
      el("h3", { class: "pp-title" }, [kit.icon("preview"), el("span", { text: t("pluralPreview.title") })]),
      status, retry, skeleton, list, marks, problems
    ]);
    // The text is in the target language: say so, so screen readers and fonts pick it up.
    function textNode(text) {
      return el("bdi", { class: "pp-text", dir: "auto", lang: current.locale || null, text: text });
    }

    /** Show "updating" without hiding the last result (style guide 4: rechecking). */
    function busy(on) {
      node.classList.toggle("is-updating", on);
      // Only the first request has nothing to show yet; later ones keep the old rows in view.
      if (on && lastReply === null) {
        status.textContent = t("pluralPreview.updating");
      }
    }

    /** One form row, created once per form and then only changed. */
    function row(form) {
      const key = form.category || "_plain";
      let entry = rows[key];
      if (!entry) {
        const icon = el("span", { class: "pp-icon" });
        const label = el("span", { class: "pp-label" });
        const sample = el("span", { class: "pp-sample" });
        const word = el("span", { class: "pp-word" });
        const body = el("span", { class: "pp-body" });
        const li = el("li", { class: "pp-form", dataset: { form: key } }, [icon, el("span", { class: "pp-head" }, [label, sample]), body, word]);
        entry = rows[key] = { li: li, icon: icon, label: label, sample: sample, body: body, word: word, text: null, status: null };
      }
      const look = STATUS[form.status] || STATUS.wrong;
      // Change only what changed, so the row does not flash on every keystroke.
      if (entry.status !== form.status) {
        entry.icon.textContent = "";
        entry.icon.appendChild(kit.icon(look[0], { tone: look[1] }));
        entry.word.textContent = t(look[2]);
        entry.li.className = "pp-form tone-" + look[1] + (form.status === "ok" ? "" : " is-problem");
        entry.status = form.status;
      }
      entry.label.textContent = form.category ? formLabel(form.category) : "";
      entry.sample.textContent = form.category ? t("pluralPreview.form.sample", { sample: form.sample }) : "";
      entry.li.classList.toggle("is-plain", !form.category);
      if (entry.text !== form.text) {
        entry.body.textContent = "";
        // An empty text is shown as a gray word, never as a blank row.
        entry.body.appendChild(form.text ? textNode(form.text) : el("span", { class: "pp-empty", text: t("pluralPreview.empty_text") }));
        entry.text = form.text;
      }
      return entry.li;
    }

    /** Put the forms in reply order; rows no longer in the reply are removed. */
    function paintForms(forms) {
      const keep = {};
      forms.forEach(function (form, index) {
        const li = row(form);
        keep[form.category || "_plain"] = true;
        // Insert or move only when the row is not already at its place.
        if (list.children[index] !== li) {
          list.insertBefore(li, list.children[index] || null);
        }
      });
      Object.keys(rows).forEach(function (key) {
        if (!keep[key]) {
          if (rows[key].li.parentNode) { rows[key].li.parentNode.removeChild(rows[key].li); }
          delete rows[key];
        }
      });
    }

    /** Placeholder chips: "{name}" and what happened to it. Hidden when the text has none. */
    function paintMarks(items) {
      marks.textContent = "";
      marks.hidden = !items.length;
      if (!items.length) { return; }
      marks.appendChild(el("span", { class: "pp-marks-label", text: t("pluralPreview.placeholders_label") }));
      items.forEach(function (mark) {
        const look = MARKS[mark.status] || MARKS.lost;
        marks.appendChild(el("span", { class: "pp-mark tone-" + look[0] }, [
          kit.icon(look[0] === "ok" ? "pass" : (look[0] === "warn" ? "warning" : "error"), { tone: look[0] }),
          el("code", { text: mark.name }),
          el("span", { text: t(look[1]) })
        ]));
      });
    }

    /** One plain line per kind of problem, broken ones first. */
    function paintProblems(findings) {
      problems.textContent = "";
      const seen = {};
      const lines = [];
      findings.forEach(function (found) {
        const key = problemKey(found);
        // Several findings of one family read as one line.
        if (seen[key]) { return; }
        seen[key] = true;
        lines.push({ key: key, tone: found.severity === "hard" ? "bad" : "warn" });
      });
      lines.sort(function (a, b) { return (a.tone === "bad" ? 0 : 1) - (b.tone === "bad" ? 0 : 1); });
      problems.hidden = !lines.length;
      lines.forEach(function (line) {
        problems.appendChild(el("li", { class: "pp-problem tone-" + line.tone }, [
          kit.icon(line.tone === "bad" ? "error" : "warning", { tone: line.tone }), el("span", { text: t(line.key) })]));
      });
    }

    /** The one-line summary above the forms: all fine, or how many forms need a fix. */
    function paintSummary(forms) {
      const bad = forms.filter(function (form) { return form.status !== "ok"; }).length;
      status.className = "pp-status tone-" + (bad ? "bad" : "ok");
      status.textContent = bad ? kit.tp("pluralPreview.summary.bad", bad) : t("pluralPreview.summary.ok");
    }

    /** A failed preview: one plain line; the last good rows stay below (style guide 4). */
    function paintError(key, again) {
      status.className = "pp-status tone-bad";
      status.textContent = t(key);
      // Only a request that did not get through can succeed on a second try; a bad text needs editing.
      retry.hidden = !again;
    }

    /** Draw one contract reply. */
    function show(reply) {
      skeleton.hidden = true;
      if (!reply || reply.ok !== true) {
        const reason = reply && reply.error && reply.error.reason_key;
        paintError(REASONS[reason] || "pluralPreview.error.failed", !REASONS[reason]);
        return;
      }
      lastReply = reply;
      retry.hidden = true;
      const forms = Array.isArray(reply.forms) ? reply.forms : [];
      paintForms(forms);
      paintMarks(Array.isArray(reply.placeholders) ? reply.placeholders : []);
      paintProblems(Array.isArray(reply.findings) ? reply.findings : []);
      paintSummary(forms);
    }

    /** Send the current spec; a reply for an older one is dropped. */
    function send() {
      timer = null;
      if (destroyed || sameRequest(current, shownFor)) { return; }
      const mine = ++seq;
      const asked = Object.assign({}, current);
      busy(true);
      const request = { id: mine, op: "forms", locale: asked.locale, english: asked.english, value: asked.value,
        samples: asked.samples || {} };
      // The profile is optional in the contract; it is sent only when the tab named one.
      if (asked.profile) { request.profile = asked.profile; }
      // Every way this request can fail ends in the preview's own error line with Try Preview Again: the service
      // refusing, the reply being unreadable (show throwing) and the call itself throwing. All are reported.
      const failed = function (err) {
        if (kit && kit.reportError) { kit.reportError("plural preview: ask the render service", err); }
        if (destroyed || mine !== seq) { return; }
        busy(false);
        skeleton.hidden = true;
        paintError("pluralPreview.error.unavailable", true);
      };
      try {
        ctx.service("render", request).then(function (reply) {
          if (destroyed || mine !== seq) { return; }
          shownFor = asked;
          busy(false);
          show(reply);
        }).then(undefined, failed);
      } catch (err) {
        failed(err);
      }
    }

    /** Wait for a pause in typing, then send. delay 0 sends at once (tests, first show). */
    function schedule() {
      const delay = typeof current.delay === "number" ? current.delay : DEFAULT_DELAY_MS;
      if (timer !== null && typeof root.clearTimeout === "function") { root.clearTimeout(timer); }
      timer = null;
      if (delay <= 0 || typeof root.setTimeout !== "function") {
        send();
        return;
      }
      // The typing pause ends here; a throw in send is reported and shown on the preview's own line.
      timer = root.setTimeout(function () {
        try { send(); } catch (err) {
          if (kit && kit.reportError) { kit.reportError("plural preview: send after typing pause", err); }
          busy(false);
          skeleton.hidden = true;
          paintError("pluralPreview.error.unavailable", true);
        }
      }, delay);
    }

    // The first preview goes out at once: nothing is being typed yet.
    send();

    return {
      node: node,
      /** Merge a partial spec ({value} while typing) and preview it after a pause. */
      update: function (next) {
        current = Object.assign({}, current, next || {});
        schedule();
      },
      /** Stop: no request goes out and no late reply is drawn. */
      destroy: function () {
        destroyed = true;
        if (timer !== null && typeof root.clearTimeout === "function") { root.clearTimeout(timer); }
        timer = null;
        if (node.parentNode) { node.parentNode.removeChild(node); }
      },
      /** The reply on screen, or null before the first one. */
      reply: function () { return lastReply; }
    };
  }

  root.SaropaPluralPreview = { ready: true, create: create, formLabel: formLabel, problemKey: problemKey };
})(typeof window !== "undefined" ? window : globalThis);
