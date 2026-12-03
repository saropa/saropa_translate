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

  // Language tag (as the hub writes it) to ISO 3166 country code, or null when no flag of that
  // country is shipped (the neutral badge shows). One row per hub.locale_tags.TARGET_LOCALES tag
  // (hub/tests/test_locale_list_sync.py fails on drift) plus the source language: zh-Hant is not
  // a row, country() resolves it (script Hant to the zh-TW row). The WS27 region varieties are rows;
  // those whose country has no shipped file (es-419, es-MX, fr-CA, zh-HK) are null, and country()
  // then falls back to the language's flag, as for any region without a shipped file.
  const LANGUAGES = {
    "en": "us", "en-GB": "gb", "ar": "sa", "bg": null, "bn": "bd", "ca": null, "cs": null, "da": null,
    "de": "de", "el": null, "es": "es", "es-419": null, "es-ES": "es", "es-MX": null, "et": null,
    "fa": "ir", "fi": null, "fil": "ph", "fr": "fr", "fr-CA": null, "fr-FR": "fr",
    "he": "il", "hi": "in", "hr": null, "hu": null, "id": "id", "it": "it", "ja": "jp", "ko": "kr",
    "lt": null, "lv": null, "ms": null, "nb": null, "nl": "nl", "pl": "pl", "pt": "pt", "pt-BR": "br",
    "pt-PT": "pt", "ro": null, "ru": "ru", "sk": null, "sl": null, "sr": null, "sv": null, "sw": "tz",
    "ta": null, "th": "th", "tr": "tr", "uk": "ua", "ur": "pk", "vi": "vn", "zh": "cn", "zh-CN": "cn",
    "zh-HK": null, "zh-TW": "tw"
  };
  // Only languages with a shipped flag count (null rows have none).
  const SHIPPED = Object.keys(LANGUAGES).map(function (k) { return LANGUAGES[k]; })
    .filter(function (code, i, all) { return code && all.indexOf(code) === i; });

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
    // Fix: zh-Hant (script, no region) used to be its own row; as a row it was a locale the hub's list
    // does not have. A Traditional script tag takes the zh-TW flag, as the row did, unless Simplified is named.
    if (parts[0] === "zh" && parts.indexOf("hant") >= 0 && parts.indexOf("hans") < 0) { return LANGUAGES["zh-TW"]; }
    const region = parts.length > 1 && SHIPPED.indexOf(parts[parts.length - 1]) >= 0 ? parts[parts.length - 1] : null;
    return find(LANGUAGES, tag) || region || find(LANGUAGES, parts[0]) || null;
  }

  root.SaropaFlags = { LANGUAGES: LANGUAGES, SHIPPED: SHIPPED, country: country };
})(typeof window !== "undefined" ? window : globalThis);
