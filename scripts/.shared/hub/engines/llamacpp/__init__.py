"""The hub's own llama.cpp server for models that run split across card, memory and disk.

Why this exists: a mixture-of-experts model such as Qwen4-35B-A3B (32 GB at
4 bits) cannot fit an 8 GB card, and Ollama only splits whole layers, which
leaves it at a fraction of the speed. llama.cpp's ``llama-server`` can keep
the attention and shared parts on the card, the routed experts of the first
N layers in system memory (``--n-cpu-moe``) and the n-gram table on disk
through the memory-mapped file (``-ot per_layer_token_embd=CPU``). The hub
starts that server for a run, talks to it on 127.0.0.1 only, and stops it at
the end of the run, behind the same owner go-ahead as an Ollama run.

Parts:

* ``catalog``: the model list (``hub/models/llamacpp_models.json``) and the
  ``@llama.cpp`` model ids that route a run here instead of to Ollama.
* ``fit``: which quant this PC's memory holds, and how many expert layers
  go to system memory, from total and free memory readings.
* ``build``: the installed ``llama-server`` build number and the minimum.
* ``files``: the model files of a quant under a llama.cpp folder.
* ``places``: which folder holds the server program and the model files.
* ``relocate``: moving an installed program there, and noting where it is.
* ``launch``: the ``llama-server`` command line.
* ``server``: start, health wait and stop of the server process.
* ``install_log``: the log file of one install attempt.
* ``backend``: the run backend (``prepare``, ``complete``, ``finish``).
"""
