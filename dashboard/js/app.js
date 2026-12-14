/*
 * Dashboard shell: transport choice, navigation, hash router and theme toggle (WS08 tasks 3 and 8).
 *
 * Transport order at boot:
 *   1. window.saropaTransport, when a host set one before this script (VS Code webview, WS13; tests);
 *   2. the embedded static report data (hub.report.html_out);
 *   3. the daemon's loopback API (live dashboard, WS11).
 * Pages are hash routes (#/project/<name>), so a static report works from a file and needs no server.
 */
(function (root) {
  "use strict";

  const doc = root.document;
  const ui = root.SaropaUi;
  const pages = root.SaropaPages;
  const t = root.SaropaI18n.t;
  // Theme choices in toggle order; "system" follows prefers-color-scheme (plan 10.4).
  const THEMES = ["system", "light", "dark"];
  const THEME_KEY = "saropa-dashboard-theme";

  /** The transport for this page (see the order above). */
  function pickTransport() {
    if (root.saropaTransport) {
      return root.saropaTransport;
    }
    if (doc.getElementById(root.SaropaData.BUNDLE_ID)) {
      return root.SaropaData.embeddedTransport(doc);
    }
    return root.SaropaData.browserTransport({ base: "", token: root.saropaSessionToken || "" });
  }

  /** Read the stored theme; storage can be missing or blocked, which means "system". */
  function storedTheme() {
    try {
      const value = root.localStorage.getItem(THEME_KEY);
      return THEMES.indexOf(value) >= 0 ? value : "system";
    } catch (err) {
      return "system";
    }
  }

  /** Apply a theme: "system" removes the attribute so the media query decides. */
  function applyTheme(theme, button) {
    if (theme === "system") {
      doc.documentElement.removeAttribute("data-theme");
    } else {
      doc.documentElement.setAttribute("data-theme", theme);
    }
    try {
      root.localStorage.setItem(THEME_KEY, theme);
    } catch (err) {
      // No storage (private window, webview policy): the choice lasts for this page only.
    }
    if (button) {
      button.textContent = t("theme." + theme);
      button.setAttribute("aria-label", t("theme.label", { theme: t("theme." + theme) }));
    }
  }

  /** Parse "#/name/arg1/arg2" into {name, params}; unknown names fall back to the overview. */
  function parseRoute(hash) {
    const parts = (hash || "").replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
    const name = parts.length && pages.routes[parts[0]] ? parts[0] : "overview";
    return { name: name, params: parts.slice(1) };
  }

  /** Build the shell (header, navigation, theme toggle, main area) once. */
  function shell(meta) {
    let theme = storedTheme();
    const toggle = ui.button("", function () {
      theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
      applyTheme(theme, toggle);
    }, "secondary");  // a standalone choice, not the forward action: the grey look
    toggle.classList.add("theme-toggle");
    applyTheme(theme, toggle);
    const nav = ui.el("nav", { class: "nav", "aria-label": t("nav.label") }, pages.nav.map(function (name) {
      return ui.el("a", { href: "#/" + name, dataset: { route: name }, text: t("nav." + name) });
    }));
    const main = ui.el("main", { id: "main", tabindex: "-1" });
    const mode = ui.badge(meta.mode === "live" ? "ok" : "muted", t("mode." + meta.mode));
    // The heading stays through loading and failed states, so every screen says "Saropa".
    const current = ui.el("span", { class: "brand-project" });
    const top = ui.el("header", { class: "top" }, [
      ui.el("div", { class: "brand" }, [ui.el("h1", { text: t("app.title") }), mode, current]), toggle
    ]);
    const app = doc.getElementById("app");
    app.replaceChildren(top, nav, main);
    return { main: main, nav: nav, current: current };
  }

  /** Name the current project under the heading; nothing is written when there is none. */
  function showCurrent(meta, parts) {
    const name = pages.current(meta.projects || []);
    parts.current.textContent = name ? t("app.project", { name: name }) : "";
  }

  // The number of the newest page change, so an older page that loads late never replaces a newer one.
  let renderSeq = 0;

  /** Render the page for the current hash into main, marking the active navigation link. */
  function render(layer, meta, parts) {
    const route = parseRoute(root.location.hash);
    Array.prototype.forEach.call(parts.nav.querySelectorAll("a"), function (a) {
      // Project and language pages belong to the overview in the navigation.
      const active = a.dataset.route === route.name ||
        (a.dataset.route === "overview" && (route.name === "project" || route.name === "language"));
      a.classList.toggle("active", active);
      if (active) { a.setAttribute("aria-current", "page"); } else { a.removeAttribute("aria-current"); }
    });
    // Style guide 7.16: nothing moves by itself, so the old page stays on screen until the new one is ready. Only the
    // first page (an empty main) shows the loading line; a page change marks main busy for screen readers instead.
    renderSeq += 1;
    const seq = renderSeq;
    if (!parts.main.children.length) {
      parts.main.replaceChildren(ui.message("busy", t("state.loading")));
    }
    parts.main.setAttribute("aria-busy", "true");
    // A page builder that throws before it returns a promise is also a failed load: it is turned into a rejection so
    // the one handler below reports it and draws the error state.
    new Promise(function (resolve) { resolve(pages.routes[route.name](layer, route.params, meta)); }).then(function (node) {
      // A newer page change won the race: its page is the one to show, so this older answer is dropped.
      if (seq !== renderSeq) { return; }
      parts.main.removeAttribute("aria-busy");
      parts.main.replaceChildren(node);
      // After the page: opening a project's page makes it the current one.
      showCurrent(meta, parts);
      doc.title = t("app.title_page", { page: t("nav." + (route.name === "project" || route.name === "language"
        ? "overview" : route.name)) });
    }, function (err) {
      // Only the newest page change reports its failure; an older one has been replaced already.
      if (seq !== renderSeq) { return; }
      // Reported under the page's route so the log names which page failed (it was only drawn before).
      root.SaropaData.reportFailure("show the " + route.name + " page", err);
      parts.main.removeAttribute("aria-busy");
      // A failed load is an error state with its reason and what to do (UI guide 7.15), never a blank page.
      parts.main.replaceChildren(ui.message("error", t("state.load_failed"),
        t("state.load_failed_fix", { reason: String(err && err.message || err) })));
    });
  }

  /** Start the dashboard with transport (or the one pickTransport finds). */
  function boot(transport) {
    let layer;
    try {
      layer = root.SaropaData.createLayer(transport || pickTransport());
    } catch (err) {
      // No transport (a damaged embedded block, no fetch): reported, and said on the page in a plain error box
      // (the catalog is not loaded yet, so the box carries the reason itself).
      root.SaropaData.reportFailure("start the dashboard: choose a data source", err);
      showStartFailure(err);
      return Promise.resolve(null);
    }
    return layer.strings(doc.documentElement.lang || "").then(function (strings) {
      root.SaropaI18n.setStrings(strings);
      return layer.view("meta");
    }).then(function (meta) {
      const parts = shell(meta);
      root.addEventListener("hashchange", ui.guard("change the page", function () { render(layer, meta, parts); }, parts.main));
      render(layer, meta, parts);
      return layer;
    }).then(undefined, function (err) {
      // A failed catalog or meta read, or a throw while building the shell, used to leave the loading line forever.
      root.SaropaData.reportFailure("start the dashboard: load the page data", err);
      showStartFailure(err);
      return null;
    });
  }

  /** Say on the page that the dashboard could not start, with the reason; the page has no catalog yet at this point. */
  function showStartFailure(err) {
    const app = doc.getElementById("app");
    if (!app) { return; }
    const reason = String(err && err.message || err);
    // The catalog may be missing, so the sentence falls back to its English words when the key is not loaded.
    const has = root.SaropaI18n.has;
    app.replaceChildren(ui.message("error", has("state.load_failed") ? t("state.load_failed") : "The dashboard could not start.",
      has("state.load_failed_fix") ? t("state.load_failed_fix", { reason: reason }) : "Reason: " + reason + ". Reload the page to try again."));
  }

  root.SaropaApp = { boot: boot, parseRoute: parseRoute };
  // Hosts that inject a transport later (webview bridge) set saropaManualBoot and call boot themselves.
  if (!root.saropaManualBoot) {
    if (doc.readyState === "loading") {
      doc.addEventListener("DOMContentLoaded", ui.guard("start the dashboard on page load", function () { return boot(); }, doc.body));
    } else {
      boot();
    }
  }
})(window);
