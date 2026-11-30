/*
 * Audit > overview tab: a stub until its Wave 2 package replaces this file (BUILD_PLAN section 4).
 * It already works: the kit's stub tab draws all seven states from a plain state (SaropaKit.stateView),
 * with "rings" skeleton rows while the first check runs, so the frame can be screenshotted per state.
 */
(function (root) {
  "use strict";

  // The shape of the skeleton matches the result this tab will show.
  root.SaropaScreen.register("overview", root.SaropaKit.stubTab("rings"));
})(typeof window !== "undefined" ? window : globalThis);
