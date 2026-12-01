# Can Ollama run NLLB as a fallback (models on the F: drive)?

Question: run NLLB through Ollama, with the files on F:, as a fallback only.

## Finding

No. Ollama serves language models in GGUF form through its own runner. The NLLB copy on this PC
(`JustFrederik/nllb-200-3.3B-ct2-float16`) is a CTranslate2 encoder-decoder translation model
(`model.bin` plus SentencePiece files). Ollama has no loader for that format, and the Ollama API has no
translation-model endpoint. Nothing in this repo converts or imports NLLB into Ollama, and the UI
promises no such fallback.

## Verified from the repo (offline)

- The engine loads the model with `ctranslate2.Translator` and calls `translate_batch`
  (`scripts/.shared/i18n/nllb_engine.py`, the `_NLLB_MODEL_ID` constant and `_try_load`).
- The hub talks to Ollama only through `/api/version`, `/api/tags`, `/api/pull`, `/api/generate` and
  `/api/chat` (`scripts/.shared/hub/engines/ollama.py`). Those are chat and completion calls; none takes a
  source and target language code the way NLLB does (for example `eng_Latn` to `deu_Latn`).
- The registry lists NLLB with `"engine": "nllb"`, not `"ollama"`
  (`scripts/.shared/hub/models/model_registry.json`), and `engines make-default` refuses a non-Ollama model.
- The NLLB folder has the Hugging Face cache layout (`models--JustFrederik--nllb-200-3.3B-ct2-float16/snapshots/<hash>/`
  with `model.bin`, `config.json`, `shared_vocabulary.txt`, `tokenizer.json`), read on this PC.
- Ollama's model store folder is a separate setting (`OLLAMA_MODELS`, read by `hub/models/model_local.py`). It
  moves Ollama's own models to another drive; it does not make Ollama load other formats.

## From public knowledge (not checked offline)

- unverified: Ollama's runner supports a fixed list of decoder-only architectures (Llama, Gemma, Qwen,
  Mistral, Phi and similar). NLLB (M2M-100 style encoder-decoder with cross-attention) is not on that list.
- unverified: llama.cpp, which Ollama builds on for GGUF, has a conversion path for T5-style encoder-decoder
  models. A working NLLB GGUF conversion and an Ollama build that serves it are not known to exist.
- unverified: Ollama library models fine-tuned for translation exist (decoder-only chat models). They are
  different models and do not reproduce NLLB output.

## Closest real options

1. NLLB on F: through the engine as it is: set the NLLB model folder to the F: copy (Setup > Engines >
   NLLB > Set Model Folder, which stores the path only). A run would still need the owner's go-ahead for
   that run, and the rule "no new NLLB runs" stands until the benchmark.
2. A decoder-only model served by Ollama with `OLLAMA_MODELS` on F:. This is the hub's existing path (the
   model table); it is a different model, not NLLB.
3. Running `ctranslate2` behind a small local HTTP service of its own. This is a new component and was not
   built; it would make NLLB callable like an engine but would not be Ollama.
