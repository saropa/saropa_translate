"""Website build for hash-keyed sites (saropa.com): extraction, page build, SEO output and generators.

Owner ruling (saropa.com migration, survey D1): the hub owns extraction of the
English page text into the hash-keyed catalogs and the build of the localized
pages from the translation memory. Publishing and deploying stay in the site's
own scripts, hooked through ``after_run`` steps; nothing here publishes.

Modules (one concern each; ``keys`` and ``config`` are shared by all):

* ``keys``       the catalog key (``md5`` of normalized English, first 12 hex), the single source;
* ``config``     the project config's ``site`` block, validated, with site-specific data in config, not code;
* ``extract``    HTML walk into catalog segments (byte-identical keys to the site's old extractor);
* ``sources``    JSON/data extractors for the generated catalogs;
* ``catalogs``   catalog files on disk and the per-catalog scope;
* ``build`` / ``seo``  localized pages, hreflang, switcher, sitemap and the coverage publish gate;
* ``generators`` emergency pages, localized articles, carousel and feed previews.
"""
