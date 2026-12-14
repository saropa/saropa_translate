"""Project gates: checks a project's files must keep passing, run together by ``translate.py gates``.

``literals`` is the hardcoded-text ratchet, ``cdn_drift`` the public-host consistency check, ``runner`` the one
registry that runs them (contract ``gates.v1``). Each gate is generic; a project tunes where it looks in the
``gates`` block of its settings (``hub.project_config.schema``). Nothing here translates or calls a model.
"""
