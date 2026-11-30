/*
 * The live plural and placeholder preview (WOW 5): a stub until package W2-11 replaces this file.
 * W2-11 defines its API here and mounts it from the Problems and Review tabs. Until then the global
 * says it is not ready, so a tab can test for it instead of failing.
 */
(function (root) {
  "use strict";

  // ready stays false until W2-11 builds the preview; tabs show no preview while it is false.
  root.SaropaPluralPreview = { ready: false };
})(typeof window !== "undefined" ? window : globalThis);
