/*
 * Shared visual components: result tiles, coverage meters, progress bars, step
 * tracker, activity log and the running-job panel (owner requirement R35).
 *
 * Usage (load after ui.js; styles in css/components.css):
 *   const c = window.SaropaComponents;
 *   c.tiles([{ value: "12", label: "Missing", tone: "warn" }])
 *   c.meter({ label: node, share: "99.9", tone: "ok", text: "detail" })
 *   const bar = c.progress("name");  bar.set(share, "running" === state)
 *   const steps = c.steps(["Queued", "Running"]);  steps.set(["done", "current"])
 *   const log = c.activityLog("Activity log");  log.add("line", "bad")
 *   const job = c.jobPanel(jobRow, live);  job.update(newRow);  job.tick()
 *   c.every(node, 1000, fn)   // repeats while node stays in the page
 *
 * Tones are "ok", "warn", "bad", "info" and "muted". A state is always shown as
 * text or a mark as well as a color. These job components show counts, shares and
 * time elapsed only; the expected end of a running translation is the editor run
 * bar's (style guide 6.2), measured there from the run's own speed.
 *
 * The webview policy blocks style attributes, so bar widths are set through the
 * style object (CSSOM), which the policy allows.
 */
(function (root) {
  "use strict";

  const t = root.SaropaI18n.t;
  const ui = root.SaropaUi;
  const el = ui.el;
  // Lines kept in a live activity log, so a long run does not grow the page without end.
  const LOG_LINES = 8;

  /** Result tiles: a large value over a short label, colored by tone. */
  function tiles(items) {
    return el("div", { class: "tiles" }, items.map(function (item) {
      return el("div", { class: "tile tone-" + item.tone }, [
        el("strong", { class: "tile-value", text: item.value }), el("span", { text: item.label })
      ]);
    }));
  }

  /**
   * A bar with set(share, live). share is the floored percentage Python computed
   * ("99.9") or null for an empty set; live adds the moving stripes of a running job.
   */
  function bar(role, label) {
    const fill = el("span", { class: "bar-fill" });
    const node = el("div", { class: "bar", role: role, "aria-label": label,
      "aria-valuemin": "0", "aria-valuemax": "100" }, [fill]);
    return {
      node: node,
      set: function (share, live) {
        const known = share !== null && share !== undefined;
        // No share means nothing to measure: no value is announced and no fill drawn.
        if (known) {
          node.setAttribute("aria-valuenow", String(share));
        } else {
          node.removeAttribute("aria-valuenow");
        }
        fill.style.setProperty("width", (known ? share : 0) + "%");
        node.classList.toggle("bar-live", Boolean(live));
      }
    };
  }

  /** A progress bar for a running task; the caller names it for screen readers. */
  function progress(label) {
    return bar("progressbar", label);
  }

  /** One coverage meter: name, bar, floored share and a detail line. */
  function meter(options) {
    // The label may be a link node; its text then names the meter for screen readers.
    const name = typeof options.label === "string" ? options.label : options.label.textContent;
    const line = bar("meter", name);
    line.set(options.share, false);
    return el("div", { class: "meter tone-" + options.tone }, [
      el("span", { class: "meter-label" }, options.label), line.node,
      el("span", { class: "meter-share", text: ui.pct(options.share) }),
      el("span", { class: "muted", text: options.text || "" })
    ]);
  }

  /** The tone of one completeness row (hub.report.c5_views): never a threshold invented here. */
  function coverageTone(row) {
    // Nothing measured is neither good nor bad.
    if (!row.total) {
      return "muted";
    }
    if (row.is_clean) {
      return "ok";
    }
    return row.hard ? "bad" : "warn";
  }

  /** A list of coverage meters for completeness rows; labelFor(row) names each one. */
  function coverage(rows, labelFor) {
    return el("div", { class: "meters" }, rows.map(function (row) {
      return meter({ label: labelFor(row), share: row.clean_pct, tone: coverageTone(row),
        text: t("meter.counts", { clean: row.clean, total: row.total, missing: row.missing }) });
    }));
  }

  /**
   * A step tracker. set(states) takes one state per step: "done", "current",
   * "pending", "failed" or "warning"; each state is also written as text.
   */
  function steps(labels) {
    const items = labels.map(function (label) {
      const state = el("span", { class: "step-state" });
      return { state: state, node: el("li", null, [el("span", { text: label }), " ", state]) };
    });
    return {
      node: el("ol", { class: "steps", "aria-label": t("jobs.steps") }, items.map(function (i) { return i.node; })),
      set: function (states) {
        items.forEach(function (item, index) {
          item.node.className = "step step-" + states[index];
          item.state.textContent = t("jobs.step_state." + states[index]);
          // Screen readers hear which step is the active one.
          if (states[index] === "current") {
            item.node.setAttribute("aria-current", "step");
          } else {
            item.node.removeAttribute("aria-current");
          }
        });
      }
    };
  }

  /** An activity log: add(text, tone) appends a line; only the newest LOG_LINES stay. */
  function activityLog(label, limit) {
    const keep = limit || LOG_LINES;
    const list = el("ul", { class: "log", role: "log", "aria-label": label, tabindex: "0" });
    const lines = [];
    return {
      node: list,
      add: function (text, tone) {
        const line = el("li", { class: "log-line", text: text });
        // The tone is added on its own: the class names stay single words in the source.
        line.classList.add("tone-" + (tone || "muted"));
        lines.push(line);
        list.appendChild(line);
        // Oldest lines drop off the top.
        while (lines.length > keep) {
          lines.shift().remove();
        }
      }
    };
  }

  /** The tone of one job row: a finished job with failed strings is a warning, not a success. */
  function jobTone(job) {
    if (job.state === "done") {
      return job.failed ? "warn" : "ok";
    }
    return { running: "info", failed: "bad", paused: "warn", stopped: "warn" }[job.state] || "muted";
  }

  /** The tracker states (queued, running, finished) for one job row. */
  function jobSteps(job) {
    const byState = {
      queued: ["current", "pending", "pending"],
      running: ["done", "current", "pending"],
      paused: ["done", "warning", "pending"],
      stopped: ["done", "warning", "pending"],
      failed: ["done", "failed", "pending"],
      done: ["done", "done", job.failed ? "warning" : "done"]
    };
    return byState[job.state] || byState.queued;
  }

  /**
   * Time elapsed in milliseconds, or null when the job has not started. Only a
   * running job on a live page counts up to now; every other case stops at the
   * time the status was written, so a stored report never keeps counting.
   */
  function elapsedMs(job, live, now) {
    const start = Date.parse(job.started_at);
    const end = live && job.state === "running" ? now : Date.parse(job.updated_at);
    if (Number.isNaN(start) || Number.isNaN(end)) {
      return null;
    }
    // A clock behind the daemon's must not show a negative time.
    return Math.max(0, end - start);
  }

  /** Milliseconds as h:mm:ss. */
  function duration(ms) {
    const seconds = Math.floor(ms / 1000);
    const two = function (n) { return (n < 10 ? "0" : "") + n; };
    return Math.floor(seconds / 3600) + ":" + two(Math.floor(seconds / 60) % 60) + ":" + two(seconds % 60);
  }

  /**
   * The panel of one job row (hub.report.ops_views.jobs_view). The same nodes are
   * reused by update(), so the bar and colors change with a transition.
   * live: true when the page can read newer status (the elapsed time then counts up).
   */
  function jobPanel(job, live) {
    let current = job;
    const title = job.project + " · " + job.locales.join(", ");
    const badge = el("span");
    const line = progress(title);
    const count = el("span", { class: "job-count" });
    const elapsed = el("span", { class: "job-elapsed" });
    const failedCount = el("span", { class: "job-failed" });
    const tracker = steps(["queued", "running", "finished"].map(function (s) { return t("jobs.step." + s); }));
    const log = activityLog(t("jobs.log"));
    const updated = el("p", { class: "job-updated" });
    // Why the job failed or waits (daemon job "cause"), and what to do; empty when there is nothing to say.
    const cause = el("p", { class: "job-cause" });
    const fix = el("p", { class: "detail" });
    // The link to the job's run log on the Logs page; only a live page can read logs.
    const logLink = el("p", { class: "job-log" });
    const node = el("article", { "aria-label": title }, [
      el("div", { class: "job-head" }, [el("h3", { text: title }), badge]),
      line.node,
      el("p", { class: "job-stats" }, [count, elapsed, failedCount]),
      cause, fix, logLink,
      tracker.node, log.node, updated
    ]);

    /**
     * The words for a job's cause: the plain sentence of its code (what failed and what to do) when the dashboard
     * has one, else the helper's own line (bugs: run failure causes, remaining gaps). A code with no sentence in
     * the strings keeps the raw line, so no cause is ever hidden.
     */
    function causeWords(job) {
      const key = job.cause_code ? "jobs.cause_word." + job.cause_code : "";
      return key && root.SaropaI18n.has(key) ? t(key) : job.cause;
    }

    /**
     * The cause line, its fix and the Show Log link (owner: errors were not useful and no log was exposed).
     * A failed job is red, so it always carries what to do (style guide 7.11); a job waiting to try again
     * after an engine failure says when, and needs nothing from the person.
     */
    function explain() {
      const failedJob = current.state === "failed";
      const retrying = Boolean(current.retry_at) && current.state === "queued";
      if (retrying) {
        cause.textContent = t("jobs.retry", { time: ui.clock(current.retry_at), cause: causeWords(current) || t("fmt.unknown") });
      } else {
        cause.textContent = failedJob && current.cause ? t("jobs.cause", { cause: causeWords(current) }) : "";
      }
      fix.textContent = failedJob ? t(live && current.log_id ? "jobs.failed_fix" : "jobs.failed_fix_static") : "";
      // A log id without a live page (a static report) cannot be read, so no link is drawn.
      if (live && current.log_id) {
        logLink.replaceChildren(ui.link(["logs", current.log_id], t("jobs.show_log")));
      } else {
        logLink.replaceChildren();
      }
    }

    /** Redraw the elapsed time only (called once a second on a live page). */
    function tick() {
      const ms = elapsedMs(current, live, Date.now());
      elapsed.textContent = ms === null ? t("jobs.not_started") : t("jobs.elapsed", { time: duration(ms) });
    }

    /** One log line for the row's state and counts at the time they were true. */
    function note() {
      log.add(t("jobs.log_line", { time: current.updated_at, state: t("job." + current.state),
        done: current.done, total: current.total }), jobTone(current));
    }

    /** Show a newer row of the same job; a log line is added only when something changed. */
    function update(next) {
      const changed = next.state !== current.state || next.done !== current.done || next.failed !== current.failed;
      current = next;
      draw();
      if (changed) {
        note();
      }
    }

    /** Put the current row into the panel's nodes. */
    function draw() {
      const tone = jobTone(current);
      node.className = "job tone-" + tone;
      badge.className = "badge badge-" + tone;
      badge.textContent = t("job." + current.state);
      line.set(current.progress_pct, current.state === "running");
      count.textContent = t("jobs.progress", { done: current.done, total: current.total,
        pct: ui.pct(current.progress_pct) });
      // Nothing failed: the line stays empty rather than showing a zero.
      failedCount.textContent = current.failed ? t("jobs.failed_count", { count: current.failed }) : "";
      tracker.set(jobSteps(current));
      updated.textContent = t("fmt.measured_at", { at: current.updated_at });
      explain();
      tick();
    }

    draw();
    note();
    return { node: node, update: update, tick: tick };
  }

  /**
   * Call fn every ms milliseconds while node is in the page; leaving the page
   * (a new route replaces the node) stops the timer. fn may return a promise.
   */
  function every(node, ms, fn) {
    // The text of the failure drawn last: a poll that fails the same way every few seconds draws it once.
    let drawn = "";
    /** Report a failed poll and show it in the card that holds the node (once per distinct reason). */
    function failed(err) {
      const text = String((err && err.message) || err || "");
      if (text === drawn) {
        // Same failure as the last tick: still reported (the host throttles), but not redrawn.
        if (root.SaropaData && root.SaropaData.reportFailure) {
          root.SaropaData.reportFailure("poll " + (node.className || "page") + " every " + ms + " ms", err);
        }
        return;
      }
      drawn = text;
      ui.showFailure(node, "poll " + (node.className || "page") + " every " + ms + " ms", err);
    }
    function again() {
      // The timer body itself is guarded: a throw before the poll starts must not end the loop silently.
      root.setTimeout(ui.guard("poll timer " + (node.className || "page"), function () {
        // Strictly true: a detached node, or a host without the property, ends the loop.
        if (node.isConnected !== true) {
          return;
        }
        // A failure in fn is reported and drawn in the node's card; the loop goes on so the next tick can recover.
        Promise.resolve().then(fn).then(function () { drawn = ""; again(); }, function (err) { failed(err); again(); });
      }, node), ms);
    }
    again();
  }

  root.SaropaComponents = {
    tiles: tiles, progress: progress, meter: meter, coverage: coverage, coverageTone: coverageTone, steps: steps,
    activityLog: activityLog, jobPanel: jobPanel, jobTone: jobTone, jobSteps: jobSteps, elapsedMs: elapsedMs,
    duration: duration, every: every
  };
})(typeof window !== "undefined" ? window : globalThis);
