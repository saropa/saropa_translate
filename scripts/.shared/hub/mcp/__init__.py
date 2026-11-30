"""The hub's MCP server: LLM agents drive the hub through one typed front door (WS25, ruling D36).

``translate.py mcp`` serves the Model Context Protocol on stdio. Modules:

* ``access``: the ``agents.access`` setting (off, read, ask, user_directed, unattended);
* ``tools``: the read, preview and act tools over the hub library;
* ``requests``: agent job requests and proposals on disk, picked up by the daemon;
* ``content``: resources and prompts;
* ``bridge``: runs a hub CLI subcommand in this process for its JSON output;
* ``schema_check``: the tool argument check;
* ``server``: JSON-RPC over stdio, both protocol revisions.

The server never starts a model and never reads the daemon's session token:
a translation an agent asks for is a request the daemon queues under an
agent record, and the daemon's own checks (admission, daily cap, limits,
the access level in force) decide when it runs.
"""
