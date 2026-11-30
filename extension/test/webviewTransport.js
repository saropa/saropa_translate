/*
 * The test transport for the shared dashboard pages (WS13 task 2): it lets the tests run the real
 * pages (the ones the browser report and the live page use) against src/bridge.ts in a fake window.
 * Not shipped with the extension.
 *
 * dashboard/js/app.js uses window.saropaTransport when a host sets it before app.js runs. This file
 * sets it: the same three members as every data.js transport (live, load, act), answered by the
 * extension's bridge (extension/src/bridge.ts) over postMessage. The webview holds no session token
 * and makes no network request; the extension decides what reaches the daemon.
 *
 * Messages:
 *   to the extension     {type: "load" | "act", id, request}
 *   from the extension   {type: "answer", id, ok, result | error: {message, code, problems, status}}
 *                        {type: "navigate", route}   open a page (for example "findings" from a toast)
 *                        {type: "project", name}     the window's current project (default filter)
 */
(function (root) {
  "use strict";

  const vscode = root.acquireVsCodeApi();
  // The extension writes the mode on <html>; anything but "live" is read only.
  const live = root.document.documentElement.getAttribute("data-saropa-bridge") === "live";
  const pending = new Map();
  let nextId = 1;

  /** Send one request and wait for its answer. */
  function send(type, request) {
    return new Promise(function (resolve, reject) {
      const id = nextId++;
      pending.set(id, { resolve: resolve, reject: reject });
      vscode.postMessage({ type: type, id: id, request: request });
    });
  }

  /** The Error a page sees for a refused call: the same fields as data.js failure(). */
  function failure(error) {
    const detail = error || {};
    const err = new Error(typeof detail.message === "string" ? detail.message : "failed");
    err.status = typeof detail.status === "number" ? detail.status : 0;
    err.code = typeof detail.code === "string" ? detail.code : "";
    // Problems are untrusted text; pages show them with textContent only.
    err.problems = Array.isArray(detail.problems) ? detail.problems.filter(function (p) { return typeof p === "string"; }) : [];
    return err;
  }

  root.addEventListener("message", function (event) {
    const msg = event.data;
    // Only the extension posts into this webview; anything not shaped like its messages is ignored.
    if (!msg || typeof msg !== "object") {
      return;
    }
    // The window's current project changed: pages drawn from now on default their filter to it.
    if (msg.type === "project" && typeof msg.name === "string") {
      root.document.documentElement.setAttribute("data-saropa-project", msg.name);
      return;
    }
    if (msg.type === "navigate" && typeof msg.route === "string") {
      root.location.hash = "#/" + msg.route;
      return;
    }
    if (msg.type !== "answer" || !pending.has(msg.id)) {
      return;
    }
    const waiter = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.ok) {
      waiter.resolve(msg.result);
    } else {
      waiter.reject(failure(msg.error));
    }
  });

  root.saropaTransport = {
    live: live,
    load: function (request) { return send("load", request); },
    act: function (action) { return send("act", action); }
  };
})(window);
