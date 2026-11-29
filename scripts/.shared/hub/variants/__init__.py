"""Rule-made English variants (WS24): en-GB, en-AU, en-NZ, en-IE and en-CA from the US English source.

US English is the source and is never edited. A variant locale listed in a
project's ``locales`` is produced by deterministic spelling rules
(``english.py``, data in ``english_rules.json``), never by a model, and its
values reach the catalog only through ``hub.write.commit.commit_value``
(``generate.py``).
"""
