/*
 * The "Try {count} Texts" card, drawn the same on Translate ("This run") and Models. State comes from the
 * extension (screens/tabs/tryTexts.ts); this file only draws it and sends the clicks back as ops.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;

  /** The status icon of each verdict. "Not tested" has none: it is information, with nothing to warn about. */
  const LEVELS = { works: "ok", problems: "attention", does_not_work: "problem" };

  /** The texts-per-language choice. */
  function sizes(view, ctx, locked) {
    return el("fieldset", { class: "try-sizes" }, [el("legend", { text: ctx.t("try.size.title") }),
      view.sizes.map(function (size) {
        const input = el("input", { type: "radio", name: "try-size", dataset: { key: "try-size-" + size } });
        input.checked = view.size === size;
        input.disabled = locked;
        // Marked so a screen can hold and free the run controls without redrawing the card.
        input.classList.add("try-lock");
        input.addEventListener("change", kit.guard("try size " + size, function () { ctx.op("trySize", { size: size }); },
          function (report) { kit.showError(input, report); }));
        return el("label", { class: "try-size" }, [input, kit.number(size)]);
      })]);
  }

  /** The one next step of a row, as a quiet button, or null. */
  function step(row, ctx, locked, from) {
    const t = ctx.t;
    if (row.next === "forward") {
      // On Translate the way forward is the tab's own button, so the row only says nothing is left to fix.
      if (from === "translate") { return el("span", { class: "kit-muted", text: t("try.next.none") }); }
      return kit.button({ label: t("try.next.translate"), kind: "link", icon: "arrow-right",
        onClick: function () { ctx.op("tryNext", { locale: row.locale, step: "forward" }); } });
    }
    if (row.next === "again") {
      const again = kit.button({ label: t("try.next.again"), kind: "link", icon: "refresh", disabled: locked,
        ariaLabel: t("try.next.again_named", { language: row.name }),
        onClick: function () { ctx.op("tryAgain", { locale: row.locale }); } });
      again.classList.add("try-lock");
      return again;
    }
    if (row.next === "models") {
      return kit.button({ label: t("try.next.models"), kind: "link", icon: "arrow-right",
        ariaLabel: t("try.next.models_named", { language: row.name }),
        onClick: function () {
          ctx.op("tryNext", { locale: row.locale, step: "models" });
          // On Models itself the answer is the Compare button above, so the screen goes to it.
          if (from === "benchmark") { kit.showAnchor("bench-compare"); }
        } });
    }
    return null;
  }

  /** The source and answer texts of one language, closed until asked for. */
  function texts(row, ctx) {
    if (!row.items.length) { return null; }
    const t = ctx.t;
    return kit.fold({ id: "try.texts." + row.locale, title: t("try.texts.title"), count: row.items.length,
      children: el("ul", { class: "try-texts" }, row.items.map(function (item) {
        return el("li", {}, [
          el("div", { class: "kit-muted", text: item.english, lang: "en" }),
          el("div", { text: item.value === null ? t("try.texts.no_answer") : item.value, lang: row.locale, dir: "auto" }),
          item.passed ? null : el("div", { class: "kit-muted", text: t("try.texts.failed") })
        ]);
      })) }).node;
  }

  /** One language: name, verdict, the facts, the next step and the texts. */
  function line(row, ctx, locked, from) {
    const t = ctx.t;
    const facts = [];
    if (row.tried) { facts.push(t("try.row.passed", { passed: kit.number(row.passed), total: kit.number(row.tried) })); }
    // A rating belongs to a model for a language, so a language no model translates has none to show.
    if (row.model) {
      facts.push(row.rating === null ? t("try.row.no_rating") : t("try.row.rating", { rating: kit.number(row.rating) }));
    }
    const word = t("try.verdict." + row.verdict);
    return el("li", { class: "try-row" }, [
      el("div", { class: "try-row-head" }, [
        el("strong", { class: "try-name", text: row.name }),
        LEVELS[row.verdict] ? kit.status({ level: LEVELS[row.verdict], word: word }).node : el("span", { class: "kit-muted", text: word }),
        facts.length ? el("span", { class: "kit-muted", text: facts.join(" · ") }) : null,
        step(row, ctx, locked, from)
      ]),
      row.reason ? el("p", { class: "kit-muted", text: t("try.reason." + row.reason, { detail: row.detail || "" }) }) : null,
      texts(row, ctx)
    ]);
  }

  /** The finished result: its time, the headline and one row per language. */
  function result(view, ctx, locked, from) {
    const t = ctx.t;
    const r = view.result;
    if (!r) { return null; }
    return el("div", { class: "try-result" }, [
      el("p", { role: "status", text: (r.allWork ? t("try.result.all", { total: kit.number(r.total) })
        : t("try.result.some", { works: kit.number(r.works), total: kit.number(r.total) }))
        + " " + t("try.result.at", { time: kit.clock(r.at) }) }),
      r.textsOmitted ? el("p", { class: "kit-muted", text: t("try.result.omitted") }) : null,
      el("ul", { class: "try-rows" }, r.rows.map(function (row) { return line(row, ctx, locked, from); })),
      // The checks do not judge meaning (said above): this goes to where it is checked. One link for the whole
      // result, never one per row, and it runs nothing.
      el("div", {}, kit.button({ label: t("try.meaning"), title: t("try.meaning_tip"), kind: "link", icon: "arrow-right",
        busyOnClick: false, onClick: function () { ctx.op("tryMeaning"); } }))
    ]);
  }

  /**
   * The card for `view` (tryView), or null when the action does not apply. `from` is "translate" or
   * "benchmark"; `locked` holds the run controls while a run of this screen is under way.
   */
  function card(view, ctx, locked, from) {
    if (!view) { return null; }
    const t = ctx.t;
    const button = kit.button({ label: t("try.action", { count: kit.number(view.count) }), disabled: locked,
      onClick: function () { ctx.op("tryRun"); } });
    button.dataset.key = "try-run";
    button.classList.add("try-lock");
    return el("section", { class: "try-card", "aria-label": t("try.title") }, [
      el("h3", { class: "try-title", text: t("try.title") }),
      el("p", { class: "kit-muted", text: t("try.about", { per: kit.number(view.size), languages: kit.number(view.languages) }) }),
      el("p", { class: "kit-muted", text: t("try.limits") }),
      sizes(view, ctx, locked),
      el("div", { class: "kit-actions" }, [button]),
      kit.runSlot("try"),
      result(view, ctx, locked, from)
    ]);
  }

  root.SaropaTryTexts = { card: card };
})(typeof window !== "undefined" ? window : globalThis);
