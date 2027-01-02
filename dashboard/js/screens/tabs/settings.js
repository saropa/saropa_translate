/*
 * Setup > Settings tab, the screen side (extension/src/screens/tabs/settings.ts is the controller).
 *
 * The tab is a stack of sections. Each section is redrawn only when its own part of the state
 * changes, so a result that arrives never replaces another section, and keyboard focus is put back
 * after a redraw. All text goes in with textContent (through kit.el); folders and list values are
 * chosen by position.
 *
 * Settings UI plan steps 4 and 5: the setting sections are the groups of the tool's settings catalog,
 * in its order, each with its status. A search box filters rows by label, explanation and group name,
 * and the "Needs attention" box beside it leaves only what needs attention; every row has an Explain button
 * that opens the catalog's explanation inline; every on/off row is a switch that saves on one click.
 */
(function (root) {
  "use strict";

  /*
   * Bug fix: the three tabs this file draws (PC Settings, Project Settings, Background Helper) used to share ONE set of
   * module variables (holder, sections, slots, view, ...). PC Settings and Background Helper are tabs of the same This PC
   * page and a tab stays mounted once shown, so mounting the second reset the first one's state and drew the wrong view
   * into it. Each tab now gets its own copy of the whole script body (createView), so nothing is shared between them.
   */
  function createView(view, tabId) {
  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  // Sections that are not catalog groups: the PC facts, the setup list and the change history come after
  // everyone's groups (plan 4.2 groups 10 and 11); the developer build tools come last.
  const AFTER_GROUPS = ["pc", "setup", "history"];
  const LAST = ["dev"];
  // The open project's own settings (owner ruling "Project first, app-wide collapsed"): the first section,
  // outside the app-wide fold. Every other section is app-wide and sits inside that one collapsed fold.
  const PROJECT = "project";
  // "Background and idle runs" (UI plan 4.3 section 2, item 6b): a fixed card under the open project's section,
  // also outside the app-wide fold. It holds the idle switch, the helper's one line and the overnight window.
  // The controller's BACKGROUND_SECTION is the same id.
  const BACKGROUND = "background";
  /** True for a section that stands above the app-wide fold rather than inside it. */
  function outside(id) { return id === PROJECT || id === BACKGROUND; }
  // W11: this file draws three screens from one view model. "pc" is PC Settings (machine-wide: everything but the two
  // cards below); "project" is Project Settings (only the open project's section); "helper" is Background Helper (only the
  // idle switch, the helper's line and the overnight window). The tab id picks the view at mount.
  /** The one section a single-card view draws, or null for PC Settings. */
  function ownSection() { return view === "helper" ? BACKGROUND : view === "project" ? PROJECT : null; }
  // Density limit (UI density audit): the sections of the "all projects" fold are grouped by the task a person
  // came for, each group with a plain title and one line saying what is inside. Nothing is removed: every
  // section stays, only its place under a heading is decided here. The order of this list is the page order;
  // a section the table does not know falls into "more", and the tool's developer groups into "dev".
  const BUCKETS = ["translating", "notices", "files", "assistants", "pc", "more", "dev"];
  const BUCKET_OF = { languages: "translating", schedule: "translating", limits: "translating", automatic: "translating",
    engines: "translating", ollama: "translating", engine_tuning: "translating", engine_address: "translating",
    old_nllb: "translating", notifications: "notices", screens: "notices", problems_panel: "notices", updates: "notices", reset_prompts: "notices",
    folders: "files", backups: "files", tool_location: "files", helper: "files", checked_projects: "files", assistants: "assistants",
    this_pc: "pc", pc: "pc", setup: "pc", history: "pc", dev: "dev",
    // The placeholder (no catalog) stands alone, so it gets no heading.
    catalog: null };
  // Wording the tool's catalog uses that a new person does not know, with the plain words shown instead.
  // `key` names the plain words and the one-sentence meaning in the strings; the original name stays in the
  // info tooltip beside the label and in the search text, so nothing is lost and old wording is still found.
  const JARGON = [{ key: "translation_memory", test: /translation memory/i }, { key: "engine_tuning", test: /engine tuning/i }];
  const TITLES = { pc: "settings.pc.title", setup: "settings.setup.title", history: "settings.history.title",
    dev: "settings.dev.build" };
  // Units for numbers by catalog row id, so "6" reads "6 hours" (style guide 3.4: the number and its word
  // come from one string). Rows not listed show the plain number.
  const UNITS = { A4: "seconds", A6: "minutes", A7: "per_hour", B10: "hours", B11: "texts", B12: "hours", B13: "tries",
    B17: "hours", B19: "seconds", B20: "bytes", B21: "percent", B22: "seconds", B23: "bytes", B24: "bytes", B25: "bytes",
    B26: "percent", B27: "seconds", B28: "hours", B33: "percent", B34: "per_hour", B36: "days", B47: "characters",
    B48: "seconds", B55: "seconds", B63: "backups", C9: "texts", C10: "hours" };
  // What an empty value means for a row, by id; other rows read "Not set" (or "Automatic" for a folder).
  // B1: no saved message language follows VS Code's display language (settings UI plan 4.6 item 2).
  // Fix: B33 is not listed: its "Never" is 0 (drawn by valueWords), and an empty B33 is the default step.
  const EMPTY_WORDS = { B11: "settings.no_limit", B12: "settings.no_limit",
    C8: "settings.value.same_as_shared", B1: "settings.value.same_as_vscode",
    // UI plan 9.7: the busy preset list shows thresholds set one by one as their own entry, not as a preset.
    B19: "settings.value.one_by_one" };

  let holder = null;
  // The box for failed checks at the top of the tab (each with its fix and log); empty otherwise.
  let failures = null;
  // The section order last put in the page, so sections move only when it changes.
  let placed = null;
  let top = null;
  let search = null;
  let searchBox = null;
  // The "Needs attention" checkbox beside the search box.
  let onlyBox = null;
  // The id its tick is kept under, in the same store as the section folds, so it holds after the panel is
  // closed. The colon keeps it apart from the section ids ("settings.<group>", groups named by the tool).
  const ONLY_ID = "settings:only_attention";
  let nothing = null;
  // The words of the nothing-to-show line, and its Clear Search button (shown only while there is text).
  let nothingText = null;
  let nothingClear = null;
  let sections = {};
  let signatures = {};
  // The section ids in page order, as last placed (catalog groups change with the tool's catalog).
  let order = [];
  // Rows whose explanation is open, by row id; kept across redraws so a new state never closes one.
  let openInfo = {};
  // Where a row's confirmation bar goes (a confirm-marked switch), by row id; rebuilt with each group.
  let rowSlots = {};
  // True while the search box or the checkbox narrows the list, so ending that restores the user's own folds.
  let narrowed = false;
  // What the person clicked or changed while "Needs attention" was ticked, by part key ("row:B29", "helper",
  // "approval") and by section id. Fix: a successful act made its part calm, so the view hid it before
  // "Saved" or the new state was seen. Emptied when the box is ticked or cleared.
  let keptParts = {};
  let keptSections = {};
  // The filter last applied, and the sections it showed: a section is opened only when the filter changes or
  // it newly comes into view. Fix: every redraw reopened a section the person had just closed.
  let lastFilter = null;
  let onShow = {};
  // Sections (and the app-wide fold) the person closed since the filter last opened them.
  let closedHere = {};
  let appwideClosed = false;
  // The run whose summary the person dismissed inside this tab, so its hidden bar pins nothing.
  let dismissedRun = null;
  // True while a setup fix runs or shows its outcome, so the "Needs attention" view keeps the setup list.
  let fixOnShow = false;
  let context = null;
  let built = false;
  // The key of the "create all folders" confirmation (the controller's ALL_FOLDERS).
  const ALL_FOLDERS = "all folders";
  // Where each setup row takes its confirmation bar, by item id; rebuilt with the list.
  let slots = {};
  // The confirmation bar now drawn (paintConfirm removes just this node before drawing the next).
  let confirmNode = null;
  // The one "App-wide settings" fold that holds every section but the open project's. Closed by default;
  // the user's open or closed choice is remembered by its id like every other section.
  let appwide = null;
  // The short list above the sections: what needs attention, one line each, or Ready.
  let ready = null;
  // The task headings inside the "all projects" fold, by bucket key (made once, moved by placeSections), and the
  // bucket each section id sits in as last placed.
  let bucketHeads = {};
  let bucketOfId = {};
  /** A row-level box for a confirmation bar and a run bar, as a card slot named by anchor. */
  function slotBox(anchor) {
    const box = kit.runSlot(anchor);
    box.classList.add("set-item-confirm");
    return box;
  }

  /**
   * Tag a node for the "Needs attention" view: "set-wants" stays, "set-calm" (fine, or with no status of
   * its own) is hidden while another node of the same section wants attention. Returns the node.
   */
  function tag(node, wants) {
    if (node) { node.classList.add(wants ? "set-wants" : "set-calm"); }
    return node;
  }

  /** Name a part, so a click inside it keeps it in the "Needs attention" view once it turns calm. */
  function keep(node, key) {
    if (node) { node.setAttribute("data-keep", key); }
    return node;
  }

  /**
   * True when a setting row is itself why its section needs attention (`reasons` are the section's), or
   * is saving right now, so a click's progress never drops out of the "Needs attention" view.
   */
  function rowWants(row, reasons, state) {
    const has = function (code) { return reasons.indexOf(code) >= 0; };
    const phase = row.outcome && row.outcome.phase;
    if (row.override || (row.env && row.env.level === "attention") || phase === "refused" || phase === "saving") { return true; }
    // The checked-projects list is read only (UI plan 4.3b P9): nothing in it waits for the person.
    if (row.part === "projects") { return false; }
    // "Acting on their own" is cleared at the level pick: B59 for all projects, C8 for the open one.
    if (row.id === "B59" || row.id === "C8") { return has("unattended"); }
    // New wrong-translation alerts saved off: their switch (A21) is the fix, so it is the row marked.
    if (row.id === "A21") { return has("alerts_off"); }
    return row.kind === "action" && has("paused");
  }

  /** The language's name in the screen's language; the code when the browser has none. */
  function languageName(code) {
    try {
      const lang = root.document.documentElement.getAttribute("lang") || "en";
      return new Intl.DisplayNames([lang], { type: "language" }).of(code.replace("_", "-")) || code;
    } catch (_err) {
      // A tag Intl does not know is shown as written.
      return code;
    }
  }

  /** "23:30" as "11:30 PM" (12-hour clock). */
  function time12(value) {
    const parts = String(value).split(":");
    const h = Number(parts[0]);
    return (h % 12 || 12) + ":" + parts[1] + " " + (h < 12 ? "AM" : "PM");
  }

  /** Bytes as gigabytes with one decimal, or "unknown". */
  function gb(bytes) {
    return bytes === null || bytes === undefined ? t("kit.unknown") : (bytes / 1e9).toFixed(1);
  }

  /** A saved or new setting value in words, for the change line and the history. */
  function words(value, path) {
    if (value === null || value === undefined) { return t("settings.default"); }
    if (Array.isArray(value)) {
      if (!value.length) { return t("settings.empty_list"); }
      return value.map(function (v) { return path === "shared.languages" ? languageName(String(v)) : String(v); }).join(", ");
    }
    if (typeof value === "object") {
      // The overnight window reads as times and days; other objects as written.
      if (value.start && value.stop_by) {
        return time12(value.start) + " - " + time12(value.stop_by) + ", "
          + (value.days || []).map(function (d) { return t("settings.day." + d); }).join(" ");
      }
      return JSON.stringify(value);
    }
    return typeof value === "boolean" ? t(value ? "settings.on" : "settings.off") : String(value);
  }

  /** The setting's name for people; the dotted path when the screen has no name for it. */
  function pathName(path) {
    return i18n.has("settings.path." + path) ? t("settings.path." + path) : path;
  }

  /**
   * A label in plain words. The catalog's own names ("Translation memory folder") are kept as `original`;
   * the screen shows the plain wording ("Saved translations folder") and puts the original name and what it
   * means in an info tooltip, so a person who knows the old term still finds it and no wording is lost.
   * Returns {text, original, meaning}; original and meaning are null when nothing needed renaming.
   */
  function plainName(label) {
    const source = String(label || "");
    for (let i = 0; i < JARGON.length; i += 1) {
      const hit = JARGON[i].test.exec(source);
      if (hit) {
        const plain = t("settings.plain." + JARGON[i].key);
        // The replacement follows the case of the word it replaces (start of a label, or inside a sentence).
        const cased = hit[0].charAt(0) === hit[0].charAt(0).toUpperCase() ? plain.charAt(0).toUpperCase() + plain.slice(1) : plain;
        return { text: source.replace(JARGON[i].test, cased), original: source, meaning: t("settings.plain.meaning." + JARGON[i].key) };
      }
    }
    return { text: source, original: null, meaning: null };
  }

  /**
   * The (i) tooltip of a renamed label: plain text on hover and focus, and read out by a screen reader.
   * Plain text only, so it never opens anything (an explanation that opens is the Explain toggle).
   */
  function infoTip(plain) {
    const words = t("settings.plain.tip", { name: plain.original, meaning: plain.meaning });
    const node = el("span", { class: "set-tip", tabindex: "0", role: "img", title: words, "aria-label": words }, kit.icon("info"));
    return node;
  }

  /** Send one edit to the controller. */
  function edit(path, value) {
    context.op("edit", { path: path, value: value });
  }

  // The sentences already said in the section being drawn (drawProject and drawGroup start it again).
  let said = {};
  // The places every row of the group being drawn is kept in, when its header says it for all of them.
  let keptNote = null;

  /**
   * A sentence several rows of one section share ("... does not allow changes yet"): in words on the first row, behind
   * an (i) on the others. Fix (owner, 2027-01-02): the same line stood up to six times in one section.
   */
  function saidOnce(text, tag) {
    if (said[text]) { return kit.about(text); }
    said[text] = true;
    return el(tag, { class: "set-note", text: text });
  }

  // ------------------------------------------------------------ catalog rows (plan steps 4 and 5)

  /** A number with its unit for a row ("6 hours", "8.0 GB"); the plain number when the row has none. */
  function withUnit(id, value) {
    const unit = UNITS[id];
    if (!unit) { return kit.number(value); }
    // Bytes read as gigabytes with one decimal, the way This PC shows memory.
    if (unit === "bytes") { return t("settings.pc.gb", { value: gb(value) }); }
    return kit.tp("settings.unit." + unit, value);
  }

  /**
   * A row's value in words: on or off, a unit, a day list, a named choice, or "Not set". The tool's
   * words for its own choices ("user_directed") never reach the screen; each has a screen string.
   */
  function valueWords(row, value) {
    if (value === null || value === undefined) {
      if (EMPTY_WORDS[row.id]) { return t(EMPTY_WORDS[row.id]); }
      return t(row.control === "folder" ? "settings.automatic" : "settings.value.not_set");
    }
    // The progress step saves "Never" as 0, the value the tool reads as no progress notifications.
    if (row.id === "B33" && value === 0) { return t("settings.value.never"); }
    // The daily and nightly limits save "No limit" as 0: an empty value means the tool's default hours.
    if ((row.id === "B10" || row.id === "B17" || row.id === "B28") && value === 0) { return t("settings.no_limit"); }
    // A message language reads as its name ("English"), not its tag.
    if (row.id === "B1" && typeof value === "string") { return languageName(value); }
    if (typeof value === "boolean") { return t(value ? "settings.on" : "settings.off"); }
    if (typeof value === "number") { return withUnit(row.id, value); }
    if (Array.isArray(value)) {
      if (!value.length) { return t("settings.empty_list"); }
      // The overnight days read as day names; a list of objects (the glossary) as a count.
      if (value.every(function (v) { return typeof v === "string"; })) {
        return value.map(function (v) { return i18n.has("settings.day." + v) ? t("settings.day." + v) : v; }).join(", ");
      }
      return kit.tp("settings.value.entries", value.length);
    }
    if (typeof value === "object") {
      const keys = Object.keys(value);
      return keys.length ? kit.tp("settings.value.entries", keys.length) : t("settings.empty_list");
    }
    const text = String(value);
    // A clock time reads on the 12-hour clock; "10m" reads as minutes.
    // Fix: written with [0-9] because the package check read the old pattern (a digit class, a colon,
    // a digit class) as a drive path and refused the package.
    if (/^[0-9]{2}:[0-9]{2}$/.test(text)) { return time12(text); }
    const minutes = /^(\d+)m$/.exec(text);
    if (minutes) { return kit.tp("settings.unit.minutes", Number(minutes[1])); }
    // A row may word a choice its own way ("off" is "Nothing" for what assistants may do).
    const own = "settings.choice." + row.id.toLowerCase() + "." + text;
    if (i18n.has(own)) { return t(own); }
    return i18n.has("settings.choice." + text) ? t("settings.choice." + text) : text;
  }

  /**
   * The Explain toggle and the explanation it opens inline under the row (plan 4.7 item 2). The open
   * state is kept by row id, so a redraw of the row keeps it open. *label* is the element naming the row.
   */
  function infoParts(row, label) {
    const parts = kit.explain({ id: "set-about-" + row.id.replace(/[^A-Za-z0-9_-]/g, "_"), text: row.about, about: label,
      open: openInfo[row.id], onToggle: function (open) { openInfo[row.id] = open; } });
    // So a redraw puts the keyboard back on the same row's toggle.
    parts.button.setAttribute("data-focus", "info-" + row.id);
    return parts;
  }

  /**
   * The on/off switch of a row (plan 4.7 item 4). One click saves: the switch flips and the row says
   * "Saving" at once (within 100 ms), before the extension answers; the next state shows the outcome. A
   * switch that widens what the tool may do only asks first, so it says nothing until the question shows.
   */
  function switchControl(row, status) {
    const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(row.on)),
      "aria-label": row.label, dataset: { focus: "switch-" + row.id } }, el("span", { class: "set-switch-track", "aria-hidden": "true" },
      el("span", { class: "set-switch-thumb" })));
    // A save already running for this row: one click at a time. A switch that cannot be turned on yet
    // (background runs, ruling O3) is drawn disabled; its reason stands beside it.
    node.disabled = Boolean(row.disabled || (row.outcome && row.outcome.phase === "saving"));
    if (row.disabled) { return [node, row.reason ? saidOnce(row.reason, "span") : null]; }
    kit.listen(node, "click", "settings switchControl: node click", function () {
      const next = !row.on;
      // Owner ruling: the click is the go-ahead even for a switch that widens what the tool may do, so it always
      // flips and says Saving at once (the host redeems the question itself). The widening sentence stays visible
      // in the row (drawRow), so nothing the old question told the person is lost.
      // Fix (review): a refusal (or a change that did nothing) sent a state whose section was unchanged, so no redraw
      // undid this flip and the switch stayed flipped and disabled. The revert runs on the next state for a switch still
      // on the page; the status line gets back what it showed before "Saving".
      const was = Array.prototype.slice.call(status.childNodes || status.children);
      node.setAttribute("aria-checked", String(next));
      status.replaceChildren(kit.spinner(), el("span", { text: t("settings.saving") }));
      node.disabled = true;
      kit.optimistic(node, function () {
        node.setAttribute("aria-checked", String(Boolean(row.on)));
        node.disabled = false;
        status.replaceChildren.apply(status, was);
      });
      context.op("toggle", { id: row.id, on: next });
    });
    return node;
  }

  /** A switch's last outcome in its row: saving, saved, or the tool's refusal with Open Log and Dismiss. */
  function toggleOutcome(row) {
    const o = row.outcome;
    if (!o) { return null; }
    // One shared borderless note (kit.saveNote); Dismiss stays for a refusal only, a success fades alone.
    return kit.saveNote(o, { saving: t("settings.saving"), openLog: t("kit.run.open_log"),
      onOpenLog: function (ref) { context.openRef(ref); },
      dismiss: o.level === "ok" ? null : { label: t("settings.setup.dismiss"), onClick: function () { context.op("dismissToggle", { id: row.id }); } } });
  }

  /**
   * A row's pick list; each choice is sent by position, and the tool's default says "recommended". A
   * choice for the open project (C8-C11) saves at once: the row says "Saving" before the extension
   * answers, and a project that does not allow changes draws the list disabled with its reason.
   */
  function pickControl(row, status) {
    const choices = row.options.map(function (value, i) {
      const words = valueWords(row, value);
      return [i, i === row.defaultIndex ? t("settings.recommended", { value: words }) : words];
    });
    const select = el("select", { class: "set-select", "aria-label": row.label, dataset: { focus: "pick-" + row.id } },
      choices.map(function (c) { return el("option", { value: String(c[0]), selected: c[0] === row.chosen, text: c[1] }); }));
    select.value = String(row.chosen);
    // One save at a time per row, and none while the project does not allow changes.
    select.disabled = Boolean(row.disabled || (row.outcome && row.outcome.phase === "saving"));
    kit.listen(select, "change", "settings pickControl: select change", function () {
      // Fix (review): the list disabled itself and showed "Saving" with no way back when the host refused or changed
      // nothing (the section was unchanged, so no redraw). The revert restores the chosen value, the list and the status.
      const was = Array.prototype.slice.call(status.childNodes || status.children);
      kit.optimistic(select, function () {
        select.value = String(row.chosen);
        select.disabled = false;
        status.replaceChildren.apply(status, was);
      });
      if (!row.project) {
        // Every list saves on its first change: the row says "Saving" before the extension answers, then
        // Saved or the tool's real error (the outcome note); the list waits meanwhile so a second save cannot overlap.
        status.replaceChildren(kit.spinner(), el("span", { text: t("settings.saving") }));
        select.disabled = true;
        context.op("pick", { id: row.id, index: Number(select.value) });
        return;
      }
      // Owner ruling: a confirm-marked cap saves on the choice too (the host redeems the question), so every
      // choice says "Saving" at once; the cap's sentence stays visible in the row (drawRow).
      status.replaceChildren(kit.spinner(), el("span", { text: t("settings.saving") }));
      select.disabled = true;
      context.op("projectPick", { id: row.id, index: Number(select.value) });
    });
    return [select, row.disabled && row.reason ? saidOnce(row.reason, "span") : null];
  }

  /**
   * The protected folders (ruling O-S5): saropa_lints first, always protected and never removable;
   * each saved folder with Remove (by position, never by path); Add Folder..., which opens VS Code's
   * folder picker; then the folders the PC environment adds, read only. Each click saves at once and
   * says the outcome in the row.
   */
  function protectedControl(row) {
    const p = row.protect;
    const busy = Boolean(row.outcome && row.outcome.phase === "saving");
    const lines = [el("li", { class: "set-protected-line set-protected-fixed" }, [kit.icon("lock"),
      el("span", { text: t("settings.protected.always", { name: p.builtIn }) })])];
    p.saved.forEach(function (s, i) {
      lines.push(el("li", { class: "set-protected-line" }, [el("code", { class: "kit-path", text: s.folder }),
        s.removable ? kit.button({ label: t("settings.protected.remove"), kind: "secondary", icon: "close", disabled: busy,
          busyOnClick: false, onClick: function () { context.op("removeProtected", { index: i }); } })
          : el("span", { class: "set-note", text: t("settings.protected.fixed") })]));
    });
    p.env.forEach(function (folder) {
      lines.push(el("li", { class: "set-protected-line" }, [el("code", { class: "kit-path", text: folder }),
        el("span", { class: "set-note", text: t("settings.protected.from_pc") })]));
    });
    return [el("ul", { class: "set-protected" }, lines),
      el("div", { class: "set-row" }, kit.button({ label: t("settings.protected.add"), icon: "new-folder", disabled: busy,
        onClick: function () { context.op("addProtected", {}); } }))];
  }

  /**
   * The Ollama model folder (B61): the folder in use ("Ollama's own choice" when none), Choose Folder...,
   * Clear, and one hint line. With a folder chosen the command that applies it follows with its Copy
   * button. The screen sends no path; the extension asks VS Code for it on this click.
   */
  function ollamaControl(row) {
    const o = row.ollama;
    const busy = Boolean(row.outcome && row.outcome.phase === "saving");
    return [el("div", { class: "set-row" }, [
        el("span", { class: "set-value set-path", text: o.folder ? o.folder : t("settings.ollama.own") }),
        kit.button({ label: t("settings.choose_folder"), icon: "folder-opened", disabled: busy,
          onClick: function () { context.op("chooseOllama", {}); } }),
        o.folder ? kit.button({ label: t("settings.ollama.clear"), kind: "secondary", icon: "close", disabled: busy,
          busyOnClick: false, onClick: function () { context.op("clearOllama", {}); } }) : null]),
      // Fix: the hint speaks of "this folder", so it shows only once a folder is chosen.
      o.folder ? el("p", { class: "set-note", text: t("settings.ollama.hint") }) : null,
      // The target of "[the command below](here:ollama-command)" in the hint above.
      o.folder ? kit.anchor(copyLine(o.command), "ollama-command") : null];
  }

  /**
   * The backups row (B63): Clean Up Old Backups, then the last clean-up's result. The verdict stays on screen (a green
   * save note would fade away), the lines under it name each cleaned folder and each file left in place; the host turns
   * every path in them into a link (style guide 7.15).
   */
  function cleanupControl(row) {
    const c = row.cleanup;
    const o = c.outcome;
    const busy = Boolean(o && o.phase === "saving");
    let verdict = null;
    if (o && o.level === "ok") {
      verdict = el("p", { class: "set-note", role: "status" }, [kit.icon("pass"), el("span", { text: o.line || "" })]);
    } else if (o) {
      verdict = kit.saveNote(o, { saving: t("settings.cleaning"), openLog: t("kit.run.open_log"),
        onOpenLog: function (ref) { context.openRef(ref); } });
    }
    return [el("div", { class: "set-row" }, kit.button({ label: c.button, kind: "secondary", icon: "trash", disabled: busy,
        onClick: function () { context.op("cleanBackups", {}); } })),
      verdict,
      c.lines.map(function (line) { return el("p", { class: "set-note", text: line }); })];
  }

  /** A shown-only value, with why it is not changed here and, for VS Code values, a way to change them. */
  /** Where a row's value is kept or comes from, in words; null when that says nothing. */
  function placeNote(row) {
    return row.kind === "value" && row.where && row.where !== "joint" && row.where !== "later" && row.where !== "project" ? t("settings.where." + row.where) : null;
  }

  function valueControl(row) {
    const env = row.env;
    let text;
    if (env) {
      // A key value never leaves the tool; the row says it is hidden instead.
      text = env.hidden ? t("settings.value.hidden") : env.value;
    } else if ((row.where === "vscode" && row.value === undefined) || row.where === "no_project") {
      // Nothing to show: a VS Code value this host cannot read, or a project choice with no project open.
      text = null;
    } else {
      text = valueWords(row, row.value);
    }
    // A later member of a joint list names the list that writes it. Fix (UI plan item 6b): rows without a control
    // yet ("later", "project") said "Not changed on this screen yet." on every line, a note with no fix; the value
    // alone is shown until those rows get their controls (plan 9.7).
    const place = placeNote(row);
    const note = row.reason ? row.reason : place && place === keptNote ? null : row.where === "joint" ? t("settings.where.joint", { name: row.jointWith || "" })
      : place;
    return [text === null ? null : el("span", { class: "set-value", text: text }),
      // Where a value is kept is the same on every row of its group, so it is behind the (i); a reason is said.
      !note ? null : row.reason ? saidOnce(note, "span") : row.where === "joint" ? el("span", { class: "set-note", text: note }) : kit.about(note)];
  }

  /** The row's "..." menu: Explain, and for a VS Code value the way to VS Code's own settings (plan step 6). */
  function extras(row, info) {
    return kit.rowMenu({ label: t("settings.row.menu", { name: row.label }), buttons: [info.button,
      row.kind === "value" && row.where === "vscode" ? kit.button({ label: t("settings.open_vscode_settings"), kind: "secondary", icon: "settings-gear",
        busyOnClick: false, onClick: function () { context.command("workbench.action.openSettings"); } }) : null] });
  }

  /**
   * A folder or program kept in VS Code's settings (plan step 6): the path in use ("Automatic" when
   * none), Choose Folder… or Choose Program…, which opens VS Code's own picker, and Use Automatic.
   * The screen never sends a path; the extension asks VS Code for it on this click.
   */
  function pathControl(row) {
    return [el("span", { class: "set-value set-path", text: row.path ? row.path : t("settings.automatic") }),
      kit.button({ label: t(row.folders ? "settings.choose_folder" : "settings.choose_program"), icon: "folder-opened",
        onClick: function () { context.op("choosePath", { id: row.id }); } }),
      row.path ? kit.button({ label: t("settings.use_automatic"), kind: "secondary", busyOnClick: false,
        onClick: function () { context.op("resetPath", { id: row.id }); } }) : null];
  }

  // Flag codes that are subdivisions, not countries (flag-icons names them "country-part"), to the string
  // key of their name. Intl.DisplayNames knows only regions such as "ES", so these need their own words.
  const SUBDIVISIONS = { "es-ct": "settings.flags.region.es_ct" };

  /** A country's name in the screen's language; the code in capitals when the browser has none. */
  function countryName(code) {
    // Fix: "es-ct" (Catalan's flag) made Intl.DisplayNames throw on "ES-CT", so the option read the raw
    // code. A subdivision takes its name from the strings, so it is translatable like any other word.
    if (Object.prototype.hasOwnProperty.call(SUBDIVISIONS, code)) { return t(SUBDIVISIONS[code]); }
    try {
      const lang = root.document.documentElement.getAttribute("lang") || "en";
      return new Intl.DisplayNames([lang], { type: "region" }).of(code.toUpperCase()) || code.toUpperCase();
    } catch (_err) {
      return code.toUpperCase();
    }
  }

  /**
   * The flag beside each language (A10): one pick per language, "Usual flag" or a shipped country,
   * each with its picture. A pick saves on change, with its outcome in the row.
   */
  function flagsControl(row) {
    const shipped = (root.SaropaFlags && root.SaropaFlags.SHIPPED) || [];
    if (!row.flags || !row.flags.length) { return el("span", { class: "set-note", text: t("settings.flags.no_language") }); }
    return el("ul", { class: "set-flags" }, row.flags.map(function (f) {
      const countries = shipped.slice().sort(function (a, b) { return countryName(a).localeCompare(countryName(b)); });
      const select = el("select", { class: "set-select", "aria-label": t("settings.flags.for", { language: languageName(f.locale) }),
        dataset: { focus: "flag-" + f.locale } }, [el("option", { value: "", selected: !f.country, text: t("settings.flags.usual") })]
        .concat(countries.map(function (c) { return el("option", { value: c, selected: c === f.country, text: countryName(c) }); })));
      select.value = f.country || "";
      kit.listen(select, "change", "settings flagsControl: select change", function () { context.op("flag", { locale: f.locale, country: select.value || null }); });
      return el("li", { class: "set-flag-row" }, [kit.flag(f.locale), el("span", { text: languageName(f.locale) }), select]);
    }));
  }

  /** Resume Automatic Actions (plan gap G9): its question opens in this row; the click saves. */
  function actionControl(row) {
    return kit.button({ label: t("settings.resume_automatic"), icon: "debug-start",
      onClick: function () { context.op("resume", { id: row.id }); } });
  }

  /** The words a row is found by: its label, explanation and what it shows. */
  function searchText(row) {
    // Both the tool's own name and the plain wording the row shows, so either one finds it.
    return [row.label, plainName(row.label).text, row.about, row.env ? row.env.name : ""].join(" ").toLowerCase();
  }

  /** A labeled <select>. choices: [[value, label]]; onPick gets the chosen value as text. */
  function pick(label, choices, chosen, onPick, focusId) {
    const select = el("select", { class: "set-select", dataset: { focus: focusId } }, choices.map(function (c) {
      return el("option", { value: String(c[0]), selected: String(c[0]) === String(chosen), text: c[1] });
    }));
    select.value = String(chosen);
    kit.listen(select, "change", "settings pick: select change", function () { onPick(select.value); });
    return el("label", { class: "set-field" }, [el("span", { class: "set-label", text: label }), select]);
  }

  /** A chip with a remove button (a chosen language, a kept word). */
  function chip(text, extra, name, onRemove, focusId) {
    const remove = kit.iconButton("close", t("settings.remove", { name: name }), onRemove, { class: "set-chip-remove" });
    remove.setAttribute("data-focus", focusId);
    return el("li", { class: "set-chip" }, [extra, el("span", { text: text }), remove]);
  }

  /**
   * A selectable command line with its Copy button; the button says what happened. *copyText* is what is
   * copied when it differs from the shown *text* (a line with a lead-in before the command).
   */
  function copyLine(text, copyText) {
    const button = kit.button({ label: t("settings.copy"), icon: "copy", busyOnClick: false, onClick: function () {
      const say = function (key) { button.querySelectorAll(".btn-label")[0].textContent = t(key); };
      const clip = root.navigator && root.navigator.clipboard;
      if (!clip) { say("settings.copy_failed"); return; }
      // A refused or throwing clipboard says so on the button and is reported; the line stays selectable.
      const refused = function (err) { kit.reportError("settings: copy a command line", err); say("settings.copy_failed"); };
      try {
        clip.writeText(copyText || text).then(function () { say("settings.copied"); }, refused);
      } catch (err) {
        refused(err);
      }
    } });
    return el("div", { class: "set-copy" }, [el("code", { class: "kit-path", text: text }), button]);
  }

  /**
   * One step of a fix. A step marked copyable (its `copy` is the command, folder path or variable name to
   * paste) draws as code with Copy, and Copy puts exactly that literal on the clipboard. Any other step
   * is an instruction to follow ("Click Apply."): plain text, no Copy, because nothing is meant to be pasted.
   */
  function stepLine(step) {
    // Prose: the person reads and does it; a Copy button here would imply it can be pasted somewhere.
    if (!step.copy) { return el("p", { class: "set-step", text: step.text }); }
    // The line is shown once, as code; Copy puts the literal alone on the clipboard (no "Run:" lead-in).
    return copyLine(step.text, step.copy);
  }

  /** A small closed list inside a section (the shared collapsible part). */
  function more(id, title, count, lines, countLabel) {
    // The count is always drawn as the header's pill (style guide 7.17); countLabel names its unit when the caller has one.
    return kit.fold({ id: id, title: title, count: count, countLabel: countLabel, class: "set-more", children: el("ul", { class: "set-lines" }, lines) }).node;
  }

  /** A setup item in plain words: the tool sends a message id and values, the words are the screen's own. */
  function sentence(item) {
    const key = "settings.item." + item.detail;
    return i18n.has(key) ? t(key, item.params) : t("settings.setup.other", { id: item.id });
  }

  /** The lines saying what a setup check read, muted; none for most items. */
  function factLines(item) {
    return (item.facts || []).map(function (line) { return el("p", { class: "kit-muted", text: line }); });
  }

  /** A fix's outcome beside the click: status, words, Open Log when there is a log, and close. */
  function fixLine(result) {
    // One signal per status: the icon says the level, so the row carries no colored border on top of it.
    return el("div", { class: "set-result", role: result.level === "problem" ? "alert" : "status" }, [
      kit.status({ level: result.level, compact: true }).node,
      el("span", { class: "set-result-text", text: result.line }),
      // The restart's neutral "could not confirm the folder yet" line: Re-check reads Ollama's log again.
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      result.recheck ? kit.button({ label: t("settings.setup.recheck"), kind: "secondary", busyOnClick: false, icon: "refresh",
        onClick: function () { context.op("recheckFolder", { id: result.id }); } }) : null,
      // A saved default is reversible: Undo restores the choice it replaced (gray, the tab keeps one blue button).
      result.undo ? kit.button({ label: t("settings.setup.undo"), kind: "secondary", icon: "discard",
        onClick: function () { context.op("undoDefault", { id: result.id }); } }) : null,
      result.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { context.openRef(result.logRef); } }) : null,
      kit.iconButton("close", t("settings.setup.dismiss"), function () { context.op("dismissFix", { id: result.id }); })
    ]);
  }

  /**
   * A running fix, with its own Stop: the run bar that also has one is scrolled out of view here, and
   * a run has no time limit.
   */
  function runningLine(words, withStop, batch) {
    const stop = kit.button({ label: t("kit.run.stop"), kind: "secondary", icon: "debug-stop", busyOnClick: false, onClick: function () {
      const run = context.run();
      // "Create all" must hear Stop even between two runs, so the controller is told first.
      if (batch) {
        stop.disabled = true;
        context.op("stopFolders");
      }
      // No run on the frame yet (or it just ended): nothing to stop, and the button stays usable.
      if (!run || run.phase !== "running") { return; }
      stop.disabled = true;
      context.send({ type: "stop", runId: run.id });
    } });
    return el("span", { class: "set-running", role: "status" }, [kit.spinner(),
      el("span", { text: words || t("settings.setup.applying") }), withStop === false ? null : stop]);
  }

  // ------------------------------------------------------------ the sections' content

  // The build steps the Developer section offers, one button each; the one place the list lives (draw.dev and its pill both read it).
  const DEV_MODES = ["full", "check", "test", "package", "screens"];

  const draw = {
    languages: function (g) {
      const add = pick(t("settings.languages.add"), [["", t("settings.languages.choose")]].concat(g.languages.available
        .map(function (c) { return [c, languageName(c) + " (" + c + ")"]; })), "", function (code) {
        if (code) { edit("shared.languages", g.languages.selected.concat([code])); }
      }, "lang-add");
      return [g.languages.selected.length ? el("ul", { class: "set-chips" }, g.languages.selected.map(function (code) {
        const name = languageName(code);
        return chip(name + " (" + code + ")", kit.flag(code), name, function () {
          edit("shared.languages", g.languages.selected.filter(function (c) { return c !== code; }));
        }, "lang-" + code);
      })) : el("p", { class: "kit-muted", text: t("settings.languages.none") }), add];
    },

    words: function (g) {
      // The one typed field: a word to keep is the user's own, so nothing can list it.
      const input = el("input", { type: "text", class: "set-input", maxlength: "100", dataset: { focus: "word-new" },
        "aria-label": t("settings.words.new"), placeholder: t("settings.words.new") });
      const addWord = function () {
        const word = String(input.value || "").trim();
        if (word) { edit("shared.do_not_translate", g.words.concat([word])); }
      };
      kit.listen(input, "keydown", "settings runningLine: input keydown", function (event) { if (event.key === "Enter") { addWord(); } });
      return [g.words.length ? el("ul", { class: "set-chips" }, g.words.map(function (word) {
        return chip(word, null, word, function () {
          edit("shared.do_not_translate", g.words.filter(function (w) { return w !== word; }));
        }, "word-" + word);
      })) : el("p", { class: "kit-muted", text: t("settings.words.none") }),
      el("div", { class: "set-row" }, [input, kit.button({ label: t("settings.words.add"), icon: "add", busyOnClick: false, onClick: addWord })])];
    },

    /**
     * The overnight window's line above the group: what the window is for, in one plain sentence. Jobs
     * queued for overnight (from the background helper's page) wait for it; nothing else does.
     */
    schedule: function () {
      return [el("p", { class: "kit-muted", text: t("settings.schedule.off") })];
    },

    /**
     * The overnight window (UI plan 9.7, rows B7-B9 as one part): start and stop on the half hour, on the
     * 12-hour clock, and the days. Every change sends the whole window, so it is never half saved; a
     * window with no day is refused by the controller and the box comes back.
     */
    overnight: function (g) {
      const s = g.schedule;
      const send = function (change) {
        edit("shared.schedule.overnight", Object.assign({ start: s.start, stop_by: s.stop, days: s.days }, change));
      };
      const times = [];
      for (let m = 0; m < 24 * 60; m += 30) {
        times.push((m < 600 ? "0" : "") + Math.floor(m / 60) + ":" + (m % 60 ? "30" : "00"));
      }
      // A saved time between the half hours must still be listed.
      const withTime = function (value) {
        return (times.indexOf(value) < 0 ? times.concat([value]).sort() : times).map(function (v) { return [v, time12(v)]; });
      };
      const days = el("fieldset", { class: "set-days" }, [el("legend", { class: "set-label", text: t("settings.schedule.days") })]
        .concat(s.allDays.map(function (day) {
          const box = el("input", { type: "checkbox", dataset: { focus: "day-" + day } });
          box.checked = s.days.indexOf(day) >= 0;
          kit.listen(box, "change", "settings runningLine: box change", function () {
            send({ days: s.allDays.filter(function (d) { return d === day ? box.checked : s.days.indexOf(d) >= 0; }) });
          });
          return el("label", { class: "set-day" }, [box, el("span", { text: t("settings.day." + day) })]);
        })));
      return [el("div", { class: "set-row" }, [
        pick(t("settings.schedule.start"), withTime(s.start), s.start, function (v) { send({ start: v }); }, "start"),
        pick(t("settings.schedule.stop"), withTime(s.stop), s.stop, function (v) { send({ stop_by: v }); }, "stop")]),
        days];
    },

    /**
     * The glossary (UI plan 9.7, row B5): each fixed translation as a chip ("Saropa, German: Saropa") with
     * Remove, then one line to add a term with its translation in one language. Adding a term already
     * listed adds or replaces that language's translation. Every change sends the whole list.
     */
    glossary: function (g) {
      const list = g.glossary.entries;
      const describe = function (entry) {
        const parts = Object.keys(entry.translations).map(function (tag) {
          return t("settings.glossary.pair", { language: languageName(tag), text: entry.translations[tag] });
        });
        return parts.length ? t("settings.glossary.entry", { term: entry.term, translations: parts.join(", ") }) : entry.term;
      };
      const term = el("input", { type: "text", class: "set-input", maxlength: "100", dataset: { focus: "gloss-term" },
        "aria-label": t("settings.glossary.term"), placeholder: t("settings.glossary.term") });
      const text = el("input", { type: "text", class: "set-input", maxlength: "200", dataset: { focus: "gloss-text" },
        "aria-label": t("settings.glossary.translation"), placeholder: t("settings.glossary.translation") });
      const language = el("select", { class: "set-select", "aria-label": t("settings.glossary.language"), dataset: { focus: "gloss-lang" } },
        g.glossary.languages.map(function (c) { return el("option", { value: c, text: languageName(c) + " (" + c + ")" }); }));
      const add = function () {
        const word = String(term.value || "").trim();
        const said = String(text.value || "").trim();
        // Both are needed: a term with no translation would tell a run nothing.
        if (!word || !said) { return; }
        const known = list.some(function (e) { return e.term === word; });
        const next = known ? list.map(function (e) {
          if (e.term !== word) { return e; }
          const translations = Object.assign({}, e.translations);
          translations[language.value] = said;
          return Object.assign({}, e, { translations: translations });
        }) : list.concat([{ term: word, translations: (function () { const o = {}; o[language.value] = said; return o; })() }]);
        edit("shared.glossary", next);
      };
      kit.listen(text, "keydown", "settings runningLine: text keydown", function (event) { if (event.key === "Enter") { add(); } });
      return [list.length ? el("ul", { class: "set-chips" }, list.map(function (entry, i) {
        return chip(describe(entry), null, entry.term, function () {
          edit("shared.glossary", list.filter(function (e, j) { return j !== i; }));
        }, "gloss-" + i);
      })) : el("p", { class: "kit-muted", text: t("settings.glossary.none") }),
      el("div", { class: "set-row" }, [term, language, text,
        kit.button({ label: t("settings.glossary.add"), icon: "add", busyOnClick: false, onClick: add })])];
    },

    /**
     * One folder row's list (B14-B16): Automatic, then the folders the tool found, each with its measured
     * read speed once the drive test ran. Chosen by position, never by a typed path.
     */
    folder: function (g, role, label) {
      const f = g.folders.filter(function (x) { return x.role === role; })[0];
      if (!f) { return null; }
      const choices = [[-1, t("settings.automatic")]].concat(f.choices.map(function (c, i) {
        return [i, c.read === null ? c.folder : t("settings.folders.read", { folder: c.folder, speed: kit.number(c.read) })];
      }));
      const select = el("select", { class: "set-select", "aria-label": label, dataset: { focus: "folder-" + role } },
        choices.map(function (c) { return el("option", { value: String(c[0]), selected: c[0] === f.chosen, text: c[1] }); }));
      select.value = String(f.chosen);
      kit.listen(select, "change", "settings runningLine: select change", function () { context.op("folder", { role: role, index: Number(select.value) }); });
      // A list choice cannot be a link (guide 7.15), so the chosen folder gets a button that opens it. Automatic
      // names no folder, and a folder that is not on this PC has no token: neither gets a button.
      const chosen = f.chosen >= 0 && f.choices[f.chosen] ? f.choices[f.chosen].folder : null;
      const token = chosen ? kit.pathToken(chosen) : null;
      if (!token) { return select; }
      return el("span", { class: "set-row" }, [select, kit.button({ copyPath: true, label: t("settings.folders.open"), kind: "secondary", icon: "folder-opened",
        busyOnClick: false, onClick: function () { context.openRef(token); } })]);
    },

    /** The drive test under the folder rows: its button, what it does, and the speeds it measured. */
    speed: function (g) {
      const speeds = g.speeds.map(function (s) {
        const fill = el("span", { class: "set-speed-fill" });
        fill.style.setProperty("width", s.share + "%");
        return el("li", { class: "set-speed" }, [el("code", { class: "kit-path", text: s.folder }),
          s.skipped ? el("span", { class: "kit-muted", text: t("settings.speed.skipped", { reason: s.skipped }) })
            : el("span", { text: t("settings.speed.line", { read: kit.number(s.read), write: kit.number(s.write) }) }),
          s.skipped ? null : el("span", { class: "set-speed-bar", "aria-hidden": "true" }, fill)]);
      });
      return [
        g.canTest ? el("div", { class: "set-row" }, [kit.button({ label: t("settings.speed.button"), icon: "dashboard",
          onClick: function () { context.op("testSpeed"); } }), el("span", { class: "kit-muted", text: t("settings.speed.note") })]) : null,
        // The drive test's run bar (progress, failure) appears under its button.
        kit.runSlot("speed"),
        speeds.length ? el("ul", { class: "set-list" }, speeds) : null];
    },

    pc: function (f) {
      // Facts only: Python and Ollama status lives in the setup list below, so it is not badged twice here.
      const row = function (label, value) {
        return el("div", { class: "set-fact" }, [el("dt", { text: label }), el("dd", {}, [el("span", { text: value })])]);
      };
      return [el("dl", { class: "set-facts" }, [
        row(t("settings.pc.graphics"), f.graphics ? f.graphics.name : t("settings.pc.none")),
        f.graphics ? row(t("settings.pc.graphics_memory"), f.graphics.freeBytes === null
          ? t("settings.pc.total", { total: gb(f.graphics.memoryBytes) })
          : t("settings.pc.of_free", { total: gb(f.graphics.memoryBytes), free: gb(f.graphics.freeBytes) })) : null,
        row(t("settings.pc.memory"), t("settings.pc.of_free", { total: gb(f.memory.totalBytes), free: gb(f.memory.freeBytes) })),
        row(t("settings.pc.python"), f.python || t("kit.unknown")),
        f.ollama ? row(t("settings.pc.ollama"), f.ollama.installed
          ? t("settings.pc.installed", { version: f.ollama.version || t("kit.unknown") }) : t("settings.pc.missing")) : null
      ].concat(f.drives.map(function (d) {
        return row(t("settings.pc.drive", { folder: d.path }), t("settings.pc.gb", { value: gb(d.freeBytes) }));
      })))];
    },

    /**
     * The setup list. Its header counts the open items, so this section starts straight with them. primaryOk: no save bar or
     * confirmation holds the primary, so the first fix is the tab's one primary button.
     * fix: {fixing: item id or null, result: the last fix's outcome or null, folderRun: "create all"
     * progress or null, folderResults: its outcome per folder}.
     */
    setup: function (pc, primaryOk, fix) {
      const s = pc.setup;
      slots = {};
      // An unreadable list carries its fix: Re-check reads the setup again (UI guide 7.11).
      if (!s) {
        return [el("p", { class: "kit-muted", text: t("settings.setup.unavailable") }),
          el("div", { class: "set-row" }, kit.button({ label: t("settings.setup.recheck"), icon: "refresh",
            onClick: function () { context.op("recheck"); } }))];
      }
      let primaryUsed = !primaryOk;
      const rows = s.open.map(function (item) {
        const size = item.downloadBytes ? (item.downloadBytes / 1e9).toFixed(1) : null;
        // Only the first fixable item gets the primary look; the rest stay secondary (one primary per tab).
        const isPrimary = item.fixable && !primaryUsed;
        if (isPrimary) { primaryUsed = true; }
        const running = fix.fixing === item.id;
        // The confirmation for this row's fix goes here, beside the button that asked.
        // The same box also takes the fix's run bar (progress, failure), so both stay beside the button.
        slots[item.id] = slotBox("fix:" + item.id);
        // One signal per item: the badge in its head. The item has no colored border of its own.
        return tag(el("li", { class: "set-item", dataset: { id: item.id } }, [
          el("div", { class: "set-item-head" }, [el("span", { text: sentence(item) }),
            kit.status({ level: item.level, word: item.state === "unknown" ? t("settings.setup.unknown_word") : undefined }).node]),
          // What the check read, under the sentence: plain text, so the card keeps its one status signal.
          factLines(item),
          item.admin ? el("p", { text: t("settings.setup.admin") }) : null,
          // A fix shows what it changes; a step the person follows can be copied. Choosing a model is a
          // control on Setup > Engine, so it gets a button there instead of a command to copy.
          // A fixable item that also carries steps (the model-folder conflict: advice and the folder to paste
          // into the Ollama app) shows them under the change, so the advice does not vanish behind the button.
          // A model download is named by the sentence above and sized by its button, so its one line says nothing new.
          item.fixable ? [size && item.preview.length === 1 ? null : el("ul", { class: "set-lines" }, item.preview.map(function (l) { return el("li", { text: l }); }))]
            .concat((item.steps || []).map(stepLine))
            : item.choose ? null : (item.steps || []).map(stepLine),
          el("div", { class: "set-row" }, [
            // Fix: this item showed "python scripts/translate.py models table", a path an installed
            // copy does not have; the button opens the tab where the model is chosen.
            item.choose ? kit.button({ label: t("settings.setup.choose_model"), icon: "settings-gear", busyOnClick: false,
              onClick: function () { context.send({ type: "command", command: "saropaTranslate.openScreen", args: "engines" }); } }) : null,
            // The model-folder card names folders; this opens their list (Engine > Find Unused Ollama Files) and reads
            // them at once, where each folder has Open Folder, Move and Delete. Fix: the card gave no way to reach them.
            item.folders ? kit.button({ label: t("settings.setup.show_folders"), icon: "folder-opened", busyOnClick: false,
              onClick: function () { context.send({ type: "command", command: "saropaTranslate.openScreen", args: ["engines", { blobs: "scan" }] }); } }) : null,
            // While its fix runs the row shows the run in place of the button.
            // During "create all" the one Stop is beside the count above the list.
            running ? runningLine(null, !fix.folderRun) : null,
            item.fixable && !running ? kit.button({ label: size ? t("settings.setup.download", { size: size }) : (item.fixLabel || t("settings.setup.fix")),
              // One fix at a time: the other rows wait for the running one.
              kind: isPrimary ? "primary" : "secondary", disabled: Boolean(fix.fixing),
              icon: size ? "cloud-download" : "wrench", onClick: function () { context.op("fix", { id: item.id }); } }) : null,
            item.recheck ? kit.button({ label: t("settings.setup.recheck"), icon: "refresh",
              onClick: function () { context.op("recheck"); } }) : null
          ]),
          fix.result && fix.result.id === item.id ? fixLine(fix.result) : null,
          slots[item.id]
        ]), item.level === "attention" || item.level === "problem");
      });
      // What could not be checked: muted text with no status icon, and no count anywhere (rule 7.11).
      // The "using the automatic pick" note carries its one-click Make Default, and its outcome (with Undo, or the
      // failure with what to do) stands in the same card, with the run while it works.
      const notes = (s.notes || []).map(function (i) {
        if (i.makeDefault) { slots[i.id] = slotBox("fix:" + i.id); }
        const own = fix.result && fix.result.id === i.id ? fixLine(fix.result) : null;
        return tag(el("div", { class: "set-note" }, [el("p", { class: "kit-muted", text: sentence(i) })].concat(factLines(i), [
          // No second Make Default while the saved one still offers Undo: the note goes at the next check.
          i.makeDefault && !(fix.result && fix.result.id === i.id && fix.result.undo) ? el("div", { class: "set-row" }, [
            fix.fixing === i.id ? runningLine(null, true)
              : kit.button({ label: t("settings.setup.make_default"), kind: "secondary", icon: "check", disabled: Boolean(fix.fixing),
                onClick: function () { context.op("makeDefault", { id: i.id }); } })]) : null,
          own, i.makeDefault ? slots[i.id] : null])), false);
      });
      // The items that are fine are exactly what the "Needs attention" view leaves out.
      const fine = s.fine.length ? tag(more("settings.setup.fine", t("settings.setup.fine_title"), s.fine.length,
        s.fine.map(function (i) { return el("li", { text: sentence(i) }); }), kit.tp("settings.setup.fine", s.fine.length)), false) : null;
      // A fixed item leaves the open list, so its outcome then stands above the list.
      const listed = function (id) { return s.open.concat(s.notes || []).some(function (i) { return i.id === id; }); };
      const gone = fix.result && !listed(fix.result.id) ? fixLine(fix.result) : null;
      // A recheck can drop the row while its fix still runs; the progress and Stop must not go with it.
      const orphan = fix.fixing && !fix.folderRun && !listed(fix.fixing) ? runningLine() : null;
      // Two or more missing folders: one button for all of them, its question, count and outcomes.
      slots[ALL_FOLDERS] = slotBox("fix:" + ALL_FOLDERS);
      const folders = s.open.filter(function (i) { return i.folder; }).length;
      const all = fix.folderRun
        ? runningLine(t("settings.setup.creating", { done: fix.folderRun.done, total: fix.folderRun.total }), true, true)
        : folders > 1 ? el("div", { class: "set-row" }, kit.button({ label: t("settings.setup.create_all"), icon: "new-folder",
          disabled: Boolean(fix.fixing), onClick: function () { context.op("fixFolders"); } })) : null;
      const outcomes = fix.folderResults.map(fixLine);
      return [orphan, gone, all, slots[ALL_FOLDERS]].concat(outcomes,
        [rows.length ? el("ul", { class: "set-list" }, rows) : null], notes, [fine]);
    },

    history: function (records) {
      if (!records) { return [el("p", { class: "kit-muted", text: t("settings.history.unavailable") })]; }
      if (!records.length) { return [el("p", { class: "kit-muted", text: t("settings.history.none") })]; }
      return [el("ul", { class: "set-list" }, records.map(function (r) {
        const who = i18n.has("settings.who." + r.who) ? t("settings.who." + r.who) : r.who;
        return el("li", { class: "set-change" }, [
          el("div", { class: "set-row" }, [kit.relTime(r.when), el("span", { text: t("settings.history.by", { who: who }) }),
            r.scope !== "shared" ? el("span", { text: r.scope.replace("project:", "") }) : null]),
          el("div", { text: t("settings.change_line", { what: pathName(r.path), from: words(r.from, r.path), to: words(r.to, r.path) }) }),
          r.reason ? el("div", { class: "kit-muted", text: r.reason }) : null]);
      }))];
    },

    /**
     * The background helper's state and signals, under the helper group's settings (plan 4.3). Developer facts
     * only: the helper's line and buttons are on the "Background and idle runs" card at the top, so a
     * stopped helper is a plain fact here, said once with its fix in that card.
     */
    helper: function (dev) {
      const unknown = function () { return el("p", { class: "kit-muted", text: t("settings.dev.unknown") }); };
      const h = dev.helper;
      const helper = h ? el("p", { class: "set-row" }, [el("span", { text: h.running
        ? t("settings.dev.helper_running", { state: h.state || t("kit.unknown"), jobs: h.jobs })
        : t("settings.dev.helper_off") })]) : unknown();
      const signals = dev.signals ? more("settings.dev.signals", t("settings.dev.signals"), dev.signals.length,
        dev.signals.map(function (s) { return el("li", { text: s.name + ": " + s.value }); })) : unknown();
      return [el("h3", { text: t("settings.dev.helper") }), helper, signals];
    },

    /**
     * The checked projects, read only, inside the "Changes allowed" row (E2). This window never allows or
     * stops changes for another project (UI plan 4.3b P9): the line under the list says where that is done,
     * with Open Projects.
     */
    projects: function (dev) {
      if (!dev.projects) { return el("p", { class: "kit-muted", text: t("settings.dev.unknown") }); }
      const list = !dev.projects.length
        ? el("p", { class: "kit-muted", text: t("settings.dev.projects_none") })
        : el("ul", { class: "set-list" }, dev.projects.map(function (p) {
          // A protected project is permanently read-only: lock and sentence, plain information (7.11).
          if (p.protected) {
            return tag(el("li", { class: "set-item" }, [el("strong", { text: p.name }), el("code", { class: "kit-path", text: p.path }),
              el("p", { class: "set-approval" }, [kit.icon("lock"),
                el("span", { text: t("settings.project.protected", { name: p.name }) })])]), false);
          }
          // Not allowing changes is a valid choice (owner ruling): neutral, never a warning. Badge only, no
          // border: one signal per project row.
          return tag(el("li", { class: "set-item" }, [
            el("div", { class: "set-item-head" }, [el("strong", { text: p.name }),
              kit.status({ level: p.approved ? "ok" : "neutral",
                word: t(p.approved ? "settings.dev.approved" : "settings.dev.not_approved") }).node]),
            el("code", { class: "kit-path", text: p.path }),
            // The row's own link to that project's Languages page (the sentence below points to it).
            el("p", { class: "kit-muted" }, [el("span", { text: t("settings.dev.row_link", { ref: kit.enc(p.path || p.name) }) })])]), false);
        }));
      return [list, el("p", { class: "kit-muted", text: t("settings.dev.projects_where") }),
        el("div", { class: "set-row" }, kit.button({ label: t("settings.dev.open_projects"), icon: "go-to-file",
          busyOnClick: false, onClick: openProjects }))];
    },

    /** The tool's own build steps (developer only), in the last section. */
    dev: function () {
      // The buttons say what they do but not to what, so one line says it is the tool itself.
      return [kit.about(t("settings.dev.build_about")),
        el("div", { class: "set-row" }, DEV_MODES.map(function (mode) {
        return kit.button({ label: t("settings.dev." + mode), onClick: function () { context.op("build", { mode: mode }); } });
        // The release preview stands beside the build steps; the real release stays in a terminal.
      }).concat(kit.button({ label: t("settings.dev.release"), onClick: function () { context.op("release"); } })))];
    }
  };

  // ------------------------------------------------------------ catalog groups

  /** The line under a row whose choice a PC variable replaces, with the fix to copy (ruling O-S4). */
  function overrideLine(o) {
    return el("div", { class: "set-override" }, [
      el("p", { class: "set-row" }, [kit.status({ level: "attention", compact: true }).node,
        el("span", { text: t("settings.override", { name: o.name }) })]),
      // Fix (7.11): the warning always comes with its fix. The tool's command to copy when it sent one;
      // otherwise one plain sentence saying what to do and where.
      // A bare command with a Copy button does not say what running it does, so a sentence leads it.
      o.fix ? [el("p", { class: "kit-muted", text: t("settings.override_run") }), copyLine(o.fix)]
        : el("p", { class: "kit-muted", text: t("settings.override_fix", { name: o.name }) })]);
  }

  /** The part an older control draws inside its catalog row (chips, folder lists, the project list). */
  function bespoke(row, g, state) {
    if (row.part === "languages") { return draw.languages(g); }
    if (row.part === "words") { return draw.words(g); }
    // UI plan 9.7: the glossary editor and the overnight window.
    if (row.part === "glossary") { return draw.glossary(g); }
    // The window reads the saved schedule; without it (no settings read yet) the row shows nothing rather than fail.
    if (row.part === "overnight") { return g && g.schedule ? draw.overnight(g) : null; }
    if (row.part.indexOf("folder:") === 0) { return draw.folder(g, row.part.slice(7), row.label); }
    // Drawn for everyone: the checked projects are a read-only list, not a developer function.
    if (row.part === "projects") { return draw.projects({ projects: state.checkedProjects || null }); }
    return null;
  }

  // ------------------------------------------------------------ background and idle runs (UI plan 4.3 section 2)

  /** A subsection's title inside a section: smaller than the section's own, so it reads as part of it. */
  function subheading(key) {
    return el("h3", { class: "set-sub", text: t(key) });
  }

  /**
   * The "Background and idle runs" card (UI plan 4.3 section 2): the "Translate when the PC is idle" switch,
   * directly under it the one line about the background helper, then the overnight window under its own
   * subheading. `h` is that line (null from an older extension), `sw` the switch's row and reasons.
   */
  function drawBackground(section, h, sw, state) {
    const found = [];
    // The saved settings the overnight window part reads (null before the first settings check).
    const groups = (state.settings && state.settings.groups) || null;
    // The switch's row is a settings row like any other: its Explain toggle, its outcome and its run bar come with it. The
    // overnight window's rows follow the helper's line (moved here from "When translation runs", owner complaint):
    // the window times the helper's overnight jobs, so it belongs with the helper and the idle switch.
    const rows = (sw ? sw.rows : []).map(function (row) {
      const node = drawRow(row, groups, state, sw.reasons);
      found.push({ node: node, text: searchText(row) });
      return node;
    });
    // The idle switch (A20) leads; every other row on this card belongs to the overnight window.
    const isSwitch = function (i) { return sw.rows[i].id.split(":")[0] === "A20"; };
    const switchRows = rows.filter(function (_node, i) { return isSwitch(i); });
    const windowRows = rows.filter(function (_node, i) { return !isSwitch(i); });
    // What the window is for, said once above its rows, only when the window is on this card.
    const night = (sw ? sw.rows : []).some(function (row) { return row.part === "overnight"; });
    // Each part below the switch is searched by its own words, and wants attention only while something is wrong.
    const part = function (parts, wants) {
      if (!parts) { return null; }
      const node = tag(el("div", { class: "set-extra" }, parts), wants);
      found.push({ node: node, text: null });
      return node;
    };
    const helper = h ? part(drawHelper(h), h.level === "attention") : null;
    // Fix: the window's times and days stood between the idle switch and its status with no title, so they read
    // as part of the switch. A row of the window that wants attention keeps the whole block in view.
    // Screen density: two time pickers and seven day boxes are set once, so they are a closed section whose header
    // says the saved window.
    const saved = groups && groups.schedule ? groups.schedule : null;
    const overnight = windowRows.length ? part([kit.fold({ id: "settings.overnight", title: t("settings.schedule.window_title"), class: "set-overnight",
      fact: saved ? t("settings.schedule.fact", { start: time12(saved.start), stop: time12(saved.stop) }) : t("settings.schedule.window_fact"),
      children: [night ? draw.schedule()[0] : null, el("ul", { class: "set-settings" }, windowRows)] }).node],
      windowRows.some(function (node) { return node.classList.contains("set-wants"); })) : null;
    section.rows = found;
    section.text = section.title.toLowerCase();
    return [switchRows.length ? el("ul", { class: "set-settings" }, switchRows) : null, helper, overnight];
  }

  /**
   * The one line about the background helper, and the buttons that belong to it. The extension decides which
   * line (helperClick.ts), so the card says one thing about the helper. A warning's line says what to do, and
   * its buttons are named for the act; the section header carries the one warning mark.
   */
  function drawHelper(h) {
    const words = h.code === "waiting" ? kit.tp("settings.helper.waiting", h.waiting, { count: kit.number(h.waiting) })
      : t("settings.helper." + h.code);
    const mark = h.spinner ? kit.spinner() : h.level ? kit.status({ level: h.level, compact: true }).node : null;
    const parts = [el("p", { class: "set-row", role: "status" }, [mark, el("span", { text: words })])];
    if (h.skipped.length) {
      parts.push(el("ul", { class: "set-list" }, h.skipped.map(function (s) {
        // The helper's reason codes are known words; an unknown one from a newer helper shows the code itself.
        const known = ["not_included", "read_only", "changes_not_allowed", "unreadable"].indexOf(s.why) >= 0;
        return el("li", { text: s.project + ": " + (known ? t("settings.idle.skip." + s.why, { ref: kit.enc(s.project) }) : s.why) });
      })));
    }
    // With no project to run, the fix is on Setup > Projects, and the button afterwards only asks again.
    const again = h.openProjects;
    const buttons = [
      h.openProjects ? kit.button({ label: t("settings.dev.open_projects"), icon: "go-to-file", busyOnClick: false,
        onClick: openProjects }) : null,
      // The act that clears the warning is the blue one (UI guide 5.2).
      h.retry ? kit.button({ label: t(again ? "settings.idle.retry" : "settings.helper.try_again"), kind: !again ? "action" : "secondary",
        icon: "refresh", disabled: h.busy, onClick: function () { context.op("idleRetry"); } }) : null,
      // The act that clears the agent-session warning: stops the helper and starts a clean one.
      h.restart ? kit.button({ label: t("settings.helper.restart"), kind: "secondary", icon: "refresh",
        onClick: function () { context.op("helperRestart"); } }) : null,
      h.stop ? kit.tuck(kit.button({ label: t("settings.helper.stop"), kind: "secondary", icon: "debug-stop",
        onClick: function () { context.op("helperStop"); } })) : null,
      // Fix (7.11): missing tool files are cleared by naming the tool folder, so the button opens that folder
      // picker (the same command as Translate's card), not every VS Code setting.
      h.changeTool ? kit.button({ label: t("settings.idle.change_tool"), kind: "secondary", icon: "folder-opened", busyOnClick: false,
        onClick: function () { context.command("saropaTranslate.chooseRepoFolder"); } }) : null,
      // What went wrong in detail is only in the log, one click away.
      h.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { context.openRef(h.logRef); } }) : null,
      h.openFolder ? kit.tuck(kit.button({ label: t("settings.idle.open_log_folder"), kind: "secondary", icon: "folder-opened",
        copyPath: function () { context.op("copyHelperLogs"); }, busyOnClick: false, onClick: function () { context.op("openHelperLogs"); } })) : null
    ].filter(Boolean);
    if (buttons.length) { parts.push(el("div", { class: "set-row" }, buttons)); }
    // A Stop that did not work says so here, under its button, with what to do.
    if (h.stopFailed) { parts.push(el("p", { class: "set-row", role: "alert", text: t("settings.helper.stop_failed") })); }
    // What the last restart left to say: restarted by itself, or a job runs so nothing was stopped, or it failed.
    // Each note's key is a static literal (not built from the note name) so the string-key scan and the translation
    // catalog see every key; the one catalog entry per note stays the single source of the text.
    const restartTexts = {
      auto: t("settings.helper.restart_auto"),
      busy: t("settings.helper.restart_busy"),
      failed: t("settings.helper.restart_failed")
    };
    if (h.restartNote && restartTexts[h.restartNote]) { parts.push(el("p", { class: "set-row", text: restartTexts[h.restartNote] })); }
    return parts;
  }

  // ------------------------------------------------------------ the open project (first section)

  /** Switch to Setup > Projects, the one list of every project (UI plan 4.3b). */
  function openProjects() {
    context.send({ type: "switchTab", tab: "projects" });
  }

  /** Open the Translate home, where the project is checked (W9: Overview's place); languages are on Setup > Languages. */
  function openOverview() {
    context.send({ type: "command", command: "saropaTranslate.openScreen", args: "translate" });
  }

  /**
   * The open project's approval, only as the fix of the assistant picks it blocks (UI plan 4.3, item 6b; UI
   * guide 7.11): a protected project gets one plain read-only sentence and no button (Allow Changes could never
   * work there); a project the tool has not checked yet gets a neutral sentence and Open Overview, which checks
   * it; a project that does not allow changes gets Allow Changes. An allowed project shows nothing here: the
   * Allowed / Not allowed switch is on Setup > Languages. One click is the act (owner ruling): the button sends
   * its one-click token, and only a real click (event.isTrusted) sends it. A refusal stands under the button.
   */
  function projectApproval(a, name) {
    // Allowed, with nothing to say about a click: no line at all (one fact, said on the Languages page).
    if (!a || (a.known && a.allowed && !a.refusal && !a.note)) { return null; }
    if (a.protected) {
      // Neutral, not a warning: nothing on screen or outside it can clear a protected folder's state.
      return el("p", { class: "set-approval" }, [kit.icon("lock"), el("span", { text: t("settings.project.protected", { name: name }) })]);
    }
    if (!a.known) {
      return el("div", { class: "set-row" }, [el("span", { class: "kit-muted", text: t("settings.project.unlisted", { name: name, ref: kit.enc(name) }) }),
        kit.button({ label: t("settings.project.open_overview"), icon: "go-to-file", busyOnClick: false, onClick: openOverview })]);
    }
    // One signal per state: a plain icon beside the words (the section header carries the status badge). A
    // click that just allowed changes leaves only its refusal or note, so the button goes with the warning.
    const line = a.allowed ? null : el("p", { class: "set-approval" }, [kit.icon("warning", { tone: "warn" }),
      el("span", { text: t("settings.project.blocked") })]);
    // Plan 5.1 (item 4): Allow Changes is the safe fix of the "not allowed" warning beside it.
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    const button = a.allowed ? null : kit.button({ label: t(a.busy ? "kit.approval.allowing" : "settings.dev.approve"), kind: "secondary",
      disabled: Boolean(a.busy), busyOnClick: false, onClick: function (event) {
        // Without a token (an older host) the op runs, and the extension says nothing changed beside the button.
        if (!a.token) { context.op("approve", { name: name, open: true }); return; }
        // A click a script makes sends nothing: only a person's click may change the approval.
        if (event && event.isTrusted === false) { return; }
        // The label says what is happening at the click (UI guide 7.12), before the extension answers.
        const words = event && event.currentTarget ? event.currentTarget.querySelectorAll(".btn-label")[0] : null;
        if (words) { words.textContent = t("kit.approval.allowing"); }
        context.confirm(a.token);
      } });
    return el("div", { class: "set-approval-block" }, [line || button ? el("div", { class: "set-row" }, [line, button]) : null,
      // The tool's reason for a refused click, right under the button that caused it, with its log.
      a.refusal ? el("p", { class: "set-notice", role: "alert" }, [kit.status({ level: "problem", compact: true }).node,
        el("span", { text: a.refusal.line }),
        a.refusal.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
          onClick: function () { context.openRef(a.refusal.logRef); } }) : null]) : null,
      // A click that changed nothing (an out-of-date screen) is said here, as plain information.
      a.note ? el("p", { class: "kit-muted", role: "status", text: a.note }) : null]);
  }

  /**
   * The "This project" section (UI plan 4.3): only what assistants may do in this project (C8-C11), with Allow
   * Changes while the project blocks those picks. The languages and the approval switch are on Setup > Languages.
   * With no folder open it is one neutral sentence: no warning, since opening a folder is the person's choice.
   */
  function drawProject(p, g, state) {
    if (!p || !p.name) { return [el("p", { class: "kit-muted", text: t("settings.project.none") })]; }
    const a = p.approval;
    // The approval line wants attention while it is not allowed (and allowable), or has something to say about a click.
    const approvalWants = Boolean(a && ((a.known && !a.protected && !a.allowed) || a.refusal || a.busy || a.note));
    const reasons = p.reasons || [];
    said = {};
    // The line with Allow Changes above the rows says why they are off, so each row only carries it as its (i).
    if (a && a.known && !a.allowed) { p.rows.forEach(function (row) { if (row.disabled && row.reason) { said[row.reason] = true; } }); }
    return [keep(tag(projectApproval(a, p.name), approvalWants), "approval"),
      // The approval click's progress or failure appears under its button, in this section.
      kit.runSlot("approval"),
      p.rows.length ? el("ul", { class: "set-settings" }, p.rows.map(function (row) { return drawRow(row, g, state, reasons); })) : null];
  }

  /**
   * One setting row: its label, Explain, control and the lines that belong to it (override, unsaved, the
   * switch's outcome, its confirmation). Red or yellow only when the row itself is the reason; `reasons`
   * (the section's) say which row that is for the "Needs attention" view.
   */
  function drawRow(row, g, state, reasons) {
    // Jargon in the catalog's name is shown in plain words (the original is in the info tooltip); the row is
    // copied so the controls below, which name themselves from row.label, agree with what is shown.
    const plain = plainName(row.label);
    if (plain.original) { row = Object.assign({}, row, { label: plain.text }); }
    // The label is made first: the Explain toggle points a screen reader at it.
    const label = el("span", { class: "set-setting-label", text: row.label });
    const info = infoParts(row, label);
    const status = el("span", { class: "set-row-status", role: "status" });
    let control = null;
    let below = null;
    if (row.kind === "toggle") {
      control = switchControl(row, status);
      kit.append(status, toggleOutcome(row));
    } else if (row.kind === "pick") {
      control = pickControl(row, status);
      // Every list saves at once, so its outcome stands in the row like a switch's.
      kit.append(status, toggleOutcome(row));
      // The backups row also carries the manual clean-up and its result.
      if (row.cleanup) { below = cleanupControl(row); }
    } else if (row.kind === "protected") {
      below = protectedControl(row);
      kit.append(status, toggleOutcome(row));
    } else if (row.kind === "ollama") {
      below = ollamaControl(row);
      kit.append(status, toggleOutcome(row));
    } else if (row.kind === "path" || row.kind === "action") {
      // A chosen folder or Resume says its outcome in the row like a switch does.
      control = row.kind === "path" ? pathControl(row) : actionControl(row);
      kit.append(status, toggleOutcome(row));
    } else if (row.kind === "flags") {
      below = flagsControl(row);
      // A flag choice saves at once, so its outcome stands in the row.
      kit.append(status, toggleOutcome(row));
    } else if (row.kind === "value") {
      control = valueControl(row);
    } else {
      below = bespoke(row, g, state);
    }
    // The same box also takes the row's saving spinner or failure (its run bar), beside its control.
    rowSlots[row.id] = slotBox("row:" + row.id);
    // One signal per status: the override line and the save note carry their own icon, so the row gets no
    // colored border on top of them.
    // A job kind switch (B30-B32) stands indented under the master switch it depends on.
    const node = el("li", { class: row.sub ? "set-setting set-setting-sub" : "set-setting", dataset: { row: row.id } }, [
      el("div", { class: "set-setting-head" }, [el("span", { class: "set-setting-name" },
        [label, plain.original ? infoTip(plain) : null, extras(row, info)]),
      // The save note stands beside the control (small, borderless), not in a line of its own below.
      el("span", { class: "set-setting-control" }, [status, control])]),
      info.about,
      // What turning this on or raising it allows: the catalog's sentence, always visible now that the click acts at
      // once (it used to be the confirmation question).
      row.confirm && row.kind !== "protected" ? saidOnce(row.confirm, "p") : null,
      below,
      row.override ? overrideLine(row.override) : null,
      // The same for a PC variable's command: say what it is for before offering Copy.
      row.env && row.env.fix ? [el("p", { class: "set-note", text: t("settings.env_run") }), copyLine(row.env.fix)] : null,
      rowSlots[row.id]
    ]);
    return keep(tag(node, rowWants(row, reasons, state)), "row:" + row.id);
  }

  /** The extra parts a group holds besides its rows: the schedule line, the drive test, the helper state. */
  function groupExtras(id, g, state) {
    // The overnight window's line moved with the window to the "Background and idle runs" card (drawBackground);
    // an older extension that still sends the window in this group keeps the line beside it.
    if (id === "schedule") {
      const hasWindow = (state.settings && state.settings.catalog || []).some(function (group) {
        return group.id === "schedule" && group.rows.some(function (row) { return row.part === "overnight"; });
      });
      return { before: hasWindow ? draw.schedule() : null, after: null };
    }
    if (id === "folders") { return { before: null, after: draw.speed(g) }; }
    if (id === "helper" && state.dev) { return { before: null, after: draw.helper(state.dev) }; }
    return { before: null, after: null };
  }

  /**
   * A whole catalog group: its explanation, extras and rows. Each row and extra is kept with the words it
   * is found by, so the search can hide rows without redrawing.
   */
  function drawGroup(group, g, state) {
    const section = sections[group.id];
    said = {};
    // One place for all its rows ("Saved in VS Code's settings."): the group's (i) says it once.
    const places = group.rows.map(placeNote).filter(Boolean);
    keptNote = places.length > 1 && places.every(function (p) { return p === places[0]; }) ? places[0] : null;
    const extras = groupExtras(group.id, g, state);
    const found = [];
    const rows = group.rows.map(function (row) {
      const node = drawRow(row, g, state, group.reasons || []);
      found.push({ node: node, text: searchText(row) });
      return node;
    });
    const wrap = function (parts, wants) {
      if (!parts) { return null; }
      const node = tag(el("div", { class: "set-extra" }, parts), wants);
      found.push({ node: node, text: null });
      return node;
    };
    // The helper's line and the idle switch are on the "Background and idle runs"
    // card, so no group's own part holds a warning: all of them are calm.
    const before = wrap(extras.before, false);
    const after = wrap(extras.after, false);
    // The helper's part is kept after its Start or Stop click, when it no longer wants attention.
    if (group.id === "helper") { keep(after, "helper"); }
    section.rows = found;
    // Found by the tool's name and by the plain one.
    const plainGroup = plainName(group.label);
    section.text = (group.label + " " + plainGroup.text + " " + group.about).toLowerCase();
    const inHeader = keptNote ? " " + keptNote : "";
    keptNote = null;
    return [kit.about(group.about + inHeader + (plainGroup.original ? " " + t("settings.plain.tip", { name: plainGroup.original, meaning: plainGroup.meaning }) : "")), before,
      rows.length ? el("ul", { class: "set-settings" }, rows) : el("p", { class: "kit-muted", text: t("settings.group.empty") }),
      after];
  }

  /** The part of the older view model a group's own parts read, so a group redraws only for its own data. */
  function legacyFor(id, g, state) {
    if (!g) { return null; }
    if (id === "languages") { return { languages: g.languages, words: g.words, glossary: g.glossary }; }
    // The overnight window part reads the saved window (UI plan 9.7).
    if (id === "schedule") { return { schedule: g.schedule }; }
    if (id === "folders") { return { folders: g.folders, speeds: g.speeds, canTest: g.canTest }; }
    if (id === "helper") { return state.dev || null; }
    // The checked projects read their own list, so they redraw for everyone, not only with developer functions on.
    if (id === "checked_projects") { return { projects: state.checkedProjects || null }; }
    return null;
  }

  // ------------------------------------------------------------ sections

  /** What stands above a part's content while its check has no data yet, or has failed. */
  function partNotes(part, hasData) {
    // The failure card itself stands at the top of the tab (paintFailures); the section only marks its
    // values as the last good ones, so one failure is not shown twice.
    if (part.phase === "failed") {
      return [hasData && part.lastGood ? el("p", { class: "kit-last-good-label" }, kit.relTime(part.lastGood, "settings.last_good")) : null];
    }
    return hasData ? [] : [kit.firstCheck("list").node];
  }

  /** Redraw one section when its signature changed; keyboard focus returns to the same control. */
  function paint(id, signature, build) {
    const section = sections[id];
    const next = JSON.stringify(signature);
    if (signatures[id] === next) { return; }
    signatures[id] = next;
    if (signature === null) { section.body.replaceChildren(); return; }
    const active = root.document.activeElement;
    const focus = active && active.getAttribute && holder.contains(active) ? active.getAttribute("data-focus") : null;
    section.body.replaceChildren();
    kit.append(section.body, build());
    if (focus) {
      const again = ["button", "input", "select"].reduce(function (found, tag) {
        return found || Array.prototype.find.call(section.body.querySelectorAll(tag), function (n) {
          return n.getAttribute("data-focus") === focus;
        });
      }, null);
      if (again) { again.focus(); }
    }
  }


  /**
   * One collapsible section, made the first time its id is needed (catalog groups come with the tool's
   * catalog). All start closed; the setup list opens itself while it has a step.
   */
  function sectionFor(id, title) {
    if (sections[id]) {
      // A catalog group's name comes from the tool and can change with the message language.
      if (sections[id].title !== title) {
        sections[id].title = title;
        sections[id].fold.update({ title: title });
      }
      return sections[id];
    }
    const body = el("div", { class: "set-body" });
    // Also the home of the run bar of a button in this section (a build step, Re-check).
    const confirm = kit.runSlot("section:" + id);
    confirm.classList.add("set-confirm");
    // Style guide 7.17: every section header carries its count pill from the start (0 until paintSummaries counts the rows),
    // so a section never exists for a moment without one.
    const part = kit.fold({ id: "settings." + id, title: title, class: "set-section", titleClass: "set-title",
      count: 0, countLabel: kit.tp("settings.count.settings", 0),
      // The person's own close is noted, so the filter does not reopen the section on the next redraw.
      onToggle: function (open) { closedHere[id] = !open; },
      children: [confirm, body] });
    part.node.dataset.section = id;
    sections[id] = { node: part.node, fold: part, body: body, confirm: confirm, title: title, rows: null, text: null,
      level: null, failed: false };
    return sections[id];
  }

  /**
   * A section header's note: the problem and the act that clears it, by name. Fix (owner: the header said
   * "use the fix below" and never what the fix was): the setting or variable is named in the words.
   * `rows` are the section's own, `approval` the open project's (for a refused Allow Changes).
   */
  function reasonNote(reason, rows, approval) {
    const list = rows || [];
    const find = function (test) { return list.filter(test)[0] || null; };
    if (reason === "approval_refused") {
      // The tool's own reason says what to do.
      const line = approval && approval.refusal ? approval.refusal.line : "";
      return t("settings.reason_note.approval_refused", { reason: line });
    }
    if (reason === "override") {
      const row = find(function (r) { return r.override || (r.env && r.env.level === "attention"); });
      const name = row ? (row.override ? row.override.name : row.env.name) : "";
      return t("settings.reason_note.override", { name: name });
    }
    if (reason === "refused" || reason === "alerts_off" || reason === "unattended") {
      const row = find(function (r) {
        if (reason === "refused") { return r.outcome && r.outcome.phase === "refused"; }
        if (reason === "alerts_off") { return r.id === "A21"; }
        return r.id === "B59" || r.id === "C8";
      });
      return t("settings.reason_note." + reason, { setting: row ? row.label : "" });
    }
    return t("settings.reason_note." + reason);
  }

  /** The setup header's note: the first open item and the name of its button, or its first step to follow. */
  function setupNote(item) {
    const problem = sentence(item);
    const size = item.downloadBytes ? (item.downloadBytes / 1e9).toFixed(1) : null;
    // The same order as the buttons the item draws.
    const act = item.choose ? t("settings.setup.choose_model") : item.folders ? t("settings.setup.show_folders")
      : item.fixable ? (size ? t("settings.setup.download", { size: size }) : (item.fixLabel || t("settings.setup.fix")))
        : null;
    if (act) { return t("settings.setup.note", { problem: problem, act: act }); }
    // No button of its own: the first step to follow says what to do, else Re-check is all there is.
    const step = (item.steps || [])[0];
    if (step) { return problem + " " + step.text; }
    return item.recheck ? t("settings.setup.note", { problem: problem, act: t("settings.setup.recheck") }) : problem;
  }

  /** True while a fix runs or its outcome is on show, so the setup list stays where the click was. */
  function fixShown(state) {
    return Boolean(state.fixResult || state.fixing || (state.folderResults || []).length);
  }

  /**
   * The one line a closed section shows when nothing is wrong: what is inside it, in plain words. The two
   * fixed cards and the tool's own sections have a string; a catalog group reads the first sentence of its own
   * explanation, so a new group of the tool is described without a screen change.
   */
  function inside(id, groups) {
    if (id === PROJECT) { return t("settings.inside.project"); }
    if (id === BACKGROUND) { return t("settings.inside.background"); }
    if (i18n.has("settings.inside." + id)) { return t("settings.inside." + id); }
    const group = (groups || []).filter(function (g) { return g.id === id; })[0];
    if (!group || !group.about) { return null; }
    // The first sentence only: the whole explanation is inside the section, under its own title.
    const first = /^[^.]*\./.exec(group.about);
    return first ? first[0] : group.about;
  }

  /**
   * Each section's header: how many things it holds and its status, so a closed section never hides a
   * warning or a failed check. A catalog group takes the level the controller worked out and says its
   * first reason on the header.
   */
  function paintSummaries(state, groups) {
    const settings = state.settings || {};
    const pc = state.pc || {};
    // `count` is what the section holds, always a number (0 is shown as "0 ..."); `unit` is the plural string base naming it.
    const put = function (id, count, level, note, unit) {
      if (!sections[id]) { return; }
      const before = sections[id].level;
      const wasWarning = before === "problem" || before === "attention";
      // The first paint, and a section still being checked, have no earlier verdict: a warning found by the
      // first read is the screen's default (closed folds stay closed until the person opens them), not news.
      const hadVerdict = sections[id].painted && before !== "checking";
      sections[id].painted = true;
      sections[id].level = level || null;
      sections[id].note = note || null;
      // A failed check's fix is the card at the top, not something inside the section.
      sections[id].failed = note === t("settings.failed_note");
      // Fix: a section the person closed once stayed closed when a warning newly arrived in it, hiding the
      // warning's fix button (UI guide 7.11: a warning shows its fix in the same card). A warning that was not
      // there on the last paint opens its section (and the app-wide fold holding it), even over the person's
      // earlier close; reveal() is not recorded as the person's choice, so their choice holds otherwise.
      // A failed check holds no fix inside, so it does not force anything open.
      if (hadVerdict && !wasWarning && !sections[id].failed && (level === "problem" || level === "attention")) {
        closedHere[id] = false;
        if (!outside(id)) { appwideClosed = false; if (appwide) { appwide.reveal(); } }
        sections[id].fold.reveal();
      }
      // A closed section with nothing wrong still says what is inside (density audit), so a person finds the
      // setting without opening every fold; a reason to act always replaces that line.
      const counted = Number(count) || 0;
      sections[id].fold.update({ count: counted, countLabel: kit.tp(unit || "settings.count.settings", counted), level: level, note: note || inside(id, groups) });
    };
    // What a part's check says before its own content can: failed is red, still reading is neutral.
    const checkLevel = function (part, hasData) {
      return part.phase === "failed" ? "problem" : hasData ? null : "checking";
    };
    const bad = checkLevel(settings, Boolean(settings.groups));
    // A header turned red by a failed check says where its fix is (UI guide 7.11): the failure card on top.
    const failedNote = function (part) { return part.phase === "failed" ? t("settings.failed_note") : null; };
    groups.forEach(function (g) {
      const reason = g.reasons[0];
      // The pill counts the group's settings rows.
      put(g.id, (g.rows || []).length, bad || g.level, failedNote(settings) || (reason ? reasonNote(reason, g.rows) : null));
    });
    // The placeholder section only says the tool sent no catalog (nothing on screen clears that), so it is
    // information, never a warning color.
    put("catalog", 0, bad || null, failedNote(settings));
    const facts = pc.facts;
    const missing = facts && facts.ollama && !facts.ollama.installed;
    // Fix (7.11): a missing Ollama or Python used to mark this section yellow, but this section holds only
    // facts and no control that clears them; the Setup section below carries the warning with its Fix button.
    // So here it stays green (or neutral while reading), never a warning without its fix.
    // The pill counts the fact lines the section draws (graphics, its memory, memory, Python, Ollama, one per drive).
    const factCount = facts ? 3 + (facts.graphics ? 1 : 0) + (facts.ollama ? 1 : 0) + (facts.drives || []).length : 0;
    put("pc", factCount, checkLevel(pc, Boolean(facts)) || "ok", failedNote(pc), "settings.count.facts");
    const setup = pc.setup;
    const open = setup ? setup.open : [];
    // The worst open item sets the header: red only when an item itself is red.
    const worst = open.some(function (i) { return i.level === "problem"; }) ? "problem" : open.length ? "attention" : "ok";
    // Fix: the PC check can succeed without a setup list (`setup check` printed no list), and the header then
    // said "Checking" for good. That is an unreadable list, with its fix (Re-check) inside.
    const unread = !setup && pc.phase === "ready";
    // A closed setup list with open items still says what to do on its header (UI guide 7.11).
    put("setup", setup ? open.length : 0,
      pc.phase === "failed" ? "problem" : setup ? worst : unread ? "attention" : "checking",
      failedNote(pc) || (unread ? t("settings.setup.unreadable_note") : open.length ? setupNote(open[0]) : null), "settings.count.todo");
    // The setup list is the tab's next step only while something in it is open.
    // Fix: fixing the last open item closed and moved the section, hiding the "Done" line.
    // W11: a single-card view has no setup section.
    if (sections.setup) { sections.setup.fold.defaultOpen(open.length > 0 || fixShown(state)); }
    // Fix (7.11): an unreadable history was a yellow warning, but nothing in this section can clear it (the
    // history is read with the settings check), so it is plain information: the section says it, no warning.
    put("history", settings.history ? settings.history.length : 0, null, null, "settings.count.records");
    // One button per build mode plus the release preview.
    put("dev", DEV_MODES.length + 1, null, null, "settings.count.steps");
    // The open project's section: the level the controller worked out (approval, refusals, assistants acting
    // alone there) and its first reason. With no folder open it is neutral: nothing there is a warning.
    const project = settings.project;
    const projectReason = project && project.reasons[0];
    // Background and idle runs: the switch's own level comes first (blocked, refused, ready), else the helper
    // line's: a running helper is checked and fine, a stopped one with the switch off is neutral (guide 5.4).
    const bg = state.background;
    const sw = settings.idleSwitch || null;
    const bgReason = sw && sw.reasons[0];
    // The header names the problem and the act of the same line the card shows.
    const bgNote = !bgReason ? null : bgReason === "idle_blocked" ? t("settings.helper_head." + bg.code) : reasonNote(bgReason, sw.rows);
    // The pill counts the card's settings rows plus the helper's line.
    put(BACKGROUND, (sw ? sw.rows.length : 0) + (bg ? 1 : 0), (sw && sw.level) || (bg ? bg.level : null), bgNote);
    put(PROJECT, project && project.rows ? project.rows.length : 0, bad || (project && project.name ? project.level : null),
      failedNote(settings) || (projectReason ? reasonNote(projectReason, project.rows, project.approval) : null));
    // Density limit: the project's assistant choices and the background card start closed, so the healthy
    // default state is a search box and a few headers. A section that needs attention opens itself, so its
    // fix button is on screen with its warning (guide 7.11); the person's own open or close still wins.
    [PROJECT, BACKGROUND].forEach(function (id) {
      // W11: each card exists only in its own view.
      if (!sections[id]) { return; }
      const level = sections[id].level;
      sections[id].fold.defaultOpen(level === "attention" || level === "problem");
    });
    // The app-wide header is painted by filter(), which follows every state and knows whether the fold is open.
  }

  /** The app-wide sections that are yellow or red and hold their own fix, in page order. */
  function appwideWarnings() {
    return order.filter(function (id) {
      const s = outside(id) ? null : sections[id];
      // Fix: failed-check sections were counted under "Open this to use the fixes", but hold no fix.
      return Boolean(s && !s.failed && (s.level === "problem" || s.level === "attention"));
    });
  }

  /**
   * The "App-wide settings" header carries the worst status of the sections inside it while it is closed, so
   * a warning is never hidden by the fold (UI guide 2.9). Its note counts and names the sections that hold a
   * fix; a section turned red by a failed check is not counted, because its fix is the card at the top, and
   * with only such sections the note says that instead. Once open, the marker moves to those sections.
   */
  function paintAppwide() {
    const inner = order.filter(function (id) { return !outside(id) && sections[id]; });
    const levels = inner.map(function (id) { return sections[id].level; });
    const warning = appwideWarnings();
    const bad = warning.length;
    const failed = inner.some(function (id) { return sections[id].failed; });
    const level = levels.indexOf("problem") >= 0 ? "problem" : levels.indexOf("attention") >= 0 ? "attention"
      : levels.indexOf("checking") >= 0 ? "checking" : levels.indexOf("ok") >= 0 ? "ok" : null;
    // Fix: the open fold kept the marker, so the one-marker rule drew the section at fault plain while the
    // fine ones kept green badges, and it could not be found. An open fold hands its marker to the sections.
    // With a failed check the header keeps it: every section would otherwise repeat that one failure in red.
    if (bad && !failed && appwide.isOpen()) {
      appwide.update({ level: null, note: null, count: inner.length, countLabel: kit.tp("settings.count.sections", inner.length) });
      return;
    }
    // The pill counts the sections inside (not the warnings: those are the note's count), so an open or closed fold says what it holds.
    appwide.update({ level: level, count: inner.length, countLabel: kit.tp("settings.count.sections", inner.length),
      // The sections are named, so one far down the list is known before the fold is opened.
      // With nothing to fix, the closed fold says what is inside (the headings under it name each task).
      // Fix (owner: the Setup page was a wall of text): the note named every section's problem in one long line. The
      // list above the sections (paintReady) says each one on its own line with the way to its fix, so the note counts.
      // Fix (owner, 2027-01-02: screens repeat themselves): the list right above says how many and which, so no note does.
      note: failed ? t("settings.failed_note") : bad ? null : t("settings.inside.appwide") });
    paintReady();
  }

  /**
   * The list at the top: each section that needs attention on one line (its name, the problem in a few words) with Show
   * Fix, which opens the section where its fix button is; or one Ready line when nothing does. A failed check is said by
   * the card at the top, and while the first check runs nothing is said here.
   */
  function paintReady() {
    if (!ready) { return; }
    const wanting = order.filter(function (id) {
      const sec = sections[id];
      return Boolean(sec && !sec.failed && (sec.level === "problem" || sec.level === "attention"));
    });
    const checking = order.some(function (id) { return sections[id] && sections[id].level === "checking"; });
    const failed = order.some(function (id) { return sections[id] && sections[id].failed; });
    if (!wanting.length) {
      ready.replaceChildren();
      if (!checking && !failed && order.some(function (id) { return sections[id] && sections[id].level === "ok"; })) {
        ready.appendChild(el("p", { class: "set-ready-line tone-ok" }, [kit.icon("pass"), el("span", { text: t("settings.ready.all") })]));
      }
      return;
    }
    const lines = wanting.map(function (id) {
      const sec = sections[id];
      return el("li", { class: "set-ready-item" }, [
        el("span", { class: "set-ready-title", text: sec.title }),
        el("span", { class: "set-ready-note", text: sec.note || t("settings.ready.open_to_see") }),
        kit.button({ label: t("settings.ready.show"), kind: "secondary", busyOnClick: false, onClick: function () { showSection(id); } })]);
    });
    ready.replaceChildren(el("h3", { class: "set-ready-head", text: kit.tp("settings.ready.head", wanting.length) }),
      el("ul", { class: "set-ready-list" }, lines));
  }

  /** Open a section (and the app-wide fold around it) and bring it into view. */
  function showSection(id) {
    if (!outside(id) && !appwide.isOpen()) { appwide.reveal(); }
    sections[id].fold.reveal();
    if (sections[id].node.scrollIntoView) { sections[id].node.scrollIntoView({ block: "start" }); }
  }

  /**
   * The person's own open or close of the app-wide fold. Opening it also opens each section that needs
   * attention, so its fix is on screen without hunting; that opening is not remembered as their choice.
   */
  function appwideToggled(open) {
    // The person's own close holds while the filter stays as it is.
    appwideClosed = !open;
    if (open) { appwideWarnings().forEach(function (id) { sections[id].fold.reveal(); }); }
    // The marker moves between the header and the sections at once, without waiting for the next state.
    paintAppwide();
  }

  /** The run bar's slot in this tab while the bar is on show, else null. */
  function runningSlot() {
    const run = context && context.run ? context.run() : null;
    // The frame hides the bar of a finished run whose tab says the result itself, and a dismissed one.
    if (!run || !run.anchor || (run.inTab && run.phase !== "running") || run.id === dismissedRun) { return null; }
    return Array.prototype.filter.call(holder.querySelectorAll(".run-slot"), function (slot) {
      return slot.dataset.anchor === run.anchor;
    })[0] || null;
  }

  /** Open the section holding a node, and the app-wide fold when that section is inside it. */
  function revealHolding(node) {
    const id = node ? order.filter(function (key) { return sections[key].node.contains(node); })[0] : null;
    // A node outside every section (the row-less save slot at the top) needs nothing opened.
    if (!id) { return; }
    if (!outside(id)) { appwide.reveal(); }
    sections[id].fold.reveal();
  }

  /**
   * Remember where a click or change landed while "Needs attention" is ticked: the section whose content it
   * is in, and each named part above it. A section header is not content, so closing a section keeps nothing.
   */
  function noteAct(event) {
    const parts = [];
    let dismiss = false;
    for (let at = event.target; at && at !== holder; at = at.parentNode) {
      if (!at.getAttribute) { continue; }
      if (at.classList.contains("run-dismiss")) { dismiss = true; }
      const key = at.getAttribute("data-keep");
      if (key) { parts.push(key); }
      const id = onlyBox.checked ? order.filter(function (s) { return sections[s].body === at || sections[s].confirm === at; })[0] : null;
      if (id) {
        keptSections[id] = true;
        parts.forEach(function (k) { keptParts[k] = true; });
      }
    }
    // A dismissed run bar is gone, so it must not go on holding its row in view.
    const run = dismiss && context && context.run ? context.run() : null;
    if (run) { dismissedRun = run.id; }
  }

  /**
   * The search (plan 4.7 item 1) and the "Needs attention" box, applied together. Search: a catalog group
   * whose name or explanation holds the text shows all its rows, otherwise only the rows whose words hold
   * it; the other sections match on their words. "Needs attention": only sections that are yellow or red,
   * or hold something that is, and inside them only those parts; a section whose status no single part
   * carries (a failed check) stays whole. Sections still checking, fine or without a status are hidden,
   * except what the person acted in since ticking the box. A question on screen and a visible run bar are
   * never filtered away. A section opens when the filter changes or it newly comes into view, so one the
   * person closed stays closed; ending both puts every section back as the user had it.
   */
  function filter() {
    const raw = String(search.value || "").trim();
    const wanted = raw.toLowerCase();
    const only = Boolean(onlyBox.checked);
    const narrowing = Boolean(wanted) || only;
    const key = JSON.stringify([wanted, only]);
    // A new filter opens everything it shows again, including what was closed under the old one.
    if (key !== lastFilter) {
      lastFilter = key;
      onShow = {};
      closedHere = {};
      appwideClosed = false;
    }
    const runSlot = runningSlot();
    let shown = 0;
    // Sections inside the app-wide fold that are shown, so the fold itself can follow them.
    let inner = 0;
    // A section still being checked has no verdict yet, so the empty view must not claim all is well.
    let checking = false;
    order.forEach(function (id) {
      const section = sections[id];
      const there = signatures[id] !== undefined && signatures[id] !== "null";
      const running = Boolean(runSlot && section.node.contains(runSlot));
      // A calm part stays while it holds the run bar, or was acted in with the box ticked.
      const held = function (node) {
        return Boolean((runSlot && node.contains(runSlot)) || (only && keptParts[node.getAttribute("data-keep")]));
      };
      const calm = Array.prototype.slice.call(section.body.querySelectorAll(".set-calm"));
      const stays = calm.filter(held);
      const marked = Array.prototype.slice.call(section.body.querySelectorAll(".set-wants")).concat(stays);
      // A question on screen, or a setup fix running or just finished, stays visible whatever its status.
      const pinned = Boolean((id === "setup" && fixOnShow) || (confirmNode && section.node.contains(confirmNode)));
      const warns = section.level === "attention" || section.level === "problem";
      const needs = warns || marked.length > 0 || pinned || running || Boolean(only && keptSections[id]);
      // Calm parts hide only when something else in the section can stand for its status; a part that is
      // merely held cannot stand for a warning no part carries (a failed check), so that section stays whole.
      const trim = only && (marked.length > stays.length || pinned || (stays.length > 0 && !warns));
      calm.forEach(function (node) { node.hidden = trim && !held(node); });
      let hit;
      if (section.rows) {
        const whole = !wanted || section.text.indexOf(wanted) >= 0;
        let any = false;
        section.rows.forEach(function (r) {
          // An extra (the drive test, the helper state) is matched on its own words.
          const words = r.text === null ? r.node.textContent.toLowerCase() : r.text;
          const on = Boolean(runSlot && r.node.contains(runSlot))
            || ((whole || words.indexOf(wanted) >= 0) && !(trim && r.node.classList.contains("set-calm") && !held(r.node)));
          r.node.hidden = !on;
          any = any || on;
        });
        // A group with no rows matches on its own name only.
        hit = section.rows.length ? any || pinned : whole;
      } else {
        // While trimmed, only the title and the parts still shown can match the search.
        const words = trim ? [section.title].concat(marked.map(function (n) { return n.textContent; })).join(" ")
          : section.node.textContent;
        hit = !wanted || words.toLowerCase().indexOf(wanted) >= 0;
      }
      // Neither the search nor the box hides a section whose run bar is on show (its Stop button is there).
      hit = running || (hit && (!only || needs));
      section.node.hidden = !there || !hit;
      if (there && hit) { shown += 1; }
      if (there && hit && !outside(id)) { inner += 1; }
      if (section.level === "checking") { checking = true; }
      // A shown section is opened unless the person closed it since it came into view; ending the narrowing
      // puts each section back as the user had it.
      const visible = narrowing && there && hit;
      if (visible && !onShow[id]) {
        closedHere[id] = false;
        // Something new inside the app-wide fold opens that fold too.
        if (!outside(id)) { appwideClosed = false; }
      }
      onShow[id] = visible;
      // Reopened on each pass (not only the first), since a redraw's default can close a section.
      if (visible) {
        if (!closedHere[id]) { section.fold.reveal(); }
      } else if (!narrowing && narrowed) {
        section.fold.restore();
      }
    });
    // A task heading shows only while one of its sections does, so a search never leaves a bare heading.
    Object.keys(bucketHeads).forEach(function (name) {
      bucketHeads[name].hidden = !order.some(function (id) { return bucketOfId[id] === name && !sections[id].node.hidden; });
    });
    // The app-wide fold follows its sections: open while one of them is shown, hidden when none is, and
    // back to the user's own choice when the narrowing ends.
    appwide.node.hidden = narrowing && inner === 0;
    if (narrowing && inner > 0) {
      if (!appwideClosed) { appwide.reveal(); }
    } else if (!narrowing && narrowed) {
      appwide.restore();
      // Fix: restoring the person's folds closed them over an open question or a running bar.
      revealHolding(confirmNode);
      revealHolding(runSlot);
    }
    narrowed = narrowing;
    // Fix: the filtering after paintConfirm hid a question's row again; the row holding it is shown anyway.
    if (narrowing) {
      [confirmNode, runSlot].forEach(function (node) {
        for (let at = node ? node.parentNode : null; at && at !== holder; at = at.parentNode) { at.hidden = false; }
      });
    }
    // Nothing left: one neutral line says why. Clear Search shows only when there is search text to clear.
    nothing.hidden = !narrowing || shown > 0;
    nothingClear.hidden = !wanted;
    let line = "";
    if (wanted) {
      line = t(only ? "settings.none_attention_for" : "settings.none_found_for", { text: raw });
    } else if (only) {
      line = t(checking ? "settings.attention_checking" : "settings.none_attention");
    }
    nothingText.textContent = line;
    // Last: the passes above may have opened or closed the fold, which decides where its marker stands.
    paintAppwide();
  }

  /** Empty the search box and apply what is left, with the keyboard back in the box. */
  function clearSearch() {
    search.value = "";
    filter();
    search.focus();
  }

  /**
   * Show one setting a link names ("row-B17"): its section opens, the row is brought into view and its control takes
   * the keyboard. False while the row is not drawn (the settings are still being read), so the host asks again.
   */
  function showRow(name) {
    const slot = built && /^row-/.test(name) ? rowSlots[name.slice(4)] : null;
    const row = slot ? slot.parentNode : null;
    if (!row) { return false; }
    // A search or "Needs attention" left on could hide the row. The box is only cleared for this visit, not forgotten.
    if (!ownSection() && (search.value || onlyBox.checked)) {
      search.value = "";
      onlyBox.checked = false;
      filter();
    }
    revealHolding(row);
    if (row.scrollIntoView) { row.scrollIntoView({ block: "center" }); }
    const control = row.querySelectorAll("select")[0];
    if (control && control.focus) { control.focus({ preventScroll: true }); }
    return true;
  }

  /**
   * The line about the last click and the run bar of a setting with no row of its own (a language chip,
   * a time, a folder list). Every setting saves on its first use, so there is no save bar any more.
   */
  function paintSave(state) {
    top.replaceChildren();
    if (state.notice) {
      // Icon only: the notice carries no colored border on top of its icon.
      top.appendChild(el("p", { class: "set-notice", role: "status" },
        // Fix (7.11): a notice reports what just happened (often "Saved."); it is information, not a state a
        // control here clears, so it carries the neutral marker. Notices that need an act name it in words.
        [kit.status({ level: "neutral", compact: true }).node, el("span", { text: state.notice }),
          // A failed save's log: its run bar stepped aside once it ended (resultInTab).
          state.noticeLog ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { context.openRef(state.noticeLog); } }) : null]));
    }
    // The run bar of a row-less save (anchor "save") stands under the notice.
    top.appendChild(kit.runSlot("save"));
  }

  /**
   * Put the confirmation bar where it was asked: a setup fix's and a switch's bar in their own row,
   * every other one at the top of its section.
   */
  function paintConfirm(state) {
    // Only the bar goes: the same boxes may hold a run bar, which the frame places and must not lose.
    if (confirmNode) { confirmNode.remove(); confirmNode = null; }
    const c = state.confirm;
    if (!c) { return; }
    const section = sections[state.confirmAt] || sections.setup;
    // A question must be seen, so its section opens (not remembered as the user's choice); a section inside
    // the app-wide fold needs the fold open too.
    if (section !== sections[PROJECT] && section !== sections[BACKGROUND]) { appwide.reveal(); }
    section.fold.reveal();
    // Fix: the bar stood at the top of the section, away from the Fix button that was clicked.
    const item = state.confirmItem;
    const row = item ? (state.confirmAt === "setup" ? slots[item] : rowSlots[item]) : null;
    if (row && row.parentNode) {
      // The row may be hidden by the search or the "Needs attention" box; the question is shown anyway.
      for (let at = row.parentNode; at && at !== section.node; at = at.parentNode) { at.hidden = false; }
    }
    confirmNode = context.confirmBar({ id: c.id, text: c.text, label: c.action });
    (row || section.confirm).appendChild(confirmNode);
  }

  /**
   * A failed check at the top of the tab: its own card (plain line, the fix, log path, Open Log), so what
   * failed and its log are on top, not in a section below the fold. Nothing is drawn otherwise: each
   * item's own card carries its warning and fix, and the frame header carries the check time.
   */
  function paintFailures(state) {
    failures.replaceChildren();
    [["settings", state.settings || {}], ["pc", state.pc || {}]].filter(function (e) { return e[1].phase === "failed"; }).forEach(function (e) {
      const p = e[1];
      failures.appendChild(kit.failure(Object.assign(kit.causeProps(p, context, { line: p.line, fix: t("settings.head.failed_detail") }),
        { log: p.log, onOpenLog: p.logRef ? function () { context.openRef(p.logRef); } : null,
          // Fix (7.11): the card said the check runs again by itself, with nothing to press; this runs it now.
          retry: { label: t("settings.helper.try_again"), onClick: function () { context.op("recheck", { part: e[0] }); } } })));
    });
  }

  /**
   * Put the sections in order. With setup items open, the setup list comes first, so its fix (the
   * tab's primary) is visible without scrolling; otherwise the usual order. Nodes move only when the
   * order changes, so an open section or a half-typed word is kept. A section no longer in the order
   * (developer groups after the option is turned off) leaves the page.
   */
  function placeSections(next) {
    const key = next.map(function (id) { return id + ":" + (bucketOfId[id] || ""); }).join(",");
    if (placed === key) { return; }
    placed = key;
    Object.keys(sections).forEach(function (id) {
      if (next.indexOf(id) < 0 && sections[id].node.parentNode) { sections[id].node.remove(); }
    });
    // The headings are taken out and put back in front of the first section of their task, so a heading
    // never stays behind when the order changes (a task with no section left shows no heading).
    Object.keys(bucketHeads).forEach(function (name) { bucketHeads[name].remove(); });
    let last = null;
    // The open project's section stands first, above the fold; every other section goes inside the fold.
    next.forEach(function (id) {
      // W11: a single-card view has no fold to sit above, so its card goes straight into the page.
      if (ownSection()) { holder.appendChild(sections[id].node); return; }
      if (outside(id)) { holder.insertBefore(sections[id].node, appwide.node); return; }
      const name = bucketOfId[id] || null;
      if (name && name !== last) { appwide.body.appendChild(bucketHead(name)); }
      last = name;
      appwide.body.appendChild(sections[id].node);
    });
  }

  /** The task heading of a bucket: its plain title and one line saying what its sections hold. */
  function bucketHead(name) {
    if (!bucketHeads[name]) {
      bucketHeads[name] = el("div", { class: "set-bucket", dataset: { bucket: name } }, [
        el("h3", { class: "set-bucket-title", text: t("settings.bucket." + name + ".title") }),
        kit.about(t("settings.bucket." + name + ".about"))]);
    }
    return bucketHeads[name];
  }

  /**
   * The task a section belongs to. A section the table does not name goes to "more", and a developer group
   * of the tool to "dev", so a group added to the tool later is still shown, under a heading.
   */
  function bucketOf(id, groups) {
    if (Object.prototype.hasOwnProperty.call(BUCKET_OF, id)) { return BUCKET_OF[id]; }
    const group = groups.filter(function (g) { return g.id === id; })[0];
    return group && group.developer ? "dev" : "more";
  }

  /**
   * The app-wide sections sorted by task (the order of BUCKETS, the tool's own order inside a task), with
   * `first` (the PC task while its setup list has an open item, so the fix is near the top) moved to the front.
   * Fills bucketOfId for placeSections.
   */
  function bucketed(ids, groups, first) {
    bucketOfId = {};
    ids.forEach(function (id) { bucketOfId[id] = bucketOf(id, groups); });
    const rank = function (id) {
      const name = bucketOfId[id];
      if (!name) { return -2; }
      return name === first ? -1 : BUCKETS.indexOf(name);
    };
    // A stable sort (index as the tie-break) keeps the tool's order inside one task.
    return ids.map(function (id, i) { return { id: id, i: i }; })
      .sort(function (a, b) { return rank(a.id) - rank(b.id) || a.i - b.i; })
      .map(function (e) { return e.id; });
  }

  /** Put the failure cards, save bar, search row and sections into the tab (once, or again after the unavailable card). */
  function frameUp() {
    // W11: a single-card view has no search, no attention list and no app-wide fold: just its failures, save bar and card.
    if (ownSection()) {
      holder.replaceChildren(failures, top);
      placed = null;
      built = true;
      return;
    }
    holder.replaceChildren(failures, top, ready, searchBox);
    // The app-wide fold holds every section (the two cards left this screen: W11).
    holder.appendChild(appwide.node);
    holder.appendChild(nothing);
    placed = null;
    built = true;
  }

  /**
   * The section ids in page order: everyone's catalog groups, the PC, setup and history sections, the
   * developer groups, then the build tools. Without a catalog one placeholder section holds the first
   * check, the failure mark or the line saying the tool sent no catalog.
   */
  function sectionOrder(groups, state) {
    const everyone = groups.filter(function (g) { return !g.developer; }).map(function (g) { return g.id; });
    const developer = groups.filter(function (g) { return g.developer; }).map(function (g) { return g.id; });
    return (everyone.length ? everyone : ["catalog"]).concat(AFTER_GROUPS, developer, state.dev ? LAST : []);
  }

  /**
   * W11: draw the one card of Project Settings or Background Helper. It is open (the screen is the card), has no search or
   * app-wide fold, and its header keeps the status and the first reason like every section's.
   */
  function updateOwn(state, settings) {
    const id = ownSection();
    if (id === PROJECT) {
      const project = settings.project || null;
      sectionFor(PROJECT, project && project.name ? t("settings.project.title", { name: project.name }) : t("settings.project.title_none"));
      paint(PROJECT, { project: project, phase: settings.phase, data: Boolean(settings.groups) }, function () {
        return partNotes(settings, Boolean(project)).concat(project ? drawProject(project, settings.groups, state) : []);
      });
    } else {
      sectionFor(BACKGROUND, t("settings.background.title"));
      // The idle switch, its status and the helper's state; a state without any of them draws nothing.
      const idleSwitch = settings.idleSwitch || null;
      const hasBackground = Boolean(state.background || (idleSwitch && idleSwitch.rows.length));
      // The saved overnight window is part of the signature: the card draws it now, so a saved change must redraw it.
      const schedule = settings.groups ? settings.groups.schedule || null : null;
      paint(BACKGROUND, hasBackground ? { background: state.background || null, idleSwitch: idleSwitch, schedule: schedule } : null, function () {
        return partNotes(settings, Boolean(settings.groups)).concat(drawBackground(sections[BACKGROUND], state.background || null, idleSwitch, state));
      });
    }
    order = [id];
    placeSections(order);
    paintSummaries(state, []);
    // The card is the whole screen, so it is open (a person's own close is still remembered by its id).
    sections[id].fold.defaultOpen(true);
    paintConfirm(state);
  }

  /** Draw a whole state: the unavailable card, or each section from its own part. */
  function update(state, ctx) {
    context = ctx;
    if (state.status === "unavailable") {
      const u = state.unavailable;
      const card = kit.unavailable({ title: t("settings.unavailable"), why: u.why,
        action: u.settings ? { label: t("settings.open_settings"), onClick: function () { ctx.command("workbench.action.openSettings"); } } : null });
      if (u.copy) { card.appendChild(copyLine(u.copy)); }
      holder.replaceChildren(card);
      built = false;
      return;
    }
    if (!built) { frameUp(); }
    paintFailures(state);
    paintSave(state);
    const settings = state.settings;
    // W11: Project Settings and Background Helper draw one card each.
    if (ownSection()) { updateOwn(state, settings); return; }
    const groups = settings.catalog || [];
    // Make the sections this state needs, named by the catalog or by the screen's own titles.
    // A group named in the tool's jargon is titled in plain words; its info tooltip is in the group's intro.
    groups.forEach(function (g) { sectionFor(g.id, plainName(g.label).text); });
    sectionFor("catalog", t("settings.title"));
    AFTER_GROUPS.concat(LAST).forEach(function (id) { sectionFor(id, t(TITLES[id])); });
    // The open project's section is titled with its folder's name (UI guide 2.4); with no folder open it
    // keeps the plain title. It starts open: it is what this window is about.
    order = sectionOrder(groups, state);
    // A running or just finished fix keeps the setup list first in the app-wide fold, where the click was.
    const openItems = (state.pc && state.pc.setup ? state.pc.setup.open.length : 0) || fixShown(state);
    if (openItems) { order = ["setup"].concat(order.filter(function (id) { return id !== "setup"; })); }
    // Grouped by task under plain headings; the PC task goes first while its setup list has something to fix.
    order = bucketed(order, groups, openItems ? "pc" : null);
    // W11: the project card (Project Settings) and the helper card (Background Helper) left this screen.
    placeSections(order);
    // The switch and confirmation slots belong to the rows drawn now; a group that is not redrawn keeps its own.
    groups.forEach(function (g, index) {
      // The failure mark stands once, in the first group.
      const first = index === 0;
      const signature = { group: g, legacy: legacyFor(g.id, settings.groups, state), failed: first && settings.phase === "failed",
        lastGood: first ? settings.lastGood || null : null };
      paint(g.id, signature, function () {
        return (first ? partNotes(settings, true) : []).concat(drawGroup(g, settings.groups, state));
      });
    });
    // The placeholder: the first check, or the line for a tool that sent no catalog.
    paint("catalog", groups.length ? null : { phase: settings.phase, line: settings.line, data: Boolean(settings.groups) },
      function () {
        return partNotes(settings, Boolean(settings.groups)).concat(settings.groups
          ? [el("p", { class: "kit-muted", text: t("settings.catalog_missing") })] : []);
      });
    const pc = state.pc;
    paint("pc", { phase: pc.phase, facts: pc.facts }, function () {
      return partNotes(pc, Boolean(pc.facts)).concat(pc.facts ? draw.pc(pc.facts) : []);
    });
    // The first fix is the tab's primary only when no confirmation holds the primary.
    const primaryOk = !state.confirm;
    const fix = { fixing: state.fixing || null, result: state.fixResult || null, folderRun: state.folderRun || null,
      folderResults: state.folderResults || [] };
    // A setup list with nothing open, nothing fine and no fix outcome or run to show would draw an empty
    // section (a heading over nothing); so no signature hides it.
    const sl = pc.setup;
    const setupEmpty = Boolean(sl) && !sl.open.length && !sl.fine.length && !(sl.notes || []).length && !fix.fixing && !fix.result && !fix.folderRun
      && !fix.folderResults.length;
    paint("setup", pc.facts && !setupEmpty ? { setup: pc.setup, at: pc.checkedAt || null, primaryOk: primaryOk, fix: fix } : null,
      function () { return draw.setup(pc, primaryOk, fix); });
    paint("history", settings.groups ? { history: settings.history } : null, function () { return draw.history(settings.history); });
    paint("dev", state.dev ? { dev: true } : null, function () { return draw.dev(); });
    paintSummaries(state, groups);
    fixOnShow = fixShown(state);
    paintConfirm(state);
    filter();
  }

  /** One tab of this file: the same screen code, a different view (W11). */
  root.SaropaScreen.register(tabId, {
    mount: function (node, ctx) {
      context = ctx;
      signatures = {};
      sections = {};
      slots = {};
      rowSlots = {};
      openInfo = {};
      order = [];
      bucketHeads = {};
      bucketOfId = {};
      built = false;
      narrowed = false;
      keptParts = {};
      keptSections = {};
      lastFilter = null;
      onShow = {};
      closedHere = {};
      appwideClosed = false;
      dismissedRun = null;
      fixOnShow = false;
      confirmNode = null;
      holder = el("div", { class: "kit-tab set-tab" });
      search = el("input", { type: "search", class: "set-input set-search", "aria-label": t("settings.find"), placeholder: t("settings.find") });
      kit.listen(search, "input", "settings update: search input", function () { if (built) { filter(); } });
      // Escape in the box clears the search, as in VS Code's own settings search.
      kit.listen(search, "keydown", "settings update: search keydown", function (event) { if (event.key === "Escape" && search.value) { clearSearch(); } });
      // The box beside the search: ticked, only what needs attention stays. Its words are the status word itself.
      onlyBox = el("input", { type: "checkbox", class: "set-only-box" });
      // The tick comes back as the person left it; never ticked before reads as off. The box itself shows it,
      // and the first state is filtered by it, with the empty or "still checking" line when nothing shows.
      onlyBox.checked = kit.foldChoice(ONLY_ID) === true;
      kit.listen(onlyBox, "change", "settings update: onlyBox change", function () {
        // Only the person's own click is kept for the next visit.
        kit.rememberFold(ONLY_ID, Boolean(onlyBox.checked));
        // Ticking or clearing the box starts the view afresh: nothing acted in earlier is held.
        keptParts = {};
        keptSections = {};
        if (built) { filter(); }
      });
      // Heard on the way down (capture), before a control's own handler can replace what was clicked.
      // Guarded in place (kit.listen has no capture flag): a throw is reported and drawn in the tab's own holder.
      const noteFailed = function (report) { kit.showError(holder, report, { into: holder }); };
      holder.addEventListener("click", kit.guard("settings: note the clicked control", noteAct, noteFailed), true);
      holder.addEventListener("change", kit.guard("settings: note the changed control", noteAct, noteFailed), true);
      searchBox = el("div", { class: "set-search-box" }, [search,
        el("label", { class: "set-only" }, [onlyBox, el("span", { text: t("kit.status.attention") })])]);
      top = el("div", { class: "set-top" });
      failures = el("div", { class: "set-failures" });
      // What needs attention, one line each with the way to its fix, or Ready (paintReady).
      ready = el("div", { class: "set-ready", role: "status" });
      // Every app-wide section goes inside this one fold, closed until the person opens it (the choice is
      // remembered by its id like every section's).
      appwide = kit.fold({ id: "settings.appwide", title: t("settings.appwide.title"), class: "set-appwide", titleClass: "set-title",
        // Pill from the start (style guide 7.17); paintAppwide sets the real number of sections.
        count: 0, countLabel: kit.tp("settings.count.sections", 0),
        // Moves the marker and opens the sections that need attention.
        onToggle: appwideToggled });
      placed = null;
      // Nothing to show says why in one neutral line; with search text it also offers Clear Search (plan 4.7 item 1).
      nothingText = el("span", {});
      nothingClear = kit.button({ label: t("settings.clear_search"), icon: "close", busyOnClick: false, onClick: clearSearch });
      nothing = el("div", { class: "set-nothing", role: "status", hidden: true }, [kit.icon("info"), nothingText, nothingClear]);
      node.appendChild(holder);
      holder.appendChild(kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node);
    },
    update: update,
    openSection: showRow,
    // A run starts, ends or moves without a new tab state, so the filter is applied again to keep its bar in view.
    frame: function (_frame, ctx) {
      context = ctx;
      if (built && !ownSection()) { filter(); }
    },
    destroy: function () {
      if (holder) { holder.remove(); }
    }
  });
  }
  createView("pc", "settings");
  createView("project", "projectSettings");
  createView("helper", "helper");
})(typeof window !== "undefined" ? window : globalThis);
