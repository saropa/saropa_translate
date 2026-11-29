"""Benchmark harness library for early test E1 (plan 5.7 and 5.9).

Imported as the package ``bench`` because ``scripts/.shared`` is on
``sys.path``. The package name is used qualified everywhere
(``from bench import checks``) so its modules never collide with the flat
module names of ``scripts/.shared/i18n`` (``translator``, ``qwen_engine``...).

Rules this package follows, from the plan and docs/HAZARDS_AND_SAFETY.md:

* It never imports the ported ``qwen_engine`` prompt builder or caller, nor
  ``translator.py`` repair code: those carry defects T2 and T5 (plan 3.3).
* It never writes a translation cache; output goes only to a run folder that
  ``paths.require_out_dir`` approves.
* Only ``ollama_client`` opens sockets, only to 127.0.0.1, and only after the
  gates in ``gates`` pass. A dry run builds requests and prints them; it never
  constructs a client.
"""
