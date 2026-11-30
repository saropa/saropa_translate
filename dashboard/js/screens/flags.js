/*
 * Which country's flag stands for a language: the one place that says so (SaropaKit.flag draws it).
 * The SVG files are in dashboard/flags/ (flag-icons, MIT; docs/PROVENANCE.md): only the countries
 * below are shipped, so adding a language means adding its row here and its file there.
 *
 *   window.SaropaFlags = { LANGUAGES, SHIPPED, country(locale, overrides) }
 *
 * A language is not a country: these are defaults, and the setting saropaTranslate.flags overrides
 * any of them with another shipped country.
 */
(function (root) {
  "use strict";

  // Language tag (as the hub writes it) to ISO 3166 country code.
  const LANGUAGES = {
    "en": "us", "en-GB": "gb", "ar": "sa", "bn": "bd", "de": "de", "es": "es", "fa": "ir", "fil": "ph",
    "fr": "fr", "he": "il", "hi": "in", "id": "id", "it": "it", "ja": "jp", "ko": "kr", "nl": "nl",
    "pl": "pl", "pt": "pt", "pt-BR": "br", "pt-PT": "pt", "ru": "ru", "sw": "tz", "th": "th", "tr": "tr",
    "uk": "ua", "ur": "pk", "vi": "vn", "zh": "cn", "zh-TW": "tw", "zh-Hant": "tw"
  };
  const SHIPPED = Object.keys(LANGUAGES).map(function (k) { return LANGUAGES[k]; })
    .filter(function (code, i, all) { return all.indexOf(code) === i; });

  /** The entry of table for tag, ignoring letter case and "_" for "-". */
  function find(table, tag) {
    const key = Object.keys(table || {}).find(function (k) { return k.toLowerCase().replace(/_/g, "-") === tag; });
    return key === undefined ? null : table[key];
  }

  /**
   * The shipped country code for a locale, or null (the neutral badge). Order: the user's override,
   * the exact tag, the tag's own region when its flag is shipped, then the language's default. A
   * region with no shipped flag falls back to the language only when it is the whole tag's language
   * default, so "de-AT" shows Germany's flag rather than nothing.
   */
  function country(locale, overrides) {
    const tag = String(locale || "").toLowerCase().replace(/_/g, "-");
    const parts = tag.split("-");
    const own = [find(overrides, tag), find(overrides, parts[0])]
      .map(function (c) { return String(c || "").toLowerCase(); })
      .find(function (c) { return SHIPPED.indexOf(c) >= 0; });
    if (own) { return own; }
    const region = parts.length > 1 && SHIPPED.indexOf(parts[parts.length - 1]) >= 0 ? parts[parts.length - 1] : null;
    return find(LANGUAGES, tag) || region || find(LANGUAGES, parts[0]) || null;
  }

  root.SaropaFlags = { LANGUAGES: LANGUAGES, SHIPPED: SHIPPED, country: country };
})(typeof window !== "undefined" ? window : globalThis);
