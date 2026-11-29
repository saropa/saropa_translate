/*
 * Dashboard string lookup (WS08; UI rule: strings in a catalog, WS21).
 *
 * Every visible text on the pages comes from a catalog (strings.<locale>.json)
 * through t(key, params). The catalog reaches the page through the data layer
 * (data.js), never through a direct file read, so the browser, the static
 * report and the VS Code webview load strings the same way.
 */
(function (root) {
  "use strict";

  // The active catalog: a flat object of dotted keys to text.
  let strings = {};
  // Keys asked for but absent, reported once each so a missing string is visible in the console.
  const reported = new Set();

  /** Replace the active catalog (called once at boot with the data layer's strings). */
  function setStrings(catalog) {
    // A missing or damaged catalog leaves the keys visible instead of breaking the page.
    strings = catalog && typeof catalog === "object" ? catalog : {};
  }

  /** The text for key with {name} placeholders filled from params; the key itself when absent. */
  function t(key, params) {
    const template = Object.prototype.hasOwnProperty.call(strings, key) ? strings[key] : null;
    // An absent key shows as the key, which a reviewer can spot and a test can catch.
    if (template === null) {
      if (!reported.has(key)) {
        reported.add(key);
        root.console && root.console.warn && root.console.warn("missing-string:" + key);
      }
      return key;
    }
    const values = params || {};
    return template.replace(/\{([a-z_][a-z0-9_]*)\}/g, function (match, name) {
      // Unknown placeholders stay as written, so the gap is visible.
      return Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : match;
    });
  }

  /** True when the active catalog has key (used to show optional labels only when written). */
  function has(key) {
    return Object.prototype.hasOwnProperty.call(strings, key);
  }

  root.SaropaI18n = { setStrings: setStrings, t: t, has: has };
})(typeof window !== "undefined" ? window : globalThis);
