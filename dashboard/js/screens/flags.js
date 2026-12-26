/*
 * Which country's flag stands for a language: the one place that says so (SaropaKit.flag draws it).
 * The SVG files are in dashboard/flags/ (flag-icons, MIT; docs/PROVENANCE.md): only the countries
 * below are shipped, so adding a language means adding its row here and its file there.
 *
 *   window.SaropaFlags = { LANGUAGES, NAMES, SHIPPED, country(locale, overrides, name) }
 *
 * A language is not a country: these are defaults, and the setting saropaTranslate.flags overrides
 * any of them with another shipped country.
 */
(function (root) {
  "use strict";

  // Language tag (as the hub writes it) to ISO 3166 country code (or a flag-icons subdivision file
  // such as es-ct), or null when no flag of that country is shipped (the neutral badge shows). One row per hub.locale_tags.TARGET_LOCALES tag
  // (hub/tests/test_locale_list_sync.py fails on drift) plus the source language: zh-Hant is not
  // a row, country() resolves it (script Hant to the zh-TW row). The WS27 region varieties are rows.
  // Fix (owner report): 19 languages (bg, el, fi and others) were null and drew a "BG" text badge
  // instead of a flag; every target language now has a shipped flag. Catalan has no country, so it
  // takes Catalonia's flag (es-ct); Tamil takes India's, where most of its speakers live. es-419 stays
  // null on purpose: Latin America has no single flag, so country() falls back to Spanish's flag.
  // en-AU, en-IE and en-NZ are regional English with their own flag, so each has a row (the rows also put
  // au, ie and nz in SHIPPED, which is what lets country() draw them instead of the neutral badge).
  const LANGUAGES = {
    "en": "us", "en-GB": "gb", "en-AU": "au", "en-IE": "ie", "en-NZ": "nz", "ar": "sa", "bg": "bg", "bn": "bd", "ca": "es-ct", "cs": "cz", "da": "dk",
    "de": "de", "el": "gr", "es": "es", "es-419": null, "es-ES": "es", "es-MX": "mx", "et": "ee",
    "fa": "ir", "fi": "fi", "fil": "ph", "fr": "fr", "fr-CA": "ca", "fr-FR": "fr",
    "he": "il", "hi": "in", "hr": "hr", "hu": "hu", "id": "id", "it": "it", "ja": "jp", "ko": "kr",
    "lt": "lt", "lv": "lv", "ms": "my", "nb": "no", "nl": "nl", "pl": "pl", "pt": "pt", "pt-BR": "br",
    "pt-PT": "pt", "ro": "ro", "ru": "ru", "sk": "sk", "sl": "si", "sr": "rs", "sv": "se", "sw": "tz",
    "ta": "in", "th": "th", "tr": "tr", "uk": "ua", "ur": "pk", "vi": "vn", "zh": "cn", "zh-CN": "cn",
    "zh-HK": "hk", "zh-TW": "tw"
  };
  // English variety names the tool shows, to the tag each one means. A project may name a bare tag
  // for a variety (language_names: pt is "Brazilian Portuguese"), and the flag must follow the name
  // on screen, not the bare code. A literal because browser JavaScript cannot import Python; held equal
  // to hub.prompts.languages ENGLISH_NAMES and schema.py LANGUAGE_NAMES by test_locale_list_sync.py.
  const NAMES = {
    "European Portuguese": "pt-PT", "Brazilian Portuguese": "pt-BR",
    "Portuguese (Portugal)": "pt-PT", "Portuguese (Brazil)": "pt-BR",
    "European Spanish": "es-ES", "Latin American Spanish": "es-419", "Mexican Spanish": "es-MX",
    "Spanish (Spain)": "es-ES", "Spanish (Latin America)": "es-419", "Spanish (Mexico)": "es-MX",
    "European French": "fr-FR", "Canadian French": "fr-CA",
    "French (France)": "fr-FR", "French (Canada)": "fr-CA",
    "Simplified Chinese": "zh", "Traditional Chinese": "zh-Hant",
    "Simplified Chinese (Mainland China)": "zh-CN", "Traditional Chinese (Taiwan)": "zh-TW",
    "Traditional Chinese (Hong Kong)": "zh-HK", "Chinese (Simplified, China)": "zh-CN",
    "Chinese (Traditional)": "zh-TW", "Chinese (Traditional, Hong Kong)": "zh-HK"
  };
  // Only languages with a shipped flag count (null rows have none).
  const SHIPPED = Object.keys(LANGUAGES).map(function (k) { return LANGUAGES[k]; })
    .filter(function (code, i, all) { return code && all.indexOf(code) === i; });

  /** The entry of table for tag, ignoring letter case and "_" for "-". */
  function find(table, tag) {
    const key = Object.keys(table || {}).find(function (k) { return k.toLowerCase().replace(/_/g, "-") === tag; });
    return key === undefined ? null : table[key];
  }

  /** The variety tag a shown name means for this language, or null when the name names none. */
  function namedTag(name, language) {
    const wanted = String(name || "").trim().toLowerCase();
    const key = Object.keys(NAMES).find(function (k) { return k.toLowerCase() === wanted; });
    // A name of another language's variety says nothing about this code.
    return key !== undefined && NAMES[key].split("-")[0] === language ? NAMES[key] : null;
  }

  /**
   * The shipped country code for a locale, or null (the neutral badge). Order: the user's override,
   * the variety the shown name (optional) names, the exact tag, the tag's own region when its flag is shipped, then the language's default. A
   * region with no shipped flag falls back to the language only when it is the whole tag's language
   * default, so "de-AT" shows Germany's flag rather than nothing.
   */
  function country(locale, overrides, name) {
    const tag = String(locale || "").toLowerCase().replace(/_/g, "-");
    const parts = tag.split("-");
    const own = [find(overrides, tag), find(overrides, parts[0])]
      .map(function (c) { return String(c || "").toLowerCase(); })
      .find(function (c) { return SHIPPED.indexOf(c) >= 0; });
    if (own) { return own; }
    // Fix: a "pt" shown as "Brazilian Portuguese" drew Portugal, because only the code was looked up.
    // Fix (owner report): an English variant without a shipped flag of its own (en-ZA, for one) drew the US
    // flag, another country's; it takes the neutral badge instead.
    if (parts[0] === "en" && parts.length > 1 && SHIPPED.indexOf(parts[1]) < 0) { return null; }
    const named = namedTag(name, parts[0]);
    if (named) { return country(named, overrides); }
    // Two ticked varieties are stored as one joined name; when their flags differ, either one would
    // contradict half of the name, so the neutral badge shows.
    const joined = String(name || "").split(" and ").map(function (n) { return namedTag(n, parts[0]); });
    if (joined.length > 1 && joined.every(Boolean)
      && joined.some(function (v) { return country(v, overrides) !== country(joined[0], overrides); })) { return null; }
    // Fix: zh-Hant (script, no region) used to be its own row; as a row it was a locale the hub's list
    // does not have. A Traditional script tag takes the zh-TW flag, as the row did, unless Simplified is named.
    if (parts[0] === "zh" && parts.indexOf("hant") >= 0 && parts.indexOf("hans") < 0) { return LANGUAGES["zh-TW"]; }
    const region = parts.length > 1 && SHIPPED.indexOf(parts[parts.length - 1]) >= 0 ? parts[parts.length - 1] : null;
    return find(LANGUAGES, tag) || region || find(LANGUAGES, parts[0]) || null;
  }

  root.SaropaFlags = { LANGUAGES: LANGUAGES, NAMES: NAMES, SHIPPED: SHIPPED, country: country };
})(typeof window !== "undefined" ? window : globalThis);
