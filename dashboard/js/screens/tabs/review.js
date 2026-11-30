/*
 * Run > Review (plan 5.4, 5.5, 7.8; WOW 4): every translation that needs a person's eye, in one list
 * that fills itself. The extension side is extension/src/screens/tabs/review.ts; this file only draws
 * its view model and sends back what the user did.
 *
 * Layout, top to bottom (one primary button, style guide 2):
 *   the headline (what waits, when it was checked) or the first-check skeleton, the failure card or
 *   the not-available card; the approval line when writes to the project are not approved; a notice
 *   line; the inline confirmation bar; the chips with counts; the action bar (model picker, the one
 *   primary button, bulk buttons for ticked rows); the list grouped by language (tick a row or a whole
 *   language); the other actions as links (Mark English Changed, Import Corrections, Export for a
 *   Translator).
 *
 * Nothing is redrawn whole: the parts are made once in mount() and moved in update(), and row content
 * is reused while a row is unchanged, so a text being edited keeps its caret and the kit's rows slide
 * out when an action removes them.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const tp = kit.tp;
  const el = kit.el;

  // The chips that need action: their primary button redoes (or keeps, for redone texts).
  const REDO_CHIPS = ["held_back", "english_changed", "old_engine"];
  const ACTION_CHIPS = REDO_CHIPS.concat(["redone"]);

  /** The page language for language names. */
  function lang() {
    return root.document.documentElement.getAttribute("lang") || "en";
  }

  /** A language's name in the reader's language ("German"); the code when the runtime has none. */
  function languageName(code) {
    try {
      return new Intl.DisplayNames([lang()], { type: "language" }).of(code) || code;
    } catch (_err) {
      // An odd tag ("x-pseudo") has no name; its code is still a useful label.
      return code;
    }
  }

  /** A model's plain name with its version and size ("Qwen 3.5, 9B"), from the parts the extension sends. */
  function modelName(p) {
    if (!p) {
      return t("review.made.unknown");
    }
    if (p.version && p.size) {
      return t("review.model.name_version_size", { name: p.name, version: p.version, size: p.size });
    }
    if (p.version) {
      return t("review.model.name_version", { name: p.name, version: p.version });
    }
    return p.size ? t("review.model.name_size", { name: p.name, size: p.size }) : p.name;
  }

  /** "Made by ..." for a row (old records that only say "qwen" read "Qwen, version unknown"). */
  function madeByText(m) {
    // "Made by unknown" read as an error; a record without a maker says exactly that.
    if (!m) {
      return t("review.made.not_recorded");
    }
    if (m.kind === "qwen_unknown") {
      return t("review.made.by", { who: t("review.made.qwen_unknown") });
    }
    if (m.kind === "model") {
      return t("review.made.by", { who: modelName(m.model) });
    }
    const key = "review.engine." + m.engine;
    return m.engine !== "unknown" && i18n.has(key) ? t("review.made.by", { who: t(key) }) : t("review.made.not_recorded");
  }

  /**
   * The placeholder names of a text ("{count}", and the name of "{count, plural, ...}"), top level
   * only. The same reading as reviewModel.placeholders, so the warning while typing matches the check.
   */
  function placeholders(text) {
    const names = [];
    let depth = 0;
    for (let i = 0; i < text.length; i += 1) {
      if (text[i] === "{") {
        if (depth === 0) {
          const m = /^\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]/.exec(text.slice(i));
          if (m && names.indexOf(m[1]) < 0) { names.push(m[1]); }
        }
        depth += 1;
      } else if (text[i] === "}" && depth > 0) {
        depth -= 1;
      }
    }
    return names;
  }

  /** The status level and word of a row within the chip on screen. */
  function rowLevel(chip) {
    if (chip === "held_back") { return { level: "problem", word: t("review.word.held_back") }; }
    if (chip === "approved") { return { level: "ok", word: t("review.word.approved") }; }
    if (chip === "locked") { return { level: "ok", word: t("review.word.locked") }; }
    return { level: "attention", word: t("review.word." + chip) };
  }

  /** The status tone of a chip: red for held-back texts, yellow for others waiting, none otherwise. */
  function chipTone(id, count) {
    // An empty group is not a result: a row of green "OK" chips hid which groups held texts.
    if (ACTION_CHIPS.indexOf(id) < 0 || !count) {
      return null;
    }
    return id === "held_back" ? "bad" : "warn";
  }

  /** The tab, made once per mount. */
  function create() {
    let ctx = null;
    let state = null;
    let chip = null;
    let model = null;
    let editing = null;
    let confirmId = null;
    const contents = {};
    const p = {};

    /** Remember the chip on screen, so the tab opens on it next time. */
    function remember() {
      ctx.ui.set({ chip: chip });
    }

    /** The rows of the chip on screen. */
    function chipRows() {
      return (state && state.rows || []).filter(function (r) { return r.chips.indexOf(chip) >= 0; });
    }

    /** The count of the chip on screen (the whole count, rows not sent included). */
    function chipCount() {
      const c = (state && state.chips || []).find(function (x) { return x.id === chip; });
      return c ? c.count : 0;
    }

    /** The ticked row ids, or none (an action then covers every row of the chip). */
    function picked() {
      return p.list ? p.list.selected() : [];
    }

    /** How many texts an action covers: the ticked rows, or the whole chip. */
    function coverCount() {
      const ids = picked();
      return ids.length || chipCount();
    }

    /** Send one op for the chip, the ticked rows (or one row), and the model when it is a redo. */
    function act(op, ids, extra) {
      ctx.op(op, Object.assign({ chip: chip, ids: ids || picked() }, extra || {}));
    }

    // ---------------------------------------------------------------- parts made once

    /** Build every part of the tab, empty; update() fills them. */
    function build(node) {
      p.holder = el("div", { class: "kit-tab review-tab" });
      p.top = el("div", { class: "review-top" });
      p.approval = el("div", { class: "review-approval", hidden: true });
      p.notice = el("div", { class: "review-notice", role: "status", hidden: true });
      p.confirm = el("div", { class: "review-confirm" });
      p.body = el("div", { class: "review-body", hidden: true });
      p.chips = kit.chips({ label: t("review.chips.label"), items: [], onSelect: function (id) {
        chip = id;
        remember();
        editing = null;
        drawList(true);
        drawActions();
      } });
      p.modelBox = el("label", { class: "review-model", hidden: true });
      p.modelSelect = el("select", { class: "review-model-select" });
      p.modelSelect.addEventListener("change", function () { model = p.modelSelect.value || null; });
      kit.append(p.modelBox, [el("span", { class: "review-model-label", text: t("review.model.label") }), p.modelSelect]);
      p.primary = kit.primary("", function () { primaryClick(); });
      p.bulk = el("div", { class: "review-bulk", role: "group", "aria-label": t("review.bulk.label") });
      p.actions = el("div", { class: "kit-actions review-actions" }, [p.modelBox, p.primary, p.bulk]);
      // One line saying what the group on screen holds, so "Locked" and the rest need no documentation.
      p.hint = el("p", { class: "kit-muted review-chip-hint" });
      p.hidden = el("p", { class: "kit-muted review-hidden", hidden: true });
      p.emptyText = el("p");
      p.emptyLink = kit.button({ label: "", kind: "link", onClick: function () {
        const next = state && state.defaultChip;
        if (next) {
          chip = next;
          remember();
          drawList(true);
          drawActions();
        }
      } });
      p.empty = el("div", { class: "kit-empty", role: "status" }, [p.emptyText, p.emptyLink]);
      p.list = kit.groupedList({ label: t("review.list.label"), selectable: true, groups: [], empty: p.empty,
        onSelect: function () { drawActions(); } });
      p.more = el("div", { class: "review-more" });
      p.mark = kit.button({ label: "", kind: "link", icon: "history", onClick: function () { ctx.op("markChanged", null); } });
      p.importBtn = kit.button({ label: t("review.more.import"), kind: "link", icon: "cloud-download",
        onClick: function () { ctx.op("import", null); } });
      p.exportBtn = kit.button({ label: t("review.more.export"), kind: "link", icon: "export",
        onClick: function () { act("export"); } });
      kit.append(p.more, [p.mark, p.importBtn, p.exportBtn]);
      kit.append(p.body, [p.chips.node, p.hint, p.actions, p.hidden, p.list.node, p.more]);
      kit.append(p.holder, [p.top, p.notice, p.confirm, p.body]);
      node.appendChild(p.holder);
    }

    // ---------------------------------------------------------------- the top: the seven states

    /** The top area for the state: skeleton, not available, failure, or the headline. */
    function drawTop() {
      p.top.replaceChildren();
      if (state.status === "not_checked") {
        p.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        p.top.appendChild(p.first.node);
        return;
      }
      p.first = null;
      if (state.status === "unavailable") {
        const noFolder = state.prereq === "no_folder";
        p.top.appendChild(kit.unavailable({
          title: t("review.unavailable.title"),
          why: t(noFolder ? "review.unavailable.no_folder" : "review.unavailable.prereq"),
          action: { label: t(noFolder ? "review.unavailable.open_folder" : "review.unavailable.open_overview"),
            onClick: function () { ctx.command(noFolder ? "vscode.openFolder" : "saropaTranslate.openScreen"); } }
        }));
        return;
      }
      if (state.failure) {
        p.top.appendChild(kit.failure({ line: state.failure.line, fix: t("review.failed.fix"),
          onOpenLog: state.failure.logRef ? function () { ctx.openRef(state.failure.logRef); } : null }));
      }
      if (state.status !== "ready") {
        return;
      }
      if (state.lastGood) {
        p.top.appendChild(el("p", { class: "kit-last-good-label review-last-good" },
          kit.relTime(state.checkedAt, "kit.state.last_good")));
      }
      const heldBack = (state.chips.find(function (c) { return c.id === "held_back"; }) || {}).count || 0;
      // A failed recheck already says so in red; the last good list keeps a plain headline.
      const tone = state.lastGood ? "info" : !state.total ? "ok" : heldBack ? "bad" : "warn";
      p.headline = state.total
        ? kit.headline({ tone: tone, title: tp("review.head.waiting", state.total), detail: t("review.head.how"),
          checkedAt: state.lastGood ? null : state.checkedAt })
        : kit.headline({ tone: tone, title: t("review.head.nothing"), detail: t("review.head.nothing_detail"),
          checkedAt: state.lastGood ? null : state.checkedAt });
      p.top.appendChild(p.headline);
    }

    /** The approval line: writes to this project are not approved yet (plan 7.8). */
    function drawApproval() {
      const show = state.status === "ready" && state.approved === false;
      p.approval.hidden = !show;
      if (!show) {
        return;
      }
      p.approval.replaceChildren(
        el("p", { class: "review-approval-text" }, [kit.status({ level: "attention" }).node, el("span", { text: t("review.approval.text") })]),
        // Until writes are allowed every change is refused, so this is the tab's one primary action.
        kit.button({ label: t("review.approval.button"), kind: state.confirm ? "secondary" : "primary",
          onClick: function () { ctx.op("approveProject", null); } }));
      // Inside the headline card, so the approval does not add a fourth card above the fold.
      p.headline.appendChild(p.approval);
    }

    /** A line that is not a run: a refused start, a saved export, nothing to do. */
    function drawNotice() {
      const n = state.notice;
      p.notice.hidden = !n;
      p.notice.replaceChildren();
      if (!n) {
        return;
      }
      kit.statusFrame(p.notice, n.tone);
      kit.append(p.notice, [kit.status({ level: n.tone }).node, el("span", { class: "review-notice-text", text: n.text }),
        n.ref ? kit.button({ label: n.refLabel || t("review.notice.open"), kind: "link", icon: "go-to-file",
          onClick: function () { ctx.openRef(n.ref); } }) : null,
        kit.iconButton("close", t("review.notice.dismiss"), function () { ctx.op("dismissNotice", null); })]);
    }

    /** The inline confirmation bar, made again only when a new question arrives (focus stays on it). */
    function drawConfirm() {
      const c = state.confirm;
      if (!c) {
        confirmId = null;
        p.confirm.replaceChildren();
        return;
      }
      if (c.id === confirmId) {
        return;
      }
      confirmId = c.id;
      p.confirm.replaceChildren(ctx.confirmBar({ id: c.id, text: c.text, label: c.action }));
    }

    // ---------------------------------------------------------------- chips, actions, list

    /** The chips with their counts, the one on screen pressed. */
    function drawChips() {
      p.chips.update(state.chips.map(function (c) {
        return { id: c.id, label: t("review.chip." + c.id), count: c.count, tone: chipTone(c.id, c.count) };
      }), chip);
    }

    /** What the primary button does for the chip on screen, or null when it has no rows. */
    function primarySpec() {
      const n = coverCount();
      if (!n) {
        return null;
      }
      if (REDO_CHIPS.indexOf(chip) >= 0) {
        return state.translation
          ? { label: tp("review.primary.redo", n), op: "redo" }
          : { label: tp("review.primary.queue", n), op: "redo" };
      }
      if (chip === "redone") { return { label: tp("review.primary.keep_new", n), op: "keepNew" }; }
      if (chip === "approved") { return { label: tp("review.primary.lock", n), op: "lock" }; }
      return { label: tp("review.primary.unlock", n), op: "unlock" };
    }

    /** The primary click: the op of the chip, with the model for a redo. */
    function primaryClick() {
      const spec = primarySpec();
      if (!spec) {
        return;
      }
      act(spec.op, null, spec.op === "redo" ? { model: model } : null);
    }

    /** The model picker: installed models, the current default first and selected (handover item 6). */
    function drawModels() {
      // Only a redo loads a model, so the picker shows only where the primary button redoes.
      const show = state.translation && state.approved !== false && REDO_CHIPS.indexOf(chip) >= 0 && coverCount() > 0;
      p.modelBox.hidden = !show;
      const m = state.models || { choices: [], defaultTag: null };
      const choices = m.choices.length ? m.choices : [{ tag: "", name: "", isDefault: true }];
      // The choice stays while it is still offered; otherwise the default is selected again.
      const keep = choices.some(function (c) { return c.tag === model; }) ? model : (m.defaultTag || "");
      p.modelSelect.replaceChildren();
      choices.forEach(function (c) {
        let text;
        if (!c.tag) {
          text = t("review.model.default_unknown");
        } else {
          const base = c.sizeText ? t("review.model.option", { name: modelName(c), tag: c.tag, size: c.sizeText })
            : t("review.model.option_no_size", { name: modelName(c), tag: c.tag });
          text = c.isDefault ? t("review.model.option_default", { option: base }) : base;
        }
        p.modelSelect.appendChild(el("option", { value: c.tag, selected: c.tag === keep, text: text }));
      });
      p.modelSelect.value = keep;
      model = keep || null;
    }

    /** The primary button, the bulk buttons for ticked rows, and the links below the list. */
    function drawActions() {
      const spec = primarySpec();
      // While a question is open its own button is the one primary action (style guide 2: one per tab).
      // The approval button takes over while writes are not allowed.
      p.primary.hidden = !spec || Boolean(state.confirm) || state.approved === false;
      // With nothing waiting, locking or unlocking is optional: the button must not look like a to-do.
      p.primary.classList.toggle("btn-primary", Boolean(state.total));
      p.primary.classList.toggle("btn-secondary", !state.total);
      p.hint.textContent = t("review.hint." + chip);
      if (spec) {
        p.primary.querySelectorAll(".btn-label")[0].textContent = spec.label;
      }
      drawModels();
      const n = picked().length;
      p.bulk.replaceChildren();
      if (n) {
        const add = function (key, op, show) {
          if (show) {
            p.bulk.appendChild(kit.button({ label: tp(key, n), onClick: function () { act(op); } }));
          }
        };
        add("review.bulk.keep", "keep", REDO_CHIPS.indexOf(chip) >= 0);
        add("review.bulk.restore", "restore", chip === "redone");
        add("review.bulk.approve", "approve", ACTION_CHIPS.indexOf(chip) >= 0);
        add("review.bulk.lock", "lock", ACTION_CHIPS.indexOf(chip) >= 0);
      }
      p.bulk.hidden = !n;
      p.mark.hidden = !state.markChanged;
      p.mark.querySelectorAll(".btn-label")[0].textContent = tp("review.more.mark", state.markChanged || 0);
      p.exportBtn.hidden = !chipCount();
    }

    /** One row's buttons: the common ones inline, every one in its menu. */
    function rowActions(row, holder) {
      const one = function (op, extra) { return function () { act(op, [row.id], extra); }; };
      const redoChip = REDO_CHIPS.indexOf(chip) >= 0;
      const inline = [];
      if (row.redone) {
        inline.push(kit.button({ label: t("review.row.keep_new"), onClick: one("keepNew") }));
        inline.push(kit.button({ label: t("review.row.restore"), onClick: one("restore") }));
      } else if (chip === "approved") {
        inline.push(kit.button({ label: t("review.row.lock"), onClick: one("lock") }));
      } else if (chip === "locked") {
        inline.push(kit.button({ label: t("review.row.unlock"), onClick: one("unlock") }));
      } else {
        inline.push(kit.button({ label: t("review.row.keep"), onClick: one("keep") }));
        inline.push(kit.button({ label: t("review.row.edit"), busyOnClick: false, onClick: function () { startEdit(row); } }));
        inline.push(kit.button({ label: state.translation ? t("review.row.redo") : t("review.row.queue"),
          onClick: one("redo", { model: model }) }));
      }
      const locked = row.chips.indexOf("locked") >= 0;
      const menu = kit.menu({ label: t("review.row.menu", { text: row.english }), items: [
        { id: "keep", label: t("review.row.keep"), hidden: row.redone || !redoChip },
        { id: "edit", label: t("review.row.edit"), hidden: locked },
        { id: "redo", label: state.translation ? t("review.row.redo") : t("review.row.queue"), hidden: row.redone || locked || row.chips.indexOf("approved") >= 0 },
        { id: "keepNew", label: t("review.row.keep_new"), hidden: !row.redone },
        { id: "restore", label: t("review.row.restore"), hidden: !row.redone },
        { id: "approve", label: t("review.row.approve"), hidden: locked || row.chips.indexOf("approved") >= 0 },
        { id: "lock", label: t("review.row.lock"), hidden: locked },
        { id: "unlock", label: t("review.row.unlock"), hidden: !locked },
        { id: "useEnglish", label: t("review.row.use_english"), hidden: locked || row.value === null }
      ], onSelect: function (id) {
        if (id === "edit") { startEdit(row); return; }
        act(id, [row.id], id === "redo" ? { model: model } : null);
      } });
      menu.attach(holder);
      return el("div", { class: "review-row-actions" }, inline.concat([menu.button]));
    }

    /** Open the inline editor of a row (plan 5.5 Edit: in the row, checked as the user types). */
    function startEdit(row) {
      editing = { id: row.id, value: row.value || "" };
      delete contents[row.id];
      drawList(false);
    }

    /** The inline editor: a text box, a placeholder warning while typing, Save Text and Cancel. */
    function editor(row) {
      const box = el("textarea", { class: "review-edit-box", rows: "3", "aria-label": t("review.edit.label", { text: row.english }) });
      box.value = editing.value;
      const warn = el("p", { class: "review-edit-warn", role: "status", hidden: true });
      /** Say which placeholders of the English the text lost, as the user types. */
      const check = function () {
        editing.value = box.value;
        const kept = placeholders(box.value);
        const lost = placeholders(row.english).filter(function (n) { return kept.indexOf(n) < 0; });
        warn.hidden = !lost.length;
        warn.replaceChildren();
        if (lost.length) {
          kit.append(warn, [kit.icon("warning", { tone: "warn" }),
            el("span", { text: t("review.edit.lost", { names: lost.map(function (n) { return "{" + n + "}"; }).join(", ") }) })]);
        }
      };
      box.addEventListener("input", check);
      box.addEventListener("keydown", function (event) {
        // Escape leaves the editor without saving; the keyboard's Cancel.
        if (event.key === "Escape") { cancel(); }
      });
      const cancel = function () {
        editing = null;
        delete contents[row.id];
        drawList(false);
      };
      const save = kit.button({ label: t("review.edit.save"), onClick: function () {
        const value = box.value;
        editing = null;
        delete contents[row.id];
        ctx.op("edit", { id: row.id, value: value });
      } });
      check();
      kit.nextFrame(function () { box.focus(); });
      return el("div", { class: "review-edit" }, [box, warn,
        el("div", { class: "kit-actions" }, [save, kit.button({ label: t("review.edit.cancel"), kind: "link", onClick: cancel })])]);
    }

    /** One row's content: flag, made by, English, the translation (old and new when redone), the ID. */
    function rowContent(row) {
      const holder = el("div", { class: "review-row" });
      const head = el("div", { class: "review-row-head" }, [
        // The group header already names the language; the flag keeps the name for screen readers.
        kit.flag(row.locale, { label: languageName(row.locale) }),
        el("span", { class: "review-made", text: madeByText(row.madeBy) })
      ]);
      const english = el("p", { class: "review-english" }, [el("span", { class: "review-tag", text: t("review.row.english") }),
        el("span", { class: "review-text", dir: "auto", text: row.english })]);
      let texts;
      if (editing && editing.id === row.id) {
        texts = editor(row);
      } else if (row.redone) {
        texts = el("div", { class: "review-compare" }, [
          el("p", { class: "review-old" }, [el("span", { class: "review-tag", text: t("review.row.old") }),
            el("span", { class: "review-text", dir: "auto", text: row.oldValue === null ? t("review.row.none") : row.oldValue })]),
          el("p", { class: "review-new" }, [el("span", { class: "review-tag", text: t("review.row.new") }),
            el("span", { class: "review-text", dir: "auto", text: row.value === null ? t("review.row.none") : row.value })])
        ]);
      } else {
        texts = el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.row.translation") }),
          row.value === null ? el("span", { class: "review-text kit-muted", text: t("review.row.none") })
            : el("span", { class: "review-text", dir: "auto", text: row.value })]);
      }
      kit.append(holder, [head, english, texts, el("p", { class: "review-id", text: row.key }),
        editing && editing.id === row.id ? null : rowActions(row, holder)]);
      return holder;
    }

    /** The content of a row, made again only when the row or its editing state changed. */
    function contentOf(row) {
      const sig = JSON.stringify([row, chip, state.translation, editing && editing.id === row.id]);
      const known = contents[row.id];
      if (known && known.sig === sig) {
        return known.node;
      }
      const node = rowContent(row);
      contents[row.id] = { sig: sig, node: node };
      return node;
    }

    /** The list of the chip on screen, grouped by language (a group's box ticks the whole language). */
    function drawList(chipChanged) {
      const rows = chipRows();
      const byLang = {};
      const order = [];
      const word = rowLevel(chip);
      const busy = state.busy || [];
      const errors = state.errors || {};
      rows.forEach(function (row) {
        if (!byLang[row.locale]) {
          byLang[row.locale] = [];
          order.push(row.locale);
        }
        byLang[row.locale].push({ id: row.id, label: row.english, content: contentOf(row), level: word.level, word: word.word,
          busy: busy.indexOf(row.id) >= 0, error: errors[row.id] || null });
      });
      order.sort(function (a, b) { return languageName(a).localeCompare(languageName(b), lang()); });
      const tone = chipTone(chip, rows.length) === "bad" ? "bad" : ACTION_CHIPS.indexOf(chip) >= 0 ? "warn" : null;
      p.list.update(order.map(function (code) {
        return { id: code, title: languageName(code), detail: code, tone: tone, rows: byLang[code] };
      }));
      // A new chip starts with nothing ticked: a selection of another chip's rows must not carry over.
      if (chipChanged) {
        p.list.clear();
      }
      p.emptyText.textContent = t(ACTION_CHIPS.indexOf(chip) >= 0 ? "review.empty.done" : "review.empty.none");
      const next = state.defaultChip && state.defaultChip !== chip ? state.defaultChip : null;
      p.emptyLink.hidden = !next;
      if (next) {
        p.emptyLink.querySelectorAll(".btn-label")[0].textContent = t("review.empty.go", { chip: t("review.chip." + next) });
      }
      const left = state.hidden && state.hidden[chip];
      p.hidden.hidden = !left;
      p.hidden.textContent = left ? tp("review.list.hidden", left) : "";
      drawChips();
    }

    /** Pick the chip to show: the remembered one while it has rows, else the largest group that needs action. */
    function chooseChip() {
      const counts = {};
      state.chips.forEach(function (c) { counts[c.id] = c.count; });
      const saved = ctx.ui.get();
      if (!chip && saved && saved.chip && counts[saved.chip]) {
        chip = saved.chip;
      }
      if (!chip || counts[chip] === undefined) {
        chip = state.defaultChip || (counts.approved ? "approved" : counts.locked ? "locked" : "held_back");
      }
    }

    return {
      /** Called once, when the tab is first shown. */
      mount: function (node, context) {
        ctx = context;
        build(node);
        p.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        p.top.appendChild(p.first.node);
      },
      /** A new view model: move every part to it. */
      update: function (next, context) {
        ctx = context;
        state = next || {};
        state.chips = state.chips || [];
        drawTop();
        const ready = state.status === "ready";
        p.body.hidden = !ready;
        drawApproval();
        drawNotice();
        drawConfirm();
        if (!ready) {
          return;
        }
        chooseChip();
        drawList(false);
        drawActions();
      },
      /** The frame changed: only the first-check words follow it. */
      frame: function (frameState) {
        // Before the first state arrives, and while none is checked, the skeleton names the step.
        if (p.first && (!state || state.status === "not_checked")) {
          p.first.update(frameState && frameState.rechecking);
        }
      },
      /** The tab is going away. */
      destroy: function () {
        if (p.holder) { p.holder.remove(); }
      }
    };
  }

  root.SaropaScreen.register("review", create());
})(typeof window !== "undefined" ? window : globalThis);
