"""The commit check of a project (``translate.py guard``, contract ``guard.v1``).

``service`` decides what status, install and remove do; ``hookfiles`` holds the
text of the hook and of the check script; ``repo`` asks git where the hooks
live; ``tool_file`` is the record (``<data>/tool.json``) the hook reads to find
the tool, so an update of a bundled tool cannot break an installed hook.
"""
