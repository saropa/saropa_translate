/*
 * Setup > Models: one section per model. Pure rules (no DOM) that benchmark.js uses to merge everything the page knows
 * about a model into one section, give it one status, and tell whether a comparison could rank its models at all.
 */
(function (root) {
  "use strict";

  /**
   * The key of one model id: the same model is written as a display name ("Hy-MT3-7B"), a download-site id
   * ("hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M") and a short file name, so the site, publisher, "-GGUF" and quantization go.
   * A size tag (":8b") stays: it is a different model.
   */
  function key(id) {
    return String(id || "").toLowerCase().trim().split("/").pop()
      .replace(/@llama\.cpp$/, "")
      .replace(/:(?:ud-)?(?:i?q\d\w*|f16|bf16|latest)$/, "")
      .replace(/-gguf\b/, "")
      .replace(/\s+/g, "-");
  }

  /** A display name is an alias only when it names a size ("Hy-MT3-7B"): "Qwen 3" alone covers several models. */
  function nameKey(name) {
    return /\d+(\.\d+)?b\b/i.test(String(name || "")) ? key(name) : null;
  }

  /**
   * A list of merged model entries. add(tag, name) returns the entry that any of those aliases already names, else a
   * new one; `ids` maps the comparison's candidate id to its entry, which its results are matched by.
   */
  function registry() {
    const byKey = {};
    const list = [];
    return {
      list: list,
      add: function (tag, name) {
        const keys = [tag ? key(tag) : null, nameKey(name)].filter(Boolean);
        // An item with no tag is known by its name alone.
        if (!keys.length) { keys.push(key(name)); }
        let entry = keys.map(function (k) { return byKey[k]; }).filter(Boolean)[0];
        if (!entry) {
          entry = { key: keys[0], name: name || tag, variants: [] };
          list.push(entry);
        }
        keys.forEach(function (k) { byKey[k] = entry; });
        return entry;
      }
    };
  }

  /** A share of 0 broken answers, or a rating of 10: nothing came out broken. Unknown is neither. */
  function cleanOf(entry) {
    const r = entry.result;
    const rating = (r && r.rating) || (entry.row && entry.row.rating);
    if (rating && typeof rating.value === "number") { return rating.value === 10; }
    return r && typeof r.broken === "number" ? r.broken === 0 : null;
  }

  /**
   * The one status of a model, from existing data only: {level, word} where word names benchmark.status.<word>.
   * A model nothing is known about is "unknown", never good.
   */
  function status(entry) {
    const c = entry.candidate || null;
    const row = entry.row || null;
    const check = entry.check && !entry.check.unchecked ? entry.check : null;
    const out = function (level, word) { return { level: level, word: word }; };
    if (c && c.failed) { return out("problem", "failed"); }
    if (c && c.blocked && c.blocked.why === "program") { return out("attention", "program"); }
    if (c && c.blocked && c.blocked.why === "memory") { return out("attention", "memory"); }
    // "Does not fit" is said only when the fit is known to be false; an unknown fit (null) says nothing.
    if ((c && (c.get === "no_fit" || (c.blocked && c.blocked.why === "too_big"))) || (row && row.fits === false)) { return out("neutral", "no_fit"); }
    if ((c && c.state === "not_downloaded") || (row && row.installed === false)) { return out("neutral", "download"); }
    if ((c && c.state === "unknown") || (row && row.installed === null)) { return out("neutral", "unknown"); }
    if (check && check.level === "problem") { return out("problem", "bad"); }
    if (check && check.level === "attention") { return out("attention", "warnings"); }
    // A warning on the model's row or on the larger model's card must show on the closed section, or it is hidden.
    const warned = [row && row.level, entry.llamaLevel].filter(function (l) { return l === "problem" || l === "attention"; })[0];
    if (warned) { return out(warned, "warnings"); }
    const clean = cleanOf(entry);
    // Some broken answers is a result, not something to fix on this card, so it stays neutral.
    if (clean === false) { return out("neutral", "broken"); }
    if (check && check.level === "ok") { return out("ok", "good"); }
    return clean === true ? out("ok", "clean") : out("neutral", "unknown");
  }

  /** What one compared model scored, as text: two models with the same text cannot be ranked by this test. */
  function score(m) {
    const languages = m.rating && m.rating.languages;
    if (languages && languages.length) {
      return JSON.stringify(languages.map(function (l) { return [l.locale, l.passed, l.tested]; }).sort());
    }
    return JSON.stringify([m.rating ? m.rating.value : null, m.broken, m.good]);
  }

  /** True when two or more models were compared and every one got the same result. */
  function tie(models) {
    const list = models || [];
    return list.length > 1 && list.every(function (m) { return score(m) === score(list[0]); });
  }

  root.SaropaModelSections = { key: key, registry: registry, status: status, tie: tie };
})(typeof window !== "undefined" ? window : globalThis);
