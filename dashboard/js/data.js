/*
 * The dashboard data layer (WS08 task 8; shared-pages proposal in WS13).
 *
 * Pages never load data themselves: they ask this layer for a view by name
 * and send actions through it. The layer talks to one transport, and every
 * transport implements the same three calls:
 *
 *   transport.live            true when actions can reach the hub (daemon or extension)
 *   transport.load(request)   Promise of the answer to {view, params} or {strings: true}
 *   transport.act(action)     Promise of the result of one action ({kind, ...})
 *
 * Transports here:
 *   embeddedTransport(doc)    the static report: the bundle and strings are inside the page
 *   fixtureTransport(...)     tests and previews: a bundle held in memory
 *   browserTransport(opts)    the live dashboard: the daemon's loopback API (WS11)
 * The VS Code webview transport is WS13's postMessage bridge with the same calls.
 *
 * This file is the only place that calls fetch (WS08 task 8 acceptance).
 */
(function (root) {
  "use strict";

  // Element ids of the JSON blocks the static report embeds (written by hub.report.html_out).
  const BUNDLE_ID = "saropa-report-data";
  const STRINGS_ID = "saropa-strings";
  // View names a page may ask for; one list, so a typo fails loudly instead of showing nothing.
  // "logs" and "log" are live only (the helper reads the log files); a static report has neither, and its
  // bundle answers them with null, which the Logs page shows as "open the live dashboard".
  const VIEWS = ["meta", "overview", "project", "language", "findings", "levels", "models", "config",
    "jobs", "pc", "setup", "keyscan", "logs", "log"];

  /** Answer one view request from a report-data.v1 bundle (shared by the bundle transports). */
  function resolveView(bundle, name, params) {
    const views = bundle.views || {};
    const args = params || {};
    // meta: what every page needs to choose its state (mode, audit state, generation time).
    if (name === "meta") {
      return { mode: bundle.mode, generated_at: bundle.generated_at, audit: bundle.audit,
        projects: Object.keys(views.projects || {}), languages: Object.keys(views.languages || {}) };
    }
    // Project and language views are keyed by name; an unknown one is the page's "not found".
    if (name === "project") {
      return (views.projects || {})[args.name] || null;
    }
    if (name === "language") {
      return (views.languages || {})[args.locale] || null;
    }
    return Object.prototype.hasOwnProperty.call(views, name) ? views[name] : null;
  }

  /**
   * Report a failure caught on a dashboard page, and return the plain {context, message} the page draws in its own
   * card. Where the screens' kit is loaded (the editor webview) the failure goes through kit.reportError to the
   * extension; elsewhere (static report, live dashboard) it goes to a host hook (window.saropaReportError) when one
   * is set, and always to the console, so a failure never vanishes. Never throws.
   */
  function reportFailure(context, err) {
    const message = String((err && err.message) || err || "unknown error").split("\n")[0].slice(0, 300);
    try {
      if (root.SaropaKit && typeof root.SaropaKit.reportError === "function") {
        root.SaropaKit.reportError(context, err);
      } else {
        if (typeof root.saropaReportError === "function") {
          root.saropaReportError({ context: context, message: message, stack: err && err.stack ? String(err.stack) : "" });
        }
        if (root.console && typeof root.console.error === "function") {
          root.console.error("saropa-dashboard: " + context + ": " + message);
        }
      }
    } catch (inner) {
      // Reporting must never throw a second failure; the original is the one that matters.
    }
    return { context: String(context), message: message };
  }

  /** Read and parse one embedded JSON block; null when the page has none. */
  function readBlock(doc, id) {
    const node = doc.getElementById(id);
    // No block: this page was not built as a static report.
    if (!node) {
      return null;
    }
    try {
      return JSON.parse(node.textContent);
    } catch (err) {
      // Fix (error audit G8): a damaged embedded block threw a bare SyntaxError that named neither the block nor the
      // cause. It is reported with the block's id and rethrown plainly, so app.js can draw what failed.
      reportFailure("read the embedded data block " + id, err);
      throw new Error("The embedded data block " + id + " is not valid JSON.");
    }
  }

  /** A transport over an in-memory bundle; actions go to onAction when given. */
  function fixtureTransport(bundle, strings, onAction) {
    const live = bundle.mode === "live" && typeof onAction === "function";
    return {
      live: live,
      load: function (request) {
        // Strings come with the fixture, like every other piece of data.
        if (request.strings) {
          return Promise.resolve(strings || {});
        }
        return Promise.resolve(resolveView(bundle, request.view, request.params));
      },
      act: function (action) {
        // A static or action-less fixture refuses actions the same way the static report does.
        if (!live) {
          return Promise.reject(new Error("static"));
        }
        return Promise.resolve(onAction(action));
      }
    };
  }

  /** The static report's transport: bundle and strings embedded in the page; never live. */
  function embeddedTransport(doc) {
    const bundle = readBlock(doc, BUNDLE_ID);
    // A static report built without data is a build error; say so instead of rendering blanks.
    if (!bundle) {
      throw new Error("no-embedded-data");
    }
    // Force static: a static file can never reach the hub, whatever the bundle says.
    const frozen = Object.assign({}, bundle, { mode: "static" });
    return fixtureTransport(frozen, readBlock(doc, STRINGS_ID) || {}, null);
  }

  /**
   * The live dashboard's transport: the daemon's loopback API (proposal for WS11 task 1).
   *   GET  {base}/api/view/{name}?{params}   one view, the same shape as the bundle's
   *   GET  {base}/api/strings?locale=        the page catalog
   *   POST {base}/api/action                 one action; the session token goes in a header
   * opts: {base, token, fetchImpl}. fetchImpl exists so tests can pass a fake.
   */
  function browserTransport(opts) {
    const options = opts || {};
    const base = options.base || "";
    const doFetch = options.fetchImpl || (root.fetch ? root.fetch.bind(root) : null);
    // The token proves the session (plan 10.3: run controls need it); never put it in a URL.
    const headers = { "Content-Type": "application/json" };
    if (options.token) {
      headers["X-Saropa-Session"] = options.token;
    }

    /**
     * One request with a JSON answer. A non-2xx answer rejects with an ActionFailure that keeps the
     * daemon's error envelope ({ok: false, error: {code, problems}}), so a page can say why the hub
     * refused instead of only "failed". A body that is not that envelope still rejects, with the status.
     */
    function call(path, init) {
      if (!doFetch) {
        return Promise.reject(new Error("no-fetch"));
      }
      return doFetch(base + path, Object.assign({ headers: headers, credentials: "same-origin" }, init || {}))
        .then(function (response) {
          if (response.ok) {
            return response.json();
          }
          return response.json().then(function (body) {
            throw failure(response.status, body);
          }, function () {
            // No JSON at all (a proxy page, an empty body): the status is all there is.
            throw failure(response.status, null);
          });
        }).then(undefined, function (err) {
          // Every failed request (network down, refused, bad body) is reported once here with its path, then
          // handed on unchanged so the page that asked still draws it in its own card.
          reportFailure("request to the live dashboard " + path.split("?")[0], err);
          throw err;
        });
    }

    return {
      live: true,
      load: function (request) {
        if (request.strings) {
          return call("/api/strings?locale=" + encodeURIComponent(request.locale || ""));
        }
        const query = new URLSearchParams(request.params || {}).toString();
        return call("/api/view/" + encodeURIComponent(request.view) + (query ? "?" + query : ""));
      },
      act: function (action) {
        return call("/api/action", { method: "POST", body: JSON.stringify(action) });
      }
    };
  }

  /**
   * The rejection of a refused or failed call: message "http-<status>", plus the daemon's error code
   * and problems when its answer carried the WS11 error envelope (daemon/api.py).
   */
  function failure(status, body) {
    const err = new Error("http-" + status);
    const detail = body && body.ok === false && body.error ? body.error : null;
    err.status = status;
    err.code = detail && typeof detail.code === "string" ? detail.code : "";
    // Problems are untrusted text; pages show them with textContent only.
    err.problems = detail && Array.isArray(detail.problems)
      ? detail.problems.filter(function (p) { return typeof p === "string"; }) : [];
    return err;
  }

  /** The layer the pages use: view(name, params), strings(locale), act(action), live. */
  function createLayer(transport) {
    return {
      live: Boolean(transport.live),
      view: function (name, params) {
        // Unknown view names are programming errors; fail where they happen.
        if (VIEWS.indexOf(name) < 0) {
          return Promise.reject(new Error("unknown-view:" + name));
        }
        return transport.load({ view: name, params: params || {} });
      },
      strings: function (locale) {
        return transport.load({ strings: true, locale: locale || "" });
      },
      act: function (action) {
        // Static pages never offer actions; a stray call is refused here too.
        if (!transport.live) {
          return Promise.reject(new Error("static"));
        }
        return transport.act(action);
      }
    };
  }

  root.SaropaData = {
    VIEWS: VIEWS,
    BUNDLE_ID: BUNDLE_ID,
    STRINGS_ID: STRINGS_ID,
    resolveView: resolveView,
    fixtureTransport: fixtureTransport,
    embeddedTransport: embeddedTransport,
    browserTransport: browserTransport,
    failure: failure,
    reportFailure: reportFailure,
    createLayer: createLayer
  };
})(typeof window !== "undefined" ? window : globalThis);
