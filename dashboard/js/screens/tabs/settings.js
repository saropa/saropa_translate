/*
 * Setup > Settings tab, the screen side (extension/src/screens/tabs/settings.ts is the controller).
 *
 * The tab is a stack of sections. Each section is redrawn only when its own part of the state
 * changes, so a result that arrives never replaces another section, and keyboard focus is put back
 * after a redraw. All text goes in with textContent (through kit.el); folders are chosen by position.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  const ORDER = ["languages", "words", "schedule", "limits", "folders", "pc", "setup", "history", "dev"];
  const TITLES = { languages: "settings.languages.title", words: "settings.words.title", schedule: "settings.schedule.title",
    limits: "settings.limits.title", folders: "settings.folders.title", pc: "settings.pc.title", setup: "settings.setup.title",
    history: "settings.history.title", dev: "settings.dev.title" };
  // The groups that come from the settings check; the rest come from the PC check or are extras.
  const SETTINGS_GROUPS = ["languages", "words", "schedule", "limits", "folders"];

  let holder = null;
  // The headline above everything (status, next step, check time).
  let head = null;
  // The section order last put in the page, so sections move only when it changes.
  let placed = null;
  let top = null;
  let search = null;
  let searchBox = null;
  let nothing = null;
  let sections = {};
  let signatures = {};
  // True while the search box holds text, so closing the search can restore the user's own choices.
  let searching = false;
  let context = null;
  let built = false;
  // The key of the "create all folders" confirmation (the controller's ALL_FOLDERS).
  const ALL_FOLDERS = "all folders";
  // Where each setup row takes its confirmation bar, by item id; rebuilt with the list.
  let slots = {};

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

  /** Send one edit to the controller. */
  function edit(path, value) {
    context.op("edit", { path: path, value: value });
  }

  /** A labelled <select>. choices: [[value, label]]; onPick gets the chosen value as text. */
  function pick(label, choices, chosen, onPick, focusId) {
    const select = el("select", { class: "set-select", dataset: { focus: focusId } }, choices.map(function (c) {
      return el("option", { value: String(c[0]), selected: String(c[0]) === String(chosen), text: c[1] });
    }));
    select.value = String(chosen);
    select.addEventListener("change", function () { onPick(select.value); });
    return el("label", { class: "set-field" }, [el("span", { class: "set-label", text: label }), select]);
  }

  /** A chip with a remove button (a chosen language, a kept word). */
  function chip(text, extra, name, onRemove, focusId) {
    const remove = kit.iconButton("close", t("settings.remove", { name: name }), onRemove, { class: "set-chip-remove" });
    remove.setAttribute("data-focus", focusId);
    return el("li", { class: "set-chip" }, [extra, el("span", { text: text }), remove]);
  }

  /** A selectable command or instruction line with its Copy button; the button says what happened. */
  function copyLine(text) {
    const button = kit.button({ label: t("settings.copy"), icon: "copy", busyOnClick: false, onClick: function () {
      const say = function (key) { button.querySelectorAll(".btn-label")[0].textContent = t(key); };
      const clip = root.navigator && root.navigator.clipboard;
      if (!clip) { say("settings.copy_failed"); return; }
      clip.writeText(text).then(function () { say("settings.copied"); }, function () { say("settings.copy_failed"); });
    } });
    return el("div", { class: "set-copy" }, [el("code", { class: "kit-path", text: text }), button]);
  }

  /** A small closed list inside a section (the shared collapsible part). */
  function more(id, title, count, lines) {
    return kit.fold({ id: id, title: title, count: count, class: "set-more", children: el("ul", { class: "set-lines" }, lines) }).node;
  }

  /** A setup item in plain words: the tool sends a message id and values, the words are the screen's own. */
  function sentence(item) {
    const key = "settings.item." + item.detail;
    return i18n.has(key) ? t(key, item.params) : t("settings.setup.other", { id: item.id });
  }

  /** A fix's outcome beside the click: status, words, Open Log when there is a log, and close. */
  function fixLine(result) {
    return kit.statusFrame(el("div", { class: "set-result", role: result.level === "problem" ? "alert" : "status" }, [
      kit.status({ level: result.level, compact: true }).node,
      el("span", { class: "set-result-text", text: result.line }),
      result.logRef ? kit.button({ label: t("kit.run.open_log"), kind: "link", icon: "go-to-file", busyOnClick: false,
        onClick: function () { context.openRef(result.logRef); } }) : null,
      kit.iconButton("close", t("settings.setup.dismiss"), function () { context.op("dismissFix", { id: result.id }); })
    ]), result.level);
  }

  /**
   * A running fix, with its own Stop: the run bar that also has one is scrolled out of view here, and
   * a run has no time limit.
   */
  function runningLine(words, withStop, batch) {
    const stop = kit.button({ label: t("kit.run.stop"), kind: "link", icon: "debug-stop", busyOnClick: false, onClick: function () {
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
      input.addEventListener("keydown", function (event) { if (event.key === "Enter") { addWord(); } });
      return [g.words.length ? el("ul", { class: "set-chips" }, g.words.map(function (word) {
        return chip(word, null, word, function () {
          edit("shared.do_not_translate", g.words.filter(function (w) { return w !== word; }));
        }, "word-" + word);
      })) : el("p", { class: "kit-muted", text: t("settings.words.none") }),
      el("div", { class: "set-row" }, [input, kit.button({ label: t("settings.words.add"), icon: "add", busyOnClick: false, onClick: addWord })])];
    },

    /**
     * Overnight runs are not ruled yet (owner ruling O3), so the section says runs start only by hand,
     * in one line, instead of offering a window that does nothing (visual pass 1). scheduleControls
     * below stays for the day the ruling comes.
     */
    schedule: function () {
      return [el("p", { class: "set-off" }, [kit.icon("circle-slash"), el("span", { text: t("settings.schedule.off") })])];
    },

    /** The overnight window controls; unused until overnight runs are ruled (O3). */
    scheduleControls: function (g) {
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
      const mode = pick(t("settings.schedule.when"), [["manual", t("settings.schedule.manual")], ["overnight", t("settings.schedule.overnight")]],
        s.overnight ? "overnight" : "manual", function (v) {
          if (v === "overnight") { send({}); } else { edit("shared.schedule.overnight", null); }
        }, "when");
      // The window's own controls appear only when the window is chosen.
      if (!s.overnight) { return [mode]; }
      const days = el("fieldset", { class: "set-days" }, [el("legend", { class: "set-label", text: t("settings.schedule.days") })]
        .concat(s.allDays.map(function (day) {
          const box = el("input", { type: "checkbox", dataset: { focus: "day-" + day } });
          box.checked = s.days.indexOf(day) >= 0;
          box.addEventListener("change", function () {
            // No day left is refused by the controller; the box comes back.
            send({ days: s.allDays.filter(function (d) { return d === day ? box.checked : s.days.indexOf(d) >= 0; }) });
          });
          return el("label", { class: "set-day" }, [box, el("span", { text: t("settings.day." + day) })]);
        })));
      return [mode,
        pick(t("settings.schedule.start"), withTime(s.start), s.start, function (v) { send({ start: v }); }, "start"),
        pick(t("settings.schedule.stop"), withTime(s.stop), s.stop, function (v) { send({ stop_by: v }); }, "stop"),
        days,
        pick(t("settings.schedule.hours"), [["", t("settings.default")]].concat(s.hourChoices.map(function (n) {
          return [n, kit.tp("settings.schedule.hours_value", n)];
        })), s.hours === null ? "" : s.hours, function (v) {
          edit("shared.schedule.max_gpu_hours_per_night", v === "" ? null : Number(v));
        }, "hours")];
    },

    limits: function (g) {
      const limit = function (label, path, value, choices, fallback, focusId) {
        return pick(t(label), [["", t(fallback)]].concat(choices.map(function (n) { return [n, kit.number(n)]; })),
          value === null ? "" : value, function (v) { edit(path, v === "" ? null : Number(v)); }, focusId);
      };
      return [limit("settings.limits.texts", "shared.limits.max_strings", g.limits.texts, g.limits.textChoices, "settings.no_limit", "texts"),
        limit("settings.limits.failures", "shared.limits.max_validation_failures", g.limits.failures, g.limits.failureChoices,
          "settings.default", "failures")];
    },

    folders: function (g) {
      const rows = g.folders.map(function (f) {
        const choices = [[-1, t("settings.automatic")]].concat(f.choices.map(function (c, i) {
          // The measured speed stands beside each folder once the drive test ran.
          return [i, c.read === null ? c.folder : t("settings.folders.read", { folder: c.folder, speed: kit.number(c.read) })];
        }));
        return pick(t("settings.folders." + f.role), choices, f.chosen, function (v) {
          context.op("folder", { role: f.role, index: Number(v) });
        }, "folder-" + f.role);
      });
      const speeds = g.speeds.map(function (s) {
        const fill = el("span", { class: "set-speed-fill" });
        fill.style.setProperty("width", s.share + "%");
        return el("li", { class: "set-speed" }, [el("code", { class: "kit-path", text: s.folder }),
          s.skipped ? el("span", { class: "kit-muted", text: t("settings.speed.skipped", { reason: s.skipped }) })
            : el("span", { text: t("settings.speed.line", { read: kit.number(s.read), write: kit.number(s.write) }) }),
          s.skipped ? null : el("span", { class: "set-speed-bar", "aria-hidden": "true" }, fill)]);
      });
      return rows.concat([
        g.canTest ? el("div", { class: "set-row" }, [kit.button({ label: t("settings.speed.button"), icon: "dashboard",
          onClick: function () { context.op("testSpeed"); } }), el("span", { class: "kit-muted", text: t("settings.speed.note") })]) : null,
        speeds.length ? el("ul", { class: "set-list" }, speeds) : null]);
    },

    pc: function (f) {
      const row = function (label, value, level) {
        const badge = level ? kit.status({ level: level, compact: true }).node : null;
        return el("div", { class: "set-fact" }, [el("dt", { text: label }), el("dd", {}, [el("span", { text: value }), badge])]);
      };
      return [el("dl", { class: "set-facts" }, [
        row(t("settings.pc.graphics"), f.graphics ? f.graphics.name : t("settings.pc.none")),
        f.graphics ? row(t("settings.pc.graphics_memory"), f.graphics.freeBytes === null
          ? t("settings.pc.total", { total: gb(f.graphics.memoryBytes) })
          : t("settings.pc.of_free", { total: gb(f.graphics.memoryBytes), free: gb(f.graphics.freeBytes) })) : null,
        row(t("settings.pc.memory"), t("settings.pc.of_free", { total: gb(f.memory.totalBytes), free: gb(f.memory.freeBytes) })),
        row(t("settings.pc.python"), f.python || t("kit.unknown"), f.python ? "ok" : "attention"),
        f.ollama ? row(t("settings.pc.ollama"), f.ollama.installed
          ? t("settings.pc.installed", { version: f.ollama.version || t("kit.unknown") }) : t("settings.pc.missing"),
        f.ollama.installed ? "ok" : "problem") : null
      ].concat(f.drives.map(function (d) {
        return row(t("settings.pc.drive", { folder: d.path }), t("settings.pc.gb", { value: gb(d.freeBytes) }));
      })))];
    },

    /**
     * The setup list. The tab headline above everything already says how many items are open and when
     * it was checked, so this section starts straight with the items. primaryOk: no save bar or
     * confirmation holds the primary, so the first fix is the tab's one primary button.
     * fix: {fixing: item id or null, result: the last fix's outcome or null, folderRun: "create all"
     * progress or null, folderResults: its outcome per folder}.
     */
    setup: function (pc, primaryOk, fix) {
      const s = pc.setup;
      slots = {};
      if (!s) { return [el("p", { class: "kit-muted", text: t("settings.setup.unavailable") })]; }
      let primaryUsed = !primaryOk;
      const head = s.open.length ? null : kit.statusFrame(el("p", { class: "set-notice" },
        [kit.status({ level: "ok", compact: true }).node, el("span", { text: t("settings.setup.ready") })]), "ok");
      const rows = s.open.map(function (item) {
        const size = item.downloadBytes ? (item.downloadBytes / 1e9).toFixed(1) : null;
        // Only the first fixable item gets the primary look; the rest stay secondary (one primary per tab).
        const isPrimary = item.fixable && !primaryUsed;
        if (isPrimary) { primaryUsed = true; }
        const running = fix.fixing === item.id;
        // The confirmation for this row's fix goes here, beside the button that asked.
        slots[item.id] = el("div", { class: "set-item-confirm" });
        return kit.statusFrame(el("li", { class: "set-item", dataset: { id: item.id } }, [
          el("div", { class: "set-item-head" }, [el("span", { text: sentence(item) }),
            kit.status({ level: item.level, word: item.state === "unknown" ? t("settings.setup.unknown_word") : undefined }).node]),
          item.admin ? el("p", { text: t("settings.setup.admin") }) : null,
          // A fix shows what it changes; a step the person follows can be copied. Choosing a model is a
          // control on Setup > Engines, so it gets a button there instead of a command to copy.
          item.fixable ? el("ul", { class: "set-lines" }, item.preview.map(function (l) { return el("li", { text: l }); }))
            : item.choose ? null : item.instructions.map(copyLine),
          el("div", { class: "set-row" }, [
            // Fix: this item showed "python scripts/translate.py models table", a path an installed
            // copy does not have; the button opens the tab where the model is chosen.
            item.choose ? kit.button({ label: t("settings.setup.choose_model"), icon: "settings-gear", busyOnClick: false,
              onClick: function () { context.send({ type: "command", command: "saropaTranslate.openScreen", args: "engines" }); } }) : null,
            // While its fix runs the row shows the run in place of the button.
            // During "create all" the one Stop is beside the count above the list.
            running ? runningLine(null, !fix.folderRun) : null,
            item.fixable && !running ? kit.button({ label: size ? t("settings.setup.download", { size: size }) : t("settings.setup.fix"),
              // One fix at a time: the other rows wait for the running one.
              kind: isPrimary ? "primary" : "secondary", disabled: Boolean(fix.fixing),
              icon: size ? "cloud-download" : "wrench", onClick: function () { context.op("fix", { id: item.id }); } }) : null,
            item.recheck ? kit.button({ label: t("settings.setup.recheck"), icon: "refresh",
              onClick: function () { context.op("recheck"); } }) : null
          ]),
          fix.result && fix.result.id === item.id ? fixLine(fix.result) : null,
          slots[item.id]
        ]), item.level);
      });
      const fine = s.fine.length ? more("settings.setup.fine", kit.tp("settings.setup.fine", s.fine.length), null,
        s.fine.map(function (i) { return el("li", { text: sentence(i) }); })) : null;
      // A fixed item leaves the open list, so its outcome then stands above the list.
      const listed = function (id) { return s.open.some(function (i) { return i.id === id; }); };
      const gone = fix.result && !listed(fix.result.id) ? fixLine(fix.result) : null;
      // A recheck can drop the row while its fix still runs; the progress and Stop must not go with it.
      const orphan = fix.fixing && !fix.folderRun && !listed(fix.fixing) ? runningLine() : null;
      // Two or more missing folders: one button for all of them, its question, count and outcomes.
      slots[ALL_FOLDERS] = el("div", { class: "set-item-confirm" });
      const folders = s.open.filter(function (i) { return i.folder; }).length;
      const all = fix.folderRun
        ? runningLine(t("settings.setup.creating", { done: fix.folderRun.done, total: fix.folderRun.total }), true, true)
        : folders > 1 ? el("div", { class: "set-row" }, kit.button({ label: t("settings.setup.create_all"), icon: "new-folder",
          disabled: Boolean(fix.fixing), onClick: function () { context.op("fixFolders"); } })) : null;
      const outcomes = fix.folderResults.map(fixLine);
      return [orphan, gone, all, slots[ALL_FOLDERS]].concat(outcomes, [head, rows.length ? el("ul", { class: "set-list" }, rows) : null, fine]);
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

    dev: function (dev) {
      const unknown = function () { return el("p", { class: "kit-muted", text: t("settings.dev.unknown") }); };
      const helper = dev.helper ? el("p", { class: "set-row" }, [
        el("span", { text: dev.helper.running
          ? t("settings.dev.helper_running", { state: dev.helper.state || t("kit.unknown"), jobs: dev.helper.jobs })
          : t("settings.dev.helper_stopped") }),
        kit.status({ level: dev.helper.running ? "ok" : "attention", compact: true }).node]) : unknown();
      const signals = dev.signals ? more("settings.dev.signals", t("settings.dev.signals"), dev.signals.length,
        dev.signals.map(function (s) { return el("li", { text: s.name + ": " + s.value }); })) : unknown();
      const projects = !dev.projects ? unknown() : !dev.projects.length
        ? el("p", { class: "kit-muted", text: t("settings.dev.projects_none") })
        : el("ul", { class: "set-list" }, dev.projects.map(function (p) {
          const level = p.approved ? "ok" : "attention";
          return kit.statusFrame(el("li", { class: "set-item" }, [
            el("div", { class: "set-item-head" }, [el("strong", { text: p.name }),
              kit.status({ level: level, word: t(p.approved ? "settings.dev.approved" : "settings.dev.not_approved") }).node]),
            el("code", { class: "kit-path", text: p.path }),
            // One click allows or stops allowing (owner ruling): the click sends the row's one-click token,
            // and only a real click (event.isTrusted) sends it. Without a token the row's op only redraws.
            // p.busy: this row's click is being acted on, so the button waits instead of sending again.
            el("div", { class: "set-row" }, kit.button({ label: t(p.approved ? "settings.dev.revoke" : "settings.dev.approve"),
              disabled: Boolean(p.busy),
              onClick: function (event) {
                if (p.token && event && event.isTrusted === false) { kit.clearBusy(event.currentTarget.parentNode); return; }
                if (p.token) { context.confirm(p.token); return; }
                context.op(p.approved ? "revoke" : "approve", { name: p.name });
              } }))
          ]), level);
        }));
      const build = el("div", { class: "set-row" }, ["full", "check", "test", "package", "screens"].map(function (mode) {
        return kit.button({ label: t("settings.dev." + mode), onClick: function () { context.op("build", { mode: mode }); } });
      }));
      return [el("h3", { text: t("settings.dev.helper") }), helper, signals,
        el("h3", { text: t("settings.dev.projects") }), projects, el("h3", { text: t("settings.dev.build") }), build];
    }
  };

  // ------------------------------------------------------------ sections

  /** What stands above a part's content while its check has no data yet, or has failed. */
  function partNotes(part, hasData) {
    // The failure card itself stands at the top of the tab (paintHead); the section only marks its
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

  /** One collapsible section. All start closed; the setup list opens itself while it has a step. */
  function makeSection(id) {
    const body = el("div", { class: "set-body" });
    const confirm = el("div", { class: "set-confirm" });
    const part = kit.fold({ id: "settings." + id, title: t(TITLES[id]), class: "set-section", titleClass: "set-title",
      children: [confirm, body] });
    part.node.dataset.section = id;
    return { node: part.node, fold: part, body: body, confirm: confirm };
  }

  /** True while a fix runs or its outcome is on show, so the setup list stays where the click was. */
  function fixShown(state) {
    return Boolean(state.fixResult || state.fixing || (state.folderResults || []).length);
  }

  /**
   * Each section's header: how many things it holds and its status, so a closed section never hides a
   * warning or a failed check.
   */
  function paintSummaries(state) {
    const settings = state.settings || {};
    const pc = state.pc || {};
    const put = function (id, count, level, note) { sections[id].fold.update({ count: count, level: level, note: note || null }); };
    // What a part's check says before its own content can: failed is red, still reading is neutral.
    const checkLevel = function (part, hasData) {
      return part.phase === "failed" ? "problem" : hasData ? null : "checking";
    };
    const groups = settings.groups;
    const bad = checkLevel(settings, Boolean(groups));
    put("languages", groups ? groups.languages.selected.length : null,
      bad || (groups.languages.selected.length ? "ok" : "attention"));
    put("words", groups ? groups.words.length : null, bad || "ok");
    // Overnight runs are not offered yet, so the closed header says they are off.
    put("schedule", null, bad, groups ? t("settings.off") : null);
    put("limits", null, bad || "ok");
    put("folders", groups ? groups.folders.length : null, bad || "ok");
    const facts = pc.facts;
    const missing = facts && facts.ollama && !facts.ollama.installed;
    put("pc", null, checkLevel(pc, Boolean(facts)) || (missing || !facts.python ? "attention" : "ok"));
    const setup = pc.setup;
    const open = setup ? setup.open : [];
    // The worst open item sets the header: red only when an item itself is red.
    const worst = open.some(function (i) { return i.level === "problem"; }) ? "problem" : open.length ? "attention" : "ok";
    put("setup", setup ? open.length : null, pc.phase === "failed" ? "problem" : setup ? worst : "checking");
    // The setup list is the tab's next step only while something in it is open.
    // Fix: fixing the last open item closed and moved the section, hiding the "Done" line.
    sections.setup.fold.defaultOpen(open.length > 0 || fixShown(state));
    put("history", settings.history ? settings.history.length : null, groups && !settings.history ? "attention" : null);
    const dev = state.dev;
    const devWaits = dev && ((dev.helper && !dev.helper.running)
      || (dev.projects || []).some(function (p) { return !p.approved; }));
    put("dev", null, dev ? (devWaits || !dev.helper ? "attention" : "ok") : null);
  }

  /** Hide sections with nothing to show, and those whose words do not hold the search text. */
  function filter() {
    const wanted = String(search.value || "").trim().toLowerCase();
    let shown = 0;
    ORDER.forEach(function (id) {
      const section = sections[id];
      const there = signatures[id] !== "null";
      const hit = !wanted || section.node.textContent.toLowerCase().indexOf(wanted) >= 0;
      section.node.hidden = !there || !hit;
      if (there && hit) { shown += 1; }
      // A search hit is shown open; clearing the search puts each section back as the user had it.
      if (wanted && hit) { section.fold.reveal(); } else if (!wanted && searching) { section.fold.restore(); }
    });
    searching = Boolean(wanted);
    nothing.hidden = !wanted || shown > 0;
  }

  /** The unsaved changes with the one primary button; empty when nothing changed. */
  function paintSave(state) {
    const changes = (state.settings && state.settings.changes) || [];
    top.replaceChildren();
    if (state.notice) {
      top.appendChild(kit.statusFrame(el("p", { class: "set-notice", role: "status" },
        [kit.status({ level: "attention", compact: true }).node, el("span", { text: state.notice }),
          // A refused approval change keeps its log reachable (the run bar is gone by now).
          state.noticeLogRef ? kit.button({ label: t("kit.run.open_log"), kind: "link", busyOnClick: false,
            onClick: function () { context.openRef(state.noticeLogRef); } }) : null]), "attention"));
    }
    if (!changes.length) { return; }
    top.appendChild(kit.statusFrame(el("div", { class: "set-save" }, [
      el("div", { class: "set-item-head" }, [el("strong", { text: kit.tp("settings.changes", changes.length) }),
        kit.status({ level: "attention", compact: true }).node]),
      el("ul", { class: "set-lines" }, changes.map(function (c) {
        return el("li", { text: t("settings.change_line", { what: pathName(c.path), from: words(c.from, c.path), to: words(c.to, c.path) }) });
      })),
      el("div", { class: "kit-actions" }, [
        // While a confirmation is open its button is the one primary button.
        state.confirm ? null : kit.primary(t("settings.save"), function () { context.op("save"); }),
        kit.button({ label: t("settings.discard"), onClick: function () { context.op("discard"); } })])
    ]), "attention"));
  }

  /** Put the confirmation bar in the section that asked for it; a setup fix's bar goes in its row. */
  function paintConfirm(state) {
    ORDER.forEach(function (id) { sections[id].confirm.replaceChildren(); });
    Object.keys(slots).forEach(function (id) { slots[id].replaceChildren(); });
    const c = state.confirm;
    if (!c) { return; }
    const section = sections[state.confirmAt] || sections.setup;
    // A question must be seen, so its section opens (not remembered as the user's choice).
    section.fold.reveal();
    // Fix: the bar stood at the top of the section, away from the Fix button that was clicked.
    const row = state.confirmAt === "setup" && state.confirmItem ? slots[state.confirmItem] : null;
    (row || section.confirm).appendChild(context.confirmBar({ id: c.id, text: c.text, label: c.action }));
  }

  /**
   * The tab's headline: status, one line on what to do, and the check time (visual pass 1: the tab had
   * no status, headline or check time). Left out while unsaved changes exist, since the save bar right
   * under it then says the same count and holds Save Changes, and while nothing has been read yet,
   * since the first-check rows speak then.
   */
  function paintHead(state) {
    head.replaceChildren();
    const settings = state.settings || {};
    const pc = state.pc || {};
    if ((settings.changes || []).length || (settings.phase === "loading" && pc.phase === "loading")) { return; }
    const open = (pc.setup && pc.setup.open) || [];
    const serious = open.some(function (i) { return i.level === "problem"; });
    // A failed part: its own failure card (plain line, the fix, log path, Open Log) is the headline, so
    // what failed and its log are on top, not in a section below the fold.
    const failedParts = [settings, pc].filter(function (p) { return p.phase === "failed"; });
    if (failedParts.length) {
      failedParts.forEach(function (p) {
        head.appendChild(kit.failure({ line: p.line, fix: t("settings.head.failed_detail"), log: p.log,
          onOpenLog: p.logRef ? function () { context.openRef(p.logRef); } : null }));
      });
      return;
    }
    let spec;
    if (open.length) {
      spec = { tone: serious ? "bad" : "warn", title: kit.tp("settings.setup.attention", open.length), detail: t("settings.head.fix") };
    } else {
      spec = { tone: "ok", title: t("settings.head.ok"), detail: t("kit.state.nothing") };
    }
    spec.checkedAt = settings.checkedAt || pc.checkedAt || null;
    head.appendChild(kit.headline(spec));
  }

  /**
   * Put the sections in order. With setup items open, the setup list comes first, so its fix (the
   * tab's primary) is visible without scrolling; otherwise the usual order. Nodes move only when the
   * order changes, so an open section or a half-typed word is kept.
   */
  function placeSections(order) {
    const key = order.join(",");
    if (placed === key) { return; }
    placed = key;
    order.forEach(function (id) { holder.insertBefore(sections[id].node, nothing); });
  }

  /** Put the headline, search box, save bar and sections into the tab (once, or again after the unavailable card). */
  function frameUp() {
    holder.replaceChildren(head, top, searchBox);
    ORDER.forEach(function (id) { holder.appendChild(sections[id].node); });
    holder.appendChild(nothing);
    placed = ORDER.join(",");
    built = true;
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
    paintHead(state);
    paintSave(state);
    // A running or just finished fix keeps the setup list first, where the click was.
    const openItems = (state.pc && state.pc.setup ? state.pc.setup.open.length : 0) || fixShown(state);
    placeSections(openItems ? ["setup"].concat(ORDER.filter(function (id) { return id !== "setup"; })) : ORDER);
    const settings = state.settings;
    SETTINGS_GROUPS.forEach(function (id) {
      const data = settings.groups;
      // The failure or loading note stands once, in the first group; the others wait hidden.
      const first = id === SETTINGS_GROUPS[0];
      let signature = null;
      if (data) {
        signature = { data: data[id], speeds: id === "folders" ? [data.speeds, data.canTest] : null,
          failed: first && settings.phase === "failed" };
      } else if (first) {
        signature = { phase: settings.phase, line: settings.line };
      }
      paint(id, signature, function () {
        return (first ? partNotes(settings, Boolean(data)) : []).concat(data ? draw[id](data) : []);
      });
    });
    const pc = state.pc;
    paint("pc", { phase: pc.phase, facts: pc.facts }, function () {
      return partNotes(pc, Boolean(pc.facts)).concat(pc.facts ? draw.pc(pc.facts) : []);
    });
    // The first fix is the tab's primary only when no save bar or confirmation holds the primary.
    const primaryOk = !(settings.changes || []).length && !state.confirm;
    const fix = { fixing: state.fixing || null, result: state.fixResult || null, folderRun: state.folderRun || null,
      folderResults: state.folderResults || [] };
    paint("setup", pc.facts ? { setup: pc.setup, at: pc.checkedAt || null, primaryOk: primaryOk, fix: fix } : null,
      function () { return draw.setup(pc, primaryOk, fix); });
    paint("history", settings.groups ? { history: settings.history } : null, function () { return draw.history(settings.history); });
    paint("dev", state.dev || null, function () { return draw.dev(state.dev); });
    paintSummaries(state);
    paintConfirm(state);
    filter();
  }

  root.SaropaScreen.register("settings", {
    mount: function (node, ctx) {
      context = ctx;
      signatures = {};
      sections = {};
      slots = {};
      built = false;
      searching = false;
      holder = el("div", { class: "kit-tab set-tab" });
      search = el("input", { type: "search", class: "set-input set-search", "aria-label": t("settings.find"), placeholder: t("settings.find") });
      search.addEventListener("input", function () { if (built) { filter(); } });
      searchBox = el("div", {}, search);
      top = el("div", { class: "set-top" });
      head = el("div", { class: "set-head" });
      placed = null;
      nothing = el("p", { class: "kit-muted", hidden: true, text: t("settings.none_found") });
      ORDER.forEach(function (id) { sections[id] = makeSection(id); });
      node.appendChild(holder);
      holder.appendChild(kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node);
    },
    update: update,
    destroy: function () {
      if (holder) { holder.remove(); }
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
